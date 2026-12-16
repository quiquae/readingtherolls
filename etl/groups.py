"""The collective actors: "the men of Kent", "the burgesses of Bristol".

A great deal of what happens in these rolls is done BY a group and TO a group,
and the group has no name of its own. The corpus reads "the burgesses of
Bristol" as a place mention plus some words, and the burgesses themselves go
nowhere: no page, no count, no way to ask what the men of Kent did. They are
not people and not places, so nothing in the corpus holds them.

This pass extracts them and counts them over the whole corpus. A collective is
a **collective noun + of + a subject**: the noun is drawn from a measured,
closed vocabulary (the words the calendars actually use, ranked by frequency
over 516,158 entries), and the subject is whatever the roll names it of, which
may be a town, a shire, a realm, a lordship or a trade's home country.

Three things are deliberately NOT collected here, because they belong to
other layers and collecting them twice would double-count:

* **Offices of government.** "The barons of the exchequer" is the corpus's
  single commonest such phrase (17,000+ mentions) and it is a court, not a
  community; so are the "justices of the bench" and the "chamberlains of the
  receipt". The central institutions of medieval English government are a
  closed set, so rejecting them by name is legitimate, and rejecting is the
  conservative direction: it drops rows, never invents them.
* **Religious houses.** "The brethren of the hospital of St. John" is a house
  and etl.houses already has it.
* **A single officer.** "The bailiff of Bristol" is one man; "the bailiffs and
  good men of Bristol" is the town speaking, and only the second is kept.

Output is a PROPOSAL: ``data/aalt/collective_actors.csv``, machine rows at
status=proposed, curated rows preserved value for value. Nothing writes to
the corpus.

Usage:
    python3 -m etl.groups data/rolls_ocr_demo.db
    python3 -m etl.groups data/rolls_ocr_demo.db --verify 30
"""

from __future__ import annotations

import argparse
import re
import sqlite3
from collections import Counter
from functools import lru_cache

from etl import counties
from etl.db import connect as db_connect
from etl.houses import NAME_PATTERN, clean_name
from etl.io import log, upsert_decision_csv
from etl.locations import location_index
from etl.textnorm import collapse_ws, fold_name, slugify

GROUPS_CSV = "data/aalt/collective_actors.csv"
DECIDED_BY = "claude-opus-5"

FIELDS = ["key", "name", "collective", "subject", "kind", "county", "region",
          "place",
          "place_slug", "mentions", "entries", "first_year", "last_year",
          "confidence", "evidence", "example_entries", "status", "decided_by",
          "note"]


# ---------------------------------------------------------------------------
# The collective vocabulary
# ---------------------------------------------------------------------------
# Measured over the whole corpus, not imagined: each of these was counted
# before it was written down. The kind is what the group IS, and it decides
# nothing on its own: it is a label for a reader, and every row carries the
# phrase the roll actually printed.
#
#   townspeople  the borough or city acting as one body
#   countryfolk  the shire or the district acting as one body
#   community    the people of a place, where the roll does not say which of
#                the two it means ("the men of Bristol" names no shire and no
#                borough, so neither is claimed)
#   realm        the political community of the whole kingdom
#   trade        merchants and craft fellowships, English and foreign
#   seafaring    ports, ships and their crews
#   learning     the universities
#   estate       the tenants of a lord, a manor or a house
#   church       the clergy of a diocese or province
COLLECTIVES = {
    "men": "community", "good men": "townspeople",
    "probi homines": "townspeople",
    "burgesses": "townspeople", "burghers": "townspeople",
    "citizens": "townspeople", "commonalty": "townspeople",
    "commonalties": "townspeople", "community": "realm",
    "commons": "realm", "commune": "townspeople",
    "freemen": "townspeople", "inhabitants": "community",
    "dwellers": "community", "householders": "townspeople",
    "people": "community", "folk": "community",
    "merchants": "trade", "traders": "trade", "vintners": "trade",
    "drapers": "trade", "mercers": "trade", "goldsmiths": "trade",
    "butchers": "trade", "bakers": "trade", "fishmongers": "trade",
    "skinners": "trade", "tailors": "trade", "cordwainers": "trade",
    "dyers": "trade", "fullers": "trade", "tanners": "trade",
    "weavers": "trade", "smiths": "trade", "carpenters": "trade",
    "masons": "trade", "cutlers": "trade", "girdlers": "trade",
    "mariners": "seafaring", "sailors": "seafaring", "seamen": "seafaring",
    "shipmen": "seafaring", "fishermen": "seafaring",
    "shipowners": "seafaring", "shipmasters": "seafaring",
    "barons": "seafaring",        # only ever kept for the Cinque Ports
    "scholars": "learning", "masters and scholars": "learning",
    "chancellor and scholars": "learning", "university": "learning",
    "tenants": "estate", "villeins": "estate", "bondmen": "estate",
    "homagers": "estate", "customers": "estate",
    "clergy": "church", "prelates": "church", "parishioners": "church",
    "jurats": "townspeople", "knights": "community",
    "magnates": "realm", "nobles": "realm", "lepers": "townspeople",
    "poor": "townspeople",
}
# The town corporation speaks through its officers AND its commons together;
# a lone officer is one man and belongs to the office layer, not here.
COMPOUNDS = {
    "bailiffs and good men": "townspeople",
    "bailiffs and commonalty": "townspeople",
    "mayor and commonalty": "townspeople",
    "mayor and citizens": "townspeople",
    "mayor and bailiffs and commonalty": "townspeople",
    "mayor, bailiffs and commonalty": "townspeople",
    "mayor and good men": "townspeople",
    "bailiffs and burgesses": "townspeople",
    "bailiffs and men": "townspeople",
    "provost and jurats": "townspeople",
    "masters and mariners": "seafaring",
}

# The institutions of medieval English central government. A closed
# historical set, used only to REJECT: "the barons of the exchequer" is a
# court of law, and letting it through would make it the corpus's largest
# "community" by an order of magnitude.
GOVERNMENT_BODIES = frozenset({
    "exchequer", "chancery", "bench", "wardrobe", "household", "receipt",
    "chamber", "council", "parliament", "eyre", "assize", "justices",
    "chequer", "escheatry", "marshalsea", "admiralty", "mint",
})
# What a subject may be introduced by: "the men of THE TOWN OF Winchester".
# The container word is recorded, because it is the roll telling us what kind
# of place this is, and the county names then resolve through etl.counties.
CONTAINERS = {
    "town": "town", "towne": "town", "city": "town", "citie": "town",
    "borough": "town", "burgh": "town", "vill": "town", "village": "town",
    "port": "town", "manor": "manor", "honour": "lordship",
    "lordship": "lordship", "liberty": "lordship", "barony": "lordship",
    "county": "county", "shire": "county", "counties": "county",
    "isle": "isle", "island": "isle", "land": "realm", "realm": "realm",
    "kingdom": "realm", "duchy": "realm", "province": "province",
    "diocese": "province", "parts": "district", "district": "district",
    "hundred": "district", "wapentake": "district", "soke": "district",
    "marches": "district", "abbey": "house", "priory": "house",
    "hospital": "house", "society": "society", "societies": "society",
    "company": "society", "fellowship": "society", "guild": "society",
    "gild": "society",
}
# Subjects that are the realm itself rather than a named place.
_REALM_WORDS = {"realm", "land", "kingdom", "england", "the realm",
                "the land", "the kingdom"}

_COLLECTIVE_RE = "|".join(sorted(
    (re.escape(w) for w in list(COMPOUNDS) + list(COLLECTIVES)),
    key=len, reverse=True))
_CONTAINER_RE = "|".join(sorted((re.escape(w) for w in CONTAINERS),
                                key=len, reverse=True))
# "(the) <collective> of (the <container> of) <Subject>". Case-folded only on
# the fixed words: the subject is recognised by its capitals, and an
# IGNORECASE flag over the whole pattern silently swallows the next clause.
MENTION_RE = re.compile(
    r"\b(?i:the\s+)?(?P<collective>(?i:" + _COLLECTIVE_RE + r"))\s+(?i:of)\s+"
    r"(?:(?i:the\s+)?(?P<container>(?i:" + _CONTAINER_RE + r"))\s+(?i:of)\s+)?"
    r"(?i:the\s+)?(?P<subject>" + NAME_PATTERN + r")")
# The same phrase with no named subject at all: "the community of the realm",
# "the commons of the land". These are the political nation and have no place.
REALM_RE = re.compile(
    r"\b(?i:the\s+)?(?P<collective>(?i:" + _COLLECTIVE_RE + r"))\s+(?i:of)\s+"
    r"(?i:the)\s+(?P<subject>(?i:realm|land|kingdom))\b")

# A cheap gate before the expensive match. Four entries in five name no
# collective at all, and running the full pattern on them dominated the pass:
# this is the same alternation with none of the optional machinery after it.
_ANY_COLLECTIVE_RE = re.compile(r"\b(?i:" + _COLLECTIVE_RE + r")\b")

# The three-level uncertainty vocabulary the corpus already uses.
CONF_EXACT = "exact"
CONF_INFERRED = "inferred"
CONF_UNCERTAIN = "uncertain"

MIN_MENTIONS = 3


@lru_cache(maxsize=None)
def _is_shire(subject: str) -> bool:
    """Does the shire vocabulary know this name for certain?

    Cached: this is asked once per mention and there are ~120,000 of them,
    and counties.resolve does fuzzy work that dominated the whole pass.
    """
    return counties.resolve(subject)[1] == "exact"


def _kind(collective: str, container: str, subject: str) -> str:
    """What kind of body this is.

    The collective noun decides. Only where the noun itself says nothing
    (an unqualified "the men of X") does the roll's container word or a
    shire name settle it: burgesses are townspeople whatever the subject
    is called, and Southampton and Stafford are shire names as well as
    town names, which turned the burgesses of both into countryfolk."""
    base = COMPOUNDS.get(collective) or COLLECTIVES.get(collective, "")
    if subject.lower() in _REALM_WORDS:
        return "realm"
    if base and base != "community":
        return base
    kind = CONTAINERS.get(container, "")
    if kind == "county" or _is_shire(subject):
        return "countryfolk"
    if kind == "town":
        return "townspeople"
    if kind == "society":
        return "trade"
    if kind in ("manor", "lordship", "house"):
        return "estate"
    if kind == "province":
        return "church"
    return base


def group_mentions(text: str) -> list[dict]:
    """Every collective actor named in one entry's text.

    Pure: no database, no state, so each rule can be tested on one string."""
    out: list[dict] = []
    if not text or not _ANY_COLLECTIVE_RE.search(text):
        return out
    seen_spans: set = set()
    for m in REALM_RE.finditer(text):
        collective = collapse_ws(m.group("collective")).lower()
        out.append({"collective": collective, "container": "",
                    "subject": "the " + m.group("subject").lower(),
                    "kind": "realm", "start": m.start(), "end": m.end()})
        seen_spans.add(m.start())
    for m in MENTION_RE.finditer(text):
        if m.start() in seen_spans:
            continue
        collective = collapse_ws(m.group("collective")).lower()
        container = collapse_ws(m.group("container") or "").lower()
        subject = clean_name(m.group("subject"))
        if not subject:
            continue
        # a court is not a community
        if subject.lower() in GOVERNMENT_BODIES or container in GOVERNMENT_BODIES:
            continue
        # "barons" is a collective only at the Cinque Ports; everywhere else
        # it is a rank, and "the barons of the realm" is already caught above
        if collective == "barons" and "cinque" not in subject.lower():
            continue
        out.append({"collective": collective, "container": container,
                    "subject": subject,
                    "kind": _kind(collective, container, subject),
                    "start": m.start(), "end": m.end()})
    return out


def phrase(mention: dict) -> str:
    """The group as a reader would name it: "the men of Kent"."""
    return f"the {mention['collective']} of {mention['subject']}"


def group_key(mention: dict) -> str:
    return fold_name(mention["collective"] + "|" + mention["subject"])


# ---------------------------------------------------------------------------
# Corpus scan
# ---------------------------------------------------------------------------
class Group:
    __slots__ = ("key", "collective", "subjects", "kinds", "containers",
                 "entries", "mentions", "years", "examples")

    def __init__(self, key: str, collective: str):
        self.key = key
        self.collective = collective
        self.subjects: Counter = Counter()
        self.kinds: Counter = Counter()
        self.containers: Counter = Counter()
        self.entries: set = set()
        self.mentions = 0
        self.years: list = []
        self.examples: list = []


def scan_corpus(conn: sqlite3.Connection, quiet: bool = False) -> dict:
    """Every collective the entry text names, counted over the WHOLE corpus."""
    groups: dict[str, Group] = {}
    n_entries = n_mentions = n_hit = 0
    for eid, slug, year, text in conn.execute(
            "SELECT id, slug, year, entry_text FROM entries"):
        n_entries += 1
        hits = group_mentions(text)
        if hits:
            n_hit += 1
        for h in hits:
            key = group_key(h)
            if len(key) < 4:
                continue
            rec = groups.get(key)
            if rec is None:
                rec = groups[key] = Group(key, h["collective"])
            rec.subjects[h["subject"]] += 1
            rec.kinds[h["kind"]] += 1
            if h["container"]:
                rec.containers[h["container"]] += 1
            rec.entries.add(eid)
            rec.mentions += 1
            n_mentions += 1
            if year:
                rec.years.append(year)
            if len(rec.examples) < 3 and slug not in rec.examples:
                rec.examples.append(slug)
        if n_entries % 100000 == 0:
            log(f"groups: scanned {n_entries:,} entries", quiet)
    log(f"groups: {n_mentions:,} mentions in {n_hit:,} of {n_entries:,}"
        f" entries, {len(groups):,} distinct collectives", quiet)
    return groups


def link_places(conn: sqlite3.Connection, groups: dict,
                quiet: bool = False) -> dict:
    """A group's subject resolved to a place the corpus already holds, or to a
    county through the shared shire vocabulary. Nothing new is invented."""
    # Only the place's OWN canonical name counts here. The recorded spelling
    # variants are not safe for this: the corpus files "Scotland" as a variant
    # of St. Andrews and "Southwark" as a variant of Southwick in Wiltshire,
    # and "the men of Scotland" must not come out standing in Fife.
    names = {}
    owners: dict[str, set] = {}
    for lid, nm, county, slug in conn.execute(
            "SELECT id, canonical_name, county, slug FROM locations"):
        names[lid] = (nm, county, slug)
        owners.setdefault(collapse_ws(nm).strip(" .,").lower(), set()).add(lid)
    exact = {k: next(iter(v)) for k, v in owners.items() if len(v) == 1}
    out: dict[str, tuple] = {}
    for key, rec in groups.items():
        subject = rec.subjects.most_common(1)[0][0]
        lid = exact.get(collapse_ws(subject).strip(" .,").lower())
        if lid in names:
            out[key] = (lid, *names[lid])
    log(f"groups: {len(out):,} of {len(groups):,} collectives sit at a place"
        f" the corpus already holds", quiet)
    return out


def build_rows(groups: dict, places: dict,
               min_mentions: int = MIN_MENTIONS) -> list[dict]:
    rows = []
    for key, rec in sorted(groups.items(),
                           key=lambda kv: (-kv[1].mentions, kv[0])):
        if rec.mentions < min_mentions:
            continue
        subject = rec.subjects.most_common(1)[0][0]
        kind = rec.kinds.most_common(1)[0][0]
        place = places.get(key)
        # counties.resolve is a COUNTY normaliser, not a gazetteer: given a
        # subject that is not a shire it still answers, and answers wrongly
        # ("Bardi" -> Cardiganshire, "Hanse" -> Hampshire, "London" ->
        # Londonderry). Only its exact verdict is a county.
        named, how = counties.resolve(subject)
        county = named if how == "exact" else ""
        if not county and place:
            county = place[1] and place[2]
        region = counties.classify(subject)
        years = sorted(y for y in rec.years if y)
        evidence = [f"{rec.mentions} mentions in {len(rec.entries)} entries"]
        if rec.containers:
            evidence.append("the roll calls the subject a " + ", ".join(
                f"{c} x{n}" for c, n in rec.containers.most_common(3)))
        evidence.append(f"subject resolved to the place {place[1]}" if place
                        else "no place in the corpus carries this subject name")
        rows.append({
            "key": key, "name": f"the {rec.collective} of {subject}",
            "collective": rec.collective, "subject": subject, "kind": kind,
            "county": county or "",
            "region": region.realm if region else "",
            "place": place[1] if place else "",
            "place_slug": place[3] if place else "",
            "mentions": rec.mentions, "entries": len(rec.entries),
            "first_year": years[0] if years else "",
            "last_year": years[-1] if years else "",
            "confidence": (CONF_EXACT if rec.mentions >= 10 and
                           (place or county) else
                           CONF_INFERRED if rec.mentions >= 10 else
                           CONF_UNCERTAIN),
            "evidence": "; ".join(evidence),
            "example_entries": " ".join(rec.examples),
            "status": "proposed", "decided_by": DECIDED_BY, "note": "",
        })
    return rows


def group_slug(row: dict) -> str:
    return slugify(f"{row['collective']} of {row['subject']}")


# ---------------------------------------------------------------------------
# Optional materialisation. Never run against the read-only corpus.
# ---------------------------------------------------------------------------
def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        "CREATE TABLE IF NOT EXISTS collective_actors ("
        " id INTEGER PRIMARY KEY, slug TEXT UNIQUE, name TEXT NOT NULL,"
        " collective TEXT, subject TEXT, kind TEXT, county TEXT,"
        " location_id INTEGER, mention_count INTEGER DEFAULT 0,"
        " entry_count INTEGER DEFAULT 0, first_year INTEGER,"
        " last_year INTEGER, confidence TEXT, evidence TEXT,"
        " status TEXT DEFAULT 'proposed');"
        "CREATE INDEX IF NOT EXISTS ix_collectives_location"
        " ON collective_actors(location_id);")


def write_tables(conn: sqlite3.Connection, rows: list,
                 quiet: bool = False) -> int:
    """Materialise the CONFIRMED rows only."""
    ensure_schema(conn)
    keep = [r for r in rows if (r.get("status") or "").strip() == "confirmed"]
    conn.execute("DELETE FROM collective_actors")
    for r in keep:
        conn.execute(
            "INSERT OR REPLACE INTO collective_actors (slug, name, collective,"
            " subject, kind, county, location_id, mention_count, entry_count,"
            " first_year, last_year, confidence, evidence, status)"
            " VALUES (?,?,?,?,?,?,(SELECT id FROM locations WHERE slug=?),"
            " ?,?,?,?,?,?,'confirmed')",
            (group_slug(r), r["name"], r["collective"], r["subject"],
             r["kind"], r.get("county") or None, r.get("place_slug") or None,
             int(r.get("mentions") or 0), int(r.get("entries") or 0),
             r.get("first_year") or None, r.get("last_year") or None,
             r.get("confidence"), r.get("evidence")))
    conn.commit()
    log(f"groups: wrote {len(keep)} confirmed collectives"
        f" ({len(rows) - len(keep)} proposals waiting in the CSV)", quiet)
    return len(keep)


def verify_sample(conn: sqlite3.Connection, rows: list, n: int = 30,
                  seed: int = 20260806) -> list:
    """A random sample of proposals with the text that produced each."""
    import random
    picked = random.Random(seed).sample(rows, min(n, len(rows)))
    out = []
    for r in picked:
        slug = (r["example_entries"].split() or [""])[0]
        got = conn.execute("SELECT entry_text FROM entries WHERE slug=?",
                           (slug,)).fetchone()
        text = got[0] if got else ""
        context = ""
        for m in group_mentions(text):
            if group_key(m) == r["key"]:
                context = collapse_ws(text[max(0, m["start"] - 70):m["end"] + 70])
                break
        out.append({**r, "entry_slug": slug,
                    "context": context or collapse_ws(text[:220])})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("db")
    ap.add_argument("--csv", default=GROUPS_CSV)
    ap.add_argument("--min-mentions", type=int, default=MIN_MENTIONS)
    ap.add_argument("--verify", type=int, metavar="N", default=0)
    ap.add_argument("--seed", type=int, default=20260806)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    conn = db_connect(args.db, readonly=True)
    try:
        groups = scan_corpus(conn, args.quiet)
        places = link_places(conn, groups, args.quiet)
        rows = build_rows(groups, places, args.min_mentions)
        kinds = Counter(r["kind"] for r in rows)
        log(f"groups: {len(rows):,} collectives proposed"
            f" (>= {args.min_mentions} mentions): "
            + ", ".join(f"{n} {k}" for k, n in kinds.most_common()), args.quiet)
        added = upsert_decision_csv(args.csv, FIELDS, rows, key="key")
        log(f"groups: {added} new rows written to {args.csv}", args.quiet)
        for r in (verify_sample(conn, rows, args.verify, args.seed)
                  if args.verify else []):
            print(f"\n{r['name']} [{r['kind']}] county={r['county'] or '-'}"
                  f" place={r['place'] or '-'} mentions={r['mentions']}"
                  f" conf={r['confidence']}")
            print(f"  {r['entry_slug']}: ...{r['context']}...")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
