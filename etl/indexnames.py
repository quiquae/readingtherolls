"""The printed General Index decides how a name is written.

Every Calendar volume closes with an editor-compiled index, and each headword
line settles two questions at once. Which spelling the name is filed under:

    Windsor, Wyndesore, Wyndesor, Wyndlesore

and how a name is written when it heads something:

    Ashby de la Zouche          not  Ashby De La Zouche

Both are judgements this project has said for a long time it wants to follow
("the index is ALWAYS our first entry"), and both were being made instead by
whatever spelling the corpus happened to use most. This module reads the two
judgements out of ``printed_index`` / ``printed_index_variants`` and hands
them to every layer that prints a name, so persons, places and offices cannot
give different answers.

The rule, in one sentence
-------------------------
A spelling displays under the headword the editors file it under, when they
file it there in more volumes than they file it the other way round, and the
margin itself clears the two-volume bar.

The bar is ``etl.people.MIN_XREF_VOLUMES`` and the reason is on the record:
one OCR'd cross-reference (``Giyfford. See Clifford.``) printed in a single
volume once moved 2,427 Giffard entries under Clifford. A margin of one volume
is not the editors speaking, it is a scanner.

Three gates on top of the count, each of which the indexes themselves supply:

* **the same name.** ``etl.people._same_spelling_of`` is the project's existing
  test for "may this record be renamed to that label", and it is the right one
  here: the editors also print identifications, not only spellings. Hamelak is
  Helmsley and Striguil is Chepstow, and both are true, but neither is a way of
  spelling the other.
* **the editors' county.** Two place spellings the editors file under different
  counties are two places. This is what keeps Kennington (Surrey, 5,800
  entries) from being displayed as Kempton (Middlesex), which the volume count
  alone would have done.
* **kind.** A pair the editors print for a surname says nothing about a place
  of the same name, which is why Norwich must not become Norwico.

Where two headwords compete for one spelling, the wider margin wins and a tie
decides nothing.

One rule, not a queue
---------------------
The same rule that decides how a name is written decides when two records are
one man: if the editors call Hothum a spelling of Hotham, then John de Hothum
and John de Hotham are one bishop, and the corpus folds them without asking.
The refusals are rules too, not exceptions granted case by case: more than one
record on either side, a generation between the date ranges, or a curator's
confirmation, and it declines. Where it is wrong the reversal is a split
(``data/person_overrides.json``, ``data/aalt/person_splits.csv``), which is
where a same-named father and son belong in any case.

    python3 -m etl.indexnames --db data/rolls_ocr_demo.db
    python3 -m etl.indexnames --db … --dry-run     # count it, change nothing
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from collections import Counter, defaultdict

from .db import connect as db_connect, table_exists
from .nameparts import LATIN_SURNAME_HEADS, LATIN_SURNAME_WORDS, PARTICLE_TOKENS
from .people import MIN_XREF_VOLUMES, _same_spelling_of
from .textnorm import fold_name

# Who the machine says it is when it writes a proposal row. Curated rows carry
# a person's name here instead, and are never overwritten.
DECIDED_BY = "claude-opus-5"


# ---------------------------------------------------------------------------
# reading what the editors printed


def _load(conn) -> tuple[dict, dict, dict]:
    """Everything the printed indexes say about spellings, read in one pass.

    Returns (pairs, spellings):
      pairs[(kind, head_fold, variant_fold)] -> volumes printing that direction
      spellings[fold]                        -> how the indexes print that form

    ``kind`` is recorded per volume and belongs to the count, not beside it.
    Pooling it was wrong and expensive: nine volumes call Ros a spelling of
    Ross as a PLACE (New Ross in Wexford) and one calls it so as a person, and
    a pooled count handed the 5,452 entries of the barons de Ros to the
    Scottish earldom. A volume that left the tag blank is not evidence either
    way and is not counted.
    """
    pairs: dict[tuple, set] = defaultdict(set)
    spellings: dict[str, Counter] = defaultdict(Counter)
    try:
        rows = conn.execute("SELECT volume_ia_id, canonical, variant, kind"
                            " FROM printed_index_variants")
    except sqlite3.OperationalError:
        return {}, {}                     # a corpus without the printed index
    for vol, canon, variant, kind in rows:
        cf, vf = fold_name(canon or ""), fold_name(variant or "")
        if not cf or not vf or cf == vf:
            continue
        if kind:
            pairs[(kind, cf, vf)].add(vol)
        spellings[cf][(canon or "").strip()] += 1
        spellings[vf][(variant or "").strip()] += 1
    try:
        for (head,) in conn.execute("SELECT headword FROM printed_index"):
            f = fold_name(head or "")
            if f:
                spellings[f][(head or "").strip()] += 1
    except sqlite3.OperationalError:
        pass
    return pairs, spellings


def _index_counties(conn) -> dict:
    """fold -> the county the editors most often give that place, or nothing.

    Read through ``etl.counties.resolve`` so 'Line', 'Linc' and 'Lincoln' are
    one shire and not three; a token the resolver cannot place is dropped
    rather than guessed, and a tie is no answer at all."""
    seen: dict[str, Counter] = defaultdict(Counter)
    try:
        rows = conn.execute("SELECT headword, county FROM printed_index"
                            " WHERE entry_type = 'place' AND county IS NOT NULL")
    except sqlite3.OperationalError:
        return {}
    from .counties import resolve as resolve_county
    for head, county in rows:
        f = fold_name(head or "")
        if not f:
            continue
        name, _basis = resolve_county(county)
        if name:
            seen[f][name] += 1
    out = {}
    for f, counts in seen.items():
        top = counts.most_common(2)
        if len(top) == 1 or top[0][1] > top[1][1]:
            out[f] = top[0][0]
    return out


def name_groups(conn, kind: str = "person",
                min_volumes: int = MIN_XREF_VOLUMES) -> list:
    """The spellings the editors gather into one name, as groups.

    This is the IDENTITY answer and nothing else: which spellings are one
    name. What to print is a separate question, asked once per group by
    ``standard_of``, and where a name sits in the family index is a third.
    Keeping them apart is what lets Burgh and de Burgo be one man printed in
    English, which they cannot be while the same test decides both.

    A group grows only through edges the editors printed in at least
    ``min_volumes`` more volumes than the reverse, and only between spellings
    that pass the gates in this module's docstring. Growth is then checked, not
    assumed: union-find is transitive and scribal spelling is not, so every
    member must still read as the same name as the group's own standard, and a
    member that does not is put back on its own. Chaining A to C through B is
    exactly how 41,857 people once ended up under a key that was not the sound
    of their surname.

    Returns a list of ``{"standard": spelling, "folds": {fold: spelling},
    "margin": int}``, largest group first."""
    pairs, spellings = _load(conn)
    counties = _index_counties(conn) if kind == "place" else {}
    edges: dict[tuple, int] = {}
    for (k, cf, vf), volumes in pairs.items():
        if k != kind:
            continue
        margin = len(volumes) - len(pairs.get((kind, vf, cf), ()))
        if margin < min_volumes:
            continue
        here = spellings[vf].most_common(1)[0][0]
        there = spellings[cf].most_common(1)[0][0]
        if not _same_spelling_of(here, there):
            continue                      # an identification, not a spelling
        a, b = counties.get(vf), counties.get(cf)
        if a and b and a != b:
            continue                      # two shires are two places
        edges[(vf, cf)] = margin

    parent: dict[str, str] = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            x = parent[x] = parent.setdefault(parent[x], parent[x])
        return x

    for (vf, cf) in edges:
        ra, rb = find(vf), find(cf)
        if ra != rb:
            parent[ra] = rb
    members: dict[str, set] = defaultdict(set)
    for f in list(parent):
        members[find(f)].add(f)
    # net headword margin: how far ahead of its own alternatives the editors
    # put each spelling when they printed both and had to choose one first
    net: dict[str, int] = defaultdict(int)
    for (vf, cf), margin in edges.items():
        net[cf] += margin
        net[vf] -= margin

    groups = []
    for root, folds in members.items():
        best = standard_of(folds, spellings, net)
        keep = {f: spellings[f].most_common(1)[0][0] for f in folds
                if _same_spelling_of(spellings[f].most_common(1)[0][0], best)}
        if len(keep) < 2:
            continue                      # the group did not survive its own check
        groups.append({"standard": best, "folds": keep,
                       "margin": max(net[f] for f in keep)})
    groups.sort(key=lambda g: (-len(g["folds"]), g["standard"]))
    return groups


def standard_of(folds, spellings, net) -> str:
    """The one spelling a group is printed under.

    Two rules, in order, and the order is the user's:

    1. **English before Latin.** The editors file the same family under de
       Burgo and de Burgh, under Mortuo Mari and Mortimer, and which of those
       they print oftenest is a fact about editorial house style, not about
       how the name should read to somebody using this site. Where a group
       holds both, the vernacular form is the one shown. The lexicon is
       ``etl.nameparts.LATIN_SURNAME_WORDS``, derived by ``etl.latinheads``.
    2. **Then the headword the editors most often head with.** Counted as the
       net margin over the group's other spellings, so a volume that prints a
       name alone is not casting a vote it never cast: only a line that prints
       two spellings and puts one first is the editors choosing.

    Ties break on the spelling, so the answer never depends on dict order."""
    def latin(f):
        return spellings[f].most_common(1)[0][0].split(" ")[0].lower() \
            in LATIN_SURNAME_WORDS
    ranked = sorted(folds, key=lambda f: (latin(f), -net[f],
                                          spellings[f].most_common(1)[0][0]))
    return spellings[ranked[0]].most_common(1)[0][0]


def standard_spellings(conn, kind: str = "person",
                       min_volumes: int = MIN_XREF_VOLUMES) -> dict:
    """What to PRINT, which is a different question from what is one name.

    Identity is transitive and a spelling choice is not. ``name_groups`` may
    walk Middleton to Myddelton through two intermediate spellings and be
    right that they are one family; it does not follow that the editors ever
    weighed Middleton against Myddelton. So the printed form is taken from the
    clearest single choice the editors made about THIS spelling: the headword
    they put in front of it in the most volumes, net of the volumes that put
    it the other way round.

    Ranking a whole group instead measurably makes it worse, by letting a
    spelling win on the strength of choices it was never part of: grouped,
    Middelton beats Middleton nine edges to one, and Mortimar, a spelling no
    volume ever heads a line with, beats Mortimer.

    Returns fold -> ``(fold of the form to print, the form, margin)``."""
    pairs, spellings = _load(conn)
    counties = _index_counties(conn) if kind == "place" else {}
    proposals: dict[str, list] = defaultdict(list)
    for (k, cf, vf), volumes in pairs.items():
        if k != kind:
            continue
        margin = len(volumes) - len(pairs.get((kind, vf, cf), ()))
        if margin >= min_volumes:
            proposals[vf].append((margin, cf))
    out: dict[str, tuple] = {}
    for vf, cands in proposals.items():
        cands.sort(key=lambda t: (-t[0], t[1]))
        if len(cands) > 1 and cands[0][0] == cands[1][0]:
            continue                      # the editors are not agreed
        margin, cf = cands[0]
        here = spellings[vf].most_common(1)[0][0]
        there = spellings[cf].most_common(1)[0][0]
        if not _same_spelling_of(here, there):
            continue                      # an identification, not a spelling
        if _latinises(here, there):
            continue                      # print the English one, and see below
        a, b = counties.get(vf), counties.get(cf)
        if a and b and a != b:
            continue                      # two shires are two places
        out[vf] = (cf, there, margin)
    return out


def _latinises(here: str, there: str) -> bool:
    """Would this print a name in Latin that the corpus already has in English?

    The editors file the same family under de Burgo and de Burgh, and under
    Mortuo Mari and Mortimer, and they head with the Latin oftener: Mortuo
    Mari leads 19 volumes to Mortimer's 8. That is a fact about editorial
    house style rather than about how a name should read on this site, and the
    owner's instruction is explicit, so the vernacular form is the one shown.

    Identity is untouched by this: ``name_groups`` still gathers Burgh with de
    Burgo, so the two records still merge and the family still holds both
    spellings. Only the printing changes. The lexicon is
    ``etl.nameparts.LATIN_SURNAME_WORDS``, derived by ``etl.latinheads``, and the
    refusal is one-way, so Balliolo to Balliol still moves."""
    a = (here or "").split(" ")[0].lower()
    b = (there or "").split(" ")[0].lower()
    return b in LATIN_SURNAME_WORDS and a not in LATIN_SURNAME_WORDS


# ---------------------------------------------------------------------------
# how a name is written when it heads something

# Measured over the 121,039 multi-word alphabetic headwords in the corpus's
# 132 printed indexes: 119,018 of them (98.3%) capitalise the first word, and
# the connectives inside stay lower case (de 30,360 lower against 21 upper,
# of 15,938 against 429, le 4,107 against 40). So a heading capitalises its
# first word, and nothing else moves: an interior word already carries the
# case the corpus gave it, and "of Le Mans" is the editors' own capital.
_PARTICLES = frozenset(PARTICLE_TOKENS)


def heading_case(text: str | None) -> str:
    """Write a phrase the way the printed indexes write a headword.

    Capitalise the first word, unless it is a particle, and leave every other
    word exactly as it stands. That turns "earl of Gloucester" into "Earl of
    Gloucester" without turning it into "Earl Of Gloucester", and it is
    idempotent, so it can run on every rebuild.

    The particle lexicon is ``etl.nameparts``, the project's one list, which
    is re-derivable from the corpus (``python3 -m etl.nameparts --check``).
    """
    s = text or ""
    if not s.strip():
        return s
    lead = 0
    while lead < len(s) and s[lead].isspace():
        lead += 1
    rest = s[lead:]
    first = rest.split(" ", 1)[0]
    if first.lower().strip(".,'") in _PARTICLES:
        return s
    return s[:lead] + first[:1].upper() + rest[1:]


# ---------------------------------------------------------------------------
# what the corpus does with it


IA_CACHE = os.path.join("data", "aalt", "ia_search_cache")


def edition_years(cache_dir: str = IA_CACHE) -> dict:
    """IA identifier -> the year that EDITION was published.

    Read from the Internet Archive metadata this project already caches, so
    nothing here touches the network. The publication year is not otherwise in
    the schema: `volumes` records the years a book COVERS, which for a calendar
    of 1327 printed in 1912 is a different number entirely."""
    out: dict[str, int] = {}
    if not os.path.isdir(cache_dir):
        return out
    for name in sorted(os.listdir(cache_dir)):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(cache_dir, name), encoding="utf-8") as f:
                docs = json.load(f).get("response", {}).get("docs") or []
        except (OSError, ValueError, AttributeError):
            continue
        for doc in docs:
            year, ident = doc.get("year"), doc.get("identifier")
            # these calendars began printing in the 1890s; anything outside a
            # plausible window is the scan's date or a parse artefact
            if ident and isinstance(year, int) and 1800 < year < 2000:
                out.setdefault(ident, year)
    return out


def build_edition_years(conn, quiet: bool = False) -> int:
    """Store the edition year beside each index, so it need not be re-derived.

    Recorded, and deliberately NOT used to weight the vote. The proposal was
    that later editors modernised their headwords, and it is a good idea, but
    the corpus says otherwise. Over the 1,648 spelling pairs these indexes
    print BOTH ways with a gap between the editions, the later-favoured form
    carries 518 'y' letters against the earlier form's 564, three Latin heads
    against two, and six '-our' endings against five: no signal. The widest
    gaps run the wrong way outright (Harsik to Harsyk over 79 years, Rivel to
    Ryvel, Hecham to Heccham). The later volumes here are the Inquisitions and
    the late Close Rolls, whose editors printed the manuscript spelling
    faithfully, while the Victorian volumes modernised more freely. Weighting
    by recency would therefore pull AWAY from modern spellings, and on the four
    places that prompted the question it does: Folkingham to Falkingham is
    argued for by five volumes averaging 1921, and Holme to Holm by five
    averaging 1924 against two averaging 1908.

    Eight of the 132 index volumes have no year in the cache. They are left
    NULL rather than dated by guess, which is the only honest weight for a
    volume whose edition is unknown."""
    conn.execute("CREATE TABLE IF NOT EXISTS index_editions ("
                 " volume_ia_id TEXT PRIMARY KEY, edition_year INTEGER)")
    conn.execute("DELETE FROM index_editions")
    years = edition_years()
    rows = [(v, years.get(v)) for (v,) in conn.execute(
        "SELECT DISTINCT volume_ia_id FROM printed_index")]
    conn.executemany("INSERT INTO index_editions (volume_ia_id, edition_year)"
                     " VALUES (?,?)", rows)
    conn.commit()
    known = sum(1 for _v, y in rows if y)
    if not quiet:
        print(f"index_editions: {known} of {len(rows)} volumes dated"
              f" ({len(rows) - known} unknown, left NULL)", file=sys.stderr)
    return known


def build_index_names(conn, quiet: bool = False) -> int:
    """Materialise the editors' choice of spelling, with its authority.

    Every row carries the volumes that printed the headword over the variant,
    those volumes' edition years, and the id of a ``printed_index`` row whose
    ``raw`` is the line it was read from. Nothing is copied that
    ``printed_index`` already holds: `evidence_id` points at the row, which
    carries the leaf, the column, the page references and the line itself, so
    a reader can be taken to the page rather than told about it. A volume
    whose edition year is not in the cache is written as null rather than
    guessed, so the record never implies an authority it does not have.

    Derived data: the table is rebuilt from the indexes every time, so a
    volume added or re-OCR'd changes the answer without anything to unpick."""
    conn.execute("CREATE TABLE IF NOT EXISTS index_names ("
                 " variant_fold TEXT NOT NULL, kind TEXT NOT NULL,"
                 " variant TEXT NOT NULL, headword TEXT NOT NULL,"
                 " margin INTEGER NOT NULL,"
                 " volumes TEXT, editions TEXT, evidence_id INTEGER,"
                 " PRIMARY KEY (variant_fold, kind))")
    for col, decl in (("volumes", "TEXT"), ("editions", "TEXT"),
                      ("evidence_id", "INTEGER")):
        if col not in {r[1] for r in conn.execute("PRAGMA table_info(index_names)")}:
            conn.execute(f"ALTER TABLE index_names ADD COLUMN {col} {decl}")
    conn.execute("DELETE FROM index_names")
    pairs, spellings = _load(conn)
    years = {v: y for v, y in conn.execute(
        "SELECT volume_ia_id, edition_year FROM index_editions")} \
        if table_exists(conn, "index_editions") else {}
    evidence = _evidence_index(conn)
    rows = []
    for kind in ("person", "place"):
        for vf, (cf, headword, margin) in standard_spellings(conn, kind).items():
            here = spellings[vf].most_common(1)[0][0] if spellings.get(vf) else vf
            vols = sorted(pairs.get((kind, cf, vf), ()))
            rows.append((vf, kind, here, headword, margin, json.dumps(vols),
                         json.dumps({v: years.get(v) for v in vols}),
                         next((evidence[(v, headword)] for v in vols
                               if (v, headword) in evidence), None)))
    conn.executemany(
        "INSERT INTO index_names (variant_fold, kind, variant, headword,"
        " margin, volumes, editions, evidence_id) VALUES (?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    if not quiet:
        dated = sum(1 for r in rows if any(json.loads(r[6]).values()))
        print(f"index_names: {len(rows):,} spellings the editors settle,"
              f" {dated:,} with a dated edition behind them", file=sys.stderr)
    return len(rows)


def _evidence_index(conn) -> dict:
    """(volume, headword) -> the printed_index row to show a reader.

    Built once. printed_index already holds the leaf, the column, the page
    references and the raw line, so a decision points at the row rather than
    copying its text about. A schema without an id (a minimal fixture) yields
    an empty map, and every decision then records "source not recorded", which
    is worth more than a plausible guess."""
    out: dict[tuple, int] = {}
    try:
        rows = conn.execute("SELECT id, volume_ia_id, headword FROM printed_index"
                            " ORDER BY id DESC")
    except sqlite3.OperationalError:
        return out
    for pid, vol, head in rows:
        out[(vol, head)] = pid          # DESC, so the lowest id per pair wins
    return out


def standardize_place_names(conn, quiet: bool = False,
                            placed: str | None = None) -> int:
    """Show a place under the name the editors file it under.

    Wyndesore is Windsor and Notingham is Nottingham, and the printed indexes
    say so in volume after volume. Display only, exactly as it is for people:
    ``canonical_name``, the slug and the recorded spellings never move, so
    links, place matching and every stored id survive untouched, and a rerun
    simply re-derives. The spelling that is being replaced is kept as an
    attested variant, so the place page still shows every form.

    Except a name `etl.placelink --place` wrote from the editors' index read
    by hand, which THIS corpus still holds (`placed_names`; `placed` names
    its ledger): location 3800 is the index's `Ashbourn [co. Derby]`, which
    prints its spelling `Ashborn-in-the-Peak` in one volume, under the
    two-volume bar, so this found no standard spelling, and re-deriving
    would show `Ashborn-in- The-Peak` again with nothing to say why."""
    if not table_exists(conn, "locations"):
        return 0
    cols = {r[1] for r in conn.execute("PRAGMA table_info(locations)")}
    for col in ("display_name", "display_source"):
        if col not in cols:
            conn.execute(f"ALTER TABLE locations ADD COLUMN {col} TEXT")
    from .placelink import placed_names
    kept = placed_names(conn, placed)      # an unreadable ledger raises
    std = standard_spellings(conn, "place")
    n = 0
    for lid, slug, canon, shown in conn.execute(
            "SELECT id, slug, canonical_name, display_name FROM locations"
    ).fetchall():
        if slug in kept:
            continue
        hit = std.get(fold_name(canon or ""))
        want = hit[1] if hit else canon
        # display_source is how the page can say WHY the name it prints is the
        # name it prints, which is the whole of the request: a reader should
        # see the standard form, the forms it stands for, and who chose
        conn.execute("UPDATE locations SET display_name = ?, display_source = ?"
                     " WHERE id = ?",
                     (want, "printed-index" if hit and want != canon else None,
                      lid))
        if hit and want != canon:
            n += 1
            # the corpus's own spelling is evidence too, and the place page
            # lists it: keep it where a reader can see what was collapsed
            conn.execute(
                "INSERT INTO location_variants (location_id, variant_name,"
                " frequency, source) VALUES (?,?,1,'corpus')"
                " ON CONFLICT(location_id, variant_name) DO NOTHING",
                (lid, canon))
    conn.commit()
    if not quiet:
        print(f"places: {n:,} shown under the name their index files them"
              f" under", file=sys.stderr)
    return n


# ---------------------------------------------------------------------------
# one man under two spellings


def merge_candidates(conn, min_volumes: int = MIN_XREF_VOLUMES) -> list:
    """Person rows that are one man under two spellings, on the editors' word.

    The same rule as the display name, applied to two records instead of one:
    one forename, and two surnames the printed indexes file under a single
    headword in more volumes than the reverse. Returns (keep, drop) pairs with
    the editors' margin.

    Three refusals, and each of them is a rule rather than a case:

    * **exactly one record on each side.** A person record is a conflation
      envelope, so several rows sharing a forename and surname mean the corpus
      has not settled who is who; folding two of those together would bury the
      question instead of answering it.
    * **a generation apart is two men.** The same forty-year test
      etl.people.merge_fragments applies, applied here, so a same-named father
      and son are never welded together by a spelling.
    * **a curator's record is never folded away.** A confirmed row stands.

    The better-attested record is the one kept, so the fewer links break. The
    name it displays under is the editors' spelling either way, because the
    family label decides that and not this."""
    from .forenames import forename_key
    from .people import generations_apart
    # IDENTITY comes from the groups, not from what we print: the editors
    # gather Burgh with de Burgo and Cherleton with Charlton, so those are one
    # man however he is spelt, and the English form is chosen afterwards. Using
    # the print rule here instead refused exactly the links the owner asked for,
    # because it declines to PRINT Latin and that is a different refusal.
    groups = name_groups(conn, "person", min_volumes)
    if not groups:
        return []
    display = standard_spellings(conn, "person", min_volumes)
    group_of: dict[str, int] = {}
    standard: dict[int, str] = {}
    for i, g in enumerate(groups):
        standard[i] = g["standard"]
        for f in g["folds"]:
            group_of[f] = i
    by_name: dict[tuple, list] = defaultdict(list)
    for r in conn.execute(
            "SELECT id, slug, canonical_name, display_name, forename, surname,"
            " COALESCE(status,'') AS status, entry_count, date_min, date_max"
            " FROM persons WHERE forename IS NOT NULL AND surname IS NOT NULL"
            " AND surname <> ''"):
        by_name[(forename_key(r["forename"]), fold_name(r["surname"]))].append(r)
    out = []
    for (fkey, sfold), here in by_name.items():
        gid = group_of.get(sfold)
        if gid is None:
            continue
        # the other spellings of this name that this forename is also recorded
        # under, one record each: more than one and the corpus has not settled
        # who is who, which is a question to leave open and not to bury
        others = [(f, by_name[(fkey, f)]) for f in groups[gid]["folds"]
                  if f != sfold and (fkey, f) in by_name]
        if len(here) != 1 or len(others) != 1 or len(others[0][1]) != 1:
            continue
        if sfold > others[0][0]:
            continue                      # judge each pair once
        a, b = others[0][1][0], here[0]
        if a["id"] == b["id"]:
            continue
        if a["status"] == "confirmed" or b["status"] == "confirmed":
            continue
        if generations_apart(a, b):
            continue
        keep, drop = ((a, b) if (a["entry_count"] or 0) >= (b["entry_count"] or 0)
                      else (b, a))
        # What to PRINT is the display rule's answer, not the group's. The
        # group exists to say these are one man and it ranks by edges, which
        # is why it will happily nominate Mortimar, a spelling no volume ever
        # heads a line with. Where the record kept is the Latin one and the
        # record folded into it is not, the vernacular is the name shown.
        shown = keep["surname"]
        if _latinises(drop["surname"] or "", shown or ""):
            shown = drop["surname"]
        hit = display.get(fold_name(shown or ""))
        out.append((keep, drop, hit[1] if hit else shown, groups[gid]["margin"]))
    out.sort(key=lambda t: (-(t[1]["entry_count"] or 0), t[1]["slug"] or ""))
    return out


def merge_one_man_twice_named(conn, quiet: bool = False) -> int:
    """Fold them, rather than ask about them one by one.

    The editors settled these spellings, and the site already prints both
    records under the same standard name; leaving them as two profiles asks a
    reader to notice that John de Hothum and John de Hotham are the same
    bishop. That is the rule doing half its work. This is the other half, and
    it is the corpus's own doctrine: a person record is an envelope named by a
    name, so two rows the editors give one name are one envelope
    (etl.people.merge_fold_duplicates says the same thing about two rows that
    are already spelt alike).

    The record that survives is then shown under the editors' spelling, even
    where the two spellings sound different enough to key different families
    (Moubray and Mowbray do). One rule decided that these are one man; the
    same rule says which of his two names to print, and it would be a strange
    result to fold him together and then call him by the form the editors
    were correcting.

    Reversible where it is wrong, by the channels that already exist: a split
    in data/person_overrides.json, or a row in data/aalt/person_splits.csv."""
    from .people import _merge_person, recount, shown_as
    # A merge deletes the other record, so unless its name and the reason are
    # written down first the evidence goes with it. This is the only place the
    # corpus can say why two profiles became one.
    conn.execute("CREATE TABLE IF NOT EXISTS person_name_merges ("
                 " person_id INTEGER NOT NULL, merged_slug TEXT NOT NULL,"
                 " merged_name TEXT NOT NULL, headword TEXT NOT NULL,"
                 " margin INTEGER NOT NULL, volumes TEXT, editions TEXT,"
                 " evidence_id INTEGER, PRIMARY KEY (person_id, merged_slug))")
    conn.execute("DELETE FROM person_name_merges")
    lookup = {}
    if table_exists(conn, "index_names"):
        lookup = {r[0]: (r[1], r[2], r[3]) for r in conn.execute(
            "SELECT variant_fold, volumes, editions, evidence_id"
            " FROM index_names WHERE kind = 'person'")}
    pairs = merge_candidates(conn)
    for keep, drop, headword, margin in pairs:
        prov = lookup.get(fold_name(drop["surname"] or "")) \
            or lookup.get(fold_name(keep["surname"] or "")) or (None, None, None)
        conn.execute(
            "INSERT OR REPLACE INTO person_name_merges (person_id, merged_slug,"
            " merged_name, headword, margin, volumes, editions, evidence_id)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (keep["id"], drop["slug"] or "", drop["canonical_name"], headword,
             margin, prov[0], prov[1], prov[2]))
        _merge_person(conn, drop["id"], keep["id"])
        want = shown_as(keep["canonical_name"], keep["surname"], headword)
        if want != (keep["display_name"] or keep["canonical_name"]):
            conn.execute("UPDATE persons SET display_name = ? WHERE id = ?",
                         (want, keep["id"]))
    if pairs:
        recount(conn)
    conn.commit()
    if not quiet:
        print(f"index spellings: {len(pairs):,} records folded into the man"
              f" the editors say they are", file=sys.stderr)
    return len(pairs)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="etl.indexnames", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/rolls.db")
    ap.add_argument("--dry-run", action="store_true",
                    help="say what the editors settle, and change nothing")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    conn = db_connect(args.db)
    conn.row_factory = sqlite3.Row
    if args.dry_run:
        for kind in ("person", "place"):
            print(f"{kind}: {len(standard_spellings(conn, kind)):,} spellings"
                  f" the editors settle")
        print(f"person records the same rule folds together:"
              f" {len(merge_candidates(conn)):,}")
        conn.close()
        return 0
    build_edition_years(conn, args.quiet)
    build_index_names(conn, args.quiet)
    standardize_place_names(conn, args.quiet)
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
