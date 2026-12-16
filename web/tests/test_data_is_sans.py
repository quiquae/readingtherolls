"""Counts, captions, legends and years render in the sans, whatever the
base stylesheet says above.

The July-era base sets several data elements in the display serif; when it
was restored wholesale the old serif-guard had been retired and the
regression shipped unseen. This test holds the final word: for each listed
selector, the LAST font-family declaration in the file must be the sans.
"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SELECTORS = (".count-num", ".movement-year", ".chart-empty")


def _last_family(css: str, selector: str) -> str:
    last = ""
    for m in re.finditer(r"([^{}]+)\{([^}]*)\}", css):
        if selector in m.group(1):
            fm = re.search(r"font-family:\s*([^;]+)", m.group(2))
            if fm:
                last = fm.group(1).strip()
    return last


def test_each_data_selector_ends_on_the_sans():
    css = (REPO / "web" / "static" / "css" / "site.css").read_text()
    wrong = {}
    for sel in SELECTORS:
        fam = _last_family(css, sel)
        if "serif" in fam and "sans" not in fam:
            wrong[sel] = fam
    assert not wrong, wrong
