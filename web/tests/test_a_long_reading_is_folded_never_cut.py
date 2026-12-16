"""A reading too long for a page is FOLDED. Not one character is withheld.

WHAT HAPPENED. The longest reading in the corpus is 597,337 characters and
the entry page rendered it 885,990 pixels tall at 390px -- 301,541 at 1280.
That is not a page; a scroll bar cannot represent it and no reader can use
it. 692 entries of 584,660 are over 10,000 characters and 34 are over
100,000.

WHY A FOLD AND NOT A TRUNCATION. Fidelity to the actual rolls is the
governing aim of this project, and a reading is the thing it exists to
publish. Cutting one to fit a screen would be answering a presentation
problem by destroying evidence -- and it would do it invisibly, because a
truncated reading looks exactly like a short one. So the whole text is in
the document and only the VIEW is folded, by CSS max-height, opened with a
checkbox so it works with JavaScript off and unfolded entirely for print.

WHAT THIS PINS, in the order it matters:

  NOTHING IS LOST. The served HTML of the longest entry contains its last
  words as well as its first. This is the assertion that must never be
  relaxed, and it is checked on the real page rather than on the template.

  THE FOLD IS THERE when it is needed and ABSENT when it is not. A reader of
  the other 99.88% should never meet a control they did not need.

  THE THRESHOLD IS MEASURED. 10,000 characters against a median of 287 and a
  99th percentile of 3,135. If the corpus shifts under it, the count of
  affected entries moves and this says so.
"""
from __future__ import annotations

import pytest

FOLD_AT = 10000


# A READING TOO LONG FOR A PAGE, built here rather than in conftest.
#
# The shared fixture is one session-scoped corpus of five entries, and a
# great many tests count those five or insert an entry of their own with the
# next id. Adding a sixth there broke nine of them -- four on a UNIQUE
# constraint and one on `assert 6 == 5` -- so this file builds its own copy
# instead. The cost is one extra database per run; the alternative is a
# fixture every other test has to be told about.
#
# Real Calendar phrasing, so the page renders as it would in life, and it
# ends distinctly so a test can prove the tail survived.
LONG_SLUG = "close-edw3-vol10-fold"
LONG_TEXT = (
    "To the sheriff of York. Order to cause proclamation to be made that no "
    "man shall take the king's victuals without payment, and to certify the "
    "king thereof under his seal. " * 120
) + "AND THE LAST WORDS OF THIS ENROLMENT."


@pytest.fixture(scope="module")
def long_db(db_path, tmp_path_factory):
    """A copy of the standard fixture corpus, plus one enormous reading.

    A COPY, not the original: db_path is session-scoped and shared, and
    writing to it would leak the extra entry into every other test in the
    run -- which is exactly what happened when this lived in conftest.
    """
    import shutil
    import sqlite3
    p = tmp_path_factory.mktemp("folddb") / "fold.db"
    shutil.copy(db_path, p)
    con = sqlite3.connect(p)
    con.execute(
        "INSERT INTO entries (id, slug, volume_id, roll_type_id, monarch_id,"
        " membrane, source, source_url, raw_date_text, entry_date,"
        " date_confidence, year, month, regnal_year, location_id,"
        " raw_location_text, entry_text, entry_order)"
        " VALUES (900, ?, 2, 2, 2, '12d', 'ref',"
        "  'https://reference.example.org/test/fold',"
        "  '1354-02-09', '1354-02-09', 'inferred', 1354, 2, 28, 1,"
        "  'Westminster', ?, 900)", (LONG_SLUG, LONG_TEXT))
    con.commit()
    con.close()
    return p


@pytest.fixture()
def client(long_db, monkeypatch):
    """The app serving the corpus that holds the long reading."""
    from starlette.testclient import TestClient
    monkeypatch.setenv("ROLLS_DB", str(long_db))
    monkeypatch.setenv("APP_SECRET", "test-secret-for-the-fold-checks-only")
    monkeypatch.setenv("SHOW_CITATIONS", "1")
    monkeypatch.setenv("ADMIN_TOKEN", "test-admin-token")
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


@pytest.fixture()
def db(long_db):
    """The same corpus the client is serving, read-only."""
    from etl.db import connect
    conn = connect(str(long_db), readonly=True)
    try:
        yield conn
    finally:
        conn.close()


def _longest(conn):
    return conn.execute(
        "SELECT slug, entry_text FROM entries"
        " ORDER BY length(entry_text) DESC LIMIT 1").fetchone()


def _short(conn):
    """An ordinary entry: anything comfortably under the fold.

    The range was 200-900 and the fixture's entries are 100-140, so this
    skipped and the "no fold on an ordinary page" half of the guard never
    ran once. The real corpus's median is 287."""
    return conn.execute(
        "SELECT slug FROM entries WHERE length(entry_text) BETWEEN 40 AND ?"
        " ORDER BY length(entry_text) DESC LIMIT 1", (FOLD_AT - 1,)).fetchone()


def test_the_whole_reading_is_in_the_page(client, db):
    """The rule this project is built on, asserted on what is served."""
    row = _longest(db)
    if not row or len(row["entry_text"]) <= FOLD_AT:
        pytest.skip("this corpus holds no reading long enough to fold")
    html = client.get(f"/entry/{row['slug']}").text
    # ESCAPED THE WAY THE TEMPLATE ESCAPES IT. The first version of this
    # searched the raw text and failed on an apostrophe: the page renders
    # "king&#39;s" and the corpus stores "king's", so a needle containing one
    # can never be found and the test reported a missing reading that was
    # present in full. markupsafe is what Jinja uses, so it produces the same
    # entities rather than html.escape's &#x27;.
    from markupsafe import escape
    text = row["entry_text"]
    assert str(escape(text[:120])) in html, (
        "the beginning of the reading is not on the page")
    tail = str(escape(text[-120:].strip()))
    assert tail and tail in html, (
        f"the END of a {len(text):,}-character reading is missing from the "
        "page. A fold hides; it must never cut.")


def test_a_long_reading_offers_a_way_to_open_it(client, db):
    row = _longest(db)
    if not row or len(row["entry_text"]) <= FOLD_AT:
        pytest.skip("no reading long enough to fold")
    html = client.get(f"/entry/{row['slug']}").text
    assert 'class="reading reading--folded"' in html, (
        "a reading over the threshold is not folded")
    assert 'for="unfold-reading"' in html, (
        "the reading is folded with no control to open it, which is worse "
        "than not folding it")
    assert 'id="unfold-reading"' in html, "the checkbox that opens it is gone"


def test_an_ordinary_reading_is_not_folded(client, db):
    row = _short(db)
    if not row:
        pytest.skip("no ordinary-length entry in this corpus")
    html = client.get(f"/entry/{row['slug']}").text
    assert "reading--folded" not in html, (
        "an ordinary entry is being folded; the threshold is wrong")
    assert "unfold-reading" not in html


def test_the_threshold_is_where_the_corpus_says():
    """The numbers the choice was made on, so a shift in them is visible.

    ASKED OF THE REAL CORPUS, not the fixture. The fixture holds six entries
    and one of them is deliberately enormous, so measuring the proportion
    there says 16.67% and means nothing.
    """
    import os
    import pathlib
    real = pathlib.Path(__file__).resolve().parents[2] / "data" / "rolls_public_demo.db"
    if not os.path.exists(real):
        pytest.skip("the served corpus is not beside this checkout")
    from etl.db import connect
    conn = connect(str(real), readonly=True)
    n = conn.execute("SELECT count(*) FROM entries").fetchone()[0]
    over = conn.execute("SELECT count(*) FROM entries"
                        " WHERE length(entry_text) > ?", (FOLD_AT,)).fetchone()[0]
    conn.close()
    assert over / max(n, 1) < 0.01, (
        f"{over:,} of {n:,} entries ({100*over/n:.2f}%) are over {FOLD_AT:,} "
        "characters. The fold was chosen to touch a fraction of a percent; at "
        "this rate it is a feature of the site rather than an exception and "
        "the threshold should be re-argued.")


def test_print_is_never_folded():
    """A printed page has no control to click."""
    import pathlib
    css = (pathlib.Path(__file__).resolve().parents[2]
           / "web" / "static" / "css" / "site.css").read_text(encoding="utf-8")
    i = css.find("@media print")
    while i != -1:
        block = css[i:i + 400]
        if "reading--folded" in block and "max-height: none" in block:
            return
        i = css.find("@media print", i + 1)
    pytest.fail("no print rule unfolds .reading--folded; a reader printing a "
                "long entry would get a page cut off mid-sentence")
