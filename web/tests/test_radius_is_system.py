"""One radius system (DESIGN-RULES R-96): var(--radius), 2px, on inputs,
buttons and badges; 50% for true circles (dots); 0 for everything else.

Crisp and bookish, never bubbly: the Literal reference forbids pills and
any intermediate value. A stray 3px here and 12px there is how a corner
system dissolves; the census below fails the build on anything outside
the set.
"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ALLOWED = {"0", "var(--radius)", "50%"}


def test_every_border_radius_is_in_the_system():
    css = (REPO / "web" / "static" / "css" / "site.css").read_text()
    found = set(re.findall(r"border-radius:\s*([^;]+);", css))
    stray = {v.strip() for v in found} - ALLOWED
    assert not stray, sorted(stray)
