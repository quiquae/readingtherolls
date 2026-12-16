"""The re-parse this repair stands in for is not available, and that is measured.

`TODO.md` §Next carried "Re-parse the volumes the head fix touches, and the
391 go away", written 2026-09-29 by the pass that taught
`etl.aalt.parse_calendar` to drop a running head whose own two printed
numbers contradict each other. It said the work was blocked on the source
text, because `data/aalt/gap_cache.nosync` holds 7 `_djvu.xml` and none of
them is one of the seven affected volumes.

It looked in the wrong cache. Those seven are `source='uiowa'`: they came
through the Wayback Machine page-PDF route, not the Internet Archive one, so
`etl.aalt.acquire --wayback` assembled each of them with `pdftotext` into
`data/aalt/texts/calendar_of_patent_rolls/iowa_<vol>.txt`, and **all 47 of
those files are on this machine**, the seven among them. The item was not
blocked at all.

What it was, instead, is destructive. Measured on `patent/ia_iowa_r2v2`:
re-reading that file through `etl.aalt.reader` today yields **4,267 entries
against the corpus's 3,974**, and only **3,268 share a text hash** with a
corpus row. 706 readings the corpus holds have no textual twin in the new
parse and 999 new rows have no twin in the corpus. Re-ingest is "idempotent
per volume: an existing IA volume of the same code is replaced"
(`etl.aalt.ingest`), so running it would delete 706 citable readings and mint
999 — a different reading of the book, not the same reading with better
dates. Decision 1 forbids it: a reading is marked and collapsed, never
deleted. (The divergence is not a parser drift. The corpus's Iowa entries all
carry ONE `source_url` and no `page_number` at all — 3,974 of 3,974 cite page
1 of the volume — while the assembled files carry the printed page number in
every page's filename, which is the difference `scripts/acquire_iowa_all.sh`
records in its own header. The corpus was ingested from an earlier and
coarser assembly.)

So the outcome the item wanted is reached the other way: **the refusal is
applied to the dates of the rows that already exist.** An entry under a
refuted head inherits the regnal number of the nearest earlier sound head —
the same head one page earlier, which is precisely what the parser's refusal
makes `parse_volume`'s `latest()` do — and its own month and day are re-run
through `etl.aalt.reigns.reign_year`. No row is created, deleted or
re-numbered, no id moves, nothing that points at an entry is orphaned, and
`raw_date_text`, `entry_text`, `source_url` and the slug are untouched.

Measured over the served corpus of 2026-09-29, 584,660 entries:

    entries under a refuted head carrying its number   1,697
      would change                                       789
      same year already: no change                       526
      undated: nothing to move                           326
      inherited regnal yields no year: left alone         56
      no earlier head to inherit from                      0

    where the printed span can judge (564 of the 789)
      moves INSIDE the volume's printed years             377
      moves OUTSIDE them                                    0
      was inside and stays inside                         187

377 and 0 are the figures `scripts/the_head_disagrees_with_itself.py`
predicted from its own walk, reached here by a second one. The span comes off
the page PDFs' metadata (`etl.printed_spans`), so it learned nothing from the
head it judges — but it can only see 15 of 183 volumes, so it is not the
check that settles this.

THE CHECK THAT SETTLES IT reaches every row, and the repair could not have
learnt anything from it either: **the calendar year the refused head PRINTS**,
the four digits `_REGNAL_RE` discarded. The repair never reads them; it
inherits the neighbouring head's regnal figure. Measured over the 789, the new
year agrees with the printed year in **789 of 789 (100.0%)** — 735 exactly and
54 within one year, which a regnal year straddling two calendar years makes
agreement — against **291 of 789 (36.9%)** for the old year, and 0 of 789
exactly, which is `head_refutes_itself` being consistent with itself. That
holds for the 225 rows no printed span can judge as well as for the 564 it
can, and it is why the refusal is extended to them rather than being applied
in one volume and withheld in the next on the accident of page-PDF metadata.

Nine rows found the fourth cause of the 474 by failing this check. At 877
proposals, exactly 9 disagreed with their own head's printed year and all 9
sat under a head printing a RANGE of regnal years — `3-14 HENRY IV. 445
1411.`, a verso and recto bound together. `_REGNAL_RE` reads the second half
and `printed_year_of_head` reads a year belonging to the first, so a head that
agrees with itself perfectly looked refuted. `parse_calendar.head_prints_a_range`
now declines to judge those: 97 of 7,333 heads print a range, 32 of them were
being refused (32 of 172, 18.6%), and the proposals fell 877 -> 789 with the
377 the printed span vouches for unchanged and the agreement rising to 100%.

A third and deliberately weaker check, the volume's own median dated year: 619
of the 789 new years sit closer to their volume's bulk and 170 farther, but 137
of those 170 move by exactly one year inside a span that contains both, so the
median is measuring "moved off the mode" and not "moved wrong". Recorded, not
relied on.

`date_confidence` is NOT touched. All 789 are already 746 `inferred` + 43
`uncertain`: the corpus already tells a reader these dates are derived, and
they are derived the same way afterwards — a head's regnal number plus the
entry's own month and day — from a sound head instead of a self-refuting one.
Nothing here makes a doubtful date look confident.

Every original goes to `data/aalt/head_refusal_dates.csv` before the write,
and `--revert` restores from it. `--revert` puts back the three date columns
and nothing else: the companion passes `--apply` names below are separate acts
and it does not undo them, so back out in the order revert, then re-run them.

That file is a recovery record and not a queue, the same shape as
`reocr_fold.csv` and named in `web/curate.py::NOT_DECISIONS` for the same
reason: this is one refusal the parser already makes, not 789 separate
judgements. Adopting the year a head
PRINTS is the judgement, and it is somebody else's — it stays at `proposed`
in `data/aalt/head_year_disagreements.csv`.

`survey` lives here rather than in the report script so the report and the
repair walk the corpus once and cannot come to hold different opinions about
which head governs which entry — the discipline `etl/canonical.py` states for
the duplicate predicate.

    python3 -m etl.headrefusal <db>                     # report, writes nothing
    python3 -m etl.headrefusal <db> --write-ledger      # capture the originals
    python3 -m etl.headrefusal <db> --apply
    python3 -m etl.headrefusal <db> --revert
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import sqlite3
import sys

from etl.aalt import reigns
from etl.aalt.parse_calendar import (_REGNAL_RE, head_prints_a_range,
                                     head_refutes_itself,
                                     printed_year_of_head)
from etl.db import connect
from etl.regnalfromdate import stated_regnal_sql
from etl.printed_spans import spans_by_volume_code

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join(ROOT, "data", "aalt", "head_refusal_dates.csv")

FIELDS = ["entry_id", "slug", "volume_code", "head", "read_as",
          "head_prints", "agrees_with_head",
          "old_regnal_year", "old_year", "old_entry_date",
          "new_regnal_year", "new_year", "new_entry_date",
          "printed_span", "span_verdict", "status", "proposed_by",
          "decided_by", "note"]

# A ceiling, and exceeding it is an ERROR rather than a shorter list. 789 is
# what the served corpus of 2026-09-29 holds; a run that wanted to re-date
# thousands would mean `_REGNAL_RE` or `head_refutes_itself` had changed
# meaning, and silently re-dating the difference is the failure this project
# keeps finding. It was 877 before `head_prints_a_range` stopped a page spread
# being read as a contradiction, which is the size of move this ceiling is
# meant to make somebody look at. Raise it deliberately, with a measurement,
# or not at all.
MAX_REDATED = 1200


class TooManyToRedate(RuntimeError):
    """More entries want re-dating than any measured run has produced."""


def survey(conn: sqlite3.Connection) -> dict:
    """Every head this corpus holds, sorted by what its own two numbers say.

    A head lives inside the text of the entry it was printed above -- the
    scanner puts the page furniture into the stream and `parse_calendar` cuts
    on dates, not on pages -- so the heads are read back out of `entry_text`
    with the parser's own regex. The LAST head in an entry governs from the
    next entry until the next head of any kind, which is where
    `parse_volume`'s `latest()` placed it, and a run therefore ends at the
    next head and not at the next change of regnal year. Ending it at the
    change of regnal year is wrong and reads plausibly: it made one 8-entry
    run in Edward III vol. 7 report as 1,120.

    Moved here from `scripts/the_head_disagrees_with_itself.py` unchanged, so
    that the repair below asks this question of the corpus exactly once and
    in exactly the words the report uses."""
    conn.row_factory = sqlite3.Row
    mon = {r["id"]: r["short_code"] for r in conn.execute(
        "SELECT id, short_code FROM monarchs")}
    vols = list(conn.execute("SELECT id, volume_code, title FROM volumes"))
    spans = spans_by_volume_code([v["volume_code"] for v in vols])
    seen = collections.Counter()
    refuted: dict = {}            # (volume_code, read_as, printed) -> record
    volumes_hit = set()
    for v in vols:
        span = spans.get(v["volume_code"])
        gov = None                # the refuted head now governing, if any
        held = None               # the last SOUND head, which it displaced
        for e in conn.execute(
                f"SELECT id, slug, year, month,"
                f" {stated_regnal_sql(conn, None)} AS regnal_year, entry_date,"
                " date_confidence, monarch_id, entry_text"
                " FROM entries WHERE volume_id=? ORDER BY entry_order",
                (v["id"],)):
            if gov is not None:
                gov["entries"] += 1
                gov["last_slug"] = e["slug"]
                gov["first_slug"] = gov["first_slug"] or e["slug"]
                took = e["regnal_year"] == gov["read_as"]
                gov["took_it"] += took
                out_now = (e["year"] is not None and span
                           and not (span[0] <= e["year"] <= span[1]))
                gov["outside"] += bool(out_now and took)
                # THE PAYOFF, measured: where would this entry land if the
                # head were refused and it inherited the page before?
                if took and held is not None and e["entry_date"]:
                    day = int(str(e["entry_date"])[8:10] or 0) or None
                    then = reigns.reign_year(gov["reign"], held, e["month"], day)
                    if span:
                        in_now = not out_now
                        in_then = then is not None and span[0] <= then <= span[1]
                        if in_then and not in_now:
                            gov["moves_in"] += 1
                        elif in_now and not in_then:
                            gov["moves_out"] += 1
                    if then is not None and then != e["year"]:
                        gov["redate"].append(_proposal(v, e, gov, held, then,
                                                       span))
                volumes_hit.add(v["volume_code"])
            text, reign = e["entry_text"] or "", mon.get(e["monarch_id"])
            if not reign:
                continue
            last = None
            for m in _REGNAL_RE.finditer(text):
                read_as = int(m.group(1))
                printed = printed_year_of_head(text, m.start())
                seen["heads"] += 1
                if printed is None:
                    seen["no year printed"] += 1
                    last = (read_as, None, None)
                    continue
                # COUNTED APART, and it has to be. When
                # `head_prints_a_range` taught `head_refutes_itself` to
                # decline a page spread, those 32 heads fell through to the
                # else below and were reported as "the YEAR is misread" --
                # 51 became 83. The predicate was right and the label was
                # then wrong, and a later session reading "83 damaged years"
                # would go looking for 83 and find 32 perfect spreads.
                if head_prints_a_range(text, m.start()):
                    seen["a range of regnal years: the printed year belongs"
                         " to one half and cannot judge the other"] += 1
                    last = (read_as, printed, None)
                    continue
                if head_refutes_itself(text, m.start(), read_as, reign):
                    seen["the two disagree and both are possible"] += 1
                    last = (read_as, printed,
                            text[max(0, m.start() - 2):m.start() + 42].strip())
                    continue
                start = reigns.regnal_start(reign, read_as)
                seen["agree" if start and printed in (start[0], start[0] + 1)
                     else "year outside the reign: the YEAR is misread"] += 1
                last = (read_as, printed, None)
            if last is None:
                continue                  # no head here; whatever governs, governs
            read_as, printed, head = last
            if head is None:              # a sound head takes the page back
                gov, held = None, read_as
                continue
            key = (v["volume_code"], read_as, printed)
            gov = refuted.setdefault(key, {
                "volume_code": v["volume_code"], "head": head,
                "read_as": read_as, "printed_year": printed,
                "implies_regnal": regnal_of(reign, printed), "entries": 0,
                "took_it": 0, "first_slug": None, "last_slug": None,
                "outside": 0, "moves_in": 0, "moves_out": 0,
                "inherits": set(), "span": span, "reign": reign,
                "redate": []})
            gov["head"] = head
            if held is not None:
                gov["inherits"].add(held)
    return {"seen": seen, "refuted": refuted, "volumes_hit": volumes_hit,
            "volumes": len(vols), "with_span": sum(1 for v in vols
                                                   if v["volume_code"] in spans)}


def regnal_of(reign: str, year: int) -> int | None:
    """The first regnal year of this reign that touches this calendar year.

    Reported, never applied: two regnal years touch every calendar year and
    only the entry's own month and day can say which, so this is a label for
    a human reading the ledger and not an arithmetic the corpus acts on."""
    for c in range(1, 80):
        s = reigns.regnal_start(reign, c)
        if s and year in (s[0], s[0] + 1):
            return c
    return None


def agrees_with_head(year: int | None, printed: int | None) -> str:
    """Does this calendar year agree with the year the refused head PRINTS?

    The strongest evidence available, and the only one that reaches every row.
    The repair never reads the printed year -- it inherits the previous head's
    regnal figure -- so agreement is two independent derivations meeting on
    the same number: one from the neighbouring page's regnal figure, one from
    the four digits `_REGNAL_RE` discarded.

    Measured over the served corpus's 789: the NEW year agrees with the
    printed year in **789 (100.0%)** and the old year in **291 (36.9%)**. That
    holds for the 225 rows no printed span can judge as well as for the 564 it
    can, which is why it is here and not only in the review.

    "within 1" is agreement, not a near miss: a regnal year runs from the
    accession anniversary and straddles two calendar years, so a page printing
    1361 can carry entries of 1361 and 1362 alike."""
    if year is None or printed is None:
        return ""
    if year == printed:
        return "exact"
    return "within 1" if abs(year - printed) <= 1 else "no"


def _proposal(vol, entry, gov, held: int, then: int, span) -> dict:
    """One entry's re-dating, with the only independent evidence beside it."""
    old = str(entry["entry_date"])
    was_in = bool(span) and span[0] <= entry["year"] <= span[1]
    now_in = bool(span) and span[0] <= then <= span[1]
    if not span:
        verdict = "no span read off the book for this volume"
    elif now_in and not was_in:
        verdict = "moves inside the volume's printed years"
    elif was_in and not now_in:
        verdict = "moves OUTSIDE the volume's printed years"
    elif was_in and now_in:
        verdict = "inside the printed years either way"
    else:
        verdict = "outside the printed years either way"
    return {
        "entry_id": entry["id"], "slug": entry["slug"],
        "volume_code": vol["volume_code"], "head": gov["head"],
        "read_as": gov["read_as"], "head_prints": gov["printed_year"],
        "agrees_with_head": agrees_with_head(then, gov["printed_year"]),
        "old_regnal_year": entry["regnal_year"], "old_year": entry["year"],
        "old_entry_date": old,
        "new_regnal_year": held, "new_year": then,
        "new_entry_date": f"{then:04d}-{old[5:]}",
        "printed_span": f"{span[0]}-{span[1]}" if span else "",
        "span_verdict": verdict, "status": "proposed",
        "proposed_by": "etl.headrefusal", "decided_by": "",
        "note": f"head {gov['head']!r} reads {gov['read_as']} and prints"
                f" {gov['printed_year']}; refused, so this entry inherits"
                f" regnal {held} from the nearest earlier sound head"}


def proposals(conn: sqlite3.Connection, got: dict | None = None) -> list[dict]:
    """One row per entry the refusal would re-date, worst volume first.

    REFUSES OUTRIGHT when the walk found no head at all. `_REGNAL_RE` is the
    only thing that finds a running head in this corpus; if it stops matching,
    every entry looks unheaded, nothing is proposed, and an unattended run
    would read as "nothing to do" — which is the check that matched nothing
    and passed quietly. Same guard, same reason, as
    `etl.aalt.audit.veto_no_longer_proposed`'s empty-gazetteer refusal."""
    got = got or survey(conn)
    if not got["seen"]["heads"]:
        raise RuntimeError(
            "no running head matched anywhere in this corpus. Either this is a"
            " fixture, or etl.aalt.parse_calendar._REGNAL_RE has stopped"
            " matching the heads it indexes. Refusing to report 0 proposals as"
            " if there were nothing to do.")
    rows = [p for r in got["refuted"].values() for p in r["redate"]]
    if len(rows) > MAX_REDATED:
        raise TooManyToRedate(
            f"{len(rows)} entries want re-dating and the ceiling is"
            f" {MAX_REDATED}. The measured figure on the served corpus of"
            " 2026-09-29 is 877. A jump of this size means the head predicate"
            " has changed meaning; re-measure it and move MAX_REDATED"
            " deliberately rather than re-dating the difference in silence.")
    rows.sort(key=lambda p: (p["volume_code"], p["entry_id"]))
    return rows


def read_ledger(path: str = LEDGER) -> list[dict]:
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def save_ledger(rows: list[dict], path: str = LEDGER) -> int:
    """Write exactly these rows. For a caller that already holds the file.

    Kept apart from `write_ledger` below, and the reason is a bug this split
    fixes: `revert` holds the file's own rows with their status put back to
    `proposed`, and pushing them through the merge made the merge do its job
    -- keep the `acted` row it found on disk -- and throw the reverted status
    away. The ledger would then have read `acted` over a date already put
    back, and the next `--revert` would have "reverted" 877 rows that were
    already their originals."""
    rows = sorted(rows, key=lambda p: (p["volume_code"], int(p["entry_id"])))
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows({k: r.get(k, "") for k in FIELDS} for r in rows)
    os.replace(tmp, path)
    return len(rows)


def write_ledger(rows: list[dict], path: str = LEDGER) -> int:
    """Every original, before anything is written to the corpus.

    Merges rather than overwrites where a row is already `acted`: the whole
    point of the file is that the value it holds is the one the corpus had
    BEFORE this pass, and re-deriving it from a corpus this pass has already
    changed would record the new value as the old one and make the revert a
    no-op. `etl.aalt.audit` learned the same lesson from the other side."""
    have = {r["slug"]: r for r in read_ledger(path)}
    out = []
    for r in rows:
        prev = have.get(r["slug"])
        if prev and prev.get("status") == "acted":
            out.append(prev)          # live: its originals are the real ones
        else:
            out.append(dict(r))
    seen = {r["slug"] for r in out}
    for slug, prev in have.items():   # a row nothing proposes any more
        if slug not in seen:
            prev = dict(prev)
            if prev.get("status") != "acted":
                prev["status"] = "withdrawn"
                prev["note"] = ("no longer proposed: the head predicate no"
                                " longer refuses the head that governed it")
            out.append(prev)
    return save_ledger(out, path)


def _recoverable(conn: sqlite3.Connection, rows: list[dict]) -> list[str]:
    """Rows whose recorded original no longer matches the corpus.

    Checked BEFORE the write, not after: a ledger that disagrees with the
    corpus cannot undo the corpus, and that is the whole warrant for writing
    at all."""
    bad = []
    for r in rows:
        got = conn.execute(
            "SELECT entry_date, year, regnal_year FROM entries WHERE id=?",
            (int(r["entry_id"]),)).fetchone()
        if got is None:
            bad.append(f"{r['slug']}: no such entry")
            continue
        want = (r["old_entry_date"], str(r["old_year"]), str(r["old_regnal_year"]))
        have = (got[0], str(got[1]), str(got[2]))
        if want != have:
            bad.append(f"{r['slug']}: ledger says {want}, corpus has {have}")
    return bad


def apply_refusal(conn: sqlite3.Connection, rows: list[dict],
                  path: str = LEDGER, decided_by: str = "etl.headrefusal") -> int:
    """Re-date the `proposed` rows, and nothing else. Three columns, no more.

    An `acted` row is never re-applied: it is live, and `--revert` is the only
    way out of it."""
    todo = [r for r in rows if r.get("status") == "proposed"]
    if not todo:
        return 0
    bad = _recoverable(conn, todo)
    if bad:
        raise RuntimeError(
            f"{len(bad)} of {len(todo)} rows record an original the corpus no"
            " longer has, so this could not be undone. Refusing to write:\n  "
            + "\n  ".join(bad[:10]))
    for r in todo:
        conn.execute(
            "UPDATE entries SET entry_date=?, year=?, regnal_year=? WHERE id=?",
            (r["new_entry_date"], int(r["new_year"]), int(r["new_regnal_year"]),
             int(r["entry_id"])))
        r["status"] = "acted"
        r["decided_by"] = decided_by
    conn.commit()
    save_ledger(rows, path)
    return len(todo)


def revert(conn: sqlite3.Connection, rows: list[dict],
           path: str = LEDGER) -> int:
    """Put every `acted` row's original date back. The only way out."""
    todo = [r for r in rows if r.get("status") == "acted"]
    for r in todo:
        conn.execute(
            "UPDATE entries SET entry_date=?, year=?, regnal_year=? WHERE id=?",
            (r["old_entry_date"], int(r["old_year"]),
             int(r["old_regnal_year"]), int(r["entry_id"])))
        r["status"] = "proposed"
        r["decided_by"] = ""
    conn.commit()
    save_ledger(rows, path)
    return len(todo)


def _report(rows: list[dict], heads: int = 0) -> None:
    """What this run found, and how much of the corpus it saw finding it.

    THE EMPTY CASE IS THE GOAL, and it must not be a crash or a shrug. Once
    the refusal has been applied, a second run legitimately proposes nothing,
    and the first version of this divided the agreement percentage by a
    denominator of zero. It now says which of the two empties it is: no head
    refuses itself anywhere (which `proposals` has already refused to accept
    as "nothing to do" if no head matched at all), or every entry under one
    already carries the year the neighbouring sound head implies."""
    by_verdict = collections.Counter(r["span_verdict"] for r in rows)
    by_vol = collections.Counter(r["volume_code"] for r in rows)
    if not rows:
        print(f"\n  NOTHING TO RE-DATE. {heads:,} running heads read; every"
              " entry under a head that refutes itself already carries the"
              " year the nearest earlier sound head implies.")
        print("  That is the state this pass leaves behind, not a check that"
              " matched nothing: `proposals` raises rather than return an"
              " empty list when no head matched at all.")
        return
    print(f"\n  {len(rows):,} entries would be re-dated, in {len(by_vol)}"
          " volumes.")
    for k, n in by_verdict.most_common():
        print(f"    {n:>6,}  {k}")

    # THE CHECK THAT REACHES EVERY ROW, and the repair cannot have learnt
    # anything from it: it inherits a regnal figure, this reads four digits.
    now = collections.Counter(r["agrees_with_head"] for r in rows)
    was = collections.Counter(agrees_with_head(
        int(r["old_year"]), int(r["head_prints"]) if r["head_prints"] else None)
        for r in rows)
    judged = sum(n for k, n in now.items() if k)
    ok = lambda c: c["exact"] + c["within 1"]           # noqa: E731
    print(f"\n  AGAINST THE YEAR THE REFUSED HEAD PRINTS ({judged:,} of"
          f" {len(rows):,} heads print one):")
    print(f"    the NEW year agrees: {ok(now):>6,}"
          f"  ({100*ok(now)/judged:.1f}%)   exact {now['exact']:,},"
          f" within 1 {now['within 1']:,}")
    print(f"    the OLD year agreed: {ok(was):>6,}"
          f"  ({100*ok(was)/judged:.1f}%)   exact {was['exact']:,},"
          f" within 1 {was['within 1']:,}")
    if now["no"]:
        print(f"    {now['no']} row(s) where the new year does NOT agree --"
              " find them on `agrees_with_head=no` in the ledger")

    print("\n  by volume, worst first:")
    for v, n in by_vol.most_common(12):
        print(f"    {n:>6,}  {v}")
    shift = collections.Counter(int(r["new_year"]) - int(r["old_year"])
                                for r in rows)
    print("\n  size of the year change:")
    for k in sorted(shift):
        print(f"    {k:+4d} years: {shift[k]:,}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.headrefusal",
                                 description=__doc__.split("\n\n")[0])
    ap.add_argument("db", help="the corpus database (REQUIRED: this pass writes)")
    ap.add_argument("--write-ledger", action="store_true",
                    help=f"capture the originals to"
                         f" {os.path.relpath(LEDGER, ROOT)}")
    ap.add_argument("--apply", action="store_true",
                    help="re-date the proposed rows (writes the ledger first)")
    ap.add_argument("--revert", action="store_true",
                    help="put every acted row's original date back")
    ap.add_argument("--ledger", default=LEDGER)
    args = ap.parse_args(argv)

    if args.revert:
        rows = read_ledger(args.ledger)
        if not rows:
            print(f"  nothing to revert: {args.ledger} holds no rows",
                  file=sys.stderr)
            return 2
        conn = connect(args.db)
        n = revert(conn, rows, args.ledger)
        print(f"  reverted {n:,} of {len(rows):,} rows in the ledger")
        return 0

    # etl.db.connect, not a raw sqlite3.connect: the Row factory this walk
    # needs and a busy_timeout against the OCR writers' locks, in one home
    # (etl/tests/test_shared_sources.py::test_one_sqlite_connect).
    conn = connect(args.db, readonly=not args.apply)
    got = survey(conn)
    rows = proposals(conn, got)
    print(f"\n  RUNNING HEADS this corpus holds: {got['seen']['heads']:,}"
          f"  (over {got['volumes']} volumes)")
    print(f"    refusing to trust its own number:"
          f" {got['seen']['the two disagree and both are possible']:,} heads")
    _report(rows, got['seen']['heads'])

    if args.apply or args.write_ledger:
        merged = read_ledger(args.ledger)
        if merged:
            live = {r["slug"] for r in merged if r.get("status") == "acted"}
            rows = [r for r in rows if r["slug"] not in live] + \
                   [r for r in merged if r.get("status") == "acted"]
        n = write_ledger(rows, args.ledger)
        print(f"\n  ledger: {n:,} rows in"
              f" {os.path.relpath(args.ledger, ROOT)}")
        rows = read_ledger(args.ledger)
    if args.apply:
        n = apply_refusal(conn, rows, args.ledger)
        print(f"  APPLIED: {n:,} entries re-dated. 0 rows created, 0 deleted,"
              " 0 ids moved.")
        print("  undo:  python3 -m etl.headrefusal"
              f" {args.db} --revert")
        # A date repair run alone is what made four volumes advertise a span
        # they no longer held on 2026-09-29. docs/REBUILD_ORDER.md puts these
        # three in this order immediately after a date changes, so they are
        # printed here rather than left to be remembered. Measured on the
        # served corpus, measured: refile moves entries to the king reigning
        # on their own new date, sequence marks the few the printed order now
        # contradicts, and the recount corrects the stale volume spans and
        # derived titles.
        # etl.verify then returns to its recorded baseline of 10 failures,
        # two of them smaller than before.
        print(f"""
  NOW STALE, in this order (docs/REBUILD_ORDER.md "what a date is"):
    python3 -m etl.refile   {args.db} --apply
    python3 -m etl.sequence {args.db} --apply
    python3 -c 'from etl.db import connect, recount_stored_totals;\\
                recount_stored_totals(connect("{args.db}"))'
  etl.verify FAILS two of its own checks until the recount has run.""")
    elif not args.write_ledger:
        print("\n  Nothing was written. --write-ledger captures the originals,"
              " --apply re-dates.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
