#!/usr/bin/env python3
"""Is there finished work sitting in a worktree that never reached main?

THE STATE THIS FOUND, on 2026-09-22. `.claude/worktrees/ocr-zero-guard` held
two commits, pushed to origin and never merged, whose subject was live every
single night:

    A re-OCR that parses nothing now fails, and Latin volumes are not selected

Main was still choosing re-OCR targets with a hand-written blocklist of
identifier fragments that misses ten of the corpus's 21 Latin volumes, and had
no guard at all for a parse that returns nothing. So the nightly job ran for
two days with the fix for its own recurring failure sitting on disk, unread,
in a directory nobody opens. The worktree was still LOCKED by a session whose
process had exited.

Nothing checked for this, and there is a standing rule that it must not
happen. A rule with no check is a hope.

WHAT IT REPORTS, in the order it matters:

  STRANDED    commits on a worktree branch that are not on main. This is the
              fault: the work exists and nothing uses it.
  UNPUSHED    of those, the ones with no remote copy either, which is worse
              -- one `rm -rf` and they are gone.
  STALE LOCK  a worktree locked by a process that is no longer running. The
              lock is what makes a dead worktree look busy.
  MERGED      a worktree whose branch is fully contained in main. Not a fault,
              just nothing left to do but remove it.
  ICLOUD      conflict copies ("file 2.csv") beside real files. ~/Documents is
              iCloud Drive and it forks files under a worktree freely; 14 sat
              in that worktree and made `git status` look like live work.

It does not delete anything. A worktree can hold the only copy of something.

    python3 scripts/no_work_stranded_in_a_worktree.py
    python3 scripts/no_work_stranded_in_a_worktree.py --strict   # exit 1 on a fault
"""
from __future__ import annotations

import argparse
import glob
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN = "main"
# "…/data/nightly/step3_log 2.txt" -- the shape iCloud gives a forked file.
ICLOUD_FORK = re.compile(r" \d+(\.[A-Za-z0-9]+)?$")


def git(*args: str, cwd: str = ROOT) -> str:
    try:
        r = subprocess.run(["git", "-C", cwd, *args], capture_output=True,
                           text=True, timeout=120)
        return (r.stdout or "").strip()
    except Exception:
        return ""


def worktrees() -> list:
    """[{path, head, branch, locked, reason}] for every worktree but the main one."""
    out, cur = [], {}
    for line in git("worktree", "list", "--porcelain").splitlines():
        if not line.strip():
            if cur:
                out.append(cur)
            cur = {}
            continue
        key, _, val = line.partition(" ")
        if key == "worktree":
            cur = {"path": val, "locked": False, "reason": "", "branch": "",
                   "head": ""}
        elif key == "HEAD":
            cur["head"] = val
        elif key == "branch":
            cur["branch"] = val.replace("refs/heads/", "")
        elif key == "locked":
            cur["locked"] = True
            cur["reason"] = val
    if cur:
        out.append(cur)
    return [w for w in out if os.path.abspath(w["path"]) != os.path.abspath(ROOT)]


def lock_holder_alive(reason: str) -> bool | None:
    """True/False if the lock names a pid we can ask about, else None.

    The lock reads "claude session <name> (pid 97782 start …)". A lock whose
    process is gone is what makes an abandoned worktree look like somebody
    else's live session, which is the reason not to touch it."""
    m = re.search(r"\bpid (\d+)\b", reason or "")
    if not m:
        return None
    try:
        os.kill(int(m.group(1)), 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True                    # alive, owned by someone else
    except Exception:
        return None


def icloud_forks(path: str) -> list:
    out = []
    for p in glob.glob(os.path.join(path, "**", "*"), recursive=True):
        if ".git" in p.split(os.sep):
            continue
        stem = os.path.basename(p)
        if ICLOUD_FORK.search(os.path.splitext(stem)[0] + os.path.splitext(stem)[1]):
            # "step3_log 2.txt" -> the original is "step3_log.txt"
            orig = re.sub(r" \d+(\.[A-Za-z0-9]+)?$",
                          lambda m: m.group(1) or "", stem)
            if orig != stem and os.path.exists(os.path.join(os.path.dirname(p), orig)):
                out.append(os.path.relpath(p, path))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args(argv)

    wts = worktrees()
    if not wts:
        print("no worktrees; nothing can be stranded in one")
        return 0
    faults = []
    print(f"{len(wts)} worktree(s) beside the main checkout\n")
    for w in wts:
        branch = w["branch"] or w["head"][:12]
        print(f"=== {os.path.relpath(w['path'], ROOT)}  [{branch}]")
        ahead = git("rev-list", "--count", f"{MAIN}..{branch}") if w["branch"] else ""
        behind = git("rev-list", "--count", f"{branch}..{MAIN}") if w["branch"] else ""
        if w["branch"] and ahead.isdigit() and int(ahead):
            print(f"  STRANDED   {ahead} commit(s) not on {MAIN}"
                  f" ({behind} of {MAIN}'s it lacks)")
            for line in git("log", "--oneline", f"{MAIN}..{branch}").splitlines()[:6]:
                print(f"               {line}")
            upstream = git("rev-parse", "--abbrev-ref",
                           f"{branch}@{{upstream}}")
            if not upstream:
                print("  UNPUSHED   and there is NO remote copy: this exists"
                      " only on this disk")
                faults.append(f"{branch}: {ahead} commits, no remote copy")
            else:
                unpushed = git("rev-list", "--count", f"{upstream}..{branch}")
                if unpushed.isdigit() and int(unpushed):
                    print(f"  UNPUSHED   {unpushed} of them are not on"
                          f" {upstream} either")
                    faults.append(f"{branch}: {unpushed} commits only on this disk")
                else:
                    print(f"  pushed to  {upstream}")
                faults.append(f"{branch}: {ahead} commits not on {MAIN}")
        elif w["branch"]:
            print(f"  MERGED     fully contained in {MAIN}; nothing left but"
                  " to remove it")
        if w["locked"]:
            alive = lock_holder_alive(w["reason"])
            state = ("held by a live process" if alive else
                     "STALE: the process is gone" if alive is False else
                     "no pid in the reason, cannot tell")
            print(f"  LOCKED     {w['reason'][:70]}")
            print(f"             {state}")
            if alive is False:
                faults.append(f"{branch}: locked by a dead process")
        forks = icloud_forks(w["path"])
        if forks:
            print(f"  ICLOUD     {len(forks)} conflict copies beside real"
                  " files, which make `git status` look like live work")
            for f in forks[:4]:
                print(f"               {f}")
        dirty = git("status", "--porcelain", cwd=w["path"]).splitlines()
        real = [d for d in dirty
                if not any(f in d for f in forks)] if forks else dirty
        if real:
            print(f"  UNCOMMITTED {len(real)} file(s) that are not iCloud forks")
        print()

    if faults:
        print(f"{len(faults)} thing(s) to settle:")
        for f in faults:
            print(f"  {f}")
        print("\nThe rule is that work does not live in a worktree: land it on"
              f" {MAIN}. Nothing here\ndeletes a worktree, because one can hold"
              " the only copy of something.")
        return 1 if a.strict else 0
    print("nothing stranded")
    return 0


if __name__ == "__main__":
    sys.exit(main())
