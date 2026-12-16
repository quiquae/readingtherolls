"""The moment one man's lands became another's, dated, with both men named.

Everything else in this repo that separates two men of one name tells you only
THAT they are two. The rolls also record the day the second took over, and say
so in a fixed formula:

    Order to cause John, son and heir of William de Lungvilers, to have seisin
    of the lands that his father held at his death of the king in chief, as
    the king has taken his homage.                                    (1297)

That single sentence carries a father, a son, a bound on the father's death,
and the year the son succeeded. Measured on the served corpus: 8,642 "X son
and heir of Y" pairs, of which 1,948 give father and son the SAME forename --
the case that conflates a record -- and 892 of those also carry an inheritance
act and a date.

So this is the strongest thing the corpus says about a father and a son, and
until now nothing read it. It upgrades a page from "this record holds two men"
to "the younger took over in 1314".

WHAT IT DOES NOT DO. It does not attribute entries. Knowing the year of the
handover does not tell you which man a bare-named entry two years earlier
meant, because both were alive. The year is a landmark on the entry list, not
a partition of it, and every entry stays reachable either way.

    python3 -m etl.succession data/rolls_current.db
"""
from __future__ import annotations

import re
import sys
from collections import defaultdict

from .db import connect
from .mentions import by_entry, whose
from .cli import db_from_argv

SCHEMA = """
CREATE TABLE IF NOT EXISTS person_succession (
  person_id   INTEGER NOT NULL,
  entry_id    INTEGER NOT NULL,
  year        INTEGER,
  son_name    TEXT NOT NULL,
  father_name TEXT NOT NULL,
  act         TEXT NOT NULL,
  same_name   INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (person_id, entry_id, son_name, father_name)
);
CREATE INDEX IF NOT EXISTS idx_person_succession_person
  ON person_succession(person_id, year);
"""

_N = (r"[A-Z][a-z]{2,12}"
      r"(?:\s+(?:de|le|la|del|atte|of)\s+[A-Z]?[a-z]{2,18}|\s+[A-Z][a-z]{2,18}){0,2}")
HEIR_RE = re.compile(rf"({_N}),?\s+son and heir of\s+({_N})")

# The act that makes it a handover rather than a description of parentage.
# "son and heir of" alone appears in any clause about a family; with homage,
# livery, relief or seisin the roll is recording the transfer itself.
ACTS = ("homage", "livery", "relief", "seisin", "fealty")
_ACT_RE = re.compile("|".join(ACTS), re.I)


def act_in(text: str) -> str | None:
    """Which inheritance act the entry records, if any."""
    m = _ACT_RE.search(text or "")
    return m.group(0).lower() if m else None


def _forename(name: str) -> str:
    return (name or "").split()[0].lower() if name.strip() else ""


def find(conn) -> list[tuple]:
    """Every dated handover the rolls spell out, matched to a person record.

    Matched on the name FOLD of either party, and only against a person the
    entry already links to -- the same precision rule the appellation layer
    runs on, for the same reason: a name that matches nobody in the entry is a
    misreading and must be dropped, never attached to whoever else is there.
    """
    linked = by_entry(conn)

    out: list[tuple] = []
    for r in conn.execute(
            "SELECT id, year, entry_text FROM entries"
            " WHERE entry_text LIKE '%son and heir of%'"):
        text = r["entry_text"] or ""
        act = act_in(text)
        if not act:
            continue
        here = linked.get(r["id"])
        if not here:
            continue
        for m in HEIR_RE.finditer(text):
            son, father = m.group(1), m.group(2)
            same = int(_forename(son) == _forename(father))
            # The record this succession belongs to is whichever party the
            # entry actually links to. Both, where both are known: the
            # handover is a fact about each of them.
            for name in {son, father}:
                pid = whose(name, here)
                if pid is not None:
                    out.append((pid, r["id"], r["year"], son, father, act, same))
    return out


def run(db_path: str) -> dict:
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        rows = find(conn)
        conn.execute("DELETE FROM person_succession")
        conn.executemany(
            "INSERT OR IGNORE INTO person_succession (person_id, entry_id, year,"
            " son_name, father_name, act, same_name) VALUES (?,?,?,?,?,?,?)", rows)
        conn.commit()
        n, people, same, dated = conn.execute(
            "SELECT count(*), count(DISTINCT person_id), sum(same_name),"
            "       sum(year IS NOT NULL) FROM person_succession").fetchone()
        return {"rows": n, "people": people, "same_name": same or 0,
                "dated": dated or 0}
    finally:
        conn.close()


def main(argv: list[str]) -> int:
    db = db_from_argv(argv, "", default="data/rolls_current.db")
    n = run(db)
    print(f"{n['rows']:,} recorded handovers over {n['people']:,} people; "
          f"{n['dated']:,} dated, {n['same_name']:,} where father and son "
          f"share a forename")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
