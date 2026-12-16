"""What AALT's markers say: the coloured squares in the photographs and the
inserted number cards.

The camera operators laid a blue paper square on every 10th membrane and a red
one on every 50th, and later inserted whole-frame cards (blue "20", "40"...,
red "50", "100" and red section cards: "Atts.", "RCP", "Fines", "Rex"). On the
37x50 thumbnails a colour test found every square on three rolls (1302, 1422,
1512; 26 squares) with no false hit: real squares measured 35 px or more,
noise 6 px, so the threshold is 20. Card files are reused across rolls (the
red "50" is the same 12,423 bytes in CP40/647, CP40/1000 and KB27/467), so a
card is read by its fingerprint; `cards.csv` holds the 23 files read so far.
"""
from __future__ import annotations

import colorsys
import csv
import functools
import hashlib
import io
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

CARDS = Path(__file__).with_name("cards.csv")
SQUARE_PX = 20
CARD_SHARE = 0.35          # a card is mostly flat blue or red

# Section labels as cards print them, to one spelling each.
_SECTION = {"rex": "Rex", "fines": "Fines", "atts.": "Atts.", "atts": "Atts.",
            "rcp": "RCP"}


def _counts(jpeg: bytes) -> tuple[int, int, int]:
    """(blue px, red px, all px) of strongly coloured pixels."""
    im = Image.open(io.BytesIO(jpeg)).convert("RGB")
    if im.width * im.height > 40_000:
        im.thumbnail((200, 200))
    blue = red = 0
    raw = im.tobytes()
    px = range(0, len(raw), 3)
    for i in px:
        h, s, v = colorsys.rgb_to_hsv(raw[i] / 255, raw[i + 1] / 255, raw[i + 2] / 255)
        if s > 0.45 and v > 0.25:
            deg = h * 360
            if 200 <= deg <= 260:
                blue += 1
            elif deg >= 340 or deg <= 12:
                red += 1
    return blue, red, len(px)


def square_counts(jpeg: bytes) -> tuple[int, int]:
    blue, red, _ = _counts(jpeg)
    return blue, red


def square_colour(blue: int, red: int, threshold: int = SQUARE_PX) -> str | None:
    if max(blue, red) < threshold:
        return None
    return "blue" if blue >= red else "red"


def card_colour(jpeg: bytes) -> str | None:
    """"blue" or "red" when the image is a card (mostly one flat colour)."""
    blue, red, n = _counts(jpeg)
    if n and max(blue, red) / n >= CARD_SHARE:
        return "blue" if blue >= red else "red"
    return None


@dataclass(frozen=True)
class CardLabel:
    label: str
    colour: str
    number: int | None
    section: str | None

    @classmethod
    def of(cls, label: str, colour: str) -> CardLabel:
        if label.isdigit():
            return cls(label, colour, int(label), None)
        section = _SECTION.get(label.lower(), label)
        return cls(section, colour, None, section)


def card_fingerprint(data: bytes) -> tuple[int, str]:
    return len(data), hashlib.sha1(data).hexdigest()


@functools.lru_cache(maxsize=4)
def load_card_table(path: str | None = None) -> dict[tuple[int, str], CardLabel]:
    table = {}
    with open(path or CARDS, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r.get("status") == "rejected":
                continue
            table[(int(r["bytes"]), r["sha1"])] = CardLabel.of(r["label"], r["colour"])
    return table


def read_card(data: bytes, table: dict | None = None) -> CardLabel | None:
    """What a card says, if its file has been read before."""
    return (load_card_table() if table is None else table).get(card_fingerprint(data))
