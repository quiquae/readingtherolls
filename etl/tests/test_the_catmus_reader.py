"""The four things `scripts/catmus_read.py` exists to get right.

Each cost an hour to find on 27 November and each would be silently undone by
an ordinary-looking edit, so each is pinned here. No network, no kraken.

1. **kraken runs in BATCHES.** The two Rotuli Litterarum Clausarum volumes are
   the Record Commission folios, 6,385 x 10,641 px (68 Mpx, 7.7 MB a page),
   against 1,500 x 2,500 for `india.history.resource.90772`. One kraken process
   writes about 10 of them and then reports "Failed processing <leaf>: 1" for
   EVERY page after -- 268 consecutive failures measured, while the small-page
   volumes finished 627 of 627 and 358 of 358 in the same run. The failing page
   is not bad: leaf 36 (6,832 x 10,689) writes fine alone in a fresh process.
2. **`-I` is repeated per file.** It takes one glob (`-I, --batch-input TEXT`),
   so `kraken -I f1 f2 f3` makes click read the rest as COMMANDS ("Error: No
   such command '<leaf>.jpg'", exit 2) and writes nothing. `-I f1 -I f2` works.
3. **kraken's stderr is kept.** Sent to DEVNULL, the run printed
   `DONE: 1,876 of 3,012` and said nothing about 1,136 missing pages.
4. **A cached page is counted by SIZE, not by its name existing.** `fetch`
   only counts a page converted above 2,000 bytes, so counting filenames made
   a volume of failed conversions read as fully cached and never re-fetched.

And a blank page is still a page: 7 leaves of 90772 and 90775 are 438 bytes in
the Archive's zip -- valid JPEG2000, 1500 x 2500, compressing to almost nothing
because the page is uniform -- which `sips` refuses ("Cannot extract image from
file. Error 13") and PIL converts to 44 KB. While they stayed unconverted
`cached < stated` never cleared and both volumes read as incomplete for ever.
"""
from __future__ import annotations

import ast
import importlib.util
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "scripts", "catmus_read.py")


def _src() -> str:
    return open(SCRIPT, encoding="utf-8").read()


def _fn(name: str) -> str:
    """One function's source, docstring excluded, so prose cannot satisfy a test."""
    tree = ast.parse(_src())
    for n in ast.walk(tree):
        if isinstance(n, ast.FunctionDef) and n.name == name:
            body = list(n.body)
            if (body and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                body = body[1:]
            return "\n".join(ast.unparse(st) for st in body)
    raise AssertionError(f"{name} is gone from {SCRIPT}")


def _mod():
    spec = importlib.util.spec_from_file_location("catmus_read", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_the_batch_is_small_enough_for_a_sixty_eight_megapixel_folio():
    m = _mod()
    assert hasattr(m, "BATCH"), "the batch size is inline again"
    assert 1 <= m.BATCH <= 10, (
        f"BATCH is {m.BATCH}. One kraken process writes about 10 of the 68 Mpx"
        " folios and then fails EVERY page after (268 running, measured 27"
        " November); 12 lost the last two of every batch.")
    assert "range(0, len(todo), BATCH)" in _fn("read"), (
        "read() no longer walks its pages in batches, so one kraken takes the"
        " whole volume and stops partway")


def test_kraken_is_given_one_minus_I_per_file():
    body = _fn("read")
    assert "'-I', f" in body or '"-I", f' in body, (
        "the -I flag is not repeated per file. `-I f1 f2 f3` makes click read"
        " the rest as commands (exit 2) and writes nothing.")
    assert "'-I', *chunk" not in body and '"-I", *chunk' not in body, (
        "the file list is splatted after one -I again: that is the exit-2 form")


def test_krakens_output_is_kept_not_discarded():
    body = _fn("read")
    assert "DEVNULL" not in body, (
        "kraken's output goes to DEVNULL again. With it discarded the run"
        " printed DONE and said nothing about 1,136 missing pages.")
    assert "_kraken.log" in body, "kraken's output is not written anywhere"


def test_a_short_batch_says_so():
    """Silence must not look like success."""
    body = _fn("read")
    assert "wrote" in body and "len(chunk)" in body, (
        "a batch that writes fewer pages than it was given says nothing")


def test_a_cached_page_is_counted_by_its_size():
    body = _fn("cached")
    assert "getsize" in body, (
        "cached() counts filenames again. `fetch` only counts a page converted"
        " above 2,000 bytes, so a volume of failed conversions would read as"
        " fully cached and never be re-fetched.")


def test_sips_refusing_a_blank_page_is_not_the_end_of_it():
    body = _fn("fetch")
    assert "PIL" in body or "Image" in body, (
        "there is no fallback for a page `sips` refuses. 7 leaves of 90772 and"
        " 90775 are 438-byte blank JPEG2000s that sips cannot read and PIL"
        " converts; while unconverted, `cached < stated` never clears.")


def test_an_absent_cache_is_a_sentence_not_a_traceback():
    src = _src()
    assert "no page cache at" in src, (
        "an absent cache raises FileNotFoundError instead of saying where it"
        " looked. `data/` is not code, so a worktree holds none.")
    assert "ROLLS_TESS_CACHE" in src and "CATMUS_OUT" in src, (
        "the cache and output paths are not overridable, so this cannot run"
        " anywhere but the main checkout")


def test_the_model_path_is_the_one_on_disk():
    m = _mod()
    assert "10.5281_zenodo" not in m.MODEL, (
        "the model path is built from the DOI again; the htrmopo store names"
        " each model's directory with a UUID and the DOI path does not exist")
    if not os.path.exists(m.MODEL):
        pytest.skip("the CATMuS model is not on this machine")
