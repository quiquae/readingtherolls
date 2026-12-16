"""A page's own head block reaches the reader.

Seven templates put what only they need (the map stylesheet, the chart
library) in `{% block head %}`. The base template lost the placeholder in
the September redesign and every chart went blank and every map lost its
stylesheet, with no error anywhere: a deferred script that is never written
into the page cannot fail. The base must render the block.
"""
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def test_base_renders_the_head_block():
    base = (TEMPLATES / "base.html").read_text()
    assert "{% block head %}" in base
    assert base.index("{% block head %}") < base.index("</head>")


def test_every_head_block_has_a_base_that_shows_it(client):
    """The chart page is the one that went blank: its chart library must be
    in the served page."""
    body = client.get("/viz").text
    assert "chart.umd.js" in body
