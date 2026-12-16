"""Every /static/ URL a page prints carries a content hash.

`asset()` appends `?v=<sha256[:8]>`, which is what makes a stylesheet fix
visible the moment it ships: the bytes change, the URL changes, and no
cache anywhere can answer with the old copy.

Twenty-five references skipped it -- every maplibre, chart.js, cytoscape
and favicon tag was written by hand as a raw `/static/vendor/...`. Those
are served `max-age=60, stale-while-revalidate=604800`, so a shared cache
may keep handing out a stale copy for seven days while it refetches. For a
vendored library that is mostly harmless and occasionally not: a security
patch to maplibre would have reached readers a week late.

The second test is the one that would have caught a subtler version of the
same thing. `asset()` swallows OSError and returns the path unversioned
rather than raising, on the reasoning that a missing stylesheet is a bug
but not that function's bug. That is right, and it means a mistyped path
degrades to exactly the unhashed URL this file exists to forbid, silently.
"""
from __future__ import annotations

import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[1]
TEMPLATES = WEB / "templates"

RAW = re.compile(r'(?:src|href)="(/static/[^"?]*)"')
VIA_ASSET = re.compile(r"asset\(\s*['\"](/static/[^'\"]+)['\"]\s*\)")


def test_no_template_prints_an_unversioned_static_url():
    offenders = []
    for f in sorted(TEMPLATES.glob("*.html")):
        for url in RAW.findall(f.read_text()):
            offenders.append(f"{f.name}: {url}")
    assert not offenders, (
        "these are served without a content hash, so a change to the file"
        " cannot invalidate the cached copy:\n  " + "\n  ".join(offenders))


def test_every_asset_path_resolves_to_a_real_file():
    """A path asset() cannot read is returned unhashed, not raised. So a
    typo does not 404 loudly -- it quietly becomes the uncacheable-safely
    URL the test above forbids, and nothing says so."""
    missing = []
    for f in sorted(TEMPLATES.glob("*.html")):
        for url in VIA_ASSET.findall(f.read_text()):
            if not (WEB / url.lstrip("/")).is_file():
                missing.append(f"{f.name}: {url}")
    assert not missing, (
        "asset() is given paths that do not exist; each renders unversioned"
        " and silently:\n  " + "\n  ".join(missing))


def test_a_rendered_page_carries_hashed_asset_urls(client):
    """The artifact, not the helper: what a reader's browser is actually
    told to fetch."""
    html = client.get("/").text
    urls = RAW.findall(html)
    assert not urls, f"the home page prints unversioned static URLs: {urls}"
    assert re.search(r'/static/[^"]+\?v=[0-9a-f]{8}', html), \
        "the home page prints no versioned asset at all; is asset() wired up?"
