"""The membrane the scan prints beside a Latin writ, proposed and not written.

121,268 of the 584,660 served entries (20.7%) carry no membrane, measured on
2026-10-27 against `data/rolls_public_demo.db`, and they are not one gap.
58,738 are the Papal Registers, which are bound codices cited by folio and have
no membranes; 24,400 are the Record Commission's Calendarium Inquisitionum and
3,823 the Inquisitions Miscellaneous, cited by number and file; 4,383 are the
English Inquisitions Post Mortem, whose "membrane" column holds a Chancery
FILE reference where it holds anything (`C. Edw. II. File 81. (16.)`). Those
are not recoverable as membranes because the books print none.

What the books do print is in the Latin editions of the Close and Patent Rolls
of Henry III, 29,664 entries in 10 volumes and every one without a membrane.
The edition marks the point where a new membrane begins with a note in the
margin, `[m. 18.]`, and `[m. 18d.]` on the dorse, and the corpus never saw it:
`etl.aalt.parse_latin` read the volumes' djvu text, which kept few of them (98
in the 2,412,987 characters of `closerollsofreig06grea.txt`; this docstring
said 0 until the review of 2026-10-27 counted them). The Tesseract cache of the
same scans holds more: 130 on the 748 cached leaves of that volume, in the
order the roll is numbered (18, 17, 16, ... 2, then 18d, 16d, ...).

So this places each note in the text the entries were read from and gives
each writ the membrane in force where the writ begins. The entries are exactly
the parser's chunks of that text (12,152 of 12,152 in the four Close Roll
volumes the cache holds, by position and by text), so where a writ begins is
known to the character. Where a note is printed is known off the scan, to the
line; the two are joined by the words both hold (`anchors`), runs of four
words each holds once, kept in the order both agree on. The first version
joined them by the best match of a note's eight words anywhere in 40,000
words of the text, and a formula line (`Mandatum est M. filio Geroldi,
justiciario Hybernie, quod`) scored 8 of 8 far from where it is printed: 58
of the 111 writs it gave a membrane that open with a note in their own text
were given another (the review of 2026-10-27, which read the crops). Joined by
anchors, every writ proposed that opens with a note in its own text is given
that note's membrane (2026-10-28).

The refusals, because a wrong locator is worse than none:

- a writ is given a membrane only when the NEXT note read is the same
  membrane or the one after it (18 then 17; 18d then 17d). A note Tesseract
  missed or misread (18 then 16, or 13 for 18) leaves the stretch before it
  unjudged, since some of its writs are on the membrane nobody read;
- a note is placed only where its line lies among anchors (`place`), and a
  writ only where it begins among them (`REFUSED_UNALIGNED`);
- a writ that begins on the very line a note is printed beside, but not at
  its start, is refused: the membrane changes somewhere in that line; and so
  is an entry a note falls inside, which opens with another act's words or
  holds acts of two membranes (`REFUSED_INSIDE`), and one whose text marks
  a schedule;
- nothing before the first note is given one;
- every note the volume's own text prints is asked (`witnessed`): where the
  scan places none of that membrane within a page of it, the two stretches
  either side are refused, and where it does, a writ beginning between the
  two places is (`REFUSED_BY_TEXT`). Vol. 4's text prints `[m. 6.]` where
  Tesseract reads `[m. 5.]`, and nothing else says which OCR misread it.

The last membrane of a face or a dorse is therefore never proposed: what
follows it is a new side or a new roll, whose first number nothing predicts.

The proposals go to `data/aalt/membranes_the_scan_prints.csv` (decision 5),
and `--apply` writes them through `etl.refile.write_cells`, every original on
disk before the corpus is touched; `--revert` puts back every membrane the
corpus still holds as written. `parse_latin` reads no membrane, so a re-ingest
of any of these volumes empties its writs' membranes again, and nothing but
the ledger would say so: `etl.verify` asks it off the corpus
(`check_every_membrane_the_scan_prints_is_still_held`).

A run that could not judge a volume (no page cached, no text, entries that
are no longer this text's chunks) has not refused its writs, so a row of
that volume is neither written nor withdrawn (`unjudged_slugs`). The first
`--write-ledger` saved exactly the proposals over the file, which once rows
are `acted` would have dropped every original of a volume a partial cache
could not read; it now merges, as `write_cells(write=False)` does.

    python3 -m etl.membranes <db> --cache data/aalt/tess_cache.nosync
    python3 -m etl.membranes <db> --cache <c> --write-ledger [--ledger CSV]
    python3 -m etl.membranes <db> --cache <c> --apply [--ledger CSV]
    python3 -m etl.membranes <db> --revert [--ledger CSV]
"""
from __future__ import annotations

import argparse
import bisect
import collections
import os
import re
import sqlite3
import sys

from etl import db, refile
from etl.aalt import ocr_tesseract, parse_latin

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEXTS = os.path.join(ROOT, "data", "aalt", "texts", "close_rolls_latin_edition")
LEDGER = os.path.join(ROOT, "data", "aalt", "membranes_the_scan_prints.csv")
PROPOSER = "etl.membranes"

# The Latin Close Rolls of Henry III whose djvu text the entries were read
# from and whose scan the Tesseract cache holds. The other three Close Roll
# volumes and the three Patent Roll volumes are written up in the evidence
# document: their entries were read from another text, or no cache is here.
VOLUMES = ("closerollsofreig02grea", "closerollsofreig04grea",
           "closerollsofreig05grea", "closerollsofreig06grea")

# `[m. 18.]`, `[m.18d.]`, `[m. 14]`, `[m. 11.` and `m. 19.]` as Tesseract
# reads them. One bracket at least: an unbracketed `m. 9.` at the foot of
# leaf 76 of `closerollsofreig02grea` is in the text, not the margin.
MARKER_RE = re.compile(
    r"(?P<open>\[)?\s*m\s*\.\s*(?P<n>\d{1,2})\s*(?P<d>d)?\s*\.?\s*(?P<close>\])?")
MAX_MEMBRANE = 60          # no roll of these volumes runs to 60 membranes
K_GRAM = 4                 # words an anchor between scan and text is made of
NEAR = 12                  # how near an anchor a note's line or a writ must be
SLACK = 2                  # how far the scan's and the text's gaps may differ
WITNESS_WORDS = 600        # how far from the scan's note the text may set it

# The text's own notes, `[m. 18.]` with both brackets, are the witness the
# placement is checked against: 129, 73, 110 and 98 in vols 2, 4, 5 and 6 by
# this pattern. They do not always stand where the scan prints them: the
# djvu text sets some at the head of the page, after the running head (vol.
# 6 prints `[m. 5d.]` beside the first line of `-00814`, 52 words down its
# page, and the text holds it above those 52 words). So a note in the text
# agrees with the scan's note of the same membrane within a page of it
# (`witnessed`).
IN_TEXT_NOTE = re.compile(
    r"\[\s*m\s*\.\s*(?P<n>\d{1,2})\s*(?P<d>d)?\s*\.?\s*\]")
OPENS_WITH_NOTE = re.compile(r"\s*" + IN_TEXT_NOTE.pattern)

REFUSED_BEFORE = "before the first note the scan prints"
REFUSED_BY_TEXT = ("the volume's own text prints a note here that the scan"
                   " does not, or sets it on the other side of this writ")
REFUSED_UNCLOSED = ("the next note read is not placed in the text, or is"
                    " not this membrane or the next one")
REFUSED_ON_LINE = "begins inside the line the note is printed beside"
REFUSED_UNALIGNED = ("the scan's words and the text's cannot be aligned"
                     " where this writ begins")
REFUSED_INSIDE = ("a note the scan prints falls inside this entry: it opens"
                  " with another act's words, or holds acts of two membranes")
REFUSED_SCHEDULE = ("the text marks a schedule, which a bare membrane does"
                    " not cite")

# An entry whose first words are not its act's takes the membrane of the act
# before: the parser's chunk can open with that act's warrant (`Per ipsum
# regem.`), a rider (`Et mandatum est`), a running head or a garbled note, and
# the scan's note is then placed a few words inside the entry. The review of
# 2026-10-28 read 8 such proposals on the scans and all 8 were a membrane
# early (`-03494` of vol. 6 prints `[m. 3.]` beside `De cariagio vinorum`,
# after `Per ipsum regem.`, and was proposed 4). 87 proposals had a placed
# note inside their entry, so every entry a note falls inside is refused.
SCHEDULE_RE = re.compile(r"schedul", re.I)


# A word is a run of two letters or more. Tesseract and the djvu text break a
# line into tokens differently -- Tesseract reads `Waudevill'.—Rex` as one
# token where the djvu text has `Waudevill'. — Rex` -- so neither side's
# tokens are compared, only the letters they hold.
_WORD = re.compile(r"[^\W\d_]{2,}")


def _words(s: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(s)]


def words_of(text: str) -> tuple[list[str], list[int]]:
    """(lower-cased words, the offset each begins at)."""
    ws, at = [], []
    for m in _WORD.finditer(text):
        ws.append(m.group(0).lower())
        at.append(m.start())
    return ws, at


def label_of(n: int, dorse: bool) -> str:
    return f"{n}d" if dorse else str(n)


def follows(a: tuple, b: tuple) -> bool:
    """Whether note `b` may close the stretch note `a` opens: the same
    membrane printed again, or the next one down the same side."""
    (na, da), (nb, db) = a, b
    return da == db and nb in (na, na - 1)


def _median(xs: list) -> float:
    xs = sorted(xs)
    return xs[len(xs) // 2]


def printed_order(pages: list) -> tuple[list[str], dict]:
    """A volume's cached words in printed order, and where each line lies.

    `pages` is `ocr_tesseract.cached_pages(..., tops=True)`. A leaf's lines
    are taken by the median top of their words, so a margin read apart from
    the body falls in beside the line it is printed level with. -> (words,
    lines), `lines[(leaf, i)]` = (top, height, first, end): line `i` of the
    leaf, where it is printed, and the run `words[first:end]` it holds."""
    words, lines_at = [], {}
    for lines, _x, leaf in pages:
        order = sorted((_median([w[3] for w in line]), i,
                        _median([w[4] for w in line]))
                       for i, line in enumerate(lines) if line)
        for top, i, height in order:
            first = len(words)
            for w in lines[i]:
                words.extend(_words(w[1]))
            lines_at[(leaf, i)] = (top, max(height, 1), first, len(words))
    return words, lines_at


def anchors(scan: list[str], text: list[str]) -> tuple[list[int], list[int]]:
    """Where the scan's words and the text's are the same words.

    Every run of `K_GRAM` words that occurs exactly once in each is a pair;
    the pairs kept are the longest chain rising in both, so a passage the
    text holds twice, or a formula either repeats, anchors nothing; and each
    kept run pairs its words one to one. -> (scan indexes, text indexes),
    both strictly rising. The first placement had no such bound: it took the
    best match of a note's words anywhere in 40,000 words, and a formula line
    printed 85 leaves on scored 8 of 8 (the review of 2026-10-27)."""
    def once(ws):
        n = collections.Counter(tuple(ws[i:i + K_GRAM])
                                for i in range(len(ws) - K_GRAM + 1))
        return {g for g, c in n.items() if c == 1}
    shared = once(scan) & once(text)
    in_text = {tuple(text[i:i + K_GRAM]): i
               for i in range(len(text) - K_GRAM + 1)
               if tuple(text[i:i + K_GRAM]) in shared}
    pairs = [(i, in_text[g]) for i in range(len(scan) - K_GRAM + 1)
             if (g := tuple(scan[i:i + K_GRAM])) in in_text]
    tails, tail_at, prev = [], [], [None] * len(pairs)
    for k, (_s, t) in enumerate(pairs):            # longest chain rising in t
        j = bisect.bisect_left(tails, t)
        prev[k] = tail_at[j - 1] if j else None
        if j == len(tails):
            tails.append(t)
            tail_at.append(k)
        else:
            tails[j], tail_at[j] = t, k
    chain, k = [], tail_at[-1] if tail_at else None
    while k is not None:
        chain.append(pairs[k])
        k = prev[k]
    at_scan, at_text = [], []
    for s, t in sorted((s + i, t + i) for s, t in chain for i in range(K_GRAM)):
        if at_scan and (s <= at_scan[-1] or t <= at_text[-1]):
            continue
        at_scan.append(s)
        at_text.append(t)
    return at_scan, at_text


def anchored(x: int, at: list[int], other: list[int]) -> bool:
    """Whether position `x` of one side is an anchor, or lies within `NEAR`
    words of one on each side with the two sides' gaps there alike."""
    k = bisect.bisect_right(at, x) - 1
    if k >= 0 and at[k] == x:
        return True
    if k < 0 or k + 1 >= len(at):
        return False
    return (x - at[k] <= NEAR and at[k + 1] - x <= NEAR
            and abs((at[k + 1] - at[k]) - (other[k + 1] - other[k])) <= SLACK)


def locate(p: int, at_scan: list[int], at_text: list[int]) -> tuple[int, int]:
    """The text words scan word `p` may be: (lo, hi), counted from the anchor
    before it and from the anchor after it."""
    k = bisect.bisect_right(at_scan, p) - 1
    if k >= 0 and at_scan[k] == p:
        return at_text[k], at_text[k]
    lo = at_text[k] + (p - at_scan[k]) if k >= 0 else 0
    hi = (at_text[k + 1] - (at_scan[k + 1] - p) if k + 1 < len(at_scan)
          else lo)
    return min(lo, hi), max(lo, hi)


def notes_on(pages: list, lines_at: dict | None = None) -> list[dict]:
    """Every membrane note on a volume's cached pages, in printed order.

    A note opens a line in the margin (`[m. 18.]`), and the change it marks
    is at the line it is printed beside: the rest of its own line where
    Tesseract read the two as one, else the line printed level with it. `p`
    is where that line begins in `printed_order`'s words and `line_words`
    how long it is, for the refusal of a writ beginning inside it. A note
    with no line beside it is read and not placed (`p` None): the first
    placement fell back on the first line BELOW such a note, which put the
    change a line late (`-00046` of vol. 2), and on these four volumes the
    fallback is never needed (measured 2026-10-28)."""
    if lines_at is None:
        lines_at = printed_order(pages)[1]
    out = []
    for lines, _x, leaf in pages:
        for li, line in enumerate(lines):
            joined = " ".join(w[1] for w in line)
            for m in MARKER_RE.finditer(joined):
                if not (m.group("open") or m.group("close")):
                    continue
                n = int(m.group("n"))
                if not 1 <= n <= MAX_MEMBRANE:
                    continue
                if joined[:m.start()].strip():
                    continue            # inside a line of text: not the margin
                top, height, first, end = lines_at[(leaf, li)]
                note = {"leaf": leaf, "top": top, "n": n,
                        "d": bool(m.group("d")), "read": m.group(0).strip(),
                        "p": None, "line_words": 0, "how": None}
                if end > first:
                    note.update(p=first, line_words=end - first,
                                how="its own line")
                else:
                    level = [(min(t + h, top + height) - max(t, top), -t, f, e)
                             for (lf, i), (t, h, f, e) in lines_at.items()
                             if lf == leaf and i != li and e > f
                             and min(t + h, top + height) > max(t, top)]
                    if level:
                        _o, _t, f, e = max(level)
                        note.update(p=f, line_words=e - f,
                                    how="the line level with it")
                out.append(note)
    return out


def place(notes: list[dict], at_scan: list[int], at_text: list[int],
          starts: list[int]) -> None:
    """Give each note the index of the text word its line begins at, or None.

    A note is placed only where its line lies among anchors (`anchored`) and
    the anchors either side of it say the same word to within `SLACK`; where
    they differ, it is placed at the one writ that begins between them (a
    writ begins a paragraph, so a line beginning there is the writ's first),
    refused where two do, and placed at the later word where none does,
    which moves no writ to either side of it and refuses every writ that
    could begin inside its line. A note that would lie behind the one before
    is not placed. `why` says which of these held a note back."""
    last = -1
    for note in notes:
        note["at"], note["why"] = None, ""
        p = note.get("p")
        if p is None:
            note["why"] = "no line is printed beside it"
            continue
        if not anchored(p, at_scan, at_text):
            note["why"] = "its line lies where the scan and the text differ"
            continue
        lo, hi = locate(p, at_scan, at_text)       # `anchored`: hi - lo <= SLACK
        if lo != hi:
            inside = starts[bisect.bisect_left(starts, lo):
                            bisect.bisect_right(starts, hi)]
            if len(inside) > 1:
                note["why"] = "more than one writ may begin on its line"
                continue
            lo = inside[0] if inside else hi
        if lo < last:
            note["why"] = "it would lie behind the note before it"
            continue
        note["at"] = last = lo


def assign(starts: list[int], notes: list[dict]) -> list[tuple]:
    """(label or None, why, note) for each writ beginning at word `starts[i]`.

    The stretch a note opens is closed by the next note READ, placed or not:
    a note Tesseract read and the djvu text could not be made to show is a
    break in a place nobody knows, as much as a note it never read. Closing a
    stretch with the next PLACED note instead would give a writ past an
    unplaced `[m. 17.]` the membrane before it."""
    placed = [i for i, n in enumerate(notes) if n.get("at") is not None]
    ats = [notes[i]["at"] for i in placed]
    out = []
    for s in starts:
        k = bisect.bisect_right(ats, s) - 1
        if k < 0:
            out.append((None, REFUSED_BEFORE, None))
            continue
        i = placed[k]
        note = notes[i]
        nxt = notes[i + 1] if i + 1 < len(notes) else None
        if (nxt is None or nxt.get("at") is None
                or not follows((note["n"], note["d"]), (nxt["n"], nxt["d"]))):
            out.append((None, REFUSED_UNCLOSED, note))
            continue
        if note["at"] < s < note["at"] + note["line_words"]:
            out.append((None, REFUSED_ON_LINE, note))
            continue
        out.append((label_of(note["n"], note["d"]), "", note))
    return out


def printed_in_text(text: str | None) -> str | None:
    """The membrane a writ's own text prints at its head, or None."""
    m = OPENS_WITH_NOTE.match(text or "")
    return label_of(int(m.group("n")), bool(m.group("d"))) if m else None


def in_text(text: str, at: list[int]) -> list[tuple[int, str]]:
    """(the index of the first text word after it, label) for every note the
    volume's own text prints."""
    return [(bisect.bisect_left(at, m.end()),
             label_of(int(m.group("n")), bool(m.group("d"))))
            for m in IN_TEXT_NOTE.finditer(text)]


def witnessed(starts: list[int], notes: list[dict],
              witness: list[tuple[int, str]]):
    """Ask every note the text prints whether the scan prints it too.

    A note the text holds at word `x` agrees where a placed note of the scan
    reads the same membrane within `WITNESS_WORDS` of it, and then only a
    writ beginning between the two is in doubt: the text sets some notes at
    the head of their page. Where the scan places no such note, it read the
    figure otherwise or placed the note elsewhere (`[m. 5.]` where the text
    of vol. 4 prints `[m. 6.]`), so the stretches either side of `x` are in
    doubt. Asking instead the first writ that begins after `x` was wrong:
    where a membrane holds no writ's beginning (vol. 6's `[m. 2d.]`, 107
    words inside `-00822`), that writ is the next membrane's.

    -> (agrees, refutes, doubted, refused): (`x`, printed) for each note,
    the indexes of the writs in doubt, and the `id`s of the notes whose
    stretches are."""
    placed = [n for n in notes if n.get("at") is not None]
    ats = [n["at"] for n in placed]
    agrees, refutes, doubted, refused = [], [], set(), set()
    for x, printed in witness:
        same = [n["at"] for n in placed
                if label_of(n["n"], n["d"]) == printed
                and abs(n["at"] - x) <= WITNESS_WORDS]
        if same:
            q = min(same, key=lambda at: abs(at - x))
            agrees.append((x, printed))
            lo, hi = min(q, x), max(q, x)
            doubted.update(range(bisect.bisect_left(starts, lo),
                                 bisect.bisect_left(starts, hi)))
            continue
        refutes.append((x, printed))
        k = bisect.bisect_right(ats, x)
        for j in (k - 1, k):
            if 0 <= j < len(placed):
                refused.add(id(placed[j]))
    return agrees, refutes, doubted, refused


def survey_volume(conn: sqlite3.Connection, vol: str, cache: str,
                  text_dir: str = TEXTS) -> dict:
    """What the scan of one volume settles, and the cells it would write."""
    path = os.path.join(text_dir, vol + ".txt")
    rows = conn.execute(
        "SELECT e.id, e.slug, e.entry_text, e.membrane FROM entries e"
        " JOIN volumes v ON v.id = e.volume_id WHERE v.volume_code = ?"
        " ORDER BY e.entry_order", ("close/ia_" + vol,)).fetchall()
    rep = {"volume": vol, "entries": len(rows), "notes": 0, "placed": 0,
           "proposed": [], "refused": collections.Counter(), "unjudged": "",
           "slugs": [r[1] for r in rows]}
    if not os.path.exists(path):
        rep["unjudged"] = f"no text at {path}"
        return rep
    pages = ocr_tesseract.cached_pages(vol, cache, tops=True)
    if not pages or not any(p[0] for p in pages):
        rep["unjudged"] = f"no page of {vol} is cached in {cache}"
        return rep
    with open(path, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    chunks = parse_latin.split_entries(text)
    if len(chunks) != len(rows) or any(
            " ".join(ch.split()) != (r[2] or "")
            for (_s, ch), r in zip(chunks, rows)):
        rep["unjudged"] = ("the entries are not this text's chunks, so where"
                           " a writ begins is not known")
        return rep
    words, at = words_of(text)
    starts = []
    for s, _ch in chunks:
        first = re.compile(r"\S").search(text, s)
        starts.append(bisect.bisect_left(at, first.start() if first else s))
    scan, lines_at = printed_order(pages)
    at_scan, at_text = anchors(scan, words)
    notes = notes_on(pages, lines_at)
    place(notes, at_scan, at_text, starts)
    rep["notes"] = len(notes)
    rep["placed"] = sum(1 for n in notes if n["at"] is not None)
    rep["anchored"] = len(at_scan)
    given = assign(starts, notes)
    agrees, refutes, doubted, refused = witnessed(starts, notes,
                                                  in_text(text, at))
    ats = sorted(n["at"] for n in notes if n["at"] is not None)
    ends = starts[1:] + [len(words)]
    rep["text_agrees"], rep["text_refutes"] = agrees, refutes
    for w, (r, s, (label, why, note)) in enumerate(zip(rows, starts, given)):
        if r[3] is not None and str(r[3]).strip():
            rep["refused"]["already holds a membrane"] += 1
            continue
        if label is not None and not anchored(s, at_text, at_scan):
            label, why = None, REFUSED_UNALIGNED
        if label is not None and (id(note) in refused or w in doubted):
            label, why = None, REFUSED_BY_TEXT
        if label is not None:
            k = bisect.bisect_right(ats, s)
            if k < len(ats) and ats[k] < ends[w]:
                label, why = None, REFUSED_INSIDE
        if label is not None and SCHEDULE_RE.search(r[2] or ""):
            label, why = None, REFUSED_SCHEDULE
        if label is None:
            rep["refused"][why] += 1
            continue
        rep["proposed"].append({
            "table": "entries", "row_id": str(r[0]), "slug": r[1],
            "column": "membrane", "old": refile._as_written(r[3]),
            "new": label,
            "why": (f"leaf {note['leaf']} prints {note['read']!r} beside"
                    f" {note['how']}, which the scan's words and the text's"
                    f" place at or before where this writ begins, and the"
                    f" next note read is this membrane or the one after it"),
            "status": "proposed", "proposed_by": PROPOSER,
            "decided_by": "", "note": ""})
    return rep


def survey(conn: sqlite3.Connection, cache: str,
           volumes=VOLUMES, text_dir: str = TEXTS) -> list[dict]:
    return [survey_volume(conn, v, cache, text_dir) for v in volumes]


WITHDRAWN = ("no longer proposed: the survey refuses this writ now (from"
             " 2026-10-28, an entry a note the scan prints falls inside, and a"
             " writ whose text marks a schedule, are not written)")


def unjudged_slugs(reps: list[dict]) -> frozenset:
    """Every entry of a volume this run could not judge, which a `proposed`
    ledger row of is left exactly as it is (`refile.write_cells(keep=)`)."""
    return frozenset(s for r in reps if r["unjudged"] for s in r["slugs"])


def apply(conn: sqlite3.Connection, cells: list[dict],
          unjudged: frozenset = frozenset(), path: str | None = None,
          write: bool = True) -> int:
    """Write the cells, every original on disk first (`refile.write_cells`).
    `write=False` saves the ledger and stops, which is `--write-ledger`."""
    return refile.write_cells(conn, cells, path or LEDGER,
                              decided_by=PROPOSER, withdrawn=WITHDRAWN,
                              undo="--revert", write=write,
                              keep=frozenset(unjudged), owner=PROPOSER)


def revert(conn: sqlite3.Connection,
           path: str | None = None) -> tuple[int, list[str]]:
    """Put back every membrane this corpus still holds as the ledger wrote
    it. -> (cells, the rows left alone and why)."""
    return refile.revert_cells(conn, path or LEDGER, owner=PROPOSER)


def held(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """What THIS corpus holds of every membrane the ledger says was written.

    -> {"entries", "written", "unwritten", "drifted", "absent", "proposed"}.
    Only `acted` rows are asked, and what each holds is read off the corpus
    (`refile._holds`). A proposal nobody has written is not a membrane the
    corpus lost: counting it, as `refile.entries_held` does every row not
    withdrawn, turned the gate red over the 7,087 proposals of 2026-10-27,
    with `--apply` as its remedy, when half of them were wrong (the review
    of that day). One cell per writ, so a row is an entry."""
    out = {"entries": 0, "written": [], "unwritten": [], "drifted": [],
           "absent": 0, "proposed": 0}
    for r in refile.read_day_ledger(path or LEDGER):
        if r.get("status") == "proposed":
            out["proposed"] += 1
        if r.get("status") != "acted":
            continue
        h = refile._holds(conn, r)
        if h == "gone":
            out["absent"] += 1
            continue
        out["entries"] += 1
        out[{"new": "written", "old": "unwritten"}.get(h, "drifted")].append(
            r["slug"])
    return out


COMPANIONS = """
Nothing derives from `membrane`: a citation and the entry page read it as
they are served. Re-stamp the corpus so its build date says it changed:

    python3 -c "from etl import db; c = db.connect('<db>');\\
 db.stamp_corpus(c); c.commit()"
"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("db")
    ap.add_argument("--cache",
                    help="the Tesseract cache (data/aalt/tess_cache.nosync);"
                         " every mode but --revert reads it")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--write-ledger", action="store_true",
                      help="save the proposals and every original; the"
                           " corpus is not written")
    mode.add_argument("--apply", action="store_true",
                      help="write the membranes, every original on disk"
                           " first")
    mode.add_argument("--revert", action="store_true",
                      help="put back every membrane the corpus still holds"
                           " as the ledger wrote it")
    ap.add_argument("--ledger", default=LEDGER)
    a = ap.parse_args(argv)
    if a.revert:
        if not os.path.exists(a.ledger):
            print(f"no ledger at {a.ledger}: nothing records what was"
                  " written, so nothing can be put back", file=sys.stderr)
            return 2
        conn = db.connect(a.db)
        try:
            n, left = revert(conn, a.ledger)
        except RuntimeError as e:
            print(e, file=sys.stderr)
            return 1
        print(f"put back {n:,} membranes recorded in {a.ledger}")
        for s in left:
            print(f"    left: {s}")
        return 0
    if not a.cache:
        print("--cache is required: the membranes are read off the cached"
              " pages. Nothing judged", file=sys.stderr)
        return 2
    if not os.path.isdir(a.cache):
        print(f"no cache at {a.cache}: nothing judged", file=sys.stderr)
        return 2
    conn = db.connect(a.db, readonly=not a.apply)
    reps = survey(conn, a.cache)
    proposals, judged = [], 0
    for r in reps:
        line = (f"{r['volume']}: {r['entries']:,} entries, {r['notes']} notes"
                f" read, {r['placed']} placed in the text,"
                f" {len(r['proposed']):,} proposed")
        if r["unjudged"]:
            line += f"; UNJUDGED: {r['unjudged']}"
        else:
            judged += 1
            line += (f"; of the notes its text prints, the scan places"
                     f" {len(r.get('text_agrees', []))} and not"
                     f" {len(r.get('text_refutes', []))}")
        print(line)
        for why, n in sorted(r["refused"].items()):
            print(f"    refused {n:,}: {why}")
        proposals += r["proposed"]
    print(f"{len(proposals):,} membranes proposed in {judged} of"
          f" {len(reps)} volumes")
    if a.write_ledger or a.apply:
        keep = unjudged_slugs(reps)
        try:
            n = apply(conn, proposals, keep, a.ledger, write=a.apply)
        except RuntimeError as e:
            print(e, file=sys.stderr)
            return 1
        rows = refile.read_day_ledger(a.ledger)
        print(f"{a.ledger}: {len(rows):,} rows, "
              + ", ".join(f"{k:,} {s}" for s, k in sorted(collections.Counter(
                  r.get("status") for r in rows).items()))
              + (f"; {len(keep):,} entries of an unjudged volume left as"
                 " they were" if keep else ""))
        if a.apply:
            print(f"wrote {n:,} membranes to the corpus")
            if n:
                print(COMPANIONS)
        else:
            print("the corpus is not written")
    return 0 if judged == len(reps) else 2


if __name__ == "__main__":
    sys.exit(main())
