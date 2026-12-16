"""A price's sum is read again on its scan, and a reading worth more or less is listed.

On 20 November 2026 every sum in a scan entry with a typed REF twin was measured against it (validation only): the
scans misread a ½ as a digit ("54 marks" for 5½, ten times the sum), the bold face's flat-topped 3 as 8, and the
pound's italic l as a digit. scripts/price_sums_reread.py asks other readings of each sum a price page draws and lists
where they disagree. These hold its rules: a fraction a re-reading prints as a brace is a ½, a reading is listed only
where it moves the sum by a quarter, the sum is the price's own words, and the right words of a re-read line are
taken."""
from scripts import price_sums_reread as psr


def test_a_fraction_after_a_figure_is_kept_as_a_letter():
    assert psr.digits("5½") == "5h"
    assert psr.digits("5}") == "5h"          # how tessdata_best prints the ½ of these calendars
    assert psr.digits("12¾d.") == "12t"
    assert psr.digits("54") == "54"          # the ½ read as 4: another sum
    assert psr.digits("1,000") == "1000"
    assert psr.digits("658l.") == "658"
    assert psr.digits("{5") == "5"           # a brace before any figure is no fraction


def test_a_reading_is_listed_only_where_it_moves_the_sum_by_a_quarter():
    assert psr.moves("54", "5h")             # 54 against 5½: ten times
    assert psr.moves("300", "800")           # the flat-topped 3 read as 8
    assert psr.moves("2132", "213")          # the pound's l read as a digit
    assert psr.moves("13", "18")
    assert not psr.moves("56", "55")         # a units digit: the price barely moves
    assert not psr.moves("300", "300")
    assert not psr.moves("300", "")          # no reading is no disagreement
    assert psr.value("5h") == 5.5


def test_the_sum_is_the_prices_own_words():
    text = "Grant, for a fine of 54 marks, to John de Lacy of the custody of the lands, paying 20 marks yearly."
    assert psr.sum_words("test-00001", text, 54 * 160) == [(5, "54")]
    text = "Mandate to pay to Adam de Orleton 658l. 4s. 6d. which the king owed him, and 40 marks besides."
    assert [w for _, w in psr.sum_words("test-00002", text, 658 * 240 + 4 * 12 + 6)] == ["658l.", "4s.", "6d."]
    assert psr.sum_words("test-00003", text, 999) == []


def test_the_word_of_a_reread_line_is_the_one_that_stands_for_it():
    line = ["for", "a", "fine", "of", "300", "marks,", "of", "the"]
    assert psr.word_in("for a fine of 800 marks, of the", line, 4) == "800"
    assert psr.word_in("e, for a fine of 800 marks, of the", line, 4) == "800"   # a stray mark before the line
    assert psr.word_in("for a fine 800", line, 4) == ""                          # unaligned and of another length


def test_a_disagreement_is_classed_by_what_it_says_of_the_stored_sum():
    assert psr.shape("800", "300", "800") == "3 for 8"             # 23 of 23 read on the crop: the stored was wrong
    assert psr.shape("18850", "13350", "18,850") == "3 for 8"
    assert psr.shape("54", "5h", "54") == "fraction"
    assert psr.shape("300", "800", "300") == "8 for 3"             # best's own fault with the flat 3
    assert psr.shape("300", "3001", "300l.") == "unit"             # rolls reads the pound's l as 1
    assert psr.shape("200", "2001", "200J.") == "unit"
    assert psr.shape("8007", "800", "8007.") == "stored unit"
    assert psr.shape("400", "4001", "400") == "other"              # no unit mark in the word: not the l
    assert psr.shape("6874", "687", "6874") == "other"
    assert psr.shape("850", "330", "850") == "other"               # a 3 for 8 and another change besides


def test_a_disagreement_is_judged_by_the_reading_two_witnesses_give():
    assert psr.lead(dict(stored="800", best="800", rolls="300", twin="300")) == "300"
    assert psr.lead(dict(stored="800", best="300", rolls="500", twin="")) == "300"          # best before rolls
    assert psr.lead(dict(stored="800", best="300", rolls="500", twin="200")) == "200"       # the twin first
    assert psr.lead(dict(stored="800", best="300", rolls="300", twin="200")) == "300"       # two before the twin
    assert psr.lead(dict(stored="800", best="800", rolls="", twin="")) == ""


def test_the_targets_are_every_counted_sale_and_the_tails():
    ward = [dict(slug="w1", marks="300", counted="1"), dict(slug="w2", marks="", counted="1"),
            dict(slug="w3", marks="100", counted="0")]
    fees = [dict(slug=f"f{n}", marks=str(n), counted="1") for n in range(1, 101)]
    inv = ([dict(slug=f"k{n}", pence=str(n * 100), role=psr.pe.PRICED_ROLES[0], kind="pardon", copy_of="")
            for n in range(1, 60)]
           + [dict(slug="copy", pence="999999", role=psr.pe.PRICED_ROLES[0], kind="pardon", copy_of="k1"),
              dict(slug="named", pence="999999", role="money only named", kind="pardon", copy_of="")])
    ts = psr.targets(ward, fees, inv)
    slugs = [t[0] for t in ts]
    assert ("w1", 48000, "ward") in ts and "w2" not in slugs and "w3" not in slugs
    assert sum(t[2] == "fee" for t in ts) == psr.FEE_TOP + psr.FEE_BOTTOM
    assert "f100" in slugs and "f1" in slugs and "f50" not in slugs
    kinds = [t for t in ts if t[2] == "pardon"]
    assert len(kinds) == psr.TOP + psr.BOTTOM
    assert "k59" in slugs and "k1" in slugs and "k30" not in slugs
    assert "copy" not in slugs and "named" not in slugs
