"""One place listed several times under OCR variants of its own name.

WHAT THIS PASS EXISTS TO FIX

Measured on the served corpus, 2026-09-26 and unchanged on 2026-09-28: of
736 geocoded places, **37 coordinates are shared by two or more location
rows, 46 records are surplus, and 731 entries sit on the smaller record of
a pair**. Westminster is the case that matters --

    Westminster   182,931 entries   Middlesex
      Westminister     82           Greater London
      Wostminster      53           Greater London
      Wetminster        5           Greater London
      Wesminster        4           Greater London

-- four scanner misreadings at 51.50098,-0.126143, byte-identical to the
real record's coordinates. Each is its own row, so `/county/middlesex`
lists four more places, `/places` pages four more places, the map draws
four more pins on one dot, and 144 entries do not appear when a reader asks
Westminster for its entries. The county on all four reads **Greater
London**, created 1965, on a corpus that ends in 1509: measured today that
label is carried by exactly those four rows and nothing else, and
`Reading` -- not a county at all -- by exactly one, the misreading
`Beading`. The register's "counties that did not exist" line is this fault
under another name.

MARKED AND COLLAPSED, NEVER MERGED

`etl.geofill` already has a destructive path for this shape: an acted row
in `place_decisions.csv` causes `DELETE FROM locations`. It is the wrong
instrument here. `Wostminster` is what a scanner read on a page the rolls
really carry; deleting the row deletes the evidence that the spelling was
ever produced, 404s a citable `/place/wostminster`, and cannot be undone
without a rebuild. So this writes a MARK -- `location_identity`, named and
shaped after `entry_identity`, which does the same job one dimension over
-- and `etl.canonical` collapses it at view time. *Grade, never delete.*

THE RULE: THREE TESTS, ALL OF WHICH MUST PASS

Each refuses a real case the other two admit. That is why all three are
here and why none may be dropped.

1. **Identical coordinates**, to six decimal places. The geocoder already
   decided the two records are one point; the duplicate is bookkeeping, not
   geography. Finds all 46 candidates. The head of a cluster is its
   best-attested record.

2. **The names reduce to one name** -- `difflib` over the ASCII-folded
   alphanumerics, >= 0.80, against the head. The threshold is measured on
   this corpus's own pairs and the two populations do not touch:
   misspellings score 0.833-0.957 (Odiham/Odibam 0.833, Westminster/
   Westminister 0.957) and different names 0.471-0.783 (Stratford/Stony
   Stratford 0.783, Battle/Basingstoke 0.471). *Refuses 8 clusters.* Three
   of the eight -- `Windsor Park`, `Binningdon`, `St. Denis` -- would be
   folded by test 3 alone, because the editors never set them as headwords
   and silence is foldable.

3. **The editors' printed index does not contradict it.**
   `etl.placeaudit.identity_verdict` weighs the index and returns one of
   five verdicts; this folds on the three it already names FOLDABLE
   (`same-word`, `index-silent`, `misreading`) and refuses `contested` and
   `different-place`. Nothing here is new: the verdicts, the FOLDABLE set
   and the thresholds are that module's, reused so the fold and the audit
   cannot come to hold different opinions about one pair.

   **This test is why the pass is not two lines of SQL.** Over the 29
   clusters that pass tests 1 and 2 it refuses 14 pairs, and the one that
   proves it is `Elham` -> `Eltham`: identical coordinates, names scoring
   0.909, and two different real villages in Kent about fifty miles apart.
   The index names both, 24 headwords and 42, both in Kent -- `contested`.
   A rule of tests 1 and 2 would publish, on 34 entries, the claim that
   Elham is a misreading of Eltham. It is a bad geocode, which is a
   different fault for a different pass.

4. And one that only ever refuses: a pair a curator has kept apart in
   `place_decisions.csv` is never folded, at any status. Decision 5's
   asymmetry -- the preventing direction acts immediately.

    46 surplus records considered
    24 folded      18 index-silent, 4 misreading, 2 same-word
    14 refused by the index (12 contested, 2 different-place)
     8 refused by the name test (the clusters that need an eye)

   402 entries reattached to their head place, 294 of them canonical;
     2 counties leave /counties: 'Greater London' and 'Reading'.

A SECOND FINDER: ONE NAME ONCE SPACES AND PUNCTUATION ARE GONE

The owner, 10 December 2026, on `/place/west-minster`: "still having west
minster vs westminster' vs westminster'. as different places???". The
coordinate finder never sees a misreading the geocoder could not place, and
most cannot be placed. Measured that day on the served corpus: of 2,904
location rows, **101 names stood on 224 pages that are one name once
spaces, quotes and stops are set aside**, and Westminster on nine:

    Westminster     183,013   Middlesex
      W Estminster      244   (none)
      Westminster.)     100   (none)
      'Westminster       13   (none)
      West Minster       10   Kent: a gazetteer match of the misreading,
                              so its page drew eight 61 km "journeys"
      W Es Tminster      10
      Wes Tminster       10
      Westminster.'       9
      Westminster'        8

So rows whose `name_fold` is equal and whose spellings differ are one name
read differently, and fold into one head: a row the coordinate rule already
heads (so no fold points at a fold), else the busiest row a person or the
editors placed (a manual or index geocode, a county printed in the index, a
county the index sets the name in), else the busiest placed row, else the
busiest. A fold never gives a reading a place no person or editor gave its
head, and never takes a place off the map. Refused, by name in the ledger:

  * two rows spelt alike: two places of one name, which no other spelling
    can join (so every fold of that name is refused);
  * a curator's veto (`place_decisions.csv`);
  * a bare reading of a name the editors set as a place
    (`MIN_INDEX_SUPPORT` headwords or more) in two counties or more: there
    are Suttons in Bedfordshire and Shropshire, so which one a bare `Sutton'`
    is cannot be known;
  * a bare reading whose head's place is a gazetteer's match alone: one put
    Bazas, in Gascony, in Somerset;
  * a reading with a point on the map and a head with none;
  * two placements that disagree where the reading's is the editors' own,
    or neither is witnessed. A county a gazetteer gave the misreading itself
    is no witness: the editors set Westminster in London 12 times and never
    in Kent, so West Minster folds.

The code review of the first version (#477) found every one of these the
hard way: five places lost their only pin, Stratford Atte Bow's Cumberland
spread to a reading with no place, and `Stanford'` was placed in Kent. On
the served corpus, 11 December: 101 folded (3,247 entries), 20 refused (306),
no pin lost, no fold pointing at a fold. The index's own OCR noise counts
for nothing (Windsor's one `wirksworth`, Hertford's `eecees pasay`). The
ledger records, as evidence and not as a test, on how many of a reading's
dated days its head issued too: 7 of West Minster's 8 are Westminster's.

A THIRD FINDER: A MISREADING THE KING'S DAYS CONFIRM

Most misreadings sit neither at a dot nor on one name: "Westuinster",
"Nottiogham", "Cauterbury". The name alone proves nothing (Shenley is not
Henley, Orford is not Otford), but a writ is dated where the king was. So a
reading no gazetteer placed folds into the near name (`similarity` >= NEAR)
that issued on MOST of its dated days, and on more of them than any other
near name, where the index and the place checks of the second finder admit
it. On the served corpus, 14 December 2026: 171 fold, 3,451 entries
(Westininster on 280 of its 296 days, Weatminster 166 of 185, Surling 13 of
14), and all 171 were read and judged right. 109 are refused and ledgered:
Shenley and Orford by the index (other counties), Norhampt' (Northampton;
2 of 7 days at Norham) and Tower (6 of 827 at Power) by the days. A pair
that shares no dated day, Wolvesey and Molesey, is not asked. A day is
one held with confidence (decision 3). A fold carries its head's faults:
Rieti's county is Devon by one index line, so Kieti and Bieti, papal
letters dated at Rieti, now count there too. The head's own fix mends
every reading at once; a rule refusing heads placed by one index line
would also refuse Newcastle-on-Tyne and Water Newton, each placed rightly
by one.

WHAT IT REFUSES TO DO TO ITSELF

`veto_no_longer_proposed` learned this in the annotation layer one day
earlier and it is built in here rather than discovered: **an empty input
makes every existing mark look stale, and one unattended run would undo
the lot.** Worse here than there, because `index_authority` returns an
EMPTY authority when `printed_index` is missing and an empty authority
answers `index-silent` -- which is foldable -- to every pair on earth. So
a corpus with no harvested index, or no geocoded places, raises
`EmptyEvidence` and folds nothing. Silence is not evidence.

    python3 -m etl.placefold --db data/rolls.db          # report
    python3 -m etl.placefold --db data/rolls.db --apply  # write the marks

Read-only without `--apply`. `--db` is required and has no default: this
pass writes.
"""
from __future__ import annotations

import argparse
import collections
import csv
import difflib
import os
import sqlite3
import sys

from etl.db import connect as db_connect, table_exists
from etl.io import ACTED, PROPOSED, upsert_decision_csv
from etl.placeaudit import (FOLDABLE, county_key, curator_vetoes,
                            identity_verdict, index_authority)
from etl.textnorm import ascii_fold

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER_CSV = os.path.join(ROOT, "data", "aalt", "place_fold_decisions.csv")
# A PERSON'S FOLD, where neither finder can see one. "Westminste" is
# Westminster with its last letter lost: 34 text links and 18 entries
# issued there, every one Westminster on the page, and no coordinate or
# folded name to find it by. The owner, 13 December 2026: "pretty sure
# westminste is still a mistake". A row acts only when `confirmed`
# (decision 5); `decided_by` goes on the mark.
NAMED_CSV = os.path.join(ROOT, "data", "aalt", "place_fold_named.csv")

#: Who this pass signs its rows as. The ledger contract turns on it:
#: `etl.io.retract_own_proposals` will only ever take back a row carrying
#: this name in `proposed_by` that nobody has since ruled on.
PROPOSER = "etl.placefold"

#: How alike two folded names must be to count as ONE name misspelt rather
#: than two names at one coordinate. Measured on this corpus's own pairs;
#: see the module docstring for the two populations and the empty gap
#: between them. Moved here from `scripts/places_that_are_one_place.py`,
#: which now imports it, so the report and the fold cannot disagree about
#: which clusters are one name.
NEAR = 0.80

LEDGER_COLS = [
    "variant_slug", "variant_name", "head_slug", "head_name", "verdict",
    "one_name", "coordinate", "variant_entries", "head_entries",
    "index_variant", "index_head", "counties_variant", "counties_head",
    "editors_see_ref", "status", "proposed_by", "decided_by", "note",
]
LEDGER_KEY = ("variant_slug", "head_slug")


class EmptyEvidence(RuntimeError):
    """An input the rule reads is empty, so the rule is not run.

    Raised rather than returned because every caller must stop: a caller
    that carried on would write "nothing is folded" over marks that are
    perfectly good.
    """


def name_fold(name: str) -> str:
    """Lowercase, ASCII-folded, letters and digits only.

    NOT vowel-stripped. An earlier version removed vowels to make OCR noise
    fall away and on short names that destroyed the signal instead: with
    vowels gone `Odiham` and `Odibam` are `dhm` against `dbm`, two letters
    of three, scoring 0.67 and filed as possibly-different places. Folding
    alone scores them 0.833 and files them correctly. Curly and straight
    apostrophes both vanish here, which is what makes the two King's Cliffe
    records -- carrying two different counties, one of them North
    Northamptonshire, created 2021 -- read as one name.
    """
    return "".join(ch for ch in ascii_fold((name or "").lower())
                   if ch.isalnum())


def similarity(a: str, b: str) -> float:
    """How alike two place names are once folded. One definition, so the
    report, the fold and their tests all ask the same question."""
    return difflib.SequenceMatcher(None, name_fold(a), name_fold(b)).ratio()


def coordinate_clusters(conn: sqlite3.Connection):
    """-> (geocoded places seen, clusters). Every location row sharing a
    coordinate with another, best-attested first.

    Returns the total it scanned as well as the clusters, because a finder
    that has stopped matching must say so: this project has shipped a check
    that matched nothing and read as a pass.

    `one_name` is decided COMPARED TO THE LARGEST RECORD, not all-to-all.
    Requiring every skeleton to be alike put the headline case in the wrong
    bucket: `Wetminster` drops an s, so it reduces to `wtmnstr` against
    Westminster's `wstmnstr`, and one bad OCR was enough to send Westminster
    and its four misreadings to the needs-an-eye list. A report that files
    its own worst example under "probably fine" is the failure this whole
    exercise is about.
    """
    rows = conn.execute(
        "SELECT id, slug, canonical_name, county, latitude, longitude,"
        " COALESCE(entry_count, 0) AS n FROM locations"
        " WHERE latitude IS NOT NULL AND longitude IS NOT NULL").fetchall()
    by_xy: dict = collections.defaultdict(list)
    for r in rows:
        by_xy[(round(r["latitude"], 6), round(r["longitude"], 6))].append(dict(r))
    out = []
    for xy, v in by_xy.items():
        if len(v) < 2:
            continue
        v.sort(key=lambda r: -r["n"])
        head = name_fold(v[0]["canonical_name"])
        out.append({
            "xy": xy, "records": v,
            "one_name": all(similarity(v[0]["canonical_name"],
                                       r["canonical_name"]) >= NEAR
                            for r in v[1:]),
            "adrift": sum(r["n"] for r in v[1:]),
            "head_fold": head,
        })
    out.sort(key=lambda c: -c["adrift"])
    return len(rows), out


def fold_verdicts(conn: sqlite3.Connection, *, vetoed=None, named=None):
    """-> (folds, refused). One dict per surplus record, either way.

    Raises `EmptyEvidence` when there is nothing to reason from. See the
    module docstring: an empty index does not mean "nothing is a place", it
    means the pass cannot tell, and `identity_verdict` reads it as the
    former.
    """
    total, clusters = coordinate_clusters(conn)
    if not total:
        raise EmptyEvidence(
            "no geocoded places in this corpus: every fold would look stale")
    authority = index_authority(conn)
    if not len(authority):
        raise EmptyEvidence(
            "no printed index in this corpus: an empty authority calls every"
            " pair index-silent, which is foldable, so nothing is folded")
    vetoed = set(vetoed) if vetoed is not None else _veto_slugs(conn)

    # A person's folds come first, so no finder below can fold over one or
    # make its reading a head (decision 5).
    folds, refused = named_verdicts(
        conn, named_decisions() if named is None else named, vetoed)
    mine = {int(f["variant_id"]) for f in folds}
    their_heads = {int(f["head_id"]) for f in folds}
    for c in clusters:
        head = c["records"][0]
        for rec in c["records"][1:]:
            if rec["id"] in mine:
                continue
            verdict, ev = identity_verdict(rec["canonical_name"],
                                           head["canonical_name"], authority)
            row = {
                "variant_slug": rec["slug"], "variant_name": rec["canonical_name"],
                "variant_id": rec["id"], "variant_county": rec["county"],
                "head_slug": head["slug"], "head_name": head["canonical_name"],
                "head_id": head["id"], "head_county": head["county"],
                "verdict": verdict, "one_name": c["one_name"],
                "coordinate": f"{c['xy'][0]},{c['xy'][1]}",
                "variant_entries": rec["n"], "head_entries": head["n"],
                "index_variant": ev["index_spelling"],
                "index_head": ev["index_read_as"],
                "counties_variant": ev["counties_spelling"],
                "counties_head": ev["counties_read_as"],
                "editors_see_ref": ev["editors_see_ref"],
            }
            pair = (rec["slug"], head["slug"])
            row["vetoed"] = pair in vetoed or (pair[1], pair[0]) in vetoed
            row["rule"] = "coordinate"
            row["why"] = ("a person folded this cluster's head elsewhere"
                          if head["id"] in mine else
                          "a person folds a reading into this row"
                          if rec["id"] in their_heads else "")
            ok = (c["one_name"] and verdict in FOLDABLE and not row["vetoed"]
                  and not row["why"])
            (folds if ok else refused).append(row)
    lf, lr = letters_verdicts(conn, authority, vetoed,
                              folded={int(f["variant_id"]) for f in folds},
                              heads={int(f["head_id"]) for f in folds})
    folds, refused = folds + lf, refused + lr
    mf, mr = near_verdicts(conn, authority, vetoed,
                           folded={int(f["variant_id"]) for f in folds},
                           heads={int(f["head_id"]) for f in folds})
    return folds + mf, refused + mr


def named_decisions(path: str = NAMED_CSV) -> list:
    """The confirmed rows of the named ledger, or none where there is none."""
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [r for r in csv.DictReader(f)
                if (r.get("status") or "").strip() == "confirmed"]


def named_verdicts(conn: sqlite3.Connection, rows, vetoed):
    """-> (folds, refused) for the rows a person named. Refused: a slug the
    corpus lacks, a record folded into itself, a variant named twice, a
    pair a curator vetoed, and a chain or loop among the rows (a head
    another row folds, or a variant another row folds into)."""
    by_slug = {r["slug"]: r for r in conn.execute(
        "SELECT id, slug, canonical_name, county,"
        " COALESCE(entry_count, 0) AS n FROM locations")}
    folds, refused, used = [], [], set()
    for d in rows:
        v, h = by_slug.get((d.get("variant_slug") or "").strip()), \
            by_slug.get((d.get("head_slug") or "").strip())
        row = {
            "variant_slug": d.get("variant_slug"), "head_slug": d.get("head_slug"),
            "variant_name": v["canonical_name"] if v else "",
            "head_name": h["canonical_name"] if h else "",
            "variant_id": v["id"] if v else None, "head_id": h["id"] if h else None,
            "variant_county": v["county"] if v else None,
            "head_county": h["county"] if h else None,
            "variant_entries": v["n"] if v else 0, "head_entries": h["n"] if h else 0,
            "verdict": "named", "rule": "named", "one_name": False,
            "coordinate": "", "index_variant": "", "index_head": "",
            "counties_variant": "", "counties_head": "", "editors_see_ref": "",
            "decided_by": (d.get("decided_by") or "").strip(),
            "decided_on": (d.get("decided_on") or "").strip(),
            "note": (d.get("note") or "").strip(),
            "vetoed": False, "why": "",
        }
        if not v or not h:
            row["why"] = "a slug this corpus does not hold"
        elif v["id"] == h["id"]:
            row["why"] = "a record folded into itself"
        elif v["id"] in used:
            row["why"] = "this reading is named twice"
        elif (v["slug"], h["slug"]) in vetoed or (h["slug"], v["slug"]) in vetoed:
            row["vetoed"], row["why"] = True, "a curator's veto"
        if v:
            used.add(v["id"])
        (refused if row["why"] else folds).append(row)
    variants = {f["variant_id"] for f in folds}
    heads = {f["head_id"] for f in folds}
    for f in folds:
        if f["head_id"] in variants or f["variant_id"] in heads:
            f["why"] = "a chain: another row folds its head, or folds into it"
    refused += [f for f in folds if f["why"]]
    return [f for f in folds if not f["why"]], refused


#: Geocodes a person or the editors made; the rest are a machine's match.
WITNESSED_GEOCODES = frozenset({"manual", "index_xref"})


def letters_groups(conn: sqlite3.Connection, skip=frozenset()):
    """-> (location rows seen, groups). Every name standing on two rows or
    more once spaces and punctuation are set aside (`name_fold`), each group
    a list of row dicts. Rows in `skip` (folded by the coordinate rule) are
    left out: they are already a reading of their head."""
    rows = _location_rows(conn)
    by: dict = collections.defaultdict(list)
    for r in rows:
        key = name_fold(r["canonical_name"])
        if key and r["id"] not in skip:
            by[key].append(r)
    groups = [v for v in by.values() if len(v) > 1]
    groups.sort(key=lambda v: -sum(r["n"] for r in v))
    return len(rows), groups


def _location_rows(conn: sqlite3.Connection) -> list:
    """Every location row as a dict, with the placing columns a corpus may
    lack read as NULL."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(locations)")}
    opt = ", ".join(f"{c} AS {c}" if c in cols else f"NULL AS {c}" for c in (
        "county_source", "latitude", "longitude", "geocoding_source"))
    return [dict(r) for r in conn.execute(
        f"SELECT id, slug, canonical_name, county, {opt},"
        " COALESCE(entry_count, 0) AS n FROM locations")]


def _placed(r: dict) -> bool:
    return r.get("latitude") is not None or bool(r.get("county"))


def _witnessed(r: dict, well: set) -> bool:
    """Placed by a person or the editors: a manual or index geocode, a county
    printed in the index, or a county the index sets this name in. A
    gazetteer's match alone is not: it put Bazas in Somerset and Stratford
    Atte Bow in Cumberland."""
    if not _placed(r):
        return False
    if (r.get("geocoding_source") or "") in WITNESSED_GEOCODES:
        return True
    if "printed-index" in (r.get("county_source") or ""):
        return True
    return bool(r.get("county")) and county_key(r["county"]) in well


def _letters_head(group: list, heads: set, well: set):
    """The row a group is read as: one the coordinate rule already heads (so
    no fold points at a folded row), else the busiest row a person or the
    editors placed, else the busiest placed row, else the busiest. Never an
    unplaced row over a placed one: that took five places off the map. None
    when the coordinate rule heads two rows: two places on two dots."""
    pinned = [r for r in group if r["id"] in heads]
    if len(pinned) > 1:
        return None
    if pinned:
        return pinned[0]
    pool = ([r for r in group if _witnessed(r, well)]
            or [r for r in group if _placed(r)] or group)
    return max(pool, key=lambda r: (r["n"], -r["id"]))


def _same_place(a: dict, b: dict):
    """True or False where two placed rows can be compared (both a county, or
    both a point); None where one has only a county and the other only a
    point."""
    if a.get("county") and b.get("county"):
        return county_key(a["county"]) == county_key(b["county"])
    if None not in (a.get("latitude"), b.get("latitude")):
        return ((round(a["latitude"], 6), round(a["longitude"], 6))
                == (round(b["latitude"], 6), round(b["longitude"], 6)))
    return None


def _letters_refusal(rec: dict, head: dict, verdict: str, well: set) -> str:
    """Why a row that is the head's name once spaces and punctuation are
    gone is still not folded into it; '' when nothing refuses. A fold never
    gives a reading a place no person or editor gave its head."""
    if verdict not in FOLDABLE:
        return f"the editors' index says {verdict}"
    where = head.get("county") or (
        f"{head['latitude']:.3f},{head['longitude']:.3f}"
        if head.get("latitude") is not None else "")
    if not _placed(rec):
        if len(well) >= 2:
            return (f"the editors set this name in {len(well)} counties"
                    f" ({', '.join(sorted(well))}) and this spelling carries"
                    f" none, so which one it is cannot be known")
        if _placed(head) and not _witnessed(head, well):
            return (f"the head's place ({where}) is a gazetteer's match the"
                    f" editors' index does not confirm, so folding would"
                    f" place these entries by a guess")
        return ""
    if not _placed(head):
        return "this spelling is placed and its head is not"
    if rec.get("latitude") is not None and head.get("latitude") is None:
        return ("this spelling has a point on the map and its head has none,"
                " so folding would take the place off the map")
    same = _same_place(rec, head)
    if same:
        return ""
    if same is None:
        if len(well) <= 1 and _witnessed(head, well):
            return ""
        return (f"placed by a county ({rec.get('county') or head.get('county')})"
                f" and by a point, which cannot be compared, and the editors"
                f" do not settle it")
    if _witnessed(rec, well):
        return (f"the editors place this spelling in"
                f" {rec.get('county') or 'its own place'}, the head in {where}")
    if not _witnessed(head, well):
        return (f"placed apart ({rec.get('county') or 'a point'} and {where})"
                f" and neither by a person or the editors")
    return ""


def _issue_days(conn: sqlite3.Connection, ids) -> dict:
    """location id -> the days its canonical entries were issued, on dates
    held with confidence (decision 3: an uncertain date makes no claim; a
    second reading of one writ is no second witness). The third finder's
    test, and the second finder's ledger evidence: two spellings of one
    place can sit in different volumes and share no day."""
    from etl.canonical import canonical_sql
    ids = sorted({int(i) for i in ids})
    if not ids or not table_exists(conn, "entries"):
        return {}
    cols = {r[1] for r in conn.execute("PRAGMA table_info(entries)")}
    sure = (" AND COALESCE(e.date_confidence, '') <> 'uncertain'"
            if "date_confidence" in cols else "")
    out: dict = collections.defaultdict(set)
    for lid, day in conn.execute(
            "SELECT e.location_id, substr(e.entry_date, 1, 10) FROM entries e"
            f" WHERE e.location_id IN ({','.join('?' * len(ids))})"
            " AND length(e.entry_date) >= 10" + sure
            + " AND " + canonical_sql(conn, "e"), ids):
        out[lid].add(day)
    return out


def letters_verdicts(conn: sqlite3.Connection, authority, vetoed,
                     folded=frozenset(), heads=frozenset()):
    """-> (folds, refused) by the second finder. See the module docstring."""
    _, groups = letters_groups(conn, skip=folded)
    days = _issue_days(conn, [r["id"] for g in groups for r in g])
    folds, refused = [], []
    for group in groups:
        well = set().union(*(authority.counties_set(r["canonical_name"])
                             for r in group))
        names = collections.Counter(r["canonical_name"] for r in group)
        twice = [n for n, k in names.items() if k > 1]
        head = _letters_head(group, heads, well)
        h = head or max(group, key=lambda r: (r["n"], -r["id"]))
        for rec in group:
            if rec["id"] == h["id"]:
                continue
            verdict, ev = identity_verdict(rec["canonical_name"],
                                           h["canonical_name"], authority)
            vd, hd = days.get(rec["id"], set()), days.get(h["id"], set())
            row = {
                "rule": "letters", "letters": name_fold(rec["canonical_name"]),
                "variant_slug": rec["slug"], "variant_name": rec["canonical_name"],
                "variant_id": rec["id"], "variant_county": rec["county"],
                "head_slug": h["slug"], "head_name": h["canonical_name"],
                "head_id": h["id"], "head_county": h["county"],
                "verdict": verdict, "one_name": True, "coordinate": "",
                "variant_entries": rec["n"], "head_entries": h["n"],
                "index_variant": ev["index_spelling"],
                "index_head": ev["index_read_as"],
                "counties_variant": ev["counties_spelling"],
                "counties_head": ev["counties_read_as"],
                "editors_see_ref": ev["editors_see_ref"],
                "days": len(vd), "same_days": len(vd & hd),
            }
            pair = (rec["slug"], h["slug"])
            row["vetoed"] = pair in vetoed or (pair[1], pair[0]) in vetoed
            row["why"] = (
                "the coordinate rule heads two of these rows: two places on"
                " two dots" if head is None else
                f"two rows spell this name {twice[0]!r}: two places of one"
                " name, which no other spelling can join" if twice else
                _letters_refusal(rec, h, verdict, well))
            ok = not row["vetoed"] and not row["why"]
            (folds if ok else refused).append(row)
    return folds, refused


def near_verdicts(conn: sqlite3.Connection, authority, vetoed,
                  folded=frozenset(), heads=frozenset()):
    """-> (folds, refused) by the third finder. See the module docstring. A
    reading that shares no dated day with any near name is not asked."""
    rows = _location_rows(conn)
    pool = [r for r in rows if _placed(r) and r["id"] not in folded]
    readings = [r for r in rows if not _placed(r) and r["id"] not in folded
                and r["id"] not in heads]
    days = _issue_days(conn, [r["id"] for r in pool + readings])
    pool = [(name_fold(r["canonical_name"]), r) for r in pool if days.get(r["id"])]
    folds, refused = [], []
    for rec in readings:
        f, vd = name_fold(rec["canonical_name"]), days.get(rec["id"])
        if not f or not vd:
            continue
        near = []
        for g, h in pool:
            # equal letters are the second finder's; past this bound the
            # names cannot score NEAR
            if g == f or 2 * min(len(f), len(g)) < NEAR * (len(f) + len(g)):
                continue
            k = len(vd & days[h["id"]])
            if k and similarity(rec["canonical_name"], h["canonical_name"]) >= NEAR:
                near.append((k, h))
        if not near:
            continue
        near.sort(key=lambda kh: (-kh[0], -kh[1]["n"], kh[1]["id"]))
        k, h = near[0]
        verdict, ev = identity_verdict(rec["canonical_name"],
                                       h["canonical_name"], authority)
        well = (authority.counties_set(rec["canonical_name"])
                | authority.counties_set(h["canonical_name"]))
        row = {
            "rule": "near",
            "variant_slug": rec["slug"], "variant_name": rec["canonical_name"],
            "variant_id": rec["id"], "variant_county": rec["county"],
            "head_slug": h["slug"], "head_name": h["canonical_name"],
            "head_id": h["id"], "head_county": h["county"],
            "verdict": verdict, "one_name": False, "coordinate": "",
            "variant_entries": rec["n"], "head_entries": h["n"],
            "index_variant": ev["index_spelling"],
            "index_head": ev["index_read_as"],
            "counties_variant": ev["counties_spelling"],
            "counties_head": ev["counties_read_as"],
            "editors_see_ref": ev["editors_see_ref"],
            "similarity": similarity(rec["canonical_name"], h["canonical_name"]),
            "days": len(vd), "same_days": k,
        }
        pair = (rec["slug"], h["slug"])
        row["vetoed"] = pair in vetoed or (pair[1], pair[0]) in vetoed
        row["why"] = (
            f"{near[1][1]['canonical_name']!r} issued on as many of its"
            f" days ({k})" if len(near) > 1 and near[1][0] == k else
            f"the head issued on {k} of its {len(vd)} dated days, not most"
            if 2 * k <= len(vd) else
            _letters_refusal(rec, h, verdict, well))
        ok = not row["vetoed"] and not row["why"]
        (folds if ok else refused).append(row)
    return folds, refused


def _veto_slugs(conn: sqlite3.Connection) -> set:
    """The curator's `distinct` pairs from `place_decisions.csv`, as slugs.

    That file names places by their printed spelling and this pass works in
    slugs, so the names are resolved against `locations` rather than
    slugified here -- a second slugifier is a second answer."""
    by_fold: dict = {}
    for r in conn.execute("SELECT slug, canonical_name FROM locations"):
        by_fold.setdefault(name_fold(r["canonical_name"]), set()).add(r["slug"])
    out = set()
    for a, b in curator_vetoes():
        for sa in by_fold.get(name_fold(a), ()):
            for sb in by_fold.get(name_fold(b), ()):
                out.add((sa, sb))
                out.add((sb, sa))
    return out


# ---------------------------------------------------------------------------
# The mark
# ---------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS location_identity (
  location_id  INTEGER PRIMARY KEY REFERENCES locations(id) ON DELETE CASCADE,
  folded_into  INTEGER NOT NULL REFERENCES locations(id) ON DELETE CASCADE,
  verdict      TEXT NOT NULL,
  basis        TEXT NOT NULL,
  decided_by   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_location_identity_head
  ON location_identity(folded_into);
"""


def basis_sentence(row: dict) -> str:
    """Why this row was folded, in words, beside the row itself.

    A mark without its grounds is not reviewable, and this table is what a
    curator reads before undoing one."""
    if row.get("rule") == "named":
        return (f"named by {row['decided_by'] or 'a person'}"
                f"{' on ' + row['decided_on'] if row.get('decided_on') else ''}:"
                f" {row['note'] or 'the two are one place'};"
                f" {row['variant_entries']:,} entries")
    if row.get("rule") == "near":
        return (f"names score {row['similarity']:.3f}; the head issued on"
                f" {row['same_days']} of its {row['days']} dated days;"
                f" index {row['index_variant']}/{row['index_head']} ->"
                f" {row['verdict']}; {row['variant_entries']:,} entries")
    if row.get("rule") == "letters":
        return (f"one name once spaces and punctuation are gone"
                f" ({row['letters']!r}); index {row['index_variant']}/"
                f"{row['index_head']} -> {row['verdict']};"
                f" county {row['variant_county'] or '-'} against"
                f" {row['head_county'] or '-'};"
                f" the head issued on {row['same_days']} of its"
                f" {row['days']} dated days; {row['variant_entries']:,} entries")
    return (f"same coordinate {row['coordinate']};"
            f" names score {similarity(row['variant_name'], row['head_name']):.3f};"
            f" index {row['index_variant']}/{row['index_head']} -> {row['verdict']};"
            f" {row['variant_entries']:,} entries")


def write_marks(conn: sqlite3.Connection, folds, decided_by: str = PROPOSER):
    """Make `location_identity` EQUAL to `folds`; -> (written, removed).

    Equal, not added to. `merge_new_candidates` and `propose` were each
    add-only and each therefore could not notice its own verdict had
    changed -- the same gap twice in one week, in two different layers. A
    declarative pass cannot have it. The caller owns the transaction.
    """
    conn.executescript(SCHEMA)
    want = {int(f["variant_id"]): (int(f["head_id"]), f["verdict"],
                                   basis_sentence(f), f.get("decided_by") or decided_by)
            for f in folds}
    have = {r[0]: tuple(r[1:]) for r in conn.execute(
        "SELECT location_id, folded_into, verdict, basis, decided_by"
        " FROM location_identity")}
    stale = [i for i in have if i not in want]
    for i in stale:
        conn.execute("DELETE FROM location_identity WHERE location_id = ?", (i,))
    # a mark whose head, verdict or grounds changed is written again, so a
    # fold a person now holds says so (it carried the finder's verdict)
    fresh = [(i, *w) for i, w in want.items() if have.get(i) != w]
    conn.executemany(
        "INSERT OR REPLACE INTO location_identity"
        " (location_id, folded_into, verdict, basis, decided_by)"
        " VALUES (?,?,?,?,?)", fresh)
    return len(fresh), len(stale)


def marks(conn: sqlite3.Connection) -> dict:
    """variant slug -> head slug, for everything currently folded."""
    if not table_exists(conn, "location_identity"):
        return {}
    return {r[0]: r[1] for r in conn.execute(
        "SELECT v.slug, h.slug FROM location_identity li"
        " JOIN locations v ON v.id = li.location_id"
        " JOIN locations h ON h.id = li.folded_into")}


# ---------------------------------------------------------------------------
# The ledger
# ---------------------------------------------------------------------------
def ledger_rows(folds, refused) -> list:
    """Every pair considered, folded or not, with the evidence that decided
    it. A refusal is a finding too: 22 of the 46 are questions for a person
    and they are written down as questions rather than dropped."""
    out = []
    # A person's fold is recorded in its own ledger (NAMED_CSV), not here.
    folds = [f for f in folds if f.get("rule") != "named"]
    refused = [r for r in refused if r.get("rule") != "named"]
    for row, status in ([(f, ACTED) for f in folds]
                        + [(r, PROPOSED) for r in refused]):
        out.append({
            **{k: row[k] for k in (
                "variant_slug", "variant_name", "head_slug", "head_name",
                "verdict", "coordinate", "variant_entries", "head_entries",
                "index_variant", "index_head", "counties_variant",
                "counties_head", "editors_see_ref")},
            "one_name": "yes" if row["one_name"] else "",
            "status": status, "proposed_by": PROPOSER,
            "decided_by": PROPOSER if status == ACTED else "",
            "note": basis_sentence(row) if status == ACTED
                    else _why_refused(row),
        })
    out.sort(key=lambda r: -int(r["variant_entries"] or 0))
    return out


def _why_refused(row: dict) -> str:
    if row["vetoed"]:
        return "a curator keeps these apart in place_decisions.csv"
    if row.get("why"):
        return row["why"]
    if not row["one_name"]:
        return (f"names score"
                f" {similarity(row['variant_name'], row['head_name']):.3f},"
                f" under {NEAR}: two names at one coordinate, not one"
                f" name misspelt")
    return (f"the editors' index says {row['verdict']}:"
            f" {row['index_variant']} headwords against {row['index_head']}"
            f" ({row['counties_variant'] or '-'} /"
            f" {row['counties_head'] or '-'})")


def record(folds, refused, path: str = LEDGER_CSV) -> int:
    """Write the ledger; -> rows added. A row a curator has ruled on is left
    exactly as they left it (`etl.io.upsert_decision_csv`)."""
    return upsert_decision_csv(path, LEDGER_COLS,
                               ledger_rows(folds, refused), LEDGER_KEY)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="etl.placefold", description=__doc__.splitlines()[0])
    # No default. This pass writes, and etl/cli.py records what a default
    # cost the live taxonomy on 21 September.
    ap.add_argument("--db", required=True)
    ap.add_argument("--apply", action="store_true",
                    help="write location_identity (otherwise read-only)")
    ap.add_argument("--ledger", action="store_true",
                    help="write data/aalt/place_fold_decisions.csv")
    a = ap.parse_args(argv)

    conn = db_connect(a.db, readonly=not a.apply)
    try:
        total, clusters = coordinate_clusters(conn)
        try:
            folds, refused = fold_verdicts(conn)
        except EmptyEvidence as exc:
            print(f"geocoded places {total:,}, clusters {len(clusters):,}",
                  file=sys.stderr)
            print(f"REFUSING: {exc}", file=sys.stderr)
            return 2
        by_verdict = collections.Counter(
            (f.get("rule"), f["verdict"]) for f in folds)
        why = collections.Counter(
            "veto" if r["vetoed"] else
            (r["why"].split(" (")[0].split(",")[0].split(":")[0]
             if r.get("why") else
             "name" if not r["one_name"] else r["verdict"])
            for r in refused)
        print(f"geocoded places              {total:,}")
        print(f"coordinates shared by 2+     {len(clusters):,}")
        print(f"surplus records considered   {len(folds) + len(refused):,}")
        print(f"  folded                     {len(folds):,}"
              f"   {dict(by_verdict)}")
        print(f"  refused                    {len(refused):,}"
              f"   {dict(why)}")
        n_rows, groups = letters_groups(conn, skip={
            int(f["variant_id"]) for f in folds if f.get("rule") == "coordinate"})
        print(f"names on two rows or more    {len(groups):,} of {n_rows:,} rows"
              f" (one name once spaces and punctuation are set aside)")
        print(f"entries reattached           "
              f"{sum(f['variant_entries'] for f in folds):,}")
        for f in sorted(folds, key=lambda r: -r["variant_entries"])[:12]:
            print(f"    {f['variant_name']!r:<24} -> {f['head_name']!r:<20}"
                  f" {f['variant_entries']:>6,}  {f['verdict']}")
        if a.ledger:
            print(f"ledger: +{record(folds, refused)} rows"
                  f" -> {os.path.basename(LEDGER_CSV)}")
        if a.apply:
            written, removed = write_marks(conn, folds)
            conn.commit()
            print(f"marks: {written} written, {removed} removed;"
                  f" {len(marks(conn))} locations now folded")
        else:
            print("(read-only; --apply writes location_identity)")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":       # pragma: no cover
    raise SystemExit(main())
