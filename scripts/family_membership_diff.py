"""Which people each family page holds, before and after a change.

WHY THIS EXISTS. Phase 1 of the surname-combining work is a refactor
that claims to change no family's membership, and a refactor that says
it changes nothing and is never checked is just a change nobody looked
at. Take a snapshot, make the change, take another, diff.

    python3 scripts/family_membership_diff.py snapshot before.json
    ... make the change ...
    python3 scripts/family_membership_diff.py snapshot after.json
    python3 scripts/family_membership_diff.py diff before.json after.json

Exit 0 when the two agree, 1 when they do not.

WHICH FAMILIES. Every key the printed index names (20,833 of them were
present in `persons`; 20,815 on 2026-11-09, after `name_xrefs` lost the
cut headings and the names ending in an article) plus a fixed random
sample of 1,000 others, because only a key with a cross-reference or a
near spelling can gain anything from a combine, and walking all 100,204
is minutes of a throttled box for no extra information. The random
sample is seeded, so the two runs compare the same families.
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from etl.db import connect                                    # noqa: E402
from web import analytics                                     # noqa: E402
from web.config import resolve_db_path                        # noqa: E402

SAMPLE = 1000
SEED = 20260926


def _keys(conn) -> list[str]:
    named = [r[0] for r in conn.execute(
        "SELECT DISTINCT surname_key FROM persons WHERE surname_key IS NOT"
        " NULL AND surname_key <> '' AND surname_key IN ("
        " SELECT source_key FROM name_xrefs UNION"
        " SELECT target_key FROM name_xrefs)")]
    rest = [r[0] for r in conn.execute(
        "SELECT DISTINCT surname_key FROM persons WHERE surname_key IS NOT"
        " NULL AND surname_key <> ''")]
    rng = random.Random(SEED)
    extra = rng.sample(sorted(set(rest) - set(named)),
                       min(SAMPLE, len(set(rest) - set(named))))
    return sorted(set(named) | set(extra))


def snapshot(out: Path) -> None:
    conn = connect(str(resolve_db_path()), readonly=True)
    try:
        keys = _keys(conn)
        print(f"walking {len(keys):,} families", file=sys.stderr)
        got = {}
        for i, key in enumerate(keys, 1):
            if i % 2000 == 0:
                print(f"  {i:,}", file=sys.stderr)
            got[key] = sorted(r["slug"] for r in members_of(conn, key))
        out.write_text(json.dumps(got, indent=0, sort_keys=True))
        print(f"wrote {out} ({len(got):,} families)", file=sys.stderr)
    finally:
        conn.close()


_INDEX: dict = {}


def _index(conn):
    """analytics.family_label_index, built ONCE.

    web/routes/family.py passes `index=` from a per-corpus cache in
    web/context.py, and that argument is the whole cost of this script:
    without it `similar_families` rebuilds a corpus-wide index on every
    call, 1.3 to 1.5 seconds each. Measured at 0.44 families a second,
    which is 829 minutes for the 21,833 this walks. With it, the index
    is paid once.
    """
    if "i" not in _INDEX:
        _INDEX["i"] = analytics.family_label_index(conn)
    return _INDEX["i"]


def members_of(conn, key: str):
    """The people /family/{key} lists, asked of the page's own sequence.

    IT USED TO MIRROR THE ROUTE, and the mirror missed a step. Until
    2026-11-09 this restated web/routes/family.py "deliberately rather
    than importing it", because the sequence was the body of a request
    handler. It kept every person of an imported key, where the page
    keeps only those whose surname matches the name the index printed
    (`matches_index_name`), so the tool counted people the page never
    lists. The sequence is `web.routes.family.family_members` now, and
    this calls it: the page and its check cannot come to disagree.

    A snapshot taken before 2026-11-09 counted by the mirror. Diff it
    only against another taken by the same version of this file.
    """
    from web.routes.family import family_members

    fam = family_members(conn, key, [key], family_index=_index)
    return fam.members if fam else []


def diff(a: Path, b: Path) -> int:
    A = json.loads(a.read_text())
    B = json.loads(b.read_text())
    bad = 0
    for key in sorted(set(A) | set(B)):
        x, y = set(A.get(key) or ()), set(B.get(key) or ())
        if x == y:
            continue
        bad += 1
        gained = sorted(y - x)[:6]
        lost = sorted(x - y)[:6]
        marks = " ".join([f"+{s}" for s in gained] + [f"-{s}" for s in lost])
        print(f"{key}: {marks}")
    print(f"\n{bad:,} families differ of {len(set(A) | set(B)):,}")
    return 1 if bad else 0


def main(argv: list[str]) -> int:
    if len(argv) == 3 and argv[1] == "snapshot":
        snapshot(Path(argv[2]))
        return 0
    if len(argv) == 4 and argv[1] == "diff":
        return diff(Path(argv[2]), Path(argv[3]))
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
