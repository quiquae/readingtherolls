"""A roll's frames, in AALT's order, side by side.

A roll folder holds `a...fronts/` and `b...dorses/` (CP40/647: 446 and 435
frames), or one flat folder with fronts and dorses mixed (the 76 microfilm
rolls CP40/466-541), or several folders named by membrane range
(`bCP40no355mm1dto100d`). Each folder pages its thumbnails 200 at a time with
a Forward arrow; a first walk that followed every `index*.htm` link went in a
circle and read one page 41 times, so this follows the next page number only.
Inserted card frames are the names that break the photo pattern
(`IMG_0040a`, `IMG_0100_1`); what a card says is `markers`' business.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from urllib.parse import urljoin

_PAIR = re.compile(r'<a\s+href="([^"]+?)\.htm"\s*>\s*<img\s+src="([^"]+)"', re.I)
_NEXT = re.compile(r'href="(index(\d*)\.htm)"', re.I)
_SIDE = re.compile(r'<a\s+href="([^"/]+)/index\.htm"', re.I)
_RANGE = re.compile(r"mm(\d+)(d?)to(\d+|end)(d?)", re.I)
_PHOTO = re.compile(r"(?:IMG_\d{4}|\d{1,4}_\d{4})", re.I)
MAX_PAGES = 60


@dataclass(frozen=True)
class Frame:
    name: str        # "IMG_0299"
    image: str       # "IMG_0299.JPG"
    thumb: str       # "thumbnail_IMG_0299.JPG"
    folder: str      # absolute folder URL, ending "/"
    kind: str        # "photo" or "card"


@dataclass
class Side:
    key: str                     # "f" fronts, "d" dorses, "x" mixed or flat
    frames: list[Frame] = field(default_factory=list)
    # (first frame of a membrane-range folder, the membrane its name gives)
    ranges: list[tuple[str, int]] = field(default_factory=list)


@dataclass
class RollIndex:
    series: str
    piece: str
    url: str
    sides: list[Side]
    complete: bool

    def side(self, key: str) -> Side | None:
        return next((s for s in self.sides if s.key == key), None)

    def frame(self, key: str, name: str) -> Frame | None:
        s = self.side(key)
        return next((f for f in s.frames if f.name == name), None) if s else None

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, text: str) -> RollIndex:
        d = json.loads(text)
        sides = [Side(s["key"], [Frame(**f) for f in s["frames"]],
                      [tuple(r) for r in s["ranges"]]) for s in d["sides"]]
        return cls(d["series"], d["piece"], d["url"], sides, d["complete"])


def side_key(folder: str) -> tuple[str, int | None]:
    """"bKB27no477dorses" -> ("d", None); "cCP40no355mm101dto200d" -> ("d", 101)."""
    m = _RANGE.search(folder)
    if m:
        return ("d" if (m[2] or m[4]) else "f"), int(m[1])
    low = folder.lower()
    if "dorse" in low:
        return "d", None
    if "front" in low:
        return "f", None
    return "x", None


def parse_side_links(page_html: str, roll_url: str) -> list[str]:
    """The side folders a roll page links, as absolute URLs, in name order."""
    base = roll_url.rstrip("/") + "/"
    names = sorted(dict.fromkeys(_SIDE.findall(page_html)))
    return [urljoin(base, n + "/") for n in names]


def parse_index_page(page_html: str, folder: str = "") -> tuple[list[Frame], list[tuple[str, int]]]:
    """The frames one index page lists, and its index links as (href, page no)."""
    frames, seen = [], set()
    for href, thumb in _PAIR.findall(page_html):
        if href.lower().startswith("index") or href in seen:
            continue
        seen.add(href)
        image = thumb[len("thumbnail_"):] if thumb.lower().startswith("thumbnail_") else thumb
        kind = "photo" if _PHOTO.fullmatch(href) else "card"
        frames.append(Frame(href, image, thumb, folder, kind))
    pages = [(h, int(n) if n else 1) for h, n in _NEXT.findall(page_html)]
    return frames, pages


def _walk_folder(fetcher, folder: str, first_html: str | None = None) -> tuple[list[Frame], bool]:
    frames: list[Frame] = []
    names: set[str] = set()
    page_no, url, html = 1, urljoin(folder, "index.htm"), first_html
    for _ in range(MAX_PAGES):
        if html is None:
            html = fetcher.text(url)
            if html is None:
                return frames, False
        got, links = parse_index_page(html, folder)
        for f in got:
            if f.name not in names:
                names.add(f.name)
                frames.append(f)
        later = sorted((n, h) for h, n in links if n > page_no)
        if not later:
            return frames, True
        page_no, href = later[0]
        url, html = urljoin(folder, href), None
    return frames, False


def walk_roll(fetcher, series: str, piece: str, url: str) -> RollIndex:
    """Every frame of a roll, side by side. `complete` is False if any page
    could not be read, and such an index must not be kept as the roll."""
    base = url.rstrip("/") + "/"
    top = fetcher.text(base)
    if top is None:
        return RollIndex(series, piece, url, [], False)
    folders = parse_side_links(top, base)
    if not folders:
        frames, ok = _walk_folder(fetcher, base, first_html=top)
        return RollIndex(series, piece, url, [Side("x", frames)], ok and bool(frames))
    sides: dict[str, Side] = {}
    complete = True
    for folder in folders:
        key, start = side_key(folder.rstrip("/").rsplit("/", 1)[-1])
        frames, ok = _walk_folder(fetcher, folder)
        complete = complete and ok
        side = sides.setdefault(key, Side(key))
        if start is not None and frames:
            first_photo = next((f.name for f in frames if f.kind == "photo"), None)
            if first_photo:
                side.ranges.append((first_photo, start))
        side.frames.extend(frames)
    order = {"f": 0, "d": 1, "x": 2}
    return RollIndex(series, piece, url, sorted(sides.values(), key=lambda s: order[s.key]),
                     complete and any(s.frames for s in sides.values()))
