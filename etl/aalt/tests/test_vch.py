"""The Victoria County History pass: rights, reading, joining.

Three things are worth a test here and they are not the regexes. That a volume
is called public domain only on a date somebody printed; that a group heading
naming an order cannot run on past the houses it governs; and that a name
match across a county boundary is not a match at all.
"""
from __future__ import annotations

from pathlib import Path

from etl.aalt import parse_vch, vch, vch_link

REPO = Path(__file__).resolve().parents[3]


# ---------------------------------------------------------------------------
# Which volumes may be read
# ---------------------------------------------------------------------------
def test_county_read_from_the_title():
    assert vch.county_of(
        "The Victoria history of the county of Nottingham") == "Nottinghamshire"
    assert vch.county_of(
        "The Victoria History of the Counties of England Shropshire") == "Shropshire"
    assert vch.county_of(
        "The Victoria history of the county of Lancaster;") == "Lancashire"


def test_the_ontario_counties_are_not_english_ones():
    """"County of Victoria" answers the search and is in Canada."""
    assert vch.county_of(
        "Illustrated atlas of the Dominion of Canada") == ""
    assert vch.county_of(
        "A history of the township of Emily in the county of Victoria") == ""


def test_imprint_year_is_anchored_on_the_publisher():
    """A year in the front matter is a footnote unless the imprint owns it."""
    page = ("Raine, Hist. of Blyth (1860), 12-16. Cited 1877 and 1884.\n"
            "THE VICTORIA HISTORY OF THE COUNTY OF LANCASTER\n"
            "LONDON\nARCHIBALD CONSTABLE AND COMPANY LIMITED\n1908\n")
    assert vch.imprint_year(page) == ("1908", "title page imprint")
    silent = "LONDON\nCONSTABLE AND COMPANY LIMITED\nThis History is issued\n"
    year, basis = vch.imprint_year(silent)
    assert year == ""
    assert "no year" in basis


def test_the_imprint_year_is_not_taken_from_the_advertisements():
    """At a 400 character window Lincolnshire volume 2 read 1900 out of a
    table of other counties' volumes printed after the imprint."""
    page = ("LONDON\nArchibald Constable & Company Limited\n"
            + "and printed by Eyre & Spottiswoode. " * 8 + "\nSTAFFORDSHIRE 1900\n")
    assert vch.imprint_year(page)[0] == ""


def test_volume_number_read_from_the_scan():
    assert vch.volume_of("EDITED BY WILLIAM PAGE\nVOLUME TWO\nLONDON") == "2"
    assert vch.volume_of("A HISTORY OF LANCASHIRE Vol. IV") == "4"
    assert vch.volume_of("no statement of volume here") == ""


def test_volume_eleven_is_the_scanner_reading_two():
    """These title pages set the number in roman, so a token made only of
    ones is II and not the eleventh volume of a two volume county."""
    assert vch.volume_of("VOLUME   11") == "2"
    assert vch.volume_of("VOLUME 111") == "3"
    assert vch.volume_of("VOLUME 1") == "1"


def test_the_county_is_confirmed_from_the_volumes_own_running_heads():
    """One item catalogued as Lincoln carries a Staffordshire advertisement in
    its front matter. The body's running heads say Lincolnshire 230 times."""
    body = "A HISTORY OF LINCOLNSHIRE\nsome prose\n" * vch.RUNNING_HEAD_MIN
    assert vch.county_in_scan("STAFFORDSHIRE advertisement\n" + body) == "Lincolnshire"


def test_a_handful_of_running_heads_is_not_evidence():
    assert vch.county_in_scan("A HISTORY OF LINCOLNSHIRE\n" * 3) == ""
    assert vch.county_in_scan("a history of the manor of Elton") == ""


def test_the_term_is_computed_from_a_year_and_never_guessed():
    assert vch.verdict("1906", "", False, True)[0] == "public-domain"
    assert vch.verdict("", str(vch.PD_THROUGH_YEAR), False, True)[0] == "public-domain"
    assert vch.verdict("", str(vch.PD_THROUGH_YEAR + 1), False, True)[0] == "in-copyright"
    assert vch.verdict("", "", False, True)[0] == "unclear"


def test_the_printed_year_beats_the_catalogue_year():
    """Both directions. A catalogue that says 1906 does not make a 1938 volume
    readable, and a catalogue that says 1968 does not settle a reprint."""
    rights, why = vch.verdict("1906", "1938", False, True)
    assert rights == "in-copyright"
    assert "1938" in why
    rights, why = vch.verdict("1906", "1908", False, True)
    assert rights == "public-domain"
    assert "1908" in why and "1906" in why


MODERN_TITLE_PAGE = (
    "THE VICTORIA HISTORY OF THE COUNTY OF SOMERSET\nVOLUME EIGHT\n"
    "PUBLISHED FOR THE INSTITUTE OF HISTORICAL RESEARCH\n"
    "BY BOYDELL & BREWER 2004\n© University of London 2004\n"
    "All rights reserved.\nCONTENTS\n")
FACSIMILE_TITLE_PAGE = (
    "THE VICTORIA HISTORY OF THE COUNTIES OF ENGLAND\nNORTHAMPTONSHIRE\n"
    "PUBLISHED FOR\nTHE UNIVERSITY OF LONDON INSTITUTE OF HISTORICAL RESEARCH\n"
    "REPRINTED FROM THE ORIGINAL EDITION OF 1902\nBY\nDAWSONS OF PALL MALL\n"
    "FOLKESTONE & LONDON 1970\nIssued by Archibald Constable and Company 1902\n"
    "CONTENTS\n")


def test_who_published_it_dates_it():
    """The VCH has been published for the Institute of Historical Research
    only since 1933, so an IHR imprint is a volume of 1933 or later whatever
    the catalogue copied from the series statement."""
    facsimile, modern = vch.edition_marks(MODERN_TITLE_PAGE)
    assert (facsimile, modern) == (False, True)
    rights, why = vch.verdict("1906", "", False, True, facsimile, modern)
    assert rights == "in-copyright"
    assert "1933" in why


def test_a_facsimile_reprint_is_read_as_the_edition_it_reprints():
    """Dawsons photographed a public-domain volume page for page in 1970. A
    faithful facsimile adds no new authorship, and the original's own title
    page is reproduced inside it."""
    facsimile, modern = vch.edition_marks(FACSIMILE_TITLE_PAGE)
    assert facsimile and modern
    rights, why = vch.verdict("1902", vch.imprint_year(FACSIMILE_TITLE_PAGE)[0],
                              False, True, facsimile, modern)
    assert rights == "public-domain"
    assert "facsimile" in why


def test_a_facsimile_of_an_unreadable_edition_is_excluded():
    """Sussex volume 4 is a 1970s reprint of a 1953 book."""
    rights, why = vch.verdict("1905", "", False, True, True, True)
    assert rights == "unclear"
    assert "which edition it reprints" in why


def test_the_imprint_year_stops_at_the_table_of_contents():
    """Staffordshire volume 14 cites "Calendar of Chancery Warrants (H.M.S.O.
    1927)" in its bibliography and read 1927 as the imprint of a 1990 book."""
    page = ("cover and half title\n" * 30
            + "OXFORD UNIVERSITY PRESS 1990\nCONTENTS OF VOLUME FOURTEEN\n"
            + "filler line\n" * 40
            + "published for the Institute of Historical Research\n"
              "Calendar of Chancery Warrants (H.M.S.O. 1927)\n")
    assert vch.imprint_year(page)[0] == "1990"


def test_a_restricted_item_is_never_called_public_domain():
    rights, why = vch.verdict("1906", "", True, True)
    assert rights == "unclear"
    assert "access-restricted" in why


# ---------------------------------------------------------------------------
# Reading the page
# ---------------------------------------------------------------------------
# The shape of a real VCH religious-houses section, including the two faults
# that cost the most: the scanner drops the group headings for the friars, the
# colleges and the hospitals, and it breaks a name across a line.
PAGE = """\
THE RELIGIOUS HOUSES OF NOTTINGHAMSHIRE
HOUSE OF BENEDICTINE MONKS
1. THE PRIORY OF BLYTH The foundation charter of the priory states that
The priory of Blyth was founded for Benedictine monks in the year 1088 by
Roger de Builli, the first Norman lord of the honour of Tickhill.
RELIGIOUS HOUSES
HOUSE OF BENEDICTINE NUNS
2. THE PRIORY OF WALLING- WELLS
The house was surrendered in 1539.
HOUSE OF KNIGHTS HOSPITALLERS
3. THE PRECEPTORY OF OSSINGTON
The preceptory of Ossington belonged to the Hospitallers.
4. THE FRANCISCAN FRIARS OF
NOTTINGHAM
The Franciscan friars of Nottingham had a house here.
5. THE HOSPITAL OF ST. LEONARD, NEWARK
The hospital of St. Leonard at Newark was granted to the Cistercian abbey of
Rufford in 1220.
"""


def _index_for(text: str, leaves: int = 4) -> list:
    step = max(1, len(text) // leaves)
    return [(i * step, min((i + 1) * step, len(text))) for i in range(leaves)]


def _read(text: str = PAGE) -> dict:
    rows = parse_vch.houses(text, _index_for(text), "testvol",
                            "Nottinghamshire", "2")
    return {r["name"]: r for r in rows}


def test_every_numbered_house_is_read():
    got = _read()
    assert set(got) == {"Blyth", "Wallingwells", "Ossington", "Nottingham",
                        "St. Leonard, Newark"}


def test_a_name_broken_across_a_line_is_rejoined():
    assert "Wallingwells" in _read()


def test_a_name_that_wrapped_to_the_next_line_is_still_found():
    assert _read()["Nottingham"]["kind"] == "friary"


def test_the_kind_comes_from_the_printed_heading():
    got = _read()
    assert got["Blyth"]["kind"] == "priory"
    assert got["Ossington"]["kind"] == "preceptory"
    assert got["St. Leonard, Newark"]["kind"] == "hospital"


def test_the_order_comes_from_the_group_heading():
    got = _read()
    assert got["Blyth"]["order"] == "Benedictine"
    assert "group heading" in got["Blyth"]["order_basis"]
    assert got["Ossington"]["order"] == "Knights Hospitaller"


def test_a_group_heading_does_not_run_on_past_its_own_houses():
    """The Hospitallers' heading governs the preceptory and stops there. Left
    to run it made thirteen Nottinghamshire town hospitals Hospitaller."""
    got = _read()
    assert got["Nottingham"]["order"] == "Franciscan"      # from its own heading
    assert got["St. Leonard, Newark"]["order"] == ""       # from nothing at all


def test_an_order_named_in_a_neighbours_sentence_is_not_this_houses_order():
    """St. Leonard's was GRANTED to a Cistercian abbey. It was not Cistercian."""
    assert _read()["St. Leonard, Newark"]["order"] == ""


def test_the_order_can_be_read_from_the_opening_sentences():
    """Volumes whose group headings the scanner lost still say it in prose."""
    text = ("THE RELIGIOUS HOUSES OF LANCASHIRE\n"
            "8. THE PRIORY OF CONISHEAD\n"
            "The Augustinian priory of Conishead was originally founded as a\n"
            "hospital in the reign of Henry II.\n"
            "9. PRIORY OF CARTMEL\n"
            "10. THE PRIORY OF BURSCOUGH\n")
    rows = parse_vch.houses(text, _index_for(text), "t", "Lancashire", "2")
    assert rows[0]["order"] == "Augustinian"
    assert "opening sentences" in rows[0]["order_basis"]


def test_an_order_impossible_for_the_kind_is_refused():
    assert parse_vch.order_possible("Cistercian", "abbey")
    assert not parse_vch.order_possible("Cistercian", "friary")
    assert not parse_vch.order_possible("Dominican", "abbey")


def test_a_year_is_taken_only_where_the_page_prints_one():
    got = _read()
    assert got["Blyth"]["founded"] == "1088"
    assert "1088" in got["Blyth"]["founded_evidence"]
    assert got["Wallingwells"]["dissolved"] == "1539"
    # "in the reign of Henry II" is a date and is not a year.
    text = ("THE RELIGIOUS HOUSES OF KENT\n1. THE PRIORY OF LEEDS\n"
            "The priory of Leeds was founded in the reign of Henry II.\n"
            "2. THE PRIORY OF COMBWELL\n3. THE ABBEY OF BOXLEY\n")
    assert parse_vch.houses(text, _index_for(text), "t", "Kent", "2")[0]["founded"] == ""


def test_every_house_cites_the_scanned_page_it_was_read_from():
    for row in _read().values():
        assert row["page_url"].startswith("https://archive.org/details/testvol/page/n")
        assert row["leaf"].isdigit()


def test_leaf_lookup_is_the_page_the_offset_falls_on():
    index = [(0, 100), (100, 250), (250, 400)]
    assert parse_vch.leaf_of(index, 0) == 0
    assert parse_vch.leaf_of(index, 99) == 0
    assert parse_vch.leaf_of(index, 100) == 1
    assert parse_vch.leaf_of(index, 399) == 2


def test_the_reverse_shape_is_read_too():
    """Hertfordshire and the Yorkshire friaries are filed name first."""
    text = ("2. REDBOURN PRIORY\n3. HERTFORD PRIORY\n"
            "7. ST. MARY DE PRE PRIORY, ST. ALBANS\n"
            "8. THE GREY FRIARS, RICHMOND\n")
    got = {r["name"]: r for r in
           parse_vch.houses(text, _index_for(text), "t", "Hertfordshire", "4")}
    assert got["Redbourn"]["kind"] == "priory"
    assert got["St. Mary de Pre, St. Albans"]["place"] == "St. Albans"
    # "GREY FRIARS" is an order and a place, not a name and a place.
    assert got["Richmond"]["kind"] == "friary"
    assert got["Richmond"]["order"] == "Franciscan"


def test_the_mendicants_file_the_kind_past_the_of():
    text = ("13. THE HOUSE OF FRANCISCAN FRIARS, BEDFORD\n"
            "14. THE HOUSE OF DOMINICAN FRIARS, LANCASTER\n"
            "15. THE HOUSE OF AUSTIN FRIARS OF WARRINGTON\n")
    got = {r["name"]: r for r in
           parse_vch.houses(text, _index_for(text), "t", "Lancashire", "2")}
    assert got["Bedford"]["kind"] == "friary"
    assert got["Bedford"]["order"] == "Franciscan"
    assert got["Lancaster"]["order"] == "Dominican"
    assert got["Warrington"]["order"] == "Augustinian friars"


def test_a_lone_line_of_capitals_is_not_a_house():
    """The numbering is what makes a heading one of the series, and one
    numbered line in a quoted charter is not a series."""
    text = ("1. THE PRIORY OF SOMEWHERE quoted inside a charter\n"
            "and then the charter goes on for a while\n")
    assert parse_vch.houses(text, _index_for(text), "t", "Kent", "1") == []


def test_the_series_survives_a_dropped_heading():
    text = ("1. THE PRIORY OF ALPHA\n2. THE PRIORY OF BETA\n"
            "5. THE PRIORY OF DELTA\n")
    got = parse_vch.houses(text, _index_for(text), "t", "Kent", "2")
    assert [r["name"] for r in got] == ["Alpha", "Beta", "Delta"]


def test_the_scanner_reading_eleven_as_two_does_not_break_the_series():
    """Nottinghamshire's eleventh house is printed 11, read "ii", and read as
    2 it would split the series and lose Welbeck abbey."""
    assert parse_vch.number_after("ii", None) == 2
    assert parse_vch.number_after("ii", 10) == 11
    assert parse_vch.number_after("iii", 2) == 3      # roman where roman fits
    assert parse_vch.number_after("iii", 110) == 111
    text = ("9. THE PRIORY OF ALPHA\n10. THE PRIORY OF BETA\n"
            "ii. THE ABBEY OF WELBECK\n12. THE PRIORY OF DELTA\n")
    got = parse_vch.houses(text, _index_for(text), "t", "Nottinghamshire", "2")
    assert "Welbeck" in [r["name"] for r in got]


def test_one_printed_section_can_cover_several_numbered_houses():
    """Yorkshire gives one section to houses 179 to 194 and Norfolk one to 97
    to 102. Sixty four numbered houses are printed inside thirteen such
    sections, and read as gaps they looked like sixty four losses."""
    assert parse_vch._range_end("107-114") == 114
    assert parse_vch._range_end("156-8") == 158       # abbreviated against 156
    assert parse_vch._range_end("179-94") == 194
    assert parse_vch._range_end("107, 108") == 108
    assert parse_vch._range_end("42") is None
    text = ("1. THE HOSPITAL OF ALPHA\n2. THE HOSPITAL OF BETA\n"
            "3-6. THE HOSPITALS OF GAMMA\n7. THE HOSPITAL OF DELTA\n")
    got = parse_vch.houses(text, _index_for(text), "t", "Yorkshire", "3")
    assert [r["name"] for r in got] == ["Alpha", "Beta", "Gamma", "Delta"]
    assert got[2]["vch_number"] == "3-6"
    assert "one section to houses 3-6" in got[2]["note"]


def test_a_number_the_scanner_read_as_letters_needs_the_series_to_agree():
    """Yorkshire prints 50, 70 and 90 and the scan says "so.", "7o." and
    "go.". A rule that let letters stand for the figures they resemble would
    read "ST." as 51 and turn every dedication into a house."""
    assert parse_vch.number_after("so", 49) == 50
    assert parse_vch.number_after("7o", 69) == 70
    assert parse_vch.number_after("go", 89) == 90
    # Nothing supports the reading, so it is refused.
    assert parse_vch.number_after("so", None) is None
    assert parse_vch.number_after("so", 20) is None
    assert parse_vch.read_heading("ST. THE PRIORY OF SOMEWHERE") is None


def test_a_footnote_mark_does_not_lose_the_house():
    """The reverse shape is anchored at the end of the line, so the
    superscript reference after "62. EGGLESTONE ABBEY" cost the abbey."""
    assert parse_vch.read_heading("62. EGGLESTONE ABBEY +")[3] == "Egglestone"
    assert parse_vch.read_heading("97. THE BLACK FRIARS, YARM?")[3] == "Yarm"
    assert parse_vch.read_heading("9. THE PRIORY 1 OF ST. MARY, NEASHAM")[3] == \
        "St. Mary, Neasham"


def test_a_page_number_run_into_the_series_number_is_not_the_series_number():
    """"23 7. THE ABBEY OF WYMONDHAM" is house 7 on page 23, not house 237."""
    assert parse_vch.number_after("23 7", 6) == 7
    assert parse_vch.number_after("1 6", 15) == 16      # and this one is 16


def test_the_columns_read_out_of_order_do_not_break_the_series():
    """The scan hands Yorkshire over as 76, 78, 77, 79 and Lincolnshire as 89,
    91, 90, 92. A number just behind where the run has got to is one of its
    own and does not move the run backwards."""
    text = ("76. THE PRECEPTORY OF ALPHA\n78. THE PRECEPTORY OF GAMMA\n"
            "77. THE PRECEPTORY OF BETA\n79. THE PRECEPTORY OF DELTA\n")
    got = parse_vch.houses(text, _index_for(text), "t", "Yorkshire", "3")
    assert {r["name"] for r in got} == {"Alpha", "Beta", "Gamma", "Delta"}


def test_one_printed_number_is_one_house():
    """The Suffolk scan hands over leaves 192 to 195 twice, so Wingfield,
    Blakenham and the two Creetings each arrived as two rows of one house."""
    text = ("70. THE COLLEGE OF WINGFIELD\n71. THE PRIORY OF BLAKENHAM\n"
            "72. THE PRIORY OF CREETING\n"
            "70. THE COLLEGE OF WINGFIELD\n71. THE PRIORY OF BLAKENHAM\n"
            "72. THE PRIORY OF CREETING\n")
    got = parse_vch.houses(text, _index_for(text), "t", "Suffolk", "2")
    assert [r["name"] for r in got] == ["Wingfield", "Blakenham", "Creeting"]


def test_a_heading_with_no_kind_word_is_placed_by_the_numbering_alone():
    """Yorkshire prints "30. ELLERTON IN SWALEDALE" and "55. HOOD" with no
    kind word at all, so nothing but the number says they are headings. They
    are taken only between two headings the series already accepted, and they
    carry no order, because the page named neither kind nor order."""
    text = ("1. THE PRIORY OF ALPHA\n2. THE PRIORY OF BETA\n"
            "3. ELLERTON IN SWALEDALE\nprose about Ellerton follows here\n"
            "4. THE PRIORY OF DELTA\n5. THE PRIORY OF EPSILON\n")
    got = {r["name"]: r for r in
           parse_vch.houses(text, _index_for(text), "t", "Yorkshire", "3")}
    assert "Ellerton in Swaledale" in got
    assert got["Ellerton in Swaledale"]["kind"] == ""
    assert got["Ellerton in Swaledale"]["order"] == ""
    assert "no kind word" in got["Ellerton in Swaledale"]["note"]


def test_a_line_of_capitals_in_a_gap_is_not_a_house_by_itself():
    """The seals are set in Latin capitals and stand between the houses."""
    text = ("1. THE PRIORY OF ALPHA\n2. THE PRIORY OF BETA\n"
            "SIGILLVM SANCTE MARIE DE NEVBVRGO\nPRIORS OF BETA\n"
            "5. THE PRIORY OF DELTA\n6. THE PRIORY OF EPSILON\n")
    got = [r["name"] for r in
           parse_vch.houses(text, _index_for(text), "t", "Yorkshire", "3")]
    assert got == ["Alpha", "Beta", "Delta", "Epsilon"]


def test_an_order_is_not_a_place():
    """Oxford's six friaries are printed "24. THE HOUSE OF BLACK FRIARS" and
    nothing else: the heading names the order and never the town, and Black
    Friars is not somewhere the join may go looking."""
    text = ("24. THE HOUSE OF BLACK FRIARS\n25. THE HOUSE OF GREY FRIARS\n"
            "26. THE HOUSE OF WHITE FRIARS\n")
    got = parse_vch.houses(text, _index_for(text), "t", "Oxfordshire", "2")
    assert [r["name"] for r in got] == ["Black Friars", "Grey Friars",
                                        "White Friars"]
    assert [r["place"] for r in got] == ["", "", ""]
    assert [r["order"] for r in got] == ["Dominican", "Franciscan", "Carmelite"]


def test_a_counting_word_is_not_the_houses_name():
    """"107-114. LESSER HOSPITALS, BEVERLEY" is eight hospitals at Beverley,
    not a hospital called Lesser; "THE MAISON DIEU, NORTHALLERTON" is the kind
    said twice and then the town."""
    assert parse_vch.read_heading("107-114. LESSER HOSPITALS, BEVERLEY")[3] == \
        "Beverley"
    number, kind, _, name = parse_vch.read_heading(
        "144. THE MAISON DIEU, NORTH- ALLERTON")
    assert (number, kind, name) == ("144", "hospital", "Northallerton")


def test_capitals_are_a_heading_style_and_not_a_spelling():
    assert parse_vch.clean_heading_name("ST. MARY MAGDALEN, SOUTHWELL") == \
        "St. Mary Magdalen, Southwell"
    assert parse_vch.clean_heading_name("THE HOLY SEPULCHRE, NOTTINGHAM") == \
        "The Holy Sepulchre, Nottingham"


def test_the_place_is_the_town_after_the_dedication():
    assert parse_vch.place_of("St. Leonard, Newark") == "Newark"
    assert parse_vch.place_of("Rufford") == "Rufford"


def test_the_mother_house_is_not_where_the_cell_stood():
    """"St. Martin, Richmond, cell of St. Mary's abbey, York" is at RICHMOND,
    and reading the last thing after a comma put it at York."""
    assert parse_vch.place_of(
        "St. Martin, Richmond, Cell of St. Mary's Abbey, York") == "Richmond"
    assert parse_vch.place_of("Goathland, Quasi-Cell of Whitby") == "Goathland"
    assert parse_vch.place_of(
        "All Saints, Fishergate, York, Cell To Whitby Abbey") == "York"


def test_a_foundation_charter_is_a_document_and_not_a_date():
    """"The foundation charter, for James de Ispannya was dean in 1298" made
    St. Clement's chapel at Pontefract a foundation of 1298, three centuries
    after Ilbert de Lacy built it."""
    assert parse_vch.year_in(
        parse_vch.FOUNDED_RE,
        "The foundation charter, for James de Ispannya was dean in 1298")[0] == ""
    assert parse_vch.year_in(
        parse_vch.FOUNDED_RE,
        "The priory was founded in the year 1088 by Roger")[0] == "1088"


def test_the_year_must_be_in_the_founding_clause_and_not_the_next_one():
    """A comma and a conjunction start a statement about somebody else, and
    the year in it is somebody else's. A conjunction with no comma in front of
    it is not a clause break, or "founded and endowed in 1139" would go too."""
    kept = [
        "founded for Benedictine monks in the year 1088 by Roger de Builli",
        "founded and presented by Baldwin Fitz Gilbert to Thorney Abbey in 1139",
        "established in Appleby by the Lords Vesey, Percy and Clifford in 1281",
        "founded for the reception of lepers before 1229",
    ]
    refused = [
        "founded by Richard, archbishop of Canterbury, at Ramestede,"
        " and was in existence about 1200",
        "founded for four decayed weavers by Sir William Nottingham,"
        " who died in 1427",
        "The foundation of the hospital is unknown, but it was in existence"
        " in 1312",
    ]
    for text in kept:
        assert parse_vch.year_in(parse_vch.FOUNDED_RE, text)[0], text
    for text in refused:
        assert parse_vch.year_in(parse_vch.FOUNDED_RE, text)[0] == "", text


def test_a_letter_dropped_out_of_case_does_not_cut_the_name_short():
    """Sussex's hospital is printed LODDESDOWN and read "LODDiS-". Demanding
    every letter be a capital cut the name off at "Lodd"."""
    assert parse_vch.clean_heading_name("'LODDiS- DOWN,' CHICHESTER") == \
        "Loddisdown, Chichester"
    # And the first word of the prose is still the first word of the prose.
    assert parse_vch.clean_heading_name("BLYTH The foundation charter") == "Blyth"
    assert parse_vch.clean_heading_name("PHELELEY In 1129 Robert") == "Pheleley"


# ---------------------------------------------------------------------------
# Joining
# ---------------------------------------------------------------------------
def test_a_county_conflict_is_not_a_match():
    """There is a St. Leonard's hospital in a dozen shires."""
    assert vch_link.tier(True, False, True, True, True) is None


def test_the_tiers_climb_with_the_evidence():
    assert vch_link.tier(True, True, False, True, True) == "confirmed"
    assert vch_link.tier(True, True, False, False, False) == "probable"
    assert vch_link.tier(True, False, False, True, True) == "probable"
    assert vch_link.tier(True, False, False, True, False) == "possible"
    assert vch_link.tier(True, False, False, False, False) is None


def test_a_bare_name_match_is_refused():
    """The corpus names a friary after its town, so 'Nottingham' alone would
    tie three convents to one row."""
    assert vch_link.tier(True, False, False, False, False) is None


def _corpus(**over):
    row = {"key": "rufford", "name": "Rufford", "index_name": "", "kind": "abbey",
           "county": "Nottinghamshire", "place": "Rufford", "order": "",
           "mentions": "40"}
    row.update(over)
    return row


def _printed(**over):
    row = {"key": "v-rufford", "name": "Rufford", "place": "Rufford",
           "county": "Nottinghamshire", "kind": "abbey", "order": "Cistercian",
           "founded": "1146", "dissolved": "1536", "vch_volume": "2",
           "leaf": "140", "page_url": "https://archive.org/details/v/page/n140"}
    row.update(over)
    return row


def test_an_agreeing_match_proposes_the_printed_order():
    rows = vch_link.link([_corpus()], [_printed()])
    assert len(rows) == 1
    assert rows[0]["confidence"] == "confirmed"
    assert rows[0]["proposed_order"] == "Cistercian"
    assert rows[0]["vch_page_url"].endswith("/page/n140")


def test_rival_readings_propose_no_order_at_all():
    """Three convents in one town, three orders, one corpus row: never crown
    one."""
    corpus = [_corpus(key="nottingham", name="Nottingham", kind="friary",
                      place="Nottingham")]
    printed = [_printed(key="a", name="Nottingham", kind="friary",
                        order="Franciscan"),
               _printed(key="b", name="Nottingham", kind="friary",
                        order="Carmelite")]
    rows = vch_link.link(corpus, printed)
    assert rows[0]["proposed_order"] == ""
    assert rows[0]["rivals"] == "2"
    assert "read 2 orders" in rows[0]["note"]


def test_agreeing_rivals_still_propose_the_order_they_agree_on():
    corpus = [_corpus(key="york", name="York", kind="hospital", place="York")]
    printed = [_printed(key="a", name="York", kind="hospital", order="Benedictine"),
               _printed(key="b", name="York", kind="hospital", order="Benedictine")]
    rows = vch_link.link(corpus, printed)
    assert rows[0]["proposed_order"] == "Benedictine"
    assert "all of them read the same order" in rows[0]["note"]


def test_a_possible_match_never_proposes_an_order():
    corpus = [_corpus(county="", place="")]
    rows = vch_link.link(corpus, [_printed(place="Elsewhere")])
    assert rows[0]["confidence"] == "possible"
    assert rows[0]["proposed_order"] == ""


def test_the_calendars_spelling_reaches_the_printed_one_through_the_place():
    """The rolls write Scardeburgh where the VCH writes Scarborough, and the
    corpus already resolved the place."""
    corpus = [_corpus(key="scardeburgh", name="Scardeburgh", kind="friary",
                      county="Yorkshire", place="Scarborough")]
    printed = [_printed(key="v", name="Scarborough", place="Scarborough",
                        county="Yorkshire", kind="friary", order="Dominican")]
    rows = vch_link.link(corpus, printed)
    assert rows[0]["proposed_order"] == "Dominican"


# ---------------------------------------------------------------------------
def test_nothing_here_reads_reference_edition_online():
    """The rule recorded in data/aalt/external_sources.csv holds: this
    branch reads the printed volumes, not a third-party transcription of
    them, and no module added here may reach for that host. Naming the site in
    a comment is how the reasoning gets recorded; a URL would be a fetch."""
    from etl.urls import is_ref_url
    for name in ("vch.py", "parse_vch.py", "vch_link.py"):
        source = (REPO / "etl" / "aalt" / name).read_text(encoding="utf-8")
        bad = [ln for ln in source.splitlines() if is_ref_url(ln)]
        assert not bad, f"{name} builds a reference-edition URL: {bad}"
