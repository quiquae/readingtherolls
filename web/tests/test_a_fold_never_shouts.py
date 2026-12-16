"""Nothing a disclosure reveals may be typographically louder than the text
that revealed it.

The owner, on the kin list, having counted: "the dropdown for entries has
their year names as too large. generally weird when the thing in the dropdown
has lareger/more space than the existing text. i've raised this like 20
times. please fix".

Twenty times means the fault survives being fixed, because it is fixed one
template at a time and nothing notices the next one. So this checks the
ARTIFACT rather than any one rule: it reads the class-to-size map out of
site.css, walks the rendered page, and fails on any element inside a
disclosure body whose type is set larger than the summary that opened it.

A purely syntactic check on the stylesheet would have missed this bug
entirely. `.roster-when` is not written under a disclosure -- it is a global
rule that happens to apply inside one, through the cascade -- and the only
place the two meet is the page.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from web.tests.conftest import build_test_db, TEST_SECRET

CSS = Path(__file__).resolve().parents[1] / "static" / "css" / "site.css"

# The scale, in order, READ OUT OF THE STYLESHEET rather than written here.
# A size is "louder" than another if it sits further up this ladder. It was a
# literal list of seven token names, three of which were retired at ea4669b
# when the scale was cut to five honest steps -- and a hard-coded ladder means
# a scale change fails this test for the wrong reason, or worse, passes while
# checking names nothing uses.
def _scale_from_css() -> list[str]:
    root = re.search(r":root\s*\{(.*?)\n\}",
                     re.sub(r"/\*.*?\*/", "", CSS.read_text(), flags=re.S), re.S)
    assert root, "no :root token block in site.css"
    steps = re.findall(r"(--fs-[\w-]+)\s*:\s*([\d.]+)rem", root.group(1))
    return [n for n, _ in sorted(steps, key=lambda kv: float(kv[1]))]


SCALE = _scale_from_css()
SUMMARY_TOKEN = "--fs-18"   # what a summary is set in; nothing revealed may exceed it

# Where a disclosure keeps its body. `summary` is the revealing text; every
# other child is revealed.
DISCLOSURE = re.compile(r"<details\b[^>]*>(.*?)</details>", re.S | re.I)
SUMMARY = re.compile(r"<summary\b[^>]*>.*?</summary>", re.S | re.I)


def _class_sizes() -> dict[str, str]:
    """class name -> the scale token it sets, from site.css.

    Only single-class rules are read. A compound selector cannot be resolved
    without a cascade engine, and a check that guesses is worse than one that
    reports what it saw.
    """
    css = re.sub(r"/\*.*?\*/", "", CSS.read_text(), flags=re.S)
    out: dict[str, str] = {}
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        m = (re.search(r"font-size\s*:\s*var\((--fs-\d+)\)", body)
             or re.search(r"\bfont\s*:[^;]*var\((--fs-\d+)\)", body))
        if not m:
            continue
        for part in sel.split(","):
            part = part.strip()
            if re.fullmatch(r"\.[A-Za-z0-9_-]+", part):
                out[part[1:]] = m.group(1)
    return out


def _loudest(fragment: str, sizes: dict[str, str]) -> list[tuple[str, str]]:
    """Every (class, token) inside this fragment that sets a size."""
    found = []
    for m in re.finditer(r'class="([^"]*)"', fragment):
        for cls in m.group(1).split():
            if cls in sizes:
                found.append((cls, sizes[cls]))
    return found


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db = tmp_path / "fold.db"
    build_test_db(db)
    monkeypatch.setenv("ROLLS_DB", str(db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


def _cap() -> set[str]:
    """The tokens the stylesheet caps inside a disclosure body.

    Read, not assumed. If someone deletes the cap this returns nothing and
    both checks below fail, which is the point: a guard that survives its own
    removal is not a guard.
    """
    css = re.sub(r"/\*.*?\*/", "", CSS.read_text(), flags=re.S)
    m = re.search(r"details\s*>\s*\*:not\(summary\)\s*\{([^}]*)\}", css)
    if not m:
        return set()
    return {t for t in re.findall(r"(--fs-\d+)\s*:\s*var\(" + SUMMARY_TOKEN + r"\)", m.group(1))}


def test_the_scale_is_readable_from_the_stylesheet():
    """The check must be able to see sizes at all, or it passes vacuously.

    This project has shipped a check that matched nothing and read as a pass.
    """
    sizes = _class_sizes()
    assert len(sizes) >= 20, f"only {len(sizes)} classes carry a scale token"
    assert set(sizes.values()) <= set(SCALE), sorted(set(sizes.values()))


def test_a_disclosure_caps_the_scale_it_contains():
    """The cap itself, in the cascade, where a future template gets it free."""
    capped = _cap()
    louder_than_sm = set(SCALE[SCALE.index(SUMMARY_TOKEN) + 1:])
    assert capped == louder_than_sm, (
        f"a disclosure body must cap every token above {SUMMARY_TOKEN}; "
        f"caps {sorted(capped)}, needs {sorted(louder_than_sm)}")


# Pages the fixture corpus actually renders a disclosure on. Kept as a list
# rather than a parametrize so one page losing its last fold cannot silently
# reduce this to a check of nothing: the total is asserted.
FOLD_PAGES = ["/", "/person/joan-sackville", "/help", "/about", "/coverage"]


def test_nothing_a_fold_reveals_is_louder_than_its_summary(client):
    sizes = _class_sizes()
    capped = _cap()
    n_folds = 0
    loud: list[str] = []
    for path in FOLD_PAGES:
        body = client.get(path)
        assert body.status_code == 200, path
        for m in DISCLOSURE.finditer(body.text):
            n_folds += 1
            inner = m.group(1)
            summary = SUMMARY.search(inner)
            s_tokens = _loudest(summary.group(0), sizes) if summary else []
            s_rank = max((SCALE.index(t) for _c, t in s_tokens),
                         default=SCALE.index(SUMMARY_TOKEN))
            for cls, tok in _loudest(SUMMARY.sub(" ", inner), sizes):
                # What the element ACTUALLY renders at: the cascade hands a
                # capped token the body scale, so the effective size is --t-sm.
                eff = SUMMARY_TOKEN if tok in capped else tok
                if SCALE.index(eff) > s_rank:
                    loud.append(f"{path}: .{cls} is {tok}, louder than the "
                                f"summary at {SCALE[s_rank]}")
    assert n_folds, f"no disclosure on any of {FOLD_PAGES}"
    assert not loud, "\n".join(sorted(set(loud)))
