"""Parse the back-of-book GENERAL INDEX of an OCR'd Calendar volume.

The printed Calendars close with an editor-made **General Index**: a dense,
two-column, alphabetical index in which every headword groups a person or place
with its spelling VARIANTS, a COUNTY (for places), page references, forename
sub-entries (several individuals sharing one surname), and ``See`` / ``See also``
cross-references. That apparatus is professional, hand-made entity resolution —
so extracting it gives us, for free:

  * a canonical -> variant spelling map (``Wyncestre`` folds into ``Winchester``),
    both from the variant lists on a headword and from the ``See`` cross-refs;
  * a page-ref -> entry link: every index page number is a PRINTED page of this
    same volume, and each calendar entry already stores its printed page
    (``entries.page_number``), so a ref resolves to the entries on that page;
  * person separation: the forename sub-entries under one surname are DIFFERENT
    individuals, each with their own page list.

Why a coordinate parser (not the flat djvu text)
------------------------------------------------
The index prints TWO columns with a thin central rule. A flat read interleaves
them into nonsense. So we read Tesseract's word boxes (``tsv_to_page`` gives each
line as ``(x, text, conf)``), split every physical line at the column gutter, and
read each column top-to-bottom. The printed layout is a hanging indent:

    Parr, Parre, Gilbert, 20, 419, 564.        <- headword line  (flush left)
    ----, John, 45, 106, 176, 264, ...         <- sub-entry (ditto surname)
        334, 417, 423, 439, 440, 490, 634.     <- continuation (indented)
    ----, Thomas, 106, 177.                    <- sub-entry
    Partney, co. Lincoln, 508.                 <- place headword (county marker)
    Pawelet. See Paulet.                       <- cross-reference

The repeated-surname ditto dash prints as ``----``; Tesseract mangles it into
gibberish ("eieeae", "saute", leader-dot runs). We never trust that token — a
flush-left line whose leading token is NOT a clean capitalised word is a
ditto/sub-entry of the current headword; an INDENTED line (or one opening with a
page number) is a runover of the previous page list.

Honesty (docs/FEDERATION.md §10): this is deterministic and best-effort. Nothing
is generated. Each record keeps its ``raw`` OCR line(s) and a ``confidence`` flag
so a human (or a higher-DPI second OCR pass) can audit it. Number OCR is the weak
cell — refs beyond the volume are dropped, never invented.

    python3 -m etl.aalt.index_parser calendarofpatent00grea --out /tmp/index.json
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import statistics
import sys

from etl.forenames import ALL_FORENAMES_LC
from etl.nameparts import PARTICLE_TOKENS
from etl.phonetic import skeleton
from etl.relations import KIN_WORDS, TITLE_WORDS
from etl.textnorm import fold_name
from .parse_djvu import is_index_page
from .ocr_tesseract import tsv_to_page, page_map

# --------------------------------------------------------------------------
# vocabularies
# --------------------------------------------------------------------------

# The running head of an index page ("GENERAL INDEX", "INDEX OF PERSONS").
_INDEX_HEAD_RE = re.compile(r"\bINDEX\b", re.I)

# A county marker on a place headword: "co. Bedford", "cos. Kent and Essex",
# "[co. Devon]".  Captures the first county word(s).  Lower-case "co" only (a
# capitalised "Co..." is a name, e.g. "Colas"), and the separator tolerates the
# OCR colon "co:" for the printed "co.".
_COUNTY_RE = re.compile(
    r"\[?\bcos?[.:,]\s*([A-Z][A-Za-z]+(?:\s+(?:Riding|[A-Z][a-z]+))?)", )

# A "See" / "See also" cross-reference.  OCR sometimes lower-cases the S, so we
# tolerate it, but require it to sit at a field boundary (after a period/comma or
# at the start) so a stray "see" inside prose does not trigger.
_SEE_RE = re.compile(r"(?:^|[.,;])\s*See(\s+also)?\b\.?\s+(.+)$", re.I)

# A page reference: a range ("348-350") or a single number.  Bounded to 4 digits;
# refs outside the plausible volume range are dropped downstream.
_RANGE_RE = re.compile(r"\b(\d{1,4})\s*[-–—]\s*(\d{1,4})\b")
_NUM_RE = re.compile(r"\b\d{1,4}\b")

# A clean capitalised proper-name token (headword / variant / forename).
_PROPER_RE = re.compile(r"^[A-Z][A-Za-zÀ-ž'’]{1,}$")

# Role / capacity words: their presence marks a description, not a forename, and
# often marks a *subject* heading rather than a person ("chancellor of", "abbot
# of").  Kept lower-case; matched on a lower-cased field.
# Capacities as the index prints them: the SHARED title vocabulary (relations)
# plus kin words and index-only abbreviations. Not a private list any more.
_ROLE_WORDS = set(TITLE_WORDS) | set(KIN_WORDS) | {"kt", "the"}

# A compact but broad medieval English forename lexicon — used to pick the
# forename out of a name phrase and to confirm a person entry.  Not exhaustive;
# the positional fallback catches names outside it.
# THE shared forename recognition set (etl.forenames); this module used to
# carry an independent 178-name list that disagreed with the extraction path.
_FORENAMES = ALL_FORENAMES_LC


# --------------------------------------------------------------------------
# small text helpers
# --------------------------------------------------------------------------

# A run of 2+ leader/rule glyphs is the PRINTED SEPARATOR (leader dots, dashes)
# OCR'd as junk — "Saraas ..-» Walter de, 13" is surname‑leader‑forename. Treating
# the run as a comma restores the field boundary instead of fusing the fields.
_JUNK_RUN_RE = re.compile(r"[\s.,]*[.\-–—·•»«©_~^°=+|\\/]{2,}[\s.,]*")


def _clean(s: str) -> str:
    s = _JUNK_RUN_RE.sub(", ", s)
    return re.sub(r"\s+", " ", s).strip(" ,")


def _alpha(tok: str) -> str:
    return re.sub(r"[^A-Za-z]", "", tok)


def _looks_proper(field: str) -> bool:
    """A single clean capitalised proper-name token (no digits, one word)."""
    field = field.strip()
    return bool(_PROPER_RE.match(field)) and " " not in field


def _is_forename(field: str) -> bool:
    return _alpha(field).lower() in _FORENAMES


def _has_role(field: str) -> bool:
    return any(w in _ROLE_WORDS for w in re.split(r"[\s.]+", field.lower()) if w)


def _extract_refs(text: str, max_page: int = 4000) -> list[int]:
    """Page references from a fragment: expand ranges, keep 1..max_page, dedupe
    preserving order.  Numbers outside the range are OCR noise and dropped — never
    reinterpreted (honesty: the day/number cell is the OCR's weakest)."""
    out: list[int] = []
    seen: set[int] = set()
    work = text
    for m in _RANGE_RE.finditer(text):
        a, b = int(m.group(1)), int(m.group(2))
        if 0 < a <= b <= max_page and b - a <= 60:
            for n in range(a, b + 1):
                if n not in seen:
                    seen.add(n)
                    out.append(n)
        # blank the consumed range so the singles pass does not re-see its parts
        work = work[:m.start()] + " " * (m.end() - m.start()) + work[m.end():]
    for m in _NUM_RE.finditer(work):
        n = int(m.group(0))
        if 0 < n <= max_page and n not in seen:
            seen.add(n)
            out.append(n)
    return out


def _strip_leader(text: str) -> str:
    """Drop the leading ditto/leader run (a mangled '----' or '....' repeat of the
    surname) so a sub-entry line yields its forename + refs.

    OCR is inconsistent — sometimes 'eieeae , John, 45' (comma after the ditto),
    sometimes 'ae +) William, 45' (the ditto glued to the name). So we walk tokens
    from the left, dropping gibberish/punctuation, and STOP at the first token that
    is a known forename, a clean capitalised name, a role word, or a number — none
    of which is ever part of a ditto marker.  This keeps 'William' that a
    comma-based strip would have swallowed."""
    toks = text.split()
    i = 0
    while i < len(toks):
        raw = toks[i].strip(".,;:'’\"()»«-")
        core = _alpha(raw).lower()
        if (_PROPER_RE.match(raw) or core in _FORENAMES or core in _ROLE_WORDS
                or re.match(r"\d", toks[i])):
            break
        i += 1
    return " ".join(toks[i:])


# --------------------------------------------------------------------------
# index-section detection
# --------------------------------------------------------------------------

def _leaf_path(cache_dir: str, identifier: str, leaf: int) -> str:
    return os.path.join(cache_dir, f"{identifier}_leaf{leaf}.tsv")


def _load_page(cache_dir: str, identifier: str, leaf: int):
    p = _leaf_path(cache_dir, identifier, leaf)
    if not os.path.exists(p):
        return None
    return tsv_to_page(open(p, encoding="utf-8", errors="replace").read())


def _running_head_text(page) -> str:
    return " ".join(w[1] for w in page[0]) if page else ""


_is_index_page = is_index_page   # THE detector (parse_djvu owns it)


# IS THIS TEXT A PRINTED INDEX? Asked of text alone.
#
# `detect_index_leaves` below answers the same question from cached OCR
# with page geometry, which is what the ingest path has. Nothing could ask
# it of an entry ALREADY in the corpus, and 55 entries there are the
# back-of-book General Index of their volume, served to readers as royal
# acts: 5,623,761 characters of it, the worst single one 597,337.
#
# An index has three marks no act has. It cross-references ("See
# Mortimer"), it hangs a county abbreviation on a place name ("co.
# Cornw."), and it runs bare page numbers ("489.", "; 809"). Measured over
# the 191 entries longer than ten printed pages, the separation is total
# rather than a judgement call: the index-shaped ones score 2.8 to 10.5
# marks per thousand characters on all three, and every act-shaped one
# scores exactly 0.0 on all three. Hence a threshold with nothing near it.
_IDX_SEE = re.compile(r"\bSee [A-Z]")
_IDX_CO = re.compile(r"\bco\. [A-Z]")
_IDX_PAGERUN = re.compile(r",\s*\d{1,4}\s*[;.]")

INDEX_SHAPE = 4.0          # marks per 1,000 characters


def index_shape_score(text: str) -> float:
    """Marks per 1,000 characters that this text is a printed index.

    Zero for every act in the corpus; 2.8 and up for every index. Short
    text scores 0: a single "See X" in one sentence is a cross-reference,
    not a book's back matter, and dividing by a tiny length would make it
    look like one.
    """
    if not text or len(text) < 2000:
        return 0.0
    per_k = len(text) / 1000.0
    return (len(_IDX_SEE.findall(text))
            + len(_IDX_CO.findall(text))
            + len(_IDX_PAGERUN.findall(text))) / per_k


def looks_like_printed_index(text: str) -> bool:
    """True where this text is a volume's index rather than an act."""
    return index_shape_score(text) >= INDEX_SHAPE


def detect_index_leaves(identifier: str, cache_dir: str,
                        scan_from: int | None = None) -> list[int]:
    """Find the General Index leaves of a volume from its cached TSVs.

    Scans every cached leaf; an index leaf carries an 'INDEX' running head over a
    dense numbered two-column body.  Returns the leaves of the LONGEST contiguous
    index run (the general index; a short front 'INDEX OF PLACES' by county has a
    different, county-headed running head and is excluded).  Deterministic; no
    hard-coded leaf numbers."""
    leaves = []
    n = 0
    for name in os.listdir(cache_dir):
        m = re.match(rf"{re.escape(identifier)}_leaf(\d+)\.tsv$", name)
        if m:
            n = max(n, int(m.group(1)) + 1)
    flags = {}
    lo = scan_from or 0
    for leaf in range(lo, n):
        page = _load_page(cache_dir, identifier, leaf)
        flags[leaf] = bool(page) and _is_index_page(page)
    # longest contiguous run of index leaves
    best_a = best_b = None
    a = None
    for leaf in range(lo, n):
        if flags.get(leaf):
            if a is None:
                a = leaf
            b = leaf
            if best_a is None or (b - a) > (best_b - best_a):
                best_a, best_b = a, b
        else:
            a = None
    if best_a is None:
        return []
    return list(range(best_a, best_b + 1))


# --------------------------------------------------------------------------
# column geometry
# --------------------------------------------------------------------------

def column_gutter(pages: list) -> int:
    """One stable x that separates the two index columns for the whole section.

    Tesseract merges the two columns into single physical lines (each starting in
    the LEFT column), so the right column is almost never a line-start — a
    line-start histogram is useless.  Instead we measure the inter-column white
    space directly: on a two-column line, the widest word-to-word gap that
    STRADDLES the page centre is the gutter, and its right edge is the right
    column's flush start.  We take the median of those right edges (robust to the
    minority of right-column lines that begin indented) and sit the gutter just to
    its left.  Resolution-independent (the centre is derived from the data) and
    stable whether given six leaves or the whole index.  Falls back to a
    proportional split for a single non-columnar page."""
    allx = [w[0] for page in pages for line in page for w in line]
    if len(allx) < 50:
        return 1000
    lo, hi = min(allx), max(allx)
    centre = (lo + hi) / 2
    right_edges = []
    for page in pages:
        for line in page:
            xs = sorted(w[0] for w in line)
            if len(xs) < 4:
                continue
            best = 0
            ga = gb = None
            for a, b in zip(xs, xs[1:]):
                if b - a > best:
                    best, ga, gb = b - a, a, b
            if best >= 130 and ga is not None and ga < centre < gb:
                right_edges.append(gb)
    if len(right_edges) >= 15:
        return int(statistics.median(right_edges)) - 15
    return int(lo + 0.60 * (hi - lo))


def split_columns(page, gutter: int):
    """Split each physical line at the gutter; return (col1_lines, col2_lines),
    each a list of (x0, text) top-to-bottom.  A '|' column-rule glyph and other
    stray gutter punctuation are dropped."""
    col1, col2 = [], []
    for line in page:
        a = [w for w in line if w[0] < gutter and w[1] not in ("|", "!", "*")]
        b = [w for w in line if w[0] >= gutter and w[1] not in ("|", "!", "*")]
        if a:
            col1.append((a[0][0], _clean(" ".join(w[1] for w in a))))
        if b:
            col2.append((b[0][0], _clean(" ".join(w[1] for w in b))))
    return col1, col2


# --------------------------------------------------------------------------
# line grammar
# --------------------------------------------------------------------------

def _split_name_phrase(head: str):
    """From the name phrase before the page refs, return
    (headword, variants, forename, description).

    Fields are comma-separated.  field[0] is the headword.  The forename is the
    first following field that is a known given name (or, failing that, a lone
    capitalised token sitting immediately before the refs); capitalised fields
    before it are spelling variants; anything with a role word / lower case is a
    description."""
    fields = [f.strip(" .;:’'") for f in head.split(",")]
    fields = [f for f in fields if f]
    if not fields:
        return None, [], None, None
    headword = fields[0]
    rest = fields[1:]
    variants: list[str] = []
    forename = None
    desc_parts: list[str] = []
    fore_idx = None
    for i, f in enumerate(rest):
        if _is_forename(f.split()[0] if f.split() else f) and not _has_role(f):
            forename = f
            fore_idx = i
            break
    if fore_idx is None:
        # positional fallback: a single trailing capitalised token with no role
        for i, f in enumerate(rest):
            if _looks_proper(f) and not _has_role(f):
                forename = f
                fore_idx = i
                break
    for i, f in enumerate(rest):
        if i == fore_idx:
            continue
        if fore_idx is not None and i < fore_idx and _looks_proper(f):
            variants.append(f)
        else:
            desc_parts.append(f)
    description = ", ".join(desc_parts) or None
    return headword, variants, forename, description


def parse_flush_line(text: str, max_page: int):
    """Parse a flush-left HEADWORD line into a record dict (no sub_entries yet)."""
    text = _clean(text)
    rec = {"headword": None, "variants": [], "type": "person", "county": None,
           "forename": None, "description": None, "page_refs": [], "see": None,
           "see_also": [], "sub_entries": [], "raw": text}

    # 1) cross-reference ("... See Target.")
    see_targets = []
    sm = _SEE_RE.search(text)
    body = text
    if sm:
        also = bool(sm.group(1))
        # a cross-reference sentence ends at the first period; anything after it is
        # the NEXT entry that OCR merged onto this line ("...See Abingdon. Ades,")
        tail = sm.group(2).split(".")[0]
        body = text[:sm.start()]
        see_targets = [_clean(t).strip(" .;,") for t in re.split(r"[;,]|\band\b", tail)
                       if _clean(t) and _alpha(t)]
        if also:
            rec["see_also"] = see_targets
        else:
            rec["see"] = see_targets[0] if see_targets else None

    # 2) county marker -> place
    cm = _COUNTY_RE.search(body)
    if cm:
        rec["type"] = "place"
        rec["county"] = _clean(cm.group(1))

    # a place whose "co." sits at the line end wraps its county onto the runover
    # ("Pavingham, Pavenham, Pakenham, co." / "Bedford, 191."): mark it a place and
    # leave the county pending for the continuation line to fill.
    pend = None
    if not cm:
        pend = re.search(r"\bcos?[.:]\s*$", body.rstrip())
        if pend:
            rec["type"] = "place"
            rec["_county_pending"] = True

    # 3) refs (everything numeric after the name phrase)
    rec["page_refs"] = _extract_refs(body, max_page)

    # 4) name phrase = text before the first ref number / county / see
    cut = len(body)
    if cm:
        cut = min(cut, cm.start())
    if pend:
        cut = min(cut, pend.start())
    nm = _NUM_RE.search(body)
    if nm:
        cut = min(cut, nm.start())
    head = body[:cut].strip(" .,;:")

    if rec["type"] == "place":
        # place: headword + variant spellings (all leading proper tokens).
        # The printed inversion "Sandal, Great" is the place GREAT SANDAL —
        # the qualifier field REJOINS the headword and is never a variant
        # (treating it as one made 'Great' a spelling of Sandal, and the
        # person enrichment then minted 'John Great').
        from etl.locations import PLACE_QUALIFIERS
        fields = [f.strip(" .;:") for f in head.split(",") if f.strip(" .;:")]
        rec["headword"] = fields[0] if fields else _clean(head) or None
        quals = [f for f in fields[1:] if f.lower() in PLACE_QUALIFIERS]
        if quals and rec["headword"]:
            rec["headword"] = f"{quals[0]} {rec['headword']}"
        rec["variants"] = [f for f in fields[1:]
                           if _looks_proper(f) and f not in quals]
    else:
        hw, variants, forename, desc = _split_name_phrase(head)
        rec["headword"] = hw
        rec["variants"] = variants
        rec["forename"] = forename
        rec["description"] = desc
        # classify: pure cross-ref, subject heading, or person
        if rec["see"] and not rec["page_refs"] and not forename and not variants:
            rec["type"] = "cross_reference"
        elif forename is None and desc and not _looks_proper(head.split(",")[0]):
            rec["type"] = "subject"
        elif forename is None and desc and _has_role(desc):
            rec["type"] = "subject"
    if not rec["headword"]:
        rec["headword"] = _clean(head) or None
    return rec


def parse_sub_line(text: str, max_page: int):
    """Parse a ditto sub-entry line (surname inherited) -> a sub-entry dict."""
    text = _clean(text)
    sub = {"forename": None, "description": None, "page_refs": [], "see": None,
           "see_also": [], "raw": text}
    stripped = _strip_leader(text)
    sm = _SEE_RE.search(stripped)
    body = stripped
    if sm:
        tail = sm.group(2).split(".")[0]      # stop at the cross-ref's period
        body = stripped[:sm.start()]
        targets = [_clean(t).strip(" .;,") for t in re.split(r"[;,]|\band\b", tail)
                   if _clean(t) and _alpha(t)]
        if sm.group(1):
            sub["see_also"] = targets
        else:
            sub["see"] = targets[0] if targets else None
    sub["page_refs"] = _extract_refs(body, max_page)
    nm = _NUM_RE.search(body)
    namepart = body[:nm.start()] if nm else body
    fields = [f.strip(" .,;:’'") for f in namepart.split(",")]
    fields = [f for f in fields if f]
    for f in fields:
        first = f.split()[0] if f.split() else f
        if _is_forename(first) and not sub["forename"]:
            sub["forename"] = f if not _has_role(f) else first
            if _has_role(f):
                sub["description"] = _clean(f[len(first):]).strip(" ,") or sub["description"]
        elif _looks_proper(f) and not sub["forename"] and not _has_role(f):
            sub["forename"] = f
        else:
            sub["description"] = (sub["description"] + ", " + f) if sub["description"] else f
    return sub


# --------------------------------------------------------------------------
# column parse (the state machine)
# --------------------------------------------------------------------------

def _classify_line(x0: int, text: str, col_left: int, indent: int) -> str:
    """'continuation' | 'headword' | 'subentry' | 'skip'.

    The layout is a hanging indent.  A FLUSH-LEFT line opens a new logical entry:
    a clean capitalised first word => a new HEADWORD; a mangled ditto lead => a
    SUB-ENTRY of the current surname.  An INDENTED line is a runover of the
    previous page list (CONTINUATION) UNLESS it names a new forename — a deeply
    indented ditto ('----, Thomas, 316') — in which case it is a SUB-ENTRY."""
    t = text.strip()
    if not t or not re.search(r"[A-Za-z0-9]", t):
        return "skip"
    # 2+ rule glyphs BEFORE the first word are a mangled ditto dash ('= = Derwent'
    # for the printed '— — Derwent'): a sub-entry, whatever follows the run looks
    # like.  Test before stripping — the strip below erases the evidence.
    prefix = re.match(r"^[^A-Za-z0-9]*", t).group(0)
    if len(re.sub(r"[\s.,;:'’\"()]", "", prefix)) >= 2:
        return "subentry"
    lead = re.sub(r"^[^\w]+", "", t)            # drop any leading punctuation
    toks = lead.split()
    first = toks[0].strip(".,;:'’\"()»«-") if toks else ""
    first_l = _alpha(first).lower()
    # a pure page-number runover always continues the open entry
    if re.match(r"^\d", lead):
        return "continuation"
    if x0 >= col_left + indent:
        return "subentry" if first_l in _FORENAMES else "continuation"
    # flush-left
    if _looks_proper(first):
        return "headword"
    return "subentry"


# Abbreviations whose period is NOT an entry boundary (so 'St. Albans', 'co. Kent'
# and a forename initial 'J.' are never split apart).
_SPLIT_SAFE_ABBR = {"st", "co", "cos", "gt", "lt", "nr", "abbey", "see", "also"}


def split_entries(text: str) -> list[str]:
    """One printed index line holds one entry, but OCR sometimes merges two short
    print lines (a cross-reference and the next headword) into one.  Split at a
    period that ends a page list or a cross-reference and is followed by a new
    capitalised headword — while protecting 'St.'/'co.'/initials and never cutting
    inside a 'See ...' sentence.  A line with no such boundary is returned whole."""
    parts: list[str] = []
    start = 0
    for m in re.finditer(r"\.\s+(?=[A-Z])", text):
        left = text[start:m.start()]
        nxt = text[m.end():].split(maxsplit=1)[0] if text[m.end():] else ""
        last = left.split()[-1] if left.split() else ""
        if nxt in ("See", "also") or _alpha(last).lower() in _SPLIT_SAFE_ABBR:
            continue
        if re.fullmatch(r"[A-Z]", last.strip(".")):        # a forename initial
            continue
        # only split once the left part is itself a complete entry (has a page
        # number or a cross-reference), else it is just an abbreviation period
        if not (re.search(r"\d", left) or " See " in (" " + left + " ")):
            continue
        parts.append(text[start:m.end()].strip())
        start = m.end()
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    return parts or [text]


def parse_column(lines, max_page: int, provenance: dict):
    """Run the hanging-indent state machine over one column's (x0, text) lines."""
    if not lines:
        return []
    col_left = min(x0 for x0, _ in lines)
    indent = 55  # a runover sits at least this many px right of the flush edge
    out: list[dict] = []
    cur: dict | None = None      # current headword record
    cur_sub: dict | None = None  # current sub-entry accumulating refs

    def attach_refs(refs):
        if not refs:
            return
        target = cur_sub if cur_sub is not None else cur
        if target is not None:
            for r in refs:
                if r not in target["page_refs"]:
                    target["page_refs"].append(r)

    # expand OCR-merged lines: the first segment keeps its real x0; a segment split
    # off after it began as its own flush-left print line.
    seg_lines = []
    for x0, text in lines:
        segs = split_entries(text)
        for i, seg in enumerate(segs):
            seg_lines.append((x0 if i == 0 else col_left, seg))

    # rejoin words the printer hyphenated at a line break ('See Abing- / don.'):
    # the runover completes the previous line before any classification, else the
    # cross-reference target stays truncated ('Abing-') and the fragment line
    # parses as a bogus entry.  A lowercase continuation is a broken plain word
    # (drop the soft hyphen); an uppercase one continues a hyphenated compound
    # ('Newton-upon- / Derwent') and keeps it.  A break at the column's end
    # cannot be rejoined here and stays truncated (rare, flagged low-confidence).
    joined: list[list] = []
    for x0, text in seg_lines:
        if joined and re.search(r"[A-Za-z]-$", joined[-1][1].rstrip()) \
                and re.match(r"\s*[A-Za-z]", text):
            prev = joined[-1][1].rstrip()
            cont = text.lstrip()
            joined[-1][1] = prev[:-1] + cont if cont[0].islower() else prev + cont
            continue
        joined.append([x0, text])
    seg_lines = [(x0, t) for x0, t in joined]

    for x0, text in seg_lines:
        kind = _classify_line(x0, text, col_left, indent)
        if kind == "skip":
            continue
        if kind == "continuation":
            # a runover: append its refs to whatever entry is open.  If the entry
            # is a place whose "co." wrapped, its first proper word is the county.
            stripped = re.sub(r"^[^\w]+", "", text)
            if cur is not None and cur.get("_county_pending"):
                cmo = re.match(r"([A-Z][A-Za-z]+(?:\s+(?:Riding|[A-Z][a-z]+))?)",
                               stripped)
                if cmo:
                    cur["county"] = _clean(cmo.group(1))
                cur["_county_pending"] = False
            refs = _extract_refs(stripped, max_page)
            attach_refs(refs)
            continue
        if kind == "headword":
            if cur is not None:
                out.append(cur)
            cur = parse_flush_line(text, max_page)
            cur.update(provenance)
            cur_sub = None
            continue
        # subentry (ditto of current surname)
        if cur is None:
            # no headword yet (column opened mid-entry): treat as a headword best-effort
            cur = parse_flush_line(text, max_page)
            cur.update(provenance)
            cur_sub = None
            continue
        sub = parse_sub_line(text, max_page)
        if _sub_has_signal(sub):
            cur["sub_entries"].append(sub)
            cur_sub = sub
        # else: a pure leader-dot / gibberish line — drop it, keep cur_sub so a
        # following runover still attaches to the last real sub-entry.
    if cur is not None:
        out.append(cur)
    return out


def _sub_has_signal(sub: dict) -> bool:
    """A sub-entry is real if it names someone, cites a page, cross-references, or
    records a capacity.  A line with none of these is OCR leader-dot garbage."""
    return bool(sub["forename"] or sub["page_refs"] or sub["see"] or sub["see_also"]
                or (sub["description"] and _has_role(sub["description"])))


# --------------------------------------------------------------------------
# volume driver
# --------------------------------------------------------------------------

def _confidence(rec: dict) -> str:
    """A coarse per-record trust flag for triage/audit."""
    hw = rec.get("headword") or ""
    # a stray glyph inside the headword (»,digits,·) => a mangled ditto misread as
    # a headword, not a real one
    if re.search(r"[^A-Za-zÀ-ž .'’\-]", hw):
        return "low"
    if not _PROPER_RE.match(hw.split()[0] if hw.split() else hw):
        return "low"
    if rec["type"] in ("person", "place") and not rec["page_refs"] \
            and not rec["sub_entries"] and not rec["see"]:
        return "low"
    return "high"


def parse_index(identifier: str, cache_dir: str, leaves: list[int] | None = None,
                max_page: int = 4000, use_page_map: bool = True):
    """Parse a volume's general index -> list of headword records.

    Each record: headword, variants[], type, county, forename, description,
    page_refs[], see, see_also[], sub_entries[], plus provenance (leaf, printed
    page_number of the index page, column) and a confidence flag."""
    if leaves is None:
        leaves = detect_index_leaves(identifier, cache_dir)
    if not leaves:
        return [], leaves
    pmap = {}
    if use_page_map:
        try:
            pmap = page_map(identifier, cache_dir)
        except Exception:
            pmap = {}
    pages = [(leaf, _load_page(cache_dir, identifier, leaf)) for leaf in leaves]
    pages = [(leaf, pg) for leaf, pg in pages if pg]
    # These IA scans drift in scale from leaf to leaf (a leaf's left margin sits at
    # x=155 on one page, x=243 on another), so a single volume-wide gutter mis-splits
    # the off-scale leaves (a right-column headword bleeds into the left column).
    # Compute the gutter PER LEAF, using the volume-wide value only as a fallback for
    # a leaf too sparse to measure its own.
    global_gutter = column_gutter([pg for _, pg in pages])

    # Index page-refs point to BODY pages, which all precede the index itself, so the
    # first index page number is a hard ceiling — anything above it is a mangled
    # number, not a real reference.  Derive it from IA's page map when we have it.
    idx_pages = [pmap.get(l) for l in leaves if isinstance(pmap.get(l), int)]
    if idx_pages and min(idx_pages) > 50:
        max_page = min(max_page, min(idx_pages) - 1)

    records: list[dict] = []
    for leaf, page in pages:
        # drop the running-head line(s) and read the printed page number
        head_line = _running_head_text(page)
        printed = pmap.get(leaf)
        if printed is None:
            nums = _NUM_RE.findall(head_line)
            printed = int(nums[0]) if nums else None
        body = [line for line in page
                if not _INDEX_HEAD_RE.search(" ".join(w[1] for w in line))]
        gutter = column_gutter([body]) if len(body) >= 20 else global_gutter
        col1, col2 = split_columns(body, gutter)
        for coln, cl in ((1, col1), (2, col2)):
            prov = {"leaf": leaf, "page_number": printed, "column": coln,
                    "source_volume": identifier}
            records.extend(parse_column(cl, max_page, prov))

    for r in records:
        r.pop("_county_pending", None)      # internal wrap-completion flag
        r["confidence"] = _confidence(r)
    return records, leaves


def _spelling_shaped(v: str) -> bool:
    """Shaped like a printed name spelling: capitalised words (particles may be
    lower), no role/kin words, no digits or stray glyphs, 3+ letters.  Filters
    qualifier phrases ('prebend of') and OCR debris out of the variant sets."""
    if len(_alpha(v)) < 3 or _has_role(v):
        return False
    if re.search(r"[^A-Za-z'’ \-]", v):
        return False
    return all(t[:1].isupper() or _alpha(t).lower() in PARTICLE_TOKENS
               for t in v.split())


def variant_map(records: list[dict]) -> dict:
    """Fold the parsed index into a canonical -> {variants, see, counties} map,
    the artefact that powers name/place resolution.

    Two equivalence sources with DIFFERENT semantics.  Variant spellings printed
    on the headword line ('Reding, Redinges, Redingges') are the editors listing
    alternates of one name — trusted on shape alone (that keeps genuinely
    unlike medieval forms such as York's 'Everwyk').  A 'See X' cross-reference
    is NAVIGATION, not spelling: 'Bouthom. See York' files a street under its
    town.  A See headword therefore counts as a spelling of its target only
    when the two names share a phonetic skeleton ('Reding. See Reading') —
    search still crosses every See pair via name_xrefs, which harvests them
    all regardless of this gate."""
    canon: dict[str, dict] = {}

    def bucket(name):
        return canon.setdefault(name, {"variants": set(), "county": None,
                                       "type": None, "page_refs": set()})

    for r in records:
        hw = r.get("headword")
        if not hw:
            continue
        see = r.get("see")
        if r["type"] == "cross_reference" and see:
            if _spelling_shaped(hw) and \
                    skeleton(fold_name(hw)) == skeleton(fold_name(see)):
                bucket(see)["variants"].add(hw)
            continue
        b = bucket(hw)
        b["type"] = b["type"] or r["type"]
        b["county"] = b["county"] or r.get("county")
        for v in r.get("variants", []):
            if not _spelling_shaped(v):
                continue
            # a place "variant" opening with a forename is a sub-entry fragment
            # ('York, Edmund de, 512'), never a place spelling
            if r["type"] == "place" and _is_forename(v.split()[0]):
                continue
            b["variants"].add(v)
        for n in r.get("page_refs", []):
            b["page_refs"].add(n)
    # jsonify
    return {k: {"variants": sorted(v["variants"]), "county": v["county"],
                "type": v["type"], "page_refs": sorted(v["page_refs"])}
            for k, v in canon.items()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.aalt.index_parser", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("identifier")
    ap.add_argument("--cache", default="data/aalt/tess_cache")
    ap.add_argument("--leaves", help="explicit leaf range A-B (else auto-detect)")
    ap.add_argument("--out", help="write records JSON here")
    ap.add_argument("--variant-map", help="write the canonical->variant map JSON here")
    ap.add_argument("--max-page", type=int, default=4000)
    ap.add_argument("--sample", type=int, default=0)
    ap.add_argument("--no-page-map", action="store_true",
                    help="do not consult IA page_numbers.json (OCR heads only)")
    args = ap.parse_args(argv)

    leaves = None
    if args.leaves:
        a, b = args.leaves.split("-")
        leaves = list(range(int(a), int(b) + 1))
    records, leaves = parse_index(args.identifier, args.cache, leaves,
                                  args.max_page, not args.no_page_map)
    by_type = collections.Counter(r["type"] for r in records)
    conf = collections.Counter(r["confidence"] for r in records)
    subs = sum(len(r["sub_entries"]) for r in records)
    refs = sum(len(r["page_refs"]) for r in records) + \
        sum(len(s["page_refs"]) for r in records for s in r["sub_entries"])
    print(f"{args.identifier}: index leaves {leaves[0]}-{leaves[-1]} "
          f"({len(leaves)} leaves)", file=sys.stderr)
    print(f"  {len(records)} headword records, {subs} sub-entries, "
          f"{refs} page-refs", file=sys.stderr)
    print(f"  types: {dict(by_type)}", file=sys.stderr)
    print(f"  confidence: {dict(conf)}", file=sys.stderr)
    for r in records[:args.sample]:
        print(json.dumps(r, ensure_ascii=False)[:300], file=sys.stderr)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(records, f, ensure_ascii=False, indent=2)
        print(f"wrote {len(records)} records -> {args.out}")
    if args.variant_map:
        vm = variant_map(records)
        with open(args.variant_map, "w", encoding="utf-8") as f:
            json.dump(vm, f, ensure_ascii=False, indent=2)
        print(f"wrote {len(vm)} canonical heads -> {args.variant_map}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
