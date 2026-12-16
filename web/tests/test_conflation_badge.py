"""Person page surfaces the conflation warning when the record is a split candidate.

Every number in that warning has to be a measurement of the entries the page is
showing. It used to be read off the splitter's stored evidence row, and that row
ages: on the served corpus it claimed 3,733 entries three inches above a counts
bar reading 3,032, put 59 entries in a decade the corpus now holds none in, and
said 3,628 of them fell after a death bound when the whole record has only 3,032
entries to draw on. The tests below therefore write a STALE row on purpose and
assert that none of it reaches the reader.
"""
import json
import re
import sqlite3

from starlette.testclient import TestClient

from etl.personsplit import ensure_schema
from web.tests.conftest import build_test_db, TEST_SECRET

# A candidacy written when the corpus was a different size: forty entries over
# ninety years, in decades the fixture's entries are nowhere near.
STALE = {"decades": {"1240": 5, "1320": 6}, "death_bound": "1300-01-01",
         "entries_after_death": 999}


def _flagged_db(tmp_path, name="conflation.db"):
    """The fixture, with Joan Sackville given entries in two clumps and flagged.

    The entries are real rows, so the decades the page prints, the silence
    between them and the count after the death bound can all be checked against
    the corpus rather than against the row that flagged her.
    """
    db = tmp_path / name
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    ensure_schema(conn)
    # Two clumps eighty years apart, both inside the reigns the fixture holds
    # (a year outside them is a misread numeral, not a decade she lived in, and
    # the index says so rather than setting it in the run). No one life covers
    # 1280 to 1362, which is the case the warning exists to make.
    years = [1280, 1281, 1282, 1360, 1361, 1362]
    conn.executemany(
        "INSERT INTO entries (id, slug, volume_id, roll_type_id, monarch_id,"
        " source_url, entry_date, year, date_confidence, entry_text, entry_order)"
        " VALUES (?, ?, 1, 1, 1, 'https://example.test/x', ?, ?, 'exact',"
        " 'Grant to Joan Sackville of the manor.', ?)",
        [(100 + i, f"joan-{y}", f"{y}-05-01", y, i)
         for i, y in enumerate(years)])
    conn.executemany(
        "INSERT INTO entry_persons (entry_id, person_id, confidence, method)"
        " VALUES (?, 1, 0.9, 'exact_string')",
        [(100 + i,) for i in range(len(years))])
    # The fixture already links her to one 1275 entry, so her attested span
    # starts there: the heading and this warning read the same two dates.
    conn.execute("UPDATE persons SET entry_count = ?, date_min = '1275-05-03',"
                 " date_max = ? WHERE id = 1",
                 (len(years) + 1, f"{years[-1]}-05-01"))
    conn.execute("INSERT INTO person_split_candidates (person_id, canonical_name,"
                 " n_entries, year_min, year_max, span, n_offices, n_relations,"
                 " evidence) VALUES (1,'Joan Sackville',40,1240,1330,90,0,0,?)",
                 (json.dumps(STALE),))
    conn.commit()
    conn.close()
    return db


def _client(db, monkeypatch):
    monkeypatch.setenv("ROLLS_DB", str(db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    return TestClient(create_app(), raise_server_exceptions=False)


def test_conflation_note_shown_for_split_candidate(tmp_path, monkeypatch):
    with _client(_flagged_db(tmp_path), monkeypatch) as c:
        body = c.get("/person/joan-sackville").text
        assert "May combine several people" in body
        # The span the entries actually cover (1275 to 1362), not the 90 the
        # stored row remembers, and the same two dates the heading prints.
        assert "87 years" in body
        # THE UNIT IS NOW A YEAR, NOT A DECADE. This asserted that each decade
        # was named ("1280s") and had its own link. Both went when the owner
        # asked for them to: "get rid of the weird decade bar things?? i'd
        # rather just have lines for the entries". A decade column drew a
        # boundary the rolls do not have; the plot is one line per year.
        #
        # WHAT THIS GUARDS IS UNCHANGED, and it is the reason it was written:
        # a canvas cannot be printed, read aloud, or found by an assertion. So
        # the years must still be IN the served HTML as text, and the entries
        # of a period must still be reachable without script.
        # WHAT THIS GUARDS IS UNCHANGED: the years must be readable without
        # sight, and a period's entries reachable without script. Both are now
        # done BETTER than the markup this used to assert. The clusters print
        # their span as visible text ("1275 to 1282"), where the old plot put
        # the year in a title= attribute only a hovering mouse could reach,
        # and each cluster is a plain link carrying the range, where this used
        # to look for form controls.
        assert re.search(r"1275\s*to\s*1282", body), \
            "the clusters no longer print their years as text"
        assert re.search(r"1360\s*to\s*1362", body), \
            "the second cluster no longer prints its years as text"
        assert re.search(r'href="[^"]*date_from=1275[^"]*date_to=1282', body), \
            "no plain link reaches the first cluster's entries"
        assert re.search(r'href="[^"]*date_from=1360[^"]*date_to=1362', body), \
            "no plain link reaches the second cluster's entries"
        # scoped to the warning: the generic "over time" card lower down the
        # page is a different thing, and is not what the owner objected to
        # The warning is a <details class="flag-chip"> now, not a
        # <section class="conflation">. Same warning, same rule: it must not
        # carry a decade chart or a canvas.
        m = re.search(r'<details class="flag-chip".*?</details>', body, re.S)
        assert m, "the conflation warning is no longer on the page at all"
        warning = m.group(0)
        assert "decade-chart" not in warning and "<canvas" not in warning
        # and the gap the histogram was drawn to show is measured, in words
        # The emphasis went; the fact did not. What matters is that the
        # gap is named with its length, not that it is bold.
        assert re.search(r"Nothing at all for\s*(<[^>]*>)?\s*80 years", body), \
            "the page no longer says how long the gap in the record is"


def test_the_warning_never_prints_a_stale_stored_number(tmp_path, monkeypatch):
    """The row that flagged her is a curator's queue entry, not a count.

    WHETHER she was flagged, and the editors' own evidence for it (a death read
    out of a "late ..." clause), are the row's to state. Every number beside
    them is measured here, so a stored row left behind by an older corpus can
    no longer put a figure on the page that the page itself contradicts.
    """
    with _client(_flagged_db(tmp_path, "stale.db"), monkeypatch) as c:
        body = c.get("/person/joan-sackville").text
        assert "90 years" not in body            # the row's span
        assert "1240s" not in body               # a decade with no entry in it
        assert "999 entries carry later dates" not in body   # more than she has
        # what IS taken from the row: that she was flagged, and the death bound
        # Case-insensitive: the sentence lost its preamble ("The rolls attest
        # a man of this name dead by ...") in the brevity pass, so the bound
        # now opens the sentence. What is asserted is that the bound is
        # printed, which is unchanged.
        assert "dead by 1300" in body.lower()
        # counted now, over the entries the page is showing
        assert "3 entries carry later dates" in body


def test_no_conflation_note_when_not_flagged(tmp_path, monkeypatch):
    db = tmp_path / "clean.db"
    build_test_db(db)
    with _client(db, monkeypatch) as c:
        assert "May combine several people" not in c.get("/person/joan-sackville").text
