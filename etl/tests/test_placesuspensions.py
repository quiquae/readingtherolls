"""A suspension mark is not a misreading -- `etl.placeaudit.settled_folds`
names the gap and steps around it; this is the pass that fills it."""
from __future__ import annotations

import csv
import sqlite3

import pytest

from etl.io import ACTED, CONFIRMED, PROPOSED, REJECTED
from etl.locations import EXACT, INFERRED, UNCERTAIN
from etl.placesuspensions import (COLS, derive, is_suspended, load,
                                  record_settled, stem_of, write)


@pytest.fixture()
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, canonical_name TEXT,"
        " county TEXT, latitude REAL, longitude REAL, geocoding_source TEXT,"
        " entry_count INTEGER DEFAULT 0);"
        "CREATE TABLE location_variants (id INTEGER PRIMARY KEY,"
        " location_id INTEGER, variant_name TEXT, frequency INTEGER);"
        "CREATE TABLE printed_index (id INTEGER PRIMARY KEY,"
        " volume_ia_id TEXT, headword TEXT, entry_type TEXT, county TEXT,"
        " see TEXT, see_also TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, location_id INTEGER,"
        " volume_id INTEGER);")
    return c


def _place(conn, name, county=None, lat=None, src="none", n=0):
    conn.execute(
        "INSERT INTO locations (canonical_name, county, latitude, longitude,"
        " geocoding_source, entry_count) VALUES (?,?,?,?,?,?)",
        (name, county, lat, None if lat is None else 0.0, src, n))
    return conn.execute("SELECT id FROM locations WHERE canonical_name = ?",
                        (name,)).fetchone()[0]


def _variant(conn, location_id, name, freq=1):
    conn.execute("INSERT INTO location_variants (location_id, variant_name,"
                " frequency) VALUES (?,?,?)", (location_id, name, freq))


def _index(conn, headword, see=None, see_also=None, entry_type="place",
          county=None, volume="v1"):
    import json as _json
    conn.execute(
        "INSERT INTO printed_index (volume_ia_id, headword, entry_type,"
        " county, see, see_also) VALUES (?,?,?,?,?,?)",
        (volume, headword, entry_type, county, see,
         _json.dumps(see_also or [])))


def _entries(conn, location_id, volume_ids):
    conn.executemany("INSERT INTO entries (location_id, volume_id) VALUES"
                     " (?,?)", [(location_id, v) for v in volume_ids])


def _one(conn, suspended, vetoed=None):
    rows = derive(conn, vetoed=set() if vetoed is None else vetoed)
    hit = [r for r in rows if r["suspended"] == suspended]
    assert hit, f"{suspended!r} not among the suspended rows derived: " \
                f"{[r['suspended'] for r in rows]}"
    return hit[0]


# ---------------------------------------------------------------------------
# recognising the mark
# ---------------------------------------------------------------------------
def test_is_suspended_reads_the_mark_through_trailing_scan_debris():
    assert is_suspended("Glouc'")
    assert is_suspended("Glouc’")
    assert is_suspended("Glouc'.]")          # a scanned closing bracket after it
    assert not is_suspended("Glouc")
    assert not is_suspended("King's Cliffe")  # an apostrophe INSIDE a name


def test_stem_of_reads_off_only_the_mark():
    assert stem_of("Glouc'") == "Glouc"
    assert stem_of("Glouc'.]") == "Glouc"
    assert stem_of("King's") == "King's"      # not a suspension; untouched


# ---------------------------------------------------------------------------
# the three verdicts
# ---------------------------------------------------------------------------
def test_an_attested_spelling_is_exact(conn):
    """"Wudestok'" equal-matches an attested spelling of Woodstock (the
    corpus's own "Wudestok", not the modernised name) and is settled without
    needing the index at all."""
    wood = _place(conn, "Woodstock", county="Oxfordshire", lat=51.85,
                 src="os_gazetteer", n=6901)
    _variant(conn, wood, "Wudestok")
    _place(conn, "Wudestok'", n=404)
    row = _one(conn, "Wudestok'")
    assert row["verdict"] == EXACT
    assert row["target"] == "Woodstock"
    assert row["equal_match"] == "yes"


def test_a_bare_prefix_alone_is_only_inferred(conn):
    """The prefix rule proposes; by itself it does not decide. No index, no
    co-occurrence -- so a unique prefix candidate is INFERRED, not EXACT."""
    windsor = _place(conn, "Windsor", county="Berkshire", lat=51.48,
                     src="os_gazetteer", n=11369)
    _variant(conn, windsor, "Windesore")
    _place(conn, "Windes'", n=511)
    row = _one(conn, "Windes'")
    assert row["verdict"] == INFERRED
    assert row["target"] == "Windsor"


def test_a_unique_prefix_promoted_by_cooccurrence(conn):
    """Same shape as above, except the suspended form and the candidate now
    share most of the suspended form's own volumes: the chancery's own
    evidence that they are the same dateline habit, enough on its own to
    promote a unique prefix to EXACT."""
    wood = _place(conn, "Woodstock", county="Oxfordshire", lat=51.85,
                 src="os_gazetteer", n=6901)
    _variant(conn, wood, "Wodestoke")
    susp = _place(conn, "Wodest'", n=121)
    _entries(conn, wood, [1, 2, 3])
    _entries(conn, susp, [1, 2])
    row = _one(conn, "Wodest'")
    assert row["verdict"] == EXACT
    assert row["tier"] == "prefix"
    assert row["target"] == "Woodstock"


def test_two_candidates_the_rolls_do_not_choose_between_stay_uncertain(conn):
    """"Wint'" prefixes an attested Latin spelling of Winchester (Wintonia)
    AND an attested spelling of Wintringham, a real, separate Yorkshire
    village. Neither is an exact spelling of the stem, both are trusted
    places, and nothing here sorts them -- so the row must say so rather
    than guess, exactly the shape of ambiguity a prefix rule alone cannot
    close."""
    winchester = _place(conn, "Winchester", county="Hampshire", lat=51.06,
                       src="os_gazetteer", n=3328)
    _variant(conn, winchester, "Wintonia")
    wintringham = _place(conn, "Wintringham", county="Yorkshire", lat=54.1,
                         src="os_gazetteer", n=50)
    _variant(conn, wintringham, "Wintringeham")
    _place(conn, "Wint'", n=20)
    row = _one(conn, "Wint'")
    assert row["verdict"] == UNCERTAIN
    assert "Winchester" in row["candidates"] and "Wintringham" in row["candidates"]


def test_an_equal_match_is_preferred_outright_over_a_rival_prefix(conn):
    """"Winton'" stops exactly at a complete, real word: Winton, Westmorland,
    a separately-indexed place in its own right. That the same stem also
    PREFIXES Winchester's Latin form (Wintonia) does not reopen the
    question -- stopping precisely at another place's whole name is stronger
    evidence than merely prefixing a longer one, so the equal match wins
    outright rather than being weighed against it."""
    winchester = _place(conn, "Winchester", county="Hampshire", lat=51.06,
                       src="os_gazetteer", n=3328)
    _variant(conn, winchester, "Wintonia")
    _place(conn, "Winton", county="Westmorland", n=3)
    for v in ("v1", "v2", "v3"):
        _index(conn, "Winton", entry_type="place", county="Westmorland",
              volume=v)
    _place(conn, "Winton'", n=98)
    row = _one(conn, "Winton'")
    assert row["verdict"] == EXACT
    assert row["target"] == "Winton"


def test_the_index_beats_a_string_rule_that_finds_nothing(conn):
    """"Bading'" is not a prefix of "Reading" by even one letter -- the two
    do not share a first letter -- and the printed index says it anyway,
    across two volumes. Index-first evidence has to be able to win cases the
    prefix rule cannot reach at all."""
    _place(conn, "Reading", county="Berkshire", lat=51.45, src="os_gazetteer",
          n=3585)
    _index(conn, "Bading", see="Reading", entry_type="cross_reference",
          volume="v1")
    _index(conn, "Bading", see="Reading", entry_type="cross_reference",
          volume="v2")
    _place(conn, "Bading'", n=40)
    row = _one(conn, "Bading'")
    assert row["verdict"] == EXACT
    assert row["target"] == "Reading"
    assert row["index_volumes"] == 2


def test_a_single_volume_reference_is_only_inferred(conn):
    """The same caution `etl.people.MIN_XREF_VOLUMES` already applies to
    every other cross-reference in this project: one OCR'd line is a scanner
    reading, not the editors speaking."""
    _place(conn, "Knaresborough", county="Yorkshire", lat=54.0,
          src="os_gazetteer", n=200)
    _index(conn, "Cnareburg", see="Knaresborough", entry_type="cross_reference")
    _place(conn, "Cnareburg'", n=12)
    row = _one(conn, "Cnareburg'")
    assert row["verdict"] == INFERRED
    assert row["target"] == "Knaresborough"


def test_a_headword_that_fans_out_is_not_evidence(conn):
    """"Glouc" cross-references a dozen unrelated Gloucestershire villages
    because an index harvest mistook ", co. Glouc." for a cross-reference
    line. `etl.placeaudit.MANY_CLAIMANTS` names this shape of noise
    elsewhere (fold_conflicts' "half-a-headword"); it must refuse it here
    too, and fall back to whatever the corpus itself supports."""
    gloucester = _place(conn, "Gloucester", county="Gloucestershire",
                       lat=51.86, src="os_gazetteer", n=2211)
    _variant(conn, gloucester, "Gloucestre")
    for target in ("Bisley", "Newnham", "Stanley", "Tewkesbury"):
        _index(conn, "Glouc", see=target, entry_type="cross_reference")
    _place(conn, "Glouc'", n=169)
    row = _one(conn, "Glouc'")
    # the fanned-out index rows are ignored; Gloucester still wins on the
    # corpus's own prefix evidence, just without the index's help
    assert row["target"] == "Gloucester"
    assert row["index_volumes"] == 0


def test_a_bare_qualifier_is_never_a_resolution_target(conn):
    """The printed indexes invert a qualifier onto its own headword
    ("Lynn, West"), and a harvest that does not know that files "West" as a
    place in a dozen counties. `etl.locations.PLACE_QUALIFIERS` keeps this
    project from ever reading that as a real name, here as everywhere else."""
    _place(conn, "West", n=369)          # NOT grounded: only the index names it
    for i, county in enumerate(("Kent", "Norfolk", "Essex")):
        _index(conn, "West", entry_type="place", county=county, volume=f"v{i}")
    _place(conn, "Westel'", n=5)
    row = _one(conn, "Westel'")
    assert row["verdict"] == UNCERTAIN
    assert "West" not in row["candidates"].split(" | ")


def test_a_suspended_form_is_never_itself_a_resolution_target(conn):
    """Resolving one abbreviation onto another unexpanded one only moves the
    problem: "Wyndesor'" must never be handed out as though it were an
    answer for a different suspended form."""
    for i in range(3):
        _index(conn, "Wyndesor", entry_type="place", county="Berks",
              volume=f"v{i}")
    _place(conn, "Wyndesor'", n=9)
    _place(conn, "Wyndes'", n=16)
    row = _one(conn, "Wyndes'")
    assert "Wyndesor" not in row["candidates"]
    assert row["verdict"] == UNCERTAIN


def test_scan_wreckage_is_never_a_resolution_target(conn):
    """A location row whose own name is scan debris ("Langley.)" -- a
    bracket that never opened) must never be proposed as the place a
    suspension abbreviates: this pass writes the target's name into
    `place_decisions.csv`, and it has to be a name."""
    _place(conn, "Langley.)", county="Hertfordshire", lat=51.8,
          src="os_gazetteer", n=2)
    _place(conn, "Kings Langley", county="Hertfordshire", lat=51.7,
          src="os_gazetteer", n=200)
    _index(conn, "Langel", see="Kings Langley", entry_type="cross_reference")
    _place(conn, "Langel'", n=1)
    row = _one(conn, "Langel'")
    assert row["target"] != "Langley.)"


def test_incoherent_variants_are_dropped_unless_the_location_is_grounded(conn):
    """id 4177 in the served corpus is "Chipping", holding "Norton",
    "Campden" and "Shipen" at one attestation apiece -- an index line
    ("Chipping, Norton, Chepyngnorton, co. Oxford") that was split on its
    commas as though each fragment were a headword, folded onto one
    ungrounded row. A suspended "Norton'" must not read as Chipping.
    Grounded rows are exempt on purpose: Shrewsbury holds "Salop", which
    shares no letters worth mentioning with "Shrewsbury" -- it is the
    Latin/Norman county name, not scribal noise -- and a coordinate already
    settles that row's identity independently of what it happens to look
    like."""
    chipping = _place(conn, "Chipping", n=1)
    for i in range(3):
        _index(conn, "Chipping", entry_type="place", county="Oxford",
              volume=f"v{i}")
    for v in ("Campden", "Chepyngnorton", "Norton", "Shipen"):
        _variant(conn, chipping, v)
    _place(conn, "Norton'", n=4)

    shrewsbury = _place(conn, "Shrewsbury", county="Shropshire", lat=52.7,
                        src="os_gazetteer", n=369)
    _variant(conn, shrewsbury, "Salop")
    _place(conn, "Salop'", n=10)

    rows = derive(conn, vetoed=set())
    by_key = {r["suspended"]: r for r in rows}
    assert by_key["Norton'"]["verdict"] == UNCERTAIN
    assert by_key["Norton'"]["target"] != "Chipping"
    assert by_key["Salop'"]["verdict"] == EXACT
    assert by_key["Salop'"]["target"] == "Shrewsbury"


def test_scanner_copies_of_one_name_collapse_to_a_single_candidate(conn):
    """Several trusted rows sharing one fold (Westminster has seven among the
    real corpus's trusted rows: "W Estminster", "West Minster", each its own
    location) are one name counted several times, not several candidates: an
    ambiguity has to survive collapsing before it counts as one."""
    _place(conn, "Westminster", county="Middlesex", lat=51.5,
          src="os_gazetteer", n=182931)
    _place(conn, "W Estminster", n=253)   # a scanner-split duplicate row
    _place(conn, "Westminster.)", n=100)  # another
    _place(conn, "Westminster'", n=8)
    row = _one(conn, "Westminster'")
    assert row["verdict"] == EXACT
    assert row["target"] == "Westminster"


def test_a_curator_veto_is_obeyed(conn):
    """A pair the decisions file keeps apart must stay apart however the
    measures fall, the same unconditional refusal `settled_folds` gives a
    veto."""
    from etl.textnorm import fold_name
    wood = _place(conn, "Woodstock", county="Oxfordshire", lat=51.85,
                 src="os_gazetteer", n=6901)
    _variant(conn, wood, "Wudestoke")
    _place(conn, "Wudestok'", n=404)
    veto = {frozenset((fold_name("Wudestok"), fold_name("Woodstock")))}
    row = _one(conn, "Wudestok'", vetoed=veto)
    assert row["verdict"] == UNCERTAIN


def test_too_short_a_stem_is_uncertain_not_a_guess(conn):
    _place(conn, "S'", n=3)
    row = _one(conn, "S'")
    assert row["verdict"] == UNCERTAIN


def test_every_row_groups_cleanly(conn):
    """derive() must classify EVERY suspended row into exactly one of the
    three verdicts, with candidate evidence that round-trips through the CSV
    columns -- the shape `web.curate`'s generic tests expect of any decision
    file."""
    wood = _place(conn, "Woodstock", county="Oxfordshire", lat=51.85,
                 src="os_gazetteer", n=6901)
    _variant(conn, wood, "Wudestoke")
    _place(conn, "Wudestok'", n=404)
    _place(conn, "Nowhere'", n=1)
    rows = derive(conn, vetoed=set())
    assert {r["verdict"] for r in rows} <= {EXACT, INFERRED, UNCERTAIN}
    assert set(rows[0]) == set(COLS)


# ---------------------------------------------------------------------------
# acting: EXACT verdicts are written into place_decisions.csv as ACTED
# ---------------------------------------------------------------------------
def test_record_settled_writes_acted_rows_with_a_measured_reason(tmp_path):
    path = tmp_path / "place_decisions.csv"
    rows = [
        {"suspended": "Wudestok'", "target": "Woodstock", "verdict": EXACT,
         "note": "Woodstock: the stem is an attested spelling of it"},
        {"suspended": "Windes'", "target": "Windsor", "verdict": INFERRED,
         "note": "Windsor: the stem prefixes an attested spelling of it"},
        {"suspended": "Wint'", "target": "", "verdict": UNCERTAIN,
         "note": "no candidate"},
    ]
    added, promoted = record_settled(rows, path=str(path))
    assert added == 1 and promoted == 0
    with open(path, encoding="utf-8", newline="") as f:
        written = list(csv.DictReader(f))
    assert len(written) == 1
    assert written[0]["name_a"] == "Wudestok'"
    assert written[0]["name_b"] == "Woodstock"
    assert written[0]["verdict"] == "same"
    assert written[0]["status"] == ACTED
    assert written[0]["decided_by"] == "etl.placesuspensions"


def test_record_settled_promotes_an_existing_proposal_never_a_human_verdict(tmp_path):
    """The other half of the contract `act_on_proposals` already keeps: a row
    a human confirmed or rejected, or one an earlier run already acted on,
    passes through untouched; only a bare `proposed` row moves."""
    path = tmp_path / "place_decisions.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["name_a", "name_b", "verdict", "status",
                               "decided_by", "note"])
        w.writeheader()
        w.writerow({"name_a": "Glouc'", "name_b": "Gloucester",
                   "verdict": "same", "status": PROPOSED,
                   "decided_by": "claude-fable-5", "note": "a guess"})
        w.writerow({"name_a": "Certain'", "name_b": "Somewhere",
                   "verdict": "same", "status": CONFIRMED,
                   "decided_by": "creaghfactor", "note": "checked by hand"})
        w.writerow({"name_a": "Refused'", "name_b": "Elsewhere",
                   "verdict": "same", "status": REJECTED,
                   "decided_by": "creaghfactor", "note": "wrong"})
    rows = [
        {"suspended": "Glouc'", "target": "Gloucester", "verdict": EXACT,
         "note": "Gloucester: measured independently"},
        {"suspended": "Certain'", "target": "Somewhere", "verdict": EXACT,
         "note": "measured too"},
        {"suspended": "Refused'", "target": "Elsewhere", "verdict": EXACT,
         "note": "measured too"},
    ]
    added, promoted = record_settled(rows, path=str(path))
    assert added == 0            # every key already existed
    assert promoted == 1         # only the bare-proposed one moved
    with open(path, encoding="utf-8", newline="") as f:
        by_key = {r["name_a"]: r for r in csv.DictReader(f)}
    assert by_key["Glouc'"]["status"] == ACTED
    assert by_key["Glouc'"]["decided_by"] == "etl.placesuspensions"
    assert by_key["Certain'"]["status"] == CONFIRMED
    assert by_key["Certain'"]["decided_by"] == "creaghfactor"
    assert by_key["Refused'"]["status"] == REJECTED


# ---------------------------------------------------------------------------
# load()
# ---------------------------------------------------------------------------
def test_load_returns_only_exact_rows_not_rejected(tmp_path):
    path = tmp_path / "place_suspensions.csv"
    write([
        {"suspended": "Wudestok'", "stem": "Wudestok", "entries": 404,
         "verdict": EXACT, "tier": "strong", "target": "Woodstock",
         "equal_match": "yes", "index_volumes": 0, "shared_volumes": 0,
         "total_volumes": 0, "candidates": "Woodstock", "status": "proposed",
         "decided_by": "etl.placesuspensions", "note": "x"},
        {"suspended": "Windes'", "stem": "Windes", "entries": 511,
         "verdict": INFERRED, "tier": "prefix", "target": "Windsor",
         "equal_match": "no", "index_volumes": 0, "shared_volumes": 0,
         "total_volumes": 0, "candidates": "Windsor", "status": "proposed",
         "decided_by": "etl.placesuspensions", "note": "x"},
        {"suspended": "Rejected'", "stem": "Rejected", "entries": 1,
         "verdict": EXACT, "tier": "strong", "target": "Nowhere",
         "equal_match": "yes", "index_volumes": 0, "shared_volumes": 0,
         "total_volumes": 0, "candidates": "Nowhere", "status": "rejected",
         "decided_by": "creaghfactor", "note": "wrong"},
    ], path=str(path))
    got = load(str(path))
    assert got == {"Wudestok'": "Woodstock"}


def test_load_of_a_missing_file_is_empty_not_an_error():
    assert load("/no/such/file/place_suspensions.csv") == {}
