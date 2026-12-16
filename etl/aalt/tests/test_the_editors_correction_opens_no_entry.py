"""The editors' `[rectius ...]` in a calendar's margin opens no entry and
names no place (`parse_djvu.without_correction`).

Leaf 327 of CPR 1232-47 prints `July 5.` / `[rectius` / `June 5.]` /
`Pons.` beside the protection for William Ernaldi de Tantalun
(`patent-ia_patentrollsreig01lytegoog-03254`). Read in printed order the
bracket's `June 5.]` was a margin date of its own: it opened an entry with
no words, dropped at flush, which took `Pons.` with it, and the act kept
`[rectius` for its place, so the place pass left it `PLACE_UNLINKED`
(2026-11-23). Where the bracket holds no date it went into the place ahead
of the name: `Dec. 8.` / `[rectius 18.)` / `Breamore.` is stored
`rectius Breamore` (leaf 144), `Jan. 13.` / `[rectius June]` / `Brill.`
`rectius Brill` (CPR 1272-81 leaf 225)."""
from etl.aalt import ocr_tesseract
from etl.aalt.parse_djvu import _parse_pages, without_correction

HEAD = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop"
        "\twidth\theight\tconf\ttext")


def tsv(lines: list[tuple]) -> str:
    """lines: (block, x, y, text) -> a Tesseract TSV, one line per tuple,
    its words 60 px apart and 30 px high, numbered in the order given."""
    rows, seen = [HEAD], {}
    for block, x, y, text in lines:
        seen[block] = seen.get(block, 0) + 1
        for i, word in enumerate(text.split()):
            rows.append(f"5\t1\t{block}\t1\t{seen[block]}\t{i + 1}\t{x + 60 * i}"
                        f"\t{y}\t50\t30\t95\t{word}")
    return "\n".join(rows) + "\n"


def parse(text: str, by_position: bool, corrections: bool = True) -> list[dict]:
    page = ocr_tesseract.tsv_to_page(text, tops=by_position)
    return _parse_pages([(page, None, 0)], "vol", "hen3", split=True,
                        by_position=by_position, corrections=corrections)


def read(records: list[dict]) -> list[tuple]:
    return [(r["raw_date_text"], r["raw_location_text"], r["entry_text"][:12])
            for r in records]


# Leaf 327 in its shape: the margin is block 1, each act's body its own
# lines, so read in position a line holding only body words stands between
# the margin's `[rectius` and its `June 5.]`.
LEAF_327 = tsv([
    (1, 10, 100, "1242."), (1, 10, 140, "July 5."), (1, 10, 180, "[rectius"),
    (1, 10, 220, "June 5.]"), (1, 10, 260, "Pons."),
    (1, 10, 340, "June 6."), (1, 10, 380, "Pons."),
    (2, 500, 140, "Protection for William Ernaldi de Tantalun so long"),
    (2, 500, 180, "as he be willing to serve the king."),
    (2, 500, 340, "The like, until Christmas, for Sibyl, lady of Surgeres."),
])


def test_read_in_position_the_act_takes_the_place_under_the_bracket():
    assert read(parse(LEAF_327, True)) == [
        ("July 5", "Pons", "Protection f"), ("June 6", "Pons", "The like, un")]


def test_the_act_keeps_the_date_printed_outside_the_bracket():
    """The roll's day, which the editors correct: the date is a judgement
    the rule does not make (`raw_date_text` as read)."""
    first = parse(LEAF_327, True)[0]
    assert first["raw_date_text"] == "July 5"
    assert first["entry_date"] == "1242-07-05"


def test_tesseracts_order_reads_the_page_as_it_did():
    """The margin read ahead of the body: every act takes the last date and
    place read, the bracket or not."""
    assert read(parse(LEAF_327, False)) == [
        ("June 6", "Pons", "Protection f"), ("June 6", "Pons", "The like, un")]


# Leaf 144: the bracket holds a day and no month, on its own line.
LEAF_144 = tsv([
    (1, 10, 140, "Dec. 8."), (1, 10, 180, "[rectius 18.)"),
    (1, 10, 220, "Breamore."),
    (2, 500, 140, "Safe-conduct for A. king of Scots and Joan his wife,"),
    (2, 500, 180, "and those of their company coming to the king."),
])

# CPR 1272-81 leaf 225: the bracket corrects the month.
LEAF_225 = tsv([
    (1, 10, 140, "Jan. 13."), (1, 10, 180, "[rectius June]"),
    (1, 10, 220, "Brill."),
    (2, 500, 140, "Simple protection for Robert Luterel, going there on"),
    (2, 500, 180, "the king's service."),
])


def test_a_bracket_holding_no_date_names_no_place():
    for page, want in ((LEAF_144, ("Dec. 8", "Breamore")),
                       (LEAF_225, ("Jan. 13", "Brill"))):
        for by_position in (False, True):
            got = parse(page, by_position)
            assert [(r["raw_date_text"], r["raw_location_text"])
                    for r in got] == [want], (want, by_position)


def test_a_bracket_not_closed_on_the_next_margin_line_is_read_as_before():
    """Every bracket cached closes on the margin line after the one that
    opens it; one that does not is no correction this rule has measured,
    and its next line's date opens an entry as it always did."""
    page = tsv([
        (1, 10, 140, "July 5."), (1, 10, 180, "[rectius"),
        (1, 10, 220, "June 5."), (1, 10, 260, "Pons."),
        (2, 500, 140, "Protection for William Ernaldi de Tantalun so long"),
        (2, 500, 220, "Grant to Peter de Bedinton of a benefice of value."),
    ])
    assert [(r["raw_date_text"], r["raw_location_text"])
            for r in parse(page, True)] == [("July 5", None), ("June 5", "Pons")]


def test_without_correction():
    assert without_correction("[rectius June 5.]", False) == ("", False)
    assert without_correction("[rectius", False) == ("", True)
    assert without_correction("June 5.]", True) == ("", False)
    assert without_correction("July] 28.", True) == ("28.", False)
    assert without_correction("June 5.", True) == ("June 5.", False)
    assert without_correction("Langtoft. [rectius", False) == ("Langtoft.", True)
    assert without_correction("Dec. 8. [rectius 18.) Breamore.", False) == (
        "Dec. 8. Breamore.", False)
    assert without_correction("(rectius) Ralph", False) == ("Ralph", False)
    assert without_correction("Westminster.", False) == ("Westminster.", False)
    assert without_correction("", True) == ("", False)


def test_the_default_reading_is_the_stored_corpuss():
    """Opt-in: without it the parser reads the bracket as it always did, so
    ingest, every page witness and the gates built on them read as before."""
    assert read(parse(LEAF_327, True, corrections=False))[0][:2] == (
        "July 5", "rectius")
    assert [(r["raw_date_text"], r["raw_location_text"])
            for r in parse(LEAF_144, False, corrections=False)] == [
        ("Dec. 8", "rectius Breamore")]


# Leaves 330 and 332 of CPR 1232-47 (one page scanned twice): the acts after
# the bracketed grant print no date of their own.
LEAF_330 = tsv([
    (1, 10, 140, "June 2."), (1, 10, 180, "[rectius |"),
    (1, 10, 220, "July 2.]"), (1, 10, 260, "Saintes."),
    (1, 10, 400, "July 8."),
    (2, 500, 140, "Grant to Guy de Rocheford and his heirs of 800 marks"),
    (2, 500, 180, "a year at the exchequer of Easter."),
    (2, 500, 220, "The like to Geoffrey de Rancon of 300 marks a year."),
    (2, 500, 400, "Protection for Bertram de Cardillac going on pilgrimage."),
])


def test_the_acts_after_a_bracketed_act_take_the_rolls_date_here():
    """Why no pass may take a date from this reading: main's opened an
    entry at the bracket's date, which gave the acts below it the editors'
    corrected day (the stored corpus holds them at 2 July 1242); this one
    gives them the roll's. The place is the one printed under the bracket
    either way, and the place pass asks the date only to refuse."""
    assert read(parse(LEAF_330, True)) == [
        ("June 2", "Saintes", "Grant to Guy"), ("June 2", "Saintes", "The like to "),
        ("July 8", None, "Protection f")]
    assert read(parse(LEAF_330, True, corrections=False)) == [
        ("June 2", "rectius", "Grant to Guy"), ("July 2", "Saintes", "The like to "),
        ("July 8", None, "Protection f")]


def test_a_bracket_left_open_at_a_page_s_foot_does_not_reach_the_next():
    """The editors' supplied date (`[Dec. 3.]`) on the next page's first
    margin line is a date, not the close of the bracket above."""
    foot = tsv([
        (1, 10, 140, "Dec. 1."), (1, 10, 180, "[rectius"),
        (2, 500, 140, "Grant to Peter de Bedinton of a benefice in York."),
    ])
    head = tsv([
        (1, 10, 140, "[Dec. 3.]"),
        (2, 500, 140, "Protection for Bartholomew de Podio without term."),
    ])
    pages = [(ocr_tesseract.tsv_to_page(t, tops=True), None, i)
             for i, t in enumerate((foot, head))]
    got = _parse_pages(pages, "vol", "hen3", split=True, by_position=True,
                       corrections=True)
    assert [(r["raw_date_text"], r["entry_text"][:12]) for r in got] == [
        ("Dec. 1", "Grant to Pet"), ("Dec. 3", "Protection f")]


def test_the_bracket_is_found_in_either_case():
    assert without_correction("[Rectius June 5.]", False) == ("", False)
    assert without_correction("(RECTIUS 18.)", False) == ("", False)
