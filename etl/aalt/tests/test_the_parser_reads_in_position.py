"""`_parse_pages(..., by_position=True)`: the parser reading a page's lines in
the order they are printed, opt-in, so that an act takes the date printed
beside it rather than the last one Tesseract read.

Measured on the 138 cached volumes when it moved here from
`scripts/the_act_sits_under_its_year.py` (2026-10-04): the default reading
gave the same 396,775 entries byte for byte, and the opt-in the script's
401,545 (docs/review/2026-10-04-the-parser-reads-in-position.md)."""
import pytest

from etl.aalt import ocr_tesseract
from etl.aalt.parse_djvu import _in_printed_order, _parse_pages, is_index_page

HEAD = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop"
        "\twidth\theight\tconf\ttext")


def tsv(lines: list[tuple]) -> str:
    """lines: (block, x, y, text[, a top for the first word]) -> a Tesseract
    TSV, one line per tuple, its words 60 px apart and 30 px high, numbered
    in the order given."""
    rows, seen = [HEAD], {}
    for block, x, y, text, *first_top in lines:
        seen[block] = seen.get(block, 0) + 1
        for i, word in enumerate(text.split()):
            top = first_top[0] if first_top and i == 0 else y
            rows.append(f"5\t1\t{block}\t1\t{seen[block]}\t{i + 1}\t{x + 60 * i}"
                        f"\t{top}\t50\t30\t95\t{word}")
    return "\n".join(rows) + "\n"


# Leaf 86 of CPR 1340-43, in the shape that made this necessary: the margin
# is block 1 and Tesseract read it first, so every year and date comes before
# any act. Printed: 1340. / Dec. 22 act / 1341. / Jan. 3 act / Dec. 20 act.
LEAF_86 = tsv([
    (1, 10, 100, "1340."), (1, 10, 140, "Dec. 22."), (1, 10, 440, "1341."),
    (1, 10, 480, "Jan. 3."), (1, 10, 740, "Dec. 20."),
    (2, 500, 140, "Grant to William de Kelleseye of the custody"),
    (2, 500, 180, "of the hospital of Saint Leonard, York."),
    (2, 500, 480, "Pardon to Robert Aldeby of the king's suit"),
    (2, 500, 740, "Protection with clause volumus for Hugh Despenser"),
])


def parse(text: str, by_position: bool) -> list[dict]:
    page = ocr_tesseract.tsv_to_page(text, tops=by_position)
    return _parse_pages([(page, None, 0)], "vol", "edw3", split=True,
                        by_position=by_position)


def days(records: list[dict]) -> list[tuple]:
    return [(r["raw_date_text"], r["entry_text"][:12]) for r in records]


def test_the_default_word_shape_is_unchanged_and_tops_add_two():
    plain = ocr_tesseract.tsv_to_page(LEAF_86)
    assert plain[0] == [(10, "1340.", 95.0)]
    topped = ocr_tesseract.tsv_to_page(LEAF_86, tops=True)
    assert topped[0] == [(10, "1340.", 95.0, 100, 30)]
    assert [[w[:3] for w in line] for line in topped] == plain


def test_cached_pages_carries_tops_only_when_asked(tmp_path):
    (tmp_path / "vol_leaf0.tsv").write_text(LEAF_86)
    assert len(ocr_tesseract.cached_pages("vol", str(tmp_path))[0][0][0][0]) == 3
    assert len(ocr_tesseract.cached_pages("vol", str(tmp_path),
                                          tops=True)[0][0][0][0]) == 5


def test_tesseracts_order_gives_every_act_the_last_date_read():
    """Why the opt-in exists, and why it is not the default's to change:
    ingest and every repair's page witness read this way."""
    assert {r["raw_date_text"] for r in parse(LEAF_86, False)} == {"Dec. 20"}


def test_read_in_position_each_act_takes_the_date_printed_beside_it():
    assert days(parse(LEAF_86, True)) == [
        ("Dec. 22", "Grant to Wil"), ("Jan. 3", "Pardon to Ro"),
        ("Dec. 20", "Protection w")]


def test_a_date_sorts_ahead_of_an_act_printed_a_little_above_it():
    """Leaf 87 of CPR 1388-92: `Grant to Thomas Sparkeford` at 1062 and its
    `July 8.` at 1071. A margin-only line stands half a line earlier."""
    page = ocr_tesseract.tsv_to_page(tsv([
        (1, 10, 1071, "July 8."), (1, 10, 1371, "July 6."),
        (2, 500, 1062, "Grant to Thomas Sparkeford of the prebend"),
        (2, 500, 1362, "Ratification of the estate of William Bragan"),
    ]), tops=True)
    ordered = _in_printed_order(page, 400)
    assert [line[0][1] for line in ordered] == ["July", "Grant", "July",
                                                "Ratification"]


def test_a_line_stands_at_the_median_top_of_its_words():
    """Leaf 501 of CPR 1307-13: one box (`Protection,`) 51 px above its line
    must not lift the act above its own date."""
    page = ocr_tesseract.tsv_to_page(tsv([
        (1, 10, 1000, "Aug. 9."), (1, 10, 600, "Aug. 2."),
        (2, 500, 1000, "Protection, for one year, for Hugh", 949),
        (2, 500, 600, "Licence for the abbot of Selby to"),
    ]), tops=True)
    ordered = _in_printed_order(page, 400)
    assert [line[0][1] for line in ordered] == ["Aug.", "Licence", "Aug.",
                                                "Protection,"]


def test_a_page_without_tops_is_refused_not_read_in_tesseracts_order():
    with pytest.raises(ValueError, match="tops=True"):
        _parse_pages([(ocr_tesseract.tsv_to_page(LEAF_86), None, 0)], "vol",
                     "edw3", split=True, by_position=True)


def test_an_empty_page_reads_as_empty():
    assert _in_printed_order([], 400) == []


INDEX = [(1, 100, 200 + 40 * i, f"Abbot, John, {300 + i}, {400 + i}")
         for i in range(14)] + [(2, 100, 100, "INDEX.")]


def test_an_index_page_is_known_by_the_head_printed_at_its_top():
    """`is_index_page` reads a page's first two lines. Here Tesseract read
    the `INDEX.` head last; printed, it is first."""
    page = ocr_tesseract.tsv_to_page(tsv(INDEX), tops=True)
    assert not is_index_page(page)
    assert is_index_page(_in_printed_order(page, 400))


def test_the_split_is_found_again_on_the_pages_as_printed(monkeypatch):
    """Which leaves count as index decides the fallback split of every
    sparse page (`_page_thresholds`), so read in position the split is found
    a second time, on the pages as printed. Measured over the 138 cached
    volumes, splitting by the first split instead changes 25 volumes (571
    entries come out only one way and 582 only the other). The default
    reading finds it once."""
    from etl.aalt import parse_djvu
    seen, real = [], parse_djvu._page_thresholds

    def spy(pages):
        seen.append([is_index_page(p) for p in pages])
        return real(pages)

    monkeypatch.setattr(parse_djvu, "_page_thresholds", spy)
    page = ocr_tesseract.tsv_to_page(tsv(INDEX), tops=True)
    parse_djvu._parse_pages([(page, None, 0)], "vol", "edw3", split=True,
                            by_position=True)
    assert seen == [[False], [True]]
    seen.clear()
    parse_djvu._parse_pages([(ocr_tesseract.tsv_to_page(tsv(INDEX)), None, 0)],
                            "vol", "edw3", split=True)
    assert seen == [[False]]


def page_of(lines: list[list[tuple]]) -> list:
    """lines: each a list of (x, top, height, text) words -> a TSV read
    back with tops, one Tesseract line per list, in the order given."""
    rows = [HEAD]
    for n, words in enumerate(lines):
        for i, (x, top, height, text) in enumerate(words):
            rows.append(f"5\t1\t{n + 1}\t1\t1\t{i + 1}\t{x}\t{top}\t50"
                        f"\t{height}\t95\t{text}")
    return ocr_tesseract.tsv_to_page("\n".join(rows) + "\n", tops=True)


def firsts(lines: list) -> list[str]:
    return [line[0][1] for line in lines]


def test_half_a_line_is_half_the_pages_median_word_height():
    """Leaf 87's words are 63 to 93 px high. With a median of 80, a date
    printed 30 px below an act's first line is read before it, and one 60
    px below is not: half a line is 40, neither 15 nor 80."""
    act = [(500, 1000, 63, "Grant"), (560, 1000, 80, "to"),
           (620, 1000, 93, "Thomas")]
    assert firsts(_in_printed_order(
        page_of([act, [(10, 1030, 80, "July"), (70, 1030, 80, "8.")]]),
        400)) == ["July", "Grant"]
    assert firsts(_in_printed_order(
        page_of([act, [(10, 1060, 80, "July"), (70, 1060, 80, "8.")]]),
        400)) == ["Grant", "July"]


def test_a_line_holding_margin_and_body_words_is_level():
    """Only a line of margin words ONLY stands half a line early: a date
    and words Tesseract put on one line are level with each other."""
    lines = page_of([[(500, 490, 30, "Westminster.")],
                     [(10, 500, 30, "June"), (70, 500, 30, "16."),
                      (500, 500, 30, "John"), (560, 500, 30, "Slake")]])
    assert firsts(_in_printed_order(lines, 400)) == ["Westminster.", "June"]


def test_a_word_exactly_at_the_split_is_body_as_the_parser_splits():
    lines = page_of([[(500, 490, 30, "Westminster.")],
                     [(400, 500, 30, "Pardon")]])
    assert firsts(_in_printed_order(lines, 400)) == ["Westminster.",
                                                    "Pardon"]


def test_lines_standing_level_keep_tesseracts_order():
    lines = page_of([[(500, 500, 30, "Licence")], [(900, 500, 30, "for")],
                     [(1300, 500, 30, "the")]])
    assert firsts(_in_printed_order(lines, 400)) == ["Licence", "for", "the"]


def test_one_bad_box_at_the_end_of_a_line_does_not_move_it():
    """The line stands at the median top of its words, not their mean, its
    least or its last: leaf 501's box was 51 px out."""
    lines = page_of([[(500, 1000, 30, "Protection,"), (560, 1000, 30, "for"),
                      (620, 1000, 30, "one"), (680, 949, 30, "year,")],
                     [(10, 1010, 30, "Aug."), (70, 1010, 30, "9.")]])
    assert firsts(_in_printed_order(lines, 400)) == ["Aug.", "Protection,"]


def test_lines_are_ordered_by_the_pages_own_split():
    """A dense page finds its own gutter, here x 293, not the fallback 400:
    every act's first line sits 10 px above its date, as on leaf 87, and
    each act takes its own date only if its body words, at x 330 and 390,
    are read as body when the lines are ordered."""
    lines = []
    for k in range(6):
        lines += [(1, 100, 200 * k + 110, f"July {k + 1}."),
                  (2, 330, 200 * k + 100, "Grant to"),
                  (2, 330, 200 * k + 140, f"Name{k} Sparkeford")]
    got = parse(tsv(lines), True)
    assert [(r["raw_date_text"], r["entry_text"][-16:]) for r in got] == [
        (f"July {k + 1}", f"Name{k} Sparkeford") for k in range(6)]


def test_an_empty_line_or_a_word_without_x_is_refused():
    with pytest.raises(ValueError, match="tops=True"):
        _in_printed_order([[(500, "Grant", 95.0, 1000, 30)], []], 400)
    with pytest.raises(ValueError, match="tops=True"):
        _in_printed_order([[(None, "Grant", 95.0, 1000, 30)]], 400)
