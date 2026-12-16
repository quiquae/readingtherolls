"""The readers' money pattern reads no sum in a privy seal's file number, a range's second figure or a capital L.

On 22 November the Archive's leaves of seven priced sums showed none of them money: a privy seal's file number read
as shillings ("By p.s. [2048 s. d." as 2,048s.; "[27303 s.d." as 27,303s., twice), a range's closing bracket mended
into the pound's l ("By p.s. [2979-80]" as 80l., "[24428-9]" as 9l., "pp. 452-453]" as 453l.), and the printer's
imprint at a page's foot read through a capital L ("Wt. 28086, L. 10." as 28,086l.). Over every entry the three rules
take 229 sums the readers found, these 7 priced, and add none. Of the 222 unpriced, one was money, a papal
provision's "40 L. of possessions" (the OCR's capital for the pound); the rest are index letters, papal dates ("7 Id.
Jan." read "7 LI."), Latin numerals, and page, year and file ranges."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))

import ward_marriage_prices as wmp  # noqa: E402


def sums(t: str) -> list:
    return [m.group(0) for m in wmp.SUM.finditer(wmp.ocr_money(t))]


def test_a_privy_seals_file_number_is_no_sum():
    assert sums("By p.s. [2048 s. d. Chepstow, 26 Aug.]") == []
    assert sums("By p.s. [27303 s.d. 22 March.]") == []
    assert sums("By p.s. (3038,]") == []
    assert sums("By ps. (4114,]") == []
    assert sums("By p.s.[2048 s. d.]") == []
    assert sums("By p.s. [24428-9] and for 40s. paid in the hanaper.") == ["40s."]


def test_no_sum_begins_inside_a_figure_the_rules_refuse():
    assert sums("By p.s. [2048 s.") == []                 # not "048 s.", "48 s." or "8 s."
    assert [m.group(0) for m in wmp.MONEY.finditer("By p.s. [2048 s.")] == []


def test_a_ranges_second_figure_is_never_the_pound():
    assert sums("By p.s. [2979-80]") == []
    assert sums("as above, pp. 452-453] French.") == []
    assert sums("the Purification, 1330 -1], 5 Edward III.") == []
    assert sums("lays his damages at -10Z. and the defendant") == ["10l."]   # a hyphen before a sum, not a range


def test_a_capital_L_apart_from_its_figure_is_not_the_pound():
    assert sums("for the ploughs. Wt. 28086, L. 10. 146 1242.") == []
    assert sums("7 LI. Jan. The like to the same.") == []
    assert sums("for 40L. paid in the hanaper") == ["40l."]          # the pound's l read as L, mended first
    assert sums("for 40 l. paid in the hanaper") == ["40 l."]
    assert sums("rendering 2 li. yearly") == ["2 li."]
    assert sums("for 20 Marks paid") == ["20 Marks"]                 # only the pound keeps its case


def test_a_sum_reads_as_before():
    assert wmp.pence("122l. 18s. 4d.") == 29500
    assert wmp.pence("5½ marks") == 880
    assert sums("rendering 13s. 4d. yearly and 40l. in hand") == ["13s. 4d.", "40l."]
