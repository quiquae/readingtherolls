#!/usr/bin/env python3
"""Does the Archive still name things the way this project assumes?

WHY THIS EXISTS. `bulk_dir` asked for `{identifier}_jp2.zip` and 15 volumes
(45,277 entries) kept their pages under another name -- the TITLE, as in
`Rotuli_Litterarum_Clausarum_Vol1_jp2.zip`, or a truncated identifier,
`india.history.resource.74663` -> `74663_jp2.zip`. The fetch could not see
them, `image_count` returned 0 for want of an `imagecount` field, and the
run printed "[skip] no imagecount" and exited 0. 336 ingest tests passed
throughout, because an assumption about SOMEONE ELSE'S naming is not
something a fixture can falsify.

`jp2_zip_name` now reads the name instead of guessing it, and a guard pins
three identifiers. Three is not a contract: it would not notice the day the
Archive changes convention for a volume nobody hardcoded.

So this samples REAL identifiers from the corpus and asks the Archive about
each, slowly. It belongs in its own lane -- a network test inside the fast
suite is a flake waiting for a train journey -- and is the "is the contract
still true" check the literature recommends for a recorded fixture.

WHAT IT ASSERTS, and nothing more: that for an item which HAS a page-image
zip, this project can find it. It does not require every volume to have one;
2 of 186 legitimately do not, and 19 have no Archive item at all.

    python3 scripts/the_archive_contract_still_holds.py <db> [--sample 12]
"""
from __future__ import annotations

import argparse
import os
import random
import sqlite3
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from etl.aalt.ocr_tesseract import jp2_zip_name     # noqa: E402
from etl.urls import ia_download                    # noqa: E402

PACE = 2.5


def identifiers(db: str) -> list:
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    out = []
    for (code,) in c.execute("select volume_code from volumes"):
        if "ia_" in (code or ""):
            out.append(code.split("ia_")[-1])
    return sorted(set(out))


def resolves(ident: str, name: str, timeout: int = 45) -> bool:
    """Does the name this project chose actually fetch? A HEAD, no body."""
    import urllib.error
    import urllib.request
    url = ia_download(ident, name)
    req = urllib.request.Request(url, method="HEAD")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return 200 <= r.status < 400
    except urllib.error.HTTPError as e:
        return 200 <= e.code < 400
    except Exception:
        return False


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("--sample", type=int, default=12)
    ap.add_argument("--seed", type=int, default=None)
    a = ap.parse_args(argv)

    ids = identifiers(a.db)
    if not ids:
        print("  no ia_ identifiers in this corpus; nothing to ask")
        return 2
    rnd = random.Random(a.seed if a.seed is not None else int(time.time()))
    pick = rnd.sample(ids, min(a.sample, len(ids)))

    named = broken = none = 0
    odd = []
    for ident in pick:
        name = jp2_zip_name(ident)
        if name is None:
            none += 1
            print(f"   {ident[:34]:<36} no zip on the item, or no item")
        else:
            named += 1
            ok = resolves(ident, name)
            if not ok:
                broken += 1
            if name != f"{ident}_jp2.zip":
                odd.append(ident)
            print(f"   {ident[:34]:<36} {'OK  ' if ok else 'DEAD'}  {name[:40]}")
        time.sleep(PACE)

    print(f"\n  asked {len(pick)}: {named} named a zip, {none} had none,"
          f" {len(odd)} were not named for the identifier")
    if broken:
        print(f"  {broken} NAME DID NOT FETCH -- the Archive's convention has"
              f" moved, or the item changed")
        return 1
    if not named:
        print("  nothing was named, so nothing was tested: widen the sample")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
