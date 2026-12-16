"""A harvest that cannot read its index files writes nothing, and says so.

`etl.indexrefs` reads two sources: the index files under
`REF/indexes` (tracked, 363 files) and the persisted `printed_index`. It
skipped the first, silently, wherever the directory was not there, and its
default is a path relative to where it is run, so any working directory but
a checkout's root skipped it. Measured on the served corpus, 2026-11-08,
with this rule: the index files read, 97,315 rows, the served table row for
row, ids included; skipped, 74,865, so 22,450 pairs were gone and 16,238
more held a lower `n_seen`, the count the families layer's two-volume test
reads. It printed a summary and exited 0, and `etl.verify`'s layer gate
asks only that the table has rows. A file it could not read (`chmod`, a
broken link, iCloud's `EDEADLK`) was skipped the same way.

So a directory that is not there, holds no index file, or holds one that
cannot be read is refused before the corpus is opened, and a harvest of the
printed indexes alone has to be asked for by name (`--without-indexes`).
"""
from __future__ import annotations

import os
import sqlite3

import pytest

from etl import indexrefs

SEEN = ("Sabrichesworth", "Sawbridgeworth")      # in printed_index
FILED = ("Salvagius", "Sauvage")                 # in an index file


def _corpus(path):
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE printed_index (headword TEXT, see TEXT,"
                 " see_also TEXT)")
    conn.execute("INSERT INTO printed_index VALUES (?, ?, '[]')", SEEN)
    conn.commit()
    conn.close()
    indexrefs.main([str(path), "--without-indexes", "--quiet"])
    return _pairs(path)


def _pairs(path):
    conn = sqlite3.connect(path)
    try:
        return sorted(conn.execute(
            "SELECT source_name, target_name FROM name_xrefs"))
    finally:
        conn.close()


def _index_dir(tmp_path):
    d = tmp_path / "indexes"
    d.mkdir()
    (d / "volume1.txt").write_text(f"{FILED[0]}. See {FILED[1]}.\n")
    return d


def test_both_sources_are_read_where_the_index_files_are(tmp_path):
    db = tmp_path / "rolls.db"
    assert _corpus(db) == [SEEN]
    assert indexrefs.main([str(db), "--indexes", str(_index_dir(tmp_path)),
                           "--quiet"]) == 0
    assert _pairs(db) == sorted([SEEN, FILED])


def test_a_directory_that_is_not_there_is_refused(tmp_path, capsys):
    db = tmp_path / "rolls.db"
    before = _corpus(db)
    assert indexrefs.main([str(db), "--indexes",
                           str(tmp_path / "nowhere")]) == 2
    assert _pairs(db) == before
    err = capsys.readouterr().err
    assert "no index directory" in err and "Nothing written" in err


def test_the_default_directory_is_asked_for_where_it_is_run(
        tmp_path, monkeypatch):
    db = tmp_path / "rolls.db"
    before = _corpus(db)
    monkeypatch.chdir(tmp_path)          # no REF/indexes here
    assert indexrefs.main([str(db)]) == 2
    assert _pairs(db) == before


def test_a_directory_that_holds_no_index_file_is_refused(tmp_path, capsys):
    db = tmp_path / "rolls.db"
    before = _corpus(db)
    empty = tmp_path / "empty"
    empty.mkdir()
    (empty / "notes.md").write_text("not an index\n")
    assert indexrefs.main([str(db), "--indexes", str(empty)]) == 2
    assert _pairs(db) == before
    assert "holds no index file" in capsys.readouterr().err


@pytest.mark.parametrize("damage", ["unreadable", "broken link"])
def test_an_index_file_that_cannot_be_read_is_refused(tmp_path, capsys,
                                                      damage):
    db = tmp_path / "rolls.db"
    before = _corpus(db)
    d = _index_dir(tmp_path)
    bad = d / "volume2.txt"
    if damage == "unreadable":
        bad.write_text("Sabrichesworth. See Sawbridgeworth.\n")
        bad.chmod(0)
        if os.access(bad, os.R_OK):          # a root user reads anything
            pytest.skip("this user can read a file with no permissions")
    else:
        bad.symlink_to(tmp_path / "gone.txt")
    try:
        assert indexrefs.main([str(db), "--indexes", str(d), "--quiet"]) == 2
    finally:
        if damage == "unreadable":
            bad.chmod(0o644)
    assert _pairs(db) == before
    err = capsys.readouterr().err
    assert "could not read" in err and "Nothing written" in err


def test_a_refusal_to_read_does_not_create_the_corpus(tmp_path):
    d = _index_dir(tmp_path)
    (d / "volume2.txt").symlink_to(tmp_path / "gone.txt")
    db = tmp_path / "not-yet.db"
    assert indexrefs.main([str(db), "--indexes", str(d)]) == 2
    assert not db.exists()


def test_the_printed_indexes_alone_must_be_asked_for(tmp_path):
    db = tmp_path / "rolls.db"
    _corpus(db)
    assert indexrefs.main([str(db), "--indexes", str(_index_dir(tmp_path)),
                           "--quiet"]) == 0
    assert indexrefs.main([str(db), "--without-indexes", "--quiet"]) == 0
    assert _pairs(db) == [SEEN]


def test_asking_for_both_is_refused(tmp_path):
    db = tmp_path / "rolls.db"
    _corpus(db)
    d = _index_dir(tmp_path)
    assert indexrefs.main([str(db), "--indexes", str(d),
                           "--without-indexes"]) == 2
    assert _pairs(db) == [SEEN]


def test_a_refusal_does_not_create_the_corpus(tmp_path):
    db = tmp_path / "not-yet.db"
    assert indexrefs.main([str(db), "--indexes",
                           str(tmp_path / "nowhere")]) == 2
    assert not db.exists()


@pytest.mark.parametrize("argv", [["--help"], ["-h"]])
def test_help_writes_nothing(tmp_path, monkeypatch, argv):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as e:
        indexrefs.main(argv)
    assert e.value.code == 0
    assert list(tmp_path.iterdir()) == []
