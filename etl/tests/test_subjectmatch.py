"""The index matcher: it learns from the editors, and never from the head."""
import sqlite3

from etl.subjectmatch import (MIN_SEEDS, MIN_SURE_SEEDS, bar, confidence,
                              editor_pages, profile, score, seeds_for, tokens,
                              train, volume_slice)


def _seeds(n, extra=""):
    return [tokens(f"Grant of murage to the bailiffs of the town {extra} {i}")
            for i in range(n)]


def _background(n):
    return [tokens(f"Pardon to John for the death of William, entry {i}")
            for i in range(n)]


def test_the_head_can_never_be_its_own_evidence():
    """The whole claim. A profile keeping the head's own words would only be
    the keyword matcher in etl/themes.py wearing a hat, so the head's tokens
    come out last and unconditionally, however well they scored."""
    w = profile(_seeds(10), _background(50), "Murage")
    assert w, "the profile learned nothing at all"
    assert "murage" not in w
    # and it did learn the company the word keeps
    assert {"bailiff", "town"} & set(w)


def test_a_profile_built_on_too_few_pages_is_refused():
    """Twenty seeds off a handful of pages taught the live run one Norfolk
    manor. Below MIN_SEEDS nothing is offered at all."""
    assert profile(_seeds(MIN_SEEDS - 1), _background(50), "Murage") == {}
    assert profile(_seeds(MIN_SEEDS), _background(50), "Murage") != {}


def test_a_word_the_background_says_just_as_often_earns_nothing():
    seeds = [tokens(f"Grant of murage to the king {i}") for i in range(10)]
    bg = [tokens(f"Grant of land to the king {i}") for i in range(50)]
    w = profile(seeds, bg, "Murage")
    assert "king" not in w and "grant" not in w


def test_the_bar_is_read_off_the_editors_own_examples():
    """Not a constant. A fixed cut admits everything for a broad head and
    nothing for a narrow one; the seeds are the only calibration available."""
    seeds = _seeds(10)
    w = profile(seeds, _background(50), "Murage")
    cut = bar(w, seeds)
    assert cut > 0
    assert score(w, tokens("Pardon to John for a death")) < cut
    assert score(w, tokens("Grant to the bailiffs of the town")) >= cut


def test_seeds_need_the_editors_page_and_the_word_both():
    """Either signal alone would be weaker than the pair: the page cannot pick
    an entry out of six, and the word alone is the keyword matcher."""
    pages = {("v", 1): [(1, tokens("Grant of murage to the town"))],
             ("v", 2): [(2, tokens("Grant of pontage to the town"))],
             ("v", 3): [(3, tokens("Grant of murage elsewhere"))]}
    # cited page 1 and 2; only page 1 also says the word
    assert len(seeds_for("Murage", {("v", 1), ("v", 2)}, pages)) == 1
    # page 3 says the word but the editors never cited it
    assert len(seeds_for("Murage", {("v", 2)}, pages)) == 0


def test_the_three_words_and_no_fourth():
    """A page holding one entry is the only case where the editors' heading
    can only be about this entry."""
    assert confidence("index", 1, 0) == "exact"
    assert confidence("index", 6, 0) == "inferred"
    assert confidence("match", 0, MIN_SURE_SEEDS) == "inferred"
    assert confidence("match", 0, MIN_SURE_SEEDS - 1) == "uncertain"
    assert {confidence(k, n, s) for k in ("index", "match")
            for n in (1, 6) for s in (1, 40)} <= {"exact", "inferred",
                                                  "uncertain"}


def _db():
    """One volume whose editor cited four pages under Murage."""
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INTEGER,"
        " page_number INTEGER, entry_text TEXT);"
        "CREATE TABLE printed_index (volume_ia_id TEXT, headword TEXT,"
        " page_refs TEXT);"
        "INSERT INTO volumes VALUES (1,'patent/ia_volA');"
        "INSERT INTO printed_index VALUES ('volA','Murage','[1,2,3,4,5,6]');")
    rows = [(i, 1, i, f"Grant of murage to the bailiffs of the town {i}")
            for i in range(1, 7)]
    rows += [(20 + i, 1, 20 + i, f"Pardon to John for a death {i}")
             for i in range(40)]
    c.executemany("INSERT INTO entries VALUES (?,?,?,?)", rows)
    return c


def test_the_editors_pages_are_read_whatever_the_parser_typed_the_head():
    """entry_type is not a usable filter here and this pass must not use one:
    640 of the 923 gated heads are never once typed 'subject'."""
    assert editor_pages(_db(), {"murage"}) == {
        "murage": {("volA", p) for p in range(1, 7)}}


def test_training_reaches_the_editors_heads_end_to_end():
    trained = train(_db(), {"murage": {"term": "Murage"}})
    assert "murage" in trained
    got = trained["murage"]
    assert got["seeds"] == 6 and got["cited_pages"] == 6
    assert "murage" not in got["weights"]
    assert {"bailiff", "town"} & set(got["weights"])


def test_a_volume_slice_reads_only_the_volumes_asked_for():
    pages = volume_slice(_db(), ["volA"])
    assert set(pages) == {("volA", p) for p in list(range(1, 7))
                          + list(range(20, 60))}
    assert volume_slice(_db(), ["volZ"]) == {}
