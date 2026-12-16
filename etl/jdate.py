"""Julian-calendar date arithmetic (pure stdlib, no datetime.date storage).

entry_date values are ISO strings in the JULIAN calendar, exactly as dated
in the sources. Julian leap years are every year divisible by 4 — including
centuries (1300-02-29 is a valid Julian date, which datetime.date rejects
for the Gregorian calendar; that's why we do our own arithmetic).
"""

from __future__ import annotations

DAYS_IN_MONTH = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


def is_julian_leap(year: int) -> bool:
    return year % 4 == 0


def days_in_month(year: int, month: int) -> int:
    if month == 2 and is_julian_leap(year):
        return 29
    return DAYS_IN_MONTH[month - 1]


def is_valid(year: int, month: int, day: int) -> bool:
    if not (1 <= month <= 12):
        return False
    if not (1 <= day <= days_in_month(year, month)):
        return False
    return True


def iso(year: int, month: int, day: int) -> str:
    return f"{year:04d}-{month:02d}-{day:02d}"


def parse_iso(s: str) -> tuple[int, int, int]:
    y, m, d = s.split("-")
    return int(y), int(m), int(d)


def jdn(year: int, month: int, day: int) -> int:
    """Julian Day Number for a Julian-calendar date (standard formula)."""
    a = (14 - month) // 12
    y = year + 4800 - a
    m = month + 12 * a - 3
    return day + (153 * m + 2) // 5 + 365 * y + y // 4 - 32083


def from_jdn(j: int) -> tuple[int, int, int]:
    """Inverse of jdn() (Julian calendar)."""
    c = j + 32082
    d = (4 * c + 3) // 1461
    e = c - (1461 * d) // 4
    m = (5 * e + 2) // 153
    day = e - (153 * m + 2) // 5 + 1
    month = m + 3 - 12 * (m // 10)
    year = d - 4800 + m // 10
    return year, month, day


def add_days(year: int, month: int, day: int, n: int) -> tuple[int, int, int]:
    return from_jdn(jdn(year, month, day) + n)


def diff_days(a: str, b: str) -> int:
    """ISO Julian string a minus b, in days."""
    return jdn(*parse_iso(a)) - jdn(*parse_iso(b))
