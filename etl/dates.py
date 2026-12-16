"""Feast-day resolution and date parsing helpers (Julian calendar).

The fixed-feast table is carried over from scripts/ref/ref/processing/dates.py.
The Easter computus there was GREGORIAN, which is wrong for Julian-era
England; here we use the JULIAN computus (Meeus), which yields a
Julian-calendar date directly.
"""

from __future__ import annotations

import re

from . import jdate

# Fixed feast days (month, day) -> carried over from scripts/ref, keys lowercase.
FEAST_DAYS: dict[str, tuple[int, int]] = {
    "circumcision": (1, 1),
    "epiphany": (1, 6),
    "hilary": (1, 13),
    "conversion of st. paul": (1, 25),
    "purification": (2, 2),
    "candlemas": (2, 2),
    "st. valentine": (2, 14),
    "st. matthias": (2, 24),
    "annunciation": (3, 25),
    "lady day": (3, 25),
    "st. george": (4, 23),
    "st. mark": (4, 25),
    "invention of the cross": (5, 3),
    "st. john before the latin gate": (5, 6),
    "st. dunstan": (5, 19),
    "st. barnabas": (6, 11),
    "nativity of st. john the baptist": (6, 24),
    "midsummer": (6, 24),
    "st. john the baptist": (6, 24),
    "translation of st. thomas": (7, 7),
    "st. margaret": (7, 20),
    "st. james": (7, 25),
    "st. peter ad vincula": (8, 1),
    "lammas": (8, 1),
    "st. laurence": (8, 10),
    "assumption": (8, 15),
    "st. bartholomew": (8, 24),
    "decollation of st. john the baptist": (8, 29),
    "nativity of the virgin": (9, 8),
    "exaltation of the cross": (9, 14),
    "holy cross": (9, 14),
    "st. matthew": (9, 21),
    "st. michael": (9, 29),
    "michaelmas": (9, 29),
    "st. denis": (10, 9),
    "translation of st. edward": (10, 13),
    "st. luke": (10, 18),
    "st. simon and st. jude": (10, 28),
    "all saints": (11, 1),
    "all souls": (11, 2),
    "st. martin": (11, 11),
    "martinmas": (11, 11),
    "st. edmund": (11, 20),
    "st. andrew": (11, 30),
    "st. nicholas": (12, 6),
    "conception of the virgin": (12, 8),
    "st. lucy": (12, 13),
    "st. thomas the apostle": (12, 21),
    "christmas": (12, 25),
    "nativity": (12, 25),
    "st. stephen": (12, 26),
    "st. john the evangelist": (12, 27),
    "holy innocents": (12, 28),
    "st. thomas of canterbury": (12, 29),
    "st. sylvester": (12, 31),
    # --- additional fixed feasts common in chancery dating ---
    "deposition of st. edward": (1, 5),
    "st. wulfstan": (1, 19),
    "st. agnes": (1, 21),
    "st. vincent": (1, 22),
    "st. chad": (3, 2),
    "st. gregory": (3, 12),
    "st. edward king and martyr": (3, 18),
    "st. cuthbert": (3, 20),
    "st. benedict": (3, 21),
    "st. ambrose": (4, 4),
    "st. philip and st. james": (5, 1),
    "sts. philip and james": (5, 1),
    "st. augustine of canterbury": (5, 26),
    "st. alban": (6, 22),
    "st. peter and st. paul": (6, 29),
    "sts. peter and paul": (6, 29),
    "peter and paul": (6, 29),
    "commemoration of st. paul": (6, 30),
    "translation of st. martin": (7, 4),
    "translation of st. benedict": (7, 11),
    "st. swithun": (7, 15),
    "st. mary magdalene": (7, 22),
    "mary magdalene": (7, 22),
    "st. anne": (7, 26),
    "st. oswald": (8, 5),
    "st. giles": (9, 1),
    "st. faith": (10, 6),
    "st. leonard": (11, 6),
    "st. hugh": (11, 17),
    "st. cecilia": (11, 22),
    "st. clement": (11, 23),
    "st. katherine": (11, 25),
    "st. catherine": (11, 25),
}

# Display labels for the feast_day column.
FEAST_LABELS: dict[str, str] = {
    k: k.title().replace("St.", "St.").replace("Of", "of").replace("The", "the")
    for k in FEAST_DAYS
}
# Fix title() artifacts conservatively.
for _k in list(FEAST_LABELS):
    lbl = _k.title()
    lbl = re.sub(r"\bSt\.", "St.", lbl)
    lbl = re.sub(r"\bOf\b", "of", lbl)
    lbl = re.sub(r"\bThe\b", "the", lbl)
    lbl = re.sub(r"\bAnd\b", "and", lbl)
    lbl = re.sub(r"\bBefore\b", "before", lbl)
    lbl = re.sub(r"\bAd\b", "ad", lbl)
    FEAST_LABELS[_k] = lbl

# Reverse lookup: (month, day) -> label of the principal feast on that day.
# When two feasts share a day (e.g. candlemas/purification), prefer the
# common English name (first wins by explicit priority list below).
_PRIORITY = [
    "christmas", "candlemas", "lady day", "michaelmas", "martinmas", "lammas",
    "midsummer", "epiphany", "all saints", "all souls", "st. valentine",
    "st. george", "st. andrew", "st. nicholas", "holy innocents",
]
FIXED_FEAST_BY_MD: dict[tuple[int, int], str] = {}
for _name in list(FEAST_DAYS):
    md = FEAST_DAYS[_name]
    if md not in FIXED_FEAST_BY_MD:
        FIXED_FEAST_BY_MD[md] = _name
for _name in _PRIORITY:
    FIXED_FEAST_BY_MD[FEAST_DAYS[_name]] = _name


def julian_easter(year: int) -> tuple[int, int, int]:
    """Julian (Orthodox/medieval Western) Easter, per Meeus' Julian algorithm.

    Result is a Julian-calendar date (year, month, day).
    E.g. Easter 1300 = 10 April (Julian).
    """
    a = year % 4
    b = year % 7
    c = year % 19
    d = (19 * c + 15) % 30
    e = (2 * a + 4 * b - d + 34) % 7
    month = (d + e + 114) // 31
    day = ((d + e + 114) % 31) + 1
    return year, month, day


# Easter-relative moveable feasts: name -> offset in days from Easter Sunday.
MOVEABLE_OFFSETS: dict[str, int] = {
    "easter": 0,
    "easter day": 0,
    "easter sunday": 0,
    "good friday": -2,
    "palm sunday": -7,
    "ash wednesday": -46,
    "shrove tuesday": -47,
    "quinquagesima": -49,
    "sexagesima": -56,
    "septuagesima": -63,
    "ascension": 39,
    "ascension day": 39,
    "whitsun": 49,
    "whit sunday": 49,
    "pentecost": 49,
    "trinity": 56,
    "trinity sunday": 56,
    "corpus christi": 60,
}


def moveable_feast(name: str, year: int) -> tuple[int, int, int] | None:
    """Date of an Easter-relative feast in a given year (Julian calendar)."""
    key = name.lower().strip()
    # longest-match so 'easter sunday' beats 'easter'
    best = None
    for fname, offset in MOVEABLE_OFFSETS.items():
        if fname in key and (best is None or len(fname) > len(best[0])):
            best = (fname, offset)
    if best is None:
        return None
    ey, em, ed = julian_easter(year)
    return jdate.add_days(ey, em, ed, best[1])


def feast_in_text(raw: str) -> str | None:
    """Return the feast key if the raw date text references a feast."""
    low = raw.lower()
    best = None
    for name in FEAST_DAYS:
        if name in low and (best is None or len(name) > len(best)):
            best = name
    if best:
        return best
    for name in MOVEABLE_OFFSETS:
        if name in low and (best is None or len(name) > len(best)):
            best = name
    return best


# Date modifiers in chancery dating: a feast reference is often offset by a
# fixed number of days. "the morrow of St Martin" = St Martin's day + 1, etc.
# Order longest-first so "octave" isn't shadowed by a shorter match.
MODIFIER_OFFSETS: list[tuple[str, int]] = [
    ("quinzaine", 15), ("quindene", 15), ("fifteenth day", 15),
    ("three weeks", 21),
    ("octave", 8), ("utas", 8), ("eighth day", 8),
    ("morrow", 1), ("day after", 1), ("morn", 1),
    ("eve", -1), ("vigil", -1), ("day before", -1),
]


def modifier_offset(raw: str) -> int:
    """Days to add for a 'morrow/octave/eve/quinzaine of <feast>' phrase."""
    low = raw.lower()
    for word, off in MODIFIER_OFFSETS:
        if word in low:
            return off
    return 0


def resolve_feast(raw: str, year: int) -> tuple[int, int, int, str] | None:
    """Resolve a feast reference in raw text to (y, m, d, feast_key)."""
    key = feast_in_text(raw)
    if key is None:
        return None
    if key in FEAST_DAYS:
        m, d = FEAST_DAYS[key]
        y = year
    else:
        got = moveable_feast(key, year)
        if not got:
            return None
        y, m, d = got
    off = modifier_offset(raw)
    if off:
        y, m, d = jdate.add_days(y, m, d, off)
    return y, m, d, key


def fixed_feast_label_for(month: int, day: int) -> str | None:
    key = FIXED_FEAST_BY_MD.get((month, day))
    return FEAST_LABELS[key] if key else None


def feast_label(key: str) -> str:
    if key in FEAST_LABELS:
        return FEAST_LABELS[key]
    return key.title()


# Month-name parsing (carried over, plus common typos seen in the corpus).
MONTHS: dict[str, int] = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2, "febr": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sept": 9, "sep": 9,
    "october": 10, "oct": 10, "ocotber": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}


# Regex alternation over every month form above, longest first ("june" must win
# over "jun"). The one vocabulary for month recognition — the OCR margin/date
# recognizers compile it with re.I. Keeping it beside MONTHS means a typo form
# added there ("ocotber") is immediately recognizable everywhere.
MONTH_ALT: str = "|".join(sorted(MONTHS, key=len, reverse=True))


def month_number(token: str) -> int | None:
    return MONTHS.get(token.lower().rstrip("."))


def year_of(v, lo: int | None = None, hi: int | None = None) -> int | None:
    """Leading 3-4 digit year of any date-ish value ("1327-01-25", 1327,
    "13270125"), optionally bounds-checked. The one year parser — four modules
    used to carry incompatible copies, one of which read "-0850-01-01" as -85."""
    m = re.match(r"(\d{3,4})", str(v or "").lstrip("-+ "))
    if not m:
        return None
    y = int(m.group(1))
    if (lo is not None and y < lo) or (hi is not None and y > hi):
        return None
    return y
