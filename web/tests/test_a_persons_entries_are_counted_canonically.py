"""Every count of a person's entries goes through etl.canonical.

WHY THIS EXISTS

A duplicate scan and a twice-enrolled writ are never deleted from this corpus
-- fidelity to the rolls is the governing aim -- so they are collapsed at VIEW
time by `etl.canonical.canonical_sql`. Which means every count of the same
thing has to apply it, and on 21 September four did not:

    the band remainder on /person/<slug>/connections    82 where it is 72
    the office chips on /person/<slug>/entries         236 where it is 175
    the place and act-type chips, via person_summary    912 where it is 625
    the holder row on /office/<slug>                   236 where it is 176

Each was found one page at a time, by a checker that opened a chip and read
the page behind it. That is the right way to find the FIRST one and a poor way
to find the fourth, because the fault is not in any page: it is that "count
this person's entries" is written out by hand wherever it is needed.

So this reads the source. A SELECT that counts over `entry_persons` must
either apply the canonical filter or be named below with the reason it
counts every reading.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
WEB = ROOT / "web"

# file -> why a count there is deliberately of READINGS, not of writs.
EXEMPT = {
    # None today. When one is added, say what the number is FOR: "how many
    # rows the office layer holds" is a different question from "how many
    # entries name this man", and only the second is canonical.
}

_SQL = re.compile(r'"((?:[^"\\]|\\.)*)"')


def _statements(src: str) -> list[str]:
    """Adjacent string literals joined, so a SQL query split over source
    lines is read as one statement rather than six fragments."""
    out, cur = [], []
    for line in src.splitlines():
        parts = _SQL.findall(line)
        if parts:
            cur.append(" ".join(parts))
            continue
        if cur:
            out.append(" ".join(cur))
            cur = []
    if cur:
        out.append(" ".join(cur))
    return out


# What the fault actually is: COUNTING ENTRIES, FOR ONE PERSON. Three other
# shapes live in the same files and are different questions, so asking about
# them would have buried the four real ones:
#
#   COUNT(DISTINCT ep2.person_id)   how many PEOPLE, not how many entries
#   COUNT(DISTINCT a.entry_id) between two people   an edge weight
#   COUNT(*) ... GROUP BY e.year    the shape of a chart, not a total
#
_COUNTS_ENTRIES = re.compile(
    r"count\s*\(\s*(?:distinct\s+)?(?:[a-z0-9_]+\.)?(?:entry_id|id)\s*\)"
    r"|count\s*\(\s*\*\s*\)", re.I)
_ONE_PERSON = re.compile(r"person_id\s*=\s*\?", re.I)
_A_PERSON_COUNT = re.compile(r"count\s*\(\s*(?:distinct\s+)?"
                             r"(?:[a-z0-9_]+\.)?person_id", re.I)
_GROUPED = re.compile(r"group\s+by", re.I)


def _counts_one_persons_entries(stmt: str) -> bool:
    low = stmt.lower()
    if "entry_persons" not in low:
        return False
    if _A_PERSON_COUNT.search(low):       # counting people
        return False
    if not _COUNTS_ENTRIES.search(low):
        return False
    if not _ONE_PERSON.search(low):       # a corpus-wide pass, not one record
        return False
    if _GROUPED.search(low):              # a distribution, not a total
        return False
    return True


def _offenders() -> list[str]:
    bad = []
    for py in sorted(WEB.rglob("*.py")):
        if "tests" in py.parts:
            continue
        rel = str(py.relative_to(ROOT))
        src = py.read_text(errors="replace")
        if "entry_persons" not in src:
            continue
        for stmt in _statements(src):
            if not _counts_one_persons_entries(stmt):
                continue
            # the filter is interpolated, so its NAME is what appears in the
            # source: canonical_sql(conn, 'e') -> "{canonical_sql(...)}" or a
            # variable holding it.
            if "canon" in stmt.lower():
                continue
            if rel in EXEMPT:
                continue
            bad.append(f"{rel}: {stmt[:120]}")
    return bad


def test_no_count_over_entry_persons_skips_the_canonical_filter():
    bad = _offenders()
    assert not bad, (
        "these count a person's entries without collapsing duplicate"
        " readings:\n  " + "\n  ".join(bad)
        + "\n\nAdd `AND {canonical_sql(conn, 'e')}` (joining `entries e`), or"
          " name the file in EXEMPT with what its number is FOR. A count that"
          " includes second readings is a different number from the one the"
          " person's own page heads its list with, and the site prints them"
          " beside each other.")


def test_the_scan_sees_something():
    """A regex that matches nothing reports a pass."""
    seen = 0
    for py in sorted(WEB.rglob("*.py")):
        if "tests" in py.parts:
            continue
        src = py.read_text(errors="replace")
        if "entry_persons" not in src:
            continue
        for stmt in _statements(src):
            if _counts_one_persons_entries(stmt):
                seen += 1
    assert seen >= 4, (
        f"only {seen} counting statements matched: the joiner or the pattern"
        f" has gone stale, so the test above is not checking anything")
