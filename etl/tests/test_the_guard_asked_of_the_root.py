"""Run 66 of GAP 1 (2026-12-10): the writ-above guard asked of a chain's
ROOT too, and the writs it refuses for a reason not its own named apart.

`etl.latinday.dated_by_its_last_clause` (run 63) refuses a carry whose writ
directly above stores date words that stand before that writ's own last
witness clause. A carry of a carry copies its chain's root, and the writ
directly above it is then a carry holding no date words, so the root was
never asked (run 63's review). And the guard refuses more than its reason:
a writ with no witness clause the pass reads (the Record Commission's
"T.") and a writ whose own last clause reads "ut supra", most often below
the writ above's clause cut into its row, whose date that "ut supra"
copies (`last_clause_refusal`). Each still refuses, named by why; on the
served corpus of 10 December 2026 the default survey is main's in every
class, refusal and cell. A writ with no opener is refused first by the
between test wherever that test places it (the writ above, a parser
chain's pairs), so its name is met only at the root of this pass's own
chain, whose pairs the carry gate asked when they were written."""
import pytest

from etl import latinday
from etl.tests.test_the_between_read_in_the_other_scan import (
    _survey as _survey_other)
from etl.tests.test_the_latin_carry import ABOVE, BELOW, _rows, _stream
from etl.tests.test_the_latin_carry_below_a_carry import (
    LOWER, _carried_once, _survey as _survey_ledger)
from etl.tests.test_the_latin_carry_at_depth_three import _carried_twice
from etl.tests.test_the_latin_carry_below_the_parsers import (
    LINKS, _rows as _parser_rows, _scan, _survey as _survey_parser)
from etl.tests.test_the_latin_day_spelled_as_a_word import _corpus
from etl.tests.test_the_walk_through_the_parsers_carries import (
    _chain as _through_the_parsers, _round)

# patentrollsreig02lytegoog-01711's shape: the end of the writ above it,
# then its own writ, whose clause runs on into the next row (an earlier
# writ's date stored)
FIRST = ("etc. apud Westmonasterium, vij die Marcii, anno regni nostri primo."
         " Per eundem. Dominus rex attornavit Thomam de Muleton' et Simonem de"
         " Seis ad capiendam assisam ultime presentacionis. Teste H.")
# closerollsreign00stamgoog-00245's shape: the writ above's clause cut into
# the row, then one writ reading "ut supra", which copies that date
OWN_CARRY = ("Bathoniensi episcopo apud Westmonasterium, vij die Marcii. Pro"
             " Joiceo presbitero. Mandatum est vicecomiti Sussexie quod habere"
             " faciat Joiceo presbitero unum par calcarium deauratorum."
             " Teste ut supra.")
# Rotuli Litterarum Clausarum's: the clause prints "T." for "Teste"
T_CLAUSE = ("Rex vicecomiti Sussexie salutem. Scias quod dedimus dilecto et"
            " fideli nostro G. filio Petri xx dolia de bono vino nostro apud"
            " Bristollum. T. me ipso apud Westmonasterium, vij die Marcii.")
WORDS = "vij  die  Marcii"   # stored double-spaced, as the served corpus does


@pytest.mark.parametrize("text, above, root", [
    (ABOVE, None, None),                       # its own last clause
    (FIRST, latinday.CARRY_ABOVE_FIRST, latinday.CARRY_ROOT_FIRST),
    (OWN_CARRY, latinday.CARRY_ABOVE_ITS_OWN, latinday.CARRY_ROOT_ITS_OWN),
    # misread one glyph a word, as the use-2 path reads it
    (OWN_CARRY.replace("ut supra", "at supra"), latinday.CARRY_ABOVE_ITS_OWN,
     latinday.CARRY_ROOT_ITS_OWN),
    (T_CLAUSE, latinday.CARRY_ABOVE_UNREAD, latinday.CARRY_ROOT_UNREAD),
])
def test_a_writ_the_guard_refuses_is_named_by_why(text, above, root):
    assert latinday.last_clause_refusal(text, WORDS) == above
    assert latinday.last_clause_refusal(text, WORDS, root=True) == root
    # it refuses exactly where the guard does
    assert (above is None) is latinday.dated_by_its_last_clause(text, WORDS)


def test_a_carry_holding_no_date_words_is_not_refused():
    assert latinday.last_clause_refusal(FIRST, None) is None
    assert latinday.last_clause_refusal(FIRST, "  ", root=True) is None


# --- the writ directly above (run 63's guard, its refusals named) -------------

@pytest.mark.parametrize("text, named", [
    (FIRST, latinday.CARRY_ABOVE_FIRST),
    (OWN_CARRY, latinday.CARRY_ABOVE_ITS_OWN),
    # no opener: the between test, which places the writ above by its own
    # clause's opener, refuses it first
    (T_CLAUSE, latinday.CARRY_UNPLACED),
])
def test_a_writ_above_the_guard_refuses_is_named_in_the_survey(
        text, named, tmp_path, monkeypatch):
    rows = _rows()
    rows[1] = rows[1][:4] + (text,) + rows[1][5:]
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey_other(conn, _stream(text, BELOW), _stream(text, BELOW),
                        monkeypatch)
    assert got["slugs"] == []
    assert got["left"]["undated-3"] == named


# --- the root of a chain of this pass's own carries ---------------------------

def test_a_chain_whose_root_passes_is_still_carried(tmp_path, monkeypatch):
    conn, ledger = _carried_once(tmp_path, monkeypatch, LOWER)
    got = _survey_ledger(conn, _stream(ABOVE, BELOW, LOWER), monkeypatch,
                         ledger=ledger)
    assert got["slugs"] == ["undated-4"]


@pytest.mark.parametrize("text, named", [
    (FIRST, latinday.CARRY_ROOT_FIRST),
    (OWN_CARRY, latinday.CARRY_ROOT_ITS_OWN),
    (T_CLAUSE, latinday.CARRY_ROOT_UNREAD),
])
def test_a_carry_below_a_carry_asks_its_chains_root(text, named, tmp_path,
                                                    monkeypatch):
    conn, ledger = _carried_once(tmp_path, monkeypatch, LOWER)
    # the root's stored words now stand where the guard refuses them; the
    # carry above still copies its date, so the walk holds
    conn.execute("UPDATE entries SET entry_text = ? WHERE slug = 'dated-2'",
                 (text + " 1 HENRY III. 1217.",))
    assert latinday.carries_below(conn, ledger) == {"undated-3": "dated-2"}
    got = _survey_ledger(conn, _stream(ABOVE, BELOW, LOWER), monkeypatch,
                         ledger=ledger)
    assert got["slugs"] == []
    assert got["left"]["undated-4"] == named


# --- the root of a chain of the parser's carries -------------------------------

def _root_text(rows, text):
    """The parser fixture's rows with the root's (dated-2) text replaced,
    its running head kept."""
    root = rows[1]
    assert root[1] == "dated-2"
    rows[1] = root[:4] + (text + " 1 HENRY III. 1217.",) + root[5:]
    return rows


@pytest.mark.parametrize("text, named", [
    (FIRST, latinday.CARRY_ROOT_FIRST),
    (OWN_CARRY, latinday.CARRY_ROOT_ITS_OWN),
    # the chain's pairs are placed as the row's are: no opener, no place
    (T_CLAUSE, latinday.PC_BETWEEN + latinday.CARRY_UNPLACED),
])
def test_a_carry_below_the_parsers_chain_asks_its_root(text, named,
                                                       tmp_path):
    rows, slug = _parser_rows()
    conn = _corpus(tmp_path / "c.db", _root_text(rows, text))
    got = _survey_parser(conn, _stream(text, LINKS[0], BELOW),
                         twin_scan=True)
    assert got["slugs"] == []
    assert got["left"][slug] == named


def test_the_parsers_chain_whose_root_passes_is_still_carried(tmp_path):
    rows, slug = _parser_rows()
    conn = _corpus(tmp_path / "c.db", rows)
    assert _survey_parser(conn, _scan(), twin_scan=True)["slugs"] == [slug]


# --- the root, not a link on the way (the run 67 review: asking the writ
# above's own writ above, or the top of this pass's carries without the
# parser's links above it, or nothing where the chain runs through the
# parser's carries, passed every test above; all three are red now) -------

@pytest.mark.parametrize("text, named", [
    (FIRST, latinday.CARRY_ROOT_FIRST),
    (OWN_CARRY, latinday.CARRY_ROOT_ITS_OWN),
    (T_CLAUSE, latinday.CARRY_ROOT_UNREAD),
])
def test_a_chain_three_deep_asks_its_root_not_the_link_above(
        text, named, tmp_path, monkeypatch):
    # undated-5 below undated-4, a carry of undated-3, a carry of dated-2:
    # the writ above's own writ above (undated-3) is a carry holding no date
    # words, so only its root can refuse
    conn, ledger, stream = _carried_twice(tmp_path, monkeypatch)
    conn.execute("UPDATE entries SET entry_text = ? WHERE slug = 'dated-2'",
                 (text + " 1 HENRY III. 1217.",))
    assert latinday.carries_below(conn, ledger) == {
        "undated-3": "dated-2", "undated-4": "undated-3"}
    got = _survey_ledger(conn, stream, monkeypatch, ledger=ledger)
    assert got["slugs"] == []
    assert got["left"]["undated-5"] == named


@pytest.mark.parametrize("text, named", [
    (FIRST, latinday.CARRY_ROOT_FIRST),
    (OWN_CARRY, latinday.CARRY_ROOT_ITS_OWN),
    (T_CLAUSE, latinday.CARRY_ROOT_UNREAD),
])
def test_a_chain_through_the_parsers_carries_asks_their_root(
        text, named, tmp_path):
    # round one dates the writ below the parser's carry-3 (its root dated-2
    # passing); round two's writ stands below that carry, so the top of
    # this pass's own carries is carry-3, the parser's, holding no date
    # words: the root is dated-2, through the parser's link
    conn, slugs, stream = _through_the_parsers(tmp_path, links=1, writs=2)
    path = tmp_path / "ledger.csv"
    assert _round(conn, path, stream)["slugs"] == slugs[:1]
    conn.execute("UPDATE entries SET entry_text = ? WHERE slug = 'dated-2'",
                 (text + " 1 HENRY III. 1217.",))
    got = _round(conn, path, stream)
    assert got["slugs"] == []
    assert got["left"][slugs[1]] == named


def test_a_chain_through_the_parsers_carries_whose_root_passes_is_carried(
        tmp_path):
    # the control: the same chain, its root untouched, carries round two
    conn, slugs, stream = _through_the_parsers(tmp_path, links=1, writs=2)
    path = tmp_path / "ledger.csv"
    assert _round(conn, path, stream)["slugs"] == slugs[:1]
    got = _round(conn, path, stream)
    assert got["slugs"] == slugs[1:]
    why = next(c["why"] for c in got["cells"] if c["column"] == "entry_date")
    assert ("as a carry of carry-3, itself a carry the parser wrote at"
            " ingest, its chain of 1 such going back to dated-2") in why


# --- the names (the run 67 review's naming survivors) -------------------------

# two writs in one row: the first's clause "ut supra", the second dated by
# its own clause, the stored words standing in the first writ's body
TWO_WRITS = ("Pro Johanne de Gray. Mandatum est vicecomiti Sussexie quod"
             " habere faciat Johanni de Gray, apud Westmonasterium, vij die"
             " Marcii, unum par calcarium deauratorum. Teste ut supra. Pro"
             " Willelmo de Ely. Rex vicecomiti Kancie salutem. Precipimus"
             " tibi quod habere facias Willelmo de Ely sex damos. Teste rege"
             " apud Windesoram, x die Maii.")


def test_an_ut_supra_before_the_last_clause_names_no_carry_of_its_own():
    # "ut supra" asked of the whole text, or after the FIRST opener, would
    # name an earlier writ's clause the writ's own
    assert latinday.last_clause_refusal(TWO_WRITS, WORDS) \
        == latinday.CARRY_ABOVE_FIRST
    assert latinday.last_clause_refusal(TWO_WRITS, WORDS, root=True) \
        == latinday.CARRY_ROOT_FIRST


def test_ut_proximo_supra_is_the_writs_own_carry():
    # the carry's own formula (run 61), not the parser's narrower one
    text = OWN_CARRY.replace("Teste ut supra.", "Teste ut proximo supra.")
    assert text != OWN_CARRY
    assert latinday.last_clause_refusal(text, WORDS) \
        == latinday.CARRY_ABOVE_ITS_OWN
    assert latinday.last_clause_refusal(text, WORDS, root=True) \
        == latinday.CARRY_ROOT_ITS_OWN


def test_each_name_says_which_writ_refused():
    above = (latinday.CARRY_ABOVE_FIRST, latinday.CARRY_ABOVE_ITS_OWN,
             latinday.CARRY_ABOVE_UNREAD)
    root = (latinday.CARRY_ROOT_FIRST, latinday.CARRY_ROOT_ITS_OWN,
            latinday.CARRY_ROOT_UNREAD)
    assert len(set(above + root)) == 6
    assert all("directly above" in n for n in above)
    assert all("its chain goes back to" in n for n in root)

