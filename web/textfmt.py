"""Small text helpers shared by the pages and the Jinja filters: reign colours,
TNA class labels, sentence case, search-term highlighting and the folding of
typographic dashes into the house style. Moved out of web/app.py unchanged.
"""
from __future__ import annotations

import re

from markupsafe import escape, Markup

from etl.nameparts import LATIN_SURNAME_WORDS
from etl.textnorm import misreading_of


# ---------------------------------------------------------------------------
# how a family's spellings are named to the reader

_WELL_CASED = re.compile(r"^[A-Z][a-z']*(?:[ -][A-Za-z][a-z']*)*$")


def _spelling_key(form: str) -> str:
    """What makes two surface strings the SAME spelling.

    Two things in the corpus are not variant spellings of a name however
    much they differ as strings. A terminal apostrophe is the editors'
    suspension mark -- `Burton'` is Burton with the ending abbreviated, not
    a second way of writing it -- and a run of wrong case is scan damage:
    `PoLE` and `TALEBOT` are the OCR misreading a printed line, not forms
    anyone ever used. Both were being counted as distinct spellings, which
    is why family pages overstated how many ways their name is written.
    """
    return form.strip().rstrip("'").casefold()


def _is_latin(form: str) -> bool:
    """Does this print the name in Latin where the corpus has English?

    The lexicon is the one `etl.indexnames._latinises` already uses for
    headwords, so the two obey a single rule and a word added there changes
    both. Only the leading word is tested, as there: `Bello Campo` is the
    Latin of Beauchamp, and `Campo` alone is not a name the editors file.
    """
    return (form or "").strip().split(" ")[0].lower() in LATIN_SURNAME_WORDS


def spelling_exemplars(counts, limit: int = 3, head: str = ""):
    """Name a family in three words, and say honestly how many are left.

    `counts` maps a surface spelling to how many people are written that
    way. Returns `(shown, others)` -- the spellings to print, and the count
    for "and N other forms".

    Ordering is still biggest first, which is what stopped /family/sutn
    opening on "Ciotton, Foulesutton, Foulsutton". Two things sit in front
    of it. Damaged and suspended surfaces are folded into the spelling they
    belong to, so the count is of spellings rather than of strings; and
    where the corpus holds a name in both Latin and English the English one
    is named first, which is the owner's standing instruction and what
    `_latinises` already does for headwords. The Latin is not dropped -- it
    stays in the list and in the count -- it simply does not lead a page
    whose reader is looking for Beauchamp.
    """
    groups: dict[str, dict] = {}
    for form, n in (counts or {}).items():
        form = (form or "").strip()
        if not form:
            continue
        g = groups.setdefault(_spelling_key(form), {"n": 0, "forms": []})
        g["n"] += n
        g["forms"].append((form, n))

    picked = []
    for key, g in groups.items():
        # within one spelling, print the surface that is not damaged: well
        # cased first, then the commonest, then stably by the string itself
        best = sorted(g["forms"],
                      key=lambda fn: (not _WELL_CASED.match(fn[0]),
                                      -fn[1], fn[0]))[0][0]
        picked.append((best, g["n"]))

    # A FORM THAT MERELY FAILS THE LATIN LEXICON IS NOT THE ENGLISH ONE.
    # `Insala` is not in LATIN_SURNAME_WORDS because it is `Insula` with a
    # letter misread, and reading it as the vernacular put a scan error at
    # the head of the page ahead of the name itself. So a form only counts
    # as a real alternative if it is not a misreading of some Latin form
    # already present -- `misreading_of` being the shared test this project
    # uses everywhere for "one thing, scanned twice".
    latin = [f for f, _ in picked if _is_latin(f)]
    has_english = any(
        not _is_latin(f)
        and not any(misreading_of(f.lower(), l.lower(),
                                  2 if len(l) >= 8 else 1) for l in latin)
        for f, _ in picked)

    # THE PAGE'S OWN NAME COMES FIRST. Biggest-first was put here because
    # /family/sutn opened on "Ciotton, Foulesutton, Foulsutton", not one of
    # them Sutton; folding the surfaces moved the counts about and broke it
    # again from the other side, so that /family/lacy opened "Lascy,
    # Lincoln, Lacy" and /family/marshl led with Mareschal. Neither
    # ordering rule protects the head on its own, so the head is pinned
    # rather than left to win on count.
    hkey = _spelling_key(head) if head else None
    picked.sort(key=lambda fn: (_spelling_key(fn[0]) != hkey,
                                has_english and _is_latin(fn[0]),
                                -fn[1], fn[0]))
    shown = [f for f, _ in picked[:limit]]
    return shown, max(0, len(picked) - len(shown))


# The National Archives record series for each chancery roll, so an entry can
# point a reader to the manuscript class behind the printed calendar.
_TNA_CLASSES = (("patent", "C 66"), ("close", "C 54"), ("fine", "C 60"),
                ("charter", "C 53"), ("liberate", "C 62"))


def _tna_class(roll_name: str | None) -> str | None:
    n = (roll_name or "").lower()
    for word, cls in _TNA_CLASSES:
        if word in n:
            return cls
    return None


def sentence_case(s: str) -> str:
    """Capitalise the first letter and leave the rest alone: an office is
    "Sheriff of Norfolk and Suffolk", never "Sheriff Of Norfolk And Suffolk"."""
    s = (s or "").strip()
    return s[:1].upper() + s[1:] if s else s


def _highlight(text: str, terms: list[str]) -> Markup:
    """Escape text and wrap whole-word matches of any term in <mark>."""
    esc = str(escape(text or ""))
    if not terms:
        return Markup(esc)
    pattern = "|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True))
    try:
        rx = re.compile(r"\b(" + pattern + r")\b", re.IGNORECASE)
    except re.error:
        return Markup(esc)
    return Markup(rx.sub(r"<mark>\1</mark>", esc))


_YEAR_RANGE_RE = re.compile("(?<=[\\d?])\\s*[\u2013\u2014]\\s*(?=[\\d?])")


_ANY_DASH_RE = re.compile("\\s*[\u2013\u2014]\\s*")


def plain_dashes(text):
    """House style for a string the site did not write.

    Curated notes, register lines and split evidence arrive from CSV and from
    OCR of printed pages, both full of en and em dashes. A range reads
    "1327 to 1377" here and a break is a comma, so the same rule is applied on
    the way out. Entry TEXT is never passed through this: it is the calendar,
    shown verbatim.
    """
    if not text:
        return text
    return _ANY_DASH_RE.sub(", ", _YEAR_RANGE_RE.sub(" to ", str(text)))


def volume_title(title, code: str = "") -> str:
    """A printed volume's title as the chrome writes it.

    ONE PLACE, because eight had the rule and six forgot it. Every one of the
    183 titles in `volumes.title` carries an en dash -- "Patent Rolls, Henry V
    (1413\u20131416)" -- and dim_volume.html filtered it for the h1 and the
    breadcrumb while the <title>, the description, the Open Graph and Twitter
    cards, two JSON-LD records and the citation a reader copies all took it
    raw. So the ban that web/tests/test_no_dashes.py enforces byte by byte
    across the templates was broken seven times on one page, by data the guard
    cannot see: it scans source files, and a title is a row.
    """
    return plain_dashes(title or code or "")


_MONTHS = ("January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December")


def long_date(iso) -> str:
    """An ISO date as the chrome writes it (DESIGN-RULES R-89): 14 May 1268.
    A year alone, a year and month, or anything unparseable comes back as it
    was, so a partial date is never dressed as a full one.

    TAKES ANYTHING A TEMPLATE MIGHT HAND IT. /family/<key> keeps its years as
    INTS, and `(iso or "").strip()` raised AttributeError on the first one the
    moment macros.daterange started calling this. A formatter that only
    accepts the type its first caller happened to pass is a trap for the
    second."""
    s = str(iso if iso is not None else "").strip()
    parts = s.split("-")
    try:
        if len(parts) == 3 and parts[2]:
            return f"{int(parts[2])} {_MONTHS[int(parts[1]) - 1]} {int(parts[0])}"
        if len(parts) >= 2 and parts[1]:
            return f"{_MONTHS[int(parts[1]) - 1]} {int(parts[0])}"
    except (ValueError, IndexError):
        pass
    return s


_ISO_IN_TEXT = re.compile(r"\b(1[0-5]\d\d)-(\d{2})-(\d{2})\b")


def long_dates(text) -> str:
    """Every ISO date inside a SENTENCE, written as the chrome writes them.

    R-89 says the chrome prints "14 May 1268" and ISO belongs in attributes.
    Some sentences a reader sees are built in the ETL and stored, because
    they explain a reading and the explanation belongs with the reading:

        Recites the act this entry cites as "6 February 1 Henry IV",
        enrolled 1400-02-06.
        Printed as "See above, p. 405". Resolved to the volume of this
        series covering 1400-02-06.

    The corpus is right to keep the ISO -- it is the machine-readable form
    and etl/pagecites.py and etl/entrylinks.py are not the view. So the
    formatting happens here, at the last moment, through `long_date`, which
    leaves a partial date alone. A year on its own is untouched: "covering
    1400" is already how a reader would say it.
    """
    return _ISO_IN_TEXT.sub(lambda m: long_date(m.group(0)), str(text or ""))


# "4 of them were knight" is not a sentence. A title pluralises on its HEAD
# noun, not its tail: `earl of march` -> `earls of march`, `justice` ->
# `justices`, `knight` -> `knights`.
_PLURAL_IRREG = {"clergy": "clergy", "gentry": "gentry"}


def plural_title(title: str) -> str:
    """Pluralise the head noun of a title, leaving its qualifier alone.

    The head noun is also lowercased and the qualifier is not, because "Earl
    of March" mid-sentence wants to read "earls of March": lowercasing the
    whole string gave "earls of march", and leaving the whole string alone
    gave "12 were Knights".
    """
    t = (title or "").strip()
    if not t:
        return t
    head, sep, rest = t.partition(" of ")
    if not sep:
        head, sep, rest = t.partition(" in ")
    head = head.lower()
    low = head
    if low in _PLURAL_IRREG:
        head = _PLURAL_IRREG[low]
    elif low.endswith(("s", "x", "z", "ch", "sh")):
        head += "es"
    elif low.endswith("y") and len(low) > 1 and low[-2] not in "aeiou":
        head = head[:-1] + "ies"
    else:
        head += "s"
    return head + sep + rest


# ---------------------------------------------------------------------------
# a date the parser refused is not a date

# Longest each month can be. February is given 29 rather than 28: the rolls
# run 1199 to 1509 and a leap year in that span is a real date, and this
# refuses only what no calendar can hold.
_MONTH_LENGTH = {"jan": 31, "feb": 29, "mar": 31, "apr": 30, "may": 31,
                 "jun": 30, "jul": 31, "aug": 31, "sep": 30, "oct": 31,
                 "nov": 30, "dec": 31}

_RESOLVED = re.compile(r"^\d{3,4}(?:-\d{2}(?:-\d{2})?)?$")

_MONTH_NAME = re.compile(
    r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)", re.I)

_DAY_IN_PRINTED_DATE = re.compile(
    r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s*(\d{1,2})\b",
    re.I)


def printed_date(text):
    """The roll's own date words, or nothing if they cannot be a date.

    When the date parser refuses a string, `entries.entry_date` is null and
    the lists fall back to printing `raw_date_text` -- which is right, since
    the roll's own words are worth more than a blank. What is not right is
    printing them in the slot every other row fills with a resolved date:
    /year/1305 offered "Aug. 38", "Sept. 31", "May 33" and "Nov. 38" as
    links, and a reader has no way to tell those from the real dates beside
    them. There is no 38th of August in any calendar; the number is a
    misread page.

    So a printed date whose day cannot exist returns None, and the caller
    falls through to the year it already knows. Anything that could be a
    date is passed through untouched -- this refuses, it does not repair.
    """
    s = (text or "").strip()
    if not s:
        return None
    # A REGNAL HEADING IS NOT A DATE EITHER, and there are more of those than
    # of impossible days. /year/1305 printed about a hundred consecutive links
    # all reading "Anno 34° Edw. 1." -- identical, Latin, and telling a reader
    # on a page titled 1305 only the year they already have. They are the
    # printed volume's own section headings caught in `raw_date_text`:
    # "ESCAET' DE ANNO PRIMO EDWARDI TERCIJ." 2,220 times, "Efcaet' de anno
    # quadragefae primo Edw, IIT.", and 482 literal "n.d.". Measured over the
    # served corpus, 21,062 of the 32,998 fragments printed in a date slot
    # name no month at all, against 11,936 that do.
    #
    # So the test is whether the words name a MONTH. "Oct. 29" does and is
    # worth printing; "Anno 31° Edw. i. 4" does not and is worth nothing the
    # page is not already saying. This still refuses rather than repairs.
    # A RESOLVED DATE PASSES STRAIGHT THROUGH. Callers hand this either the
    # roll's words or `entries.entry_date`, and an ISO date has no month NAME
    # -- refusing it here worked only because every caller happened to fall
    # back to entry_date immediately afterwards, which is a fragile reason for
    # a real date to survive. A bare year is passed for the same reason:
    # /year hands its own year in as the last resort.
    if _RESOLVED.match(s):
        return s
    if not _MONTH_NAME.search(s):
        return None
    for month, day in _DAY_IN_PRINTED_DATE.findall(s):
        if not 1 <= int(day) <= _MONTH_LENGTH[month[:3].lower()]:
            return None
    return s
