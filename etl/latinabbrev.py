"""Expand the chancery's abbreviations, where only one reading is possible.

WHY THIS EXISTS. 8,148 entries are Latin EDITIONS, not calendars: they print
the scribe's own suspensions unexpanded, and the volumes say so. The Fine
Rolls' preface: "The right line (-) is here invariably made use of to denote
the omission of the single letter m or n". So a reader meets

    Mandat est Vit Stafford t Salop qd dns Rex comisit ...

and the words are not wrong, they are compressed. Worse, the macron that
carried half the information is gone: this text is the Internet Archive's
own OCR, from a generic English model, and our pipeline never read it
(ocr_confidence is NULL for all 218,424 such entries).

WHAT THIS IS AND IS NOT. Medieval Latin abbreviation is a closed, documented
system (Cappelli, *Lexicon Abbreviaturarum*), so `qd` for *quod* is a lookup,
not a guess, and nothing here is generated: decision 2 forbids LLM text in
the corpus, and a table of attested expansions is the opposite of that.
`entry_text` is never edited (decision 1); the expansion is shown at view
time with the scribe's own form kept beside it.

WHAT IT REFUSES, AND WHY THAT IS MOST OF THE PROBLEM. The commonest marks
are a STROKE through a letter, and the stroke is what the OCR lost. `p` is
19,929 tokens here and is *per*, *pro* or *prae* depending on a stroke
nobody can now see; `q` is 8,692 and is *que*, *qui* or *quod*. Those are
listed, never expanded, because choosing one would be inventing a reading.
"""
from __future__ import annotations

# One reading only. Each is a standard chancery form; the count is its
# frequency in these 8,148 entries, measured.
EXPANSIONS = {
    "qd": "quod",            # 18,767
    "ap": "apud",            # 5,212
    "vob": "vobis",          # 3,837
    "nob": "nobis",          # 3,552
    "cü": "cum",       # 3,345, the macron read as a diaeresis
    "dno": "domino",
    "dni": "domini",
    "dnm": "dominum",
    "tras": "terras",
    "tre": "terre",
    "hre": "habere",
    "hnt": "habent",
    "oibus": "omnibus",
    "oim": "omnium",
    "scdm": "secundum",
    "eid": "eidem",
    "eod": "eodem",
    "pdcis": "predictis",
    "pdco": "predicto",
    "pdca": "predicta",
    "mand": "mandatum",
    "bailla": "ballia",
    "milit": "militum",
    "qmdiu": "quamdiu",
    "custod": "custodiam",
}

# Several readings, so never expanded. The stroke that chose between them is
# not in the text: it is what the scan's OCR dropped.
AMBIGUOUS = {
    "p": ("per", "pro", "prae"),
    "q": ("que", "qui", "quod"),
    "fit": ("fiat", "fuit"),
    "qm": ("quam", "quoniam"),
    "i": ("in", "id"),
    "t": ("et", "tenet"),
    "s": ("suis", "sunt"),
    "m": ("marcas", "manerium"),
}


def expand(token: str) -> str | None:
    """The one reading of this token, or None where there is not exactly one.

    Case is kept: a capital in the roll is a capital in the expansion.
    """
    bare = token.strip(".,;:()[]'’")
    if not bare:
        return None
    low = bare.lower()
    if low in AMBIGUOUS or low not in EXPANSIONS:
        return None
    out = EXPANSIONS[low]
    return out.capitalize() if bare[:1].isupper() else out


def readings(token: str) -> tuple:
    """Every reading an ambiguous mark could carry, for saying so on the page."""
    return AMBIGUOUS.get(token.strip(".,;:()[]'’").lower(), ())
