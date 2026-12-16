"""An annotation that no longer points at the words it names.

`entry_furniture` marks the marginal place of enrolment where the Internet
Archive OCR spliced it into the middle of a reading -- "Order to take the
Westminster. fealty of Thomas" -- and `web.reading` folds it away at view
time. The reading itself is never edited, so the annotation is only ever as
good as the offsets it holds.

WHY THIS TEST EXISTS. The re-OCR fold landed on 2026-09-28 and rewrote 779
readings. Three of them carried a margin annotation, and the new reading
does not have the splice at all: the fold repaired it. The annotations were
left pointing at ordinary record words --

    papal-...offigoog-01381  [57:64] 'Avignon'  now reads 'eanonry'
    papal-...offigoog-03614  [52:59] 'Avignon'  now reads 'envoys '
    papal-...offigoog-04180  [58:65] 'Avignon'  now reads 'bot of '

-- and six splices in the new text had no annotation at all. Nothing in the
repository said so. `etl.verify` checks that `entry_furniture` has rows; it
does not check that a single one of them still points at its own words.
Only `mark_furniture`'s own offset check stopped the site greying out the
word "canonry" in the middle of a reading.

The distinction the classifier draws is the point. A span whose text has
VANISHED from the reading is the record of a defect that has been repaired,
and a good re-OCR run will make more of them. A span that has MOVED -- the
same words are still in the reading, at a different offset -- is an
annotation that has slipped off its target while the corpus still believes
it is marked, which is decision 6 in miniature.
"""
from __future__ import annotations

import importlib.util
import os
import sqlite3

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_spec = importlib.util.spec_from_file_location(
    "margin_marked",
    os.path.join(ROOT, "scripts", "the_margin_note_is_still_marked.py"))
MM = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(MM)


# --------------------------------------------------------- the classifier

# Every string here is the served corpus's own, at the offsets the corpus
# holds for it.
HOLDS = (
    "Order to take the Westminster. fealty of Thomas son of John de Hynton",
    18, 29, "Westminster")

VANISHED = (
    "To Bertrand, cardinal of St. Marcellus. Provision of the eanonry of"
    " Lincoln and prebend of Cropery",
    57, 64, "Avignon")


def test_a_span_that_still_points_at_its_own_words_holds():
    text, a, b, txt = HOLDS
    assert MM.classify(text, a, b, txt) == "holds"


def test_a_span_whose_words_are_gone_from_the_reading_is_vanished():
    text, a, b, txt = VANISHED
    assert MM.classify(text, a, b, txt) == "vanished", (
        "the fold rewrote this reading and the splice is no longer in it;"
        " calling that a slipped annotation would report repaired work as"
        " a regression")


def test_a_span_whose_words_have_only_shifted_is_moved():
    text, a, b, txt = HOLDS
    shifted = "Membrane 3. " + text
    assert MM.classify(shifted, a, b, txt) == "moved", (
        "the same words are still in the reading at a different offset, so"
        " the annotation has slipped off its target and the splice is"
        " unmarked while the corpus believes it is marked")


def test_an_offset_past_the_end_of_the_reading_is_not_an_exception():
    assert MM.classify("short", 40, 51, "Westminster") == "vanished"


def test_the_classifier_does_not_call_a_different_word_a_hold():
    # the exact trap: the fold left 'Avignon' pointing at 'eanonry', which is
    # the same length. A length-only check would have passed it.
    text, a, b, txt = VANISHED
    assert text[a:b] == "eanonry" and len(text[a:b]) == len(txt)
    assert MM.classify(text, a, b, txt) != "holds"


# ------------------------------------------------------------- the survey

def _fixture(tmp_path, entries, spans):
    """A corpus small enough to reason about, with the two tables the survey
    reads and nothing else."""
    db = tmp_path / "fixture.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " entry_text TEXT);"
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, canonical_name TEXT);"
        "CREATE TABLE entry_furniture (id INTEGER PRIMARY KEY,"
        " entry_slug TEXT, span_start INT, span_end INT, kind TEXT,"
        " span_text TEXT, status TEXT);")
    conn.executemany("INSERT INTO entries (slug, entry_text) VALUES (?,?)",
                     entries)
    conn.executemany(
        "INSERT INTO locations (canonical_name) VALUES (?)",
        [("Westminster",), ("Windsor",), ("Clarendon",), ("Coventry",),
         ("Woodstock",), ("Avignon",)])
    conn.executemany(
        "INSERT INTO entry_furniture (entry_slug, span_start, span_end,"
        " kind, span_text, status) VALUES (?,?,?,'margin',?,'proposed')",
        spans)
    conn.commit()
    return conn


SPLICED = "Order to take the Westminster. fealty of Thomas son of John"
CLEAN = "Order to take the fealty of Thomas son of John de Hynton, knight"


def test_a_splice_with_its_annotation_is_counted_covered(tmp_path):
    conn = _fixture(tmp_path, [("a", SPLICED)], [("a", 18, 29, "Westminster")])
    got = MM.survey(conn)
    assert got["splices"] == 1
    assert got["covered"] == 1
    assert got["uncovered"] == 0


def test_a_splice_with_no_annotation_is_reported_uncovered(tmp_path):
    conn = _fixture(tmp_path, [("a", SPLICED)], [])
    got = MM.survey(conn)
    assert got["splices"] == 1 and got["uncovered"] == 1
    assert got["uncovered_rows"][0][0] == "a"


def test_a_reading_the_fold_repaired_leaves_a_vanished_span(tmp_path):
    conn = _fixture(tmp_path, [("a", CLEAN)], [("a", 18, 29, "Westminster")])
    got = MM.survey(conn)
    assert got["splices"] == 0
    assert got["vanished"] == 1 and got["moved"] == 0


def test_a_span_that_slipped_is_counted_apart_from_one_that_vanished(tmp_path):
    conn = _fixture(tmp_path, [("a", "Membrane 3. " + SPLICED)],
                    [("a", 18, 29, "Westminster")])
    got = MM.survey(conn)
    assert got["moved"] == 1 and got["vanished"] == 0


def test_the_survey_says_how_much_it_saw(tmp_path):
    conn = _fixture(tmp_path, [("a", SPLICED), ("b", CLEAN)],
                    [("a", 18, 29, "Westminster")])
    got = MM.survey(conn)
    assert got["entries"] == 2
    assert got["spans"] == 1
    assert got["names"] == 1        # only Westminster was actually spliced


# ------------------------------------------------------------- the verdict

def test_an_empty_gazetteer_is_inconclusive_and_not_a_pass(tmp_path):
    """A check that matched nothing must not read as success. This project
    has shipped one that did."""
    db = tmp_path / "bare.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " entry_text TEXT);"
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, canonical_name TEXT);"
        "CREATE TABLE entry_furniture (id INTEGER PRIMARY KEY,"
        " entry_slug TEXT, span_start INT, span_end INT, kind TEXT,"
        " span_text TEXT, status TEXT);")
    conn.commit()
    assert MM.verdict(MM.survey(conn)) == MM.INCONCLUSIVE


def test_full_coverage_over_a_real_sized_corpus_passes():
    got = {"entries": 500_000, "spans": 5_000, "splices": 5_000,
           "covered": 5_000, "uncovered": 0, "moved": 0, "vanished": 0,
           "names": 137, "uncovered_rows": [], "stale_rows": []}
    assert MM.verdict(got) == MM.OK


def test_one_slipped_annotation_fails_the_check():
    got = {"entries": 500_000, "spans": 5_000, "splices": 5_000,
           "covered": 5_000, "uncovered": 0, "moved": 1, "vanished": 0,
           "names": 137, "uncovered_rows": [], "stale_rows": []}
    assert MM.verdict(got) == MM.FAIL, (
        "a moved annotation marks nothing and hides that it marks nothing,"
        " so the ceiling on it is zero")


def test_coverage_below_the_floor_fails():
    got = {"entries": 500_000, "spans": 5_000, "splices": 5_000,
           "covered": 4_000, "uncovered": 1_000, "moved": 0, "vanished": 0,
           "names": 137, "uncovered_rows": [], "stale_rows": []}
    assert MM.verdict(got) == MM.FAIL


def test_a_handful_of_repaired_readings_does_not_fail_the_check():
    """A re-OCR run that fixes a splice legitimately leaves the annotation
    behind. Thresholding that at zero would report good work as a
    regression; the ceiling is there to catch a wholesale change."""
    got = {"entries": 500_000, "spans": 5_000, "splices": 4_997,
           "covered": 4_997, "uncovered": 0, "moved": 0, "vanished": 3,
           "names": 137, "uncovered_rows": [], "stale_rows": []}
    assert MM.verdict(got) == MM.OK


def test_a_wholesale_vanishing_still_fails():
    got = {"entries": 500_000, "spans": 5_000, "splices": 1_000,
           "covered": 1_000, "uncovered": 0, "moved": 0, "vanished": 4_000,
           "names": 137, "uncovered_rows": [], "stale_rows": []}
    assert MM.verdict(got) == MM.FAIL


# ------------------------------------------------- the sieve loses nothing

# `survey` puts a cheap regex in front of `place_pattern` so it does not run
# a 2,165-branch alternation over 584,660 readings. The sieve is only sound
# if it is strictly WIDER than the pattern it guards. These are the corpus's
# own splices, one per shape the pattern admits.
SIEVE_MUST_ADMIT = [
    "Order to take the Westminster. fealty of Thomas son of John de Hynton",
    "royal assent to the Clarendon. election of Robert de Thorp",
    "to cause Philip the Westminster, forester of the king in the forest",
    "for Michaelmas term in the 10th Westminster, year of the reign",
    "in the Coventry. diocese of York, and to deliver the same",
    "at the request of his Avignon. uncle, John de Cromuel, knight",
    "of enjoined penance to all the Groseau. faithful in the diocese",
]


@pytest.mark.parametrize("text", SIEVE_MUST_ADMIT)
def test_the_sieve_admits_every_shape_the_real_pattern_matches(text):
    assert MM._SIEVE.search(text), (
        "the sieve rejected a reading the authoritative pattern matches, so"
        " survey() would skip it and report a splice that is there as one"
        " that is not")


def test_the_sieve_and_the_pattern_agree_on_these(tmp_path):
    from etl.pagefurniture import place_pattern
    pat = place_pattern(["Westminster", "Clarendon", "Coventry", "Avignon",
                         "Groseau"])
    for text in SIEVE_MUST_ADMIT:
        assert pat.search(text), f"fixture no longer a splice: {text!r}"


# ------------------------------------------- it counts what a reader gets

def test_a_vetoed_span_does_not_count_as_covering_a_splice(tmp_path):
    """`web.reading` marks only status IN ('proposed','confirmed'). A
    vetoed span is on no page, so treating it as coverage would report a
    word the reader can plainly see as one that is folded away."""
    conn = _fixture(tmp_path, [("a", SPLICED)], [("a", 18, 29, "Westminster")])
    conn.execute("UPDATE entry_furniture SET status='vetoed'")
    conn.commit()
    got = MM.survey(conn)
    assert got["splices"] == 1
    assert got["uncovered"] == 1, (
        "the splice is unmarked for every reader, so the check must say so")
    assert got["spans"] == 0


def test_a_confirmed_span_does_count(tmp_path):
    conn = _fixture(tmp_path, [("a", SPLICED)], [("a", 18, 29, "Westminster")])
    conn.execute("UPDATE entry_furniture SET status='confirmed'")
    conn.commit()
    assert MM.survey(conn)["covered"] == 1
