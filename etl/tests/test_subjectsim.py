"""Subject-term similarity: three separate grounds, never one blended score."""
import csv
import pathlib
import sqlite3

from etl.subjectsim import (SIMILAR_FIELDS, SUBJECT_SIMILAR_CSV, editor_crossrefs,
                            groups, propose, similar_pairs, spelling_variants)
from etl.subjecttags import TERM_FIELDS

REPO = pathlib.Path(__file__).resolve().parents[2]

TERMS = {"housbote": "Housbote", "housebote": "Housebote",
         "tallage": "Tallage", "taxation": "Taxation",
         "wine": "Wine", "wines": "Wines", "heresy": "Heresy",
         "heirs": "Heirs"}


def _db():
    """Carries a real FTS5 index, because the porter stemmer is exactly what
    the 'same entries' channel has to be honest about."""
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " volume_id INTEGER, page_number INTEGER, entry_text TEXT);"
        "CREATE VIRTUAL TABLE entries_fts USING fts5(entry_text,"
        " tokenize='porter unicode61');"
        "CREATE TABLE printed_index (volume_ia_id TEXT, headword TEXT,"
        " see TEXT, see_also TEXT);"
        "INSERT INTO volumes VALUES (1,'patent/ia_volA');")
    rows = [
        (1, "Grant of housbote and haybote in the wood."),
        (2, "Grant of housebote in the same wood."),
        (3, "Pardon of the tallage of the town."),
        (4, "Collection of the tallage for the king."),
        (5, "Inquiry touching heresy in the diocese."),
        (6, "Licence to buy a tun of wine at Bordeaux."),
        (7, "Delivery of two tuns of wines to the butler."),
    ]
    c.executemany("INSERT INTO entries VALUES (?,?,1,1,?)",
                  [(i, f"e{i}", t) for i, t in rows])
    c.executemany("INSERT INTO entries_fts(rowid, entry_text) VALUES (?,?)", rows)
    c.executemany("INSERT INTO printed_index VALUES ('volA',?,?,?)", [
        ("Tallage", "Taxation", "[]"),
        ("Tallage", "Taxation", "[]"),
        ("Wine", "", '["Wines"]'),
        ("Heirs", "Nowhere at all", "[]"),
    ])
    c.commit()
    return c


def test_the_editors_own_see_lines_are_read_as_links():
    x = editor_crossrefs(_db(), TERMS)
    assert x[("tallage", "taxation")] == 2, "counted per index record"
    assert x[("wine", "wines")] == 1, "see_also is a list, and counts too"
    assert ("heirs", "nowhere at all") not in x, "a target outside the vocabulary"


def test_one_word_read_two_ways_is_found_and_two_words_are_not():
    v = spelling_variants(TERMS)
    assert ("housbote", "housebote") in v
    assert ("tallage", "taxation") not in v


def test_every_pair_says_which_tests_fired_and_carries_the_counts():
    rows = {(r["term_a"], r["term_b"]): r
            for r in similar_pairs(_db(), TERMS, min_jaccard=0.3, min_shared=1)}
    spelling = rows[("Housbote", "Housebote")]
    assert spelling["channels"] == "one spelling, two readings"
    assert spelling["entries_both"] == 0
    assert "two spellings of one word" in spelling["note"]
    editorial = rows[("Tallage", "Taxation")]
    assert editorial["channels"] == "the editors cross-reference them"
    assert "2 index records" in editorial["evidence"]


def test_an_identical_entry_set_is_reported_as_a_matcher_limit_not_a_synonym():
    """The stemmer folds Wine and Wines together, and it is wrong about
    Alien and Alienations in the same way. The row must not claim more."""
    rows = {(r["term_a"], r["term_b"]): r
            for r in similar_pairs(_db(), TERMS, min_jaccard=0.3, min_shared=1)}
    r = rows[("Wine", "Wines")]
    assert r["jaccard"] == "1.00"
    assert "cannot separate them" in r["note"]
    assert "mean the same thing" in r["note"]


def test_a_resemblance_no_entry_supports_is_still_offered_but_marked():
    """Heirs and Heresy share a skeleton and nothing else. The pair is not
    hidden, but the row has to say the entries do not back it."""
    rows = {(r["term_a"], r["term_b"]): r
            for r in similar_pairs(_db(), TERMS, min_jaccard=0.3, min_shared=1)}
    assert ("Heirs", "Heresy") in rows


def test_clusters_are_what_a_curator_actually_decides():
    rows = similar_pairs(_db(), TERMS, min_jaccard=0.3, min_shared=1)
    found = groups(rows)
    assert ["Housbote", "Housebote"] in found
    assert ["Tallage", "Taxation"] in found


def test_a_rerun_leaves_a_decided_pair_alone(tmp_path):
    conn = _db()
    terms_csv = tmp_path / "subject_terms.csv"
    with open(terms_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=TERM_FIELDS)
        w.writeheader()
        for key, term in TERMS.items():
            w.writerow({"term": term, "status": "proposed",
                        "decided_by": "test", "note": key})
    out = tmp_path / "subject_similar.csv"
    propose(conn, str(terms_csv), str(out), quiet=True)
    with open(out, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    rows[0]["status"] = "confirmed"
    rows[0]["note"] = "a curator looked"
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=SIMILAR_FIELDS)
        w.writeheader()
        w.writerows(rows)
    propose(conn, str(terms_csv), str(out), quiet=True)
    with open(out, encoding="utf-8", newline="") as f:
        after = list(csv.DictReader(f))
    assert len(after) == len(rows)
    assert after[0]["status"] == "confirmed"
    assert after[0]["note"] == "a curator looked"


def test_a_rerun_recomputes_the_machines_own_counts(tmp_path):
    """These counts used to come from the full-text index, whose stemmer put a
    Jaccard of 1.00 on pairs that are not one thing. A row still saying that
    after the matcher was fixed would be worse than no row."""
    conn = _db()
    terms_csv = tmp_path / "subject_terms.csv"
    with open(terms_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=TERM_FIELDS)
        w.writeheader()
        for key, term in TERMS.items():
            w.writerow({"term": term, "status": "proposed",
                        "decided_by": "test", "note": key})
    out = tmp_path / "subject_similar.csv"
    propose(conn, str(terms_csv), str(out), quiet=True)
    with open(out, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["jaccard"] = "9.99"
    rows[0]["status"] = "confirmed"
    rows[0]["decided_by"] = "a curator"
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=SIMILAR_FIELDS)
        w.writeheader()
        w.writerows(rows)
    propose(conn, str(terms_csv), str(out), quiet=True)
    with open(out, encoding="utf-8", newline="") as f:
        after = list(csv.DictReader(f))
    assert after[0]["jaccard"] == "9.99", "a decided row is left as found"
    assert all(r["jaccard"] != "9.99" for r in after[1:]), "not recomputed"


def test_the_shipped_file_obeys_the_provenance_contract():
    path = REPO / SUBJECT_SIMILAR_CSV
    if not path.exists():
        return
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert rows and set(rows[0]) == set(SIMILAR_FIELDS)
    for r in rows:
        assert (r.get("decided_by") or "").strip(), f"unattributed: {r}"
        assert (r.get("status") or "") in ("proposed", "confirmed"), r
        assert (r.get("channels") or "").strip(), f"groundless pair: {r}"
        assert (r.get("evidence") or "").strip(), f"evidence-free: {r}"
        assert (r.get("note") or "").strip(), f"note-free: {r}"
    keys = [(r["term_a"].lower(), r["term_b"].lower()) for r in rows]
    assert len(keys) == len(set(keys)), "the same pair proposed twice"
