"""The folio inside the place name: where a papal entry sat in the register.

The Calendar of Papal Registers prints a marginal column of date, place and
folio, and the folio is the ONLY pointer this series has back at the
manuscript — its 51,751 entries carry no page number at all. So the folio is
not decoration; it is the citation.

`etl.aalt.parse_papal` already routes a clean one into `source_ref`. What it
could not read stayed glued to the place, and a folio number inside a place
name MINTS A NEW PLACE PER LEAF:

    2,982 papal entries carry a folio in `raw_location_text`
    2,914 DISTINCT location strings among them — almost every one unique
      969 places once the folio and its trailing punctuation come off

So roughly 1,945 phantom places, one per folio, and the papal itinerary that
was underneath them all along: Avignon 765, St Peter's Rome 113, Lateran 110,
Viterbo 74, Orvieto 45. 253 of those "places" were a folio and NOTHING ELSE.

WHY THE OLD PATTERN MISSED THEM. It asked for a clean `f`, clean digits and a
closing bracket — `\\(\\s*[fF][.,]?\\s*(\\d{1,4})\\s*([a-z]{0,2})\\.?\\s*\\)`.
These scans are 19th-century print read by OCR, and all three fail:

    (£. 33.)        the MARKER is damaged: f read as £, t, J, {, Ë
    (f. lid.)       the NUMERAL is damaged: 11d read as lid
    (f. 22\\>        the BRACKET never closes
    (ff. 117, 118d.) two folios, the printed convention for a spread

WHICH GLYPHS ARE A FOLIO MARKER IS MEASURED, NOT TYPED. A typed list would
have stopped at `f`; the corpus writes the marker 30-odd ways. The question a
glyph has to answer is whether it occupies the folio SLOT — a parenthesis
trailing a marginal place, holding a short numeral run and an optional dorso
mark — and that is a PROPORTION, in the shape of `etl.latinheads` and
`etl.placewords`.

The threshold is not a number somebody chose either. `f.` is the printed
convention, so `f.`'s OWN share of folio-shaped parentheses is the ceiling:
no OCR misreading of a glyph can sit in the slot more reliably than the glyph
it misreads. Measured on the fourteen volumes, `f.` scores 0.79, and the
corpus separates cleanly around it:

    £.   1,203 parentheses   1.00 folio-shaped   a misread f
    f.   2,653              0.79                 the convention itself
    t.      50              0.82                 a misread f
    {.      12              0.92                 a misread f
    ------------------------------------------- the gap
    L        6              0.67                 not a marker
    i        7              0.43                 not a marker
    /.       6              0.17                 not a marker
    sic      8              0.00                 an editorial note
    As      13              0.00                 an editorial note

Two rules fall out, and the second one matters as much as the first: a marker
must also NOT BE A WORD. `No.` and `See` score 1.00 because "(No. 42)" and
"(See p. 416)" are references too — just not to a folio — and only "is this a
word" tells them from a damaged `f`. `f` and `ff` are admitted as words by
name because they are the convention; everything else earns its place by
being a glyph, not a word.

A DESTROYED NUMERAL IS NOT A GUESSABLE ONE. Only 39% of these folios carry a
numeral that parses. `(f. bid)`, `(f. oo7d.)`, `(f. 8T<(.)` are folios and
their numbers are gone. This module extracts the slot in every case, keeps the
raw text exactly as printed, and fills a NUMBER only where the digits are
clean — `f.` for `exact`, nothing for the rest. Reading `lid` as `11d` would
be inventing a manuscript reference, which is the one thing a citation may
never be.

    python3 -m etl.aalt.folios --db data/rolls.db      # re-derive the markers
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import re
import sys
from typing import Iterator, NamedTuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "data", "aalt", "folio_markers.csv")
COLS = ["marker", "kind", "folio_share", "n", "n_folio_shaped", "n_legible",
        "examples", "status", "decided_by", "note"]

# The printed convention: a leaf, and a spread of two. Admitted by name
# because they are the thing every other marker is a misreading OF, and
# because the word test below would otherwise throw `ff` out for being two
# letters.
CONVENTION = ("f", "ff")
# How long the content of a folio parenthesis may run. "117, 118d." is 10
# characters and is the longest legitimate shape (a spread, both sides
# marked); an editorial note in the same brackets runs far longer. Generous
# enough for OCR to have added a few characters of noise.
MAX_CONTENT = 22
# Under this many appearances a proportion says nothing either way, which is
# `etl.latinheads.MIN_ATTESTATIONS` reasoning on a smaller corpus: this is one
# series of fourteen volumes, not the whole rolls.
MIN_ATTESTATIONS = 4
# A candidate marker as it is written: a short run of non-space, non-digit
# characters. Length alone admits `£.` `t.` `{.` and `No.` `See` alike — what
# separates them is whether the run is a WORD, which `classify` asks below.
_CAND_RE = re.compile(r"[^\s\d]{1,4}")
# The parenthesis, wherever it closes. `[^)]` deliberately admits "(" so
# "(f. 158(/.)" — where OCR broke the `d` into `(/` — is read whole.
_PAREN_CLOSED = re.compile(r"\(([^)]{0,40})\)")
# The parenthesis that never closes, which only stays safe by being anchored
# to the end of the fragment: "St. Peter's, Rome, (f. 22\>". Unanchored, an
# open bracket would swallow the rest of a paragraph.
_PAREN_OPEN = re.compile(r"\(([^)]{0,40})$")
# The editors' own note that the register itself is damaged, printed inside
# the same bracket: "(fragment, f. 9.)". Worth keeping — it says the leaf is
# imperfect, which no folio number can.
_FRAGMENT_RE = re.compile(r"^\s*(fragment|imperfect|mutilated)\s*[,.]?\s*", re.I)
# The marker, then whatever is left. GREEDY on purpose, up to the first space
# or digit: taking the shortest run instead reads "See p. 416." as the marker
# "S" and the content "ee p. 416.", which turns every editorial word into a
# one-letter glyph and empties the `word` class this classifier depends on.
_MARKER_SPLIT = re.compile(r"^\s*[,.]?\s*([^\s\d]{1,4})[\s.,\-':;]*(.*)$", re.S)
# A folio number as the printed page gives it, undamaged: digits, and
# optionally `d` for the dorse — the verso, the back of the leaf.
_CLEAN_ONE = re.compile(r"^(\d{1,4})\s*(d)?\s*[.,;:)\]]*$", re.I)
# The printed spread: "117, 118d." — two leaves cited together.
_CLEAN_TWO = re.compile(r"^(\d{1,4})\s*[,\-&]+\s*(?:and\s+)?(\d{1,4})\s*(d)?\s*[.,;:)\]]*$",
                        re.I)
# Content that at least OPENS with a numeral, whether or not the rest of it
# survived. This is what "folio-shaped" means for the derivation: the slot is
# being used for a number, even where the number did not come through.
_NUMERALISH = re.compile(r"^[\s.,'\-]*\d")
# A word: two or more letters running together. `No.`, `See`, `sic`, `As`,
# `Anno` are words and are somebody's prose, not a broken `f`.
_WORD_RE = re.compile(r"[A-Za-z]{2,}")


class Folio(NamedTuple):
    """One folio reference as the book prints it.

    `start`/`end` bound the whole parenthesis in the source text, so a caller
    can lift it out and be left with the place. `raw` is what was printed,
    always. `number`/`side` are filled only where the digits are clean, and
    `confidence` says which of those two happened, in the project's own
    vocabulary."""
    start: int
    end: int
    marker: str          # the glyph that opened it, as printed: "f.", "£.", "{."
    raw: str             # the content exactly as printed: "26d.", "bid", "158(/."
    number: int | None   # the leaf, only when the digits parse
    number_to: int | None  # the second leaf of a printed spread, if any
    side: str | None     # "d" for the dorse, only when it is stated cleanly
    fragment: bool       # the editors said the register itself is damaged
    confidence: str      # exact | uncertain

    @property
    def ref(self) -> str:
        """The citation, for `entries.source_ref` — or the raw text where the
        numeral did not survive. Never a repaired number.

        A caller publishing this to a reader should gate on `number`: a
        reference built from a destroyed numeral is only good for showing
        what the page says, not for following."""
        if self.number is None:
            return f"f.{self.raw}".rstrip(" .,")
        n = str(self.number)
        if self.number_to is not None:
            return f"ff.{n}-{self.number_to}{self.side or ''}"
        return f"f.{n}{self.side or ''}"


def _parse_content(content: str) -> tuple:
    """(number, number_to, side, confidence) for one folio's printed content."""
    body = content.strip()
    m = _CLEAN_ONE.match(body)
    if m:
        return int(m.group(1)), None, (m.group(2) or "").lower() or None, "exact"
    m = _CLEAN_TWO.match(body)
    if m:
        return (int(m.group(1)), int(m.group(2)),
                (m.group(3) or "").lower() or None, "exact")
    # Anything else keeps its raw text and NO number, deliberately, even when
    # it opens with perfectly clear digits. "(f. 9 Id.)" is folio 91d — the
    # `1` was read as an `I` and drifted a space — so taking the leading run
    # would cite folio 9, a real leaf of the register holding a different
    # writ. A wrong reference is worse than none: it sends a reader to the
    # wrong page and looks authoritative doing it. "(f. 36 </.)" would survive
    # that rule and "(f. 9 Id.)" would not, and nothing in the string says
    # which is which.
    return None, None, None, "uncertain"


def finditer(text: str, markers: set | None = None) -> Iterator[Folio]:
    """Every folio reference in `text`, in the order it is printed.

    Drop-in for a `re.finditer` over the old folio pattern: the results carry
    `start`/`end` the same way, which is what lets the parser cut them out of
    a marginal fragment and keep the place."""
    if markers is None:
        markers = load()
    for rx in (_PAREN_CLOSED, _PAREN_OPEN):
        for m in rx.finditer(text):
            inner = m.group(1)
            frag = bool(_FRAGMENT_RE.match(inner))
            if frag:
                inner = _FRAGMENT_RE.sub("", inner, count=1)
            split = _MARKER_SPLIT.match(inner)
            if not split:
                continue
            marker, content = split.group(1), split.group(2)
            if marker.strip().lower().rstrip(".,-':;") not in markers:
                continue
            if len(content) > MAX_CONTENT:
                continue
            n, n2, side, conf = _parse_content(content)
            yield Folio(m.start(), m.end(), marker, content.strip(),
                        n, n2, side, frag, conf)


def split(text: str, markers: set | None = None) -> tuple:
    """(place, folio) for one marginal fragment: the place with every folio
    reference and its trailing punctuation removed, and the first folio found.

    The punctuation matters on its own. "Avignon," and "Avignon" are one
    place printed two ways, and stripping the folio without stripping the
    comma the folio used to follow leaves the split in place."""
    found = list(finditer(text or "", markers))
    if not found:
        return _tidy(text or "") or None, None
    out, prev = [], 0
    for f in found:
        out.append(text[prev:f.start])
        prev = f.end
    out.append(text[prev:])
    return (_tidy("".join(out)) or None), found[0]


def _tidy(text: str) -> str:
    """A place with its whitespace collapsed and its edge punctuation gone.

    Applied whether or not a folio was found, so "Avignon," and "Avignon"
    answer alike: the comma is a splitter in its own right and 72 papal
    entries were filed under the comma'd form."""
    return " ".join(text.split()).strip(" .,;:'’‘-")


# --- deriving the marker set -------------------------------------------------

def observed(conn) -> tuple:
    """How each candidate glyph behaves in the papal marginal column.

    Read from `raw_location_text` rather than from entry prose: the marginal
    column is where this series prints its folios, and a bracket in the body
    of a letter is the editors' apparatus, which is a different question (see
    `etl.brackets`)."""
    total: collections.Counter = collections.Counter()
    shaped: collections.Counter = collections.Counter()
    legible: collections.Counter = collections.Counter()
    examples: dict = collections.defaultdict(list)
    rows = conn.execute(
        "SELECT raw_location_text FROM entries e"
        " JOIN roll_types rt ON rt.id = e.roll_type_id"
        " WHERE rt.code = 'papal' AND e.raw_location_text LIKE '%(%'")
    for (raw,) in rows:
        for rx in (_PAREN_CLOSED, _PAREN_OPEN):
            for m in rx.finditer(raw or ""):
                inner = _FRAGMENT_RE.sub("", m.group(1), count=1)
                split_m = _MARKER_SPLIT.match(inner)
                if not split_m:
                    continue
                marker = split_m.group(1).strip().lower().rstrip(".,-':;")
                content = split_m.group(2).strip()
                if not marker or not _CAND_RE.fullmatch(split_m.group(1).strip()):
                    continue
                total[marker] += 1
                if _NUMERALISH.match(content) and len(content) <= MAX_CONTENT:
                    shaped[marker] += 1
                    if _parse_content(content)[3] == "exact":
                        legible[marker] += 1
                elif len(examples[marker]) < 3:
                    examples[marker].append(content[:26])
    return total, shaped, legible, examples


def classify(marker: str, share: float, n: int, bar: float) -> str:
    """What a glyph is: `folio-marker`, `word`, `not-a-marker`, `too-rare-to-say`.

    `bar` is `f.`'s own share, computed by the caller. A glyph cannot sit in
    the folio slot more reliably than the convention it misreads, so the
    convention's own score is the honest floor — nothing about this number
    was chosen, it was measured."""
    if marker in CONVENTION:
        return "folio-marker"
    if _WORD_RE.search(marker):
        return "word"
    if n < MIN_ATTESTATIONS:
        return "too-rare-to-say"
    return "folio-marker" if share >= bar else "not-a-marker"


def derive(conn) -> list:
    """Every glyph the papal marginal column opens a parenthesis with, graded."""
    total, shaped, legible, examples = observed(conn)
    bar_n = total.get("f", 0)
    # The convention's own share sets the bar. Without it (an empty corpus, a
    # DB with no papal series) there is nothing to measure against and the
    # derivation should say so rather than invent a threshold.
    bar = (shaped.get("f", 0) / bar_n) if bar_n >= MIN_ATTESTATIONS else 1.0
    out = []
    for marker in sorted(total):
        n = total[marker]
        share = shaped[marker] / n if n else 0.0
        out.append({
            "marker": marker,
            "kind": classify(marker, share, n, bar),
            "folio_share": round(share, 3),
            "n": n,
            "n_folio_shaped": shaped[marker],
            "n_legible": legible[marker],
            "examples": " | ".join(examples[marker][:3]),
            "status": "proposed",
            "decided_by": "etl.aalt.folios",
            "note": "the printed convention" if marker in CONVENTION else "",
        })
    out.sort(key=lambda r: (r["kind"], -r["n"]))
    return out


def load(path: str = OUT) -> set:
    """The glyphs a previous derivation called folio markers.

    Falls back to the printed convention when the file is missing, so a fresh
    checkout still reads a clean "(f. 26d.)" and simply does not reach the
    damaged ones. Reading fewer folios is a smaller fault than reading a
    bracket that was never a folio."""
    if not os.path.exists(path):
        return set(CONVENTION)
    with open(path, newline="", encoding="utf-8-sig") as f:
        got = {(r.get("marker") or "").strip().lower() for r in csv.DictReader(f)
               if r.get("kind") == "folio-marker" and r.get("status") != "rejected"}
    return got | set(CONVENTION)


def write(rows: list, path: str = OUT) -> int:
    """Keep a curator's verdict: a human who rejected a glyph has said
    something a rerun must not undo."""
    from etl.io import upsert_decision_csv
    return upsert_decision_csv(path, COLS, rows, "marker")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.aalt.folios", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/rolls.db")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    from etl.db import connect as db_connect
    conn = db_connect(args.db, readonly=True)
    rows = derive(conn)
    conn.close()
    n = write(rows, args.out)
    if not args.quiet:
        for kind in ("folio-marker", "not-a-marker", "word", "too-rare-to-say"):
            named = [r for r in rows if r["kind"] == kind]
            print(f"  {kind:16s} {len(named):3d}  "
                  + ", ".join(repr(r["marker"]) for r in named[:10]),
                  file=sys.stderr)
    print(f"{len(rows)} glyphs graded, {n} new -> {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
