"""A volume's back-of-book index is not a royal act (#78).

191 entries in the served corpus run longer than ten printed pages, and
they are TWO faults wearing one number. 136 are runs of acts that nothing
split, which needs a layout parser over the volume's source. 55 are the
printed General Index of their volume, 5,623,761 characters of it, served
to a reader as though it were an act -- the worst at 597,337 characters,
which begins as a real inquisition and then runs straight into

    94. 124 Morton, Walleron, 489. ... Mortymer, Robert, &c. See Mortimer.

Those two need different repairs, so the check has to tell them apart.

WHY A TEXT TEST AND NOT THE EXISTING ONE. etl.aalt.index_parser already
has detect_index_leaves, which reads cached OCR with page geometry. That
is the right instrument at ingest and useless here: an entry already in
the corpus has no geometry, and not one of the 191 giants retains even a
single newline, so there is nothing structural left to read. Only the
words remain.
"""
from __future__ import annotations

from etl.aalt.index_parser import (INDEX_SHAPE, index_shape_score,
                                   looks_like_printed_index)

# Real shapes, abbreviated. The index line is the form the printed
# calendars use: headword, comma, qualifier, comma, page number.
AN_ACT = (
    "Grant to the abbot and convent of Bury St Edmunds of a messuage and"
    " two carucates of land with the appurtenances in Mildenhall, to hold"
    " in fee, rendering yearly at the Exchequer the sum of forty shillings"
    " at Easter and Michaelmas by equal portions. "
) * 20

AN_INDEX = (
    "Morton, Walleron, 489. William, land held of, in co. Suff., 809."
    " Mortymer, Robert. See Mortimer. Morwick, co. N'th'l'd., messuage"
    " in, 348. Morys, Nicholas, 831. Roger, 888. Mosedale, co. Cumb."
    " See Masdale. Mosseley, co. York, land in, 377. "
) * 20


def test_an_act_scores_nothing():
    assert index_shape_score(AN_ACT) == 0.0
    assert not looks_like_printed_index(AN_ACT)


def test_an_index_scores_well_over_the_threshold():
    score = index_shape_score(AN_INDEX)
    assert score >= INDEX_SHAPE * 2, score
    assert looks_like_printed_index(AN_INDEX)


def test_the_two_shapes_are_nowhere_near_each_other():
    """Measured on the corpus, index-shaped giants score 2.8 to 10.5 and
    every act-shaped one scores exactly 0.0. A threshold with a gap that
    wide either side is a classifier; one with cases near it is a guess,
    and this test is what would notice the difference."""
    act, idx = index_shape_score(AN_ACT), index_shape_score(AN_INDEX)
    assert act < INDEX_SHAPE / 4, f"an act scored {act}"
    assert idx > INDEX_SHAPE * 2, f"an index scored only {idx}"


def test_one_cross_reference_in_a_sentence_is_not_an_index():
    """An act may say "See Mortimer" once. A book's back matter says it on
    every line, and the score is per thousand characters so that short
    text cannot be dragged over the line by a single mark."""
    assert not looks_like_printed_index("See Mortimer, co. Kent, 12.")
    one_off = AN_ACT + " See Mortimer, co. Kent, 12."
    assert not looks_like_printed_index(one_off)


def test_a_mixed_entry_is_caught_by_its_index_tail():
    """The worst real case is an act followed by the whole index. It has
    to be caught: what a reader meets is the tail."""
    mixed = AN_ACT + AN_INDEX * 3
    assert looks_like_printed_index(mixed), index_shape_score(mixed)
