"""OCR calendar parser (pilot) — fixture-based, no network."""
from etl.aalt import parse_calendar as pc

# Two membranes, a regnal running header, inline dates, warranties, an index tail.
_FIX = (
    "Google front-matter boilerplate to be discarded.\n"
    "Membrane 44\n"
    "22 EDWARD III\n"
    "Jan. 26. Grant for life to Giles de Bello Campo of two tuns of wine "
    "in the port of Bristol yearly. By p.s.\n"
    "Jan. 27. Pardon to Richard atte Welle of the king's suit for the death "
    "of John. By K.\n"
    "Membrane 30\n"
    "Feb. 2. Presentation of John Luffe, chaplain, to the church of "
    "Kyngesdoune, in the diocese of Canterbury.\n"
    "GENERAL INDEX\n"
    "Welle, Richard atte, 1, 2, 3 ... (index noise) ...\n"
)


def test_strip_apparatus_drops_boilerplate_and_index():
    body = pc.strip_apparatus(_FIX)
    assert body.startswith("Membrane 44")
    assert "GENERAL INDEX" not in body
    assert "front-matter" not in body


def test_segments_entries_with_dates_types_membranes():
    recs = pc.parse_volume(_FIX, "calendarpatentr02changoog")
    assert len(recs) == 3
    a, b, c = recs
    assert a["raw_date_text"] == "Jan. 26." and a["primary_type"] == "grant"
    assert a["membrane"] == "44" and a["has_warranty"] is True
    assert a["regnal_year"] == 22
    assert a["entry_date"] == "1348-01-26"          # 22 Edw III -> 1348
    assert a["source"] == "ia"
    assert a["source_ref"] == "calendarpatentr02changoog m.44"
    assert b["primary_type"] == "pardon" and b["has_warranty"] is True
    assert c["membrane"] == "30" and c["primary_type"] == "presentation"
    assert c["entry_date"] == "1348-02-02"


def test_classify_type():
    assert pc.classify_type("Licence for the alienation in mortmain") == "licence"
    assert pc.classify_type("Inspeximus of letters patent") == "inspeximus"
    assert pc.classify_type("Whereas the king lately ...") == "other"


# The bare-address test's three stems (step 6 of the address item,
# 2026-11-02): `acknowledg`, `licen` and `enrol` sit inside a closing `\b`,
# so the default never reads `acknowledges`, `licence` or `enrolment` as a
# command. The bounded test does, opt-in, in a piece of two sentences or
# more, and changes no other word.
def test_the_bounded_bare_test_reads_the_three_stems_as_commands():
    from etl.aalt.parse_calendar import _is_bare_address
    for act in ("To the sheriff of York. Michael de Meledon acknowledges that he owes.",
                "To the sheriff of York. Michael acknowledged it.", "To the sheriff of York. Licence to enfeoff.",
                "To the sheriff of York. Faculty to license six clerks.",
                "To the sheriff of York. The enrolment is made.", "To the sheriff of York. Enrolled at request."):
        assert _is_bare_address(act)                     # the default, as ever
        assert not _is_bare_address(act, bounded=True), act
    # one sentence is an address however it is described: an addressee's
    # own words may hold the word (`calendarofcloser09grea`'s Walkelate,
    # whose command follows), and a licentiate is a degree, not a licence
    for act in ("To the sheriff of York.", "the sheriff of Stafford.",
                "To W. elect confirmed of Worcester.", "To X, to enrol it.",
                "To Robert Mey, licentiate of civil law.",
                "To the sheriff of York. Mey, licentiate of civil law.",
                "To William Walkelate, appointed to arrest all men crossing"
                " without the king s licence, in the River Thames.",
                "To the king, by licence.", "To X, enrolment of the deed."):
        assert (_is_bare_address(act, bounded=True)
                == _is_bare_address(act)), act
    assert not _is_bare_address("To the sheriff of York. Order to pay.", bounded=True)
    assert not _is_bare_address("To X, enrol it.", bounded=True)


def test_split_acts_bounded_cuts_a_whole_writ_the_bare_test_joined():
    from etl.aalt.parse_calendar import split_acts
    # `calendarofclose05grea`'s leaf 34: a `Whereas` writ, which holds no
    # command word, joined to the `The like` after it
    writ = ("To the sheriff of Kent. Whereas the king lately gave licence to"
            " Alexander de Balliolo to enfeoff his son.")
    like = "The like to the sheriff of Hertford."
    assert split_acts(f"{writ} {like}") == [f"{writ} {like}"]
    assert split_acts(f"{writ} {like}", bounded=True) == [writ, like]
    # a bare address still joins its command, bounded or not
    addr = "To the sheriff of Kent. Order to deliver Alexander's lands."
    assert split_acts(addr) == split_acts(addr, bounded=True) == [addr]
