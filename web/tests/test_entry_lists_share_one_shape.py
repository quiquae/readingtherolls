"""One inline entry line everywhere.

"whenever you list entries anywhere i want it to always have the same
formatting" (owner, 2026-08-16). The compact register -- date as the link,
Undated capitalised, muted tail -- lives in macros.entry_line; a template
that hand-rolls one drifts (this corpus had 'Undated' and 'undated' three
templates apart). Full result rows (.result-h) are the other register and
carry their own classes.
"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HAND_ROLLED = re.compile(
    r"""href="/entry/\{\{[^"]*"[^>]*>\{\{[^}]*entry_date[^}]*\}\}</a>""")


def test_no_template_hand_rolls_an_entry_date_link():
    offenders = []
    for p in (REPO / "web" / "templates").glob("*.html"):
        if p.name == "_macros.html":
            continue
        for i, line in enumerate(p.read_text().splitlines(), 1):
            if HAND_ROLLED.search(line) and "result-h" not in line:
                offenders.append(f"{p.name}:{i}")
    assert not offenders, offenders


def test_undated_is_said_one_way():
    """The word is Undated, capitalised, everywhere a list says it."""
    offenders = []
    for p in (REPO / "web" / "templates").glob("*.html"):
        for i, line in enumerate(p.read_text().splitlines(), 1):
            if "or 'undated'" in line:
                offenders.append(f"{p.name}:{i}")
    assert not offenders, offenders
