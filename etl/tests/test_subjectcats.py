"""The editors' index tags: what is taken whole, and what may never fold."""
import csv
import sqlite3

from etl.subjectcats import (COLS, derive, fold_variants, index_heads, load,
                             partners, refusal, see_links, spelling_links,
                             write)


def _db():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INTEGER,"
        " page_number INTEGER, entry_text TEXT);"
        "CREATE TABLE persons (id INTEGER PRIMARY KEY, surname TEXT);"
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, canonical_name TEXT);"
        "CREATE TABLE printed_index (volume_ia_id TEXT, headword TEXT,"
        " forename TEXT, county TEXT, page_refs TEXT, see TEXT);"
        "INSERT INTO volumes VALUES (1,'patent/ia_volA'),(2,'patent/ia_volB');"
        "INSERT INTO persons VALUES (1,'Beauchamp'),(2,'Bench');"
        "INSERT INTO locations VALUES (1,'Gloucester');")
    c.executemany("INSERT INTO entries VALUES (?,?,?,?)",
                  [(i, 1 + (i > 5), i, f"entry {i}") for i in range(1, 11)])
    rows = [
        # a subject two volumes print, never with a forename
        ("volA", "Murage", "", "", "[1,2]", None),
        ("volB", "Murage", "", "", "[7]", None),
        # a subject our persons table calls a family, and the editors never
        # give a forename: the two do not agree, so it stays a subject
        ("volA", "Bench", "", "", "[3]", None),
        ("volB", "Bench", "", "", "[8]", None),
        # a family: our table AND the editors agree
        ("volA", "Beauchamp", "John", "", "[4]", None),
        ("volB", "Beauchamp", "", "", "[9]", None),
        # a place the gazetteer holds
        ("volA", "Gloucester", "", "", "[5]", None),
        ("volB", "Gloucester", "", "", "[10]", None),
        # a place the editors give a county
        ("volA", "Weston", "", "Salop", "[5]", None),
        ("volB", "Weston", "", "Salop", "[10]", None),
        # one volume only
        ("volA", "Netiiwikoobert", "", "", "[1]", None),
        # the editors' own spelling normalisation: two strings, one head
        ("volA", "Muragge", "", "", "[2]", "Murage"),
        ("volB", "Muragge", "", "", "[7]", "Murage"),
        # and their classification: two unlike heads, one filed under the other
        ("volA", "Pavage", "", "", "[1]", None),
        ("volB", "Pavage", "", "", "[7]", None),
        ("volA", "Wall building", "", "", "[]", "Murage"),
        ("volB", "Wall building", "", "", "[]", "Murage"),
    ]
    c.executemany("INSERT INTO printed_index VALUES (?,?,?,?,?,?)", rows)
    return c


def _rows():
    return {r["term"]: r for r in derive(_db())[0]}


def test_a_head_the_editors_never_give_a_forename_is_a_subject():
    """Our persons table alone reads Bench, Wardrobe and Council as families
    and killed 60,679 citations doing it. It vetoes only with the editors."""
    assert "Bench" in _rows()
    assert "Beauchamp" not in _rows()


def test_places_stay_in_the_place_layer():
    """The site draws one picture of a thing once."""
    got = _rows()
    assert "Gloucester" not in got and "Weston" not in got


def test_a_head_one_volume_printed_is_a_misreading_not_a_habit():
    assert "Netiiwikoobert" not in _rows()


def test_every_citation_the_editors_made_becomes_a_tag():
    """The floor: a page the editors cited reaches every entry on it."""
    got = _rows()
    # Murage is cited on pages 1, 2 (volA) and 7 (volB); one entry per page
    assert got["Murage"]["citations"] == 3
    assert got["Murage"]["entries"] == 3


def test_a_phonetic_near_miss_never_folds_on_its_own():
    """The bug this project paid for in etl/people.py: a skeleton is for
    BLOCKING, never for DECIDING. 'Wheston. See Whetstone.' skeletonises onto
    'Weston' and welded two families together. Only an editor's own
    cross-reference folds anything here."""
    heads = index_heads(_db())
    kept = {k: h for k, h in heads.items() if k in ("murage", "muragge",
                                                    "pavage", "bench")}
    # no links at all: nothing folds, however alike the strings
    assert set(fold_variants(kept, []).values()) == set(kept)


def test_the_editors_own_cross_reference_does_fold():
    got = _rows()
    assert "Muragge" not in got
    assert "muragge" in got["Murage"]["spellings"]
    # and the surviving form is the one the most volumes print
    assert got["Murage"]["index_volumes"] == 2


def test_a_folded_spelling_still_finds_its_head():
    """A reader filtering on what one volume printed must get the subject and
    not one volume's spelling of it. That is the whole point of folding."""
    import tempfile, os
    rows, _refused = derive(_db())
    path = os.path.join(tempfile.mkdtemp(), "subject_categories.csv")
    write(rows, path)
    got = load(path)
    assert got["muragge"]["term"] == "Murage"
    assert got["murage"]["term"] == "Murage"


def test_only_spelling_see_lines_fold_and_classifying_ones_do_not():
    db = _db()
    spellings = dict(spelling_links(db))
    assert spellings.get("muragge") == "murage"
    # a dissimilar pair is the editors CLASSIFYING, and must not fold
    assert "wall building" not in spellings
    assert see_links(db).get("murage") == {"wall building"}


def test_partners_need_more_than_one_shared_page():
    assert partners({"a": {("v", 1)}, "b": {("v", 1)}}) == {}


def test_every_row_is_attributed_and_proposed():
    for r in derive(_db())[0]:
        assert r["status"] == "proposed"
        assert r["decided_by"] == "etl.subjectcats"
        assert r["note"].strip()
        assert set(r) == set(COLS)


def test_a_rejected_head_stops_tagging_and_unfolds_its_spellings(tmp_path):
    """A rejection has to reach the entries or the review screen is
    decoration."""
    out = str(tmp_path / "c.csv")
    rows, _ = derive(_db())
    write(rows, out)
    with open(out, encoding="utf-8", newline="") as f:
        kept = list(csv.DictReader(f))
    for r in kept:
        if r["term"] == "Murage":
            r["status"] = "rejected"
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(kept)
    got = load(out)
    assert "murage" not in got and "muragge" not in got


def test_refusal_names_a_reason_a_curator_would_use():
    h = {"records": 10, "forename": 9, "county": 0, "volumes": {"v1", "v2"}}
    assert refusal("smith", h, set(), set()) == \
        "a person: the editors give it a forename"
    h2 = {"records": 10, "forename": 0, "county": 9, "volumes": {"v1", "v2"}}
    assert refusal("weston", h2, set(), set()) == \
        "a place: the editors give it a county"
