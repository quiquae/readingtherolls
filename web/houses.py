"""Religious houses from the rolls, surfaced on the place they stood at.

etl.houses reads the calendars' own text for every "abbot of X" / "priory of
X" mention and proposes one row per surviving spelling in
data/aalt/religious_houses.csv. etl.aalt.vch_link matches those rows against
what a Victoria County History volume prints about the same house, in
data/aalt/vch_house_links.csv. Both are curator decision files: the corpus's
own religious_houses table holds only what a human has confirmed, and today
that is nothing, so this module reads the proposals directly, the way a
reader is meant to be able to. What it shows is therefore always labelled
with this project's own three-word confidence vocabulary, exact / inferred /
uncertain, and never a score, so a reader can tell a name the printed General
Index confirms from one this pass only inferred from repetition.

One further step happens here, at display time, and nowhere in the ETL: the
rolls spell one house many ways ("Redyng abbey" / "Radynges abbey" /
"Reading abbey" are fourteen separate rows in the CSV for one Berkshire
abbey), and listing every spelling as if it were a separate institution would
be its own kind of dishonesty. etl.phonetic.skeleton, already trusted for the
same problem among surnames, folds the spelling noise within one kind of
house at one place; it is deliberately biased to under-merge (see its own
docstring), so two real houses of the same kind at the same place (Winchester
carries both St. Swithun's priory and its own Austin Friars) are never folded
into one.
"""
from __future__ import annotations

import re
from collections import defaultdict

from etl.phonetic import skeleton

from . import curate

RELIGIOUS_HOUSES_CSV = "religious_houses.csv"
VCH_HOUSE_LINKS_CSV = "vch_house_links.csv"

# This project's uncertainty vocabulary, always these three words, never a
# fourth and never a number. etl.houses.CONF_EXACT / CONF_INFERRED /
# CONF_UNCERTAIN is where they are decided; this dict only glosses them for a
# reader hovering the badge.
HOUSE_CONFIDENCE_HELP = {
    "exact": "The printed General Index files this house under its own"
             " headword: the name, kind and county are the editors' own.",
    "inferred": "Named repeatedly and consistently in the rolls, and"
                " resolved to a place already in the gazetteer.",
    "uncertain": "Named only a few times, with no printed index entry to"
                 " confirm it; the weakest of the three.",
}
_TIER_RANK = {"exact": 3, "inferred": 2, "uncertain": 1}

# vch_house_links.csv grades a match confirmed / probable / possible, the
# tier words etl.biography already uses for a join against a printed
# reference work. That is a different vocabulary from this project's own
# three words, so it is never printed here; it only decides which links are
# solid enough to cite at all. 'possible' means the name agrees and little
# else, which etl.aalt.vch_link's own docstring calls often two different
# houses (the friars of Oxford against Canterbury College), so it is never
# shown as somebody's source. confirmed and probable both require the shire
# to agree, or the kind and the place to agree with no shire on our side to
# test.
_LINK_TIERS_SHOWN = frozenset({"confirmed", "probable"})
_LINK_TIER_RANK = {"confirmed": 2, "probable": 1}

# Stripped before two names are compared for being the same house: saint
# markers and connectives carry no identity of their own (etl.aalt.vch_link
# strips the same words for the same reason), and the kind word is the
# column beside it, not part of what the house is called.
_NOISE_WORDS = frozenset({"st", "ss", "s", "saint", "the", "and", "of", "our",
                          "lady", "holy", "blessed", "virgin", "christ"})
_KIND_WORDS = frozenset({"abbey", "priory", "monastery", "nunnery", "minster",
                         "preceptory", "commandery", "hospital", "friary"})
_WORD_RE = re.compile(r"[A-Za-z']+")

# However many houses a place holds, all of them are read (a count must be a
# real count, never a limit); this is only how many the page opens with
# before a reader has to expand the rest, the same "+N more" the offices
# section above it already uses.
SHOWN_UNEXPANDED = 5


def _core_skeleton(name: str) -> str:
    """The house's own name, phonetically folded, ignoring its place tail,
    dedication markers and kind word.

    "St. Swithun, Winchester" and "St. Swithin, Winchester" fold to the same
    key; "St. Mary, Winchester" and "Hyde abbey" do not, because 'mary' and
    'hyde' are different words however their spelling drifts. A bare
    site-name ("Redyng abbey") is folded the same way, on its own first
    significant word."""
    head = (name or "").split(",")[0]
    words = [w.lower() for w in _WORD_RE.findall(head)]
    significant = [w for w in words if w not in _NOISE_WORDS
                   and w not in _KIND_WORDS]
    if not significant:
        significant = words
    return skeleton(significant[0]) if significant else ""


def _representative(rows: list[dict]) -> dict:
    """Which of a group's spellings speaks for it: the best-evidenced row,
    the printed index's own spelling beating a merely repeated one, and the
    most-mentioned breaking any tie."""
    return max(rows, key=lambda r: (_TIER_RANK.get(r.get("confidence"), 0),
                                    int(r.get("mentions") or 0)))


def _rolls_order(rows: list[dict]) -> str:
    """The order the rolls themselves name for this house, if any row in the
    group carries one. etl.houses only ever sets this on repeated, agreeing
    evidence (ORDER_MIN_OBSERVATIONS, ORDER_MIN_SHARE), so it is not
    re-graded here."""
    named = [r for r in rows if (r.get("order") or "").strip()]
    return _representative(named)["order"].strip() if named else ""


def _best_link(keys: set, links_by_key: dict) -> dict | None:
    """The strongest citable printed source among a group's spellings, or
    None where none reaches confirmed or probable."""
    candidates = [links_by_key[k] for k in keys if k in links_by_key]
    candidates = [c for c in candidates
                 if c.get("confidence") in _LINK_TIERS_SHOWN]
    if not candidates:
        return None
    candidates.sort(key=lambda c: (-_LINK_TIER_RANK[c["confidence"]],
                                   -int(c.get("house_mentions") or 0)))
    return candidates[0]


# How many of the entries behind a row it can actually name. etl.houses stops
# collecting at three per spelling, so this is a sample and never the whole.
EXAMPLES_SHOWN = 3


def _examples(rows: list[dict]) -> list:
    """Entries this house was actually read from, in slug form.

    "we always need a source" (2026-08-11), on a row that stated a kind, a
    count and a year and gave a reader no way to reach one entry behind any of
    them. The row's only link was a Victoria County History volume, which is
    somebody else's book rather than the record the numbers were read off.

    THESE ARE EXACT AND THEY ARE NOT ALL OF THEM, and the difference is the
    whole reason the count above them is not itself the link. A search cannot
    stand in for the missing set: measured on Westderham abbey, whose 48
    mentions fall in 47 entries, a phrase search for the house's own name
    returns 20 and an OR over the head-forms the rolls actually use ("abbot of
    Westderham", "abbey of Westderham") returns 32. The rolls spell the name
    more ways than the printed index does, and the ETL folds those spellings
    where a search cannot. A count that opens two thirds of itself is worse
    than a count that opens three entries and says so.

    The fix belongs upstream: etl.houses keeps at most three examples per
    spelling, records no entry at all against first_year or last_year, and
    never populates the house_entries junction it declares (write_tables
    materialises confirmed rows only, and none is confirmed). Once the entries
    behind a house are recorded, the count becomes the link, the way
    macros.life_count does it everywhere else."""
    out: list = []
    for r in rows:
        for slug in (r.get("example_entries") or "").split():
            if slug not in out:
                out.append(slug)
    return out[:EXAMPLES_SHOWN]


def _year_span(rows: list[dict]) -> tuple:
    years = []
    for r in rows:
        for field in ("first_year", "last_year"):
            v = (r.get(field) or "").strip()
            if v.isdigit():
                years.append(int(v))
    return (min(years), max(years)) if years else (None, None)


def _group_row(kind: str, rows: list[dict], links_by_key: dict) -> dict:
    rep = _representative(rows)
    order = _rolls_order(rows)
    order_source = "rolls" if order else ""
    link = _best_link({r.get("key", "") for r in rows}, links_by_key)
    if not order and link and (link.get("proposed_order") or "").strip():
        order, order_source = link["proposed_order"].strip(), "vch"
    first_year, last_year = _year_span(rows)
    alt = sorted({r["name"] for r in rows if r.get("name")
                 and r["name"] != rep["name"]})
    return {
        "name": rep["name"], "kind": kind,
        "order": order, "order_source": order_source,
        "confidence": rep.get("confidence") or "uncertain",
        "mentions": sum(int(r.get("mentions") or 0) for r in rows),
        "entries": sum(int(r.get("entries") or 0) for r in rows),
        "first_year": first_year, "last_year": last_year,
        "n_spellings": len(rows), "alt_spellings": alt,
        # Entries this house was read from: a sample, exactly true, and the
        # only thing the proposals record that a reader can click.
        "examples": _examples(rows),
        # The kind is dropped where the name already ends in it: "Westderham
        # abbey" carried a second line reading "abbey", which is where the
        # owner's "abbey house: exact 3 times, 1318" came from. It survives
        # where it adds a fact, as on "St. Mary, York".
        "kind_shown": "" if (rep["name"] or "").lower().rstrip(" .").endswith(
            (kind or "\0").lower()) else kind,
        "source": {
            "name": link.get("vch_name") or "",
            "volume": link.get("vch_volume") or "",
            "url": link.get("vch_page_url") or "",
        } if link else None,
    }


def houses_at_place(place_slug: str) -> list[dict]:
    """Every religious house data/aalt/religious_houses.csv resolves to this
    place, one row per house rather than per surviving spelling, sorted by
    how often the rolls name it.

    Reads two decision CSVs directly rather than the corpus's own
    religious_houses/house_entries tables, because those hold only rows a
    human has confirmed and today that is none of them (machine proposes,
    human disposes: etl.houses.write_tables keeps only status=confirmed).
    What is shown here is the proposal itself, honestly tiered, not an
    application of it."""
    if not place_slug:
        return []
    _, house_rows = curate.read_rows(
        str(curate.decisions_dir() / RELIGIOUS_HOUSES_CSV))
    here = [r for r in house_rows
           if (r.get("place_slug") or "").strip() == place_slug]
    if not here:
        return []
    _, link_rows = curate.read_rows(
        str(curate.decisions_dir() / VCH_HOUSE_LINKS_CSV))
    links_by_key = {r["house_key"]: r for r in link_rows
                   if r.get("house_key")}
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in here:
        groups[(r.get("kind") or "",
               _core_skeleton(r.get("name") or ""))].append(r)
    out = [_group_row(kind, rows, links_by_key)
          for (kind, _sk), rows in groups.items()]
    out.sort(key=lambda g: (-g["mentions"], g["name"]))
    return out
