"""The offices and places an entry names, linked where its own words stand.

The owner, 10 December 2026: "Concurrent mandate to the prior of Dunstaple"
should link to the prior of Dunstaple's page. No entry page linked an office
or a place named in its text: the corpus records them (entry_title_holders,
office_grants, entry_places) without offsets, so each is placed here with
etl.mentions.locate, the placement the mentions layer uses (longest first,
whole words, no overlap). People stay in "People named": linked in the text
as well, a person would be offered twice in two wordings
(test_one_link_per_destination).

Offices first, so "prior of Dunstaple" is one link and its place is not cut
out of it. One link per destination, at its first placed occurrence.

A PLACE IS LINKED ONLY WHERE ITS WORDS ARE THE PLACE. On 400 random counted
entries, 580 place links before the rules below; by eye most of the wrong
ones were a month ("March" the town took 11,916 text links), a county ("co.
Salop" sent to Shrewsbury), a surname ("Gilbert de Clare", "Robert
Lincoln"), a title ("earl of Arundel", "canon of Florence") or a record that
is no place ("Promise", "Commitment", "Edward II"). So a place is not linked:

- where it is the entry's place of issue: the margin links that;
- where its words are a month (etl.dates.month_number);
- where it is a county's name, or follows "co." or "county of";
- after a surname particle (etl.nameparts) or straight after a capitalised
  word;
- after "<title> of", the title words being the offices table's own;
- where a capitalised word follows: "Staunton St. Quintin" is not Staunton;
- where the text names its county and the record's is another: "Milton,
  co. Northampton" is not the Milton of Buckinghamshire;
- where the record has neither a county nor a point.

Then, on 400 other random counted entries: 69 office links and 131 place
links. By eye 13 of 15 office links name their office (2 a generic "prior
of St. Mary") and 28 of 30 place links their place; the 2 wrong were Milton
and Kirkham in another county, which the county rule then refused, and
nothing else (129 place links). 0.2 ms an entry (p95 0.6).
"""
from __future__ import annotations

import re
import sqlite3


from etl.dates import month_number
from etl.mentions import locate
from etl.nameparts import PARTICLE_TOKENS
from etl.placeaudit import county_key

from .db import memo_whole_corpus

# A surname's particles. "of" is not one here: "citizens of Carlisle" names
# the place.
_SURNAME_PARTICLES = PARTICLE_TOKENS - {"of"}
_NAME_GOES_ON = re.compile(r" [A-Z]")
_ITS_COUNTY = re.compile(r",?\s*(?:co\.|county of)\s*([A-Z][A-Za-z.']+)")


def _rows(conn, sql: str, args=()) -> list:
    try:
        return conn.execute(sql, args).fetchall()
    except sqlite3.OperationalError:      # a corpus built before the layer
        return []


def _vocab(conn) -> tuple[set, set]:
    """The offices table's title words (and plurals), and the county names."""
    def compute():
        titles = {(r[0] or "").strip().lower()
                  for r in _rows(conn, "SELECT DISTINCT title FROM offices")}
        counties = {(r[0] or "").strip().lower()
                    for r in _rows(conn, "SELECT DISTINCT county FROM locations")}
        return [sorted(titles - {""}), sorted(counties - {""})]
    titles, counties = memo_whole_corpus(conn, ("inline_vocab",), compute)
    return set(titles) | {t + "s" for t in titles}, set(counties)


def not_the_place(text: str, a: int, b: int, name: str, county: str | None,
                  titles: set, counties: set) -> str | None:
    """Why the words at text[a:b] are not the place called `name` in
    `county`, or None."""
    if month_number(text[a:b]) is not None:
        return "a month"
    if text[a:b].lower() in counties or (name or "").lower() in counties:
        return "a county"
    words = text[max(0, a - 60):a].split()
    prev = words[-1].lower() if words else ""
    if prev in ("co.", "co") or " ".join(words[-2:]).lower() in (
            "county of", "counties of"):
        return "a county"
    if prev in _SURNAME_PARTICLES:
        return "a surname"
    if (words and text[a - 1:a] == " " and words[-1][:1].isupper()
            and words[-1][-1:].isalpha()):
        return "a surname"
    if prev == "of" and len(words) >= 2 and words[-2].lower().strip(",") in titles:
        return "a title"
    if _NAME_GOES_ON.match(text[b:b + 2]):
        return "a longer name"
    said = _ITS_COUNTY.match(text, b)
    if said and county:
        printed, ours = county_key(said.group(1)), county_key(county)
        if printed and ours and printed != ours:
            return "another county"
    return None


def _entry_forms(conn, entry_id: int, place_of_issue=None):
    """This entry's offices and places, as (office forms, office slugs,
    place forms, places): looked up once, located in any of its texts."""
    oslug, osurf = {}, []
    for title, oid, slug in _rows(
            conn, "SELECT x.title, x.office_id, o.slug FROM entry_title_holders x"
                  " JOIN offices o ON o.id = x.office_id WHERE x.entry_id = ?",
            (entry_id,)):
        oslug[oid] = slug
        if title:
            osurf.append((title, oid))
    for oid, slug, name, aka in _rows(
            conn, "SELECT o.id, o.slug, o.canonical_name, o.also_known_as"
                  " FROM office_grants g JOIN offices o ON o.id = g.office_id"
                  " WHERE g.entry_id = ?", (entry_id,)):
        oslug[oid] = slug
        osurf += [(s.strip(), oid) for s in [name, *(aka or "").split(";")]
                  if s and s.strip()]
    places = {lid: (slug, name, county) for lid, slug, name, county in _rows(
        conn, "SELECT l.id, l.slug, l.canonical_name, l.county FROM entry_places ep"
              " JOIN locations l ON l.id = ep.location_id"
              " WHERE ep.entry_id = ? AND l.id IS NOT ?"
              " AND ((l.county IS NOT NULL AND l.county <> '')"
              "      OR l.latitude IS NOT NULL)", (entry_id, place_of_issue))}
    pforms = []
    if places:
        pforms = [(name, lid) for lid, (_, name, _) in places.items() if name]
        q = ",".join("?" * len(places))
        pforms += [(v, lid) for lid, v in _rows(
            conn, f"SELECT location_id, variant_name FROM location_variants"
                  f" WHERE location_id IN ({q})", list(places)) if v]
    return osurf, oslug, pforms, places


def _links_in(conn, text: str, forms) -> list[dict]:
    """Every office and place link `forms` finds in one text, in text order."""
    osurf, oslug, pforms, places = forms
    links, taken = [], []
    for a, b, _, oid in locate(text, osurf):
        taken.append((a, b))
        links.append(dict(start=a, end=b, surface=text[a:b],
                          href=f"/office/{oslug[oid]}"))
    if pforms:
        titles, counties = _vocab(conn)
        for a, b, _, lid in locate(text, pforms):
            if any(a < y and x < b for x, y in taken):
                continue
            _, name, county = places[lid]
            if not_the_place(text, a, b, name, county, titles, counties):
                continue
            links.append(dict(start=a, end=b, surface=text[a:b],
                              href=f"/place/{places[lid][0]}"))
    links.sort(key=lambda d: d["start"])
    return links


def inline_candidates(conn, entry_id: int, text: str, place_of_issue=None) -> list[dict]:
    """Every office and place link found in the text, in text order, before
    a second link to a destination is dropped."""
    if not text:
        return []
    return _links_in(conn, text, _entry_forms(conn, entry_id, place_of_issue))


def first_of_each(links: list[dict]) -> list[dict]:
    """The first link to each destination: a page words each one way
    (test_one_link_per_destination)."""
    first, seen = [], set()
    for d in links:
        if d["href"] not in seen:
            seen.add(d["href"])
            first.append(d)
    return first


def inline_links(conn, entry_id: int, text: str, place_of_issue=None) -> list[dict]:
    """[{start, end, surface, href}] in text order, for reading.mark_reading."""
    return first_of_each(inline_candidates(conn, entry_id, text, place_of_issue))


def marked_acts(text: str, items, candidates, spans=(), corrections=()) -> list:
    """Each act of an entry of several, folded, corrected and linked, or None
    for an act whose text is not the reading's own at its offsets (the page
    then folds it by literal and links nothing; 269 of 77,735 acts on 12
    December 2026).

    Everything is the reading's, split by the acts' offsets: the links found
    over the whole reading (an act opening "Lincoln to Thomas" after
    "Axiholme co." names the county, as the reading reads it), the furniture
    spans and the corrections it marks. A link touching either is dropped
    before a destination's first link is chosen, so a later act keeps it."""
    from .reading import fixed_marks, links_clear_of, mark_act
    fixed = fixed_marks(text, spans, corrections)
    clear = links_clear_of(candidates, fixed)
    out, seen = [], set()
    for it in items:
        a, b, t = it["char_start"], it["char_end"], it["item_text"] or ""
        if a is None or b is None or not (0 <= a <= b <= len(text)) \
                or text[a:b] != t:
            out.append(None)
            continue
        marks = [(max(x, a) - a, min(y, b) - a, None) for x, y, now in fixed
                 if now is None and x < b and a < y]
        marks += [(x - a, y - a, now) for x, y, now in fixed
                  if now is not None and a <= x and y <= b]
        keep = []
        for d in clear:
            if a <= d["start"] and d["end"] <= b and d["href"] not in seen:
                seen.add(d["href"])
                keep.append(dict(d, start=d["start"] - a, end=d["end"] - a))
        out.append(mark_act(t, marks, keep))
    return out
