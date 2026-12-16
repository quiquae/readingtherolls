"""The editors' own index tags, taken whole, and the five tests that shape them.

Every printed volume ends in a General Index its editor compiled, and every
line of it cites pages. Those citations are the only subject tagging of this
corpus made by people who had read the rolls, and this module's job is to hand
back as much of it as can be resolved, in the editors' own words.

WHAT IT REPLACED, AND WHY THAT WAS WRONG

The first version of this file took its vocabulary from etl/subjectvocab.py's
923 case-tested terms. That gate is a good instrument for a different question
("is this string a common noun") and it was throwing away most of the editors'
tagging to answer it: Cinque Ports, Holy Land, Gascony, the Wardrobe and the
Council all fail a lower-case test, because the calendar capitalises them, and
they are unmistakably subject heads. 579 terms reached 64,028 entries, 9.2% of
the corpus. Taking the citations whole reaches 13,715 heads and 164,814
entries, which is 23.8%.

FIVE TESTS, EACH A PROPORTION OR A LIST THE CORPUS ALREADY OWNS

A head is refused only when something says it is a PERSON or a PLACE, because
those two have their own layers on the page and the site draws one picture of
a thing once. Nothing is refused for being obscure.

1. A person, measured. Of a head's index records, what share carry a forename.
   The rolls answer with a gap wide enough to put a threshold in:

       broun     90%  fraunceys 90%  elys 87%  blount 79%  lacy 78%
       melton    67%  butler    67%  dalderby 63%
       ---------------------------------------------- 55%
       forest    51%  bench     47%  calais 44%  wales 37%  chancery 33%
       exchequer 32%  wardrobe  26%  council 24%  cinque ports 18%

   Our own `persons` table cannot be used for this and was: it reads Bench,
   Wardrobe, Chancellor, Council, Forest, Wales and France as families and was
   killing 60,679 citations with them.

2. A place, measured the same way: what share of its records the editors
   qualified with a COUNTY, which is their own way of writing "this is a
   place".

3. A place, named. The gazetteer, and the 3,045 county names the editors
   themselves write in the county column, which is what separates Suffolk,
   Wilts, Hants and Norf from Exchequer and Wool.

4. A person, on two witnesses. Our own `persons` table vetoes a head only
   when the editors ALSO give it a forename sometimes (see
   MAX_SURNAME_FORENAME_SHARE). The table alone reads Bench, Wardrobe,
   Chancellor, Council and France as families; without it, Beauchamp,
   Mortimer, Boteler and Cameys arrive as subjects. Neither list is right
   alone, so they have to agree.

5. Printed by two volumes. A real head is a habit several editors share; a
   misreading is one volume's accident. This is the only test that refuses a
   head for want of evidence, and it costs 47,529 heads, which is the price
   of not shipping 'Netiiwikoobert' as a tag.

WHAT STILL GETS THROUGH, said plainly: a systematic OCR error repeats across
volumes and so survives test 4. 'Treland' for Ireland is printed by 35 of them.
That is what the decisions file is for, and why every head is in it with its
counts rather than only the ones we doubt.

HIERARCHY, ONLY WHERE THE EDITORS WROTE ONE

They did not write a category system, which is a measurement and not an
opinion: their page references put few pairs of heads on a shared page,
the median head is cited on 5, and the subheads they print are act formulas
("grants of", "statute of"). What they did write is the occasional "Adrian IV.
See Popes", one head filed under another. Those are kept, as `kind=head` and
`filed_under`, and nothing deeper is invented on top of them.

    python3 -m etl.subjectcats --db data/rolls.db
    python3 -m etl.subjectcats --db data/rolls.db --show Murage
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import os
import sys

from etl.db import connect as db_connect, table_exists
from etl.phonetic import skeleton
from etl.subjectvocab import display_form, head_shape_reason, normalize_head
from etl.textnorm import fold_name, misreading_of

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "aalt", "subject_categories.csv")
COLS = ["term", "kind", "index_volumes", "index_records", "citations",
        "entries", "forename_share", "county_share", "filed_under",
        "partners", "spellings", "status", "decided_by", "note"]
DECIDED_BY = "etl.subjectcats"

# Above this share of a head's records carrying a forename, the editors are
# indexing a family. The gap either side is wide (see the module docstring)
# so the exact figure is not delicate.
MAX_FORENAME_SHARE = 0.55
# The editors' own way of writing "this is a place", at the same kind of
# threshold and for the same reason.
MAX_COUNTY_SHARE = 0.30
# Our own persons table may veto a head, but only when the editors themselves
# sometimes give it a forename. Alone it reads Bench, Wardrobe, Chancellor,
# Council, Wales and France as families and killed 60,679 citations with them;
# alone it is also the only thing that keeps Beauchamp, Mortimer and Boteler
# out of a subject list. So the two have to agree, and the forename share is
# the editors' half of that agreement.
MAX_SURNAME_FORENAME_SHARE = 0.25
# A head two editors printed is a habit; one volume's is an accident.
MIN_VOLUMES = 2
# Co-citation worth reporting: enough shared pages to test, beating what the
# two heads' own frequencies would give anyway.
MIN_SHARED_PAGES = 8
MIN_PARTNER_LIFT = 3.0


def _person_names(conn) -> set:
    """Surnames our own extraction already recognised. A prior, never a
    verdict: see MAX_SURNAME_FORENAME_SHARE."""
    return {(r[0] or "").strip().lower() for r in conn.execute(
        "SELECT surname FROM persons WHERE COALESCE(surname,'') <> ''")}


def _place_names(conn) -> tuple[set, set]:
    """(gazetteer forms, the county names the editors write themselves)."""
    places = {fold_name(r[0]) for r in conn.execute(
        "SELECT canonical_name FROM locations")}
    if table_exists(conn, "location_variants"):
        places |= {fold_name(r[0]) for r in conn.execute(
            "SELECT variant_name FROM location_variants")}
    counties = {fold_name(r[0]) for r in conn.execute(
        "SELECT DISTINCT county FROM printed_index"
        " WHERE COALESCE(county,'') <> ''")}
    return places, counties


def index_heads(conn) -> dict:
    """Every headword the printed indexes carry, with what they say about it.

    One pass over printed_index. `cites` is the set of (volume, printed page)
    the editors sent a reader to, which is the tagging itself."""
    heads: dict = {}
    for vol, head, forename, county, refs in conn.execute(
            "SELECT volume_ia_id, headword, forename, county, page_refs"
            " FROM printed_index"):
        surface = normalize_head(head)
        key = surface.lower()
        if not key:
            continue
        h = heads.get(key)
        if h is None:
            h = heads[key] = {"records": 0, "forename": 0, "county": 0,
                              "volumes": set(), "forms": collections.Counter(),
                              "cites": set()}
        h["records"] += 1
        h["volumes"].add(vol)
        h["forms"][surface] += 1
        if (forename or "").strip():
            h["forename"] += 1
        if (county or "").strip():
            h["county"] += 1
        try:
            pages = json.loads(refs or "[]")
        except (ValueError, TypeError):
            continue                      # a page-ref list the scan mangled
        for p in pages:
            if isinstance(p, int):
                h["cites"].add((vol, p))
    return heads


def refusal(key: str, h: dict, places: set, counties: set,
            surnames: set = frozenset()) -> str | None:
    """Why this head is not a subject tag, or None. Cheapest test first, and
    every one of them named in the words a curator would use."""
    shape = head_shape_reason(key)
    if shape:
        return "the string is not a usable head"
    folded = fold_name(key)
    if h["records"] and h["forename"] / h["records"] >= MAX_FORENAME_SHARE:
        return "a person: the editors give it a forename"
    if h["records"] and h["county"] / h["records"] >= MAX_COUNTY_SHARE:
        return "a place: the editors give it a county"
    if folded in counties:
        return "a county the editors name elsewhere"
    if folded in places:
        return "a place: the gazetteer holds it"
    if ((key in surnames or key.split()[0] in surnames)
            and h["records"]
            and h["forename"] / h["records"] >= MAX_SURNAME_FORENAME_SHARE):
        return "a person: our surname list and the editors agree"
    if len(h["volumes"]) < MIN_VOLUMES:
        return "one volume only, so a misreading not a habit"
    return None


def see_links(conn) -> dict:
    """{target -> the DISSIMILAR heads the editors sent to it}.

    Dissimilar is the point: 67,745 of the 123,658 `see` lines normalise a
    spelling (Abberburi -> Adderbury) and say nothing about subject. What
    survives is "Adrian IV. See Popes", one head filed under another."""
    sources: dict = collections.defaultdict(set)
    for head, see in conn.execute(
            "SELECT headword, see FROM printed_index"
            " WHERE COALESCE(see,'') <> ''"):
        a, b = normalize_head(head), normalize_head(see)
        if not a or not b:
            continue
        fa, fb = fold_name(a), fold_name(b)
        if fa == fb or misreading_of(fa, fb) or skeleton(a) == skeleton(b):
            continue
        sources[b.lower()].add(a.lower())
    return dict(sources)


def partners(cites: dict) -> dict:
    """{head -> [(partner, shared pages, lift)]}, the editors' co-citation.

    A lift and not a count: common heads sit on many pages anyway, so what
    means something is two heads sharing pages far more often than their own
    frequencies would produce. Reported as related, never as a parent, because
    a printed page is six entries wide and cannot carry a hierarchy."""
    pages: dict = collections.defaultdict(set)
    for term, ps in cites.items():
        for p in ps:
            pages[p].add(term)
    total = len(pages)
    shared: collections.Counter = collections.Counter()
    for here in pages.values():
        if len(here) < 2:
            continue
        ordered = sorted(here)
        for i, a in enumerate(ordered):
            for b in ordered[i + 1:]:
                shared[(a, b)] += 1
    out: dict = collections.defaultdict(list)
    for (a, b), n in shared.items():
        if n < MIN_SHARED_PAGES or not total:
            continue
        expected = len(cites[a]) * len(cites[b]) / total
        lift = (n / expected) if expected else 0.0
        if lift >= MIN_PARTNER_LIFT:
            out[a].append((b, n, lift))
            out[b].append((a, n, lift))
    return {k: sorted(v, key=lambda t: -t[2]) for k, v in out.items()}


def spelling_links(conn) -> list:
    """The editors' own SPELLING normalisations, as pairs.

    The other half of the `see` lines, and the half a subject vocabulary needs
    most: 67,745 of the 123,658 are an editor saying two strings are one thing
    ("Abberburi. See Adderbury"). ``see_links`` discards these to find
    classification; this keeps exactly what that discards."""
    out = []
    for head, see in conn.execute(
            "SELECT headword, see FROM printed_index"
            " WHERE COALESCE(see,'') <> ''"):
        a, b = normalize_head(head), normalize_head(see)
        if not a or not b:
            continue
        fa, fb = fold_name(a), fold_name(b)
        if fa == fb or misreading_of(fa, fb) or skeleton(a) == skeleton(b):
            out.append((a.lower(), b.lower()))
    return out


def fold_variants(kept: dict, links: list) -> dict:
    """{head -> the one head it should be tagged as}, on the editors' word only.

    Different editors spell a head differently and a scan spells it worse
    again, so one subject arrives as several heads and a reader filtering on
    one of them loses the rest. That is the problem. This is the half of it
    that can be solved without guessing.

    THE ONLY EVIDENCE ADMITTED HERE IS AN EDITOR'S OWN CROSS-REFERENCE. A
    string test does not fold anything, and the reason is a bug this project
    paid for in `etl/people.py`: a phonetic skeleton is for BLOCKING, never
    for DECIDING. "Wheston. See Whetstone." skeletonises onto "Weston" and
    welded two families together. `etl/placesuspensions.py` states the same
    order of evidence and states it first: the printed indexes beat any string
    rule outright, and the string "proposes a candidate; it does not choose
    between two".

    So the pairs a string test can see and an editor never wrote are not
    merged here at all. They go to `etl/subjectsim.py`, which already weighs
    exactly those three channels and writes them to subject_similar.csv for a
    human, and which exists so that this module does not grow a third copy of
    that judgement.

    The surviving form is the one the most VOLUMES print: the spelling the
    editors agreed on, not the one a single long index repeated. Union-find,
    so a chain of cross-references lands on one head rather than on each
    other."""
    parent: dict = {k: k for k in kept}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in links:
        if a in parent and b in parent:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb
    groups: dict = collections.defaultdict(list)
    for k in kept:
        groups[find(k)].append(k)
    out = {}
    for members in groups.values():
        best = max(members, key=lambda k: (len(kept[k]["volumes"]),
                                           len(kept[k]["cites"]), -len(k)))
        for k in members:
            out[k] = best
    return out


def page_entries(conn) -> dict:
    """{(volume ia id, printed page) -> [entry ids]}. Only scanned volumes
    carry an ia id, and only those can be lined up with a printed index."""
    out: dict = collections.defaultdict(list)
    for code, eid, page in conn.execute(
            "SELECT v.volume_code, e.id, e.page_number FROM entries e"
            " JOIN volumes v ON v.id = e.volume_id"
            " WHERE e.page_number IS NOT NULL AND v.volume_code LIKE '%/ia_%'"):
        out[(code.split("/ia_", 1)[1], page)].append(eid)
    return dict(out)


def derive(conn, quiet: bool = True) -> tuple[list, collections.Counter]:
    """(one row per head the editors tag with, why the rest were refused)."""
    heads = index_heads(conn)
    places, counties = _place_names(conn)
    surnames = _person_names(conn)
    refused: collections.Counter = collections.Counter()
    kept = {}
    for key, h in heads.items():
        why = refusal(key, h, places, counties, surnames)
        if why:
            refused[why] += 1
        else:
            kept[key] = h
    pages = page_entries(conn)
    sources = see_links(conn)
    # Fold the spellings together BEFORE anything is counted, so a head's
    # volumes, citations and reach are the subject's and not one spelling's.
    canon = fold_variants(kept, spelling_links(conn))
    merged: dict = {}
    for key, h in kept.items():
        c = canon[key]
        m = merged.get(c)
        if m is None:
            m = merged[c] = {"records": 0, "forename": 0, "county": 0,
                             "volumes": set(), "forms": collections.Counter(),
                             "cites": set(), "spellings": set()}
        m["records"] += h["records"]
        m["forename"] += h["forename"]
        m["county"] += h["county"]
        m["volumes"] |= h["volumes"]
        m["forms"] += h["forms"]
        m["cites"] |= h["cites"]
        if key != c:
            m["spellings"].add(key)
    refused["folded onto another spelling of the same head"] = (
        len(kept) - len(merged))
    near = partners({k: h["cites"] for k, h in merged.items()})
    under: dict = collections.defaultdict(list)
    for target, srcs in sources.items():
        t = canon.get(target)
        if t in merged:
            for s in srcs:
                if canon.get(s) in merged:
                    under[canon[s]].append(t)
    rows = []
    for key, h in merged.items():
        term = display_form(h["forms"]) or key
        reach = {e for c in h["cites"] for e in pages.get(c, ())}
        srcs = {s for s in sources.get(key, set())}
        rows.append({
            "term": term,
            "kind": "head" if srcs else "term",
            "index_volumes": len(h["volumes"]),
            "index_records": h["records"],
            "citations": len(h["cites"]),
            "entries": len(reach),
            "forename_share": f"{h['forename'] / h['records']:.2f}",
            "county_share": f"{h['county'] / h['records']:.2f}",
            "filed_under": " | ".join(sorted(
                {display_form(merged[u]["forms"]) or u
                 for u in set(under.get(key, ())) if u in merged})[:4]),
            "partners": " | ".join(
                display_form(merged[b]["forms"]) or b
                for b, _n, _l in near.get(key, ())[:6]),
            "spellings": " | ".join(sorted(h["spellings"])[:6]),
            "status": "proposed", "decided_by": DECIDED_BY,
            "note": _note(h, len(reach), srcs),
        })
    rows.sort(key=lambda r: (-r["entries"], r["term"].lower()))
    if not quiet:
        print(f"subjectcats: {len(rows)} heads the editors tag with,"
              f" {sum(r['entries'] for r in rows)} head/entry pairs",
              file=sys.stderr)
    return rows, refused


def _note(h: dict, reach: int, srcs: set) -> str:
    """One line, carrying the fact a curator would decide on."""
    if h["spellings"]:
        return (f"{len(h['spellings'])} other spelling(s) folded onto it;"
                f" {len(h['volumes'])} volumes, {reach} entries")
    if srcs:
        return (f"{len(srcs)} other head(s) filed under it by the editors;"
                f" cited in {len(h['volumes'])} volumes")
    if len(h["volumes"]) == MIN_VOLUMES:
        return (f"printed by {MIN_VOLUMES} volumes only, so a shared"
                f" misreading would look like this; reaches {reach} entries")
    return f"cited in {len(h['volumes'])} volumes, reaching {reach} entries"


def load(path: str = OUT, kinds=("head", "term")) -> dict:
    """{term lower-cased -> row}, minus anything a curator rejected.

    A missing file is an empty vocabulary and not an error, so a caller that
    has not run the derivation tags nothing rather than guessing."""
    if not os.path.exists(path):
        return {}
    out = {}
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            term = (r.get("term") or "").strip()
            if not (term and r.get("kind") in kinds
                    and (r.get("status") or "").strip() != "rejected"):
                continue
            out[term.lower()] = r
            # Every spelling the fold collapsed answers to the surviving head,
            # so a caller looking up what the index actually printed finds it.
            for spelling in (r.get("spellings") or "").split("|"):
                spelling = spelling.strip().lower()
                if spelling and spelling not in out:
                    out[spelling] = r
    return out


def write(rows: list, path: str = OUT) -> int:
    """Keep a curator's verdict; the derivation may correct only its own."""
    from etl.io import upsert_decision_csv
    return upsert_decision_csv(path, COLS, rows, "term")


def print_report(rows: list, refused: collections.Counter, show: int = 30,
                 out=sys.stdout) -> None:
    p = lambda *a: print(*a, file=out)                               # noqa: E731
    p(f"{len(rows):,} heads the editors tag with,"
      f" {sum(r['citations'] for r in rows):,} citations")
    p("refused:")
    for why, n in refused.most_common():
        p(f"  {n:>7,}  {why}")
    p("")
    p(f"  {'head':<28}{'vols':>6}{'cites':>7}{'entries':>9}   filed under")
    for r in rows[:show]:
        p(f"  {r['term'][:27]:<28}{r['index_volumes']:>6}{r['citations']:>7}"
          f"{r['entries']:>9}   {r['filed_under'][:30]}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.subjectcats", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/rolls.db")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--show", default=None, help="one head's row, and stop")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    conn = db_connect(args.db, readonly=True)
    rows, refused = derive(conn, args.quiet)
    conn.close()
    if args.show:
        for r in rows:
            if r["term"].lower() == args.show.lower():
                for k in COLS:
                    print(f"  {k:<16} {r[k]}")
        return 0
    write(rows, args.out)
    if not args.quiet:
        print_report(rows, refused)
        print(f"-> {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
