"""House style guard: no en-dashes and no em-dashes, anywhere the reader or a
future editor will meet one.

The site sets ranges as "1327 to 1377" and breaks a sentence with a comma, a
colon or a full stop. The two Unicode dashes are banned outright because they
kept reappearing one template at a time: a date-range macro here, a page title
there, until three pages said "1216-1509" three different ways. A byte-level
ban is the only version of this rule that a reviewer can check.

Scope is this layer only, and the whole of it: what the templates and static
files serve, plus the Python that builds it (comments included, since a comment
is where the habit comes back from). Third-party bundles under static/vendor/
are somebody else's text and are left alone.

Needing to MATCH a dash a user typed is a different thing, and legal: write it
as an escape, ``[-\\u2013]``, the way etl/aalt/discover.py and web/freeform.py
already do. The escape survives this test and the regex still accepts the
character.

When a test here fails the fix is in the file it names, never in this test.
"""
from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

# spelled as escapes so this file does not trip its own guard
EN_DASH = "\u2013"
EM_DASH = "\u2014"


def _offenders(*roots: str) -> list[str]:
    """Every line carrying either dash, as `path:line: text`."""
    out: list[str] = []
    for root in roots:
        base = REPO / root
        paths = sorted(base.rglob("*")) if base.is_dir() else sorted(
            REPO.glob(root))
        for p in paths:
            if not p.is_file() or "vendor" in p.parts or "__pycache__" in p.parts:
                continue
            try:
                text = p.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue                      # images and other binaries
            for i, line in enumerate(text.splitlines(), 1):
                if EN_DASH in line or EM_DASH in line:
                    rel = p.relative_to(REPO)
                    out.append(f"{rel}:{i}: {line.strip()[:90]}")
    return out


def test_no_dashes_in_what_the_site_serves():
    """Templates and static assets: the reader must never see one."""
    bad = _offenders("web/templates", "web/static")
    assert not bad, ('en/em dash in served output, a range reads "1327 to 1377"'
                     " and a break is a comma or a colon:\n" + "\n".join(bad))


def test_no_dashes_in_the_python_that_builds_it():
    """Page titles, flash messages and the comments around them."""
    bad = _offenders("web/*.py", "web/tests")
    assert not bad, ("en/em dash in the web layer; to MATCH one a user typed,"
                     " escape it as [-\\u2013]:\n" + "\n".join(bad))
