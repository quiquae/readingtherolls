"""Two readings of one writ name each other. The link used to run ONE WAY.

WHAT HAPPENED. 92,327 entries (15.8% of the corpus) are a second scan of a
writ this site already holds, and `entry_standing` named the twin only when
`is_primary` was 0. So the second reading pointed at the copy the site counts
and the canonical page -- the page a reader lands on, cites, and finds in a
search -- said nothing at all. The owner found it herself, on
/entry/papal-ia_calendarofentrie02lond-02797, which prints "CJoyne" where its
twin prints "Cloyne": a word one scan got wrong and the other got right, on
the cited page, with nothing pointing at the reading that has it.

WHY A LINK YOU CANNOT WALK BACK IS THE BUG. Both readings stand (decision 1:
a duplicate is marked and collapsed at view time, never deleted), so the
facts are symmetric and the page was not. A test that fetched each page on
its own would have passed: each said something true. What proves it is
FOLLOWING the link and asking the destination to point back.

WHAT THIS PINS:

  BOTH PAGES NAME THE OTHER, proved by walking the link in both directions on
  rendered pages, not by reading the template.

  THE DIFFERING WORDS ARE NAMED, so a reader can see whether it is worth
  looking, and in both directions: each page states its own word first.

  A READING WITH NO TWIN SAYS NOTHING. 400,006 entries have no second scan
  and must not meet a control they did not need.

  AT MOST TWO READINGS SHARE A STABLE ID. `the_other_reading` fetches one
  row, so a group of three would make the page pick one and silently stop
  telling the truth. Measured on the served corpus: 92,327 groups of two,
  400,006 of one, 0 of three.
"""
from __future__ import annotations

import re
import shutil
import sqlite3

import pytest

# ONE WORD APART, and a real Calendar sentence either side of it so the page
# renders as it would in life. The pair is the owner's own: a capital C read
# as "CJ", which is what this whole ledger is about.
KEPT_SLUG = "close-edw3-vol10-twin-kept"
SECOND_SLUG = "close-edw3-vol10-twin-second"
_SENTENCE = ("To the bishop of {0}. Order to cause the tenths lately granted"
             " by the clergy to be levied and paid to the king's clerk.")
KEPT_TEXT = _SENTENCE.format("CJoyne")
SECOND_TEXT = _SENTENCE.format("Cloyne")
# A SECOND PAIR, one word apart by a word one scan DROPS: no word is read for
# another, and the two still differ, so the page must not call it agreement.
DROPPED_KEPT = "close-edw3-vol10-twin-dropped-kept"
DROPPED_SECOND = "close-edw3-vol10-twin-dropped-second"
DROPPED_TEXT = KEPT_TEXT.replace("lately granted", "granted")


@pytest.fixture(scope="module")
def twin_db(db_path, tmp_path_factory):
    """The fixture corpus plus two readings of one writ, one word apart.

    Its own copy: `conftest.corpus_with_a_duplicate` marks two of the shared
    entries a pair, and their texts are unrelated, so it cannot say anything
    about WHICH word the two scans disagree on.
    """
    p = tmp_path_factory.mktemp("twindb") / "twin.db"
    shutil.copy(db_path, p)
    con = sqlite3.connect(p)
    con.executescript("""
        CREATE TABLE IF NOT EXISTS entry_identity (
          entry_id    INTEGER PRIMARY KEY REFERENCES entries(id),
          stable_id   TEXT NOT NULL,
          form        TEXT NOT NULL CHECK (form IN ('pinned','unpinned')),
          is_primary  INTEGER NOT NULL DEFAULT 1,
          fingerprint TEXT NOT NULL
        );
    """)
    for eid, slug, text in ((910, KEPT_SLUG, KEPT_TEXT),
                            (911, SECOND_SLUG, SECOND_TEXT),
                            (912, DROPPED_KEPT, KEPT_TEXT),
                            (913, DROPPED_SECOND, DROPPED_TEXT)):
        con.execute(
            "INSERT INTO entries (id, slug, volume_id, roll_type_id,"
            " monarch_id, membrane, source, source_url, raw_date_text,"
            " entry_date, date_confidence, year, month, regnal_year,"
            " location_id, raw_location_text, entry_text, entry_order)"
            " VALUES (?, ?, 2, 2, 2, '12d', 'ref',"
            "  'https://reference.example.org/test/twin',"
            "  '1354-02-09', '1354-02-09', 'inferred', 1354, 2, 28, 1,"
            "  'Westminster', ?, ?)", (eid, slug, text, eid))
    con.execute("INSERT OR REPLACE INTO entry_identity VALUES"
                " (910, 'twin-grp', 'pinned', 1, 'twin-fp')")
    con.execute("INSERT OR REPLACE INTO entry_identity VALUES"
                " (911, 'twin-grp', 'pinned', 0, 'twin-fp')")
    con.execute("INSERT OR REPLACE INTO entry_identity VALUES"
                " (912, 'twin-grp-2', 'pinned', 1, 'twin-fp-2')")
    con.execute("INSERT OR REPLACE INTO entry_identity VALUES"
                " (913, 'twin-grp-2', 'pinned', 0, 'twin-fp-2')")
    con.commit()
    con.close()
    return p


@pytest.fixture()
def client(twin_db, monkeypatch):
    from starlette.testclient import TestClient
    monkeypatch.setenv("ROLLS_DB", str(twin_db))
    monkeypatch.setenv("APP_SECRET", "test-secret-for-the-twin-checks-only")
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


# INSIDE THE CAVEAT, not anywhere on the page. The fixture's two readings
# are adjacent in entry_order, so prev/next navigation links them already:
# asking the whole page whether it links the twin was green against the
# one-way code, which is a test passing for the wrong reason.
def _caveats(html: str) -> str:
    return " ".join(re.findall(r'<p class="caveat">.*?</p>', html, re.S))


def _links_to(html: str, slug: str) -> bool:
    return f'href="/entry/{slug}"' in _caveats(html)


def _words(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


# ------------------------------------------------- the link runs both ways ---

def test_the_kept_reading_names_its_second_scan(client):
    """The page a reader LANDS on says a second scan exists, and links it.

    This is the assertion the owner's report was about, and the one that was
    false: before this, the canonical page named nothing.
    """
    page = client.get(f"/entry/{KEPT_SLUG}")
    assert page.status_code == 200
    assert _links_to(page.text, SECOND_SLUG), (
        "the kept reading does not link its second scan -- the one-way link")
    assert "scanned twice" in _words(page.text)


def test_the_second_reading_names_the_kept_one(client):
    page = client.get(f"/entry/{SECOND_SLUG}")
    assert page.status_code == 200
    assert _links_to(page.text, KEPT_SLUG)


def test_the_link_can_be_walked_back(client):
    """Follow it, and ask the destination to point back.

    Each page on its own said something true while the pair was broken, so
    this is the shape of check that could have caught it.
    """
    for here, there in ((KEPT_SLUG, SECOND_SLUG), (SECOND_SLUG, KEPT_SLUG)):
        out = client.get(f"/entry/{here}")
        assert _links_to(out.text, there), f"{here} does not link {there}"
        back = client.get(f"/entry/{there}")
        assert back.status_code == 200
        assert _links_to(back.text, here), (
            f"{there} is reachable from {here} and does not link back")


# ---------------------------------------------- and says where they differ ---

def test_each_page_names_the_word_the_other_reads(client):
    """"Cloyne for CJoyne" on one page and the reverse on the other.

    Each page states the OTHER scan's word first, because that is the one the
    reader does not already have in front of them.
    """
    kept = _words(client.get(f"/entry/{KEPT_SLUG}").text)
    second = _words(client.get(f"/entry/{SECOND_SLUG}").text)
    assert "Cloyne for CJoyne" in kept, kept[:400]
    assert "CJoyne for Cloyne" in second, second[:400]


def test_a_reading_with_no_twin_says_nothing(client):
    """400,006 entries have no second scan and must meet no control for one."""
    slug = client.get("/entry/close-edw3-vol10-twin-kept")  # warm the app
    assert slug.status_code == 200
    other = client.get("/entry/" + _any_untwinned_slug(client))
    text = _words(other.text)
    assert "scanned twice" not in text
    assert "Read the other scan" not in text


def _any_untwinned_slug(client) -> str:
    """A slug from the fixture corpus that is in no identity group."""
    import os
    con = sqlite3.connect(f"file:{os.environ['ROLLS_DB']}?mode=ro", uri=True)
    row = con.execute(
        "SELECT slug FROM entries WHERE id NOT IN"
        " (SELECT entry_id FROM entry_identity) LIMIT 1").fetchone()
    con.close()
    assert row, "the fixture has no entry without a twin"
    return row[0]


# ------------------------------------------- the assumption, on the corpus ---

@pytest.fixture(scope="module")
def served_corpus():
    """The corpus the site serves, read-only, or a skip that says so."""
    from pathlib import Path
    p = Path(__file__).resolve().parents[2] / "data" / "rolls_current.db"
    if not p.exists():
        pytest.skip(f"no served corpus at {p}: this check saw nothing")
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    yield con
    con.close()


def test_at_most_two_readings_share_a_stable_id(served_corpus):
    """One fetched row is the whole truth only while no group holds three."""
    sizes = dict(served_corpus.execute(
        "SELECT n, count(*) FROM (SELECT count(*) n FROM entry_identity"
        " GROUP BY stable_id) GROUP BY n").fetchall())
    assert sizes, "entry_identity is empty: this check saw nothing"
    print(f"identity groups by size: {sizes}")
    assert max(sizes) <= 2, (
        f"a stable_id names {max(sizes)} readings; the entry page fetches one"
        f" of them and would stop telling the truth: {sizes}")


# --------------------------------- "word for word" only where it is true ---

def test_a_dropped_word_is_not_called_agreement(client):
    """24,642 pairs that differ name no one-for-one word (2026-11-06), and the
    first version told every one of their canonical pages "The two agree word
    for word". A word one scan drops is the commonest of them (8,894)."""
    kept = _words(client.get(f"/entry/{DROPPED_KEPT}").text)
    assert "scanned twice" in kept
    assert "agree word for word" not in kept, kept[:600]
    assert "differ in words this page does not list" in kept, kept[:600]


def _pair(a_text, b_text):
    """A tiny corpus of one pair: entry 1 the primary reading, 2 the second."""
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " entry_text TEXT);"
        "CREATE TABLE entry_identity (entry_id INTEGER PRIMARY KEY,"
        " stable_id TEXT, is_primary INTEGER);")
    con.execute("INSERT INTO entries VALUES (1, 'kept', ?)", (a_text,))
    con.execute("INSERT INTO entries VALUES (2, 'second', ?)", (b_text,))
    con.execute("INSERT INTO entry_identity VALUES (1, 'g', 1)")
    con.execute("INSERT INTO entry_identity VALUES (2, 'g', 0)")
    return con


# The real pair `close-ia_closerollsreign00britgoog-00435` and its twin
# `close-ia_closerollsofreig03grea-00420`, whose opening each scan reads
# differently: SequenceMatcher aligned from the first finds no one-for-one
# word, and aligned from the second finds `ionore` for `honorem`.
_ASYM_A = ("Iie.i\\ De placitu infra honorem de BerchanisteiV . \u2014 Mandatum est"
           " Roberto de Lexinton' quod, expedito itinere suo in comitatu"
           " Hertford', si aliquo modo possit, in propria persona accedat"
           " usque Berchamsted' ad placita corone et alia placita que summonita"
           " sunt coram justiciariis regis itinerantibus infra honorem de"
           " Berchamested', placitanda et terminanda.")
_ASYM_B = ("Be.r. I)e placitis infra ]ionore))i de Be)-chamsted\\ \u2014 Mandatum est"
           " Roberto de Lexinton' quod, expedito itinere suo in comitatu"
           " Hertford', si aliquo modo possit, in propria persona accedat"
           " usque Berchamsted' ad placita corone et alia placita que summonita"
           " sunt coram justiciariis regis itinerantibus infra honorem de"
           " Berchamested', placitanda et terminanda.")


def test_both_pages_of_a_pair_name_the_same_words():
    """ONE alignment per pair, primary first, turned round on the second page.

    SequenceMatcher is not symmetric, and 85 of the 92,327 pairs named
    different words on their two pages while each page aligned from its own
    side. The order is the ledger's (`etl.twinwords.propose` reads the
    primary first), so the page and the ledger name the same words too.
    """
    from etl.twinwords import disagreements
    from web.reading import the_other_reading
    assert (list(disagreements(_ASYM_A, _ASYM_B))
            != [(b, a) for a, b in disagreements(_ASYM_B, _ASYM_A)]), (
        "this pair no longer shows the asymmetry it was chosen for")
    con = _pair(_ASYM_A, _ASYM_B)
    kept = the_other_reading(con, 1, _ASYM_A)
    second = the_other_reading(con, 2, _ASYM_B)
    seen_kept = [(d["mine"], d["theirs"]) for d in kept["differences"]]
    seen_second = [(d["theirs"], d["mine"]) for d in second["differences"]]
    assert seen_kept == seen_second, (seen_kept, seen_second)
    assert seen_kept == list(disagreements(_ASYM_A, _ASYM_B))


def test_what_the_page_may_claim_where_no_word_is_listed():
    from web.reading import the_other_reading
    text = "To the bishop of Cloyne. Order to pay 40l. to John."
    cases = {
        "nothing": text.replace(" Order", "  Order"),   # spacing only
        "marks": text.replace("40l.", "402.").replace("Cloyne.", "Cloyne,"),
        "words": text.replace("Order to pay", "Order to pay over"),
    }
    for want, other in cases.items():
        got = the_other_reading(_pair(text, other), 1, text)
        assert got["differences"] == [], (want, got)
        assert got["differs"] == want, (want, got)
    # and a pair with a word to name says no more than its words
    got = the_other_reading(_pair(text, text.replace("Cloyne", "CJoyne")), 1,
                            text)
    assert got["differences"] == [{"mine": "Cloyne", "theirs": "CJoyne"}]
    assert got["differs"] is None


def test_the_sentences_do_not_run_together(client):
    """A whitespace-stripping comment once joined "kept." to the next word."""
    kept = _words(client.get(f"/entry/{KEPT_SLUG}").text)
    assert "kept.The" not in kept and "kept. The other scan reads" in kept, (
        kept[:600])
    second = _words(client.get(f"/entry/{SECOND_SLUG}").text)
    assert "holds.The" not in second and "holds. The copy" in second, (
        second[:600])


def test_the_second_page_names_who_reads_what():
    """"It reads CJoyne for Cloyne" on the page that reads Cloyne read as the
    page speaking, backwards. The subject is named on both pages."""
    from web.reading import the_other_reading
    text = "To the bishop of Cloyne. Order to pay 40l. to John."
    con = _pair(text.replace("Cloyne", "CJoyne"), text)
    assert the_other_reading(con, 1, text.replace("Cloyne", "CJoyne"))[
        "sentence"] == "The other scan reads Cloyne for CJoyne."
    assert the_other_reading(con, 2, text)["sentence"] == (
        "The copy this site counts reads CJoyne for Cloyne.")


def test_a_listed_word_does_not_read_as_the_whole_difference():
    """12,301 pairs with one to four listed words differ beyond them too
    (the review of 2026-11-06); a list that stops there reads as complete."""
    from web.reading import the_other_reading
    text = "To the bishop of Cloyne. Order to pay 40l. to John."
    cases = {
        None: text.replace("Cloyne", "CJoyne"),
        "words": text.replace("Cloyne", "CJoyne").replace("pay", "pay over"),
        "marks": text.replace("Cloyne", "CJoyne").replace("40l.", "402."),
    }
    for want, other in cases.items():
        got = the_other_reading(_pair(text, other), 1, text)
        assert got["differences"] == [{"mine": "Cloyne", "theirs": "CJoyne"}]
        assert got["also"] == want, (want, got)
    said = the_other_reading(_pair(text, cases["words"]), 1, text)["sentence"]
    assert said == ("The other scan reads CJoyne for Cloyne. The two also"
                    " differ in words this page does not list."), said
    # each one word between common ones: six ADJACENT words are one 6:6 run,
    # which is not one for one and lists nothing
    many = text + " " + " and ".join(f"w{c}ord" for c in "abcdef")
    them = text + " " + " and ".join(f"w{c}orb" for c in "abcdef")
    said = the_other_reading(_pair(many, them), 1, many)["sentence"]
    assert said.startswith("The other scan reads 6 words differently, among"
                           " them "), said
