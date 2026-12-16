"""A line is training data only if its transcription is what the box holds.

WHAT THE CROPS SHOWED. `etl.twinwords` finds words one scan reads wrong and
the other reads right, and `etl.twinlines` turns them into the LINE images
`lstmtraining` learns from. Four crops read by eye caught the flaw no count
would have: `ByoK -> By` is a sound ledger row -- one scan ran the warrant
"By K." together -- but as line ground truth it tells the trainer that pixels
reading "By K." say "By". 441 of 13,545 rows have that shape.

WHAT THIS PINS:

  A CLIPPED CORRECTION IS REFUSED. The signature is that the right word is a
  strict prefix or suffix of the wrong one, so the correction only drops
  characters off an end -- in the Latin volumes usually an abbreviation mark
  the other scan lost (`Tweng' -> Tweng`), which IS printed.

  THE LIGATURE CONFUSIONS SURVIVE IT. `pojiat -> ponat`, `couiiti -> comiti`,
  `prinio -> primo`: the whole reason for the exercise, and none of them a
  prefix or suffix of its correction.

  THE OTHER SCAN CONFIRMS THE REST OF THE LINE, tokens and numbers alike,
  because `40l.` read as `402.` would teach the model that digit.

  THE GROUND TRUTH IS THE LINE WITH ONE WORD SWAPPED, in printed order.
"""
from __future__ import annotations

from etl.twinlines import clipped, ground_truth, twin_confirms

# (left, text, conf, top, height, width) -- tsv_to_page's shape with boxes=True
def _w(text, left=0):
    return (left, text, 95.0, 100, 40, 20 * len(text))


LINE = [_w("keep", 0), _w("that", 100), _w("couutry", 200),
        _w("in", 400), _w("his", 450), _w("absence.", 520)]


# --------------------------------------------- a clipped correction is not ---

def test_a_correction_that_only_clips_an_end_is_refused():
    assert clipped("ByoK", "By"), "the warrant run together must be refused"
    assert clipped("Tweng'", "Tweng"), "a lost abbreviation mark is printed"
    assert clipped("parishy", "parish")


def test_the_ligature_confusions_are_kept():
    """The whole point of the exercise must survive the filter."""
    for wrong, right in (("pojiat", "ponat"), ("couiiti", "comiti"),
                         ("prinio", "primo"), ("toresta", "foresta"),
                         ("Ricanlo", "Ricardo"), ("couutry", "country")):
        assert not clipped(wrong, right), f"{wrong} -> {right} was refused"


def test_a_word_equal_to_its_correction_is_not_clipped():
    assert not clipped("same", "same")


# ------------------------------------------- the other scan reads the rest ---

def test_the_line_passes_when_the_other_scan_reads_every_token():
    twin = "keep that country in his absence."
    assert twin_confirms(LINE, 2, twin) == []


def test_a_number_the_other_scan_does_not_read_fails_the_line():
    """`40l.` read as `402.` is a number, and the check must see numbers."""
    line = LINE + [_w("402.", 700)]
    twin = "keep that country in his absence. 40l."
    assert "402." in twin_confirms(line, 2, twin)


def test_a_word_the_other_scan_does_not_read_fails_the_line():
    twin = "keep that country in his absence"      # "his" misread as "bis"
    assert twin_confirms(LINE, 2, "keep that country in bis absence") == ["his"]
    assert twin_confirms(LINE, 2, twin) == []      # the stop is not a token


def test_the_corrected_word_itself_is_never_asked_about():
    """It is the word under judgement: the other scan reads it differently."""
    assert twin_confirms(LINE, 2, "keep that in his absence.") == []


# -------------------------------------------------- what is written as truth ---

def test_the_ground_truth_is_the_line_with_one_word_swapped():
    assert ground_truth(LINE, 2, "country") == \
        "keep that country in his absence."


def test_the_ground_truth_keeps_printed_order():
    assert ground_truth(LINE, 0, "Keep").startswith("Keep that")


def test_a_rejected_row_never_trains(tmp_path):
    """`--status any` handed rejected rows to the trainer, under a warning
    that called them undecided proposals; and `Confirmed` typed by hand was
    skipped. A refusal acts at any status (decision 5)."""
    import csv
    from etl import twinlines
    led = tmp_path / "led.csv"
    with led.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["entry_slug", "status"])
        w.writeheader()
        for slug, st in (("a", "proposed"), ("b", "rejected"), ("c", "Confirmed"),
                         ("d", "withdrawn"), ("e", "confirmed")):
            w.writerow({"entry_slug": slug, "status": st})
    slugs = lambda st: [r["entry_slug"] for r in twinlines.rows_at(st, str(led))]
    assert slugs("any") == ["a", "c", "e"]
    assert slugs("confirmed") == ["c", "e"]
    assert slugs("proposed") == ["a"]


def test_a_flags_value_is_not_read_as_the_corpus():
    from etl import twinlines
    argv = ["--ledger", "led.csv", "--out", "lines", "corpus.db", "--limit", "5"]
    assert twinlines.corpus_arg(argv) == ["--ledger", "--out", "corpus.db",
                                          "--limit"]
