"""The volume page names who made the volume.

On 9 November 2026 a fingerprint of the calendars found that the loudest
difference between neighbouring volumes was the scan, not the editor, and
nothing on the site said which scan, copy or editor a volume came from.
scripts/volume_hands.py writes data/aalt/volume_hands.csv, web/hands.py reads
it, and the volume page shows it. These fail if the page stops showing it, or
shows the section with nothing in it.
"""
from __future__ import annotations

import csv

import pytest

from web import hands

FIXTURE_VOLUME = "patent/edw1_vol1"
SECTION = 'class="volume-hands"'


@pytest.fixture
def hands_file(tmp_path, monkeypatch):
    def use(rows):
        path = tmp_path / hands.HANDS_CSV
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["volume_code", *hands.SHOWN],
                               lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        monkeypatch.setattr(hands, "hands_path", lambda db_path: str(path))
        hands._rows.cache_clear()
    yield use
    hands._rows.cache_clear()


def test_the_page_names_the_hands(client, hands_file):
    hands_file([{"volume_code": FIXTURE_VOLUME, "copy_date": "1902",
                 "scanned_by": "University of Michigan",
                 "credited_to": "H. C. Maxwell Lyte; J. L. Kirby",
                 "text_by": "E. G. Atkinson", "index_by": "R. F. Isaacson"}])
    html = client.get(f"/volume/{FIXTURE_VOLUME}").text
    assert SECTION in html
    for fact in ("E. G. Atkinson", "R. F. Isaacson", "H. C. Maxwell Lyte, J. L. Kirby",
                 "1902", "University of Michigan"):
        assert fact in html, fact


def test_no_section_when_nothing_is_known(client, hands_file):
    hands_file([{"volume_code": FIXTURE_VOLUME, **{k: "" for k in hands.SHOWN}}])
    assert SECTION not in client.get(f"/volume/{FIXTURE_VOLUME}").text


def test_an_unlisted_volume_has_no_hands(hands_file):
    hands_file([])
    assert hands.volume_hands("/nowhere/corpus.db", "patent/none") is None


def test_the_shipped_file_reads():
    """The file the code ships with parses, and every row names a volume."""
    path = hands.hands_path("/nowhere/corpus.db")
    if not path:
        pytest.skip("no data/aalt/volume_hands.csv in this checkout")
    rows = hands._rows(path)
    assert rows and all(code for code in rows)
