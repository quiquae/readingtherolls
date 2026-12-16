"""Static configuration: monarchs, reign bounds, roll types, dir-name mapping."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Monarch:
    short_code: str
    name: str
    reign_start: str  # ISO (Julian calendar, as contemporaries dated)
    reign_end: str
    # accession anniversary (month, day) — regnal years run from this date
    accession_md: tuple[int, int]


MONARCHS: dict[str, Monarch] = {
    "hen3": Monarch("hen3", "Henry III", "1216-10-28", "1272-11-16", (10, 28)),
    "edw1": Monarch("edw1", "Edward I", "1272-11-20", "1307-07-07", (11, 20)),
    "edw2": Monarch("edw2", "Edward II", "1307-07-08", "1327-01-25", (7, 8)),
    "edw3": Monarch("edw3", "Edward III", "1327-01-25", "1377-06-21", (1, 25)),
}

ROLL_TYPES = {
    "patent": "Patent Rolls",
    "close": "Close Rolls",
    # Further chancery/exchequer enrolment series published as printed Calendars, added
    # as the OCR corpus widens beyond Patent + Close (task #19, roll-type tagging).
    "fine": "Fine Rolls",
    "charter": "Charter Rolls",
    "liberate": "Liberate Rolls",
    "ipm": "Inquisitions Post Mortem",
    "inq-misc": "Inquisitions Miscellaneous",
    "papal": "Papal Registers",
    "ancient-deeds": "Ancient Deeds",
    "feudal-aids": "Feudal Aids",
    "rotuli": "Rotuli (Record Commission)",
    "chancery": "Chancery Rolls (various)",
}

# Top-level source dirs -> roll type code
ROLL_DIRS = {
    "cal-pat-rolls": "patent",
    "cal-close-rolls": "close",
}

# Long-form directory names: 'calendar-of-patent-rolls-edward-ii_vol3'
_LONG_DIR_RE = re.compile(
    r"^calendar-of-(?P<series>patent|close)-rolls-(?P<king>[a-z]+(?:-[ivx]+)?)_vol(?P<vol>\d+)$"
)
# Short form: 'edw1_vol1', 'hen3_vol15'
_SHORT_DIR_RE = re.compile(r"^(?P<king>[a-z]+\d)_vol(?P<vol>\d+)$")

_KING_NAME_TO_CODE = {
    "henry-iii": "hen3",
    "edward-i": "edw1",
    "edward-ii": "edw2",
    "edward-iii": "edw3",
}


def parse_volume_dirname(dirname: str) -> tuple[str, int] | None:
    """Map a volume directory name to (monarch_code, volume_number).

    Handles both 'edw1_vol1' and 'calendar-of-patent-rolls-edward-ii_vol3'.
    Returns None if the name is not a volume directory.
    """
    m = _SHORT_DIR_RE.match(dirname)
    if m:
        code = m.group("king")
        if code in MONARCHS:
            return code, int(m.group("vol"))
        return None
    m = _LONG_DIR_RE.match(dirname)
    if m:
        code = _KING_NAME_TO_CODE.get(m.group("king"))
        if code:
            return code, int(m.group("vol"))
    return None


# Example proxy host that canonical URLs are rewritten from (placeholder).
PROXY_HOST = "proxy.example.org"
CANONICAL_HOST = "reference.example.org"


# ---------------------------------------------------------------------------
# THE volume-title rule. Every stored volume title is built here and nowhere
# else — "<Series>, <King>, vol. <n> (<y0>–<y1>)", omitting parts unknown,
# years always computed from the volume's own entries. volume_ord() is the one
# sort key (series declaration order, then reign, then volume number), so
# every list of rolls on the site is ordered the same obvious way.

def volume_title(series: str, king: str | None, vol_no: int | None,
                 y0: int | None, y1: int | None,
                 crown: bool = True) -> str:
    """The volume's name. A series the crown did not issue takes no king: the
    Papal Registers are not acts of Henry III, they merely overlap him."""
    t = series
    if king and crown:
        t += f", {king}"
    if vol_no:
        t += f", vol. {vol_no}"
    if y0 and y1:
        t += f" ({y0}–{y1})" if y1 != y0 else f" ({y0})"
    return t


_SERIES_ORDER = {code: i for i, code in enumerate(ROLL_TYPES)}


def volume_ord(roll_code: str, reign_start_year: int | None,
               vol_no: int | None) -> int:
    """Integer sort key: series order, then accession year, then volume no."""
    return (_SERIES_ORDER.get(roll_code, 99) * 10_000_000
            + (reign_start_year or 9999) * 1_000
            + min(vol_no or 999, 999))
