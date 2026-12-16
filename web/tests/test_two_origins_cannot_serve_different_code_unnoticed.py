"""readingtherolls.com has more than one machine answering it. Say which.

`cloudflared tunnel info rolls-demo`, 22 September 2026: THREE connectors
registered on the tunnel that fronts the domain, two darwin_arm64 on the
laptop and one linux_amd64 at 192.0.2.10. Cloudflare picks a connector per
request. There is no leader and no failover, so a deploy that reaches one
machine leaves the other serving the old build to roughly half of all
readers, quietly, for as long as it keeps running.

docs/HOSTING_SETUP.md section 6.1 warned about that overlap and offered
`/healthz` as the way to confirm the two machines agree. `/healthz` could not
do it. It reported `entry_count` and `build_date`, and both of those describe
the CORPUS: two machines can carry the identical 5.3 GB database and run code
a month apart. Measured on 22 September 2026, fourteen healthz samples across
the two origins were byte-identical while the thing that actually proved the
builds matched was a content hash buried in the HTML.

So `web/revision.py` puts a digest of the CODE in the health check, and
`scripts/origins_agree.py` samples the public domain enough times to meet
every connector. The tests below hold the four properties that make that
comparison mean anything. Three of them are about the digest being the same
on two machines, which is the only thing it is for, and each names the
shortcut that would break it:

  1. it is there at all, and it is not "unknown";
  2. it does not depend on WHERE the tree is checked out, so an absolute
     path must never reach the hash;
  3. it moves when a served file moves or changes, including a template,
     because a Python-only marker would miss a whole class of deploy;
  4. what it walks is what git carries, which is what makes it
     reproducible rather than merely unique: one generated file under web/
     would give every machine its own permanent revision, and a check that
     always disagrees is a check nobody reads.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from web import revision

REPO = Path(__file__).resolve().parent.parent.parent


@pytest.fixture()
def tree(tmp_path):
    """A copy of the served directories, at a path of its own.

    Copied rather than fabricated: the properties being checked are about
    THIS tree, and a two-file stand-in would pass while the real walk
    tripped over something in web/static.
    """
    for name in revision.SERVED:
        src = REPO / name
        if src.is_dir():
            shutil.copytree(
                src, tmp_path / name,
                ignore=shutil.ignore_patterns(*revision.SKIP_DIRS, "*.pyc"))
    revision._CACHE.pop(str(tmp_path), None)
    return tmp_path


def _fresh(root) -> str:
    revision._CACHE.pop(str(root), None)
    return revision.code_revision(root)


class TestTheHealthCheckSaysWhichCode:

    def test_healthz_reports_a_code_revision(self, client):
        body = json.loads(client.get("/healthz").content)
        assert "code" in body, (
            "/healthz is the documented way to compare two origins "
            "(HOSTING_SETUP 6.1) and without this field it compares only "
            f"the corpus: {body}")
        assert body["code"] != "unknown", (
            "the served tree could not be read, so the health check cannot "
            "say which build it is")
        assert len(body["code"]) == revision.LENGTH

    def test_healthz_still_reports_the_corpus(self, client):
        """The code half is an addition. A corpus split is the same class
        of fault and these fields are what scripts/edge_is_current.py and
        the nightly read."""
        body = json.loads(client.get("/healthz").content)
        for field in ("status", "entry_count", "build_date", "fixture"):
            assert field in body, f"/healthz lost {field}: {body}"

    def test_the_revision_is_computed_before_a_request_asks(self, client):
        """Warmed in create_app. It reads 13.2 MB across 530 files, and a
        liveness check that takes a quarter of a second the first time is
        a liveness check that flaps."""
        assert str(revision._root()) in revision._CACHE


class TestItMeansTheSameThingOnTwoMachines:

    def test_the_same_code_at_a_different_path_has_the_same_revision(
            self, tree):
        """The one property the whole idea rests on.

        The remote is an rsync of this tree into /srv/rolls, so the two
        machines never share a path. Hashing an absolute path, or letting
        the checkout directory's name in, would make every machine report
        a different build and the comparison would be noise.
        """
        assert _fresh(tree) == revision.code_revision(REPO)

    def test_a_changed_python_file_changes_the_revision(self, tree):
        before = _fresh(tree)
        target = tree / "web" / "caching.py"
        target.write_text(target.read_text() + "\n# one byte of drift\n")
        assert _fresh(tree) != before

    def test_a_changed_template_changes_the_revision(self, tree):
        """A marker over .py alone would miss this, and so would the
        stylesheet hash in the HTML: a template edit changes neither."""
        before = _fresh(tree)
        target = next((tree / "web" / "templates").glob("*.html"))
        target.write_text(target.read_text() + "\n<!-- drift -->\n")
        assert _fresh(tree) != before

    def test_moving_a_file_changes_the_revision(self, tree):
        """The path is hashed with the bytes, so a rename is a different
        build even when no byte of any file changed."""
        before = _fresh(tree)
        target = tree / "web" / "caching.py"
        target.rename(target.with_name("caching_moved.py"))
        assert _fresh(tree) != before

    def test_a_compiled_file_does_not_change_the_revision(self, tree):
        """__pycache__ appears on a machine the moment it runs, and would
        otherwise make a served copy differ from the tree it came from."""
        before = _fresh(tree)
        cache = tree / "web" / "__pycache__"
        cache.mkdir(exist_ok=True)
        (cache / "caching.cpython-313.pyc").write_bytes(b"\x00compiled")
        assert _fresh(tree) == before

    def test_an_unreadable_tree_reports_unknown_and_does_not_raise(
            self, tmp_path):
        """A health endpoint that 500s because it could not read its own
        source has turned a reporting problem into an outage."""
        assert revision.code_revision(tmp_path / "nothing-here") == "unknown"


class TestWhatItWalksIsWhatGitCarries:
    """The reproducibility guarantee, and the one most easily lost.

    The two deploy paths disagree about anything git does not carry.
    `--local` fast-forwards a working tree, so it gets tracked content and
    nothing else; `--remote` rsyncs, so it gets whatever is on disk. A
    file git IGNORES therefore exists on one origin and not the other by
    construction, and hashing it gives every machine its own permanent
    revision. `origins_agree.py` would then cry wolf on every run, and a
    check that always disagrees is a check somebody switches off.

    An untracked file that is NOT ignored is a different case and not a
    fault: it is work in progress on its way to a commit, and failing the
    suite for it would punish the ordinary act of adding a module.
    """

    def _git(self, *args: str) -> set[str]:
        out = subprocess.run(["git", *args, "--", *revision.SERVED],
                             capture_output=True, text=True, cwd=REPO)
        if out.returncode != 0:
            pytest.skip("not a git checkout")
        return set(out.stdout.split())

    def test_no_ignored_file_is_hashed(self):
        walked = {str(p.relative_to(REPO)) for p in revision.served_files()}
        ignored = self._git("ls-files", "--others", "--ignored",
                            "--exclude-standard")
        caught = sorted(walked & ignored)
        assert not caught, (
            "these are hashed into the code revision and git ignores them, "
            "so they reach the rsync deploy and not the git one, and the "
            f"two origins differ by definition: {caught}. Either add them "
            "to revision.SKIP_DIRS or stop generating them under "
            f"{'/, '.join(revision.SERVED)}/.")

    def test_no_tracked_file_is_skipped(self):
        walked = {str(p.relative_to(REPO)) for p in revision.served_files()}
        missed = sorted(self._git("ls-files", "--cached") - walked)
        assert not missed, (
            "git tracks these under the served directories and the "
            f"revision ignores them, so a change to one is invisible: "
            f"{missed}")
