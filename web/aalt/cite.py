"""A plea-roll citation, read the way people write them.

The citation this was built against is printed three ways in one article:
"KB 27/477, m. 58d", "KB 27/477, rot. 58d" and, once, "KB 27/577" (Chaucer
Review 57.4, 2022). So `m.`, `rot.` or nothing marks the membrane, a dorse is
`d`, `dorse` or `v`, a section word may precede it, the series may carry its
space or not, and a piece number is never guessed: anything left over is a
failure to read, not a hint.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# Section words as written in citations, to the label the reader shows.
SECTIONS = {"rex": "Rex", "fines": "Fines", "fine": "Fines", "atts": "Atts.",
            "att": "Atts.", "brevia": "Brevia", "recorda": "Recorda", "rcp": "RCP"}

_HEAD = re.compile(
    r"^\s*(?:(?:tna|pro|the\s+national\s+archives)[\s,:]+)?"
    r"(?P<letters>[a-z]{1,5})\s*(?P<num>\d{1,3})\s*[/\s]\s*"
    r"(?P<piece>\d{1,5}[a-z]?)(?!\d)", re.I)
_TAIL = re.compile(
    r"^[\s,;.]*"
    r"(?:(?P<section>rex|fines?|atts?|attornat\w*|brevia|recorda|rcp)\b\.?[\s,]*)?"
    r"(?:(?:mm?|rot|rotulus|membrane)\b\.?\s*)?"
    r"(?:(?P<m>\d{1,4})\s*(?P<d>dorse|d|v)?\b\.?)?"
    r"(?:\s*e(?:ntry)?\.?\s*(?P<e>\d{1,3}))?[\s.]*$", re.I)


@dataclass(frozen=True)
class Citation:
    series: str            # "KB27"
    piece: str             # "477", "885A"
    section: str | None    # None for the main (plea) run, else "Rex", ...
    membrane: int | None
    dorse: bool
    entry: int | None = None


def parse_citation(text: str) -> Citation | None:
    """The citation in `text`, or None when any part of it cannot be read."""
    if not text:
        return None
    head = _HEAD.match(text)
    if not head:
        return None
    tail = _TAIL.match(text[head.end():])
    if not tail:
        return None
    sec = tail["section"]
    if sec:
        key = sec.lower().rstrip(".")
        sec = SECTIONS.get(key) or ("Atts." if key.startswith("attornat") else None)
    m = int(tail["m"]) if tail["m"] else None
    if m is None and (tail["d"] or tail["e"]):
        return None
    return Citation(series=head["letters"].upper() + head["num"],
                    piece=head["piece"].upper(), section=sec, membrane=m,
                    dorse=bool(tail["d"]),
                    entry=int(tail["e"]) if tail["e"] else None)


def series_display(series: str) -> str:
    """"KB27" -> "KB 27", the way The National Archives prints it."""
    m = re.fullmatch(r"([A-Z]+)(\d+)", series)
    return f"{m[1]} {m[2]}" if m else series


def membrane_label(membrane: int, dorse: bool, section: str | None = None) -> str:
    sec = f"{section} " if section else ""
    return f"{sec}m. {membrane}{'d' if dorse else ''}"


def format_tna(c: Citation) -> str:
    """"KB 27/477, m. 58d"; "KB 27/477, Rex m. 20"; "KB 27/477"."""
    roll = f"{series_display(c.series)}/{c.piece}"
    if c.membrane is None:
        return roll
    return f"{roll}, {membrane_label(c.membrane, c.dorse, c.section)}"


def canonical(c: Citation) -> str:
    """The address the reader stores: "KB27/477 m.58d", "KB27/477 Rex m.20"."""
    roll = f"{c.series}/{c.piece}"
    if c.membrane is None:
        return roll
    sec = f" {c.section}" if c.section else ""
    entry = f" e{c.entry}" if c.entry else ""
    return f"{roll}{sec} m.{c.membrane}{'d' if c.dorse else ''}{entry}"
