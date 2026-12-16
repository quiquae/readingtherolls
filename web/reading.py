"""The reading as a reader should meet it: the record, with the printed
page's furniture marked and folded away.

`entries.entry_text` is the reading as extracted and is never edited. What
the calendar page carried alongside the record -- a running head in capitals,
the printed page number, a "Membrane 12--cont." heading, the marginal place
of issue -- is recorded as spans in `entry_furniture` (etl.db), each one a
PROPOSAL a curator can veto. This turns those spans into markup so the view
can collapse them, which is what this project already does with a duplicate
reading: mark it, fold it, never delete it.

A span carries its own text as well as its offsets, and the offsets are
CHECKED here before anything is marked. If the reading has moved underneath
an annotation the annotation is ignored, so a stale span can never cut a
sentence in the wrong place.
"""
from __future__ import annotations

import re
import sqlite3

from etl.io import ACTIONABLE
from etl.textnorm import place_correction

from etl.twinwords import _WORD as _WORDS, align, one_for_one
from markupsafe import Markup, escape


def mark_furniture(text: str, spans) -> Markup:
    """`text` with each verified span wrapped for the view to fold away.

    `spans` are rows with span_start, span_end and span_text. Overlaps are
    resolved by taking the first, and a span whose offsets no longer hold is
    skipped rather than trusted.
    """
    if not text:
        return Markup("")
    good = []
    for s in spans or []:
        a, b = s["span_start"], s["span_end"]
        if 0 <= a < b <= len(text) and text[a:b] == s["span_text"]:
            good.append((a, b))
    if not good:
        return Markup("<p>") + escape(text) + Markup("</p>")

    good.sort()
    out, last = [], 0
    for a, b in good:
        if a < last:                      # overlapping: the first one wins
            continue
        out.append(escape(text[last:a]))
        out.append(Markup('<span class="pf" title="Printed on the page, not '
                          'part of the record">'))
        out.append(escape(text[a:b]))
        out.append(Markup("</span>"))
        last = b
    out.append(escape(text[last:]))
    return Markup("<p>") + Markup("").join(out) + Markup("</p>")


def furniture_count(text: str, spans) -> int:
    """How many spans actually hold against this reading."""
    if not text:
        return 0
    return sum(1 for s in (spans or [])
               if 0 <= s["span_start"] < s["span_end"] <= len(text)
               and text[s["span_start"]:s["span_end"]] == s["span_text"])


# ---------------------------------------------------------------------------
# the same furniture, in the lists

# THIRTEEN THOUSAND ANNOTATIONS THAT ONE PAGE READ. `mark_furniture` above was
# called from exactly one route, /entry, so a reading opened cleanly there and
# carried its running head everywhere else: in search results, on a person, on
# a place, on a tag, in a year. The owner's complaint was about the lists --
# "so many obvious problems still (search returning page furniture" -- which
# is the one place the marking never reached.
#
# A LIST SNIPPET IS NOT THE READING, so the offsets above cannot be used. It
# is either a prefix of the text or a fragment cut from the middle by FTS, and
# in the second case nothing knows where it began. What IS known is the exact
# string the furniture span holds for that entry, so the fragment is searched
# for that literal instead. The literal came out of this entry's own text, so
# a match is the same furniture and not a coincidence -- which is why this is
# keyed by slug and never applied across entries.
_MIN_LITERAL = 4          # shorter than this is not distinctive enough to mark

_PF_OPEN = ('<span class="pf" title="Printed on the page, not part of the'
            ' record">')



_TRAILING = ("\u2026", "...", "</mark>", " ", "\n")


def _prefix_at_end(literal: str, haystack: str) -> "tuple[int, str] | None":
    """(where, prefix): the longest leading part of `literal` that the
    haystack ENDS with, before any closing ellipsis, or None.

    Only ever a prefix of a string taken from this entry's own reading, and
    never shorter than the floor, so it cannot latch onto a common word; and
    only at the end, where a snippet or an act was cut inside the furniture.
    Taken anywhere, it folded the start of real words: an act's "Beckele"
    read "ele" under the furniture "Beckley", 70 words in 227 cases (the
    review of #524)."""
    end = len(haystack)
    moved = True
    while moved:
        moved = False
        for t in _TRAILING:
            if haystack[:end].endswith(t):
                end -= len(t)
                moved = True
    for n in range(len(literal) - 1, _MIN_LITERAL - 1, -1):
        head = literal[:n]
        if haystack[:end].endswith(head):
            return end - n, head
    return None


def fold_in_fragment(fragment, spans) -> Markup:
    """A list snippet with this entry's own furniture marked, by literal.

    `fragment` may be plain text or Markup that already carries `<mark>` from
    the search highlighter; either way it is escaped exactly once and the
    furniture literal is escaped the same way before it is looked for, so a
    span containing an ampersand still matches.

    A literal that is not found is simply not marked. This never removes
    anything and never fails a page: a fragment that begins mid-furniture is
    left as it is rather than guessed at.
    """
    if not fragment:
        return Markup("")
    out = fragment if hasattr(fragment, "__html__") else escape(fragment)
    out = str(out)
    # longest first, so a head band is marked before a bare number inside it
    for s in sorted(spans or [], key=lambda s: -len(s["span_text"] or "")):
        lit = str(escape((s["span_text"] or "").strip()))
        if len(lit) < _MIN_LITERAL:
            continue
        at = out.find(lit)
        if at < 0:
            # THE CUT OFTEN LANDS INSIDE THE FURNITURE, and that is exactly
            # when the snippet looks worst. A person page showed
            # "Windsor. Jan. 16, Windsor. 42 HENRY III. 419 Membrane 2-cont..."
            # where the truncation had replaced the band's final stop with an
            # ellipsis, so the whole literal no longer matched and none of it
            # was folded. A PREFIX of the literal at the cut is still this
            # entry's own furniture, so the longest one there is taken.
            found = _prefix_at_end(lit, out)
            if found is None:
                continue
            at, lit = found
        # not inside a span this function already opened
        before = out[:at]
        if before.count(_PF_OPEN) > before.count("</span>"):
            continue
        out = out[:at] + _PF_OPEN + lit + "</span>" + out[at + len(lit):]
    return Markup(out)


def mark_act(text: str, marks, links) -> Markup:
    """An act with its furniture folded, its corrections shown and its links
    drawn, in one pass by offset, as mark_reading draws the reading. `marks`
    are fixed_marks' (start, end, now) in the act's own offsets; the caller
    drops a link touching one."""
    every = sorted(list(marks)
                   + [(d["start"], d["end"], d) for d in links
                      if 0 <= d["start"] < d["end"] <= len(text)
                      and text[d["start"]:d["end"]] == d["surface"]],
                   key=lambda m: (m[0], m[1]))
    out, last = [], 0
    for a, b, now in every:
        if a < last:
            continue
        out.append(escape(text[last:a]))
        if isinstance(now, dict):
            out.append(Markup('<a href="{}">{}</a>').format(now["href"], text[a:b]))
        elif now is None:
            out.append(Markup(_PF_OPEN) + escape(text[a:b]) + Markup("</span>"))
        else:
            out.append(Markup(_FIX.format(was=escape(text[a:b]))) + escape(now)
                       + Markup("</span>"))
        last = b
    out.append(escape(text[last:]))
    return Markup("").join(out)


# LOADED ONCE PER WORKER, because a list of fifty rows must not become fifty
# queries. 13,169 of 584,660 entries carry any furniture at all, so the whole
# index is a few hundred kilobytes and a lookup on the other 97.7% is a dict
# miss. The corpus is read-only to this process and a corpus swap restarts
# the unit, so there is nothing to invalidate -- the same reasoning the
# families index already runs on.
_INDEX: dict = {"by_slug": None}


def furniture_index(conn=None) -> dict:
    """Every proposed or confirmed span, keyed by entry slug."""
    if _INDEX["by_slug"] is not None:
        return _INDEX["by_slug"]
    idx: dict = {}
    own = None
    try:
        if conn is None:
            from .config import resolve_db_path
            from .db import connect
            own = conn = connect(resolve_db_path())
        for slug, txt in conn.execute(
                "SELECT entry_slug, span_text FROM entry_furniture"
                " WHERE status IN ('proposed','confirmed')"
                "   AND span_text IS NOT NULL AND span_text <> ''"):
            idx.setdefault(slug, []).append({"span_text": txt})
    except Exception:
        # a corpus built before the table existed, or no database to open:
        # the lists simply show what they always showed
        idx = {}
    finally:
        if own is not None:
            try:
                own.close()
            except Exception:
                pass
    _INDEX["by_slug"] = idx
    return idx


def fold_pf(fragment, slug, conn=None) -> Markup:
    """A list snippet with this entry's furniture marked. The lists' entry
    point: `{{ e.snippet | fold_pf(e.slug) }}`."""
    if not slug:
        return fragment if hasattr(fragment, "__html__") else escape(
            fragment or "")
    spans = furniture_index(conn).get(slug)
    if not spans:
        return fragment if hasattr(fragment, "__html__") else escape(
            fragment or "")
    return fold_in_fragment(fragment, spans)


def without_furniture(text: str, spans) -> str:
    """The reading with its verified furniture spans taken out, FOR A SUMMARY.

    READ THIS BEFORE CALLING IT ANYWHERE ELSE. On 2026-09-23 a pass took page
    furniture out of 12,681 rows of `entries.entry_text` and cost a day to put
    back, with up to 322 readings left with no original on file. The rule that
    came out of it is absolute and unchanged: the reading is MARKED, never
    edited, and nothing here writes to the database.

    A meta description is not the reading. It is a sentence about the page,
    the site composes it, and no one is quoting it as the record -- so
    furniture in it is simply wrong, where furniture in the reading is the
    roll's own page faithfully carried. 7,779 of the 13,233 entries with a
    span have it inside the first 200 characters, which is the whole
    description, and one of them IS the description:
    "54 HENRY III. 143 1 2T0 Membrane 8 - cont."

    Spans are checked against the text exactly as `mark_furniture` checks
    them, so an annotation that no longer holds is ignored rather than
    trusted to cut in the right place.
    """
    if not text:
        return ""
    good = sorted(
        (s["span_start"], s["span_end"]) for s in (spans or [])
        if 0 <= s["span_start"] < s["span_end"] <= len(text)
        and text[s["span_start"]:s["span_end"]] == s["span_text"])
    if not good:
        return text
    out, last = [], 0
    for a, b in good:
        if a < last:                        # overlapping: the first one wins
            continue
        out.append(text[last:a])
        last = b
    out.append(text[last:])
    return " ".join("".join(out).split())


# ------------------------------------------------------- the other reading ---
# 92,327 entries are a second scan of a writ this corpus already holds, and
# the link between the two was ONE-WAY: the second reading named the copy the
# site counts, and the canonical page -- the one a reader lands on and cites --
# said nothing at all. So a word one scan read wrong and the other read right
# sat on the cited page with nothing pointing at the reading that has it:
# /entry/papal-ia_calendarofentrie02lond-02797 prints "CJoyne" where its twin
# prints "Cloyne", which the corpus holds 379 times.
#
# Nothing here edits a reading or ranks one above the other. Decision 1 holds:
# both stand, one is marked, neither is deleted. This only says the other
# exists and names the single words the two disagree on.

def the_other_reading(conn, entry_id: int, text: str = "") -> dict | None:
    """The second scan of this writ, which side this entry is, and the words.

    `differences` is one (this reading, the other reading) pair per word the
    two scans read differently where they otherwise agree -- a dropped or
    added word is left alone, because that is a reading of a different length
    and not a word to judge. The whole list is given (the worst pair in the
    corpus disagrees on 45 words); the page states the count beside any it
    does not print.

    ONE ALIGNMENT PER PAIR, the primary reading first on BOTH pages.
    SequenceMatcher is not symmetric: aligned from each page's own side, 85
    of the 92,327 pairs named different words on their two pages, and
    `close-ia_closerollsreign00britgoog-00435` none on one and one on the
    other. Primary first is also the order `etl.twinwords.propose` reads a
    pair in, so the page and the ledger name the same words.

    `differs` says what the page may claim where no word is listed. Measured
    over every pair on 2026-11-06: 29,012 are the same text, 12,527 the same
    words with other figures, stops, capitals or single letters (`marks`),
    and 12,115 differ in words no one-for-one substitution covers (`words`).
    Calling all 53,654 "word for word" agreement told 24,642 canonical pages
    something untrue. `also` is the same question where words ARE listed:
    12,301 of the 36,413 pairs with one to four, and 1,496 of the 2,260 with
    more, differ beyond them as well (the review of 2026-11-06), and a list
    that stops there reads as the whole difference.

    `sentence` is what the page prints, its subject named: "It reads" on a
    second reading's page read as the page itself speaking, backwards.
    """
    row = conn.execute("SELECT stable_id, is_primary FROM entry_identity"
                       " WHERE entry_id = ?", (entry_id,)).fetchone()
    if not row:
        return None
    # ONE other reading: `etl.verify.check_a_writ_is_read_at_most_twice`
    # fails a build in which a stable id names three, or a pair two primaries.
    other = conn.execute(
        "SELECT e.slug, e.entry_text FROM entry_identity ei"
        " JOIN entries e ON e.id = ei.entry_id"
        " WHERE ei.stable_id = ? AND ei.entry_id <> ?",
        (row["stable_id"], entry_id)).fetchone()
    if not other:
        return None
    out = {"slug": other["slug"], "is_primary": bool(row["is_primary"]),
           "differences": [], "differs": None, "also": None, "sentence": ""}
    theirs = other["entry_text"]
    if text and theirs:
        first, second = (text, theirs) if out["is_primary"] else (theirs, text)
        wa, wb, ops = align(first, second)
        pairs = [(wa[op[1]], wb[op[3]]) for op in ops if one_for_one(op)]
        if not out["is_primary"]:
            pairs = [(b, a) for a, b in pairs]
        out["differences"] = [{"mine": a, "theirs": b} for a, b in pairs]
        if pairs:
            out["also"] = _also(first, second, wa, wb, ops)
        else:
            out["differs"] = _how_they_differ(text, theirs)
        out["sentence"] = _sentence(out)
    return out


#: how many differing words the sentence names; the count is stated beside
#: any it does not, and the other scan is one click away.
INLINE = 4
_MARKS = "figures, punctuation, capitals or single letters"


def _how_they_differ(a: str, b: str) -> str:
    """'nothing', 'marks' or 'words', for a pair no substitution separates."""
    if a.split() == b.split():
        return "nothing"
    if ([w.lower() for w in _WORDS.findall(a)]
            == [w.lower() for w in _WORDS.findall(b)]):
        return "marks"
    return "words"


def _also(a: str, b: str, wa, wb, ops) -> str | None:
    """What a pair with listed words differs in besides them, or None."""
    capitals = False
    for op in ops:
        tag, i1, i2, j1, j2 = op
        if tag == "equal":
            capitals = capitals or wa[i1:i2] != wb[j1:j2]
        elif not one_for_one(op):
            return "words"
    if capitals or _WORDS.sub(" ", a).split() != _WORDS.sub(" ", b).split():
        return "marks"
    return None


def _sentence(out: dict) -> str:
    """The sentence the page prints about the other scan, subject named."""
    ds = out["differences"]
    if not ds:
        return {"nothing": "The two agree word for word.",
                "marks": f"The two differ only in {_MARKS}.",
                "words": "The two differ in words this page does not list.",
                }.get(out["differs"], "")
    who = "The other scan" if out["is_primary"] else "The copy this site counts"
    named = ", ".join(f"{d['theirs']} for {d['mine']}" for d in ds[:INLINE])
    if len(ds) <= INLINE:
        said = f"{who} reads {named}."
    else:
        said = f"{who} reads {len(ds)} words differently, among them {named}."
    if out["also"] == "words":
        said += " The two also differ in words this page does not list."
    elif out["also"] == "marks":
        said += f" The two also differ in {_MARKS}."
    return said


# ------------------------------------------------------- the corrections ---
# A word the scan read badly and the trained model read again, confirmed in
# data/aalt/uncertain_word_rereads.csv. `entry_text` is NEVER edited and no
# reading is deleted (decision 1): the correction is shown HERE, at view
# time, with the scan's own word kept beside it, so one cell in the ledger
# undoes it and the record on disk is the record that was read.
#
# The hard part is not showing it, it is LOCATING it. The ledger keys a
# correction by (identifier, leaf, line, was) and rendering needs an offset
# into the text, which is a different coordinate system. So it is found by
# searching, and -- as with furniture -- a correction that cannot be placed
# beyond doubt is skipped rather than guessed at: marking the wrong word as
# corrected is worse than marking none.

_FIX = ('<span class="fix" title="The scan reads &quot;{was}&quot;; the'
        ' trained model reads this, and the corpus agrees">')


MUFI_QUE = "\ue8bf"


def catmus_pages(conn, entry_id: int) -> list[dict]:
    """The page or pages CATMuS read that this entry was placed on, in leaf
    order, with how it was placed (`etl.catmuspages`); [] for an entry placed
    on none, and for a corpus built before the layer existed."""
    try:
        rows = conn.execute(
            "SELECT p.leaf, p.text, p.model, l.how FROM entry_catmus_pages l"
            " JOIN catmus_pages p ON p.volume_id = l.volume_id AND p.leaf = l.leaf"
            " WHERE l.entry_id = ? ORDER BY p.leaf", (entry_id,)).fetchall()
    except sqlite3.Error:
        return []
    out = []
    for leaf, text, model, how in rows:
        doi = re.search(r",? doi (10\.\S+)$", model or "")
        # One line per printed line; the blank lines between kraken's text
        # regions are the segmentation's, not the print's. MUFI's private-use
        # que (U+E8BF, q ligated with final et) has no glyph in any font the
        # site names: it is shown as q and U+A76B, its standard spelling.
        text = re.sub(r"\n(?:[ \t]*\n)+", "\n", (text or "").strip())
        text = text.replace(MUFI_QUE, "q\ua76b")
        out.append({"leaf": leaf, "text": text, "how": how,
                    "model": model[:doi.start()] if doi else model,
                    "doi": doi.group(1) if doi else None})
    return out


def mark_corrections(text: str, rows) -> Markup:
    """`text` with each confirmed correction shown in place.

    `rows` are ledger rows carrying `was`, `now` and optionally
    `line_before`. Overlaps resolve as furniture's do: the first wins.
    """
    if not text:
        return Markup("")
    placed = []
    for r in rows or []:
        was, now = (r.get("was") or ""), (r.get("now") or "")
        if not was or not now or was == now:
            continue
        at = place_correction(text, was, r.get("line_before") or "")
        if at >= 0:
            placed.append((at, at + len(was), was, now))
    if not placed:
        return escape(text)
    placed.sort()
    out, last = [], 0
    for a, b, was, now in placed:
        if a < last:
            continue
        out.append(escape(text[last:a]))
        out.append(Markup(_FIX.format(was=escape(was))))
        out.append(escape(now))
        out.append(Markup("</span>"))
        last = b
    out.append(escape(text[last:]))
    return Markup("").join(out)


def fixed_marks(text: str, spans, corrections=None) -> list:
    """(start, end, now) of what the reading marks before any link: each
    furniture span whose offsets still hold its text (now None), and each
    confirmed correction placed in it (now the word it reads)."""
    marks = []
    for s in spans or []:
        a, b = s["span_start"], s["span_end"]
        if 0 <= a < b <= len(text) and text[a:b] == s["span_text"]:
            marks.append((a, b, None))
    for r in corrections or []:
        was, now = (r.get("was") or ""), (r.get("now") or "")
        if not was or not now or was == now:
            continue
        at = place_correction(text, was, r.get("line_before") or "")
        if at >= 0:
            marks.append((at, at + len(was), now))
    return marks


def links_clear_of(links, marks) -> list:
    """The links touching no mark: furniture and corrections win."""
    return [d for d in links
            if not any(d["start"] < y and x < d["end"] for x, y, _ in marks)]


def mark_reading(text: str, spans, corrections=None, links=None) -> Markup:
    """The reading with its furniture folded AND its corrections shown.

    ONE PASS, because the two cannot be layered. `mark_furniture` escapes
    and wraps, so marking corrections first would escape their markup; and
    correcting the text first would move every furniture offset off its
    span. Both span sets are offsets into the SAME original string, so they
    are merged and written out together.

    With no corrections this is `mark_furniture`, byte for byte, which is
    what lets it be wired to the page before any row is confirmed.

    `links` (web.inline): dicts with start, end, surface and href. A link is
    marked only where its offsets still hold its surface and it touches no
    furniture span or correction, which win. With no links the output is
    unchanged, byte for byte.
    """
    if not text:
        return Markup("")
    marks = fixed_marks(text, spans, corrections)
    fixed = [(a, b) for a, b, _ in marks]
    for ln in links or []:
        a, b = ln["start"], ln["end"]
        if not (0 <= a < b <= len(text)) or text[a:b] != ln["surface"]:
            continue
        if any(a < y and x < b for x, y in fixed):
            continue
        marks.append((a, b, ln))
    if not marks:
        return Markup("<p>") + escape(text) + Markup("</p>")
    # Sort on the OFFSETS only. The list mixes (a, b, None) furniture with
    # (a, b, str) corrections, and a tuple comparison reaches the third
    # element whenever the first two tie -- a furniture span and a placed
    # correction at the same offsets raised TypeError, an unhandled 500 on
    # the site's most-cited page. 5,119 of 13,678 furniture spans are a
    # single word, which is the shape that ties.
    marks.sort(key=lambda m: (m[0], m[1]))
    out, last = [], 0
    for a, b, now in marks:
        if a < last:                      # overlapping: the first one wins
            continue
        out.append(escape(text[last:a]))
        if isinstance(now, dict):         # an office or place, web.inline
            out.append(Markup('<a href="{}">{}</a>').format(now["href"], text[a:b]))
            last = b
            continue
        if now is None:
            out.append(Markup('<span class="pf" title="Printed on the page, '
                              'not part of the record">'))
            out.append(escape(text[a:b]))
        else:
            out.append(Markup(_FIX.format(was=escape(text[a:b]))))
            out.append(escape(now))
        out.append(Markup("</span>"))
        last = b
    out.append(escape(text[last:]))
    return Markup("<p>") + Markup("").join(out) + Markup("</p>")


# The confirmed corrections, read once from the ledger and cached. It is a
# curated CSV of a few hundred rows, not corpus data: no reader should pay
# a query for it, and a rebuild does not touch it.
_LEDGERS: dict = {}                     # filename -> (stamp, {slug: [row, ...]})
LEDGER_CSV = "uncertain_word_rereads.csv"
MEMBRANE_CSV = "fine_rolls_project_membranes.csv"


def _ledger_path(name: str = LEDGER_CSV) -> str:
    """Through web.curate, which honours ROLLS_AALT_DIR. A CWD-relative
    literal would read one file while the curate page wrote another."""
    from web import curate
    return str(curate.decisions_dir() / name)


def _actionable_by_slug(name: str) -> dict:
    """Every ACTIONABLE row of one decision file, grouped by entry.

    KEYED ON THE FILE'S OWN STAMP, not cached for the life of the process.
    A row confirmed in the curate UI reaches the next request, and two
    workers cannot diverge -- which is how every other web reader of a
    curated file here is written, and web.curate._stamp says why.
    """
    import collections
    import csv
    import os
    path = _ledger_path(name)
    try:
        st = os.stat(path)
        stamp = (path, st.st_mtime_ns, st.st_size)
    except OSError:
        stamp = (path, 0, 0)
    held = _LEDGERS.get(name)
    if held is None or held[0] != stamp:
        got = collections.defaultdict(list)
        if stamp[2]:
            # utf-8-sig: a spreadsheet save leaves a BOM and every row would
            # key under "".
            with open(path, newline="", encoding="utf-8-sig") as fh:
                for r in csv.DictReader(fh):
                    # ACTIONABLE: a human's `confirmed` AND a pass's
                    # `acted`. etl.io keeps the two words distinct so the
                    # file shows which rows a person has been through; both
                    # act, so both reach a reader.
                    if (r.get("status") or "").strip().lower() in ACTIONABLE:
                        got[r.get("entry_slug") or ""].append(r)
        held = (stamp, dict(got))
        _LEDGERS[name] = held
    return held[1]


def corrections_for(slug: str) -> list:
    """Every CONFIRMED correction for one entry. Proposed rows are not shown:
    a machine judgement no one has disposed of changes nothing a reader sees
    (decision 5)."""
    return _actionable_by_slug(LEDGER_CSV).get(slug, [])


def membrane_elsewhere(slug: str) -> dict:
    """Where this entry's MEMBRANE is calendared in full, or {}.

    The printed Excerpta these Latin entries were read from prints extracts,
    so the Henry III Fine Rolls Project's calendar of the same membrane holds
    acts this corpus does not, and in another language. The claim is the
    membrane and never the act: entry-to-entry matching was measured and
    fails (positional 5 of 322 membranes, by name 1.8%), because the Excerpta
    is a selection and the OCR mangles the proper names that would join them.
    """
    rows = _actionable_by_slug(MEMBRANE_CSV).get(slug, [])
    return rows[0] if rows else {}
