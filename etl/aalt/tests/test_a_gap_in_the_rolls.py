"""A book whose rolls for some years are lost is still the book's whole span.

Excerpta e Rotulis Finium vol. 1 prints Henry III's fine rolls from 1216 to
1246, and the rolls of his 21st and 22nd years are wanting: the editors print
"Desunt Rotuli Finium de annis regni Regis Henrici Tertii 21°. et 22°." and go
on with "Anno 23° Hen. III.". So its page heads hold every year 1216 to 1236,
none of 1237, and every year 1238 to 1246. `head_range` took "the longest
unbroken run" as the volume's span, (1216, 1236), and every writ after the
note was clipped into 1236: 489 rows of the served corpus. Rotuli de Oblatis
et Finibus skips 1209 to 1212 the same way and stopped at 1208 (247 rows).

The bridge is bounded twice, because misread heads form runs too (843 prints
1946 to 1972, a 2 read as 9): a block is joined only across a few wanting years
and only when it holds more heads than a misread gives. And a head of a year
only the bridge admits counts only where its block stands in the book, beyond
the old range's heads: 842 prints `1239` and `1238` (a 2 read as 9, a 3 read as
8) among 1232's and 1233's pages, and admitting them there undated 18 right
rows.
"""
from __future__ import annotations

from etl.aalt import parse_diplomatic as pd
from etl.aalt import reader

_ROMAN = [(10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")]


def _roman(n: int) -> str:
    out = ""
    for value, letters in _ROMAN:
        while n >= value:
            out, n = out + letters, n - value
    return out


def _heads(*blocks):
    """[(position, year, year)] for blocks of (first year, last year, heads per
    year), printed in order."""
    out, pos = [], 0
    for lo, hi, per in blocks:
        for year in range(lo, hi + 1):
            for _ in range(per):
                pos += 100
                out.append((pos, year, year))
    return out


# --- the range ----------------------------------------------------------------

def test_one_wanting_year_does_not_end_the_range():
    # Excerpta vol. 1: 1216 to 1236, no 1237, 1238 to 1246
    heads = _heads((1216, 1236, 12), (1238, 1246, 15))
    assert pd.head_range(heads) == (1216, 1246)


def test_four_wanting_years_do_not_end_it_either():
    # Rotuli de Oblatis: 1199 to 1208, none of 1209 to 1212, 1213 to 1216
    heads = _heads((1199, 1208, 20), (1213, 1216, 16))
    assert pd.head_range(heads) == (1199, 1216)


def test_an_earlier_block_is_joined_as_a_later_one_is():
    # Rotuli Litterarum Clausarum I: 1204 to 1208, none of 1209 to 1211
    heads = _heads((1204, 1208, 9), (1212, 1224, 15))
    assert pd.head_range(heads) == (1204, 1224)


def test_a_misread_year_beside_the_block_is_not_joined():
    # 844 prints 1218 and 1220 once each beside 1213 to 1216
    heads = _heads((1199, 1208, 20), (1218, 1218, 1), (1220, 1220, 1))
    assert pd.head_range(heads) == (1199, 1208)


def test_a_small_run_beside_the_block_is_not_joined():
    # two consecutive years, two heads: what two misreads can make
    heads = _heads((1246, 1272, 20), (1275, 1276, 1))
    assert pd.head_range(heads) == (1246, 1272)


def test_a_run_of_misread_years_far_from_the_block_is_not_joined():
    # 843 prints 1946 to 1972, its own years with a 2 read as 9
    heads = _heads((1246, 1272, 20), (1946, 1972, 3))
    assert pd.head_range(heads) == (1246, 1272)


def test_too_long_a_gap_is_not_bridged():
    heads = _heads((1216, 1236, 12), (1243, 1250, 15))
    assert pd.head_range(heads) == (1216, 1236)


def test_the_reader_keeps_the_unbroken_run_for_its_own_calendars():
    # the Public Record Office calendars are read by reader._head_spine, whose
    # volumes are not proved here: their rule stays the longest unbroken run
    text = "".join(f"\n{y}.\n\nSome act of the year.\n" * 10
                   for y in (1340, 1341, 1342, 1343, 1345, 1346))
    (lo, hi), _held, _total = reader._head_spine(text)
    assert (lo, hi) == (1340, 1343)


# --- the dates ----------------------------------------------------------------

def _writ(year: int, anno: bool = True, day: str = "xv") -> str:
    # 15 May falls in Henry III's regnal year `year - 1216`
    clause = f" {day}. die Maii"
    if anno:
        clause += f", anno r. n. {_roman(year - 1216)}"
    # closed by its warrant, as the rolls' writs are: `regnal_in` reads the
    # last numeral in its window, and the next writ's "vic" or a head's "D"
    # would otherwise be read as the year
    return ("Rex Wiltes salutem. Mandamus quod habere faciatis priori de "
            "Ambresbir quercus in foresta nostra. T. me ipo apud Westm."
            + clause + ". Per ipsum regem.\n\n")


def _page(year: int, anno: bool = True, writs: int = 2) -> str:
    return f"A.D. {year}.]\n\n" + _writ(year, anno) * writs


def _volume(anno: bool = True, misread_at: int | None = None) -> str:
    """Two pages a year, 1217 to 1236, the editors' note, then 1238 to 1246.
    `misread_at` prints a head of 1239 between that year's two pages."""
    out = []
    for year in range(1217, 1237):
        out.append(_page(year, anno))
        if year == misread_at:
            out.append("A.D. 1239.]\n\n")
        out.append(_page(year, anno))
    out.append("Desunt Rotuli Finium de annis regni Regis Henrici Tertii "
               "21°. et 22°.\n\n")
    for year in range(1238, 1247):
        out.append(_page(year, anno) * 2)
    return "".join(out)


def _split_at_the_note(rows):
    """(the writs before the editors' note, the writs from it on). The note is
    read into the chunk of the first writ after it, which is 1238's."""
    note = next(i for i, r in enumerate(rows) if "Desunt" in r["entry_text"])
    return rows[:note], rows[note:]


def test_the_printed_range_spans_the_wanting_rolls():
    assert pd.printed_range(_volume()) == (1217, 1246)


def test_a_writ_after_the_wanting_rolls_takes_its_own_year():
    rows = pd.parse_text(_volume(), identifier="t")
    _before, after = _split_at_the_note(rows)
    years = [r["year"] for r in after]
    assert 1236 not in years
    assert set(years) == set(range(1238, 1247))
    late = [r for r in rows if r["year"] == 1239]
    assert len(late) == 4
    assert all(r["regnal_year"] == 23 for r in late)
    assert all(r["entry_date"] == "1239-05-15" for r in late)


def test_a_misread_head_among_the_old_pages_is_not_let_in():
    # The writs state no regnal year, so only a writ between two heads of one
    # year has a date: the two between 1230's first head and its second. A head
    # of 1239 admitted between them would leave them no date at all.
    rows = pd.parse_text(_volume(anno=False, misread_at=1230), identifier="t")
    assert [r["entry_date"] for r in rows if r["year"] == 1230] == \
        ["1230-05-15"] * 2


def test_the_old_pages_are_dated_as_before():
    # nothing before the note moves: every writ keeps its page's year
    rows = pd.parse_text(_volume(misread_at=1230), identifier="t")
    before, _after = _split_at_the_note(rows)
    assert [r["year"] for r in before] == \
        [y for y in range(1217, 1237) for _ in range(4)]


def test_the_last_writs_before_the_gap_keep_their_year():
    # 1236's second page: between its head and the first head beyond the gap.
    # Main read no head after them and dated them by 1236's; a window across
    # the wanting rolls, 1236 to 1238, would leave them none (842's 14 to 27
    # October 1236, -01142 to -01144, the last writs of 20 Henry III)
    rows = pd.parse_text(_volume(anno=False), identifier="t")
    before, _after = _split_at_the_note(rows)
    assert [r["entry_date"] for r in before[-2:]] == ["1236-05-15"] * 2


# --- what the review of 2026-11-28 found unpinned ------------------------------

def test_rotuli_chartarums_sparse_heads_are_not_joined():
    # the whole book prints 13 heads; blocks of 3 and 5 lie within 5 years of
    # 1199-1201, and its title page, not its heads, states its range
    heads = _heads((1199, 1199, 1), (1200, 1201, 2), (1204, 1204, 3),
                   (1207, 1208, 2), (1209, 1209, 1), (1212, 1214, 1))
    assert pd.head_range(heads) == (1199, 1201)


def test_one_year_of_many_heads_beside_the_block_is_not_joined():
    # one glyph confusion repeated (a 3 read as 8 on every head of a year)
    # makes many heads of ONE year; a block of real years runs two or more
    heads = _heads((1246, 1272, 20), (1278, 1278, 12))
    assert pd.head_range(heads) == (1246, 1272)


def test_a_block_beyond_a_joined_block_is_joined_too():
    # wanting rolls twice before the core: the nearer block brings the other
    # within reach, whichever order the blocks are asked in
    heads = _heads((1190, 1193, 15), (1197, 1200, 15), (1204, 1224, 20))
    assert pd.head_range(heads) == (1190, 1224)


def test_two_misread_heads_together_date_nothing_among_the_old_pages():
    # two heads of 1239 printed one after the other among 1230's pages: a writ
    # between them would read 1239 as its window if they were let in
    text = _volume(anno=False, misread_at=1230).replace(
        "A.D. 1239.]\n\n", "A.D. 1239.]\n\n" + _writ(1230, anno=False)
        + "A.D. 1239.]\n\n", 1)
    rows = pd.parse_text(text, identifier="t")
    assert not [r for r in rows if r["year"] == 1239
                and "A.D. 1239.] Rex" not in r["entry_text"][:12]
                and _split_at_the_note(rows)[0].count(r)]
    assert [r["entry_date"] for r in rows if r["year"] == 1230] == \
        ["1230-05-15"] * 3


def test_a_year_the_title_page_states_is_no_bridged_year():
    # Clausarum I: the title states 1204-1224, the heads' longest run is
    # 1212-1224, and the introduction prints a head of 1215 before the roll.
    # The title's years are the core's, so 1205's heads stand where they are.
    text = ("ROTULI LITTERARUM CLAUSARUM. AB ANNO MCCIV. AD ANNUM MCCXXIV.\n\n"
            "A.D. 1215.]\n\n"
            + "".join(_page(y, anno=False) * 2 for y in range(1204, 1209))
            + "".join(_page(y, anno=False) * 2 for y in range(1212, 1225)))
    rows = pd.parse_text(text, identifier="t")
    assert [r["entry_date"] for r in rows if r["year"] == 1205] == \
        ["1205-05-15"] * 2


def test_a_regnal_year_on_the_old_pages_is_judged_by_the_old_range():
    # A writ among 1230's pages states regnal 24 (1240), a year only the bridge
    # makes possible. Main refused it and carried 14 on, so the writs of the
    # next page, between 1230's head and 1231's, were dated by it; carried as
    # 24 they would have no date (Clausarum I read without its title: 138).
    misread = _writ(1240)
    text = _volume().replace(
        "A.D. 1230.]\n\n" + _writ(1230) * 2,
        "A.D. 1230.]\n\n" + _writ(1230) * 2 + misread, 1)
    text = text.replace("A.D. 1230.]\n\n" + _writ(1230) * 2 + "A.D. 1231.]",
                        "A.D. 1230.]\n\n" + _writ(1230, anno=False) * 2
                        + "A.D. 1231.]", 1)
    rows = pd.parse_text(text, identifier="t")
    on_1230 = [r["entry_date"] for r in rows if r["year"] == 1230]
    assert on_1230.count("1230-05-15") == 5
