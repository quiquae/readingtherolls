"""No emoji in the interface.

An emoji standing in for an icon is the loudest of the visual tells the owner
asked to be rid of: "trying to make it a bit more interesting looking and
avoid AI style markers visually". It is also the weakest kind of icon, since
it renders differently on every platform and reads as a picture of a die to a
screen reader that expected a link.

Built on the model of test_no_dashes.py, which enforces the same kind of rule
about the same kind of slip.
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
LOOK_IN = ("web/templates", "web/static/css", "web/static/js")
# The ranges an interface reaches for when it wants a PICTURE instead of a
# word: pictographs, transport, playing pieces, the miscellaneous symbols that
# carry the gear and map and page glyphs, and the variation selector that
# paints an otherwise textual character as an emoji.
EMOJI = re.compile(
    "[\U0001F300-\U0001FAFF\U0001F000-\U0001F0FF"
    "\U00002600-\U000026FF\U0000FE0F]")
# Typographic marks are not pictures. A tick beside "verified" and a cross on
# a remove control are ordinary printer's sorts, they render as text in the
# page's own face, and a screen reader says "check mark" rather than naming a
# cartoon. Banning them would be a rule about the character table rather than
# about how the page reads.
TYPOGRAPHIC = set("\u2713\u2714\u2715\u2716\u2717\u2718\u00d7\u2020\u2021"
                  "\u00b6\u00a7\u2192\u2190\u2191\u2193\u25b8\u25be\u2691")


def _offenders():
    out = []
    for sub in LOOK_IN:
        base = ROOT / sub
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if not path.is_file() or "vendor" in path.parts:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            for n, line in enumerate(text.splitlines(), 1):
                for m in EMOJI.finditer(line):
                    if m.group(0) in TYPOGRAPHIC:
                        continue
                    out.append(f"{path.relative_to(ROOT)}:{n}: {m.group(0)!r}"
                               f"  {line.strip()[:70]}")
    return out


def test_the_interface_uses_words_not_pictures():
    found = _offenders()
    assert not found, ("emoji in the interface:\n  " + "\n  ".join(found)
                       + "\n\nUse the word, or a CSS mark on the element.")
