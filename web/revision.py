"""WHICH CODE IS THIS PROCESS RUNNING, in a form two machines can compare.

readingtherolls.com is served by a cloudflared tunnel with THREE connectors
registered: two on this laptop and one on the remote at 192.0.2.10.
Cloudflare picks a connector per request. There is no failover and no
leader, so if the two origins hold different code, a reader gets whichever
replica answers, and reloading the page can change the answer.
docs/HOSTING_SETUP.md section 6.1 warns about exactly that overlap.

`/healthz` was the documented way to confirm the two agree, and it could
not do it: it reported `entry_count` and `build_date`, which describe the
CORPUS. Both machines can carry the identical 5.3 GB corpus and run code a
month apart, and healthz would call that healthy. Measured on 22 September
2026: fourteen healthz samples were byte-identical while the thing that
actually proved the builds matched was a content hash in the HTML.

So this module answers the other half: a digest over the code the server
is running, cheap enough to put in the health check and stable enough that
two machines at the same commit produce the same string.

WHAT IS HASHED, and why the boundary sits here:

  web/ and etl/     everything a reader's page passes through: routes,
                    templates, the stylesheet, the vendored JS, the
                    geojson the maps draw. On 23 September 2026 this walk
                    returned 530 files and `git ls-files web etl` returned
                    the same 530, neither set holding one the other did
                    not, which is what makes the digest REPRODUCIBLE and
                    not merely unique. One untracked runtime artifact
                    under web/ would give every machine its own permanent
                    revision and the check would be noise.

  not scripts/, docs/, db/, curation/
                    changing a deploy script does not change what a
                    reader gets, and a revision that moves when nothing
                    served moved would make `--check-origins` cry wolf.

  not data/         the corpus, which healthz already reports, and which
                    is deliberately excluded from every rsync in
                    scripts/deploy.sh.

WHY CONTENT AND NOT SOMETHING CHEAPER:

  not `git rev-parse HEAD`
                    scripts/deploy.sh rsyncs with `--exclude .git`, so
                    /srv/rolls is not a repository. A marker that only
                    works on the machine that happens to be a git checkout
                    cannot compare the two origins, which is the only
                    thing it is for.

  not mtime or size
                    rsync -a preserves mtimes but `git checkout` rewrites
                    them, so two machines at the same commit would report
                    different revisions on nothing but a branch switch.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

# The directories whose contents a reader's page passes through, relative
# to the repository root.
SERVED = ("web", "etl")

# Names never present in a shipped tree, or present and not code. These
# match scripts/deploy.sh's EXCLUDES, which is the list that decides what
# actually arrives on the remote: a directory excluded there but hashed
# here would make the two machines differ by definition.
SKIP_DIRS = frozenset({
    "__pycache__", ".pytest_cache", ".git", ".claude", ".venv",
    "data", "work", "node_modules",
})
SKIP_SUFFIXES = (".pyc", ".pyo")

LENGTH = 12         # 48 bits: enough that a collision is not the explanation

_CACHE: dict[str, str] = {}


def _root() -> Path:
    return Path(__file__).resolve().parent.parent


def served_files(root: Path | None = None) -> list[Path]:
    """Every file under SERVED, sorted, in the order the digest reads them.

    Sorted because os.walk's order is the filesystem's, and two machines
    with the same files in a different directory order must not disagree.
    """
    base = _root() if root is None else Path(root)
    found: list[Path] = []
    for top in SERVED:
        start = base / top
        if not start.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(start):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
            here = Path(dirpath)
            for name in filenames:
                if name.startswith(".") or name.endswith(SKIP_SUFFIXES):
                    continue
                found.append(here / name)
    return sorted(found)


def code_revision(root: Path | None = None) -> str:
    """A short digest of the code this process serves, or "unknown".

    Memoised on the root: it is a pure function of files that do not
    change under a running server, and the health check must not pay for
    it on every request. Measured 272 ms cold over 13.2 MB, which is why
    web.app warms it during startup rather than leaving it to the first
    caller: /healthz is a liveness check and a liveness check that takes a
    quarter of a second the first time is a liveness check that flaps.

    Never raises. A health endpoint that 500s because it could not read
    its own source has turned a reporting problem into an outage, so an
    unreadable tree is reported as "unknown" and the caller decides.
    """
    base = str(_root() if root is None else Path(root))
    if base in _CACHE:
        return _CACHE[base]
    digest = hashlib.sha256()
    try:
        files = served_files(base)
        if not files:
            raise OSError(f"no served files under {base}")
        for path in files:
            # The path goes in too, so moving a file changes the revision
            # even when no byte of it did.
            digest.update(str(path.relative_to(base)).encode("utf-8"))
            digest.update(b"\0")
            digest.update(path.read_bytes())
        value = digest.hexdigest()[:LENGTH]
    except OSError:
        value = "unknown"
    _CACHE[base] = value
    return value
