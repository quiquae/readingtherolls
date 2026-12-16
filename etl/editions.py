"""Editions: the bibliographic spine that scan identifiers cannot provide.

`volumes.volume_code` names a *photograph* of a book
(`close/ia_closerollsofreig03grea`), not the book. Two scans of one printed
volume therefore get two codes, and a better scan renames everything hanging
off it. Citations cannot be built on that.

An **edition** is the printed book. Its identity comes from what the book
itself states — the series and the year range printed on its title page,
which both scans of one book repeat verbatim. Volumes become *witnesses* of
an edition.

Edition keys (`ccr07`) are assigned once, ordered by printed range within a
series, and recorded in `data/editions.csv`. The file is APPEND-ONLY: a new
ingest adds keys, it never renumbers existing ones, because URLs are built on
them. Should the true printed volume number later be confirmed, it is added
as a display column and the key still does not move.

    python3 -m etl.editions data/rolls_current.db
"""
from __future__ import annotations

import csv
import re
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .db import connect
from .cli import db_from_argv

# Printed series → stable short code used in every entry URL.
SERIES_CODE = {
    "patent": "cpr",     # Calendar of Patent Rolls
    "close": "ccr",      # Calendar of Close Rolls
    "fine": "cfr",       # Calendar of Fine Rolls
    "charter": "cchr",   # Calendar of Charter Rolls
    "liberate": "clr",   # Calendar of Liberate Rolls
    "ipm": "cipm",       # Inquisitions Post Mortem
    "inq-misc": "cim",   # Inquisitions Miscellaneous
    "papal": "cpl",      # Papal Registers (Calendar of Papal Letters)
}

EDITIONS_CSV = Path("data/editions.csv")

# "Close Rolls, Henry III (1225–1238)" → the printed range, en dash or hyphen.
_RANGE_RE = re.compile(r"\((\d{3,4})\s*[–-]\s*(\d{3,4})\)")


@dataclass
class Edition:
    key: str
    series: str
    title: str
    printed_from: int | None
    printed_to: int | None
    witnesses: list[str] = field(default_factory=list)

    @property
    def witness_count(self) -> int:
        return len(self.witnesses)


def printed_range(title: str) -> tuple[int | None, int | None]:
    """The year range the book prints on its own title page."""
    m = _RANGE_RE.search(title or "")
    if not m:
        return (None, None)
    return (int(m.group(1)), int(m.group(2)))


def derive_editions(conn: sqlite3.Connection) -> list[Edition]:
    """Group volume rows (scans) into the printed books they are witnesses of.

    The grouping key is (series, exact title). Two scans of one book state the
    same title; their *parsed* date ranges differ by a few weeks and so cannot
    be used.
    """
    rows = conn.execute(
        "SELECT v.volume_code, v.title, rt.code AS series"
        " FROM volumes v JOIN roll_types rt ON rt.id = v.roll_type_id"
        " ORDER BY v.volume_code"
    ).fetchall()

    grouped: dict[tuple[str, str], Edition] = {}
    for r in rows:
        series, title = r["series"], (r["title"] or "").strip()
        gkey = (series, title)
        if gkey not in grouped:
            lo, hi = printed_range(title)
            grouped[gkey] = Edition(key="", series=series, title=title,
                                    printed_from=lo, printed_to=hi)
        grouped[gkey].witnesses.append(r["volume_code"])

    # Order within a series by the printed range, so keys read like the shelf.
    # Editions whose title states no range sort last, by title, deterministically.
    def sort_key(e: Edition):
        return (e.printed_from is None, e.printed_from or 0,
                e.printed_to or 0, e.title)

    out: list[Edition] = []
    by_series: dict[str, list[Edition]] = {}
    for e in grouped.values():
        by_series.setdefault(e.series, []).append(e)
    for series in sorted(by_series):
        code = SERIES_CODE.get(series, series)
        for i, e in enumerate(sorted(by_series[series], key=sort_key), start=1):
            e.key = f"{code}{i:02d}"
            out.append(e)
    return out


def load_editions(path: Path = EDITIONS_CSV) -> dict[str, str]:
    """Existing witness → edition-key assignments. Empty when unwritten."""
    p = Path(path)
    if not p.exists():
        return {}
    assigned: dict[str, str] = {}
    with open(p, newline="") as f:
        for row in csv.DictReader(f):
            for w in (row.get("witnesses") or "").split("|"):
                if w:
                    assigned[w] = row["edition_key"]
    return assigned


def write_editions(editions: list[Edition], path: Path = EDITIONS_CSV) -> int:
    """Write the bibliography, preserving every key already assigned.

    Append-only in effect: a witness that already has a key keeps it, and its
    edition keeps that key too, whatever the fresh ordering would have said.
    """
    existing = load_editions(path)
    if existing:
        # Pass 1: every edition that already has a key keeps it, and the key
        # is reserved so nothing else can be given it.
        taken: set[str] = set()
        fresh: list[Edition] = []
        for e in editions:
            prior = {existing[w] for w in e.witnesses if w in existing}
            if len(prior) == 1:
                e.key = prior.pop()
                taken.add(e.key)
            elif len(prior) > 1:
                raise SystemExit(
                    f"edition {e.title!r} spans several assigned keys {sorted(prior)};"
                    " resolve by hand in data/editions.csv rather than renumbering")
            else:
                fresh.append(e)

        # Pass 2: genuinely new editions take the next free number in their
        # series. A volume printed earlier than everything already keyed still
        # gets a HIGHER key — the shelf order is cosmetic, the URL is not.
        for e in fresh:
            code = SERIES_CODE.get(e.series, e.series)
            n = 1
            while f"{code}{n:02d}" in taken:
                n += 1
            e.key = f"{code}{n:02d}"
            taken.add(e.key)

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["edition_key", "series", "title", "printed_from",
                    "printed_to", "witness_count", "witnesses"])
        for e in sorted(editions, key=lambda e: e.key):
            w.writerow([e.key, e.series, e.title, e.printed_from or "",
                        e.printed_to or "", e.witness_count,
                        "|".join(sorted(e.witnesses))])
    return len(editions)


def main(argv: list[str]) -> int:
    db = db_from_argv(argv, "", default="data/rolls_current.db")
    conn = connect(db, readonly=True)
    try:
        editions = derive_editions(conn)
    finally:
        conn.close()
    n = write_editions(editions)
    multi = sum(1 for e in editions if e.witness_count > 1)
    print(f"{n} editions from "
          f"{sum(e.witness_count for e in editions)} scanned volumes "
          f"({multi} printed books scanned more than once) -> {EDITIONS_CSV}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
