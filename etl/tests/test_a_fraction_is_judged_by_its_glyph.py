"""A printed fraction the scan read as a figure is judged by its glyph.

Measured against REF on 20 November 2026 (validation only), a fraction read as a figure was the commonest money fault
of all, 253 of 525 ("54 marks" for 5½, ten times the sum), and no entry's text holds ½, ¼ or ¾. The calendars print
a stacked fraction, a small 1 over a 2, which Tesseract reads as 4 (and ¾ as 3). These hold the test's parts: where a
fraction may stand, how REF labels one, the arithmetic the test never reads, and the held-out score."""
import csv

import numpy as np

from scripts import price_glyphs as pg


def test_a_fraction_ends_a_number():
    assert pg.fraction_places("84d.") == [1]              # 8½d.
    assert pg.fraction_places("1,513l.") == [3]           # a comma is no figure
    assert pg.fraction_places("114d.") == [2]
    assert pg.fraction_places("3}d.") == [1]              # the mark read for it, not the 3 before it
    assert pg.fraction_places("5%d.") == [1]
    assert pg.fraction_places("7$") == [1]                # "7$ marks"
    assert pg.fraction_places("8/.") == [0]               # the pound's l misread is no place
    assert pg.fraction_places("½d.") == []                # a fraction read as one asks nothing
    assert pg.fraction_places("Grant") == []


def test_the_pounds_l_read_as_a_figure_is_no_place():
    # 10 of the 20 flags of 23 November that print no fraction were "1401." for "140l.", "551." for "55l.".
    words = "cause 1401. to be paid and 84d. a day".split()
    assert pg.places_in_context(words, 1) == [2]           # 140l.: its 0, never the l
    assert pg.places_in_context(words, 6) == [1]           # 8½d. as before
    assert pg.fraction_places("1401.") == [3]              # the word alone cannot tell


def test_a_place_is_put_as_its_fraction():
    assert pg.as_fraction("84d.", 1, "½") == "8½d."
    assert pg.as_fraction("1,514l.", 3, "½") == "1,51½l."
    assert pg.as_fraction("3}d.,", 1, "¾") == "3¾d.,"


def test_a_sum_impossible_as_read_is_named_without_its_glyph():
    assert pg.impossible("76s. 34d.") == ["34d."]         # printed 76s. 3½d.
    assert pg.impossible("5l. 64s. 8d.") == ["64s."]
    assert pg.impossible("6s. 8d.") == []
    assert pg.impossible("40d.") == []                     # pence alone may run past eleven
    assert pg.impossible("101l. 12d.") == []               # pounds then pence: not judged
    assert pg.impossible_at("76s. 34d.", "34d.,")
    assert not pg.impossible_at("76s. 34d.", "76s.")


def test_a_third_and_an_eighth_of_a_penny_are_read():
    # A share of a rent: "31s. 9⅓d." is a third of 95s. 4d.; the page also prints "27s. 2⅞d.".
    from scripts import ward_marriage_prices as wmp
    assert wmp.pence("31s. 9⅓d.") == 381 and wmp.pence("27s. 2⅞d.") == 327 and wmp.pence("17s. 6⅔d.") == 211
    assert [m.group(0) for m in wmp.SUM.finditer("of 31s. 9⅓d. and 14s. 1¼d.")] == ["31s. 9⅓d.", "14s. 1¼d."]


def test_ref_labels_a_fraction_whatever_the_scan_read_for_it():
    assert pg.figure_labels("84d.", "8½d.") == [(0, "8"), (1, "h")]
    assert pg.figure_labels("3}d.", "3¾d.") == [(0, "3"), (1, "t")]
    assert pg.figure_labels("88s.", "33s.") == [(0, "3"), (1, "3")]   # a misread figure keeps REF's
    assert pg.figure_labels("8/.", "8l.") == [(0, "8")]               # a letter is no label
    assert pg.figure_labels("2138/.", "213l.") == []                  # no character for character
    assert pg.figure_labels("Os.", "0s.") == []                       # a letter is never asked, so never taught


def test_a_glyph_is_called_a_fraction_by_its_nearest_labelled_glyphs():
    X = np.array([[0.0, 0.0], [0.1, 0.0], [0.0, 0.1], [5.0, 5.0], [5.1, 5.0], [5.0, 5.1]], dtype=np.float32)
    labels = np.array(["h", "h", "q", "4", "4", "3"])
    (v1, f1), (v2, f2) = pg.fraction_votes(np.array([[0.05, 0.05], [5.0, 5.05]], dtype=np.float32), X, labels, k=3)
    assert (v1, f1) == (1.0, "h")                           # three fractions near, most of them halves
    assert (v2, f2) == (0.0, "")


def test_the_held_out_score_judges_each_book_by_the_others(tmp_path):
    rows = [("v/ia_a", "a-1", "84d.", 1, "4", "h"), ("v/ia_a", "a-2", "34d.", 1, "4", "4"),
            ("v/ia_b", "b-1", "54d.", 1, "4", "h"), ("v/ia_b", "b-2", "24d.", 1, "4", "4"),
            ("v/ia_b", "b-3", "84d.", 0, "8", "8")]           # a first figure: never asked
    X = np.array([[0.0, 0.0], [5.0, 5.0], [0.1, 0.0], [5.1, 5.0], [9.0, 9.0]], dtype=np.float32)
    np.save(tmp_path / "X.npy", X)
    with open(tmp_path / "meta.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["volume", "slug", "word", "n", "read", "true"])
        w.writerows(rows)
    res = pg.check_fractions(str(tmp_path), k=1)
    assert res["fractions asked"] == 2 and res["fractions caught"] == 2 and res["named right"] == 2
    assert res["figures asked"] == 2 and res["figures called a fraction"] == 0


def test_a_glyph_is_never_its_own_witness(tmp_path):
    # Book a's one fraction lies nearest a figure of book b: held out, it is not caught (its own book would catch it).
    rows = [("v/ia_a", "a-1", "84d.", 1, "4", "h"), ("v/ia_b", "b-1", "24d.", 1, "4", "4")]
    np.save(tmp_path / "X.npy", np.array([[0.0, 0.0], [0.1, 0.0]], dtype=np.float32))
    with open(tmp_path / "meta.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["volume", "slug", "word", "n", "read", "true"])
        w.writerows(rows)
    assert pg.check_fractions(str(tmp_path), k=1)["fractions caught"] == 0
