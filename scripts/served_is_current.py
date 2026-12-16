"""Is the site serving the newest corpus we have built?

Written after two days of reporting fixes as done while the site served a
database from before any of them. Every claim was true of the code and false
of what the owner could see, which is the same failure as a function nothing
calls, one level up: the work exists and is not reachable.

A note to self did not fix it (one was written and the swap still did not
happen), so this is the mechanical version. It compares what the web service
is actually configured to read against every corpus on disk, and exits
non-zero when something newer is sitting there unpublished.

    python3 scripts/served_is_current.py          # before claiming anything is live
    python3 scripts/served_is_current.py --quiet  # exit code only
"""
from __future__ import annotations

import argparse
import glob
import os
import plistlib
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = [os.path.join(ROOT, "data")]
# The service that answers readingtherolls.com. Its ROLLS_DB is the only
# statement of what is actually served; anything else is an assumption.
PLIST = os.environ.get("ROLLS_SERVICE_FILE", "")


def served_path() -> str | None:
    """The database the public service is configured to read, from its own
    launch agent rather than from what anybody remembers."""
    try:
        with open(PLIST, "rb") as f:
            args = plistlib.load(f).get("ProgramArguments", [])
    except OSError:
        return None
    for chunk in args:
        for token in str(chunk).split():
            if token.startswith("ROLLS_DB="):
                # the plist holds a shell line, so the value can carry
                # whatever punctuation followed it in the command
                return token.split(chr(61), 1)[1].strip(''';"' ''')
    return None


# WHAT MAKES A CORPUS PUBLISHABLE, and why counting entries does not.
#
# docs/REBUILD_ORDER.md: "The public corpus is a strip of that one, never a
# parallel build", and the strip is `--strip-source ref`. So the full corpus
# is ALWAYS bigger and ALWAYS newer than what is served, permanently and by
# design, and a check that ranks corpora by entry count and build date alone
# reports that forever.
#
# It did. rolls_rebuild.db held 693,224 entries against the served 584,660
# and this said "newer, not served" for five weeks, which read as 108,564
# entries being withheld from readers. All 108,564 are `ref`. Stripped, the
# rebuild holds exactly the same 584,660 entries the site already serves.
#
# A fuller build existing is not a failure. A newer PUBLISHABLE build sitting
# unserved is the failure this file was written for, and it is still caught.
STRIPPED_SOURCE = "ref"


def built(path: str) -> tuple[str, int, int] | None:
    """(build_date, entry count, entries of the stripped source) for a
    corpus, or None if it cannot be read."""
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        date = dict(conn.execute(
            "SELECT key, value FROM meta WHERE key='build_date'")).get(
                "build_date", "")
        n = conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
        try:
            held = conn.execute(
                "SELECT COUNT(*) FROM entries WHERE source = ?",
                (STRIPPED_SOURCE,)).fetchone()[0]
        except sqlite3.Error:
            held = 0
        conn.close()
        return date, n, held
    except sqlite3.Error:
        return None


def corpora() -> list:
    """Every corpus on disk, newest build first. A `.prev` is a rollback and a
    `.work` is mid-write, so neither is a candidate for publication."""
    seen, out = set(), []
    for d in DATA:
        for p in sorted(glob.glob(os.path.join(d, "*.db"))):
            real = os.path.realpath(p)
            if real in seen or p.endswith((".prev", ".work")):
                continue
            seen.add(real)
            got = built(p)
            if got and got[1] > 1000:          # a fixture is not a corpus
                out.append((got[0], got[1], got[2], p))
    return sorted(out, reverse=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="served_is_current",
                                 description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    serving = served_path()
    if not serving:
        print("cannot tell what is served: no ROLLS_DB in the launch agent",
              file=sys.stderr)
        return 2
    now = built(serving)
    all_of_them = corpora()
    if not now:
        print(f"the served database cannot be read: {serving}", file=sys.stderr)
        return 2

    def elsewhere(c):
        return os.path.realpath(c[3]) != os.path.realpath(serving)

    newer = [c for c in all_of_them if c[0] > now[0] and elsewhere(c)]
    publishable = [c for c in newer if not c[2]]
    fuller = [c for c in newer if c[2]]
    if not args.quiet:
        print(f"serving   {os.path.basename(serving)}  built {now[0][:16]}"
              f"  {now[1]:,} entries")
        for date, n, held, p in all_of_them[:6]:
            if (date, n, held, p) in publishable:
                mark = "  <- NEWER, PUBLISHABLE, NOT SERVED"
            elif (date, n, held, p) in fuller:
                mark = f"  (full build: {held:,} {STRIPPED_SOURCE} entries)"
            else:
                mark = ""
            print(f"  on disk {os.path.basename(p):32} {date[:16]}"
                  f"  {n:>9,}{mark}")
        for date, n, held, p in fuller:
            print(f"\n{os.path.basename(p)} is newer and holds {held:,}"
                  f" {STRIPPED_SOURCE} entries, so it is the FULL corpus and"
                  f" not a publishable strip. Stripped it holds"
                  f" {n - held:,} entries. To publish it:"
                  f"\n  python3 -m etl.slim_db {p} --out"
                  f" <public>.db.new --strip-source {STRIPPED_SOURCE}"
                  f" --keep-indexes")
    if publishable:
        best = publishable[0]
        print(f"\n{len(publishable)} publishable corpus/corpora newer than"
              f" what is served. Newest: {os.path.basename(best[3])},"
              f" {best[1]:,} entries, built {best[0][:16]}."
              f"\nDo not report work as live until this is swapped in.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
