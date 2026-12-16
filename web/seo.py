"""Search-engine metadata: canonical URLs, crawl directives, JSON-LD.

One module so every page is treated the same way, and so the rules are
stated once:

* A page's canonical address is its PATH. Query strings on this site select
  a view of the same material (filters, sort, merge previews), not new
  material, so they must not multiply into near-duplicate URLs, the one
  exception is ``page``, because page 2 of a list is genuinely other
  content and must be allowed to stand on its own.
* Filtered and searched views are ``noindex, follow``: a crawler is welcome
  to walk through them to the entries, people and places behind them, but
  the combinations themselves are endless and thin.
* Structured data describes what a page IS (a dataset, a person, a place, a
  record) in the vocabulary schema.org gives search engines. Only facts
  already on the page are asserted here.
* A page's TITLE and DESCRIPTION are built from that page's own data, here,
  in one place. Written per route they drifted into templates: every one of
  285,428 people read "<name>: entries" and "Calendar entries naming
  <name>.", which is 285,428 pages a search engine cannot tell apart and a
  reader cannot choose between in a result list. What distinguishes one
  record from the next is what the record SAYS: the years, the count, the
  act. Nothing here may state a fact the caller did not measure.
"""
import re
from urllib.parse import urlencode

from etl.urls import ia_details
from .config import SITE_AUTHOR, SITE_AUTHOR_ORCID, SITE_DOI
from .textfmt import volume_title

# Query keys that select a subset/order of the same page rather than
# addressing distinct content. `office`, `decade` and `place` are the
# person-entries axes; `kind` and `w` the connection-circle ones. All five
# were missing, so /person/x/entries?place=westminster asked to be indexed
# as though it were a page of its own.
# Twenty entries: the band where a subject page starts listing enough to be
# worth reading on its own. One home, read by the page (`thin`) and by the
# subjects sitemap, which counted differently and offered 575 of its 2,128
# pages that answer noindex (SEO audit, 10 December 2026).
TAG_INDEX_FLOOR = 20

_VIEW_PARAMS = {"q", "person", "flagged", "focus", "with", "drop", "combine",
                "add", "addfail", "all", "min_entries", "mode", "sort",
                "tag", "theme", "feast", "county", "location", "volume",
                "king", "roll", "date_from", "date_to", "type", "advanced",
                "office", "decade", "place", "kind", "w"}

# THE VIEWS A CRAWLER IS ASKED NOT TO FETCH. Each re-orders, filters or
# re-packages a page the sitemap offers at its own address, and says so
# (noindex, or a canonical to the bare path); robots.txt spares the crawl as
# well (SEO audit, 10 December 2026, item 8). `page` stays open, and so do
# `in`, `n`, `of`, `person` and `place`, until the owner decides how lists
# link entries (item 9).
ROBOTS_REFUSED_PARAMS = ("with", "combine", "all", "sort", "dir", "date_from",
                         "date_to", "type", "app", "cite", "focus", "flagged",
                         "drop", "add", "mode", "min_entries", "holder")

_MONTHS = ("January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December")


def _creator() -> dict:
    """The person who made this, with the ORCID that identifies her.

    It was an Organization named after the site, so nothing credited a
    person and Google attributed none. `identifier` is the field Dataset
    Search and Scholar read.
    """
    orcid = f"https://orcid.org/{SITE_AUTHOR_ORCID}"
    return {"@type": "Person", "name": SITE_AUTHOR,
            "identifier": orcid, "url": orcid, "sameAs": [orcid]}


def _doi(d: dict) -> dict:
    """Add the DOI where one is published. Dataset Search follows
    `identifier`, so a DOI that resolves to nothing is worse than none."""
    if SITE_DOI:
        d["identifier"] = f"https://doi.org/{SITE_DOI}"
    return d


def _publisher(base: str) -> dict:
    """The project, which is what an Organization honestly is here."""
    return {"@type": "Organization", "name": "Reading the Rolls",
            "url": base + "/"}


def year_span(date_min, date_max) -> str:
    """The years a thing is attested across, house style: "1327 to 1377",
    one year where both ends agree, "" where the corpus has no date."""
    a, b = (date_min or "")[:4], (date_max or "")[:4]
    if not (a and a.isdigit()):
        a = ""
    if not (b and b.isdigit()):
        b = ""
    if not a or not b or a == b:
        return a or b
    return f"{a} to {b}"


def human_date(iso, fallback: str = "") -> str:
    """A date the way a searcher types it. The corpus stores ISO and the
    pages print ISO, which is right for a data column and wrong in a title:
    nobody searches "1388-07-13". Partial dates keep whatever they have."""
    s = (iso or "").strip()
    if len(s) >= 4 and s[:4].isdigit():
        y = s[:4]
        if len(s) < 7 or not s[5:7].isdigit():
            return y
        m = int(s[5:7])
        if not 1 <= m <= 12:
            return y
        if len(s) < 10 or not s[8:10].isdigit():
            return f"{_MONTHS[m - 1]} {y}"
        return f"{int(s[8:10])} {_MONTHS[m - 1]} {y}"
    return s or (fallback or "")


def count_of(n: int, one: str, many: str = "") -> str:
    """"1 entry", "2 entries": a count and its noun, agreeing."""
    return f"1 {one}" if n == 1 else f"{n:,} {many or one + 's'}"


def _clip(text: str, limit: int = 150) -> str:
    """Cut on a word, never through one. A description ending "for th" is
    what slicing raw text at 155 characters produces, and it shipped."""
    t = " ".join((text or "").split())
    if len(t) <= limit:
        return t
    cut = t[:limit].rsplit(" ", 1)[0].rstrip(" ,;:.")
    return f"{cut}..." if cut else ""


def canonical_url(base: str, path: str, params=None, served_page=None) -> str:
    """The one address for this page: its path, keeping only a real page
    number. ``base`` carries no trailing slash.

    ``served_page`` is the page the route ACTUALLY rendered, and it is the
    ONLY source of a page number here. Reading it off the query string
    instead had two faults. A route that clamps (every paginated one does)
    served page 200 for ?page=99999 and still called ?page=99999 canonical.
    And 26 of the site's 46 page types do not paginate at all -- the home
    page, /about, /privacy, /help, /cite, /map, /browse, /counties,
    /glossary, /kings, /years and the rest -- yet accepted ?page=N and
    minted a fresh self-canonical address for each N, without end, on a site
    whose measured indexing rate is 0.68%.

    So: a route that paginates declares its page (``ctx["page"]``) and gets
    it in the canonical; a route that does not, does not. The sweep in
    web/tests/test_the_canonical_names_the_page_it_served.py holds every
    paginated route to that.
    """
    try:
        n = int(served_page) if served_page else 1
    except (TypeError, ValueError):
        n = 1
    qs = "?" + urlencode({"page": n}) if n > 1 else ""
    return f"{base.rstrip('/')}{path}{qs}"


def crawl_directive(params=None, thin: bool = False) -> str:
    """``index`` unless this is a filtered/searched view or a page with too
    little of its own to say; links are always followed either way."""
    if thin or any(k in _VIEW_PARAMS for k in (params or {})):
        return "noindex, follow"
    return "index, follow"


# ---------------------------------------------------------------- titles
#
# One rule for all of them: NAME FIRST, then what tells this record apart
# from the next one with a similar name. A searcher scanning a result list
# reads the first few words, and "Reading the Rolls" is not one of them.

def span_title(name: str, date_min=None, date_max=None) -> str:
    """A name and the years that belong to it: a reign, an office's
    succession. For a PERSON use person_title, which says what the years
    are."""
    span = year_span(date_min, date_max)
    return f"{name}, {span}" if span else name


def person_title(name: str, date_min=None, date_max=None) -> str:
    """Who, and when the records place them. The years are the whole of what
    separates one John de Nevill from another in a list of ten results.

    "named", because they are the years this person is NAMED IN, and a bare
    "Thomas de Lucea, 1288 to 1472" reads as a lifespan. It cannot be one:
    a person record here is a conflation envelope, and that one pools 184
    years of Thomases. One word keeps the title true of the record.
    """
    span = year_span(date_min, date_max)
    return f"{name}, named {span}" if span else name


def entry_title(act: str = "", entry_date=None, raw_date: str = "",
                place: str = "", opening: str = "") -> str:
    """What act, where, and what year: the three things an entry is asked
    for. `act` is the reader's label for the entry's type, "" where the
    corpus could not say (an unclassified entry claims nothing).

    Where none is known, the record's opening words, quoted, as entry lists
    name it (the `entry_label` macro): 19,864 counted entries shared the
    title "Undated entry" (SEO audit, 10 December 2026)."""
    when = human_date(entry_date, raw_date)
    bits = [b for b in (act, when, place) if b]
    if bits:
        return ", ".join(bits)
    words = " ".join((opening or "").split())
    if not words:
        return "Undated entry"
    cut = words if len(words) <= 52 else (words[:52].rsplit(" ", 1)[0] or words[:52])
    return f"“{cut.rstrip(' ,;:.')}…”"


def entry_description(text: str = "", roll: str = "", entry_date=None,
                      raw_date: str = "", place: str = "") -> str:
    """The record's own words, behind a line saying which record it is.

    The words alone were the description, and thousands of entries open on
    the same chancery formula ("To the treasurer and the barons of the
    exchequer"), so thousands of pages described themselves identically.
    What differs is the roll, the date and the place.
    """
    when = human_date(entry_date, raw_date)
    lead = ", ".join(b for b in (roll, when) if b)
    if place:
        lead = f"{lead}, dated at {place}" if lead else f"Dated at {place}"
    body = _clip(text, 150 if lead else 200)
    return f"{lead}. {body}".strip() if lead else body


def place_title(name: str, county: str = "") -> str:
    """A village is searched for with its county beside it, and 22 places in
    this corpus share a name with another."""
    return f"{name}, {county}" if county and county != name else name


def place_description(name: str, n_entries: int, date_min=None,
                      date_max=None, county: str = "",
                      n_people: int = 0) -> str:
    span = year_span(date_min, date_max)
    where = f"{name}, {county}" if county and county != name else name
    s = f"{where} in the calendared rolls of medieval England: " \
        f"{count_of(n_entries or 0, 'entry', 'entries')}"
    if span:
        s += f", {span}"
    s += "."
    if n_people:
        s += f" {count_of(n_people, 'person', 'people')} named."
    return s


def subject_jsonld(base: str, tag_id: str, label: str, definition=None) -> dict:
    """A subject: a term in the site's set of subjects (/subjects), with
    its definition only where the project wrote one."""
    base = base.rstrip("/")
    d = {"@context": "https://schema.org", "@type": "DefinedTerm",
         "name": label, "url": f"{base}/tag/{tag_id}",
         "inDefinedTermSet": {"@type": "DefinedTermSet", "name": "Subjects",
                              "url": f"{base}/subjects"}}
    if definition:
        d["description"] = definition
    return d


def breadcrumb_jsonld(base: str, trail) -> dict:
    """Where a page sits, for the trail under a search result. `trail` is
    (name, path) pairs, outermost first; the last is this page."""
    base = base.rstrip("/")
    return {"@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": i, "name": name,
                 "item": base + path}
                for i, (name, path) in enumerate(trail, start=1)]}


def website_jsonld(base: str, site_name: str, description: str,
                   meta: dict) -> list:
    """Home page: the site, its search box, and the dataset behind it."""
    base = base.rstrip("/")
    dataset = {
        "@type": "Dataset",
        "name": f"{site_name}: the calendared records of medieval England",
        "description": description,
        "url": base + "/",
        "license": "https://creativecommons.org/licenses/by/4.0/",
        "isAccessibleForFree": True,
        # The home page is the first Dataset Google reads, and it credited
        # nobody at all.
        "creator": _creator(),
        "publisher": _publisher(base),
        "keywords": ["medieval England", "Patent Rolls", "Close Rolls",
                     "Fine Rolls", "royal chancery", "digital humanities"],
    }
    _doi(dataset)
    if meta.get("entry_count"):
        dataset["size"] = f"{meta['entry_count']:,} calendar entries"
    if meta.get("date_min") and meta.get("date_max"):
        dataset["temporalCoverage"] = f"{meta['date_min']}/{meta['date_max']}"
    return [{
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": site_name,
        "url": base + "/",
        "description": description,
        "potentialAction": {
            "@type": "SearchAction",
            "target": {"@type": "EntryPoint",
                       "urlTemplate": base + "/search?q={search_term_string}"},
            "query-input": "required name=search_term_string",
        },
    }, {"@context": "https://schema.org", **dataset}]


def person_jsonld(base: str, per, n_entries: int | None = None,
                  same_as=(), date_min=None, date_max=None) -> dict:
    """A person named in the rolls. Dates are the span in which the records
    place them, not birth and death, so they are not claimed as such, and
    ``same_as`` must carry only RESOLVED authority records: schema.org reads
    sameAs as an identity claim, which a "search this name" link is not.

    ``date_min``/``date_max`` are the span measured off THIS person's own
    entries, and the caller should always pass them. The stored
    ``persons.date_min``/``date_max`` are a wider envelope: 4,771 people
    named in exactly one entry carry a span that entry's date sits outside
    of, so falling back on the column said "named in 1 entries ... 1264 to
    1367" of a man the rolls name once, in 1367. The fallback is kept for a
    caller that has not measured, and it is only ever a fallback.
    """
    d = {"@context": "https://schema.org", "@type": "Person",
         "name": per["display_name"] or per["canonical_name"],
         "url": f"{base.rstrip('/')}/person/{per['slug']}"}
    alt = per["canonical_name"]
    if alt and alt != d["name"]:
        d["alternateName"] = alt
    same = [u for u in same_as if u]
    if same:
        d["sameAs"] = same
    lo = date_min if date_min is not None else per["date_min"]
    hi = date_max if date_max is not None else per["date_max"]
    span = year_span(lo, hi)
    if span:
        d["description"] = (
            f"Named in {count_of(n_entries, 'entry', 'entries')} of the English "
            f"royal record calendars, {span}." if n_entries else
            f"Named in the English royal record calendars, {span}.")
    return d


def place_jsonld(base: str, loc) -> dict:
    d = {"@context": "https://schema.org", "@type": "Place",
         "name": loc["canonical_name"],
         "url": f"{base.rstrip('/')}/place/{loc['slug']}"}
    if loc["latitude"] is not None and loc["longitude"] is not None:
        d["geo"] = {"@type": "GeoCoordinates",
                    "latitude": loc["latitude"], "longitude": loc["longitude"]}
    if "county" in loc.keys() and loc["county"]:
        d["containedInPlace"] = {"@type": "AdministrativeArea",
                                 "name": loc["county"]}
    return d


def volume_span(v) -> str:
    """The years a printed volume covers, house style, THE TITLE FIRST.

    web/routes/dimensions.py settled this rule for the page: where a volume's
    stated years disagree with the years its entries were read to carry, the
    title is the authority and the reading is shown as a disagreement. The
    JSON-LD published the reading, so Richard II vol. VI offered a reader
    "1396 to 1399" on the page and `temporalCoverage: 1378/1399` to a machine,
    the second being the outer bounds of some misread entry dates. One rule,
    both audiences.

    The reading is still what is published where a title states no years,
    which is most of the corpus outside the Calendar series.
    """
    keys = v.keys()
    years = re.findall(r"\b(1[0-5]\d\d)\b",
                       (v["title"] if "title" in keys else "") or "")
    if len(years) >= 2:
        lo, hi = min(int(y) for y in years), max(int(y) for y in years)
        return str(lo) if lo == hi else f"{lo} to {hi}"
    return year_span(v["date_range_start"] if "date_range_start" in keys else None,
                     v["date_range_end"] if "date_range_end" in keys else None)


def volume_jsonld(base: str, v, n_entries: int = 0) -> dict:
    """One printed calendar volume: a published book in a series, and what
    this site read out of it. Only what the volumes table holds is asserted,
    so no publisher, no date of publication and no page count are claimed."""
    d = {"@context": "https://schema.org", "@type": "PublicationVolume",
         "name": volume_title(v["title"], v["volume_code"]),
         "url": f"{base.rstrip('/')}/volume/{v['volume_code']}",
         "inLanguage": "en"}
    keys = v.keys()
    if "roll_name" in keys and v["roll_name"]:
        d["isPartOf"] = {"@type": "BookSeries", "name": v["roll_name"]}
    span = volume_span(v)
    if span:
        d["temporalCoverage"] = span.replace(" to ", "/")
    if n_entries:
        d["description"] = (f"{n_entries:,} calendar entries read from this "
                            f"volume, each with its date, place and scan.")
    return d


def volume_dataset_jsonld(base: str, v, n_entries: int = 0,
                          ia_identifier: str | None = None,
                          license_url: str | None = None) -> dict | None:
    """What this site READ OUT OF a printed volume, as a dataset.

    Beside volume_jsonld, not instead of it, and the pairing is the point: a
    printed calendar is a PublicationVolume, and the machine-read entries,
    dates and places taken from it are a Dataset. Both are true of this page
    and each answers a different question.

    WHY BOTHER. Of the seven schema.org types this site emits, Google turns
    exactly two into anything a searcher sees: BreadcrumbList and Dataset.
    ArchiveComponent, Person, Place and PublicationVolume are all correct
    and all invisible - Search Console's "Search appearance" report for this
    property is empty. Dataset is also what feeds Google Dataset Search,
    which is a discovery channel scholars actually use and this site was
    advertising on its home page only.

    Nothing is asserted that the volumes table cannot support: no publisher,
    no publication date, no page count. `license_url` is passed by the
    caller rather than assumed, because a volume read from a public-domain
    Internet Archive scan and a volume under a licence are not the same
    claim, and this is exactly the sort of field that would otherwise state
    a permission nobody granted.
    """
    if not n_entries:
        # A dataset with nothing in it is not a dataset. Better silent than
        # advertising an empty one.
        return None
    base = base.rstrip("/")
    url = f"{base}/volume/{v['volume_code']}"
    label = volume_title(v["title"], v["volume_code"])
    keys = v.keys()
    d = {
        "@context": "https://schema.org",
        "@type": "Dataset",
        "name": f"{label}: {n_entries:,} calendar entries",
        "description": (
            f"{n_entries:,} entries read from {label}, each with the date and "
            f"the place it was issued where the volume states them, the people "
            f"and places named in it, and a link to the scanned page it was "
            f"read from."),
        "url": url,
        "inLanguage": "en",
        "isAccessibleForFree": True,
        "creator": _creator(),
        "publisher": _publisher(base),
        "measurementTechnique": "Optical character recognition of a "
                                "public-domain scan, then rule-based "
                                "extraction of dates, places and persons.",
        "variableMeasured": ["date", "place of issue", "persons named",
                             "type of act", "roll and membrane"],
    }
    span = volume_span(v)
    if span:
        d["temporalCoverage"] = span.replace(" to ", "/")
    if "roll_name" in keys and v["roll_name"]:
        d["keywords"] = ["medieval England", v["roll_name"], "royal chancery",
                         "calendar rolls", "digital humanities"]
    if license_url:
        d["license"] = license_url
    if ia_identifier:
        # The scan this was read from: provenance a reader (or a reviewer)
        # can follow back to the page image.
        # etl.urls owns the shape of an Archive URL, and a lint
        # (etl/tests/test_shared_sources.py::test_one_ia_url_builder) holds
        # that nothing else builds one. This was hand-rolled here and the lint
        # caught it -- from etl/tests, which is the half of the suite I had not
        # been running while reporting the other half as "the suite".
        d["isBasedOn"] = ia_details(ia_identifier)
    return d


def corpus_dataset_jsonld(base: str, meta: dict, n_volumes: int = 0,
                          n_people: int = 0, n_places: int = 0) -> dict:
    """The whole corpus as one dataset, for /coverage.

    /coverage is the page that says what is and is not here, which makes it
    the honest place for a corpus-level Dataset record: the home page's is
    a summary, this one sits beside the actual table of holdings and gaps.
    """
    base = base.rstrip("/")
    d = {
        "@context": "https://schema.org",
        "@type": "Dataset",
        "name": "Reading the Rolls: the calendared records of medieval England",
        "url": base + "/coverage",
        "isAccessibleForFree": True,
        "inLanguage": "en",
        "creator": _creator(),
        "publisher": _publisher(base),
        "license": "https://creativecommons.org/licenses/by/4.0/",
        "keywords": ["medieval England", "Patent Rolls", "Close Rolls",
                     "Fine Rolls", "Charter Rolls", "royal chancery",
                     "prosopography", "digital humanities"],
        "variableMeasured": ["date", "place of issue", "persons named",
                             "type of act", "roll and membrane", "volume"],
    }
    bits = []
    if meta.get("entry_count"):
        bits.append(f"{meta['entry_count']:,} calendar entries")
        d["size"] = f"{meta['entry_count']:,} calendar entries"
    if n_volumes:
        bits.append(f"read from {n_volumes:,} printed volumes")
    if n_people:
        bits.append(f"{n_people:,} people")
    if n_places:
        bits.append(f"{n_places:,} places")
    d["description"] = (
        ", ".join(bits) + ", with the years each series covers and the years "
        "it does not." if bits else
        "The calendared records of medieval England, with the years each "
        "series covers and the years it does not.")
    if meta.get("date_min") and meta.get("date_max"):
        d["temporalCoverage"] = f"{meta['date_min']}/{meta['date_max']}"
    d["spatialCoverage"] = {"@type": "Place", "name": "England"}
    return d


def entry_jsonld(base: str, e, text_restricted: bool = False, name: str = "",
                 words: str | None = None, people=()) -> dict:
    """One calendar entry: a described archival record.

    `text_restricted` withholds the abstract. Structured data is
    published data: an entry the page declines to reproduce must not
    arrive whole in the JSON-LD beneath it.

    `name` is the page's own title and `words` the record's text without
    the printed page's furniture, as the description reads it: the name
    read "1331-02-20 · Close Rolls" and the abstract was cut mid-word at
    300 characters (SEO audit, 10 December 2026, item 21). `people` are
    the persons the page names, each a link.
    """
    base = base.rstrip("/")
    d = {"@context": "https://schema.org", "@type": "ArchiveComponent",
         "url": f"{base}/entry/{e['slug']}",
         "name": name or (f"{e['entry_date'] or e['raw_date_text'] or 'Undated'}"
                          f" · {e['roll_name'] or 'royal calendar'}"),
         "inLanguage": "en"}
    if e["entry_date"]:
        d["temporalCoverage"] = e["entry_date"]
    text = e["entry_text"] if words is None else words
    if text and not text_restricted:
        d["abstract"] = _clip(text, 300)
    keys = e.keys()
    if "volume_code" in keys and e["volume_code"]:
        d["isPartOf"] = {"@type": "ArchiveComponent",
                         "name": (e["volume_title"] if "volume_title" in keys
                                  else None) or e["volume_code"],
                         "url": f"{base}/volume/{e['volume_code']}"}
    named = [{"@type": "Person",
              "name": p["display_name"] or p["canonical_name"],
              "url": f"{base}/person/{p['slug']}"}
             for p in people if p["slug"]]
    if named:
        d["mentions"] = named
    if "location_name" in e.keys() and e["location_name"]:
        d["contentLocation"] = {"@type": "Place", "name": e["location_name"]}
    if e["source_url"]:
        d["isBasedOn"] = e["source_url"]
    return d
