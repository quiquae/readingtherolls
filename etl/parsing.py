"""Core parser: REF .txt files -> entry records.

File format: line 1 = page title, line 2 = REF URL,
remainder = content. Content contains:

  - MEMBRANE markers, sometimes split across lines ("MEMBRANE\n36\nd\n.")
  - standalone year lines ("1307.") and "[m. 16.]" inline membrane refs
  - entry headers in several styles:
      multi-line:  "Nov. 30.\nKing's Cliffe.\n<text...>"
                   "Nov. 29.\nNew Temple,\nLondon.\n<text...>"
      one-line:    "Oct. 29. Wycombe."
      glued year:  "1247.Oct. 28. Westminster."
      date absent: "1258. [date omitted.] Westminster."
  - Latin-only volumes (early Henry III) with no calendar headers at all;
    those files become a single entry with date_confidence='uncertain'.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from . import jdate
from .config import MONARCHS
from .dates import month_number
from .urls import deproxy, extract_url, is_ref_url

MONTH_TOKEN = (
    r"(?:Jan(?:uary)?|Feb(?:r|ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun[e]?|Jul[y]?|"
    r"Aug(?:ust)?|Sep(?:t|tember)?|Oct(?:ober)?|Ocotber|Nov(?:ember)?|Dec(?:ember)?)"
)

# "1247.Oct. 28." / "Oct. 28." / "Oct 28" — date portion of a header.
_DATE_PART = (
    r"(?:(?P<year>1[0-4]\d{2})\.?\s*)?"
    rf"(?P<mon>{MONTH_TOKEN})\.?\s?(?P<day>\d{{1,2}})\.?"
)
_RE_DATE_ONLY = re.compile(rf"^{_DATE_PART}$")
_RE_ONE_LINE = re.compile(rf"^{_DATE_PART}\s+(?P<place>[A-Z\[(][^\n]{{0,46}}?[.,]\]?)\s*$")
_RE_DATE_OMITTED = re.compile(
    r"^(?:(?P<year>1[0-4]\d{2})\.?\s*)?\[\s*date\s+omitted\.?\s*\]\s*(?P<place>[A-Z\[][^\n]{0,46}?\.)?\s*$",
    re.IGNORECASE,
)
_RE_UNDATED = re.compile(
    r"^(?:(?P<year>1[0-4]\d{2})\.?\s*)?Undated\.?\s*(?P<place>[A-Z\[][^\n]{0,46}?\.)?\s*$"
)

# Standalone year context line, optional inline membrane "[m. 16.]" / "[m. 16d.]"
_RE_YEAR_LINE = re.compile(
    r"^(?P<year>1[0-4]\d{2})\.?\s*(?:\[\s*m\.?\s*(?P<mnum>\d+)\s*(?P<md>d)?\.?\s*\])?\s*$"
)
_RE_INLINE_MEM = re.compile(r"\[\s*m\.?\s*(?P<mnum>\d+)\s*(?P<md>d)?\.?\s*\]")

# Month-year heading, e.g. "February 1354", "Close Rolls, June 1243"
_RE_MONTH_HEADING = re.compile(
    rf"^(?:Close Rolls,?\s+|Patent Rolls,?\s+)?(?P<mon>{MONTH_TOKEN})\s+(?P<year>1[0-4]\d{{2}})\.?$"
)

# Membranes heading, e.g. "1310, membranes 23, 22, 21" / "1307-8, membranes ..."
_RE_MEMBRANES_HEADING = re.compile(
    r"^(?P<y1>1[0-4]\d{2})(?:-(?P<y2>\d{1,4}))?,?\s+membranes?\b", re.IGNORECASE
)

# Membrane marker start (case-insensitive 'membrane'/'membranes')
_RE_MEMBRANE_LINE = re.compile(
    r"^\[?(?:MEMBRANES?|Membranes?)\b\s*(?P<rest>.*)$"
)
_RE_MEM_NUM = re.compile(r"^(?P<num>\d+)\s*(?P<d>d)?\s*[).\]]*\s*(?:[-—–]?\s*cont(?:inued)?\.?)?$", re.IGNORECASE)

# Regnal year heading, e.g. "1 EDWARD I.", "32 HENRY III.", "11 EDWARD II—PART 1."
_RE_REGNAL = re.compile(
    r"\b(?P<ry>\d{1,2})\s+(?P<king>HENRY|EDWARD)\s+(?P<num>III|II|I)\b"
)

_PLACE_LOWER_OK = {
    "upon", "on", "the", "of", "by", "next", "under", "in", "le", "la", "de",
    "at", "and", "super", "juxta", "near",
}


@dataclass
class RawEntry:
    raw_date_text: str | None
    raw_location_text: str | None
    year: int | None
    year_source: str | None  # 'text','heading','regnal','filename','rollover',None
    month: int | None
    day: int | None
    membrane: str | None
    regnal_year: int | None
    lines: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(self.lines).strip()


@dataclass
class FileResult:
    source_file: str          # path relative to source root
    title: str
    proxy_url: str | None
    ref_url: str | None
    entries: list[RawEntry] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def looks_like_place(line: str) -> bool:
    """Heuristic: is this short line a place header ('Westminster.',
    '[Bazas.]')?"""
    s = line.strip()
    if s.startswith("[") or s.endswith("]"):
        s = s.strip("[]").strip()
    if not (2 <= len(s) <= 45):
        return False
    if not s[0].isupper():
        return False
    if s.rstrip(".,") == "":
        return False
    # must end with . or , (continuation)
    if s[-1] not in ".,":
        return False
    core = s.rstrip(".,")
    # reject obvious non-places
    if _RE_MEMBRANE_LINE.match(s):
        return False
    if re.match(rf"^{MONTH_TOKEN}[. ]", s):
        return False
    if _RE_YEAR_LINE.match(s):
        return False
    if re.search(r"\d{3,}", core):
        return False
    words = core.replace(",", " ").split()
    if len(words) > 5:
        return False
    for w in words:
        wl = w.strip("().[]'’")
        if not wl:
            continue
        if wl[0].islower() and wl.lower() not in _PLACE_LOWER_OK:
            return False
    # 'To', 'The like' etc. start body text, not places
    if core.lower() in {"to", "the like", "vacated", "memorandum", "schedule"}:
        return False
    return True


def _clean_place(place: str) -> str:
    p = place.strip()
    p = p.strip("[]")
    p = p.rstrip(".,")
    p = p.strip("[]")
    p = re.sub(r"\s+", " ", p)
    return p.strip()


# inline membrane marker, tolerant of the calendar's spacing ("[m. 21 d .]",
# "[m.16d.]", "[m. 7 .]"); looser than _RE_INLINE_MEM, which requires the dot to
# hug the digit/d.
_RE_MEM_SPLIT = re.compile(r"\[\s*m\.?\s*(?P<mnum>\d+)\s*(?P<md>d)?\s*\.?\s*\]")


def _split_on_membranes(text: str) -> list[tuple[str | None, str]]:
    """Split a Latin memoranda blob on inline membrane markers ("[m. 21 d.]").

    Returns [(membrane_or_None, chunk_text), ...]: each chunk is the text that
    follows a marker (the marker itself is lifted into the membrane field). Text
    before the first marker is a leading chunk with membrane None. Used only for
    unstructured Latin files that carry no English "date, place" headers, so the
    page's several membranes' writs become separate entries instead of one blob.
    """
    out: list[tuple[str | None, str]] = []
    last = 0
    last_memb: str | None = None
    for m in _RE_MEM_SPLIT.finditer(text):
        chunk = text[last:m.start()].strip()
        if chunk:
            out.append((last_memb, chunk))
        last_memb = "m. " + m.group("mnum") + ("d" if m.group("md") else "")
        last = m.end()
    tail = text[last:].strip()
    if tail:
        out.append((last_memb, tail))
    return out


def _try_membrane(lines: list[str], i: int) -> tuple[str | None, int] | None:
    """Try to parse a MEMBRANE marker starting at line i.

    Returns (membrane_string_or_None, next_index) or None if no marker.
    Handles split markers: 'MEMBRANE' / '36' / 'd' / '.'
    """
    m = _RE_MEMBRANE_LINE.match(lines[i].strip())
    if not m:
        return None
    rest = m.group("rest").strip()
    num: str | None = None
    dorse = False
    j = i + 1
    if rest:
        mm = re.match(r"^(\d+)\s*(d)?\b", rest)
        if mm:
            num = mm.group(1)
            dorse = bool(mm.group(2))
        else:
            # e.g. 'MEMBRANES 5 and 4' -> take first number if any
            mm = re.search(r"(\d+)\s*(d)?", rest)
            if mm:
                num = mm.group(1)
                dorse = bool(mm.group(2))
    else:
        # number (and optional 'd' and '.') on following lines
        steps = 0
        while j < len(lines) and steps < 4:
            nxt = lines[j].strip()
            if nxt == "":
                j += 1
                continue
            if num is None:
                mm = _RE_MEM_NUM.match(nxt)
                if mm:
                    num = mm.group("num")
                    dorse = dorse or bool(mm.group("d"))
                    j += 1
                    steps += 1
                    continue
                break
            if nxt in {"d", "d."}:
                dorse = True
                j += 1
                steps += 1
                continue
            if nxt == ".":
                j += 1
                steps += 1
                continue
            break
    if num is None:
        # A bare 'MEMBRANE' line with nothing parseable: consume just it.
        return (None, i + 1)
    membrane = f"m. {num}d" if dorse else f"m. {num}"
    return (membrane, max(j, i + 1))


def _try_header(lines: list[str], i: int):
    """Try to parse an entry header starting at line i.

    Returns (raw_date, year, month, day, place, next_index) or None.
    raw_date/place are raw strings; year may be None (glued years only).
    """
    line = lines[i].strip()

    m = _RE_ONE_LINE.match(line)
    if m and looks_like_place(m.group("place")):
        mon = month_number(m.group("mon"))
        if mon:
            raw_date = line[: m.start("place")].strip()
            return (raw_date, _gi(m, "year"), mon, int(m.group("day")),
                    _clean_place(m.group("place")), i + 1)

    for rex, has_day in ((_RE_DATE_OMITTED, False), (_RE_UNDATED, False)):
        m = rex.match(line)
        if m:
            place = m.group("place")
            if place is None:
                # place may be on the next line
                j, place2 = _take_place_lines(lines, i + 1)
                return (line, _gi(m, "year"), None, None, place2, j)
            if looks_like_place(place):
                raw_date = line[: m.start("place")].strip()
                return (raw_date, _gi(m, "year"), None, None, _clean_place(place), i + 1)
            return (line, _gi(m, "year"), None, None, None, i + 1)

    m = _RE_DATE_ONLY.match(line)
    if m:
        mon = month_number(m.group("mon"))
        if mon:
            j, place = _take_place_lines(lines, i + 1)
            return (line, _gi(m, "year"), mon, int(m.group("day")), place, j)
    return None


def _gi(m, name) -> int | None:
    v = m.group(name)
    return int(v) if v else None


def _take_place_lines(lines: list[str], i: int) -> tuple[int, str | None]:
    """Consume up to 3 short place lines after a date-only header line."""
    parts: list[str] = []
    j = i
    while j < len(lines) and len(parts) < 3:
        s = lines[j].strip()
        if s == "":
            if parts:
                break
            j += 1
            continue
        if not looks_like_place(s):
            break
        parts.append(s)
        j += 1
        if s.endswith("."):
            break
    if not parts:
        return i, None
    place = _clean_place(" ".join(p.rstrip(",") + ("," if p.endswith(",") else "") for p in parts))
    place = _clean_place(place.replace(" ,", ","))
    return j, place


_FNAME_RE = re.compile(r"^(?P<seq>\d{5})_(?P<rest>.*)\.txt$")
_FNAME_YEAR_RE = re.compile(r"\b(1[0-4]\d{2})(?:-(\d{1,4}))?\b")


def filename_meta(filename: str) -> tuple[str | None, list[int], int | None]:
    """Extract (seq, year_hints, month_hint) from a source filename."""
    m = _FNAME_RE.match(filename)
    seq = m.group("seq") if m else None
    rest = m.group("rest") if m else filename
    years: list[int] = []
    for ym in _FNAME_YEAR_RE.finditer(rest):
        y1 = int(ym.group(1))
        years.append(y1)
        if ym.group(2):
            suf = ym.group(2)
            if len(suf) == 4:
                y2 = int(suf)
            else:
                base = str(y1)[: 4 - len(suf)]
                y2 = int(base + suf)
            if y1 < y2 <= y1 + 5:
                years.extend(range(y1 + 1, y2 + 1))
    month_hint = None
    mm = re.search(rf"\b({MONTH_TOKEN})\b", rest)
    if mm:
        month_hint = month_number(mm.group(1))
    return seq, sorted(set(years)), month_hint


# King names as they appear in UPPERCASE running heads, with the OCR variants
# seen in the scans ("EDWAKD", "EDWABD"). The one alternation for regnal-head
# recognition — both OCR parsers build their _REGNAL_RE from it, so a king one
# recognizer knows cannot be invisible to the other.
REGNAL_KING_ALT = r"(?:EDWA[RKB]D|HENRY|RICHARD)"


def regnal_to_year(monarch_code: str, regnal: int, month: int | None,
                   day: int | None = None) -> int | None:
    """Historical year for (regnal year, month, day) given the accession.

    A regnal year runs from the accession ANNIVERSARY, not from a month
    boundary. Edward III acceded on 25 January, so his fourth year is
    25 January 1330 to 24 January 1331, and it contains TWO Januaries that
    belong to different calendar years: the 25th onward in 1330, the 1st to
    the 24th in 1331.

    THE DAY USED TO BE DISCARDED. This function unpacked `acc_m, _acc_d` and
    compared only the month, so every entry falling in the accession month
    BEFORE the accession day was thrown back a calendar year. Measured on the
    served corpus, 17,344 entries were dated one year too early -- 3.3% of all
    dated entries -- and the corpus proves it against itself, because those
    entries claim a date before the start of the regnal year they themselves
    record:

        Edward III 6,244 - Edward I 3,306 - Richard II 3,255
        Henry III  2,016 - Edward II 1,395 - Henry IV     625 - others 504

    The signature is visible on one page of the Patent Rolls, membrane 17,
    regnal year 4 Edward III:

        Dec. 30  -> 1330-12-30   correct
        Jan.  1  -> 1330-01-01   should be 1331
        Jan.  2  -> 1330-01-02   should be 1331

    And in the aggregate: of Edward III entries dated 1 to 24 January, 12.14%
    jump backwards from the entry before them; from the 25th onward, 1.11%;
    the February baseline is 0.37%. The break falls exactly on the accession
    anniversary.

    16,343 of the 17,344 were badged `inferred`, so they read as reasoned
    dates rather than guesses. This is the class of error that gets quoted in
    a footnote and outlives the site.

    WHEN THE DAY IS UNKNOWN the accession month is genuinely ambiguous, and
    this says so by returning None rather than picking. A caller with a month
    but no day inside the accession month does not know the year, and should
    record that instead of a plausible number."""
    mon = MONARCHS.get(monarch_code)
    if not mon or regnal < 1:
        return None
    start_year = int(mon.reign_start[:4]) + regnal - 1
    if month is None:
        return start_year
    acc_m, acc_d = mon.accession_md
    # Months strictly before the accession month belong to start_year + 1.
    if month < acc_m:
        return start_year + 1
    if month > acc_m:
        return start_year
    # The accession month itself is split by the anniversary.
    if day is None:
        return None
    return start_year if day >= acc_d else start_year + 1


def parse_file(
    path: str,
    rel_path: str,
    monarch_code: str,
    carry: tuple[int, int | None] | None = None,
) -> FileResult:
    """Parse one source file.

    carry: (year, last_month) context carried over from the previous file of
    the same volume, used only when the file itself provides no year evidence
    (no filename year, no headings, no in-text year lines). Carried years are
    marked year_source='carry' and yield date_confidence='inferred'.
    """
    with open(path, encoding="utf-8", errors="replace") as f:
        raw = f.read()
    all_lines = raw.split("\n")

    # locate the URL line among the first 5 lines
    url_idx = None
    for k in range(min(5, len(all_lines))):
        if is_ref_url(all_lines[k]):
            url_idx = k
            break
    title = all_lines[0].strip() if all_lines else ""
    proxy_url = None
    ref_url = None
    if url_idx is not None:
        proxy_url = extract_url(all_lines[url_idx])
        if proxy_url:
            ref_url = deproxy(proxy_url)
        content_lines = all_lines[url_idx + 1:]
        title = " ".join(s.strip() for s in all_lines[:url_idx] if s.strip())
    else:
        content_lines = all_lines[1:]

    result = FileResult(
        source_file=rel_path, title=title, proxy_url=proxy_url, ref_url=ref_url
    )
    if ref_url is None:
        result.problems.append("missing_url")

    fname = os.path.basename(rel_path)
    _seq, year_hints, month_hint = filename_meta(fname)
    tyears = [int(y.group(1)) for y in _FNAME_YEAR_RE.finditer(title)]
    for ty in tyears:
        if ty not in year_hints:
            year_hints.append(ty)
    year_hints.sort()

    # Guard against false year hints from squashed membrane lists in filenames
    # (e.g. "1224 membranes 11,10, 9" transcribed as "1224 membranes 1110 9"):
    # only years within the monarch's reign (±1) are credible hints.
    _mon = MONARCHS.get(monarch_code)
    if _mon and year_hints:
        _lo = int(_mon.reign_start[:4]) - 1
        _hi = int(_mon.reign_end[:4]) + 1
        year_hints = [y for y in year_hints if _lo <= y <= _hi]

    # context state
    ctx_year: int | None = year_hints[0] if year_hints else None
    ctx_year_source: str | None = "filename" if year_hints else None
    ctx_membrane: str | None = None
    ctx_regnal: int | None = None
    has_text_years = False
    carry_month: int | None = None
    if ctx_year is None and carry is not None:
        ctx_year, ctx_year_source = carry[0], "carry"
        carry_month = carry[1]

    mtitle = _RE_MONTH_HEADING.match(title)
    if mtitle:
        ctx_year = int(mtitle.group("year"))
        ctx_year_source = "filename"

    rm = _RE_REGNAL.search(title.upper())
    if rm:
        ctx_regnal = int(rm.group("ry"))

    entries: list[RawEntry] = []
    preamble: list[str] = []
    current: RawEntry | None = None
    last_month: int | None = carry_month

    lines = content_lines
    i = 0
    while i < len(lines):
        stripped = lines[i].strip()
        if stripped == "":
            if current is not None and current.lines and current.lines[-1] != "":
                current.lines.append("")
            i += 1
            continue

        # 1) membrane marker
        mem = _try_membrane(lines, i)
        if mem is not None:
            membrane, nxt = mem
            if membrane:
                ctx_membrane = membrane
            i = nxt
            continue

        # 2) standalone year line (optionally with inline [m. N])
        ym = _RE_YEAR_LINE.match(stripped)
        if ym:
            y = int(ym.group("year"))
            if _plausible_year(y, monarch_code):
                ctx_year = y
                ctx_year_source = "text"
                has_text_years = True
                if ym.group("mnum"):
                    ctx_membrane = "m. " + ym.group("mnum") + ("d" if ym.group("md") else "")
                i += 1
                continue

        # 2b) membranes heading ("1310, membranes 23, 22, ...")
        mh = _RE_MEMBRANES_HEADING.match(stripped)
        if mh:
            y1 = int(mh.group("y1"))
            if _plausible_year(y1, monarch_code) and ctx_year_source in (None, "filename"):
                ctx_year = y1
                # single explicit year in the heading -> explicit; a year
                # range ("1307-8") is ambiguous -> inferred seed only
                ctx_year_source = "heading" if not mh.group("y2") else "filename"
            i += 1
            continue

        # 3) month-year heading ("February 1354")
        hm = _RE_MONTH_HEADING.match(stripped)
        if hm:
            y = int(hm.group("year"))
            if _plausible_year(y, monarch_code):
                ctx_year = y
                ctx_year_source = "heading"
                last_month = None
                i += 1
                continue

        # 4) regnal heading
        if len(stripped) < 70:
            rm = _RE_REGNAL.search(stripped.upper())
            if rm and not any(ch.islower() for ch in stripped if ch.isalpha()):
                ctx_regnal = int(rm.group("ry"))
                i += 1
                continue

        # 5) entry header
        hdr = _try_header(lines, i)
        if hdr is not None:
            raw_date, glued_year, mon_n, day_n, place, nxt = hdr
            year: int | None
            ysrc: str | None
            if glued_year is not None and _plausible_year(glued_year, monarch_code):
                year, ysrc = glued_year, "text"
                ctx_year, ctx_year_source = glued_year, "text"
                has_text_years = True
            else:
                year, ysrc = ctx_year, ctx_year_source
                # regnal-derived year beats filename when no in-text years
                if ysrc in (None, "filename") and ctx_regnal and not has_text_years:
                    # `day_n` and not the month alone: a regnal year turns over
                    # on the accession anniversary, so the accession month
                    # holds two calendar years. Passing the month by itself is
                    # what dated 17,344 entries a year early. `regnal_to_year`
                    # answers None when the day is missing inside that month,
                    # and the year then stays whatever weaker evidence already
                    # supplied it (a filename, or nothing) rather than being
                    # upgraded to `regnal` on a coin toss.
                    ry = regnal_to_year(monarch_code, ctx_regnal, mon_n, day_n)
                    if ry is not None:
                        year, ysrc = ry, "regnal"
                # Oct-Dec -> Jan-Mar rollover for multi-month files without
                # in-text year markers
                elif (
                    ysrc in ("filename", "rollover", "heading", "carry")
                    and not has_text_years
                    and mon_n is not None
                    and last_month is not None
                    and last_month >= 10
                    and mon_n <= 3
                    and year is not None
                ):
                    cap = (year_hints[-1] + 1) if year_hints else year + 1
                    if year + 1 <= cap:
                        year += 1
                        ysrc = "rollover"
                        ctx_year, ctx_year_source = year, "rollover"
            if mon_n is not None:
                last_month = mon_n
            current = RawEntry(
                raw_date_text=raw_date,
                raw_location_text=place,
                year=year,
                year_source=ysrc,
                month=mon_n,
                day=day_n,
                membrane=ctx_membrane,
                regnal_year=ctx_regnal,
            )
            entries.append(current)
            i = nxt
            continue

        # 6) plain content line
        if current is not None:
            current.lines.append(lines[i].rstrip())
        else:
            preamble.append(lines[i].rstrip())
        i += 1

    pre_text = "\n".join(preamble).strip()
    if not entries:
        # Latin / unstructured file: no English "date, place" headers were found.
        # If the text carries inline membrane markers ("[m. 21 d.]"), split on
        # them so each membrane's memoranda is its own entry; otherwise the whole
        # content is a single entry (the previous behaviour).
        if pre_text:
            membrane_parts = _split_on_membranes(pre_text)
            if len(membrane_parts) > 1:
                for memb, chunk in membrane_parts:
                    entries.append(
                        RawEntry(
                            raw_date_text=title or None,
                            raw_location_text=None,
                            year=ctx_year,
                            year_source=ctx_year_source,
                            month=month_hint,
                            day=None,
                            membrane=memb or ctx_membrane,
                            regnal_year=ctx_regnal,
                            lines=chunk.split("\n"),
                        )
                    )
            else:
                entries.append(
                    RawEntry(
                        raw_date_text=title or None,
                        raw_location_text=None,
                        year=ctx_year,
                        year_source=ctx_year_source,
                        month=month_hint,
                        day=None,
                        membrane=ctx_membrane,
                        regnal_year=ctx_regnal,
                        lines=preamble,
                    )
                )
    elif pre_text and len(pre_text) >= 400:
        # substantive preamble (rare): keep it so no text is lost
        entries.insert(
            0,
            RawEntry(
                raw_date_text=None,
                raw_location_text=None,
                year=year_hints[0] if year_hints else None,
                year_source="filename" if year_hints else None,
                month=None,
                day=None,
                membrane=None,
                regnal_year=ctx_regnal,
                lines=preamble,
            ),
        )

    # drop entries with empty text (header noise)
    result.entries = [e for e in entries if e.text]
    return result


def _plausible_year(year: int, monarch_code: str) -> bool:
    mon = MONARCHS.get(monarch_code)
    if not mon:
        return 1100 <= year <= 1500
    start = int(mon.reign_start[:4]) - 2
    end = int(mon.reign_end[:4]) + 2
    return start <= year <= end


def reign_window(monarch_code: str) -> tuple[str, str]:
    """(min_iso, max_iso) = reign bounds +/- 1 regnal year."""
    mon = MONARCHS[monarch_code]
    sy, sm, sd = jdate.parse_iso(mon.reign_start)
    ey, em, ed = jdate.parse_iso(mon.reign_end)
    lo = jdate.iso(sy - 1, sm, sd)
    hi = jdate.iso(ey + 1, em, ed)
    return lo, hi
