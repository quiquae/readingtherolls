"""Are Innocent III's 1198 letters reachable by a reader, or only by SQL?

WHY THIS EXISTS

126 entries of the Calendar of Entries in the Papal Registers carried
`year = 1198` and no date at all, because `etl.db._outside_the_reigns`
measured the corpus's floor from the `monarchs` table and the earliest king
this corpus enumerates is John, acceded 1199. The repair
(`etl.db.repair_dates_below_the_reigns`) gives 109 of them back the day their
own `raw_date_text` states.

A passing pytest run proves the rows changed. It proves nothing about whether
a reader can now find them, and this project has shipped a check that matched
nothing and read as a pass. So this asks the pages: the footer that quotes the
corpus's span, the /coverage page that explains it, the entry page of one
restored letter, and the year filter a reader would actually use to look for
1198. Every question reports what it SAW -- the bytes it read, the string it
matched -- so a selector that has stopped matching says so instead of passing.

It is not a pytest file for the reason `scripts/check_the_desk_in_a_browser.py`
is not: it needs a corpus, and the corpus is 5.5 GB. It drives the real app
through `starlette.testclient`, which needs no port and no uvicorn -- the one
route that still works on a machine whose `.venv` iCloud has locked.

    python3 scripts/the_1198_letters_are_on_the_page.py --db data/rolls_current.db
    python3 scripts/the_1198_letters_are_on_the_page.py --db /tmp/copy.db --quiet
"""
from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys

# Run as `python3 scripts/...` and the repository root is not on the path,
# so `web` and `etl` are not importable. The other scripts here are run as
# `python3 -m scripts.x`; this one takes a --db and reads better as a file.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# The letter this file names in its own output. Chosen because the reason it
# is genuinely 1198 is legible without leaving the page: "R. king of England"
# is Richard I, who died on 6 April 1199, and P. cardinal of St Mary's in Via
# Lata is Peter of Capua, sent in 1198 to make peace with France.
A_RESTORED_LETTER = "Exhortation to R. king of England"


def _client(db: str):
    os.environ["ROLLS_DB"] = os.path.abspath(db)
    os.environ.setdefault("APP_SECRET", "not-for-production")
    from starlette.testclient import TestClient
    from web.app import create_app
    return TestClient(create_app(), raise_server_exceptions=False)


def _facts(db: str) -> dict:
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    out = {}
    out["dated_1198"] = conn.execute(
        "SELECT COUNT(*) FROM entries WHERE year = 1198"
        " AND entry_date IS NOT NULL").fetchone()[0]
    out["undated_1198"] = conn.execute(
        "SELECT COUNT(*) FROM entries WHERE year = 1198"
        " AND entry_date IS NULL").fetchone()[0]
    row = conn.execute(
        "SELECT slug FROM entries WHERE year = 1198 AND entry_date IS NOT NULL"
        " AND entry_text LIKE ? ORDER BY id LIMIT 1",
        (f"%{A_RESTORED_LETTER}%",)).fetchone()
    out["slug"] = row["slug"] if row else None
    out["span_quoted"] = conn.execute(
        "SELECT MIN(entry_date) FROM entries"
        " WHERE COALESCE(date_confidence,'') <> 'uncertain'").fetchone()[0]
    conn.close()
    return out


def run(db: str, quiet: bool = False) -> int:
    facts = _facts(db)
    c = _client(db)
    results: list[tuple[bool, str, str]] = []

    def ask(ok: bool, what: str, saw: str):
        results.append((ok, what, saw))

    # 1. the corpus's own floor, as the footer quotes it
    home = c.get("/")
    body = home.text
    ask(home.status_code == 200, "the home page is served",
        f"HTTP {home.status_code}, {len(body):,} bytes")
    floor = (facts["span_quoted"] or "")[:4]
    ask(bool(floor) and floor in body,
        f"the footer quotes the corpus's own floor, {floor}",
        f"{floor!r} {'found' if floor in body else 'NOT FOUND'}"
        f" in {len(body):,} bytes")

    # 2. /coverage, which is where the corpus explains its own span
    cov = c.get("/coverage")
    ask(cov.status_code == 200, "/coverage is served",
        f"HTTP {cov.status_code}, {len(cov.text):,} bytes")
    ask("Papal" in cov.text, "/coverage still names the Papal Registers",
        f"{cov.text.count('Papal')} mentions")

    # 3. one restored letter, on its own page
    if facts["slug"]:
        ent = c.get(f"/entry/{facts['slug']}")
        ask(ent.status_code == 200, f"/entry/{facts['slug']} is served",
            f"HTTP {ent.status_code}, {len(ent.text):,} bytes")
        ask("1198" in ent.text,
            "the restored letter prints its year on its own page",
            f"{ent.text.count('1198')} occurrences of '1198'")
        ask("uncertain" not in ent.text.lower().split("date")[-1][:400],
            "it is no longer presented as a date the corpus doubts",
            "no 'uncertain' near the date apparatus")
    else:
        ask(False, "a restored letter exists to look at",
            f"0 entries dated 1198 match {A_RESTORED_LETTER!r}")

    # 4. the year filter a reader would use. This is the whole point: an
    #    undated entry is unreachable by date however real its year.
    srch = c.get("/search", params={"year_from": 1198, "year_to": 1198})
    ask(srch.status_code == 200, "a search bounded to 1198 is served",
        f"HTTP {srch.status_code}, {len(srch.text):,} bytes")
    # The entry links on the page, not the first number on it: the chrome
    # carries the corpus-wide count ("490,035 entries"), and reading that as
    # the result count is how a check comes to report a pass it did not see.
    linked = set(re.findall(r'/entry/([a-z0-9_.\-]+)', srch.text))
    ask(facts["dated_1198"] > 0 and len(linked) > 0,
        "the year filter a reader would use now reaches them",
        f"{facts['dated_1198']} dated 1198 in the corpus,"
        f" {facts['undated_1198']} still undated;"
        f" the first page of /search?year_from=1198&year_to=1198 links"
        f" {len(linked)} entries")
    stray = sorted(s for s in linked if not s.startswith("papal-"))
    ask(not stray, "and nothing else is caught by it",
        "every linked entry is a Papal Register" if not stray
        else f"{len(stray)} are not: {', '.join(stray[:4])}")

    c.close()
    bad = [r for r in results if not r[0]]
    if not quiet:
        for ok, what, saw in results:
            print(f"[{'PASS' if ok else 'FAIL'}] {what} — {saw}")
        print(f"\n{len(results)} questions asked of {os.path.basename(db)},"
              f" {len(bad)} failed")
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="the_1198_letters_are_on_the_page",
                                 description=__doc__)
    ap.add_argument("--db", required=True,
                    help="corpus to ask (never defaulted: etl passes here"
                         " have rebuilt the served corpus by accident)")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    if not os.path.exists(args.db):
        print(f"no such database: {args.db}", file=sys.stderr)
        return 2
    return run(args.db, quiet=args.quiet)


if __name__ == "__main__":
    raise SystemExit(main())
