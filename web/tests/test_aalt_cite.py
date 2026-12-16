"""A citation is read the way it is printed, and anything unreadable is refused
(web/aalt/cite.py)."""
import pytest

from web.aalt.cite import canonical, format_tna, parse_citation


@pytest.mark.parametrize("text,want", [
    ("KB 27/477, m. 58d", ("KB27", "477", None, 58, True)),
    ("KB 27/477, rot. 58d", ("KB27", "477", None, 58, True)),
    ("kb27 477 58d", ("KB27", "477", None, 58, True)),
    ("TNA, KB 27/477, rot. 58 dorse", ("KB27", "477", None, 58, True)),
    ("KB27/477 Rex m. 20", ("KB27", "477", "Rex", 20, False)),
    ("CP40/647 m 13", ("CP40", "647", None, 13, False)),
    ("CP 40/1000, m. 354d", ("CP40", "1000", None, 354, True)),
    ("CP40/885a m. 3", ("CP40", "885A", None, 3, False)),
    ("KB27/477", ("KB27", "477", None, None, False)),
])
def test_parse(text, want):
    c = parse_citation(text)
    assert (c.series, c.piece, c.section, c.membrane, c.dorse) == want


@pytest.mark.parametrize("text", ["", "hello", "m. 58d", "KB27/477 m. 58d and more",
                                  "KB27/477 d"])
def test_refuses_what_it_cannot_read(text):
    assert parse_citation(text) is None


def test_format_tna():
    assert format_tna(parse_citation("kb27 477 rex 20d")) == "KB 27/477, Rex m. 20d"
    assert format_tna(parse_citation("KB27/477")) == "KB 27/477"


def test_canonical():
    assert canonical(parse_citation("KB 27/477, rot. 58d")) == "KB27/477 m.58d"
    assert canonical(parse_citation("KB27/477 m. 58d e1")) == "KB27/477 m.58d e1"
