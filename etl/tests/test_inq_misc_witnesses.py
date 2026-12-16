"""The witnesses (`etl.inqmiscdate --second-reading --witnesses`): a row whose
dateline and editors' bracket disagree as the page prints them is written only
where two or more families of witnesses NAME one candidate, each having judged
it standing and refuted every other, and none refutes it."""
import sqlite3

import pytest

from etl import inqmiscdate as Q
from etl.aalt import reigns

# vol. I no. 233 as the page prints it: the bracket's tens digit one out
SLIP = ("233. Writ to the sheriff of Kent to enquire touching the manor of"
        " Hoo. Witness, R. earl of Cornwall. Westminster. 10 November 41 Henry"
        " III. [1246.] Inquisition. C. Inq. Misc. File 10. (3.)")


def test_a_disagreement_has_the_number_and_the_bracket_as_candidates():
    cls, c = Q.witness_candidates(SLIP, {"hen3", "edw1"})
    assert cls is None
    assert c == {"N": ("hen3", 41, 1256, "1256-11-10"),
                 "B": ("hen3", 31, 1246, "1246-11-10")}


def test_the_volumes_other_king_is_a_candidate_where_number_and_bracket_meet():
    # no. 205: "2 May 38 Edward III. [1254.]" in Henry III's volume
    text = "205. Writ. Westminster. 2 May 38 Edward III. [1254.] View."
    cls, c = Q.witness_candidates(text, {"hen3", "edw1"})
    assert cls is None
    assert c == {"N": ("edw3", 38, 1364, "1364-05-02"),
                 "K": ("hen3", 38, 1254, "1254-05-02")}


def test_a_bracket_naming_no_year_of_its_king_leaves_one_candidate():
    # no. 962: "1 July 1 Edward III. [1237.]", the digits transposed
    text = "962. Writ. Carnarvon. 1 July 1 Edward III. [1237.] Inquisition."
    assert Q.witness_candidates(text, {"edw2", "edw3"}) == (Q.W_ONE, None)


def test_a_numeral_read_as_no_king_in_particular_is_several_readings():
    text = "9. Writ. Westminster. 12 April 6 Edward. [1280.] Inquisition."
    assert Q.witness_candidates(text, {"edw1", "edw2"}) == (Q.W_SEVERAL, None)


CANDS = {"N": ("hen3", 41, 1256, "1256-11-10"),
         "B": ("hen3", 31, 1246, "1246-11-10")}


def test_two_families_naming_one_candidate_write_it():
    v = {"file and order": {"N": True, "B": False},
         "itinerary": {"N": True, "B": False}, "teste": {}}
    assert Q.decide(CANDS, v) == ("N", ["file and order", "itinerary"])


def test_one_family_naming_is_not_enough():
    assert Q.decide(CANDS, {"file and order": {"N": True, "B": False}}) == (
        None, [])


def test_a_family_that_only_refutes_the_other_names_nothing():
    # the shape of both wrong writes the agreeing rows showed (nos. 346 and
    # 1651): a late file names the later year, and the itinerary, seeing no
    # act beside the later day, refutes the right one
    v = {"file and order": {"N": False, "B": True}, "itinerary": {"N": False}}
    assert Q.decide(CANDS, v) == (None, [])


def test_any_family_refuting_a_candidate_keeps_it_unwritten():
    v = {"file and order": {"N": True, "B": False},
         "itinerary": {"N": True, "B": False},
         "own date": {"N": False, "B": True}}
    assert Q.decide(CANDS, v) == (None, [])


def test_the_return_dated_after_its_heading_is_read():
    after = (" Inquisition :— Willeburn. Tuesday before St. Mark 20 Edward I."
             " Jurors say.")
    got = Q.return_date(after)
    assert [(iso, p) for iso, _s, p in got] == [
        ("1292-04-22", "Tuesday before St. Mark 20 Edward I")]


def test_a_heading_that_lost_its_colon_is_read_to_its_stop():
    # no. 1854's extent, which no ":-" closes
    after = (" By petition of the Council. Extent of lands of William le Taylur"
             " in Langedon. West Langedon. Friday before the Annunciation 29"
             " Edward I. Sum, 495.")
    assert Q.return_date(after)[0][0] == "1301-03-17"
    Q_was = Q.HEADING_TO_ITS_STOP
    try:
        Q.HEADING_TO_ITS_STOP = False
        assert Q.return_date(after) is None
    finally:
        Q.HEADING_TO_ITS_STOP = Q_was


def test_a_date_the_findings_recite_is_no_returns_date():
    after = (" Inquisition :— Hoo. The said manor was held in the year 30"
             " Edward I by John.")
    assert Q.return_date(after) is None


def test_a_return_before_its_writ_refutes_and_a_mittatis_is_not_asked():
    after = " Inquisition :— Willeburn. Tuesday before St. Mark 20 Edward I."
    late = {"N": ("edw1", 16, 1288, "1288-11-07"),
            "B": ("edw1", 20, 1292, "1292-11-07")}
    window = "Writ to the escheator. Westminster. "
    assert Q.own_date(after, window, len(window), late) == {
        "N": True, "B": False}
    mittatis = "Writ of mittatis to the escheator. Westminster. "
    assert Q.own_date(after, mittatis, len(mittatis), late) == {}


def test_a_fixed_days_weekday_holds_only_in_some_years():
    # no. 875: "Friday the morrow of St. James" is a Friday in 1325
    phrase = "Friday the morrow of St. James"
    assert Q.weekday_holds(phrase, "Friday", "1325-07-16") is True
    assert Q.weekday_holds(phrase, "Friday", "1323-07-16") is False


def test_the_kings_absences_are_named():
    assert reigns.king_abroad("hen3", "1254-05-02")       # Gascony
    assert not reigns.king_abroad("hen3", "1263-11-19")
    assert reigns.king_abroad("john", "1210-07-01")       # Ireland
    assert not reigns.king_abroad(None, "1254-05-02")


def _corpus(path):
    """A volume of Henry III: File 10's dated rows of 41 Henry III either
    side of no. 233, and the crown's acts at Westminster in November 1256
    and at Woodstock in November 1246."""
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);
        CREATE TABLE locations (id INTEGER PRIMARY KEY, canonical_name TEXT,
                                county TEXT);
        CREATE TABLE location_variants (location_id INTEGER, variant_name TEXT);
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY, slug TEXT UNIQUE NOT NULL,
          volume_id INTEGER, monarch_id INTEGER, roll_type_id INTEGER,
          entry_order INTEGER, entry_text TEXT, source_ref TEXT,
          entry_date TEXT, year INTEGER, month INTEGER,
          regnal_year INTEGER, raw_date_text TEXT, date_confidence TEXT,
          location_id INTEGER, raw_location_text TEXT,
          regnal_year_from_date INTEGER);
        INSERT INTO monarchs VALUES (1, 'hen3'), (2, 'edw1');
        INSERT INTO roll_types VALUES (1, 'inq-misc'), (2, 'patent');
        INSERT INTO locations VALUES (1, 'Westminster', 'Middlesex'),
                                     (2, 'Woodstock', 'Oxfordshire');
    """)
    rows = [("a", 1, 1, "231. Writ. C. Inq. Misc. File 10. (1.)", "1256-10-20", 41),
            ("b", 1, 2, "232. Writ. C. Inq. Misc. File 10. (2.)", "1256-10-30", 41),
            ("x", 1, 3, SLIP, None, None),
            ("c", 1, 4, "234. Writ. C. Inq. Misc. File 10. (4.)", "1256-12-29", 41),
            ("d", 1, 5, "235. Writ. C. Inq. Misc. File 10. (5.)", "1257-01-20", 41),
            ("e", 1, 6, "236. Writ. C. Inq. Misc. File 10. (6.)", "1257-02-02", 41),
            ("f", 1, 7, "237. Writ. C. Inq. Misc. File 10. (7.)", "1257-03-02", 41)]
    for slug, vol, order, text, date, regnal in rows:
        conn.execute(
            "INSERT INTO entries (slug, volume_id, monarch_id, roll_type_id,"
            " entry_order, entry_text, entry_date, year, regnal_year,"
            " date_confidence, source_ref)"
            " VALUES (?,?,1,1,?,?,?,?,?,?,?)",
            (slug, vol, order, text, date, int(date[:4]) if date else None,
             regnal, "inferred" if date else "uncertain",
             f"calendarofinquis01lond no.{text.split('.')[0]}"))
    # and the regency's at Westminster in May 1254, the king in Gascony
    for i, (day, loc) in enumerate([("1256-11-09", 1), ("1256-11-10", 1),
                                    ("1256-11-11", 1), ("1246-11-09", 2),
                                    ("1246-11-10", 2), ("1246-11-12", 2),
                                    ("1254-05-01", 1), ("1254-05-02", 1),
                                    ("1254-05-03", 1)]):
        conn.execute(
            "INSERT INTO entries (slug, volume_id, monarch_id, roll_type_id,"
            " entry_order, entry_text, entry_date, year, date_confidence,"
            " location_id) VALUES (?,9,1,2,?,?,?,?, 'inferred', ?)",
            (f"p{i}", i, "Grant.", day, int(day[:4]), loc))
    conn.commit()
    conn.row_factory = sqlite3.Row
    return conn


# the volume's Tesseract reading of no. 233, its dateline and bracket read
# alike: the second reading reads it, leaves it, and the witnesses judge it
AGAIN = ("232. Writ to the sheriff.\n"
         "233. Writ to the sheriff of Kent to enquire touching the manor of\n"
         "Hoo. Witness, R. earl of Cornwall. Westminster. 10 November 41 Henry\n"
         "III. [1246.] Inquisition. C. Inq. Misc. File 10. (3.)\n"
         "234. Writ to the sheriff.\n")
TEXTS = {"calendarofinquis01lond": AGAIN}.get
# and read otherwise: 47 where the stored text has 41
TEXTS_OTHER = {"calendarofinquis01lond": AGAIN.replace("41 Henry", "47 Henry")}.get
# and holding no line its number heads
TEXTS_NONE = {"calendarofinquis01lond": "nothing of no. 233 here"}.get


def test_a_row_the_second_reading_cannot_read_is_not_witnessed(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    got = Q.survey(conn, {}.get, witnesses=True)
    assert got["classes"] == {Q.AGAIN_UNSEEN: 1} and got["cells"] == []
    assert got["keep"] == frozenset({"x"})


def test_the_witnesses_write_the_number_two_families_name(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    got = Q.survey(conn, TEXTS, witnesses=True)
    assert got["classes"][Q.W_WRITTEN["N"]] == 1
    # the volume too: its dated rows span 1256-57, and 1246 is outside
    assert got["witnessed"] == [
        ("x", "N", ["volume", "file and order", "itinerary"], "1256-11-10")]
    cols = {c["column"]: c["new"] for c in got["cells"]}
    assert cols["entry_date"] == "1256-11-10" and cols["regnal_year"] == "41"
    assert "regnal_year_from_date" not in cols
    assert ("the volume, file and order, itinerary witnesses name N"
            in got["cells"][0]["why"])


def test_without_the_witnesses_the_row_is_left(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    assert Q.survey(conn, TEXTS)["cells"] == []


def test_a_year_from_the_bracket_is_counted_and_marked(tmp_path):
    # the number's slip: 31 Henry III printed where the witnesses name the
    # bracket's 1256, so its regnal year (41) is counted, not printed
    conn = _corpus(tmp_path / "c.db")
    conn.execute("UPDATE entries SET entry_text = replace(entry_text,"
                 " '10 November 41 Henry III. [1246.]',"
                 " '10 November 31 Henry III. [1256.]') WHERE slug = 'x'")
    again = {"calendarofinquis01lond": AGAIN.replace("41 Henry", "31 Henry")
             .replace("[1246.]", "[1256.]")}.get
    got = Q.survey(conn, again, witnesses=True)
    assert got["witnessed"][0][:2] == ("x", "B")
    cols = {c["column"]: c["new"] for c in got["cells"]}
    assert cols["regnal_year"] == "41"
    assert cols["regnal_year_from_date"] == "1"


def test_the_itinerary_is_silent_on_a_day_the_king_was_abroad(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    w = Q.Witnesses(conn)
    abroad = {"N": ("hen3", 38, 1254, "1254-05-02"),
              "B": ("hen3", 31, 1246, "1246-11-10")}
    assert w.itinerary("Woodstock", abroad) == {"B": True}
    # the same acts on a day the king was at home refute the place
    home = {"N": ("hen3", 41, 1256, "1256-11-10"),
            "B": ("hen3", 31, 1246, "1246-11-10")}
    assert w.itinerary("Woodstock", home) == {"N": False, "B": True}


def test_an_itinerary_placing_no_candidate_at_the_place_is_silent(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    w = Q.Witnesses(conn)
    assert w.itinerary("Canterbury", CANDS) == {}


def test_the_command_wants_the_second_reading_beside_the_witnesses(tmp_path):
    db = tmp_path / "c.db"
    _corpus(db).close()
    ledger = tmp_path / "l.csv"
    assert Q.main([str(db), "--witnesses", "--apply", "--ledger",
                   str(ledger)]) == 2
    assert not ledger.exists()


def test_the_witnesses_write_and_revert_through_the_ledger(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    got = Q.survey(conn, TEXTS, witnesses=True)
    ledger = tmp_path / "l.csv"
    n = Q.apply(conn, got, str(ledger))
    assert n == len(got["cells"]) == 6
    assert tuple(conn.execute(
        "SELECT entry_date, regnal_year, raw_date_text FROM entries"
        " WHERE slug = 'x'").fetchone()) == (
        "1256-11-10", 41, "10 November 41 Henry III.")
    assert Q.survey(conn, TEXTS, witnesses=True)["cells"] == []
    back, _left = Q.revert(conn, str(ledger))
    assert back == 6
    assert tuple(conn.execute(
        "SELECT entry_date, regnal_year FROM entries WHERE slug = 'x'"
    ).fetchone()) == (None, None)


def test_a_second_reading_printing_another_dateline_is_not_witnessed(tmp_path):
    # no. 31: the text's "20" is the scan's 26, so a candidate built from it
    # is built from a misread (the review, 2026-12-06)
    conn = _corpus(tmp_path / "c.db")
    got = Q.survey(conn, TEXTS_OTHER, witnesses=True)
    assert got["classes"] == {Q.W_UNALIKE: 1} and got["cells"] == []


def test_no_second_reading_and_no_crop_reading_is_not_witnessed(
        tmp_path, monkeypatch):
    monkeypatch.setattr(Q, "SEEN", str(tmp_path / "none.csv"))
    conn = _corpus(tmp_path / "c.db")
    got = Q.survey(conn, TEXTS_NONE, witnesses=True)
    assert got["classes"] == {Q.W_UNALIKE: 1}


@pytest.mark.parametrize("printed, status, written", [
    ("10 November 41 Henry III. [1246.]", "confirmed", True),
    ("10 November 41 Henry III. [1246.]", "proposed", False),
    ("10 November 47 Henry III. [1246.]", "confirmed", False),
    ("10 November 41 Henry III. [1256.]", "confirmed", False),
])
def test_a_crop_reading_lets_the_witnesses_judge_a_row_with_no_second_reading(
        tmp_path, monkeypatch, printed, status, written):
    seen = tmp_path / "seen.csv"
    seen.write_text("slug,leaf,printed,status,decided_by,note\n"
                    f"x,100,{printed},{status},a reader,\n")
    monkeypatch.setattr(Q, "SEEN", str(seen))
    conn = _corpus(tmp_path / "c.db")
    got = Q.survey(conn, TEXTS_NONE, witnesses=True)
    assert bool(got["witnessed"]) is written


def test_a_row_the_first_reading_writes_is_never_witnessed(tmp_path):
    # the gate's remedy on a rebuilt corpus: a dateline its bracket agrees
    # with is the first reading's, never "one candidate only"
    conn = _corpus(tmp_path / "c.db")
    conn.execute("UPDATE entries SET entry_text = replace(entry_text,"
                 " '[1246.]', '[1256.]') WHERE slug = 'x'")
    got = Q.survey(conn, TEXTS, witnesses=True)
    assert got["classes"] == {Q.WRITTEN: 1}


def test_read_alike_compares_the_whole_printed_line():
    row = {"entry_text": SLIP, "source_ref": "calendarofinquis01lond no.233"}
    assert Q.read_alike(row, TEXTS) is True
    assert Q.read_alike(row, TEXTS_OTHER) is False
    assert Q.read_alike(row, TEXTS_NONE) is None
    other_bracket = {"calendarofinquis01lond": AGAIN.replace("[1246.]", "[1256.]")}.get
    assert Q.read_alike(row, other_bracket) is False


HEN = [("hen3", 41)] * 6


def test_the_file_and_order_refuse_a_candidate_of_another_king():
    assert Q._file_fits("edw1", 41, HEN) is False
    assert Q._order_fits("edw1", 41, HEN[:3], HEN[:3]) is False
    assert Q._file_fits("hen3", 41, HEN) is True
    assert Q._file_fits("hen3", 44, HEN) is False      # more than 1 after
    assert Q._file_fits("hen3", 39, HEN) is True       # 2 before: a late return


def test_the_file_wants_five_rows_and_one_span():
    assert Q._file_fits("hen3", 41, HEN[:4]) is None
    mixed = [("hen3", 35), ("hen3", 36), ("hen3", 41), ("hen3", 41),
             ("hen3", 44), ("hen3", 45)]
    assert Q._file_fits("hen3", 41, mixed) is None
    assert Q._order_fits("hen3", 41, [], HEN[:3]) is None


def test_the_teste_wants_two_dated_rows(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    w = Q.Witnesses(conn)
    before = "Writ. Witness, Edmund, earl of Cornwall. Westminster. "
    w.texts = [(1, 1288, "Witness, Edmund, earl of Cornwall. Westminster.")]
    assert w.teste(before, "Westminster", CANDS) == {}
    w.texts.append((2, 1287, "Witness, Edmund, earl of Cornwall. Windsor."))
    assert w.teste(before, "Westminster", CANDS) == {"N": False, "B": False}
    assert w.teste(before, "Westminster", CANDS, 2) == {}   # not itself


def test_a_return_dated_by_its_regnal_year_alone_refutes_by_its_span():
    after = " Inquisition :— Willeburn. Tuesday 20 Edward I. Jurors say."
    late = {"N": ("edw1", 21, 1293, "1293-01-10"),
            "B": ("edw1", 19, 1291, "1291-01-10")}
    window = "Writ. Westminster. "
    assert Q.own_date(after, window, len(window), late) == {
        "N": False, "B": True}


def test_the_return_reader_stops_where_the_findings_begin():
    after = (" Inquisition :— The jurors say that John held 30 acres there."
             " Tuesday before St. Mark 20 Edward I.")
    assert Q.return_date(after) is None


@pytest.mark.parametrize("acts, verdict", [
    ((2, 5, 0), {"N": True}),       # at the place
    ((0, 5, 0), {"N": False}),      # elsewhere
    ((2, 2, 0), {}),                # fewer than 3 acts: silent
    ((2, 5, 2), {}),                # 2 of 5 abroad: silent
])
def test_the_itinerary_wants_three_acts_and_the_king_at_home(
        tmp_path, acts, verdict):
    conn = _corpus(tmp_path / "c.db")
    w = Q.Witnesses(conn)
    w.memo[("Hoo", "1256-11-10")] = acts
    w.memo[("Hoo", "1246-11-10")] = (0, 0, 0)       # nothing beside B
    assert w.itinerary("Hoo", CANDS) == verdict
