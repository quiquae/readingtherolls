"""Front matter is not an entry, and a whole book is not one either.

The owner opened `charter-ia_rotulichartarumi00grea-00001`, 35,648 characters
of it, and got the printed TITLE PAGE of Rotuli Chartarum served as a charter
of 21 January 1199. The volume's introduction and its index were inside the
parse span, so the reader's first writ began at character zero of the file and
its last one ran to the end.

Three things had to be true to stop that, and each is tested here:

  * `parse_diplomatic.body_span` finds the roll between the editor's own
    running heads, so a dating clause quoted in an INTRODUCTION cannot end an
    entry and no entry can begin before the roll does;
  * `parse_papal` reads the Petitions sub-series, whose date stands at the
    CLOSE of an entry, out of the paragraph it stands in — that volume reached
    the corpus as five entries, one of 1,058,747 characters, because no reader
    claimed it;
  * `etl.verify.check_no_entry_is_a_book` fails a build that still holds one.
"""
import sqlite3

from etl.aalt import parse_calendar, parse_diplomatic, parse_papal
from etl import verify


# --- the Record Commission volumes: an introduction in front, an index behind

_WRIT = ("Rex vic Wiltes salt. Mandam vob qd here faciat prior de Ambresbir "
         "decem quercus in foresta nra. T. me ipo apud Westm. xxix. die "
         "Octobz, anno r. n. ix.\n\n")
# Hardy's introduction quotes writs to illustrate them, dating clause and all,
# which is what made the title page an entry: the first quoted clause in the
# real volume sits 41,548 characters in, and everything before it — the Google
# scanning notice, the title page, the dedication — was entry one.
_INTRO_PAGE = ("INTRODUCTION.\n\nIt was not until the time of Edward the First "
               "that Confirmation Charters became common, as this writ shows: "
               + _WRIT)
_INDEX_PAGE = ("INDEX.\n\nAmbresbir, prior of, 12, 14. Andegavia, comes de, 1. "
               "Aquitannia, dux de, 1.\n\n")
_TITLE = ("ROTULI CHARTARUM. Accurante THOMA DUFFUS HARDY. "
          "AB ANNO MCXCIX. AD ANNUM MCCXVI. PRINTED BY COMMAND OF HIS "
          "MAJESTY KING WILLIAM IV.\n\n")
_VOLUME = (_TITLE + _INTRO_PAGE * 4
           + "ROTULI CHARTARUM.\n\nA.D. 1213.]\n\n" + _WRIT * 40
           + "ROTULI CHARTARUM.\n\n" + _WRIT * 40
           + "ROTULI CHARTARUM.\n\n" + _WRIT * 40
           + _INDEX_PAGE * 4)


def test_body_span_starts_after_the_introduction_and_stops_at_the_index():
    start, end = parse_diplomatic.body_span(_VOLUME)
    assert start > _VOLUME.index("INTRODUCTION.")
    assert "INTRODUCTION." not in _VOLUME[start:end]
    assert "INDEX." not in _VOLUME[start:end]
    assert "AB ANNO MCXCIX" not in _VOLUME[start:end]


def test_no_entry_is_cut_out_of_the_front_matter():
    """The clause a preface QUOTES must not end an entry.

    This is the exact failure the owner found: a writ of 11 Henry III quoted in
    a footnote of Hardy's introduction ended an "entry" that was the title
    page, and it was dated 1199 because that was the only year the volume's
    printed range would admit."""
    rows = parse_diplomatic.parse_text(_VOLUME, identifier="test")
    assert rows, "the roll itself must still be read"
    for r in rows:
        assert "PRINTED BY COMMAND" not in r["entry_text"]
        assert "INTRODUCTION." not in r["entry_text"]
        assert "Ambresbir, prior of, 12, 14" not in r["entry_text"]


def test_the_roll_between_them_is_still_read_whole():
    """Bounding the span must not cost writs: all 120 are still there."""
    rows = parse_diplomatic.parse_text(_VOLUME, identifier="test")
    assert len(rows) == 120


def test_a_volume_with_no_running_heads_is_read_whole_not_refused():
    """The same fallback `parse_papal.calendar_span` takes: a volume whose
    front matter this cannot locate is read entire rather than thrown away."""
    plain = "A.D. 1213.]\n\n" + _WRIT * 40
    assert parse_diplomatic.body_span(plain) == (0, len(plain))
    assert len(parse_diplomatic.parse_text(plain, identifier="t")) == 40


# --- the Petitions sub-series: the date at the close, not in front ----------

_PET_HEAD = "PETITIONS, VOL. XXVIII.\n\n"
_PET = ("(f. 99.) Thomas Fastolf, archdeacon of Norwich. On behalf of Hugh de "
        "Tetteworde, clerk, for the parish church of Stalham, void by the "
        "provision of the said Thomas. Granted. Villeneuve by Avignon, "
        "2 Kal. Aug.\n\n")
_PET_SUPRA = ("(f. 99.) The same. On behalf of Richard Corbyn, for provision "
              "to him of a benefice in the gift of the abbess of Wilton. "
              "Granted. Dated as above.\n\n")
# 110 repeats, not 3: `is_papal` asks for MIN_REGESTA_HEADS running heads AND
# MIN_ROMAN_DATES real Roman dates before it claims a volume, which is the
# two-signal caution that keeps it off a book quoting one papal letter.
_PETITIONS = ("A.D. 1342-1419.\n\n" + (_PET_HEAD + "1350.\n\n" + _PET
                                       + _PET_SUPRA) * 110
              + "INDEX OF PERSONS AND PLACES.\n\n")


def test_the_petitions_volume_is_claimed_and_named():
    assert parse_papal.is_papal(_PETITIONS)
    assert parse_papal.is_petitions(_PETITIONS)


def test_a_petition_is_dated_by_the_reply_printed_inside_it():
    """Not by the reply of the petition before it.

    This is why the volume was refused for so long, and refusing it did not
    keep it out of the corpus — it only sent it to a reader with no boundary at
    all. Measured on the scan, 999 of its 1,153 dated paragraphs carry the date
    in their closing stretch, so the date is read from the paragraph it stands
    in and from nowhere else."""
    rows = parse_papal.parse_text(_PETITIONS, identifier="test")
    dated = [r for r in rows if r["entry_date"]]
    assert dated
    for r in dated:
        if r["raw_date_text"] != "Dated as above":
            token = r["raw_date_text"].replace(" ", "").lower()
            assert token in r["entry_text"].replace(" ", "").lower()


def test_dated_as_above_carries_the_reply_before_it():
    """The same carry-forward a witness clause makes, and it must land on a row
    whose own text asks for it."""
    rows = parse_papal.parse_text(_PETITIONS, identifier="test")
    carried = [r for r in rows if r["raw_date_text"] == "Dated as above"]
    assert carried
    for r in carried:
        assert parse_papal._PET_SUPRA_RE.search(r["entry_text"])
        assert r["entry_date"]


def test_the_petitions_volume_splits_instead_of_becoming_one_blob():
    rows = parse_papal.parse_text(_PETITIONS, identifier="test")
    assert len(rows) == 220
    assert max(len(r["entry_text"]) for r in rows) < 1000


def test_the_letters_volumes_are_not_read_as_petitions():
    """A head this module already knew must still route the old way."""
    letters = ("REGESTA, VOL. IV.\n\n1350.\n\n"
               "6 Kal. May. Lateran. (f. 158.)\n\n"
               "To the bishop of Norwich. Mandate to admit John de Bate, "
               "M.A., to a canonry of Lincoln, notwithstanding that he holds "
               "the church of Stalham.\n\n") * 110
    assert parse_papal.is_papal(letters)
    assert not parse_papal.is_petitions(letters)


# --- the guard --------------------------------------------------------------

def _corpus(*lengths):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT)")
    # `slug` because the guard names the entry it is complaining about, and
    # a fixture without it made all three of these tests ERROR rather than
    # fail -- so the boundary guard has been checking nothing, loudly, and
    # nobody read the noise.
    db.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INT,"
               " slug TEXT, entry_text TEXT)")
    db.execute("INSERT INTO volumes VALUES (1, 'charter/ia_test')")
    for i, n in enumerate(lengths):
        db.execute("INSERT INTO entries (volume_id, slug, entry_text)"
                   " VALUES (1, ?, ?)", (f"charter-ia_test-{i:05d}", "x" * n))
    return db


def test_the_guard_passes_a_corpus_of_ordinary_entries():
    ck = verify.Checks()
    verify.check_no_entry_is_a_book(_corpus(300, 2000, 20788), ck)
    assert not ck.failed


def test_the_guard_fails_on_a_book_and_names_the_volume():
    """One entry of 1,058,747 characters passed every other check in the file."""
    ck = verify.Checks()
    verify.check_no_entry_is_a_book(_corpus(300, 1058747), ck)
    assert ck.failed
    assert any("charter/ia_test" in detail for _s, _n, detail in ck.results)


def test_the_longest_confirmed_single_act_still_passes():
    """King John's charter of liberties to the burgesses of Dungarvan, 19 July
    1214, is 20,788 characters and is one enrolment. The threshold has to sit
    above it or the guard withdraws real records."""
    assert 20788 < verify.NOT_ONE_ACT
    ck = verify.Checks()
    verify.check_no_entry_is_a_book(_corpus(20788), ck)
    assert not ck.failed


# --- the English calendars: a run of recognisances under one dateline -------

_RUN = (
    "Jan. 30. Westminster. Thomas le Latimer, of Wardon, acknowledges that he "
    "owes to John de Weston, the younger, 50 marks; to be levied, in default "
    "of payment, of his lands and chattels in co. Bedford. "
    "John de Benteleye acknowledges that he owes to Robert de Bardelby, "
    "clerk, 10l.; to be levied, in default of payment, of his lands and "
    "chattels in cos. Buckingham and Hertford. Sent to the exchequer. "
    "MEMBRANE lld. Peter Corbet acknowledges that he owes to Roger de Mortuo "
    "Mari of Wygemore 10 marks; to be levied, in default of payment, of his "
    "lands and chattels in co. Salop. The chancellor received [the "
    "recognisance]. Enrolment of release from John Russel, knight, to Sir "
    "Bartholomew de Badelesmere, knight, of his right in all the lands that "
    "they hold in Milton, co. Northampton. Witnesses: Sir Robert de Monte "
    "Alto, knight; Sir Walter de Teye, knight. Dated at Stokwell, on Thursday "
    "before the feast of Simon and Jude, 2 Edward III.")


def _pieces(text, membrane="12d"):
    return parse_calendar.split_enrolments(parse_calendar._clean(text), membrane)


def test_a_run_of_recognisances_becomes_one_entry_each():
    """The owner's entry held nine acts in 2,298 characters and every check we
    had passed it, because no rule was about how many acts an entry holds."""
    got = _pieces(_RUN[_RUN.index("Thomas"):])
    assert len(got) == 4
    assert got[0][0].startswith("Thomas le Latimer")
    assert got[1][0].startswith("John de Benteleye")
    assert got[2][0].startswith("Peter Corbet")
    assert got[3][0].startswith("Enrolment of release")


def test_an_interior_membrane_heading_is_a_hard_boundary():
    """The roll physically changed skin, so nothing can span it — and the new
    membrane travels with the acts under it instead of the block's first one."""
    got = _pieces(_RUN[_RUN.index("Thomas"):])
    assert [m for _t, m in got] == ["12d", "12d", "11d", "11d"]
    assert not any("MEMBRANE" in t.upper() for t, _m in got)


def test_the_membrane_numeral_survives_the_scanner():
    """"lld" is 11d. A membrane is numbered; a letter in its number is a
    misread glyph, not a membrane called ell."""
    assert parse_calendar._membrane_number("lld"[:2], "d") == "11d"
    assert parse_calendar._membrane_number("12", "d") == "12d"


def test_a_marginal_note_joins_the_act_it_annotates():
    """"Sent to the exchequer." is the clerk recording what became of the
    recognisance above it. On its own it names nobody and enrols nothing."""
    got = _pieces(_RUN[_RUN.index("Thomas"):])
    assert "Sent to the exchequer" in got[1][0]
    assert "The chancellor received" in got[2][0]
    assert not any(t.startswith("Sent to the exchequer") for t, _m in got)


def test_the_county_full_stop_is_not_a_sentence_end():
    """Every recognisance ends "in co. Bedford." and a naive sentence split
    cuts inside the county, which would sever the subject from its own act."""
    got = _pieces(_RUN[_RUN.index("Thomas"):])
    assert not any(t.startswith("Bedford") or t.startswith("Salop")
                   for t, _m in got)


def test_no_piece_invents_a_date():
    """The release carries "Dated at Stokwell ... 2 Edward III" in its own
    words. The recognisances in front of it take the dateline printed above the
    run, and spreading the release's date over them would invent three."""
    rows = parse_calendar.parse_volume("Membrane 12d\n" + _RUN, "t",
                                       reign="edw2", split=False)
    assert len({r["entry_date"] for r in rows}) == 1
    assert len({r["raw_date_text"] for r in rows}) == 1


def test_the_running_head_is_not_content():
    rows = parse_calendar.parse_volume(
        "Membrane 12d\nJan. 30. Westminster. Grant to John de Weston of a tun "
        "of wine yearly. CALENDAR OF CLOSE ROLLS. Membrane 12d—cont. "
        "The like to Robert de Bardelby.", "t", reign="edw2", split=False)
    assert rows
    for r in rows:
        assert "CALENDAR OF CLOSE ROLLS" not in r["entry_text"]
        assert "cont." not in r["entry_text"]


def test_an_ordinary_entry_is_left_alone():
    """One act, no formula, no membrane heading: nothing to cut, and the block
    must come back exactly as it went in."""
    one = ("Grant to John de Weston of a tun of wine yearly, to be taken in "
           "the port of London by the hands of the king's butler.")
    assert _pieces(one) == [(one, "12d")]
