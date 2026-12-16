"""GAP 1, run 56 (opt-in, under --twin-scan): a Latin writ whose own clause
reads "ut supra" (or "ut supra" misread one glyph a word, read where the
book's other scan prints it) directly below a carry the PARSER wrote at
ingest takes the date that carry's chain goes back to.

`carry_of` took a writ above only where it was dated by its own clause or
was a carry this pass's ledger holds, so 7 of run 52's 25 misread writs
stopped below a writ `parse_latin.parse_text` had dated "ut supra" at
ingest. `parser_chain` walks up the volume through such carries to the first
writ dated by its own clause, as `etl.twindate`'s slice 4 walks its chains:
every link holds the root's date as inferred, reads "ut supra", states the
row's regnal year and was dated by no later pass's ledger; the depth is the
parser's (`parse_latin.MAX_INHERIT_DEPTH`); and the second reading holds
every pair of the chain in order with nothing between. The default survey
is unchanged: such a writ above is refused there (`CARRY_ABOVE`)."""
import pytest

from etl import latinday
from etl.aalt import parse_latin
from etl.tests.test_the_latin_carry import ABOVE, BELOW, BETWEEN, _stream
from etl.tests.test_the_latin_day_spelled_as_a_word import (_corpus, _dated,
                                                             _undated)

MISREAD = BELOW.replace("Teste ut supra.", "Teste at supra.")
# writs the parser carried "ut supra", each its own words, so the second
# reading places each by runs of four
LINKS = [
    ("Pro priore de Bermundeseye. Mandatum est constabulario Turris Londonie"
     " quod liberet priori de Bermundeseye unum dolium de prisa regis."
     " Teste ut supra."),
    ("De fenestris capelle. Mandatum est custodibus operacionum castri"
     " Wyndesor' quod vitreas fenestras in capella faciant. Teste ut supra."),
    ("Pro Waltero Mauclerc. Rex baronibus de scaccario salutem computate"
     " Waltero thesaurario centum solidos pro robis suis. Teste ut supra."),
    ("De cervis capiendis. Mandatum est forestario de Clarendon quod capiat"
     " sex damos in foresta ad opus regine. Teste ut supra."),
    ("Pro abbatissa Godestowe. Rex vicecomiti Oxonie salutem facias habere"
     " abbatisse septem quercus ad focum suum. Teste ut supra."),
]


def _carry(i, order, text, iso="1217-03-07", conf="inferred", regnal=1):
    """A writ the parser dated 'ut supra' at ingest: the date of the writ
    above, no date text of its own."""
    y, m, _ = (int(x) for x in iso.split("-"))
    return (i, f"carry-{i}", 1, order, text, iso, y, m, None, conf, regnal)


def _rows(below=MISREAD, links=1, carries=None, root_regnal=1):
    """dated-1, the root dated-2 (its own clause), `links` parser carries,
    the undated row, and a writ dated by its own clause after it."""
    root = _dated(2, 2, "1217-03-07")
    root = root[:4] + (ABOVE + " 1 HENRY III. 1217.",) + root[5:-1] + (
        root_regnal,)
    out = [_dated(1, 1, "1217-03-05"), root]
    carries = carries or [_carry(3 + k, 3 + k, LINKS[k])
                          for k in range(links)]
    out += carries
    n = 3 + len(carries)
    out += [_undated(n, n, below), _dated(n + 1, n + 1, "1217-03-11")]
    return out, f"undated-{n}"


def _survey(conn, stream, later=frozenset(), **kw):
    """A volume with no cache of its own, its other scan handed over."""
    return latinday.survey(conn, printed={}, cache=None, carries={},
                           other_scan_for=lambda r: ("the_other_scan", stream),
                           later_dated=later, **kw)


def _scan(links=1, below=BELOW, between=None):
    texts = [ABOVE] + LINKS[:links] + [below]
    if between is not None:
        texts.insert(between, BETWEEN)
    return _stream(*texts)


# --- the walk ----------------------------------------------------------------

def test_a_misread_ut_supra_below_the_parsers_carry_takes_the_roots_date(
        tmp_path):
    rows, slug = _rows()
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _scan(), twin_scan=True)
    assert got["slugs"] == [slug]
    new = {c["column"]: c["new"] for c in got["cells"]}
    assert new == {"entry_date": "1217-03-07", "year": "1217", "month": "3",
                   "date_confidence": "inferred"}
    why = got["cells"][0]["why"]
    # read as every carry is read: the carry gate finds its writ above
    assert latinday.carried_from(why) == "carry-3"
    assert "a carry the parser wrote at ingest" in why and "dated-2" in why
    assert "standing 2 writs below it" in why


def test_without_the_other_scan_a_carry_the_parser_wrote_above_is_refused(
        tmp_path, monkeypatch):
    rows, slug = _rows(below=BELOW)
    conn = _corpus(tmp_path / "c.db", rows)
    monkeypatch.setattr(latinday, "page_stream",
                        lambda ident, cache: _scan())
    got = latinday.survey(conn, printed={}, cache="/nowhere", carries={},
                          twin_scan=False)
    assert got["slugs"] == []
    assert got["classes"][latinday.CARRY_ABOVE] == 1
    # the default (run 60) asks its own cache, and it is written so
    for kw in ({"twin_scan": True}, {}):
        got = latinday.survey(conn, printed={}, cache="/nowhere", carries={},
                              later_dated=frozenset(), **kw)
        assert got["slugs"] == [slug]
        assert got["classes"][latinday.CARRIED_BELOW_THE_PARSERS] == 1


def test_a_plain_ut_supra_in_a_volume_with_no_cache_is_read_in_the_other(
        tmp_path):
    rows, slug = _rows(below=BELOW)
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _scan(), twin_scan=True)
    assert got["slugs"] == [slug]
    assert got["classes"][latinday.TWIN_SCAN_BETWEEN] == 1


@pytest.mark.parametrize("links", [1, 2, 3, 4])
def test_a_chain_as_deep_as_the_parser_carries_inferred_is_walked(
        tmp_path, links):
    rows, slug = _rows(links=links)
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _scan(links=links), twin_scan=True)
    assert got["slugs"] == [slug]
    why = got["cells"][0]["why"]
    assert latinday.carried_from(why) == f"carry-{2 + links}"
    assert f"one of {links} such above it going back to dated-2" in why
    assert f"standing {links + 1} writs below it" in why


def test_one_writ_deeper_than_the_parser_carries_inferred_is_refused(
        tmp_path):
    links = parse_latin.MAX_INHERIT_DEPTH       # the row would stand 6 deep
    rows, slug = _rows(links=links)
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _scan(links=links), twin_scan=True)
    assert got["slugs"] == []
    assert got["left"][slug] == latinday.PC_DEEP


# --- each link asked ------------------------------------------------------------

def test_an_uncertain_parser_carry_above_is_refused_by_name(tmp_path):
    rows, slug = _rows(carries=[_carry(3, 3, LINKS[0], conf="uncertain")])
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _scan(), twin_scan=True)
    assert got["slugs"] == []
    assert got["left"][slug] == latinday.PC_UNSURE


def test_an_uncertain_link_further_up_is_refused(tmp_path):
    rows, slug = _rows(carries=[_carry(3, 3, LINKS[0], conf="uncertain"),
                                _carry(4, 4, LINKS[1])])
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _scan(links=2), twin_scan=True)
    assert got["slugs"] == []
    assert got["left"][slug] == latinday.PC_UNSURE


def test_an_uncertain_root_is_refused(tmp_path):
    rows, slug = _rows()
    rows[1] = rows[1][:9] + ("uncertain",) + rows[1][10:]
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _scan(), twin_scan=True)
    assert got["slugs"] == []
    assert got["left"][slug] == latinday.PC_UNSURE


def test_a_link_holding_another_date_than_its_root_is_refused(tmp_path):
    rows, slug = _rows(carries=[_carry(3, 3, LINKS[0]),
                                _carry(4, 4, LINKS[1], iso="1217-03-08")])
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _scan(links=2), twin_scan=True)
    assert got["slugs"] == []
    assert got["left"][slug] == latinday.PC_OTHER


def test_a_link_reading_no_ut_supra_is_refused(tmp_path):
    text = LINKS[0].replace("Teste ut supra.", "Teste rege.")
    rows, slug = _rows(carries=[_carry(3, 3, text)])
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _stream(ABOVE, text, BELOW), twin_scan=True)
    assert got["slugs"] == []
    assert got["left"][slug] == latinday.PC_NOT_UT_SUPRA


def test_ut_supra_in_a_links_body_is_no_clause(tmp_path):
    # the parser carried on "ut supra" ANYWHERE in the writ; a link must
    # read it in its own last clause, as `carry_of` asks it of the row
    text = LINKS[0].replace("de prisa regis. Teste ut supra.",
                            "de prisa regis ut supra. Teste rege.")
    assert parse_latin.UT_SUPRA_RE.search(text)
    rows, slug = _rows(carries=[_carry(3, 3, text)])
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _stream(ABOVE, text, BELOW), twin_scan=True)
    assert got["left"][slug] == latinday.PC_NOT_UT_SUPRA


def test_a_link_a_later_pass_dated_is_no_parsers_carry(tmp_path):
    # run 62: where the later pass dated the writ DIRECTLY above (carry-4),
    # the walk met no carry of the parser's, and says whose it is
    rows, slug = _rows(links=2)
    conn = _corpus(tmp_path / "c.db", rows)
    for later, name in (({"carry-3"}, latinday.PC_NOT_PARSERS),
                        ({"carry-4"}, latinday.CARRY_LATER)):
        got = _survey(conn, _scan(links=2), later=frozenset(later),
                      twin_scan=True)
        assert got["slugs"] == []
        assert got["left"][slug] == name


def test_a_link_of_another_regnal_year_is_refused(tmp_path):
    rows, slug = _rows(carries=[_carry(3, 3, LINKS[0], regnal=2)])
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _scan(), twin_scan=True)
    assert got["left"][slug] == latinday.PC_REGNAL
    rows, slug = _rows(links=2, root_regnal=2)
    conn = _corpus(tmp_path / "d.db", rows)
    got = _survey(conn, _scan(links=2), twin_scan=True)
    assert got["left"][slug] == latinday.PC_REGNAL


def test_an_undated_writ_above_the_chain_is_no_root(tmp_path):
    rows, slug = _rows()
    rows[1] = _undated(2, 2, ABOVE)                # the root put back
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _scan(), twin_scan=True)
    assert got["slugs"] == []
    assert got["left"][slug] == latinday.PC_NO_ROOT


def test_a_chain_at_the_head_of_its_volume_is_no_root(tmp_path):
    rows, slug = _rows()
    rows = [r for r in rows if r[1] not in ("dated-1", "dated-2")]
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _scan(), twin_scan=True)
    assert got["slugs"] == []
    assert got["left"][slug] == latinday.PC_NO_ROOT


@pytest.mark.parametrize("at", [1, 2])
def test_a_writ_the_second_reading_holds_inside_the_chain_is_refused(
        tmp_path, at):
    # between the root and the first link, or between two links
    rows, slug = _rows(links=2)
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _scan(links=2, between=at), twin_scan=True)
    assert got["slugs"] == []
    assert got["left"][slug] == latinday.PC_BETWEEN + latinday.CARRY_BETWEEN


def test_a_writ_between_the_last_link_and_the_row_is_the_carrys_refusal(
        tmp_path):
    rows, slug = _rows()
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _scan(between=2), twin_scan=True)
    assert got["left"][slug] == latinday.CARRY_BETWEEN


# --- the ledgers --------------------------------------------------------------

def test_the_ledgers_name_what_a_later_pass_dated(tmp_path):
    head = "table,row_id,slug,column,old,new,why,status,proposed_by,decided_by,note\n"
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    a.write_text(head + "entries,1,one,entry_date,,1217-03-07,x,acted,p,,\n"
                 + "entries,2,two,date_confidence,uncertain,inferred,x,acted,p,,\n")
    b.write_text(head + "entries,3,three,entry_date,,1217-03-07,x,withdrawn,p,,\n")
    assert latinday.dated_by_ledgers((str(a), str(b))) == {"one", "three"}


def test_the_survey_reads_the_later_ledgers_by_default(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(latinday, "dated_by_ledgers",
                        lambda paths=None: seen.append(paths) or frozenset())
    rows, _ = _rows()
    conn = _corpus(tmp_path / "c.db", rows)
    latinday.survey(conn, printed={}, cache=None, carries={},
                    other_scan_for=lambda r: ("x", _scan()), twin_scan=True)
    from etl import twindate
    assert seen and twindate.LEDGER in seen[0]
    seen.clear()
    latinday.survey(conn, printed={}, cache=None, carries={},
                    other_scan_for=lambda r: ("x", _scan()))
    assert seen and twindate.LEDGER in seen[0]  # the default asks them too
    seen.clear()
    latinday.survey(conn, printed={}, cache=None, carries={},
                    other_scan_for=lambda r: ("x", _scan()), twin_scan=False)
    assert seen == []                          # not without the other scan
