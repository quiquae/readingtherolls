"""Citation formatting for entries and dimension pages.

Citations reference the canonical public URL of the entry's source
(``source_url``) and name that source's provider. The internal
``source_proxy_url`` is never read here and never rendered anywhere.

ONE SHAPE, EVERYWHERE. "we also want to add a standardised 'cite as ...'
button" (2026-08-11). Every citable thing on this site -- an entry, a person, a
place, a volume, a reign, the corpus itself -- is cited by these functions and
rendered by the one `citation_block` macro, so a reader who has read one
citation here can read all of them.

WHY THE BUILD DATE IS IN EVERY ONE. An access date says when somebody looked;
it does not say what they looked at. Almost everything this site adds on top of
the calendar text -- normalised dates, resolved places, the people and the
families -- is rebuilt from scratch each time the corpus is, so two readers
citing the same URL a month apart can honestly be citing different data. The
build day is the only thing that identifies WHICH corpus a quotation came from,
and `etl.db.stamp_corpus` has been recording it all along. It belongs in the
citation, not just in the footer.
"""
from __future__ import annotations

import json
import re
from datetime import date

from markupsafe import Markup, escape

from .config import SITE_AUTHOR, SITE_AUTHOR_SORTED, SITE_NAME
from .db import row_get as _rg
from .textfmt import long_date, volume_title

# Human provider name per source (for "via …, <url>").
_PROVIDER = {
    "ref": "the reference edition",
    "ia": "the Internet Archive",
    "uiowa": "the University of Iowa Libraries",
    "hathitrust": "HathiTrust",
}

# What a page of this site is derived from, where nothing more specific is
# known than "the calendars". A volume page, which knows exactly which printed
# book it is, passes its own.
PRINTED_CALENDARS = "the printed calendars of the medieval English royal records"


def provider_name(source: str | None) -> str:
    """The human name of a provider, for anything that is not an entry row.

    Public because _PROVIDER is the one place these names are written and a
    second copy is how a volume page ends up crediting the Internet Archive
    for a volume it did not scan (etl/provenance.py)."""
    return _PROVIDER.get(source or "", "the source archive")


def _provider(entry) -> str:
    keys = entry.keys() if hasattr(entry, "keys") else entry
    src = entry["source"] if "source" in keys else "ref"
    return provider_name(src)


def _source_url(entry):
    keys = entry.keys() if hasattr(entry, "keys") else entry
    return entry["source_url"] if "source_url" in keys else entry["ref_url"]


def _stamp(built: str | None, today: date) -> str:
    """Which corpus, and when it was read: the parenthesis every citation here
    ends its URL with.

    Both, in that order, because they answer different questions and a reader
    who only gets the second cannot tell which data they quoted. Where a corpus
    carries no build stamp the parenthesis falls back to the access date alone
    rather than printing an empty label."""
    when = f"accessed {today.isoformat()}"
    return f" (corpus built {built}, {when})" if built else f" ({when})"


def printed_coordinate(entry) -> str:
    """Where the act sits in the PRINTED volume: membrane and page.

    "Reading the Rolls, entry patent-ia_patentrollsreig03lytegoog-02477" is
    what a footnote used to carry, and the owner's verdict on it was fair.
    That string is an OCR-derived scan filename: it names a file on the
    Internet Archive, not a place in the record, and it was printed TWICE,
    once bare and once inside the URL beside it.

    What a scholar cites is the membrane and the printed page, and the corpus
    has them for most entries: membrane on 463,392 of 584,660 (79%) and a
    page number on 372,524 (64%). Where neither is known the phrase is
    simply left out rather than replaced with the filename again.
    """
    bits = []
    m = _rg(entry, "membrane")
    if m not in (None, ""):
        bits.append(f"m. {m}")
    pg = _rg(entry, "page_number")
    if pg not in (None, ""):
        bits.append(f"p. {pg}")
    return ", ".join(bits)


def _entry_title(entry) -> str:
    """"Close Rolls: 11 July 1313", the title every format gives an entry.

    R-89: it read "Close Rolls: 1313-07-11". long_date leaves the printed
    calendar's own wording ("July 11") alone, because it cannot parse it."""
    when = long_date(entry["entry_date"]) or entry["raw_date_text"] or "undated"
    return f"{entry['roll_name']}: {when}"


def entry_citation_text(entry, site_base: str, today: date | None = None,
                        built: str | None = None) -> str:
    today = today or date.today()
    vol = volume_title(entry["volume_title"], entry["volume_code"])
    where = printed_coordinate(entry)
    # Author leads, as a footnote expects.
    return (
        f"{SITE_AUTHOR}, “{_entry_title(entry)}”, {vol}"
        f"{', ' + where if where else ''}. {SITE_NAME}, "
        f"{site_base}/entry/{entry['slug']}"
        f"{_stamp(built, today)}. Read from the scan at "
        f"{_provider(entry)}, {_source_url(entry)}."
    )


def entry_citation_record(entry, site_base: str, today: date | None = None,
                          built: str | None = None) -> dict:
    """An entry's record: its title, printed volume, page and scan.

    Until 9 November 2026 the title was the scan filename ("Papal Registers:
    papal-ia_calendarofentrie02lond-02797") in all four styles and all three
    downloads, and the BibTeX on the page came from a second builder that
    disagreed with the BibTeX download."""
    rec = citation_record(_entry_title(entry), f"/entry/{entry['slug']}",
                          site_base, today=today, built=built)
    rec["printed_in"] = volume_title(entry["volume_title"], entry["volume_code"])
    rec["pages"] = str(_rg(entry, "page_number") or "")
    rec["via"] = f"{_provider(entry)}: {_source_url(entry)}"
    return rec


def page_citation_text(label: str, path: str, site_base: str,
                       today: date | None = None, built: str | None = None,
                       derived_from: str | None = None) -> str:
    """A person, a place, a reign, a volume: a page of this site, cited.

    `derived_from` names the printed book where the page IS one -- the volume
    page knows its own title, and "Derived from the printed calendars" would be
    vaguer than the thing it is describing."""
    today = today or date.today()
    return (
        f"{SITE_AUTHOR}, “{label}”, {SITE_NAME}, "
        f"{site_base}{path}{_stamp(built, today)}. "
        f"Derived from {derived_from or PRINTED_CALENDARS}."
    )


def corpus_citation_text(site_base: str, today: date | None = None,
                         built: str | None = None) -> str:
    """The whole corpus, cited as one work: the same sentence as every page
    above, with no single record named."""
    today = today or date.today()
    return (f"{SITE_AUTHOR}, {SITE_NAME}, {site_base}{_stamp(built, today)}. "
            f"Derived from {PRINTED_CALENDARS}.")


# ---------- machine-readable formats, for every citable page -----------------
#
# Until 3 November 2026 a reader could copy a sentence, and only an entry
# page offered BibTeX. Everything below is built from ONE record, so the
# formats cannot drift apart.

class Citation(str):
    """The "Cite as" sentence, carrying the record the formats read.

    A str, so every template prints it unchanged; the record rides along so
    `render` can answer ?cite=bib|ris|json without a route knowing.
    """

    def __new__(cls, text: str, record: dict):
        out = super().__new__(cls, text)
        out.record = record
        return out


CSL_TYPE = "dataset"
RIS_TYPE = "DATA"


def citation_record(label: str, path: str, site_base: str,
                    today: date | None = None, built: str | None = None,
                    doi: str | None = None) -> dict:
    """Everything the formats need, named once."""
    today = today or date.today()
    return {"label": label, "url": f"{site_base}{path}", "site": SITE_NAME,
            "author": SITE_AUTHOR, "author_sorted": SITE_AUTHOR_SORTED,
            "accessed": today, "built": built or "", "doi": doi or ""}


def _bib_key(path: str) -> str:
    return "rolls_" + "".join(c if c.isalnum() else "_" for c in path).strip("_")


def _note(rec: dict) -> str:
    """Where an entry was read from, then which corpus: the note all three
    formats carry. Empty when the record knows neither."""
    bits = []
    if rec.get("printed_in"):
        bits.append(f"Derived from {rec['printed_in']}, via {rec['via']}")
    if rec["built"]:
        bits.append(f"Corpus built {rec['built']}")
    return ". ".join(bits)


def to_bibtex(rec: dict) -> str:
    lines = ["@misc{" + _bib_key(rec["url"].split("//", 1)[-1].split("/", 1)[-1]) + ",",
             f"  author       = {{{rec['author_sorted']}}},",
             f"  title        = {{{rec['label']}}},"]
    if rec.get("printed_in"):
        lines.append(f"  booktitle    = {{{rec['printed_in']}}},")
    if rec.get("pages"):
        lines.append(f"  pages        = {{{rec['pages']}}},")
    lines += [f"  howpublished = {{{rec['site']}}},",
              f"  url          = {{{rec['url']}}},",
              f"  urldate      = {{{rec['accessed'].isoformat()}}},"]
    if rec["doi"]:
        lines.append(f"  doi          = {{{rec['doi']}}},")
    if _note(rec):
        lines.append(f"  note         = {{{_note(rec)}}},")
    lines.append("}")
    return "\n".join(lines)


def to_ris(rec: dict) -> str:
    lines = [f"TY  - {RIS_TYPE}",
             f"AU  - {rec['author_sorted']}",
             f"TI  - {rec['label']}",
             f"T2  - {rec['site']}",
             f"PB  - {rec['site']}",
             f"UR  - {rec['url']}",
             f"Y2  - {rec['accessed'].strftime('%Y/%m/%d')}"]
    if rec.get("pages"):
        lines.append(f"SP  - {rec['pages']}")
    if rec["doi"]:
        lines.append(f"DO  - {rec['doi']}")
    if _note(rec):
        lines.append(f"N1  - {_note(rec)}")
    lines.append("ER  - ")
    return "\n".join(lines) + "\n"


def to_csl(rec: dict) -> dict:
    given, _, family = rec["author"].partition(" ")
    out = {"type": CSL_TYPE, "title": rec["label"],
           "author": [{"family": family or rec["author"], "given": given}],
           "container-title": rec["site"], "publisher": rec["site"],
           "URL": rec["url"],
           "accessed": {"date-parts": [[rec["accessed"].year,
                                        rec["accessed"].month,
                                        rec["accessed"].day]]}}
    if rec.get("pages"):
        out["page"] = rec["pages"]
    if rec["doi"]:
        out["DOI"] = rec["doi"]
    if _note(rec):
        out["note"] = _note(rec)
    return out


def to_csl_json(rec: dict) -> str:
    """Indented, with a date's numbers on one line: "date-parts" took seven."""
    text = json.dumps(to_csl(rec), ensure_ascii=False, indent=2)
    text = re.sub(r'\[\s+([^\[\]{}"]*?)\s+\]',
                  lambda m: "[" + " ".join(m.group(1).split()) + "]", text)
    return re.sub(r"\[\s+(\[[^\[\]]*\])\s+\]", r"[\1]", text)


#: ?cite=<ext> -> (name, media type, builder). The downloads and the "Cite
#: this" panel both read it, so what a reader copies is what they download.
FILES = {"bib": ("BibTeX", "application/x-bibtex", to_bibtex),
         "ris": ("RIS", "application/x-research-info-systems", to_ris),
         "json": ("CSL-JSON", "application/vnd.citationstyles.csl+json",
                  to_csl_json)}


# ---------- the classic styles a reader is asked for ------------------------
# One record, four renderings, so they cannot disagree about a name or a date.

_MLA_MONTH = {1: "Jan.", 2: "Feb.", 3: "Mar.", 4: "Apr.", 5: "May", 6: "June",
              7: "July", 8: "Aug.", 9: "Sept.", 10: "Oct.", 11: "Nov.", 12: "Dec."}


def _year_of(rec: dict) -> str:
    """The corpus's year, which is this edition's year of publication."""
    m = re.search(r"\b(1[0-9]{3}|2[0-9]{3})\b", rec.get("built") or "")
    return m.group(1) if m else str(rec["accessed"].year)


def _bare_url(rec: dict) -> str:
    return rec["url"].split("//", 1)[-1]


def _is_whole_work(rec: dict) -> bool:
    """/cite cites the corpus itself, so there is no container to name.
    Without this every style read "Reading the Rolls," Reading the Rolls."""
    return rec["label"].strip() == rec["site"].strip()


def _initialled(rec: dict) -> str:
    given, _, family = rec["author"].partition(" ")
    initial = f"{given[:1]}." if given else ""
    return f"{family or rec['author']}, {initial}".strip().rstrip(",")


def to_chicago(rec: dict) -> str:
    when = long_date(rec["accessed"].isoformat())
    title = (rec["site"] if _is_whole_work(rec)
             else f"“{rec['label']},” {rec['site']}")
    return f"{rec['author']}, {title}, accessed {when}, {rec['url']}."


def to_mla(rec: dict) -> str:
    a = rec["accessed"]
    title = (rec["site"] if _is_whole_work(rec)
             else f"“{rec['label']}.” {rec['site']}")
    return (f"{rec['author_sorted']}. {title}, {_year_of(rec)}, "
            f"{_bare_url(rec)}. Accessed {a.day} {_MLA_MONTH[a.month]} {a.year}.")


def to_apa(rec: dict) -> str:
    title = rec["site"] if _is_whole_work(rec) else f"{rec['label']}. {rec['site']}"
    return f"{_initialled(rec)} ({_year_of(rec)}). {title}. {rec['url']}"


def to_harvard(rec: dict) -> str:
    title = rec["site"] if _is_whole_work(rec) else f"{rec['label']}. {rec['site']}"
    return (f"{_initialled(rec)} ({_year_of(rec)}) {title}. "
            f"Available at: {rec['url']} "
            f"(Accessed: {long_date(rec['accessed'].isoformat())}).")


#: label -> builder. Adding a style is one entry; the macro reads this.
STYLES = {"Chicago": to_chicago, "MLA": to_mla,
          "APA": to_apa, "Harvard": to_harvard}


#: what a field name looks like in each file format, for the panel's tint
_FIELD = {"bib": re.compile(r"(@\w+|\s+\w+\s+=)(.*)"),
          "ris": re.compile(r"([A-Z][A-Z0-9]  -)(.*)"),
          "json": re.compile(r'(\s*"[^"]+":)(.*)')}


def code_html(ext: str, text: str) -> Markup:
    """A file format as the panel shows it: one span per line, so a long
    line wraps under itself, and each field name muted. Only tags are
    added, so the text a reader copies is still the file they download."""
    rx = _FIELD.get(ext)
    lines = []
    for line in text.split("\n"):
        m = rx.fullmatch(line) if rx and line else None
        inner = (Markup('<span class="tk">{}</span>{}').format(*m.groups())
                 if m else escape(line))
        lines.append(Markup('<span class="ln">{}</span>').format(inner)
                     if line else Markup(""))
    return Markup("\n").join(lines)


def formats(cite) -> list[dict]:
    """Every rendering of one citation, in the panel's order: the full
    sentence, the four styles, then the three files."""
    out = [{"key": "full", "name": "Full", "text": str(cite), "code": False}]
    rec = getattr(cite, "record", None)
    if rec:
        out += [{"key": name.lower(), "name": name, "text": build(rec),
                 "code": False} for name, build in STYLES.items()]
        for ext, (name, _media, build) in FILES.items():
            text = build(rec)
            out.append({"key": ext, "name": name, "text": text, "code": True,
                        "html": code_html(ext, text)})
    return out
