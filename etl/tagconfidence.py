"""How much a tag row is actually worth, written onto the row.

`entry_tag` holds 863,547 rows and, until this pass, no way to tell a
statement from a guess. 611,937 of them were read out of the entry's own words.
The other 251,610 come from the printed General Indexes, and 249,694 of the
251,617 index rows cite a PAGE, not an entry. A page holds about seven entries,
so a head indexed on page 440 was written onto all seven.

Measured on the served corpus: of the 251,610 index-stated rows, **7.0%**
contain the head word anywhere in the entry text. `murage` is tagged onto 1,733
entries and 142 of them say "murage". Across 40 sampled heads the median was
8.1%, and all 40 were under 25%.

The site showed all of it identically, so "this entry concerns murage" was
printed 1,733 times and was true about 142 times.

FOUR WORDS, IN DESCENDING EVIDENCE
----------------------------------

  stated        The entry text carries the head, singular or plural.
                17,675 rows. An entry-level claim, and safe to make.

  sole-on-page  The head was cited on a page holding exactly one entry, so the
                citation can only mean this one. 1,673 rows.

  superseded    A DIFFERENT entry on the same page states the head and this one
                does not. 100,215 rows. This is the finding: two fifths of the
                index tags can be shown wrong by positive evidence, not by the
                absence of evidence, because a better referent is sitting on
                the same page.

  page-only     The head was cited on this page and nothing separates the
                entries on it. 132,047 rows. True about the page, unproven
                about the entry, and it must not be printed as though it were
                a statement about the entry.

Rows read out of the entry text keep the word `textual`.

NOTHING IS DELETED. A reading is never thrown away on this project, and a
page-level citation is a real fact about a real printed index; it is simply not
the fact the site was presenting. The repair is that every row now says which
kind of fact it is, and the site can rank and filter on it.

WHY NOT GUESS THE RIGHT ENTRY. `scripts/head_evidence.py` mined high-lift
n-grams per head to catch entries that mean the head without using the word.
It works for some: `Jews` yields "the chest of the chirographers", the archa,
genuinely diagnostic. It fails for others in a way that would be invisible if
trusted: `Murage` yields "reginald trubbe" and "overeslegh held", personal
names from single entries. The miner is seeded from the diluted pool, so it
inherits the dilution. Guessing with it would replace a known error rate with
an unknown one.

    python3 -m etl.tagconfidence data/rolls_public_demo.db --dry-run
    python3 -m etl.tagconfidence data/rolls_public_demo.db
"""
from __future__ import annotations

import argparse
import re
import sqlite3
import sys

from .db import connect
from collections import defaultdict

SCHEMA_COL = "confidence"
WORDS = ("stated", "sole-on-page", "superseded", "page-only", "textual")


def terms_for(tag_id: str, label: str | None) -> set[str]:
    """Every spelling of the head worth looking for, singular AND plural.

    An earlier pass only ADDED suffixes, so the head `pardons` was tested
    against entries reading "Pardon to John" and scored 0 of 555. It scores 94
    once the plural can be stripped as well as added, and `coroners` goes from
    22 to 316. The headline barely moved (6.1% to 7.0%) but a measurement that
    is wrong in a knowable way should not be the one on the record.
    """
    seen: set[str] = set()
    for base in (tag_id.replace("-", " "), (label or "").lower()):
        base = base.strip()
        if len(base) < 3:
            continue
        seen.add(base)
        if base.endswith("ies") and len(base) > 4:
            seen.add(base[:-3] + "y")
        elif base.endswith("es") and len(base) > 4:
            seen.add(base[:-2])
        if base.endswith("s") and len(base) > 3:
            seen.add(base[:-1])
    return {t for t in seen if len(t) >= 3}


def pattern_for(tag_id: str, label: str | None):
    terms = terms_for(tag_id, label)
    if not terms:
        return None
    longest_first = sorted(terms, key=len, reverse=True)
    return re.compile(r"\b(?:" + "|".join(re.escape(t) for t in longest_first)
                      + r")(?:s|es)?\b", re.I)


# Heads the corpus itself shows to be unusable: cited hundreds of times and
# never present in the text. `treland` is Ireland with the I lost off the scan.
# They are NOT excluded here, because deciding a head is junk is the
# vocabulary's job, not this pass's; they simply fall to page-only like
# anything else without evidence, and the count below names them so the
# vocabulary review has the list.
def damaged_heads(conn, floor: int = 200, ceiling: float = 0.02) -> list:
    out = []
    rows = conn.execute(
        "SELECT et.tag_id, t.label, COUNT(*) n FROM entry_tag et"
        " LEFT JOIN taxonomy t ON t.tag_id = et.tag_id"
        " WHERE et.source = 'index-stated' GROUP BY 1,2 HAVING n >= ?",
        (floor,)).fetchall()
    for tag_id, label, n in rows:
        pat = pattern_for(tag_id, label)
        if not pat:
            continue
        hit = conn.execute(
            "SELECT COUNT(*) FROM entry_tag et JOIN entries e ON e.id = et.entry_id"
            " WHERE et.tag_id = ? AND et.source = 'index-stated'"
            " AND e.entry_text IS NOT NULL", (tag_id,)).fetchone()[0]
        if not hit:
            continue
        said = sum(1 for (t,) in conn.execute(
            "SELECT e.entry_text FROM entry_tag et JOIN entries e ON e.id = et.entry_id"
            " WHERE et.tag_id = ? AND et.source = 'index-stated'", (tag_id,))
            if t and pat.search(t))
        if said / n < ceiling:
            out.append((tag_id, n, said))
    return sorted(out, key=lambda r: -r[1])


def classify(conn) -> dict:
    """entry_tag rowid-ish key -> one of WORDS, for every index-stated row."""
    labels = {r[0]: r[1] for r in conn.execute("SELECT tag_id, label FROM taxonomy")}
    pats: dict = {}
    groups: dict = defaultdict(list)

    for eid, tag, vol, page, text in conn.execute(
            "SELECT et.entry_id, et.tag_id, e.volume_id, e.page_number, e.entry_text"
            " FROM entry_tag et JOIN entries e ON e.id = et.entry_id"
            " WHERE et.source = 'index-stated'"):
        if tag not in pats:
            pats[tag] = pattern_for(tag, labels.get(tag))
        pat = pats[tag]
        said = bool(pat and text and pat.search(text))
        groups[(vol, page, tag)].append((eid, said))

    verdict: dict = {}
    for (_vol, _page, tag), members in groups.items():
        any_said = any(s for _e, s in members)
        for eid, said in members:
            if said:
                verdict[(eid, tag)] = "stated"
            elif any_said:
                verdict[(eid, tag)] = "superseded"
            elif len(members) == 1:
                verdict[(eid, tag)] = "sole-on-page"
            else:
                verdict[(eid, tag)] = "page-only"
    return verdict


# Rows that must land where they land. Each is a real (entry, tag) pair on the
# served corpus, checked by hand against the entry text.
def run_controls(conn, verdict: dict) -> int:
    checks = [
        # murage: the head is tagged onto 1,733 entries, 142 say the word
        ("murage", "stated", lambda n: n >= 140,
         "entries that actually say 'murage'"),
        ("murage", "superseded", lambda n: n > 0,
         "entries sharing a page with one that says it"),
    ]
    bad = 0
    print("--- controls ---")
    for tag, word, ok, why in checks:
        n = sum(1 for (e, t), w in verdict.items() if t == tag and w == word)
        good = ok(n)
        bad += not good
        print(f"  {'ok  ' if good else 'FAIL'} {tag}/{word}: {n:,}  ({why})")
    total = len(verdict)
    if total < 200_000:
        print(f"  FAIL only {total:,} rows classified; expected ~251,610")
        bad += 1
    else:
        print(f"  ok   {total:,} rows classified")
    print(f"--- {2 + 1 - bad}/3 controls pass ---\n")
    return bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--damaged", action="store_true",
                    help="list heads whose own word never appears")
    args = ap.parse_args(argv)

    conn = connect(args.db)
    conn.row_factory = sqlite3.Row

    if args.damaged:
        for tag, n, said in damaged_heads(conn):
            print(f"{tag:<26}{n:>7,} cited {said:>5,} say it")
        return 0

    verdict = classify(conn)
    if run_controls(conn, verdict):
        print("CONTROLS FAILED. Nothing written.")
        return 1

    counts: dict = defaultdict(int)
    for w in verdict.values():
        counts[w] += 1
    n_textual = conn.execute(
        "SELECT COUNT(*) FROM entry_tag WHERE source <> 'index-stated'").fetchone()[0]
    counts["textual"] = n_textual

    total = sum(counts.values())
    print(f"{'word':<16}{'rows':>10}   share")
    for w in WORDS:
        n = counts.get(w, 0)
        print(f"{w:<16}{n:>10,}   {100*n/total:5.1f}%")
    print(f"{'':<16}{'-'*10}")
    print(f"{'total':<16}{total:>10,}")

    if args.dry_run:
        print("\n--dry-run: nothing written.")
        return 0

    cols = {r[1] for r in conn.execute("PRAGMA table_info(entry_tag)")}
    if SCHEMA_COL not in cols:
        conn.execute(f"ALTER TABLE entry_tag ADD COLUMN {SCHEMA_COL} TEXT")
        print(f"\nadded entry_tag.{SCHEMA_COL}")
    conn.execute(
        f"UPDATE entry_tag SET {SCHEMA_COL} = 'textual'"
        " WHERE source <> 'index-stated'")
    # `source` is part of the key. 1,062 (entry_id, tag_id) pairs carry BOTH an
    # index-stated row and a text-inferred one -- the index cited the page AND
    # the entry says the word -- and without this clause the second statement
    # reached across and relabelled 1,066 textual rows as index verdicts.
    # item_id cannot stand in for it: 863,547 rows share 588,425 item_ids.
    conn.executemany(
        f"UPDATE entry_tag SET {SCHEMA_COL} = ? WHERE entry_id = ? AND tag_id = ?"
        " AND source = 'index-stated'",
        [(w, e, t) for (e, t), w in verdict.items()])
    conn.execute("CREATE INDEX IF NOT EXISTS idx_entry_tag_conf"
                 f" ON entry_tag({SCHEMA_COL})")
    conn.commit()

    # WHAT WAS PLANNED MUST BE WHAT IS STORED. The first run of this pass
    # reported one distribution and wrote another, off by a thousand rows in
    # two directions at once, because the UPDATE key was too loose. Counting
    # the plan and trusting it is how that goes unnoticed; counting the table
    # afterwards is how it does not.
    stored = {r[0]: r[1] for r in conn.execute(
        f"SELECT {SCHEMA_COL}, COUNT(*) n FROM entry_tag GROUP BY 1")}
    print("\nwritten. as stored:")
    drift = []
    for w in WORDS:
        want, got = counts.get(w, 0), stored.get(w, 0)
        flag = "" if want == got else f"   <-- PLANNED {want:,}"
        if want != got:
            drift.append(w)
        print(f"  {w:<16}{got:>10,}{flag}")
    unlabelled = conn.execute(
        f"SELECT COUNT(*) FROM entry_tag WHERE {SCHEMA_COL} IS NULL").fetchone()[0]
    if unlabelled:
        drift.append("unlabelled")
        print(f"  {'(none)':<16}{unlabelled:>10,}   <-- rows left with no word")
    conn.close()
    if drift:
        print(f"\nSTORED DOES NOT MATCH PLAN for: {', '.join(drift)}")
        return 1
    print("\nstored matches the plan exactly.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
