"""The Calendarium's last headings name the king first: 103 rows given their year.

The Record Commission's Calendarium Inquisitionum heads each section of the
escheators' files with its regnal year, and `etl.aalt.parse_escheat` reads
the year word, the king's house and his ordinal from it: "Escaet' de anno
Decimo Ricardi Secundi." Volume III closes with four sections that print the
king FIRST:

    Escaet' de anno Henrici Quarti Undecimo.
    Escaet' de anno Regis Henrici Quarti Duodecimo.
    ... Regis Henrici Quarti Tertiodecimo.   ... Regis Henrici Quarti Quartodecimo.

`parse_escheat.HEAD_RE` takes the first two words after "anno" for the year,
so it read "Henrici Quarti" as 4 (`fold` turns a closing -i into -o, and
"quarti" folds to "quarto") and found no king. A 4 after 10 Henry IV is a drop
that cannot be a coronation, so `runs` marked the section suspect, and every
row under it was left with no regnal year, filed under Edward I and cited
"Esc. 4". The three headings after it were never found as headings: their year
word follows "Regis Henrici Quarti", so `HEAD_RE` has nothing to read, and
they stand inside the rows' own text.

Measured on the served corpus of 2026-11-18, both scans of the volume
(`ia_10623132bsb` and `ia_india.history.resource.74588`) end in such a run:
87 and 109 rows after 10 Henry IV, with no regnal year, and in each the
headings of 12, 13 and 14 Henry IV inside three of the rows' texts, ascending.
14 Henry IV is the last year of the reign, so no boundary is missing.

What this pass reads is what the parser stored: the heading in
`raw_date_text` and the headings inside `entry_text`. Nothing is read again
from a scan. A row takes the year of the last heading before it, which is the
parser's own rule (`parse_text`: a row belongs to the section whose mark
precedes it), but ONLY on a page that prints no heading. The book sets two
columns to a page and the scan reads them as one, so on a page that prints a
heading a row's place beside it says nothing of its year: an independent
review of the first version, which wrote all 194 rows of the two runs, found
the proofs of age that close 13 Henry IV (left column) after the 14 heading
(right column) in `10623132bsb`, written 14 (`-02791` Harington, `-02792`
Botreaux). A page is found by the running head the book prints on every page
(`parse_escheat.TITLE_RE`); one the scan lost joins two pages into one,
which holds back more rows, never fewer. 93 rows stand on such pages and are
held; 103 are written. Each row is written as
`parse_text` writes a dated row of this book: `regnal_year`, the reign
(`monarch_id`), `year` (`reigns.reign_year` with no month: the calendar year
the regnal year began), `date_confidence` "inferred", and the reference
"Esc. 11 Henry IV, n. 8". `entry_date` stays empty: a regnal year is not a
day. A row under a heading found inside the text also takes that heading as
its `raw_date_text`, so the page shows the words its year was read from.

A run is written only where every test holds, and refused whole otherwise:

  * its heading prints a house, the king's ordinal and a year word, and the
    king is one this book's dated rows already hold;
  * the row before it is dated by the parser in the same reign and an
    earlier year (the book is chronological), and no row after it is dated
    earlier;
  * every heading inside it names the same king, its years ascend, and none
    follows "obiit" (a recital of a death, `parse_escheat._OBIIT_RE`);
  * no row of it holds a regnal year already.

The two scans are one book read twice, so they witness each other, though
not where both read a page alike. Of the written rows, 19 records match by
name across the scans (difflib 0.8 or more) and all 19 take the same year.
Isabel Crane's "melius inquirendum" took 13 Henry IV in one scan and 14 in
the other under the first version; both rows stand on a heading's page, and
both are also held by name (`HELD`).

A run the parser left that this pass leaves too, measured the same day:
"anno undecimo Regis Ricardi Secundi" (314 and 26 rows) prints the year
first, and in both scans it stands between 15 or 13 Richard II and 16, inside
the sixteenth year's escheats: a recital of the forfeitures of 11 Richard II,
not a heading. Writing 11 there would have been wrong for every row.

Every cell goes through `etl.refile.write_cells`, its original first, in
`data/aalt/escheat_years_read_king_first.csv`. `--revert` puts them back.

    python3 -m etl.escheatyears <db>            # report, read-only
    python3 -m etl.escheatyears <db> --apply    # write (ledger first)
    python3 -m etl.escheatyears <db> --revert   # put the originals back
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import re
import sqlite3
import sys

from etl import refile
from etl.aalt import reigns
from etl.aalt import parse_escheat
from etl.aalt.parse_escheat import _OBIIT_RE, TITLE_RE
from etl.aalt.parse_latin import ORDINALS
from etl.db import connect
from etl.regnalfromdate import stated_regnal_sql

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join(ROOT, "data", "aalt", "escheat_years_read_king_first.csv")
PROPOSER = "etl.escheatyears"
WITHDRAWN = ("no longer proposed: the row stands on a page that prints a"
             " heading, where the scan reads two columns as one, or its run"
             " no longer reads so")

# "anno [Regis] Henrici Quarti Undecimo": the house, the king's ordinal (a
# genitive), then the year (an ablative). "ano." is the scan's, once.
KING_FIRST_RE = re.compile(
    r"(?i)\ban{1,2}[o0]\.?\s+(?:regis\.?\s+)?"
    r"(?P<house>henrici|ricardi|edwardi)\.?\s+"
    r"(?P<king>[a-z]{4,8})\.?\s+(?P<year>[a-z]{5,14})"
    r"(?:\.?[\s-]+(?P<unit>[a-z]{4,10}))?")
TENS = {10, 20, 30, 40, 50}
HOUSES = {"henrici": "henry", "ricardi": "richard", "edwardi": "edward"}
# The king's ordinal is a genitive: "Quarti", never the year's "Quarto".
KING_ORDINALS = {"primi": "I", "secundi": "II", "tertii": "III",
                 "tercii": "III", "quarti": "IV", "quinti": "V",
                 "sexti": "VI", "septimi": "VII"}
# How long a truncated word must be to stand for the one word it begins:
# "Undecim." is undecimo, and no other ordinal begins so.
MIN_PREFIX = 6
OBIIT_WINDOW = 40
LEFT = "held earlier, beside rows this pass wrote"
# Isabel Crane's "melius inquirendum": 13 Henry IV in one scan, 14 in the
# other (the record beside the heading falls on either side of it).
HELD = {"ipm-ia_10623132bsb-02788": "14 Henry IV here, 13 in the other scan",
        "ipm-ia_india.history.resource.74588-03461":
            "13 Henry IV here, 14 in the other scan"}


def _letters(word: str | None) -> str:
    return re.sub(r"[^a-z]", "", (word or "").lower())


def _one(word: str, table: dict, floor: int):
    """The value `word` names in `table`: exactly, or as the one key it
    begins (a word the scan cut short); None where it names none or two."""
    if word in table:
        return table[word]
    if len(word) < floor:
        return None
    hits = {v for k, v in table.items() if k.startswith(word)}
    return hits.pop() if len(hits) == 1 else None


def year_word(word: str | None) -> int | None:
    """The regnal year a Latin ordinal word prints: "Undecimo" 11,
    "Tertiodecimo" 13 (`parse_latin.ORDINALS` spells it "terciodecimo")."""
    w = _letters(word).replace("tertio", "tercio")
    return _one(w, ORDINALS, MIN_PREFIX) if w else None


def reign_of(house: str | None, king: str | None) -> str | None:
    """The reign a house and a genitive ordinal name: Henrici Quarti, hen4."""
    roman = _one(_letters(king), KING_ORDINALS, 5)
    name = HOUSES.get(_letters(house))
    return reigns.reign_named(name, roman) if name and roman else None


def headings_in(text: str | None) -> list[dict]:
    """Every king-first heading `text` prints, in order: {at, reign, regnal,
    words}. One that follows "obiit" is a recital of a death and is left."""
    out = []
    for m in KING_FIRST_RE.finditer(text or ""):
        if _OBIIT_RE.search(text[max(0, m.start() - OBIIT_WINDOW):m.start()]):
            continue
        reign, n = reign_of(m["house"], m["king"]), year_word(m["year"])
        unit = year_word(m["unit"])
        if n in TENS and unit and unit < 10:
            n += unit                    # "Decimo septimo" is 17, not 10
        if reign and n:
            out.append({"at": m.start(), "reign": reign, "regnal": n,
                        "words": " ".join(m.group(0).split())})
    return out


def _rows(conn: sqlite3.Connection) -> dict:
    """Every row `parse_escheat` wrote, by volume, in printed order."""
    stated = stated_regnal_sql(conn, "e")
    vols: dict = collections.defaultdict(list)
    for r in conn.execute(
            "SELECT e.id, e.slug, e.volume_id, e.entry_order, e.raw_date_text,"
            f"      {stated} AS regnal, e.regnal_year,"
            "       m.short_code AS reign, e.monarch_id,"
            "       e.year, e.date_confidence, e.source_ref, e.entry_text,"
            "       e.entry_date, e.is_canonical"
            "  FROM entries e"
            "  JOIN roll_types rt ON rt.id = e.roll_type_id"
            "  LEFT JOIN monarchs m ON m.id = e.monarch_id"
            " WHERE rt.code = 'ipm' AND e.source_ref LIKE '% Esc. %'"
            " ORDER BY e.volume_id, e.entry_order, e.id"):
        vols[r["volume_id"]].append(dict(r))
    return vols


def _runs(rows: list[dict]) -> list[tuple[int, int]]:
    """(first, last+1) of each run of rows under one stored heading."""
    out, start = [], 0
    for i in range(1, len(rows) + 1):
        if i == len(rows) or rows[i]["raw_date_text"] != rows[start]["raw_date_text"]:
            out.append((start, i))
            start = i
    return out


def _breaks(text: str | None, upto: int | None = None) -> int:
    """How many pages turn inside `text` (before `upto`): the running head
    the book prints on every page ("Calendarium Inquis' post Mortem")."""
    return len(TITLE_RE.findall((text or "")[:upto]))


def _heading_pages(rows: list[dict], a: int, b: int) -> set[int]:
    """The rows of run a..b (indices into the run) that touch a page on
    which a heading of this run is printed.

    The book sets two columns to a page and the scan reads them as one, so
    on a page that prints a heading the rows before and after it are the
    two columns interleaved, and a row's place beside the heading says
    nothing of its year: in `10623132bsb` the proofs of age that close 13
    Henry IV (left column) come after the 14 heading (right column). A page
    that prints no heading holds one section only. A running head the scan
    lost joins two pages into one, which holds back more, never less."""
    page = sum(_breaks(r["entry_text"]) for r in rows[:a])
    heads = {page}                                   # the run's own heading
    spans = []
    for r in rows[a:b]:
        n = _breaks(r["entry_text"])
        spans.append((page, page + n))
        for h in headings_in(r["entry_text"]):
            heads.add(page + _breaks(r["entry_text"], h["at"]))
        page += n
    return {i for i, (lo, hi) in enumerate(spans)
            if any(lo <= p <= hi for p in heads)}


REF_RE = re.compile(r"^(?P<ident>\S+) Esc\. \d+(?: [A-Z][a-z]+ [IVX]+)?"
                    r"(?P<tail>, n\. \d+)?$")


def _judge(rows: list[dict], a: int, b: int, held: set) -> tuple:
    """(years for rows a..b, refusal or None) for one run."""
    run = rows[a:b]
    if any(r["regnal"] is not None or r["regnal_year"] is not None
           for r in run):
        return None, None                       # the parser read it: not ours
    heads = headings_in(run[0]["raw_date_text"])
    if not heads or heads[0]["at"] > 80:
        return None, None                       # no king-first heading
    reign, n = heads[0]["reign"], heads[0]["regnal"]
    before = rows[a - 1] if a else None
    if before and before["regnal"] is not None and any(
            h["reign"] == reign for h in headings_in(before["raw_date_text"])):
        # a dated row under a king-first heading is this pass's own: the
        # parser dates none. So these are the rows it held of a run it wrote.
        return None, LEFT
    if reign not in held:
        return None, f"names {reign}, a king this book's dated rows never hold"
    if not (before and before["reign"] == reign and before["regnal"] is not None
            and before["regnal"] < n):
        return None, ("the row before is not an earlier year of the same king"
                      " (the book runs forward)")
    words = heads[0]["words"]
    years = []
    for r in run:
        if not reigns.reign_year(reign, n, None):
            return None, f"{reign} never reached year {n}"
        years.append((n, words))
        for h in headings_in(r["entry_text"]):
            if h["reign"] != reign or h["regnal"] < n:
                return None, (f"a heading inside {r['slug']} reads"
                              f" {h['regnal']} {h['reign']} after {n} {reign}")
            if h["regnal"] > n:
                n, words = h["regnal"], h["words"]
    on_page = _heading_pages(rows, a, b)
    years = [None if i in on_page else y for i, y in enumerate(years)]
    after = rows[b] if b < len(rows) else None
    if after and after["regnal"] is not None and after["reign"] == reign \
            and after["regnal"] < n:
        return None, "the row after it is dated earlier than its last heading"
    return years, None


def survey(conn: sqlite3.Connection) -> dict:
    """Every run of Calendarium rows under a king-first heading, judged.

    -> {"runs": [(volume, first slug, last slug, Counter of years)],
        "refused": [(volume, first slug, rows, why)], "cells": [...]}"""
    ids = dict(conn.execute("SELECT short_code, id FROM monarchs").fetchall())
    names = dict(conn.execute("SELECT id, volume_code FROM volumes").fetchall())
    got = {"runs": [], "refused": [], "cells": [], "rows": 0, "held": [],
           "on_a_heading_page": 0, "left_beside_a_write": 0}
    for vol, rows in _rows(conn).items():
        held = {r["reign"] for r in rows if r["regnal"] is not None}
        got["held"] += [(r["slug"], HELD[r["slug"]]) for r in rows
                        if r["slug"] in HELD and r["regnal_year"] is None]
        for a, b in _runs(rows):
            if all(r["slug"] in HELD for r in rows[a:b]):
                continue                 # its neighbours written, it stands alone
            years, why = _judge(rows, a, b, held)
            if why == LEFT:
                got["left_beside_a_write"] += b - a
                continue
            if why:
                got["refused"].append((names.get(vol), rows[a]["slug"], b - a,
                                       why))
            if not years:
                continue
            counts = collections.Counter(
                y[0] for r, y in zip(rows[a:b], years)
                if y and r["slug"] not in HELD)
            got["runs"].append((names.get(vol), rows[a]["slug"],
                                rows[b - 1]["slug"], counts))
            reign = headings_in(rows[a]["raw_date_text"])[0]["reign"]
            for r, year in zip(rows[a:b], years):
                if year is None:
                    got["on_a_heading_page"] += 1
                    continue
                n, words = year
                if r["slug"] in HELD:
                    continue
                got["rows"] += 1
                why = (f"the heading \"{words}\" prints {n}"
                       f" {reigns.KING_NAMES[reign]}, the king first, which"
                       " parse_escheat.HEAD_RE read as the year")
                new = {"regnal_year": n, "monarch_id": ids[reign],
                       "year": reigns.reign_year(reign, n, None),
                       "date_confidence": "inferred"}
                m = REF_RE.match(r["source_ref"] or "")
                if m:
                    new["source_ref"] = (f"{m['ident']} Esc. {n}"
                                         f" {reigns.KING_NAMES[reign]}"
                                         f"{m['tail'] or ''}")
                own = headings_in(r["raw_date_text"])
                if not own or own[0]["words"] != words:
                    new["raw_date_text"] = words    # a heading in the text

                for col, value in new.items():
                    if r[col] != value:
                        got["cells"].append(dict(
                            refile._row("entries", r["id"], r["slug"], col,
                                        r[col], value, why),
                            proposed_by=PROPOSER))
    return got


# --- the second rule: a section between two dated years of one king --------

BETWEEN_LEDGER = os.path.join(ROOT, "data", "aalt",
                              "escheat_years_between_their_neighbours.csv")
BETWEEN_WITHDRAWN = ("no longer proposed: the row stands on a page that prints"
                     " a heading, or its run no longer stands alone between"
                     " two dated years of one king")
# "Prima pars", "Secunda. Pars": a heavy year is printed in two halves, both
# headed, so a heading that names a part may be the second half of the year
# before (`parse_escheat.runs`).
PART_RE = re.compile(r"(?i)\bpar[st]\b")
# Which half: "Prima pars efcaet' de anno ...", "| Secunda pars ef de anno".
FIRST_PART_RE = re.compile(r"(?i)\bprim\w*\.?\s*par[st]\b")
SECOND_PART_RE = re.compile(r"(?i)\bsecund\w*\.?\s*par[st]\b")
# The word after the tens, where HEAD_RE's four-letter floor dropped it:
# "quadragefina pri" is 41, and read as 40 alone it would fit 42.
_UNIT_RE = re.compile(r"[A-Za-zÀ-ſ]{3,14}")
_HOUSE_RE = re.compile(r"(?i)(?:Ed[wb]|Hen|Ric)")
# The year volumes III and IV print in their running heads, beside the
# king: "13 Ric. II.", "18 Edw. IV." (volume II prints the king alone). A
# number after "anno", "a°" or "obiit" is a recital, not a head.
RUNNING_YEAR_RE = re.compile(
    r"(?<![A-Za-z\d])(?P<n>\d{1,2})\s*[.,]?\s*(?P<house>R[ijl1]c|Rje|Ed[wbp]|Epw|Ediw|Hen)")
_HOUSE_LETTER = {"edward": "e", "richard": "r", "henry": "h"}
# The two scans of one book, which witness each other's headings.
OTHER_SCAN = {"ipm/ia_10623131bsb": "ipm/ia_india.history.resource.74663",
              "ipm/ia_10623132bsb": "ipm/ia_india.history.resource.74588"}
OTHER_SCAN.update({v: k for k, v in list(OTHER_SCAN.items())})
# Headings read on a crop of their scan, one row a run: where the stored
# words cannot read the year between ("quadragefimo fapiimo", a ten and a
# unit under the floor), the page itself was read. Keyed by the run's first
# row AND the words stored for its heading, so a re-parse that moves either
# leaves the reading unasked.
HEADINGS_SEEN = os.path.join(ROOT, "data", "aalt",
                             "escheat_headings_seen.csv")


def read_headings_seen(path: str | None = None) -> dict:
    """{first slug: reading}, from `escheat_headings_seen.csv`: the heading
    a run's first page prints, read on a crop of the scan. `confirmed` names
    the year and king it prints; `rejected` a heading the reader refused.
    `pages_read` names the run's first page and the next heading's, read
    whole: every row from the first slug to `last_slug` is printed under the
    run's own heading (whatever of the year before its first page prints
    stands in rows before the run, and nothing of the year after above the
    next heading), so no row of that run is held as on a heading's page. A
    missing file reads as no reading."""
    path = path or HEADINGS_SEEN
    if not os.path.exists(path):
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    slugs = [r["slug"].strip() for r in rows]
    twice = sorted({s for s in slugs if slugs.count(s) > 1})
    if twice:
        raise ValueError(f"{os.path.basename(path)} reads {twice[0]} twice:"
                         " one reading a run")
    return {r["slug"].strip(): {
                    "stored": r["stored"], "printed": r["printed"].strip(),
                    "regnal": (int(r["regnal_year"])
                               if (r["regnal_year"] or "").strip() else None),
                    "reign": r["reign"].strip(),
                    "status": r["status"].strip(),
                    "decided_by": r["decided_by"].strip(),
                    "identifier": r["identifier"].strip(),
                    "leaf": r["leaf"].strip(), "note": r["note"].strip(),
                    "last_slug": (r.get("last_slug") or "").strip(),
                    "pages_read": (r.get("pages_read") or "").strip()}
            for r in rows}


def _read_on_its_scan(seen: dict | None, first: dict) -> dict | None:
    """The reading of this run's heading, where its first row and stored
    words are the ones read."""
    read = (seen or {}).get(first["slug"])
    if read is None or read["stored"] != (first["raw_date_text"] or ""):
        return None
    return read


def stored_year_head(text: str | None) -> dict | None:
    """The year-first heading a row's stored `raw_date_text` prints, read
    word by word: {words, tens, unit, unit_word, part}. `tens` is what the
    first year word reads (`parse_escheat._nearest`, None where it reads
    nothing), `unit` the second's. None where the text prints no heading
    with the book's own marker ("Escaet' de anno ...")."""
    text = text or ""
    for m in parse_escheat.HEAD_RE.finditer(text):
        if not m.group("esc"):
            continue
        if _OBIIT_RE.search(text[max(0, m.start() - OBIIT_WINDOW):m.start()]):
            continue
        if m.group("num"):
            return None                  # an Arabic year: the parser's own
        unit_word = m.group("w2")
        if not unit_word:
            nxt = _UNIT_RE.search(text, m.end("w1"))
            if nxt and not _HOUSE_RE.match(nxt.group(0)) \
                    and not text[m.end("w1"):nxt.start()].strip(" .,:;'’-"):
                unit_word = nxt.group(0)
        return {"words": " ".join(m.group(0).split()),
                "tens": parse_escheat._nearest(m.group("w1")),
                "unit": parse_escheat._nearest(unit_word) if unit_word else None,
                "unit_word": unit_word,
                "part": bool(PART_RE.search(text[:m.end()]))}
    return None


def reads_as(head: dict, n: int) -> bool:
    """Do a heading's legible words print year `n`, and no other word of it
    print another? The first word must read: all of `n` ("Undecimo" 11), or
    its ten ("Decimo" for 13, "quadragesimo" for 47); a unit that reads must
    be `n`'s."""
    if head["tens"] == n and head["unit"] is None:
        return True
    if n % 10 and n > 10 and head["tens"] == n // 10 * 10:
        return head["unit"] is None or head["unit"] == n % 10
    return False


def running_years(text: str | None, reign: str) -> list[int]:
    """The years `text`'s running heads print beside `reign`'s house."""
    letter = _HOUSE_LETTER.get(reigns.HOUSE_OF.get(reign) or "")
    out = []
    for m in RUNNING_YEAR_RE.finditer(text or ""):
        before = (text[max(0, m.start() - 12):m.start()]).lower()
        if "anno" in before or "obiit" in before or "a°" in before \
                or "ob" in before[-6:]:
            continue
        if letter and m["house"][0].lower() == letter:
            out.append(int(m["n"]))
    return out


def _section_heads_in(text: str | None) -> list[int]:
    """Where a row's own text prints a section heading ("Escaet' de anno
    ..."), not after "obiit": a heading the parser missed."""
    text = text or ""
    return [m.start() for m in parse_escheat.HEAD_RE.finditer(text)
            if m.group("esc")
            and not _OBIIT_RE.search(text[max(0, m.start() - OBIIT_WINDOW):
                                          m.start()])]


def _rows_on_a_heading_page(rows: list[dict], a: int, b: int) -> set[int]:
    """The rows of run a..b on the page its own heading prints on or on the
    page the next run's heading prints on: two columns read as one, so a
    row's place beside a heading says nothing of its year there."""
    page = sum(_breaks(r["entry_text"]) for r in rows[:a])
    first, spans = page, []
    for r in rows[a:b]:
        n = _breaks(r["entry_text"])
        spans.append((page, page + n))
        page += n
    return {i for i, (lo, hi) in enumerate(spans)
            if lo <= first <= hi or lo <= page <= hi}


def _judge_between(rows: list[dict], a: int, b: int, held: set,
                   other: dict | None, readings: dict | None = None) -> tuple:
    """(year, refusal) for one run under a heading the parser left. A
    heading read on its scan (`read_headings_seen`) stands in for the stored
    words and the running heads; every other test is asked as before."""
    run = rows[a:b]
    if any(r["regnal"] is not None or r["regnal_year"] is not None
           for r in run):
        return None, None                       # the parser read it: not ours
    head = stored_year_head(run[0]["raw_date_text"])
    if head is None:
        return None, None                       # no year-first heading
    before = rows[a - 1] if a else None
    after = rows[b] if b < len(rows) else None
    if not (before and after and before["regnal"] is not None
            and after["regnal"] is not None
            and before["reign"] == after["reign"]):
        return None, "not between two rows the parser dated under one king"
    reign, n = before["reign"], before["regnal"] + 1
    if after["regnal"] != n + 1:
        room = ("more than one year could stand there"
                if after["regnal"] > n + 1 else "no whole year stands there")
        return None, (f"between {before['regnal']} and {after['regnal']}"
                      f" {reign}: {room}")
    if head["part"]:
        return None, "its heading names a part, which may be the year before's"
    if PART_RE.search(after["raw_date_text"] or ""):
        return None, ("the year after is printed in parts, so its first half"
                      " may stand in this run under a heading the scan lost")
    if PART_RE.search(before["raw_date_text"] or ""):
        return None, ("the year before is printed in parts, so its second"
                      " half may be this")
    read = _read_on_its_scan(readings, run[0])
    if read is not None:
        if read["status"] != "confirmed":
            return None, f"its heading was refused on its scan: {read['note']}"
        if read["regnal"] is None:
            return None, "its scan reading names no year"
        if read["reign"] != reign:
            return None, (f"its scan prints {read['regnal']} {read['reign']},"
                          f" not {n} {reign}")
        if read["regnal"] != n:
            return None, f"its scan prints {read['regnal']}, not {n}"
    elif not reads_as(head, n):
        return None, (f"its heading \"{head['words']}\" does not read {n}"
                      f" (first word {head['tens']}, unit {head['unit']})")
    if reign not in held or not reigns.reign_year(reign, n, None):
        return None, f"{reign} never reached year {n}"
    for r in run:
        if _section_heads_in(r["entry_text"]):
            return None, f"{r['slug']} prints a heading of its own"
    on_page = _rows_on_a_heading_page(rows, a, b)
    if read is not None and read["pages_read"] \
            and read["last_slug"] == run[-1]["slug"]:
        on_page = set()          # both heading pages read whole on the scan
    if read is None and head["unit"] is None and head["tens"] != n:
        # its ten alone fits every year of that ten, and this book prints a
        # year twice with no part word (41 Edward III, in both scans): the
        # bracket alone is no witness, so the running heads must print n
        seen = [y for i, r in enumerate(run) if i not in on_page
                for y in running_years(r["entry_text"], reign)]
        if not seen or set(seen) != {n}:
            return None, (f"its heading reads only its ten, and the running"
                          f" heads of its rows print {sorted(set(seen)) or 'no year'},"
                          f" not {n} alone")
    return ([None if i in on_page else n for i in range(len(run))],
            None)


def _does_not_contradict(head: dict, n: int) -> bool:
    """Do a heading's legible words, where they read at all, read only
    year `n`? (Words that read nothing contradict nothing.)"""
    if head["tens"] is not None and head["tens"] not in (n, n // 10 * 10):
        return False
    return head["unit"] is None or (n % 10 != 0 and head["unit"] == n % 10)


def _other_scan_first_part(other: list[dict] | None, reign: str,
                           n: int) -> bool:
    """Does the book's other scan hold a first part ("Prima pars") that its
    parser dated `n` of `reign`?"""
    for a, b in _runs(other or []):
        r = other[a]
        if FIRST_PART_RE.search(r["raw_date_text"] or "") \
                and r["reign"] == reign and r["regnal"] == n:
            return True
    return False


def _judge_first_part(rows: list[dict], a: int, b: int,
                      other: list[dict] | None,
                      readings: dict | None = None) -> tuple | None:
    """(years, refusal, (reign, n, reason)) for a run the parser left under
    a heading naming the FIRST part of a year ("Prima pars"), or None where
    the run is not one.

    The book prints a heavy year in two parts, each headed, the second
    ("Secunda pars") straight after the first. So where the run after this
    one is a second part the parser dated n, this run's own legible words
    read n (its unit, where its ten is lost: "triccfinio quintó" is 35), the
    row before is an earlier year of the same king, and the book's other
    scan dates its own first part n, the run is n's first part. `between`'s
    guess (the row before plus one) does not apply: a year printed in two
    may follow years whose headings the scan lost. A heading that reads
    only its unit fits every decade, so the row before must stand within
    ten years of n; and the second part's own legible words, where they
    read, must not read another year. Rows on either heading's page are
    held, as `_judge_between` holds them: the page may print another year
    (in `10623131bsb` 44 Edward III begins on the page where 43's second
    part ends). A heading read on its scan (`read_headings_seen`) must
    print n, and where it was read whole to the run's last row, nothing is
    held."""
    run = rows[a:b]
    if any(r["regnal"] is not None or r["regnal_year"] is not None
           for r in run):
        return None                             # the parser read it: not ours
    head = stored_year_head(run[0]["raw_date_text"])
    if head is None or not FIRST_PART_RE.search(run[0]["raw_date_text"] or ""):
        return None
    before = rows[a - 1] if a else None
    after = rows[b] if b < len(rows) else None
    if not (before and after and before["regnal"] is not None
            and after["regnal"] is not None
            and before["reign"] == after["reign"]):
        return None, "not between two rows the parser dated under one king", None
    reign, n = after["reign"], after["regnal"]
    if not SECOND_PART_RE.search(after["raw_date_text"] or ""):
        return None, ("a first part, and the run after names no second part"), None
    if not before["regnal"] < n:
        return None, (f"a first part of {n} after {before['regnal']} {reign}:"
                      " the book runs forward"), None
    second = stored_year_head(after["raw_date_text"])
    if second is not None and not _does_not_contradict(second, n):
        return None, (f"its second part's heading \"{second['words']}\" reads"
                      f" another year than {n} (first word {second['tens']},"
                      f" unit {second['unit']})"), None
    unit_alone = (head["tens"] is None and n % 10
                  and head["unit"] == n % 10)
    if not (unit_alone or reads_as(head, n)):
        return None, (f"its heading \"{head['words']}\" does not read {n}"
                      f" (first word {head['tens']}, unit {head['unit']})"), None
    if unit_alone and not before["regnal"] > n - 10:
        return None, (f"its heading reads only its unit, and the row before"
                      f" ({before['regnal']}) is more than ten years before"
                      f" {n}"), None
    if not reigns.reign_year(reign, n, None):
        return None, f"{reign} never reached year {n}", None
    if not _other_scan_first_part(other, reign, n):
        return None, (f"a first part of {n} {reign}, and the other scan dates"
                      " no first part of it"), None
    for r in run:
        if _section_heads_in(r["entry_text"]):
            return None, f"{r['slug']} prints a heading of its own", None
    read = _read_on_its_scan(readings, run[0])
    if read is not None:
        if read["status"] != "confirmed":
            return None, f"its heading was refused on its scan: {read['note']}", None
        if read["regnal"] != n or read["reign"] != reign:
            return None, (f"its scan prints {read['regnal']} {read['reign']},"
                          f" not {n} {reign}"), None
    on_page = _rows_on_a_heading_page(rows, a, b)
    if read is not None and read["pages_read"] \
            and read["last_slug"] == run[-1]["slug"]:
        on_page = set()          # its first page read whole on the scan
    reads = (f"its unit reads {n % 10}" if unit_alone
             else f"its legible words read {n}")
    if read is not None:
        reads += (f", its scan prints {n} (\"{read['printed']}\", leaf"
                  f" {read['leaf']} of {read['identifier']}, read by"
                  f" {read['decided_by']})")
    because = (f"the heading \"{head['words']}\" names the first part of a"
               f" year, {reads}, the run after is the second part, dated {n}"
               f" {reigns.KING_NAMES[reign]} by the parser, after"
               f" {before['regnal']}, and the other scan dates its own first"
               f" part {n}")
    return ([None if i in on_page else n for i in range(len(run))], None,
            (reign, n, because))


def _other_scan_reads(other: list[dict] | None, reign: str, n: int) -> str:
    """What the book's other scan prints between n-1 and n+1 of `reign`."""
    if other is None:
        return "no other scan"
    years = []
    for r in other:
        if r["reign"] == reign and r["regnal"] is not None \
                and (not years or years[-1] != r["regnal"]):
            years.append(r["regnal"])
    for i, y in enumerate(years[:-1]):
        if y == n - 1:
            if years[i + 1] == n:
                return f"the other scan dates {n} after {n - 1}"
            return (f"the other scan dates {years[i + 1]} after {n - 1}"
                    " (its own section of this year unread too)")
    return "the other scan dates no section of the year before"


def survey_between(conn: sqlite3.Connection,
                   seen_path: str | None = None) -> dict:
    """Every run of Calendarium rows under a heading the parser left that
    stands between two dated years of one king, judged. `seen_path` names
    the headings read on their scans (`HEADINGS_SEEN` by default)."""
    seen = read_headings_seen(seen_path)
    ids = dict(conn.execute("SELECT short_code, id FROM monarchs").fetchall())
    names = dict(conn.execute("SELECT id, volume_code FROM volumes").fetchall())
    vols = _rows(conn)
    by_code = {names.get(v): rows for v, rows in vols.items()}
    got = {"runs": [], "refused": [], "cells": [], "rows": 0,
           "on_a_heading_page": 0}
    for vol, rows in vols.items():
        held = {r["reign"] for r in rows if r["regnal"] is not None}
        other = by_code.get(OTHER_SCAN.get(names.get(vol)))
        for a, b in _runs(rows):
            first = _judge_first_part(rows, a, b, other, seen)
            if first is None:
                years, why = _judge_between(rows, a, b, held, other, seen)
                said = None
            else:
                years, why, said = first
            if why:
                got["refused"].append((names.get(vol), rows[a]["slug"], b - a,
                                       why))
            if not years:
                continue
            if said is not None:
                reign, n, because = said
                witness = "the other scan dates its own first part"
            else:
                reign, n = rows[a - 1]["reign"], rows[a - 1]["regnal"] + 1
                head = stored_year_head(rows[a]["raw_date_text"])
                witness = _other_scan_reads(other, reign, n)
                read = _read_on_its_scan(seen, rows[a])
                words = (f"its legible words read {n}" if read is None else
                         f"its scan prints {n} (\"{read['printed']}\", leaf"
                         f" {read['leaf']} of {read['identifier']}, read by"
                         f" {read['decided_by']})")
                because = (f"the heading \"{head['words']}\" stands between"
                           f" {n - 1} and {n + 1} {reigns.KING_NAMES[reign]},"
                           f" which the parser dated, and {words}; {witness}")
            got["runs"].append((names.get(vol), rows[a]["slug"],
                                rows[b - 1]["slug"], n, reign,
                                sum(1 for y in years if y), witness))
            for r, year in zip(rows[a:b], years):
                if year is None:
                    got["on_a_heading_page"] += 1
                    continue
                got["rows"] += 1
                king = reigns.KING_NAMES[reign]
                why = because
                new = {"regnal_year": n, "monarch_id": ids[reign],
                       "year": reigns.reign_year(reign, n, None),
                       "date_confidence": "inferred"}
                m = REF_RE.match(r["source_ref"] or "")
                if m:
                    new["source_ref"] = (f"{m['ident']} Esc. {n} {king}"
                                         f"{m['tail'] or ''}")
                for col, value in new.items():
                    if r[col] != value:
                        got["cells"].append(dict(
                            refile._row("entries", r["id"], r["slug"], col,
                                        r[col], value, why),
                            proposed_by=PROPOSER))
    return got


def report_between(conn: sqlite3.Connection, got: dict) -> None:
    null = conn.execute(
        "SELECT COUNT(*) FROM entries WHERE regnal_year IS NULL").fetchone()[0]
    print(f"  regnal_year IS NULL: {null:,}")
    print(f"  {got['rows']:,} rows between two dated years of one king,"
          f" {len(got['cells']):,} cells:")
    for vol, first, last, n, reign, k, witness in got["runs"]:
        print(f"    {vol}  {first} .. {last}  {n} {reign}: {k} rows; {witness}")
    for vol, first, k, why in got["refused"]:
        print(f"    REFUSED {vol}  {first}  {k} rows: {why}")
    if got["on_a_heading_page"]:
        print(f"    held {got['on_a_heading_page']:,} rows on a page that"
              " prints a heading (two columns read as one)")


def apply(conn: sqlite3.Connection, cells: list[dict],
          path: str | None = None, between: bool = False) -> int:
    """Write the years their headings print, every original on disk first."""
    flag = " --between" if between else ""
    return refile.write_cells(
        conn, cells, path or (BETWEEN_LEDGER if between else LEDGER),
        decided_by=PROPOSER,
        withdrawn=BETWEEN_WITHDRAWN if between else WITHDRAWN,
        undo=f"python3 -m etl.escheatyears <db>{flag} --revert",
        owner=PROPOSER)


def revert(conn: sqlite3.Connection, path: str | None = None,
           between: bool = False) -> tuple:
    return refile.revert_cells(
        conn, path or (BETWEEN_LEDGER if between else LEDGER), owner=PROPOSER)


def report(conn: sqlite3.Connection, got: dict) -> None:
    null = conn.execute(
        "SELECT COUNT(*) FROM entries WHERE regnal_year IS NULL").fetchone()[0]
    print(f"  regnal_year IS NULL: {null:,}")
    print(f"  {got['rows']:,} rows under a king-first heading the parser"
          f" left, {len(got['cells']):,} cells:")
    for vol, first, last, counts in got["runs"]:
        years = ", ".join(f"{n}: {k}" for n, k in sorted(counts.items()))
        print(f"    {vol}  {first} .. {last}  ({years})")
    for vol, first, n, why in got["refused"]:
        print(f"    REFUSED {vol}  {first}  {n} rows: {why}")
    if got["on_a_heading_page"]:
        print(f"    held {got['on_a_heading_page']:,} rows on a page that"
              " prints a heading (two columns read as one)")
    if got["left_beside_a_write"]:
        print(f"    {got['left_beside_a_write']:,} rows held when this pass"
              " wrote their neighbours (a heading's page), still held")
    for slug, why in got["held"]:
        print(f"    HELD {slug}: {why}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.escheatyears",
                                 description=__doc__.split("\n\n")[0])
    ap.add_argument("db", help="the corpus database (REQUIRED: this pass writes)")
    ap.add_argument("--apply", action="store_true",
                    help="write the years (ledger first)")
    ap.add_argument("--revert", action="store_true",
                    help="put every original this corpus still holds back")
    ap.add_argument("--between", action="store_true",
                    help="the second rule: a section between two dated years"
                         " of one king (its own ledger)")
    ap.add_argument("--ledger", default=None)
    args = ap.parse_args(argv)
    args.ledger = args.ledger or (BETWEEN_LEDGER if args.between else LEDGER)
    if args.apply and args.revert:
        print("  --apply and --revert together: nothing done", file=sys.stderr)
        return 2
    if args.revert:
        if not os.path.exists(args.ledger):
            print(f"  nothing to revert: no ledger at {args.ledger}",
                  file=sys.stderr)
            return 2
        conn = connect(args.db)
        n, left = revert(conn, args.ledger, args.between)
        print(f"  reverted {n:,} cells; {len(left):,} left by name")
        for line in left[:10]:
            print(f"    {line}")
        return 0
    conn = connect(args.db, readonly=not args.apply)
    look, say = ((survey_between, report_between) if args.between
                 else (survey, report))
    got = look(conn)
    say(conn, got)
    if args.apply:
        n = apply(conn, got["cells"], args.ledger, args.between)
        print(f"\n  wrote {n:,} cells through"
              f" {os.path.relpath(args.ledger, ROOT)}")
        say(conn, look(conn))
    return 0


if __name__ == "__main__":
    sys.exit(main())
