"""Free-form query understanding: plain English -> structured search filters.

"pardons in Kent under Edward II in the 1310s" becomes
    q='' + etype=pardon + county=Kent + king=edw2 + date 1310 to 1319

Deterministic and transparent: the caller shows exactly what was understood
and offers a "search the literal text instead" escape (?literal=1). Filters
extracted here NEVER override ones the user set explicitly in the form,
only empty fields are filled.
"""
from __future__ import annotations

import re

from etl.itemtypes import TYPE_LABELS
from etl.aalt.reigns import KING_NAMES

# King recognition is DERIVED from the one reign table (etl.aalt.reigns), so a
# reign the corpus can hold is always parseable here. Longest ordinal first so
# "edward iii" wins over "edward ii".
_ORDINALS = {1: ("i", "1", "first"), 2: ("ii", "2", "second"),
             3: ("iii", "3", "third"), 4: ("iv", "4", "fourth"),
             5: ("v", "5", "fifth"), 6: ("vi", "6", "sixth"),
             7: ("vii", "7", "seventh")}


def _king_patterns() -> list[tuple[str, str]]:
    """A search pattern per reign, derived from the reign table.

    Not every king carries a numeral. John reigned once, so the rolls and the
    reader both call him John and nothing else, and splitting a name on its
    last space to find an ordinal crashed on him the moment his reign was
    added for the Record Commission volumes. A king with no numeral matches
    his bare name."""
    out = []
    numerals = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7}
    for code, name in KING_NAMES.items():
        family, _, roman = name.rpartition(" ")
        if not family or roman not in numerals:
            out.append((code, rf"{name.lower()}\b"))
            continue
        rom, arab, word = _ORDINALS[numerals[roman]]
        out.append((code, rf"{family.lower()}\s+(?:{rom}|{arab}|the\s+{word})\b"))
    # longest roman numeral first, so "iii" is tried before "ii" before "i"
    out.sort(key=lambda cp: len(cp[1]), reverse=True)
    return out


_KINGS = [(code, pat) for code, pat in _king_patterns()]
_KING_NAMES = dict(KING_NAMES)

# act-type synonyms -> etype codes (plural-tolerant)
_ETYPE_WORDS = {}
for _code in TYPE_LABELS:
    _ETYPE_WORDS[_code] = _code
_ETYPE_WORDS.update({
    "pardons": "pardon", "grants": "grant", "licences": "licence",
    "licenses": "licence", "license": "licence", "protections": "protection",
    "mandates": "mandate", "commissions": "commission",
    "appointments": "appointment", "presentations": "presentation",
    "writs": "writ", "exemptions": "exemption", "confirmations": "confirmation",
    "notifications": "notification", "safe-conducts": "safe_conduct",
    "safe-conduct": "safe_conduct",
})

_DECADE_RE = re.compile(r"\b(1[1-5]\d0)s\b")
_RANGE_RE = re.compile(
    r"\b(?:between\s+|from\s+)?(1[1-5]\d\d)\s*(?:-|\u2013|to|and)\s*(1[1-5]\d\d)\b")
_YEAR_RE = re.compile(r"\b(1[1-5]\d\d)\b")
_ROLL_RE = re.compile(r"\b(patent|close)\s+rolls?\b", re.IGNORECASE)
_FILLER = {"in", "at", "under", "during", "the", "of", "from", "to", "for",
           "about", "reign", "rolls", "roll", "between", "and", "era", "time"}


def looks_freeform(q: str) -> bool:
    """Cheap trigger: only attempt extraction when something extractable is
    plausibly present (a year, a king, a roll-word, or an 'in <X>' phrase)."""
    ql = (q or "").lower()
    if re.search(r"\b1[1-5]\d\d", ql) or _DECADE_RE.search(ql):
        return True
    if any(re.search(rx, ql) for _c, rx in _KINGS):
        return True
    if _ROLL_RE.search(ql):
        return True
    return bool(re.search(r"\bin\s+[A-Z]", q or ""))


def parse(q: str, counties: set[str]) -> dict:
    """Extract filters; returns {} when nothing was understood."""
    out: dict = {"interpreted": []}
    work = " " + (q or "").strip() + " "

    def consume(span_text: str):
        nonlocal work
        work = re.sub(re.escape(span_text), " ", work, count=1, flags=re.IGNORECASE)

    # kings (check longest numerals first: III before II before I)
    for code, rx in _KINGS:
        m = re.search(r"(?:king\s+)?" + rx, work, re.IGNORECASE)
        if m:
            out.setdefault("kings", []).append(code)
            out["interpreted"].append(_KING_NAMES[code])
            consume(m.group(0))
            break

    m = _ROLL_RE.search(work)
    if m:
        out["roll"] = m.group(1).lower()
        out["interpreted"].append(f"{m.group(1).title()} Rolls")
        consume(m.group(0))

    m = _DECADE_RE.search(work)
    if m:
        d = int(m.group(1))
        out["date_from"], out["date_to"] = str(d), str(d + 9)
        out["interpreted"].append(f"{d} to {d + 9}")
        consume(m.group(0))
    else:
        m = _RANGE_RE.search(work)
        if m:
            a, b = sorted((m.group(1), m.group(2)))
            out["date_from"], out["date_to"] = a, b
            out["interpreted"].append(f"{a} to {b}")
            consume(m.group(0))
        else:
            m = _YEAR_RE.search(work)
            if m:
                out["date_from"] = out["date_to"] = m.group(1)
                out["interpreted"].append(m.group(1))
                consume(m.group(0))

    # county: 'in <County>' (case-insensitive match against the DB's counties);
    # try the two-word candidate first ("East Riding"), then one word.
    by_lower = {c.lower(): c for c in counties if c}
    for m in re.finditer(
            r"\b(in|at|from)\s+([A-Za-z][A-Za-z'-]*)(?:\s+([A-Za-z][A-Za-z'-]*))?",
            work):
        w1, w2 = m.group(2), m.group(3)
        for cand in ([f"{w1} {w2}"] if w2 else []) + [w1]:
            hit = by_lower.get(cand.lower())
            if hit:
                out["county"] = hit
                out["interpreted"].append(hit)
                consume(f"{m.group(1)} {cand}")
                break
        if "county" in out:
            break

    # act type, only when something else remains/was found, so a bare
    # 'pardons' stays a text search rather than an empty-q filter
    toks = [t for t in re.findall(r"[A-Za-z][A-Za-z_-]+", work)]
    residual = [t for t in toks if t.lower() not in _FILLER]
    for t in list(residual):
        code = _ETYPE_WORDS.get(t.lower())
        if code and (len(residual) > 1 or len(out["interpreted"]) > 0):
            out["etype"] = code
            out["interpreted"].append(TYPE_LABELS.get(code, code))
            residual.remove(t)
            break

    if not out["interpreted"]:
        return {}
    out["q"] = " ".join(residual).strip()
    return out
