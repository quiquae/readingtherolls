"""`_parse_pages(..., keep_margin=True)`: a split found off the words' boxes,
that cannot take the margin for the body and cuts no line of it.

Leaf 135 of CPR 1330-34 starts more lines in its margin (13 at x 611, the
dates) than at its body's edge (12 at x 986), so `_gutter` took the margin
for the body, split the page at 623, and the page read no date: its acts
carry the foot of leaf 134 (the grant to Isabella la Converse, printed
beside `April 13. / Pont Ste. / Maxence.`). The first opt-in (`06c96d96`,
withdrawn) gave such a page the volume's split, which cut more than 10 of
the lines on 65 of the 170 pages it was meant for (leaf 237 of
`calendarofpatent06grea`: 33 of 51). This one finds the page's own gutter,
measured over every cached volume when it was written (2026-10-26,
docs/review/2026-10-26-the-split-that-cuts-no-line.md).

The pages are the split script's own, built to leaf 135's geometry: every
word 50 px wide, the dense page's margin ending at x 850 and its body
starting at 1000, its own split 627 (inside `May`), the plain page's 921."""
import pytest

from etl import collapsedday
from etl.aalt import ocr_tesseract
from etl.aalt.parse_djvu import (_MARGIN_WORDS, _keeps_the_margin,
                                 _page_thresholds, _parse_pages,
                                 _split_bands)
from etl.tests.test_the_split_that_took_the_margin import (
    dense_page, plain_page, tsv)

TEXTS = [plain_page(), dense_page()]
PLAIN = [ocr_tesseract.tsv_to_page(t) for t in TEXTS]
BOXED = [ocr_tesseract.tsv_to_page(t, boxes=True) for t in TEXTS]


def parsed(pages, **kw):
    return _parse_pages([(p, None, leaf) for leaf, p in enumerate(pages)],
                        "v", "edw3", split=True, source="tesseract", **kw)


def test_without_the_opt_in_every_page_is_split_as_it_was():
    assert _page_thresholds(PLAIN) == [921, 627]
    assert _page_thresholds(BOXED) == [921, 627]
    assert _page_thresholds(BOXED, keep_margin=False) == [921, 627]


def test_the_dense_page_takes_its_own_gutter_and_the_plain_page_keeps_its_split():
    """1000 is where the body starts: `Ireland` and `the` at exactly the
    split are body, as `_parse_pages` reads a word at the split."""
    assert _page_thresholds(BOXED, keep_margin=True) == [921, 1000]


def test_boxes_add_the_width_and_nothing_else_changes():
    plain, tops, boxed = (ocr_tesseract.tsv_to_page(TEXTS[1], **kw)
                          for kw in ({}, {"tops": True}, {"boxes": True}))
    assert plain[0][0] == (615, "May", 95.0)
    assert tops[0][0] == (615, "May", 95.0, 250, 30)
    assert boxed[0][0] == (615, "May", 95.0, 250, 30, 50)
    assert [[w[:5] for w in line] for line in boxed] == tops
    assert [[w[:3] for w in line] for line in boxed] == plain


def test_a_page_without_widths_is_refused():
    with pytest.raises(ValueError, match="boxes=True"):
        _page_thresholds(PLAIN, keep_margin=True)
    with pytest.raises(ValueError, match="boxes=True"):
        parsed(PLAIN, keep_margin=True)


def test_dates_are_read_as_the_collapsed_day_reader_reads_them():
    """The bands and the reader that counts a page's margin dates must agree
    on what a split reads, wherever no line puts more than `_MARGIN_WORDS`
    words in the margin."""
    seen = 0
    for text, page in zip(TEXTS, BOXED):
        for lo, hi, x, crossed, dates, body in _split_bands(page):
            if max(sum(w[0] < x for w in line) for line in page) > _MARGIN_WORDS:
                continue
            seen += 1
            assert dates == len(collapsedday.read_page(text, x)["dates"])
    assert seen >= 10


@pytest.mark.parametrize("words, read", [
    ("a b c d e f June 3", [0] * 8 + [1]),
    ("a b c d e f g June 3", [0] * 10)])
def test_no_date_is_read_past_a_margins_eighth_word(words, read):
    """A split that puts more of a line's words in the margin than a margin
    prints is inside the body, and the date it finds there is the body's:
    a date ending on the eighth word is read, one ending on the ninth not."""
    text = tsv([[(1000 + 100 * i, w) for i, w in enumerate(words.split())]])
    page = ocr_tesseract.tsv_to_page(text, boxes=True)
    assert [r[4] for r in _split_bands(page)] == read
    assert len(collapsedday.read_page(text, 2500)["dates"]) == 1


def test_the_dense_pages_acts_take_their_own_dates():
    """Read at 627 the dense page opens no entry, so its acts run on into
    the plain page's last, `June 6`, as leaf 135's ran on from leaf 134."""
    default = parsed(BOXED)
    kept = parsed(BOXED, keep_margin=True)
    gaffy = [r for r in default if "Gaffy" in r["entry_text"]]
    assert {r["leaf"] for r in default} == {0}
    assert gaffy and {r["raw_date_text"] for r in gaffy} == {"June 6"}
    assert [r["raw_date_text"] for r in kept if r["leaf"] == 0] == [
        r["raw_date_text"] for r in default][:6]
    dates = [r["raw_date_text"] for r in kept if r["leaf"] == 1]
    assert dates[:3] == ["May 1", "May 2", "May 3"] and len(set(dates)) == 13


def test_the_opt_in_reads_in_printed_order_too():
    rows = parsed(BOXED, keep_margin=True, by_position=True)
    assert len({r["raw_date_text"] for r in rows if r["leaf"] == 1}) == 13


def run(top: int, x: int, words: list) -> list:
    """A line of (text, width) words from x, 25 px apart, as body text is
    set: no gap between two words lines up with a gap on the next line."""
    out = []
    for text, width in words:
        out.append((x, text, 95.0, top, 30, width))
        x += width + 25
    return out


def test_a_split_right_of_a_gutter_that_reads_a_date_out_of_the_body_is_refused():
    """Leaf 237 of `calendarofpatent06grea` reads all 8 of its dates at its
    own split; the volume's reads one more out of its body (`June 21,
    during the war`), through 33 of its 51 lines. A page whose split is
    right keeps it: every split reading `June 21,` runs through 6 or more
    words here, where 921 runs through none, and the one past every word
    leaves no line a body."""
    page, top = [], 200
    for k in range(6):
        page.append([(615, "June", 95.0, top, 30, 120),
                     (800, f"{k + 1}.", 95.0, top, 30, 50)]
                    + run(top, 1080, [("Grant", 150), ("to", 60),
                                      ("Walter", 180), ("of", 60),
                                      ("the", 90)]))
        for j in range(2):
            top += 50
            page.append(run(top, 1000, [
                ("custody", 210 - 20 * ((k + j) % 4)),
                ("of", 60 + 15 * ((k + j) % 3)), ("lands", 170),
                ("in", 60), ("Kent", 120)]))
        top += 50
    page.append(run(top, 1000, [("June", 120), ("21,", 60), ("during", 170),
                                ("the", 90), ("war", 90)]))
    assert min(r[3] for r in _split_bands(page) if r[4] > 6 and r[5]) == 6
    assert _keeps_the_margin(page, 921) == 921


def test_a_split_that_leaves_most_lines_no_body_is_refused():
    """Past a river of the synthetic page, `June 3` in the body reads as a
    margin date and no word is crossed, but most lines are left no body."""
    lines = (ocr_tesseract.tsv_to_page(dense_page(), boxes=True)
             + ocr_tesseract.tsv_to_page(tsv([[(1000, "by"), (1100, "the"),
                                               (1200, "king"), (1300, "June"),
                                               (1400, "3")]]), boxes=True))
    assert _keeps_the_margin(lines, 627) == 1000


@pytest.mark.parametrize("spanning, split", [(3, 1000), (4, 627)])
def test_a_split_crossed_by_more_than_one_line_in_ten_is_refused(spanning, split):
    """Leaf 787 of `calendarpatentr05offigoog`, a page of advertisements,
    read one "date" at a split through 16 of its 71 lines. Words that start
    in the margin and run past the body's edge cross every split between."""
    page = ocr_tesseract.tsv_to_page(dense_page(), boxes=True)
    long = [[(830, "x" * 9, 95.0, 0, 30, 1700)]]
    page = page + long * spanning
    assert len(page) in (37, 38)
    assert _keeps_the_margin(page, 627) == split


def test_of_the_splits_reading_every_date_the_leftmost_that_crosses_nothing():
    """(800, 1000] and (1000, 1080] both read the 13 dates and cross no word;
    the first keeps the fewest words in the margin."""
    rows = [r for r in _split_bands(BOXED[1]) if r[4] == 13 and r[3] == 0]
    assert [r[2] for r in rows][:2] == [1000, 1080]
    assert _keeps_the_margin(BOXED[1], 627) == 1000


def test_a_page_with_no_words_or_a_split_past_them_keeps_its_split():
    assert _keeps_the_margin([], 627) == 627
    assert _keeps_the_margin(BOXED[1], 5000) == 5000
    assert _page_thresholds([[], BOXED[1]], keep_margin=True)[1] == 1000


def test_every_band_of_a_small_page_exactly():
    """`May` runs to 750, so the split at 720 runs through it; `Grant` and
    `custody` start the body at 1000; past every word no line keeps a
    body."""
    page = [[(600, "May", 95.0, 200, 30, 150), (720, "1.", 95.0, 200, 30, 40),
             (1000, "Grant", 95.0, 200, 30, 150)],
            [(1000, "custody", 95.0, 250, 30, 200)]]
    assert _split_bands(page) == [(-1, 600, 600, 0, 0, 2),
                                  (600, 720, 720, 1, 0, 2),
                                  (720, 1000, 1000, 0, 1, 2),
                                  (1000, 1201, 1201, 0, 1, 0)]


def test_a_split_never_moves_left():
    """Past the eighth word of every dated line a split reads no date, and
    the gutter reads 13 crossing nothing; the opt-in moves a split only
    out of the margin, never back from the body, which is another fault."""
    assert _keeps_the_margin(BOXED[1], 2050) == 2050


def test_a_split_crossing_nothing_is_not_traded_for_one_crossing_words():
    """At 150, left of every word, the dense page reads no date and crosses
    nothing; its gutter, with one word running across it, crosses one."""
    long = [[(830, "x" * 9, 95.0, 0, 30, 1700)]]
    assert _keeps_the_margin(BOXED[1] + long, 150) == 150
    assert _keeps_the_margin(BOXED[1], 150) == 1000


def test_a_word_ending_at_the_split_is_not_crossed():
    """`atte` runs from 700 to exactly 1000, where the body starts."""
    page = BOXED[1] + [[(700, "atte", 95.0, 0, 30, 300)]]
    assert _keeps_the_margin(page, 150) == 1000


def test_of_two_splits_reading_as_many_dates_the_one_crossing_fewer():
    """Leaf 135's shape: `atte` runs into the gutter to 940 on two lines and
    a dash of the body starts in it at 900 (`Bower. — two years.`). Left of
    the dash the split runs through both `atte`s; right of it, nothing."""
    page = BOXED[1] + [[(700, "atte", 95.0, 0, 30, 240)]] * 2 + [
        [(565, "Bower.", 95.0, 0, 30, 50), (900, "—", 95.0, 0, 30, 50),
         (1000, "two", 95.0, 0, 30, 50)]]
    rows = [r for r in _split_bands(page) if r[4] == 13]
    assert [(r[2], r[3]) for r in rows][:2] == [(900, 2), (1000, 0)]
    assert _keeps_the_margin(page, 627) == 1000


def test_a_word_of_no_width_is_never_crossed_less_than_not_at_all():
    """Tesseract gives some marks no width. Counted as ending where it
    starts, a mark at a split would be crossed minus once."""
    page = [[(600, "May", 95.0, 200, 30, 150), (720, "1.", 95.0, 200, 30, 40),
             (1000, "Grant", 95.0, 200, 30, 150)],
            [(900, "|", 95.0, 250, 30, 0)]]
    assert [r[3] for r in _split_bands(page)] == [0, 1, 0, 0, 0]



def test_cached_pages_hands_the_boxes_through(tmp_path):
    """The proof and any reader of the cache read the opt-in's pages so."""
    (tmp_path / "v_leaf1.tsv").write_text(TEXTS[1], encoding="utf-8")
    pages = ocr_tesseract.cached_pages("v", str(tmp_path), boxes=True)
    assert [leaf for _, _, leaf in pages] == [0, 1] and pages[0][0] == []
    assert pages[1][0] == BOXED[1]
    assert ocr_tesseract.cached_pages("v", str(tmp_path))[1][0] == PLAIN[1]


def test_one_line_in_ten_is_allowed_exactly():
    """40 lines, 4 of them running across the gutter: 4 in 40 is one in
    ten, and the split moves."""
    long = [[(830, "x" * 9, 95.0, 0, 30, 1700)]] * 4
    more = [run(0, 1000, [("the", 90), ("king", 120)])] * 2
    page = BOXED[1] + long + more
    assert len(page) == 40
    assert _keeps_the_margin(page, 627) == 1000


def test_half_the_lines_keeping_a_body_is_enough():
    """60 lines, 30 of them keeping a body word at the gutter."""
    page = BOXED[1] + [[(565, "Bower.", 95.0, 0, 30, 50)]] * 26
    assert len(page) == 60
    assert sum(1 for line in page if any(w[0] >= 1000 for w in line)) == 30
    assert _keeps_the_margin(page, 627) == 1000



def test_fewer_crossings_come_before_a_wider_band():
    """`atte` runs to 990 on two lines and a mark of the body starts at
    980: (800, 980] is wide and runs through both `atte`s, (980, 1000] is
    narrow and runs through nothing. The gutter crosses nothing."""
    page = BOXED[1] + [[(700, "atte", 95.0, 0, 30, 290)]] * 2 + [
        [(565, "Bower.", 95.0, 0, 30, 50), (980, "-", 95.0, 0, 30, 15),
         (1000, "two", 95.0, 0, 30, 50)]]
    rows = [r for r in _split_bands(page) if r[4] == 13]
    assert [(r[2], r[3], r[1] - r[0]) for r in rows][:2] == [(980, 2, 180),
                                                            (1000, 0, 20)]
    assert _keeps_the_margin(page, 627) == 1000
