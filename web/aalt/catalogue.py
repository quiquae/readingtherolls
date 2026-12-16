"""Every roll AALT's reign tables link, with the term and year its row gives.

AALT has no index of rolls: a roll is reached through one of 32 reign pages
whose rows are calendar years and whose cells list a series' rolls with no
term names. On 2026-11-03 those pages linked 8,771 roll folders (CP40 2,258,
KB27 2,047). KB27/477 is second in the 1380 row's "476, 477, 478, 479" and is
Easter 1380 (the Chaucer Review cites it as "Easter term 3 Richard II"), which
is what fixes the slot order Hilary, Easter, Trinity, Michaelmas.

    python -m web.aalt.catalogue --from DIR   # rebuild catalogue.csv from saved reign pages
"""
from __future__ import annotations

import argparse
import csv
import functools
import html as htmllib
import re
from dataclasses import dataclass
from pathlib import Path

BASE = "http://aalt.law.uh.edu/"
CATALOGUE = Path(__file__).with_name("catalogue.csv")
TERMS = ("Hilary", "Easter", "Trinity", "Michaelmas")

_HREF = re.compile(r'href\s*=\s*"([^"]+)"', re.I)
_ROLL = re.compile(r"^(?:https?://aalt\.law\.uh\.edu)?/?(?:[^\"?#]*/)?"
                   r"(?P<series>[A-Z]+[0-9]*(?:\([0-9]\))?)no(?P<piece>[0-9A-Za-z_\-]+)/?$")


@dataclass(frozen=True)
class RollRow:
    series: str
    piece: str
    url: str
    reign_page: str
    year: int | None
    term: str | None
    also: tuple[str, ...] = ()    # other AALT folders a reign page gives for the same piece


def _text(fragment: str) -> str:
    return htmllib.unescape(re.sub(r"<[^>]+>", " ", fragment))


def _absolute(href: str) -> str:
    href = href.strip()
    if not href.lower().startswith("http"):
        href = BASE + href.lstrip("/")
    return href.rstrip("/")


def _slots(cell: str) -> list[str]:
    """Split a cell's HTML on the commas that separate terms: not inside a tag
    and not inside the square brackets AALT uses to group two rolls."""
    out, cur, depth, in_tag = [], [], 0, False
    for ch in cell:
        if ch == "<":
            in_tag = True
        elif ch == ">":
            in_tag = False
        elif not in_tag and ch == "[":
            depth += 1
        elif not in_tag and ch == "]":
            depth = max(0, depth - 1)
        if ch == "," and not in_tag and depth == 0:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return out


def _rolls_in(fragment: str) -> list[tuple[str, str, str]]:
    found = []
    for href in _HREF.findall(fragment):
        m = _ROLL.match(href.strip())
        if m:
            found.append((m["series"], m["piece"], _absolute(href)))
    return found


def parse_reign_page(page_html: str, page: str) -> list[RollRow]:
    """The rolls one reign page links, in page order, first mention kept."""
    rows: dict[tuple[str, str], RollRow] = {}
    for tr in re.split(r"<tr[^>]*>", page_html, flags=re.I)[1:]:
        cells = re.split(r"<td[^>]*>", tr, flags=re.I)[1:]
        if not cells:
            continue
        ym = re.search(r"\b(1[1-9]\d\d)\b", _text(cells[0]))
        year = int(ym[1]) if ym else None
        for cell in cells:
            rolls = _rolls_in(cell)
            if not rolls:
                continue
            series = rolls[0][0]
            prefix = re.search(re.escape(series) + r"\s*/", cell)
            terms: dict[str, str] = {}
            if prefix and all(r[0] == series for r in rolls):
                slots = _slots(cell[prefix.end():])
                if len(slots) == 4:
                    for i, slot in enumerate(slots):
                        for _, piece, _ in _rolls_in(slot):
                            terms[piece] = TERMS[i]
            for s, piece, url in rolls:
                _keep(rows, RollRow(s, piece, url, page, year, terms.get(piece)))
    return list(rows.values())


def _keep(rows: dict, new: RollRow) -> None:
    """First mention wins; a different folder for the same piece is kept in
    `also` (CP40/466 is linked as AALT4/E3/CP40no466 by Edward III's page and
    as AALT6/R2/CP40no466, a microfilm copy, by Richard II's)."""
    key = (new.series, new.piece)
    old = rows.get(key)
    if old is None:
        rows[key] = new
        return
    urls = [u for u in (new.url, *new.also) if u != old.url and u not in old.also]
    if urls or (old.term is None and new.term):
        rows[key] = RollRow(old.series, old.piece, old.url, old.reign_page,
                            old.year or new.year, old.term or new.term,
                            old.also + tuple(urls))


@functools.lru_cache(maxsize=4)
def load_catalogue(path: str | None = None) -> dict[tuple[str, str], RollRow]:
    """(series, piece) -> RollRow, from the shipped snapshot."""
    out = {}
    with open(path or CATALOGUE, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            out[(r["series"], r["piece"])] = RollRow(
                r["series"], r["piece"], r["url"], r["reign_page"],
                int(r["year"]) if r["year"] else None, r["term"] or None,
                tuple((r.get("also") or "").split()))
    return out


def write_catalogue(rows: list[RollRow], path: Path = CATALOGUE) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["series", "piece", "url", "reign_page", "year", "term", "also"])
        for r in sorted(rows, key=lambda r: (r.series, _piece_key(r.piece))):
            w.writerow([r.series, r.piece, r.url, r.reign_page, r.year or "",
                        r.term or "", " ".join(r.also)])


def _piece_key(piece: str) -> tuple:
    m = re.match(r"(\d+)(.*)", piece)
    return (int(m[1]), m[2]) if m else (10 ** 9, piece)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--from", dest="src", required=True,
                    help="directory of saved AALT reign pages (*.html*)")
    args = ap.parse_args(argv)
    rows: dict[tuple[str, str], RollRow] = {}
    files = sorted(p for p in Path(args.src).iterdir() if ".html" in p.name)
    for p in files:
        name = re.sub(r"^aalt\.law\.uh\.edu_|_[0-9a-f]{6}$", "", p.name)
        for r in parse_reign_page(p.read_text(encoding="latin-1"), name):
            _keep(rows, r)
    write_catalogue(list(rows.values()))
    termed = sum(1 for r in rows.values() if r.term)
    multi = sum(1 for r in rows.values() if r.also)
    print(f"{len(files)} pages read, {len(rows)} rolls, {termed} with a term, "
          f"{multi} with more than one AALT folder")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
