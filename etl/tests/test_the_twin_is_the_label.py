"""Where two readings disagree, only a decidable disagreement is proposed.

The owner's case: the canonical reading of
/entry/papal-ia_calendarofentrie02lond-02797 has "CJoyne" and its twin the
right "Cloyne". Rare is not the same as wrong, so the pass proposes only
where one word is seen almost nowhere and the other is ordinary, and puts
both frequencies on the row for a human to judge.
"""
import collections
import csv

from etl import twinwords


def test_a_one_for_one_substitution_is_aligned():
    """A set difference says "CJoyne is only in A" and cannot say what it
    should be. The alignment says which word stands where."""
    a = "To John, bishop of CJoyne. Grant of the priory"
    b = "To John, bishop of Cloyne. Grant of the priory"
    assert list(twinwords.disagreements(a, b)) == [("CJoyne", "Cloyne")]


def test_a_dropped_word_is_not_a_substitution():
    """Only 1:1 replacements are taken. An insertion or deletion is not a
    misreading of anything, so it is left alone."""
    a = "bishop of Cloyne"
    b = "bishop of the Cloyne"
    assert list(twinwords.disagreements(a, b)) == []


def _freq(**kw):
    return collections.Counter(kw)


class _Rows(list):
    """Stands in for a cursor over one pair."""
    def execute(self, sql):
        return self


def _one_pair(ta, tb):
    class C:
        def execute(self, sql):
            return [{"sa": "a-slug", "sb": "b-slug", "ta": ta, "tb": tb}]
    return C()


def test_a_rare_word_against_an_ordinary_one_is_proposed():
    rows = twinwords.propose(
        _one_pair("bishop of CJoyne", "bishop of Cloyne"),
        _freq(cjoyne=0, cloyne=200, bishop=9000, of=90000))
    assert len(rows) == 1
    r = rows[0]
    assert (r["wrong"], r["right"]) == ("CJoyne", "Cloyne")
    assert r["status"] == "proposed" and r["decided_by"] == ""
    # both frequencies are on the row, because the judgement is a person's
    assert int(r["wrong_seen"]) == 0 and int(r["right_seen"]) == 200
    assert r["side"] == "canonical" and r["twin_slug"] == "b-slug"


def test_two_ordinary_words_are_not_proposed():
    """Westminster against York is a real difference, not a misreading."""
    rows = twinwords.propose(
        _one_pair("at Westminster", "at York"),
        _freq(westminster=183000, york=17000, at=90000))
    assert rows == []


def test_two_rare_words_are_not_proposed():
    """Neither side is evidence for the other."""
    rows = twinwords.propose(
        _one_pair("of Puynel", "of Puyncl"),
        _freq(puynel=1, puyncl=1, of=90000))
    assert rows == []


def test_the_second_reading_can_be_the_wrong_one():
    """The canonical reading is not privileged: whichever side is rare is
    the candidate slip."""
    rows = twinwords.propose(
        _one_pair("bishop of Cloyne", "bishop of CJoyne"),
        _freq(cjoyne=0, cloyne=200, bishop=9000, of=90000))
    assert len(rows) == 1 and rows[0]["side"] == "second"
    assert rows[0]["entry_slug"] == "b-slug"


def test_a_rerun_does_not_undo_a_human(tmp_path):
    """decision 5: a curator's verdict survives the next pass."""
    led = tmp_path / "led.csv"
    rows = [twinwords._row("s", "CJoyne", "Cloyne", 0, 200, "t", "canonical")]
    twinwords.upsert_decision_csv(str(led), twinwords.FIELDS, rows, twinwords.KEY)
    # a human rejects it
    text = led.read_text().replace("proposed", "rejected").replace(
        ',""', ',"creaghfactor"', 1)
    led.write_text(text)
    twinwords.upsert_decision_csv(str(led), twinwords.FIELDS, rows, twinwords.KEY)
    got = list(csv.DictReader(led.open()))
    assert len(got) == 1, "the rerun added a duplicate"
    assert got[0]["status"] == "rejected", "the rerun undid the human"


def test_a_sample_is_never_written_as_the_ledger(tmp_path):
    """`--limit` beside `--write-ledger` is refused before anything opens.

    A ledger merged from the first N pairs reads exactly like one merged from
    all 92,327, and its printed counts would be the sample's under the
    corpus's name: a cap that shortens a list quietly.
    """
    led = tmp_path / "led.csv"
    rc = twinwords.main([str(tmp_path / "absent.db"), "--limit", "5",
                         "--ledger", str(led), "--write-ledger"])
    assert rc == 2
    assert not led.exists(), "a sample was written as the ledger"


def test_the_corpus_is_the_positional_not_the_first_bare_word(tmp_path,
                                                               capsys):
    """`--ledger x.csv corpus.db` opens the corpus, not the ledger.

    The first version handed `sys.argv` to `db_from_argv`, which takes the
    first word without a dash: here the ledger's path, and under pytest
    whatever pytest was given.
    """
    import sqlite3
    db = tmp_path / "corpus.db"
    con = sqlite3.connect(db)
    con.executescript(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " entry_text TEXT);"
        "CREATE TABLE entry_rereadings (entry_id INTEGER, other_id INTEGER);")
    con.execute("INSERT INTO entries VALUES (1, 'a', 'bishop of CJoyne')")
    con.execute("INSERT INTO entries VALUES (2, 'b', 'bishop of Cloyne')")
    con.executemany("INSERT INTO entries (slug, entry_text) VALUES (?, ?)",
                    [(f"o{i}", "the church of Cloyne") for i in range(60)])
    con.execute("INSERT INTO entry_rereadings VALUES (1, 2)")
    con.commit()
    con.close()
    led = tmp_path / "led.csv"
    assert twinwords.main(["--ledger", str(led), str(db)]) == 0
    out = capsys.readouterr().out
    assert "decidable disagreements: 1" in out, out
    assert not led.exists(), "a look wrote the ledger"


def test_a_third_reading_or_a_second_primary_fails_the_build():
    """The entry page fetches THE other reading of a writ, so a stable id
    naming three readings, or a pair of two primaries, must fail `etl.verify`
    rather than make a page name the wrong twin quietly."""
    import sqlite3
    from etl import verify

    def run(con):
        ck = verify.Checks()
        verify.check_a_writ_is_read_at_most_twice(con, ck)
        return ck

    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE entry_identity (entry_id INTEGER PRIMARY KEY,"
                " stable_id TEXT, is_primary INTEGER)")
    con.executemany("INSERT INTO entry_identity VALUES (?, ?, ?)",
                    [(1, "a", 1), (2, "a", 0), (3, "b", 1)])
    ck = run(con)
    assert ck.results[-1][0] == verify.PASS and not ck.failed, ck.results
    assert "1 pairs, 1 single readings, of 2 stable ids" in ck.results[-1][2]

    con.execute("INSERT INTO entry_identity VALUES (4, 'a', 0)")
    assert run(con).failed, "a third reading of one writ passed"
    con.execute("DELETE FROM entry_identity WHERE entry_id = 4")
    con.execute("UPDATE entry_identity SET is_primary = 1 WHERE entry_id = 2")
    assert run(con).failed, "a pair of two primaries passed"

    con.execute("UPDATE entry_identity SET is_primary = 0 WHERE entry_id = 2")
    con.execute("UPDATE entry_identity SET is_primary = 0 WHERE entry_id = 3")
    assert run(con).failed, (
        "a lone reading that is not primary, in no count, passed")

    ck = run(sqlite3.connect(":memory:"))
    assert ck.results[-1][0] == verify.WARN and not ck.failed, (
        "a corpus with no identity table read as a pass")


def test_a_slip_read_twice_in_one_writ_is_one_row():
    """`upsert_decision_csv` dedupes against the file, not within a batch:
    the first ledger held 19 keys twice, and one click decided both."""
    rows = twinwords.propose(
        _one_pair("the gorf and the gorf", "the corf and the corf"),
        _freq(gorf=0, corf=200, the=9000, **{"and": 9000}))
    assert [(r["wrong"], r["right"]) for r in rows] == [("gorf", "corf")]
