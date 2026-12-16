"""A figure the scan read as 8 is judged by its glyph, and its box is the sum's own.

On 20 November 2026 the bold face's flat-topped 3, read as 8 by every model, was found by a glyph test held out by
book (106 of 106 3s caught, 6 of 638 8s called 3), after the eye at 300px had called the heaviest face's 3s round and
the owner said "Pretty sure those are all 3s, not 8s". These hold its parts: a word is cut into its figures, a figure
is called by its nearest labelled glyphs, a flag that print contradicts is kept back, a box is the sum's own (a lone
"8" on the next leaf was a date's), and a statute's chapter is no sum."""
import numpy as np
from PIL import Image, ImageDraw

from scripts import price_glyphs as pg
from scripts import price_sums_reread as psr
from scripts import ward_marriage_prices as wmp


def page(tmp_path, ident, leaf, words):
    """A cached leaf: a white image and a TSV of the given words on one line, 40px apart."""
    head = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
    rows = [head] + [f"5\t1\t1\t1\t1\t{n}\t{40 * n}\t10\t30\t20\t95\t{w}" for n, w in enumerate(words)]
    (tmp_path / f"{ident}_leaf{leaf}.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    Image.new("L", (40 * len(words) + 40, 60), 255).save(tmp_path / f"{ident}_leaf{leaf}.jpg")


def test_a_word_is_cut_into_its_figures_and_its_stop_is_dropped():
    im = Image.new("L", (80, 40), 255)
    d = ImageDraw.Draw(im)
    d.rectangle((5, 5, 15, 30), fill=0)          # a figure
    d.rectangle((25, 5, 35, 30), fill=0)         # a figure
    d.rectangle((45, 26, 48, 30), fill=0)        # its stop
    gs = pg.cut(np.asarray(im), (0, 0, 80, 40))
    assert len(gs) == 2 and gs[0][0] < gs[1][0]
    assert pg.bitmap(np.asarray(im), gs[0]).shape == (pg.H, pg.W)


def test_a_figure_is_called_by_its_nearest_labelled_glyphs():
    X = np.array([[0.0, 0.0], [0.1, 0.0], [0.0, 0.1], [5.0, 5.0], [5.1, 5.0]])
    threes = np.array([True, True, True, False, False])
    assert pg.vote(np.array([0.05, 0.05]), X, threes, k=3) == 1.0
    assert pg.vote(np.array([5.0, 5.05]), X, threes, k=2) == 0.0


def test_a_flagged_figure_is_read_as_3_and_no_other():
    assert pg.as_three("8381.", [0, 2]) == "3331."
    assert pg.as_three("88s.", [1]) == "83s."
    assert pg.as_three("180l.", [1]) == "130l."
    assert pg.as_three("18s.", [0]) == "18s."      # the first figure is a 1: nothing to read as 3


def test_a_figure_is_judged_in_its_whole_sum():
    words = "paid to him 6s. 8d. paid in the hanaper".split()
    assert pg.form(words, 4, [0]) == ("6s. 8d.", "6s. 3d.")
    words = "with wages of 8d. a day for life".split()
    assert pg.form(words, 3, [0]) == ("8d. a", "3d. a")
    words = "in 7l. 18s. 4d., to be paid".split()
    assert pg.form(words, 2, [1]) == ("7l. 18s. 4d.", "7l. 13s. 4d.")


def test_a_flag_print_contradicts_is_kept_back():
    assert pg.kept_back(109, 7)        # "6s. 8d." against "6s. 3d.": half a mark, the commonest fee
    assert not pg.kept_back(0, 22)     # "80s." against "30s."
    assert not pg.kept_back(0, 0)      # print says nothing
    assert not pg.kept_back(244, 318)  # "80 marks" against "30 marks"
    assert not pg.kept_back(29, 20)    # "8d. a" against "3d. a": commoner, not three times so; the glyph decides
    text = "for 30s. paid; 130s. 4d. and 30s.; 6s. 8d."
    assert pg.printed_counts(text, "30s.") == 2


def test_a_box_is_the_sums_own_not_a_lone_figure_elsewhere(tmp_path):
    page(tmp_path, "vol", 10, ["Grant", "for", "life"])
    page(tmp_path, "vol", 11, ["dated", "8", "September", "at"])
    words = "John Manfeld of 8 marks yearly".split()
    assert psr.locate(str(tmp_path), "vol", 10, words, 3) is None        # the date's 8 shares no neighbour
    page(tmp_path, "vol", 11, ["dated", "8", "September", "of", "8", "marks"])
    lf, line, k = psr.locate(str(tmp_path), "vol", 10, words, 3)
    assert (lf, line[k][1], line[k - 1][1]) == (11, "8", "of")


def test_two_occurrences_alike_are_refused(tmp_path):
    page(tmp_path, "vol", 10, ["of", "8", "x", "of", "8", "y"])
    words = "grant of 8 marks".split()
    assert psr.locate(str(tmp_path), "vol", 10, words, 2) is None


def test_a_statutes_chapter_is_no_sum():
    assert wmp.ocr_money("4 Henry IV. c. 84], he having") == "4 Henry IV. c. 84], he having"
    assert wmp.ocr_money("statute of 14 Henry VI [cap. 5] in") == "statute of 14 Henry VI [cap. 5] in"
    assert wmp.ocr_money("for 20J. in hand") == "for 20l. in hand"


def test_a_neighbour_on_another_page_is_no_neighbour():
    book = {3: [("for", 0, 0, 1, 1)], 9: [("8", 1, 1, 2, 2), ("x", 2, 1, 3, 2)]}
    words = "a pension for 8 marks".split()
    assert pg.iowa_find(lambda c: book.get(c, []), [3, 9], lambda: [3, 9], words, 3) is None
    seq = ["of", "8", None, "8", "marks"]       # a None is a break, even where `same` could not compare it
    same = lambda a, b: pg.bare(a) == pg.bare(b)  # noqa: E731
    assert psr.best_occurrence(seq, lambda s: s == "8", "of", "marks", same=same) is None


def test_the_whole_volume_needs_both_neighbours():
    seq = ["of", "8", "y", "z", "8", "marks"]
    assert psr.best_occurrence(seq, lambda s: s == "8", "of", "marks", need=2) is None
    assert psr.best_occurrence(["of", "8", "marks", "z", "8", "marks"], lambda s: s == "8", "of", "marks",
                               need=2) == 1


def test_an_iowa_entry_is_looked_for_where_its_text_page_points():
    pages = ("", "aaaa", "", "", "", "grantforlifetothekingsservant", "")
    assert pg.iowa_near(pages, "Grant for life to the king's servant") == [6, 3, 5, 7, 2, 4]
    assert pg.iowa_near(pages, "Nothing like it") == []
    assert pg.iowa_near(pages, "12 3.") == []                       # no letters to look for
    pages = ("", "abc", "", "", "abc", "", "", "", "abc")            # on three text pages: the first two asked
    assert pg.iowa_near(pages, "Abc") == [2, 1, 3, 5, 4, 6]


def test_an_iowa_word_is_found_near_its_page_then_in_the_whole_volume():
    book = {3: [("of", 0, 0, 1, 1), ("8", 1, 0, 2, 1), ("marks", 2, 0, 3, 1)],
            9: [("for", 0, 0, 1, 1), ("8", 5, 5, 6, 6), ("marks", 2, 0, 3, 1)]}
    words = "a pension for 8 marks yearly".split()
    get = lambda c: book.get(c, [])  # noqa: E731
    assert pg.iowa_find(get, [3], lambda: [3, 9], words, 3) == (3, (1, 0, 2, 1))     # one neighbour, near
    assert pg.iowa_find(get, [], lambda: [3, 9], words, 3) == (9, (5, 5, 6, 6))      # both, anywhere
    assert pg.iowa_find(get, [], lambda: [3, 9], "a pension of 8 shillings".split(), 3) is None


def anywhere(tmp_path, ident, words, i):
    pg._LEAVES.clear()
    pg.cached_leaves.cache_clear()
    pg._listing.cache_clear()
    return pg.locate_anywhere(str(tmp_path), ident, words, i)


def test_an_entry_on_no_leaf_is_found_on_its_books_leaves_by_both_neighbours(tmp_path):
    page(tmp_path, "lib", 4, ["of", "50", "marks", "to"])
    page(tmp_path, "lib", 7, ["of", "30", "marks.", "for"])
    page(tmp_path, "lib", 9, ["of", "80", "pounds"])
    words = "a pension of 80 marks yearly".split()
    lf, line, k = anywhere(tmp_path, "lib", words, 3)
    assert (lf, line[k][1]) == (7, "30")          # 50 cannot be 80, 30 can; one neighbour alone is no witness
    page(tmp_path, "one", 2, ["of", "80", "pounds"])
    assert anywhere(tmp_path, "one", words, 3) is None
    page(tmp_path, "lib", 11, ["of", "80", "marks"])
    assert anywhere(tmp_path, "lib", words, 3) is None      # two with both neighbours: refused


def test_a_reading_from_another_ocr_may_hold_a_3_for_the_stored_8_and_nothing_else():
    assert pg.compatible("30", "80") and pg.compatible("80", "80") and pg.compatible("83l.", "88/.")
    assert not pg.compatible("50", "80") and not pg.compatible("3", "80") and not pg.compatible("of", "of")
    assert not pg.compatible("80", "30")          # a stored 3 is never read back as 8


def test_a_word_is_found_in_the_ink_by_its_neighbours_not_its_reading():
    texts = ["Hugh", "of", "30", "marks", "yearly", "80", "marks"]
    assert pg.in_ink(texts, "80", "of", "marks") == 2            # the ink reads 30 where the text layer read 80
    assert pg.in_ink(texts, "800", "of", "marks") is None         # not as long
    assert pg.in_ink(["of", "SO", "marks"], "80", "of", "marks") is None
    assert pg.in_ink(["of,", "3O", "marks."], "80", "of", "marks") == 1
