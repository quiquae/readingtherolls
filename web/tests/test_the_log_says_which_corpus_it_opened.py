"""A server that comes up on the wrong corpus must say so in its first line.

`resolve_db_path` falls back to `data/rolls.db` when ROLLS_DB is unset. On
the development machine that symlink points at a 0.68 GB build from
August, while production serves a 5.15 GB one, so a plain

    uvicorn web.app:app

comes up two months stale and logs nothing about it. On 2026-09-26 a fix
to the Mortimer family page was checked against that corpus for half an
hour: the page looked right, and it was the wrong page. /healthz has
carried entry_count all along, which only helps somebody who already
suspects.

So the boot line names the file and its size. Cheap, and it fails loudly
in the one place every start is recorded.
"""
from __future__ import annotations

import os

from web.config import Settings, resolve_db_path


def test_the_posture_line_names_the_corpus_file():
    line = Settings().posture()
    assert str(resolve_db_path()) in line, (
        "the startup banner does not say which corpus was opened, so a"
        f" server on a stale build looks exactly like a correct one: {line}")


def test_the_posture_line_gives_its_size():
    """The size is what makes a stale corpus obvious at a glance: 0.73GB
    where production is 5.15GB."""
    line = Settings().posture()
    assert "GB)" in line or "(MISSING)" in line, (
        f"no corpus size in the startup banner: {line}")


def test_a_missing_corpus_is_named_rather_than_crashing(monkeypatch, tmp_path):
    monkeypatch.setenv("ROLLS_DB", str(tmp_path / "not-there.db"))
    line = Settings().posture()
    assert "MISSING" in line, (
        f"a server pointed at a corpus that is not there said: {line}")
