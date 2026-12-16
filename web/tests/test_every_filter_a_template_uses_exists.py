"""A filter used in a template but never registered is a 500, not a warning.

On 2026-09-24 four templates were given `| fold_pf(...)` and the filter was
registered in `web.app`. The launchd server on 8010 had been running since
before that commit: Jinja loads TEMPLATES from disk on every render and
FILTERS from the process that started, so the moment the templates were
saved the origin began returning 500 for /person, /place, /search and every
other page that uses them -- before any deploy, with no test failing and no
edit to the running code. It was found by curling the page.

The mismatch is always visible without running the site: the names a
template asks for are in the files, and the names the app provides are in
the environment. This compares the two.
"""
from __future__ import annotations

import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEMPLATES = os.path.join(ROOT, "web", "templates")

# `| name` or `| name(...)`, and the `is name` tests, skipping Jinja's own.
_FILTER = re.compile(r"\|\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*(?:\(|\}|\s|\|)")

# Everything Jinja ships with, which the environment holds without anyone
# registering it here.
_BUILTIN = set("""
abs attr batch capitalize center count d default dictsort e escape filesizeformat
first float forceescape format groupby indent int items join last length list lower
map max min pprint random reject rejectattr replace reverse round safe select
selectattr slice sort string striptags sum title tojson trim truncate unique upper
urlencode urlize wordcount wordwrap xmlattr
""".split())


def _names_used() -> dict[str, set[str]]:
    used: dict[str, set[str]] = {}
    for dirpath, _dirs, files in os.walk(TEMPLATES):
        for fn in files:
            if not fn.endswith(".html"):
                continue
            path = os.path.join(dirpath, fn)
            with open(path, encoding="utf8") as fh:
                body = fh.read()
            # only inside {{ }} and {% %}; a literal "|" in prose is not a filter
            for chunk in re.findall(r"\{\{(.*?)\}\}|\{%(.*?)%\}", body, re.S):
                for part in chunk:
                    for name in _FILTER.findall(part or ""):
                        if name not in _BUILTIN:
                            used.setdefault(name, set()).add(
                                os.path.relpath(path, ROOT))
    return used


def test_every_filter_a_template_asks_for_is_registered(client):
    """`client` builds the app the same way the server does, so its Jinja
    environment holds exactly the filters a running worker would have."""
    env = client.app.state.templates.env if hasattr(
        client.app.state, "templates") else None
    if env is None:
        from web.app import create_app
        app = create_app()
        env = getattr(app.state, "templates", None)
        env = env.env if env is not None else None
    if env is None:
        pytest.skip("cannot reach the Jinja environment from the test app")

    missing = {name: sorted(where) for name, where in _names_used().items()
               if name not in env.filters and name not in env.tests
               and name not in env.globals}
    assert not missing, (
        "these templates use a filter the app never registers, which is a 500 "
        "on every page that renders them:\n"
        + "\n".join(f"  {n}  in {', '.join(w)}" for n, w in missing.items()))


def test_the_check_can_see_the_filters_it_is_checking():
    """A scanner that matches nothing reports a pass. This file has been
    written once before in this project in a form that did."""
    used = _names_used()
    assert len(used) >= 5, f"only found {sorted(used)}; the scanner has stopped matching"
    assert "fold_pf" in used, "fold_pf is used by four templates and was not seen"
