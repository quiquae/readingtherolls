"""A Latin writ whose own clause reads "ut proximo supra" ("as next above") is
dated as the writ directly above it, as one reading "ut supra" is (run 61 of
GAP 1).

The clerks of the 1216-1225 Patent Rolls wrote the word that says which writ
above: the one next above, which is exactly the writ `etl.latinday`'s carry
reads. The parser's `UT_SUPRA_RE` and the second reading's adjacent "ut"
"supra" both missed the formula for the word between, so 65 undated rows
(36 canonical) were judged as clauses that date nothing. Read on the book's
other scan, 6 of 6 drawn at random stand directly below the writ above's
dated clause (§27 of the twin-dates review). Every guard of the carry is
asked as before; only the formula is read."""
import pytest

from etl import latinday
from etl.aalt import parse_latin
from etl.tests.test_the_latin_carry import ABOVE, BELOW, _rows, _stream, _survey
from etl.tests.test_the_latin_day_spelled_as_a_word import _corpus

NEXT_ABOVE = BELOW.replace("Teste ut supra.", "Teste comite, ut proximo supra.")


def test_ut_proximo_supra_takes_the_date_of_the_writ_above(
        tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows(below=NEXT_ABOVE))
    got = _survey(conn, _stream(ABOVE, NEXT_ABOVE), monkeypatch)
    assert got["slugs"] == ["undated-3"]
    new = {c["column"]: c["new"] for c in got["cells"]}
    assert new == {"entry_date": "1217-03-07", "year": "1217", "month": "3",
                   "date_confidence": "inferred"}
    assert got["classes"][latinday.CARRIED] == 1


def test_its_ledger_row_names_the_formula_it_read_and_the_gate_reads_it(
        tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows(below=NEXT_ABOVE))
    got = _survey(conn, _stream(ABOVE, NEXT_ABOVE), monkeypatch)
    why = got["cells"][0]["why"]
    # the row's own words, not "ut supra"
    assert why.startswith("its clause reads 'Teste ut proximo supra';")
    # the carry gate and `carry_levels` find the writ above by this
    assert latinday.carried_from(why) == "dated-2"


@pytest.mark.parametrize("clause", [
    "Teste eodem, ut proxima supra.",          # 4 of the 65 read "proxima"
    "Teste comite, apud Wintoniam, ut proximo supra.",
    "Teste ut proximo supra, anno eodem.",
])
def test_the_forms_the_rolls_print_are_read(clause, tmp_path, monkeypatch):
    below = BELOW.replace("Teste ut supra.", clause)
    conn = _corpus(tmp_path / "c.db", _rows(below=below))
    got = _survey(conn, _stream(ABOVE, below), monkeypatch)
    assert got["slugs"] == ["undated-3"]


def test_another_word_between_ut_and_supra_is_no_carry(tmp_path, monkeypatch):
    # only the word that says "next": "ut alias supra" names no writ above
    below = BELOW.replace("Teste ut supra.", "Teste comite, ut alias supra.")
    conn = _corpus(tmp_path / "c.db", _rows(below=below))
    got = _survey(conn, _stream(ABOVE, below), monkeypatch)
    assert got["slugs"] == []
    assert "undated-3" not in got["left"]          # no word dates it


def test_the_second_reading_must_hold_the_formula_after_the_writ(
        tmp_path, monkeypatch):
    # the second reading reads another word between: the writ below's
    # clause is not found where the carry looks for it, so it is unplaced
    conn = _corpus(tmp_path / "c.db", _rows(below=NEXT_ABOVE))
    other = NEXT_ABOVE.replace("ut proximo supra", "ut alias supra")
    got = _survey(conn, _stream(ABOVE, other), monkeypatch)
    assert got["slugs"] == []
    assert got["left"]["undated-3"] == latinday.CARRY_UNPLACED


def test_every_guard_of_the_carry_is_still_asked(tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows(below=NEXT_ABOVE))
    lost = ("Pro Johanne de Burgo. Mandatum est constabulario castri Dovorie"
            " quod liberet Johanni de Burgo arma sua que retinuit. Teste rege"
            " apud Gloucestriam, xx die Marcii.")
    got = _survey(conn, _stream(ABOVE, lost, NEXT_ABOVE), monkeypatch)
    assert got["left"]["undated-3"] == latinday.CARRY_BETWEEN
    conn = _corpus(tmp_path / "d.db",
                   _rows(below=NEXT_ABOVE, above_dated=False))
    got = _survey(conn, _stream(ABOVE, NEXT_ABOVE), monkeypatch)
    assert got["classes"][latinday.CARRY_ABOVE] == 1


def test_the_parser_reads_the_formula_as_it_did():
    # ingest is unchanged: the parser's own carry at ingest does not read
    # "ut proximo supra" (a fresh parse would be a re-reading, measured on
    # its own); only this pass's carry, which asks every guard, does
    assert parse_latin.UT_SUPRA_RE.search("Teste comite, ut proximo supra.") \
        is None
    assert latinday.CARRY_UT_SUPRA_RE.search(
        "Teste comite, ut proximo supra.") is not None
    assert latinday.CARRY_UT_SUPRA_RE.search("Teste ut supra.") is not None


def test_a_carry_below_the_parsers_chain_names_it_with_either_formula():
    # the carry gate and `carry_levels` read a carry standing below the
    # parser's own carries back from its row (`parser_named`); a row reading
    # "ut proximo supra" names its chain in the same words
    why = ("its clause reads 'Teste ut proximo supra'; the writ directly above"
           " it, slug-b, is dated 1217-03-07 as a carry the parser wrote at"
           " ingest, one of 2 such above it going back to slug-r, which is"
           " dated by its own clause, the row standing 3 writs below it")
    assert latinday.parser_named(why) == (2, "slug-r")
    assert latinday.parser_named(why.replace("ut proximo supra", "ut supra")) \
        == (2, "slug-r")
