"""A re-OCR that parses nothing must fail loudly, not exit 0.

WHY

This happened twice with the same shape and was fixed once.

18 September: the nightly re-read calendarofinquis02lond, wrote 772 TSVs full
of words, reported "0 entries" and exited 0. The cause was the layout -- an
IPM volume has no date margin, so the calendar parser finds nothing in it --
and it was fixed by adding --layout ipm. No check was added.

20 September: closerollsofreig02grea read 766 leaves, parsed 0 entries,
exited 0, and the nightly moved to the next volume. Same class, different
cause (it is the Latin original, re-read with the English model). The corpus
already holds 1,505 entries for that volume, so the "result" was a total
loss presented as a completed job.

A layout fix cures one volume. Only a check on the OUTCOME cures the class,
which is what this file holds: zero entries is a failure whatever produced it,
and a count far below the last known good one is a failure too.
"""
import os
import sys

import pytest

from etl.aalt import ocr_tesseract


@pytest.fixture
def fake_tesseract(tmp_path, monkeypatch):
    """main() refuses to run without the binary; give it one on PATH."""
    binder = tmp_path / "bin"
    binder.mkdir()
    exe = binder / "tesseract"
    exe.write_text("#!/bin/sh\nexit 0\n")
    exe.chmod(0o755)
    monkeypatch.setenv("PATH", str(binder) + os.pathsep + os.environ.get("PATH", ""))
    return binder


# A Tesseract TSV: a header, then one row per word, the text in the last
# column. Written out properly rather than as filler bytes, because the
# production test counts WORDS (`_tsv_words`) and an earlier version of it
# counted BYTES. This helper's docstring said "look like Tesseract read words"
# while writing `"x" * 400`, and only a byte test could not tell the
# difference -- which is the whole bug the guard below exists for, reappearing
# in the guard's own fixture.
_TSV_HEADER = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num"
               "\tleft\ttop\twidth\theight\tconf\ttext")


def _tsv(words: int) -> str:
    rows = [_TSV_HEADER]
    for i in range(words):
        rows.append(f"5\t1\t1\t1\t1\t{i}\t10\t20\t30\t12\t96\tword{i}")
    return "\n".join(rows) + "\n"


def _cache_with_leaves(tmp_path, identifier, n, *, words=60):
    """n cached TSVs that really do hold words, as Tesseract would write them.

    `words` is above the 40-word floor `_page_tsv` uses to decide a cached
    answer is worth keeping, so these leaves count as read.
    """
    cache = tmp_path / "cache"
    cache.mkdir(exist_ok=True)
    for leaf in range(n):
        (cache / f"{identifier}_leaf{leaf}.tsv").write_text(_tsv(words))
    return cache


def _entry(i):
    return {"entry_date": "1231-11-02", "raw_date_text": "ii Nov",
            "raw_location_text": "Westminster", "page_number": i,
            "entry_text": f"entry {i}"}


def _run(monkeypatch, tmp_path, *, leaves, parsed, extra=()):
    ident = "testvol"
    cache = _cache_with_leaves(tmp_path, ident, leaves)
    monkeypatch.setattr(ocr_tesseract, "ocr_volume",
                        lambda *a, **k: [_entry(i) for i in range(parsed)])
    out = tmp_path / "out.jsonl"
    code = ocr_tesseract.main([ident, "--cache", str(cache), "--out", str(out),
                               *extra])
    return code, out


def test_leaves_of_text_but_no_entries_is_a_failure(fake_tesseract, tmp_path,
                                                    monkeypatch, capsys):
    """The closerollsofreig02grea case: 766 leaves read, 0 entries, exit 0."""
    code, out = _run(monkeypatch, tmp_path, leaves=766, parsed=0)
    assert code == 3, "a parse that returned nothing reported success"
    err = capsys.readouterr().err
    assert "766 leaves held text" in err, err
    assert "0 entries" in err


def test_a_healthy_parse_still_passes(fake_tesseract, tmp_path, monkeypatch):
    code, out = _run(monkeypatch, tmp_path, leaves=766, parsed=849)
    assert code == 0
    assert out.exists() and len(out.read_text().splitlines()) == 849


def test_nothing_read_at_all_says_so(fake_tesseract, tmp_path, monkeypatch, capsys):
    """No leaves and no entries is a different fault and needs a different fix."""
    code, _ = _run(monkeypatch, tmp_path, leaves=0, parsed=0)
    assert code == 3
    assert "nothing was read at all" in capsys.readouterr().err


def test_a_count_below_the_floor_is_refused(fake_tesseract, tmp_path, monkeypatch,
                                            capsys):
    """The quiet case: not zero, just far less than last time."""
    code, _ = _run(monkeypatch, tmp_path, leaves=766, parsed=12,
                   extra=("--min-entries", "424"))
    assert code == 3
    assert "below the floor" in capsys.readouterr().err


def test_the_floor_does_not_fire_when_the_count_holds(fake_tesseract, tmp_path,
                                                      monkeypatch):
    code, out = _run(monkeypatch, tmp_path, leaves=766, parsed=849,
                     extra=("--min-entries", "424"))
    assert code == 0
    assert out.exists()


def test_a_refused_parse_is_kept_but_not_where_the_job_reads_it(
        fake_tesseract, tmp_path, monkeypatch):
    """Marked, never deleted -- and never mistaken for good output.

    The nightly takes last night's count off out.jsonl as tonight's floor, so
    a refused parse must not overwrite it.
    """
    code, out = _run(monkeypatch, tmp_path, leaves=766, parsed=0)
    assert code == 3
    assert not out.exists(), "a refused parse overwrote the good output"
    rejected = out.with_suffix(out.suffix + ".rejected")
    assert rejected.exists(), "the evidence for the refusal was thrown away"


def test_a_leaf_that_was_read_is_counted_in_words_not_bytes(tmp_path):
    """The two questions a cached TSV answers are NOT the same question.

    "Is the cache warm" is answered by a file on disk, and `ocr_volume` uses
    that to decide whether to go to the network. "Did this leaf hold any
    words" is answered by counting them, and `leaves_with_text` uses that as
    the denominator for the guard. An attempt to give both one answer was
    reverted on 2026-09-22: Tesseract writes a header and a couple of empty
    rows when it reads nothing, which is 241 bytes, so a byte test would have
    reported 766 leaves of text for a volume that held none -- and that is the
    exact number the guard prints to say the PARSER is at fault.
    """
    ident = "testvol"
    cache = _cache_with_leaves(tmp_path, ident, 3)
    # what Tesseract leaves behind when it read nothing: a header, no words
    (cache / f"{ident}_leaf3.tsv").write_text(_TSV_HEADER + "\n")
    assert (cache / f"{ident}_leaf3.tsv").stat().st_size > 40, (
        "the empty-page fixture must be big enough to fool a byte test,"
        " or this proves nothing")
    assert ocr_tesseract.leaves_with_text(ident, str(cache)) == 3, (
        "a header-only TSV was counted as a leaf that held text")
    # and a leaf with a handful of words is not a page that was read
    (cache / f"{ident}_leaf4.tsv").write_text(_tsv(5))
    assert ocr_tesseract.leaves_with_text(ident, str(cache)) == 3
    # nothing on disk at all
    assert ocr_tesseract.leaves_with_text("nosuchvol", str(cache)) == 0
