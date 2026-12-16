"""The deploy never removed anything, so every file ever shipped is still there.

Found 25 September by the two-origin revision guard, which reported the two
machines serving different code. They were not: no file DIFFERED. The remote
simply held 33 the repo does not, among them `web/static/js/netcore.js` and
`etl/aalt/hathi_ingest.py` (deleted in commits 194e369 and c8472ab), four
superseded templates (`entry.html`, `dim_person.html`, `dim_place.html`,
`_facsimile_panel.html`), a `.pytest_cache`, a `.claude/launch.json`, the old
Render and HuggingFace deploy files, and two iCloud conflict copies.

Nothing referenced any of them, so nothing was broken. That is luck. A
renamed script stays reachable at its old URL beside the new one; a deleted
template stays available to any route that still names it, so the two
origins would render different pages from the same request. And the standing
harm is the guard itself: it reads red for a reason that is not drift, and a
guard that is always red is one nobody reads.

Three properties, and the second is the one that already failed once.
"""
from __future__ import annotations

import os
import re

import pytest

SCRIPT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "scripts", "deploy.sh")


@pytest.fixture(scope="module")
def script():
    with open(SCRIPT, encoding="utf-8") as f:
        return f.read()


def test_the_staging_tree_mirrors_the_repo(script):
    """Without --delete on the STAGING rsync the staging tree accumulates
    exactly the same orphans as the live one, and comparing the two finds
    nothing. That is what the first version of this did."""
    m = re.search(r'staging the working tree.*?\n(.*?)\|\| die "staging',
                  script, re.S)
    assert m, "the staging step is gone or renamed"
    assert "--delete" in m.group(1), (
        "the staging rsync does not mirror the repo, so the stale-file"
        " comparison below it cannot see anything")


def test_the_stale_check_itemizes(script):
    """`rsync -n --delete` prints NOTHING about deletions unless it is being
    chatty. The first version of this gate used `-an` and a `sed` for
    "deleting ", and reported "none" against a tree holding 33 files. A gate
    that cannot see is worse than no gate, so the flag is asserted."""
    m = re.search(r"STALE=\$\((.*?)\)\n", script, re.S)
    assert m, "the stale-file check is gone"
    body = m.group(1)
    assert re.search(r"rsync\s+-[a-z]*i[a-z]*n|rsync\s+-[a-z]*n[a-z]*i", body), (
        "the stale check does not pass -i (--itemize-changes), so rsync will"
        " report no deletions at all and the gate will always say 'none'")
    assert "deleting" in body, "nothing reads the deletion marker"


def test_it_reports_by_default_and_deletes_only_when_asked(script):
    """Removing files from the machine serving readers is the owner's call,
    the same as removing a corpus backup."""
    assert "PRUNE_REMOTE" in script, "there is no way to ask for the prune"
    assert re.search(r'PRUNE_REMOTE:-0', script), (
        "PRUNE_REMOTE does not default to off, so a deploy would delete"
        " from production without anyone asking for it")


def test_the_gitignored_vendor_directory_is_spared(script):
    """`web/static/vendor/*` is gitignored on purpose, so the repo is not
    the authority on what belongs there and must not be used to empty it."""
    m = re.search(r"STALE=\$\((.*?)\)\n", script, re.S)
    assert "web/static/vendor" in m.group(1), (
        "the stale check would propose deleting the vendored libraries,"
        " which the repo deliberately does not carry")


def test_the_prune_happens_after_the_snapshot(script):
    """Step 3 snapshots the live tree. The prune must come after it, or the
    deletion is the one thing --rollback cannot undo."""
    snap = script.index("snapshotting the live code")
    prune = script.index("PRUNE_REMOTE")
    assert snap < prune, (
        "the prune runs before the snapshot, so --rollback cannot bring back"
        " what it removed")


def test_the_local_restart_asks_whether_the_laptop_is_an_origin(script):
    """Step 6a exists to keep a SECOND origin in step. Since 2026-09-25
    there is only one: the laptop's connectors are stopped and
    `launchctl disable`d.

    The plist was left in place so the arrangement can be restored, so a
    test on the FILE would still pass and every deploy would restart a
    server no reader can reach -- printing "both machines serve this build"
    about one machine. The condition has to be whether a connector is
    loaded."""
    m = re.search(r"6a\..*?\nfi\n", script, re.S)
    assert m, "step 6a is gone or no longer ends where expected"
    block = script[script.index("6a. THE OTHER ORIGIN"):script.index('say "6. done"')]
    assert "com" in block and "rolls" in block and "tunnel" in block, (
        "step 6a does not check whether a tunnel connector is loaded, so it"
        " cannot tell a second origin from a development server")
    assert "launchctl list" in block, (
        "the check does not ask launchd what is actually running")
