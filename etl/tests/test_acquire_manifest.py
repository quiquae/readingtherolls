"""A manifest that is missing is not a manifest that is empty.

`data/aalt/texts/` is excluded by .gitignore and its `manifest.json` files are
tracked inside it anyway, so in a sparse checkout they are tracked and not
materialised. `load_manifest` used to answer "{}" for an absent file, the next
`save_manifest` wrote only what that run had fetched, and the record of every
volume already in the directory was gone. It happened: one Wayback run replaced
the Calendar of Patent Rolls manifest's 58 archive.org entries with its own 15,
while all 73 text files sat in the folder untouched.
"""
import json

import pytest

from etl.aalt import acquire


def test_an_empty_directory_still_has_an_empty_manifest(tmp_path):
    """A first run must not be made to fail by the guard."""
    assert acquire.load_manifest(tmp_path / "nothing_here") == {}
    (tmp_path / "fresh").mkdir()
    assert acquire.load_manifest(tmp_path / "fresh") == {}


def test_a_manifest_is_read_when_it_is_there(tmp_path):
    (tmp_path / "manifest.json").write_text(json.dumps({"a.txt": {"bytes": 3}}),
                                            encoding="utf-8")
    (tmp_path / "a.txt").write_text("abc", encoding="utf-8")
    assert acquire.load_manifest(tmp_path) == {"a.txt": {"bytes": 3}}


def test_volumes_without_a_manifest_stop_the_run(tmp_path):
    """The case that lost 58 records: text on disk, manifest not materialised."""
    (tmp_path / "calendarofpatent01grea.txt").write_text("a book", encoding="utf-8")
    with pytest.raises(SystemExit) as err:
        acquire.load_manifest(tmp_path)
    # the message has to name the file and the way back, or it is just a crash
    assert "manifest.json" in str(err.value)
    assert "git checkout" in str(err.value)
