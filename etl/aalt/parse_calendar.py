"""Parse OCR'd Calendar of Patent Rolls volumes (archive.org djvu.txt) into
structured entries — the gap-filling counterpart to etl.build's REF parser.

Why this exists
---------------
the reference edition only digitised the Calendar of Patent Rolls, Edward III
through vol 5 (to 1343). Vols 6-16 (1343-1377) are public-domain print, scanned
on archive.org with a full OCR text layer. This module turns that text into the
same shape as the REF `entries` so it can feed the corpus as a second source.

Pilot scope
-----------
The Google-digitised volumes (identifiers ending ``changoog`` / ``offigoog``)
linearise cleanly: each entry opens with its issuing **date** inline, membrane
sections are marked (``Membrane 44``), warranty notes (``By K.``, ``By p.s.``)
close entries, and an act verb (``Pardon``, ``Grant``, ``Inspeximus``) leads
them. So we segment straight from ``_djvu.txt`` — no ABBYY coordinate layer.
(The HMSO ``grea`` scans dump the marginal date/place column separately and
WOULD need coordinates; out of scope for the pilot.)

What is reliable vs. best-effort (honesty — see docs/FEDERATION.md §10):
  * reliable: entry segmentation, issuing date, regnal->calendar year, membrane,
    act type, warranty, entry text.
  * best-effort: the issuing PLACE (the print marginal column inlines at a
    variable offset; flagged low-confidence, left for the geocoder downstream).

This is a PILOT parser: it proves text->structured-entries on 2 verified
volumes. It does not yet load the DB (that needs the source-agnostic schema
migration, docs/PROMPT_OCR_MIGRATION.md Phase 0).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

from etl import jdate
from etl.dates import MONTH_ALT, month_number
from etl.relations import TITLE_WORDS
from etl.urls import ia_details
from etl.parsing import REGNAL_KING_ALT
from etl.aalt.reigns import (covers_year, regnal_start, reign_switches,
                             reign_year, seed_reign)
from etl import itemtypes
from etl.itemtypes import BOUNDARY_RE, TYPE_LABELS

# An entry opens with a date token: "Jan. 30." / "May 1." / "Sept. 12."
_DATE_RE = re.compile(rf"\b({MONTH_ALT})\.?\s+(\d{{1,2}})\.", re.I)
# Membrane section headers: "Membrane 44", "Membrane 44 — cont."
_MEMBRANE_RE = re.compile(r"Membrane\s+(\d+\s*d?)", re.I)
# Running header carrying the regnal year: "22 EDWARD III", "1 EDWARD I",
# "56 HENRY III". Here we need the regnal NUMBER; the king on the same head is
# read separately by etl.aalt.reigns, because the caller's reign is only the
# volume's first one. King alternation (incl. OCR variants) is shared from
# etl.parsing so every parser recognizes the same kings.
_REGNAL_RE = re.compile(rf"\b(\d{{1,2}})\s+{REGNAL_KING_ALT}\b")
# The SAME head prints the calendar year of the page beside the regnal number
# -- "36 EDWARD HI.— PARTI. 1361. MEMBRANE37." -- and this parser read only the
# first of the two. One misread digit then governed every entry to the next
# head: measured 2026-09-29, 391 of the 474 entries dated outside their own
# volume's printed years sit under a head the same line of print refutes, in
# runs of 15, 23, 62 and 128. The year is the better witness of the two, and
# not because it is preferred: it has four digits, so a misread one usually
# lands outside the reign and can be caught, where a misread 2-digit regnal
# number lands on another year of the same king and cannot.
_HEAD_YEAR_RE = re.compile(
    rf"\b\d{{1,2}}\s+{REGNAL_KING_ALT}\b(.{{0,40}}?)\b(1[0-5]\d\d)\b", re.S)
# What tells a head from a sentence. A head carries nothing between the king
# and the year but roman numerals, "PART" and a page number, so an ordinary
# lowercase word there means the two numbers were never on one line. Measured
# over the 5,098 heads in this corpus that print both, every gap is furniture:
# " III. 249 ", " m. 247 ", " in. 15 ", " I1. Panr 1. 281 ".
_HEAD_PROSE_RE = re.compile(r"[a-z]{4,}")
# Warranty notes that typically close an entry.
_WARRANTY_RE = re.compile(r"\bBy (?:K\.|p\.s\.|the [Kk]ing|bill|fine|writ)")

# ---------------------------------------------------------------------------
# Cutting one dated block into the enrolments printed inside it.
#
# A dated block runs from one marginal date to the next, and the Close Rolls
# print RECOGNISANCES in runs underneath a single date: a page of them carries
# one dateline and a dozen acts. Nothing in this module knew that, so the whole
# run arrived as one entry. The owner found one holding nine separate acts,
# two membranes and the page's own running head, and said "WAY too long
# (can't we split up?)".
#
# Measured over the English calendar volumes, on entries longer than 600
# characters: 2,361 Close Roll entries hold two or more recognisances, hiding
# 5,618 further acts, and 2,087 entries across Close, Patent and Fine run
# straight through an interior MEMBRANE heading, hiding 2,543 more. 8,161 acts
# in all, none of them reachable and none long enough for
# `etl.verify.check_no_entry_is_a_book` to see: the entry the owner opened is
# 2,298 characters, and that check fires at 30,800.

# "MEMBRANE 11d." mid-block. This is the hardest boundary in the whole edition
# and the cheapest to honour: the roll has physically changed membrane, so
# nothing can span it. It is matched by SHAPE and not by a literal, because the
# scanner reliably reads the numeral as letters — the owner's own entry says
# "MEMBRANE lld." for 11d, and "m.d." arrives as "md".
_MEMBRANE_BREAK_RE = re.compile(
    r"\bMEMBRANE\s+(\d{1,3}|[lI|]{1,3})\s*\.?\s*(d)?\s*\.?", re.I)
# Page furniture printed into the text by the scanner: the running head, and
# the marker that says this membrane is continued from the page before. Neither
# is content and neither is an act. The head is matched loosely because it is
# the single most damaged line on any of these pages ("CALfc:NDAK OV PATENT
# UOLLS." is one real reading of it).
_FURNITURE_RE = re.compile(
    r"CAL\w{0,3}[:.]?\w{0,3}[NKR]\w{0,3}[AD][KRB]?\s+O[VF]\s+"
    r"(?:CLOSE|PATENT|FINE|CHARTER|LIBERATE)\s+\w{0,3}O\w{0,3}LS\.?"
    r"|\bMembrane\s+\d{1,3}\s*d?\s*[—–-]\s*cont\.?", re.I)
# The other half of the continuation marker, left behind when the scanner puts
# the membrane number and the "cont." on separate lines ("MEMBRANE 12" ...
# "cont. —"). Stripped from the FRONT of a piece only, so a "cont." inside a
# sentence is untouched.
_CONT_LEAD_RE = re.compile(r"^\W*(?:—|–|-)?\s*cont(?:inued)?\.?\s*(?:—|–|-)?\s*",
                           re.I)
# The recognisance formula, which is a whole enrolment on its own: "Thomas le
# Latimer, of Wardon, acknowledges that he owes to John de Weston 50 marks; to
# be levied, in default of payment, of his lands and chattels in co. Bedford."
# One subject or several ("acknowledge that they owe"), so both numbers.
_RECOGNISANCE_RE = re.compile(
    r"\backnowledges?\s+that\s+(?:he|she|they)\s+owes?\s+to\b", re.I)
# How far back from the formula its subject may begin. The subject is a name
# and sometimes a style ("Roger de Mortuo Mari of Chirk, Walter Hakelutel,
# Thomas de Roshale, Hugh de Croft, and Philip Aphowel acknowledge that they
# owe") — measured over the 2,361 Close Roll entries that hold more than one,
# the longest subject is 138 characters. Past that the sentence before is a
# different act and cutting there would tear it in half, so the formula is
# left where it is and the block stays whole.
_SUBJECT_REACH = 150
# "Enrolment of release from John Russel ... Dated at Stokwell, on Thursday
# before the feast of Simon and Jude, 2 Edward III." A different kind of act
# from a recognisance and printed in the same runs, and unlike a recognisance
# it names itself FIRST, so the cut is made at the formula and not in front of
# it. It is kept here rather than added to `etl.itemtypes.BOUNDARY_RE`, which
# `etl.enrich` shares with the the reference edition text: this is a Close
# Rolls calendar's own printing convention, and widening the shared vocabulary
# would re-cut a corpus this reader never touched.
_ENROLMENT_RE = re.compile(
    r"\bEnrol(?:ment|ments|ement)\s+of\s+(?:a\s+)?"
    r"(?:release|grant|quitclaim|deed|charter|indenture|acquittance|"
    r"letters|memorandum|fine|bond|obligation|statute|recognisance)", re.I)
# A full stop that ends a sentence rather than an abbreviation. `re` has no
# variable-width lookbehind, so the word in front of each stop is checked
# against this instead. "co." and "cos." are what matter: every recognisance
# ends "in co. Bedford." and a naive sentence split cuts inside the county.
_ABBREV = {"co", "cos", "st", "s", "d", "l", "m", "c", "kt", "esq", "jun",
           "sen", "viz", "no", "mr", "sir", "&c", "ac", "p", "q", "r", "w"}
_SENTENCE_END_RE = re.compile(r"\.\s+(?=[A-Z])")
# A note the clerk wrote BESIDE an act, not an act of its own: what became of
# the recognisance above it. `etl.itemtypes._NOT_A_BOUNDARY` already refuses to
# cut on "note" for the same reason — cutting there tears the annotation off
# the act it annotates, and on its own it names nobody and enrols nothing.
_MARGINALIA_RE = re.compile(
    r"^\W{0,4}(?:m\.?\s?d\.?\s+)?(?:"
    r"sent\s+to\s+the\s+(?:exchequer|treasur)"
    r"|the\s+chancellor\s+received"
    r"|cancelled?\s+on\s+payment"
    r"|vacated?\b|irrotulatur\b|satisfied\b"
    r")", re.I)
# A piece shorter than this that matches nothing but a marginal note is one.
# Longer than this it carries a clause of its own and is kept as it stands.
MARGINALIA_CHARS = 160


def _membrane_number(digits: str, dorse: str | None) -> str:
    """"lld" -> "11d". A membrane is numbered, so a letter in its number is the
    scanner's reading of a numeral and not a membrane called ell. Only the two
    substitutions that are actually this glyph are made, and nothing else is
    touched, so a number this cannot read stays as it was printed."""
    return _clean(digits.translate(str.maketrans("lI|", "111")) + (dorse or ""))


def _sentence_starts(text: str) -> list:
    """Every position a new sentence begins at, abbreviations excluded."""
    out = []
    for m in _SENTENCE_END_RE.finditer(text):
        word = re.split(r"[\s(\[]", text[:m.start()])[-1].lower().strip("',;:")
        if word and word not in _ABBREV and not re.fullmatch(r"[A-Za-z]", word):
            out.append(m.end())
    return out


def split_enrolments(text: str, membrane: str | None = None) -> list:
    """[(act text, membrane it belongs to)] for one dated block.

    Two boundaries, and both are printed on the page rather than inferred:

      * an interior MEMBRANE heading, which is a fact about the roll. The
        heading itself is furniture and is dropped, and everything after it
        carries the new membrane, so a reader is told which skin each act was
        enrolled on instead of being given the block's first one for all of it.
      * the opening of a recognisance, which is a self-contained formula.
        The cut is made at the SENTENCE START in front of the formula, so the
        subject stays with its own act; if no sentence begins within
        `_SUBJECT_REACH` the formula is left alone and nothing is cut, because
        the alternative is a boundary the page does not have.

    A marginal note is folded into the act above it rather than standing as one
    ("Sent to the exchequer.", "The chancellor received [the recognisance]."),
    which is what it is: the clerk recording what became of that recognisance.

    Nothing here reads a date. Every piece keeps the block's own, because the
    dateline these acts share is the one printed above the run; the release at
    the end of the owner's entry carries "Dated at Stokwell ... 2 Edward III"
    in its own words, and spreading that date over the recognisances in front
    of it would be inventing seven."""
    pieces = []
    at, memb = 0, membrane
    for m in _MEMBRANE_BREAK_RE.finditer(text):
        if m.start() < 40 and not pieces:
            at = max(at, m.end())        # the block's own opening heading
            memb = _membrane_number(m.group(1), m.group(2))
            continue
        head = text[at:m.start()].strip()
        if head:
            pieces.append((head, memb))
        at = m.end()
        memb = _membrane_number(m.group(1), m.group(2))
    tail = text[at:].strip()
    if tail:
        pieces.append((tail, memb))

    out = []
    for body, memb in pieces:
        cuts = [0]
        starts = _sentence_starts(body)
        for r in _RECOGNISANCE_RE.finditer(body):
            near = [s for s in starts if 0 < s <= r.start()
                    and r.start() - s <= _SUBJECT_REACH]
            if near:
                cuts.append(near[-1])
        for r in _ENROLMENT_RE.finditer(body):
            if r.start() in starts:      # it opens a sentence, so it opens an act
                cuts.append(r.start())
        cuts = sorted(set(cuts))
        for i, c in enumerate(cuts):
            end = cuts[i + 1] if i + 1 < len(cuts) else len(body)
            piece = body[c:end].strip()
            if piece:
                out.append((piece, memb))

    merged: list = []
    for piece, memb in out:
        piece = _CONT_LEAD_RE.sub("", piece).strip()
        if not piece:
            continue
        if (merged and len(piece) <= MARGINALIA_CHARS
                and _MARGINALIA_RE.match(piece)):
            prev, pmemb = merged[-1]
            merged[-1] = (f"{prev} {piece}", pmemb)
        else:
            merged.append((piece, memb))
    return merged or [(text.strip(), membrane)]

# OCR-tolerant act-type lead words, DERIVED from the one TYPE_LABELS vocabulary
# (codes whose name can open an entry), plus the spelling variants OCR text
# actually shows. Not a second vocabulary: adding a code to TYPE_LABELS is all
# that is needed for both the REF and OCR classifiers to know it.
_LEAD_VARIANTS = {"license": "licence", "appointed": "appointment",
                  "safe conduct": "safe_conduct", "safe-conduct": "safe_conduct"}
_NON_LEAD = {"other", "latin", "note", "letters", "election"}   # never open with their code word
_TYPE_LEADS = sorted(
    [(code.replace("_", " "), code) for code in TYPE_LABELS if code not in _NON_LEAD]
    + list(_LEAD_VARIANTS.items()),
    key=lambda lc: -len(lc[0]))


def strip_apparatus(text: str) -> str:
    """Drop Google front-matter and the back index, keep the calendar body.

    Body starts at the first membrane header; we cut a trailing INDEX section if
    present (it would otherwise flood the parser with name fragments)."""
    m = _MEMBRANE_RE.search(text)
    body = text[m.start():] if m else text
    idx = re.search(r"\n\s*(GENERAL )?INDEX\b", body)
    if idx and idx.start() > len(body) * 0.5:   # only a *trailing* index
        body = body[:idx.start()]
    return body


def classify_type(entry_text: str, prev_type: str | None = None) -> str:
    """Act type for an OCR'd entry: the SHARED classifier first (one rule set for
    REF and OCR text, incl. 'The like' inheritance and the formula fallbacks),
    then an OCR-tolerant lead-word pass for garbled openings the anchored
    regexes can't match. The lead words are DERIVED from TYPE_LABELS, so a code
    added to the one vocabulary is immediately recognizable here too."""
    code, _src = itemtypes.classify(entry_text, prev_type)
    if code != "other":
        return code
    head = entry_text[:60].lower()
    for lead, typ in _TYPE_LEADS:
        if head.lstrip().startswith(lead):
            return typ
    for lead, typ in _TYPE_LEADS:        # fall back to first occurrence
        if lead in head:
            return typ
    return "other"


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def split_acts(text: str, bounded: bool = False) -> list[str]:
    """Split a flattened dated OCR block into its individual acts.

    A single dated block in the print often holds several acts ("Mandate to X …
    The like to Y. Grant to Z …"). REF enrolls each as its own entry, so to match
    that granularity we cut the block wherever a calendar formula ('The like',
    'Mandate', 'Grant', 'Writ', …) opens a new sentence — the SAME vocabulary
    etl.enrich uses on the REF side (itemtypes.BOUNDARY_RE), so the two sources
    segment alike. A block with no internal formula stays whole.

    The boundary tolerates OCR punctuation between the acts: the endorsement mark
    that closes an act often reads "By p.s.-" or "By K.—" (a dash, not a clean full
    stop + space), which would otherwise glue the next act ("...By p.s.- Presentation
    of ...") onto the previous one.

    `bounded` asks the bare-address test with the stems that never matched
    their own words (`_is_bare_address(..., bounded=True)`); it is opt-in,
    and without it the split is what it has always been."""
    cuts = [0]
    for m in re.finditer(r"(?<=[.\]])[-–—\s]+", text):
        if BOUNDARY_RE.match(text[m.end():]):
            cuts.append(m.end())
    cuts = sorted(set(cuts))
    pieces = []
    for i, c in enumerate(cuts):
        end = cuts[i + 1] if i + 1 < len(cuts) else len(text)
        p = text[c:end].strip()
        if p:
            pieces.append(p)
    # Re-join a severed address to its command. A Close Rolls writ is
    # "To [addressee]. Order/Mandate/Writ to [do X]." — ONE entry — but the boundary
    # vocabulary ("Order to", "Mandate", "Writ", "To the …") wrongly cut the address
    # off as its own act. An act that opens "To …" and carries NO command of its own
    # is only an address; greedily attach it to the following piece(s) until a command
    # arrives, so a genuine multi-act block ("Grant to A. The like to B.") still splits
    # while a single writ stays whole. Merge BEFORE the length filter so a short
    # address ("To the king.") keeps its command instead of being dropped.
    merged: list[str] = []
    i = 0
    while i < len(pieces):
        piece = pieces[i]
        i += 1
        while _is_bare_address(piece, bounded) and i < len(pieces):
            piece = f"{piece} {pieces[i]}"
            i += 1
        merged.append(piece)
    acts = [p for p in merged if len(p) >= 12]
    return acts or [text]


_ADDRESS_CMD_RE = re.compile(
    r"\b(order|mandate|writ|grant|pardon|presentation|commission|licen|confirmation|"
    r"ratification|inspeximus|exemption|protection|appointment|signification|"
    r"notification|restitution|revocation|association|acknowledg|lease|enrol|"
    r"memorandum|liberate|respite|acquittance|prohibition|safe[- ]conduct|"
    r"exemplification|admission|institution|collation)\b", re.I)
# Three of those words are stems, `acknowledg`, `licen` and `enrol`, and the
# closing `\b` after a stem needs the word to end there, so none of the three
# ever matched its own word: `acknowledges`, `licence` and `enrolment` passed
# as no command at all, and a whole recognisance ("Michael de Meledon
# acknowledges that he owes ...") as an address
# (`close-ia_calendarofclose05grea-01685`, found 2026-11-02). The bounded test
# reads the three run on to the end of their word, and only in a piece of two
# sentences or more. Measured over every block the default parse hands
# `split_acts` in the 150 cached volumes (step 6 of the address item): a bare
# `licen` split 329 blocks, 66 of them a papal letter's addressee cut from
# its command ("To Robert Mey, licentiate of civil law."); `licen[cs]` 260,
# and 4 of the 9 that cut one sentence an address whose addressee holds the
# word ("To William Walkelate, ... appointed to arrest all men crossing ...
# without the king's licence, in the River Thames." Order to permit ...). A
# splitter that joins too much makes one false record of two true ones; one
# that cuts too much makes two of one, the worse error.
_ADDRESS_STEM_RE = re.compile(r"\b(?:acknowledg|licen[cs]|enrol)\w*", re.I)


# An address opens "To …" — or, when OCR has eaten the "To", straight with
# "the <office-holder>". The office vocabulary is the SHARED one
# (relations.TITLE_WORDS), so this recognizes exactly the addressees the rest
# of the project knows, with no private list.
_ADDR_TITLE_RE = re.compile(
    r"^(?:To\s+)?the\s+(?:" + "|".join(sorted(TITLE_WORDS, key=len, reverse=True))
    + r")s?\b", re.I)


def _is_bare_address(act: str, bounded: bool = False) -> bool:
    """True if the act is only an address ('To the sheriff of York.' — or the
    OCR-decapitated 'the sheriff of Stafford.') with no command of its own: the
    front half of a Close Rolls writ that must not stand alone. `bounded`
    reads a command in `acknowledges`, `licence` and `enrolment` too, in a
    piece of two sentences or more (`_ADDRESS_STEM_RE`), which the default
    test has never seen."""
    t = act.lstrip()
    if _ADDRESS_CMD_RE.search(t):
        return False
    if bounded and _ADDRESS_STEM_RE.search(t) and _sentence_starts(t):
        return False
    if t[:3] == "To ":
        return True
    # decapitated form: short, opens with a known office-holder, ends like an
    # address (the command would have carried the verbs)
    return bool(_ADDR_TITLE_RE.match(t)) and len(t.split()) <= 10


def printed_year_of_head(text: str, at: int) -> int | None:
    """The calendar year the running head starting at `at` prints, or None.

    None means no year was printed on that head, not that the head is sound.
    Two thirds of the heads here carry both numbers and a third carry only the
    regnal one: measured 2026-09-29, 5,098 of 7,333. So this answers for most
    heads and says so by returning None for the rest."""
    m = _HEAD_YEAR_RE.match(text, at)
    if not m or _HEAD_PROSE_RE.search(m.group(1)):
        return None
    return int(m.group(2))


# A head whose regnal figure is the SECOND half of a hyphenated range:
# "34-35 EDWARD III. 167 1360.", "7-8 RICHARD II. 283 1383.". `_REGNAL_RE`
# wants a word boundary before the digits, so it reads the 35 and the 8 and
# never sees the 34 or the 7.
_SPREAD_BEFORE_RE = re.compile(r"\d\s*[-‐-―]\s*$")


def head_prints_a_range(text: str, at: int) -> bool:
    """Is the regnal figure at `at` the second half of a printed RANGE?

    A Calendar spread head names both regnal years it covers -- "34-35 EDWARD
    III. 167 1360." is a verso and a recto bound together -- and prints ONE
    calendar year, which belongs to whichever half that page falls in. 34
    Edward III is 1360, so that head agrees with itself perfectly; it only
    looks like a contradiction because `_REGNAL_RE` reads the 35 and
    `printed_year_of_head` reads the 1360.

    Measured on the served corpus of 2026-09-29: **97 of 7,333 heads print a
    range, and 32 of them were being judged refuted** -- 32 of the 172
    refusals, 18.6%. Every one checked by hand is a spread whose printed year
    is the FIRST half's: 34-35/1360, 43-45/1369, 47-51/1376, 7-8/1383,
    13-14/1411. The 9 entries this left mis-dated are what found it: of the
    877 `etl.headrefusal` would have re-dated, exactly 9 disagreed with the
    year their own head printed, and all 9 sat under a range head."""
    return bool(_SPREAD_BEFORE_RE.search(text[max(0, at - 8):at]))


# The first number of such a range, for the reader that needs it and not only
# the fact of it: `_SPREAD_BEFORE_RE` with the digits captured.
_RANGE_FIRST_RE = re.compile(r"(\d{1,2})\s*[-‐-―]\s*$")


def first_of_range(text: str, at: int) -> int | None:
    """The FIRST regnal number of the printed range whose second half is the
    figure at `at`, or None where `head_prints_a_range` says it is no range.

    CPR 1232-47 prints the king's roll of his campaign in Poitou under
    `26—27 HENRY III.` on every recto from page 306 to page 340, and
    `_REGNAL_RE` reads the 27: so every act of May to October 1242 on those
    pages was dated by 27 Henry III, a year late, while each page's margin
    prints `1242.`. The number returned is what was printed, even where the
    OCR misread it (`96-27 HENRY IT.` on page 313 gives 96); the caller
    judges it."""
    m = _RANGE_FIRST_RE.search(text[max(0, at - 8):at])
    return int(m.group(1)) if m else None


def head_refutes_itself(text: str, at: int, regnal: int, reign: str) -> bool:
    """Do the two numbers this head prints disagree, with the year the sound one?

    Four ways to answer no, and only the last is a pass:

      * the head prints no year, so there is nothing to check it against;
      * the head prints a RANGE of regnal years and this is the second half of
        it, so the one calendar year beside them cannot be attributed to this
        number at all -- 32 of the 172 this used to refuse, and every one a
        page spread that agrees with itself (`head_prints_a_range` above);
      * the year it prints is one of the two calendar years that regnal year
        touches, so the head agrees with itself -- 4,875 of 5,098;
      * the year it prints falls outside the reign altogether, which makes the
        YEAR the misread number and leaves the regnal one standing -- 49 of
        the 257 that are not a plain agreement. A head reading "36 EDWARD III
        ... 1247" is a damaged year over a plausible regnal number, and
        refusing the regnal number there would lose a good reading to a bad
        one.

    What is left is 140 heads whose two numbers are both possible and do not
    agree. Those are not evidence, and `parse_volume` drops them."""
    printed = printed_year_of_head(text, at)
    if printed is None:
        return False
    if head_prints_a_range(text, at):
        return False
    start = regnal_start(reign, regnal)
    if start and printed in (start[0], start[0] + 1):
        return False
    return covers_year(reign, printed)


def parse_volume(text: str, identifier: str, reign: str = "edw3",
                 split: bool = False, default_year_hint: int | None = None):
    """Yield structured entry dicts from one volume's djvu.txt.

    `reign` drives the regnal-year→calendar-year math. It is where the volume
    STARTS, not the whole of it: a volume that runs past an accession carries
    the next king's heads, and those govern the writs printed under them.
    `split` breaks each dated block into its individual acts (see split_acts) so
    the output matches REF's one-entry-per-act granularity."""
    body = strip_apparatus(text)
    if reign == "auto":
        # The heads name the king; a catalogue record often does not, and the
        # Google rehosts get it wrong. Fall back to the commonest reign in
        # this corpus rather than refusing to parse a volume with no heads.
        reign = seed_reign(body) or "edw3"
    # Index every membrane header, regnal-year header and reign change by
    # position so each entry can inherit the most recent of each.
    membranes = [(m.start(), _clean(m.group(1))) for m in _MEMBRANE_RE.finditer(body)]
    reigns_at = reign_switches(body, reign)

    def latest(idx_list, pos, default=None):
        val = default
        for at, v in idx_list:
            if at <= pos:
                val = v
            else:
                break
        return val

    # A head that contradicts itself is not evidence, so it is never indexed:
    # the entries under it inherit the neighbouring head instead, which is the
    # same head one page earlier. Refusal and not correction -- substituting
    # the year the head prints would be a second claim about every entry in
    # the run, and it goes to a human in data/aalt/head_year_disagreements.csv.
    regnals = [(m.start(), int(m.group(1)))
               for m in _REGNAL_RE.finditer(body)
               if not head_refutes_itself(body, m.start(), int(m.group(1)),
                                          latest(reigns_at, m.start(), reign))]

    starts = [m.start() for m in _DATE_RE.finditer(body)]
    out = []
    prev_type = None   # threads act-type inheritance across the stream
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else len(body)
        chunk = body[s:e]
        dm = _DATE_RE.match(chunk)
        if not dm:
            continue
        month = month_number(dm.group(1))
        day = int(dm.group(2))
        regnal = latest(regnals, s)
        # reign_year, not regnal_to_year: it knows the reigns past Edward III
        # that these volumes reach, and it returns None for a regnal number
        # outside the reign's own span rather than a fabricated year.
        at_reign = latest(reigns_at, s, default=reign)
        # the DAY too: the accession month holds two calendar years, either
        # side of the anniversary, and the month alone cannot say which.
        year = reign_year(at_reign, regnal, month, day) if regnal else None
        # The running head and the "Membrane 12d—cont." marker are printed into
        # the text by the scanner and are not content. Dropped before anything
        # measures, classifies or cuts this block, so no act carries the page's
        # own furniture and no boundary is found inside it.
        entry_text = _clean(_FURNITURE_RE.sub(" ", chunk[dm.end():]))
        if len(entry_text) < 15:            # OCR noise / stray date token
            continue
        # A day the calendar cannot hold is a misread, not a date. "Dec. 80."
        # is the scanner's reading of "Dec. 30.", and writing it out produced
        # 1354-12-80. The REF parser has always checked this; the OCR one did
        # not, so it now uses the same rule rather than a second one.
        date_iso = (jdate.iso(year, month, day)
                    if year and month and jdate.is_valid(year, month, day)
                    else None)
        base = {
            "source": "ia",
            "source_ref": f"{identifier} m.{latest(membranes, s) or '?'}",
            "source_url": ia_details(identifier),
            "membrane": latest(membranes, s),
            # The reign this entry was actually printed under, not the volume's
            # first one. etl.aalt.ingest stamps each entry with the monarch the
            # parser resolved, and without this it had nothing to read: every
            # entry in Charter Rolls vol 5 (1341-1417, four kings) was filed
            # under Edward III, which put 780 of them outside his reign.
            "reign": at_reign,
            "regnal_year": regnal,
            "raw_date_text": _clean(dm.group(0)),
            "entry_date": date_iso,
            "date_confidence": "inferred" if date_iso else "uncertain",
            "year": year,
            "month": month,
            # place left null: the marginal issuing-place inlines unreliably in
            # OCR; downstream geocoding/indexrefs resolves places from the text.
            "raw_location_text": None,
        }
        # The enrolments printed inside this block, and the membrane each was
        # enrolled on. Unconditional, unlike --split: a MEMBRANE heading is a
        # fact about the roll rather than a granularity preference, and a
        # recognisance run under one dateline is what the Close Rolls print,
        # not something this reader is choosing to be finer about.
        j = 0
        for piece, memb in split_enrolments(entry_text, base["membrane"]):
            here = dict(base)
            if memb and memb != base["membrane"]:
                here["membrane"] = memb
                here["source_ref"] = f"{identifier} m.{memb}"
            # --split lifts each to REF granularity (one entry per act).
            for act in (split_acts(piece) if split else [piece]):
                ptype = classify_type(act, prev_type)
                prev_type = ptype      # "The like …" inherits the antecedent's type
                out.append({**here,
                            "act_index": j if split else None,
                            "primary_type": ptype,
                            "has_warranty": bool(_WARRANTY_RE.search(act)),
                            "entry_text": act})
                j += 1
    return out


def parse_file(path: str, identifier: str | None = None, reign: str = "edw3",
               split: bool = False):
    identifier = identifier or os.path.splitext(os.path.basename(path))[0].replace(
        "_djvu", "")
    with open(path, encoding="utf-8", errors="replace") as f:
        return parse_volume(f.read(), identifier, reign=reign, split=split)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.aalt.parse_calendar",
                                 description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", help="djvu.txt file(s) to parse")
    ap.add_argument("--out", help="write all entries as JSONL here")
    ap.add_argument("--sample", type=int, default=0,
                    help="print N sample entries to stderr")
    ap.add_argument("--reign", default="edw3",
                    help="reign code for regnal→year (hen3|edw1|edw2|edw3)")
    args = ap.parse_args(argv)

    allrecs = []
    for path in args.files:
        recs = parse_file(path, reign=args.reign)
        allrecs.extend(recs)
        types = {}
        for r in recs:
            types[r["primary_type"]] = types.get(r["primary_type"], 0) + 1
        dated = sum(1 for r in recs if r["entry_date"])
        top = sorted(types.items(), key=lambda kv: -kv[1])[:6]
        print(f"{os.path.basename(path)}: {len(recs)} entries, "
              f"{dated} dated ({100*dated//max(1,len(recs))}%), "
              f"types {top}", file=sys.stderr)

    if args.sample:
        for r in allrecs[: args.sample]:
            print(json.dumps({k: r[k] for k in
                              ("source_ref", "raw_date_text", "entry_date",
                               "primary_type", "has_warranty", "entry_text")},
                             ensure_ascii=False)[:400], file=sys.stderr)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            for r in allrecs:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"wrote {len(allrecs)} entries -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
