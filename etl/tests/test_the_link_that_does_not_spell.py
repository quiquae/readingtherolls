"""`etl.placelink --relink`: a written place leaves a location it does not spell.

The corpus linked the written place `Yer` to Wye (Kent) through its variant
record, so all 7 entries reading `Yer` sat there; and when `etl.collapsedday
--places` gave `patent-ia_calendarpatentr01britgoog-01278` the reading its
page has in printed order, `Yer`, it followed the same link and moved a right
act from York to Kent. The 830 cached leaves of CPR 1327-30, where all 7
were read, hold two `Yer` tokens, and both print `York.` on the scan (leaf
163 and leaf 333, read 2026-10-07). The
fixture is that shape: York and Wye, the variant `Yer` on Wye, three entries
reading `Yer` linked through it, one a later pass linked elsewhere, and the
place ledger's row for the act it moved.
"""
import csv
import hashlib
import sqlite3

import pytest

from etl import placelink, refile

BECAUSE = "every Yer. the cache holds prints York. on the scan"


def corpus(path, variants=True) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, canonical_name TEXT,"
        " latitude REAL, entry_count INTEGER);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " raw_location_text TEXT, location_id INTEGER);"
        "INSERT INTO locations VALUES (9, 'York', 53.96, 0), (31, 'Wye', 51.18, 0),"
        " (14, 'Westminster', 51.5, 0);"
        "INSERT INTO entries VALUES"
        " (1, 'act-1278', 'Yer', 31),"
        " (2, 'act-2966', 'Yer', 31),"
        " (3, 'act-2970', 'Yer', 31),"
        " (4, 'act-moved', 'Yer', 14),"
        " (5, 'act-york', 'Yor', 9),"
        " (6, 'act-wye', 'Wye', 31);")
    if variants:
        conn.executescript(
            "CREATE TABLE location_variants (id INTEGER PRIMARY KEY,"
            " location_id INTEGER NOT NULL, variant_name TEXT NOT NULL,"
            " frequency INTEGER DEFAULT 1, source TEXT);"
            "INSERT INTO location_variants VALUES (49418, 31, 'Yer', 7, NULL),"
            " (33896, 9, 'Yor', 18, NULL), (40000, 31, 'Wye', 76, NULL);")
    conn.commit()
    return conn


def digest(conn) -> str:
    h = hashlib.sha256()
    for table in ("entries", "location_variants"):
        for row in conn.execute(f"SELECT * FROM {table} ORDER BY id"):
            h.update(repr(tuple(row)).encode())
    return h.hexdigest()


def links(conn) -> dict:
    return dict(conn.execute("SELECT slug, location_id FROM entries"))


def test_the_variant_and_every_entry_linked_through_it_move_together(tmp_path):
    conn = corpus(tmp_path / "c.db")
    before = digest(conn)
    ledger = str(tmp_path / "relinks.csv")
    cells, got = placelink.relink_proposals(conn, "Yer", 9, BECAUSE)
    assert {(c["table"], c["slug"]) for c in cells} == {
        ("location_variants", "Yer"), ("entries", "act-1278"),
        ("entries", "act-2966"), ("entries", "act-2970")}
    # an entry reading `Yer` that a later pass linked elsewhere is no entry
    # of this link, and is named rather than swept along
    assert got["left"] == [("act-moved", 14)]
    assert all(BECAUSE in c["why"] and "'Wye' (31)" in c["why"] for c in cells)
    assert placelink.apply_relink(conn, cells, ledger) == 4
    assert links(conn) == {"act-1278": 9, "act-2966": 9, "act-2970": 9,
                           "act-moved": 14, "act-york": 9, "act-wye": 31}
    assert conn.execute("SELECT location_id FROM location_variants WHERE"
                        " variant_name='Yer'").fetchone() == (9,)
    rows = list(csv.DictReader(open(ledger)))
    assert {r["status"] for r in rows} == {"acted"}
    assert {r["proposed_by"] for r in rows} == {placelink.RELINKER}
    # again: the variant now names York, so there is nothing to move
    again, _ = placelink.relink_proposals(conn, "Yer", 9, BECAUSE)
    assert again == []
    assert placelink.relinks_held(conn, ledger)["written"] == sorted(
        ["Yer", "act-1278", "act-2966", "act-2970"])
    n, left = placelink.revert_relinks(conn, ledger)
    assert (n, left) == (4, [])
    assert digest(conn) == before


def test_a_reading_that_spells_its_link_is_not_this_repair(tmp_path):
    conn = corpus(tmp_path / "c.db")
    with pytest.raises(placelink.NotThisRepair, match="spells 'Wye'"):
        placelink.relink_proposals(conn, "Wye", 9, BECAUSE)


@pytest.mark.parametrize("reading,rows,says", [
    # no variant row is a reading linked nowhere
    # (`test_a_reading_linked_nowhere.py`), and one nothing reads is refused
    ("Yerk", 0, "no variant row carries 'Yerk' and no entry reads it"),
    ("Yer", 2, "2 variant rows carry")])
def test_a_reading_needs_exactly_one_variant_row(tmp_path, reading, rows,
                                                 says):
    conn = corpus(tmp_path / "c.db")
    if rows == 2:
        conn.execute("INSERT INTO location_variants VALUES"
                     " (49419, 14, 'Yer', 1, NULL)")
    with pytest.raises(placelink.NotThisRepair, match=says):
        placelink.relink_proposals(conn, reading, 9, BECAUSE)


def test_no_target_and_no_evidence_are_refused(tmp_path):
    conn = corpus(tmp_path / "c.db")
    with pytest.raises(placelink.NotThisRepair, match="no location 99"):
        placelink.relink_proposals(conn, "Yer", 99, BECAUSE)
    with pytest.raises(placelink.NotThisRepair, match="--because"):
        placelink.relink_proposals(conn, "Yer", 9, "  ")


def test_a_second_relink_keeps_the_first_ones_rows(tmp_path):
    """Without `keep`, `write_cells` withdraws every `proposed` row a run does
    not propose, so relinking a second reading would withdraw the first's
    rows left `proposed` by a revert."""
    conn = corpus(tmp_path / "c.db")
    conn.execute("INSERT INTO location_variants VALUES (50000, 31, 'Yerk', 1,"
                 " NULL)")
    conn.execute("INSERT INTO entries VALUES (7, 'act-yerk', 'Yerk', 31)")
    ledger = str(tmp_path / "relinks.csv")
    cells, _ = placelink.relink_proposals(conn, "Yer", 9, BECAUSE)
    placelink.apply_relink(conn, cells, ledger)
    placelink.revert_relinks(conn, ledger)        # Yer's rows are `proposed`
    cells, _ = placelink.relink_proposals(conn, "Yerk", 9, BECAUSE)
    placelink.apply_relink(conn, cells, ledger)
    status = {r["slug"]: r["status"] for r in csv.DictReader(open(ledger))}
    assert status["act-yerk"] == "acted"
    assert {status[s] for s in ("Yer", "act-1278", "act-2966")} == {"proposed"}


def test_the_relink_ledger_is_later_than_the_place_ledger():
    """A relink writes over a link `etl.collapsedday --places` wrote, so the
    place ledger must read it as written over, not as a rebuild that put the
    old value back: its gate fails on that."""
    assert placelink.RELINK_LEDGER in refile.LATER_LEDGERS


def test_a_place_written_then_relinked_still_counts_as_written(tmp_path):
    """The served shape: the place pass moved act-1278 from York (9) to Wye
    (31) with the reading `Yer`, and the relink moves it back to York, its
    place ledger's own `old`. Without the relink ledger as a later ledger the
    place ledger reads the act as unwritten, and `etl.verify` fails it with a
    remedy (`--places --apply`) that cannot clear it."""
    conn = corpus(tmp_path / "c.db")
    conn.execute("UPDATE entries SET raw_location_text='Yer', location_id=31"
                 " WHERE slug='act-1278'")
    places = str(tmp_path / "places.csv")
    refile.save_day_ledger([
        dict(refile._row("entries", 1, "act-1278", "raw_location_text",
                         "Yor", "Yer", "printed in order"),
             status="acted", proposed_by="etl.collapsedday --places"),
        dict(refile._row("entries", 1, "act-1278", "location_id", 9, 31,
                         "printed in order"),
             status="acted", proposed_by="etl.collapsedday --places")],
        places)
    relinks = str(tmp_path / "relinks.csv")
    cells, _ = placelink.relink_proposals(conn, "Yer", 9, BECAUSE)
    placelink.apply_relink(conn, cells, relinks)
    assert refile.entries_held(conn, places, later=())["unwritten"] == [
        "act-1278"]
    held = refile.entries_held(conn, places, later=(relinks,))
    assert held["written"] == ["act-1278"]
    assert held["written_over"] == ["act-1278"]


def test_a_later_ledger_is_asked_only_about_the_asking_ledgers_cells(tmp_path):
    """The relink ledger holds a `location_variants` row. A corpus with no
    such table (every fixture of the earlier passes) must still be able to
    ask its own ledger, so a later ledger's row about another cell is never
    looked up."""
    with_variants = corpus(tmp_path / "a.db")
    relinks = str(tmp_path / "relinks.csv")
    cells, _ = placelink.relink_proposals(with_variants, "Yer", 9, BECAUSE)
    placelink.apply_relink(with_variants, cells, relinks)
    bare = corpus(tmp_path / "b.db", variants=False)
    mine = str(tmp_path / "mine.csv")
    refile.save_day_ledger([dict(
        refile._row("entries", 5, "act-york", "location_id", 14, 9, "x"),
        status="acted")], mine)
    held = refile.entries_held(bare, mine, later=(relinks,))
    assert held["written"] == ["act-york"]


def test_the_command_writes_nothing_without_apply(tmp_path):
    path = tmp_path / "c.db"
    conn = corpus(path)
    before = digest(conn)
    conn.close()
    ledger = str(tmp_path / "relinks.csv")
    argv = [str(path), "--relink", "Yer", "--to", "9", "--because", BECAUSE,
            "--ledger", ledger]
    assert placelink.main(argv) == 0
    assert digest(sqlite3.connect(path)) == before
    assert placelink.main(argv + ["--apply"]) == 0
    assert links(sqlite3.connect(path))["act-1278"] == 9
    assert placelink.main([str(path), "--relink", "Yer"]) == 2
    assert placelink.main([str(path), "--revert", "--apply"]) == 2
    assert placelink.main([str(path), "--relink", "Wye", "--to", "9",
                           "--because", BECAUSE, "--ledger", ledger,
                           "--apply"]) == 1
    assert placelink.main([str(path), "--revert", "--ledger", ledger]) == 0
    assert digest(sqlite3.connect(path)) == before


# ------------------- what the independent review of 2026-10-07 found unpinned

def test_a_relinks_flags_without_relink_run_nothing(tmp_path):
    """The review's footgun: `--to 9 --because ... --apply` with `--relink`
    forgotten fell through to the whole link pass and re-linked every place
    in the corpus, exit 0. A relink's own flags without it are refused."""
    path = tmp_path / "c.db"
    conn = corpus(path)
    before = digest(conn)
    conn.close()
    ledger = str(tmp_path / "relinks.csv")
    for argv in (["--to", "9", "--because", BECAUSE, "--ledger", ledger,
                  "--apply"],
                 ["--to", "9", "--apply"],
                 ["--because", BECAUSE, "--apply"],
                 ["--ledger", ledger, "--apply"],
                 ["--revert", "--to", "9", "--ledger", ledger],
                 ["--revert", "--because", BECAUSE, "--ledger", ledger]):
        assert placelink.main([str(path)] + argv) == 2, argv
    assert digest(sqlite3.connect(path)) == before


def test_revert_with_apply_is_refused_with_a_ledger_it_could_revert(tmp_path):
    """`--revert --apply` was refused only by accident in the first test: the
    default ledger did not exist, so the revert failed for that reason. With
    a ledger it could revert, the guard is what refuses it."""
    path = tmp_path / "c.db"
    conn = corpus(path)
    conn.close()
    ledger = str(tmp_path / "relinks.csv")
    assert placelink.main([str(path), "--relink", "Yer", "--to", "9",
                           "--because", BECAUSE, "--ledger", ledger,
                           "--apply"]) == 0
    relinked = links(sqlite3.connect(path))
    assert placelink.main([str(path), "--revert", "--apply",
                           "--ledger", ledger]) == 2
    assert placelink.main([str(path), "--revert", "--relink", "Yer",
                           "--ledger", ledger]) == 2
    assert links(sqlite3.connect(path)) == relinked


def test_the_report_opens_the_corpus_read_only(tmp_path, monkeypatch):
    """The report is run on the served corpus to see what a relink would
    move; it must not be able to write it."""
    path = tmp_path / "c.db"
    corpus(path).close()
    opened = []
    real = placelink.db_connect

    def spy(db, readonly=False):
        opened.append(readonly)
        return real(db, readonly=readonly)
    monkeypatch.setattr(placelink, "db_connect", spy)
    argv = [str(path), "--relink", "Yer", "--to", "9", "--because", BECAUSE,
            "--ledger", str(tmp_path / "relinks.csv")]
    assert placelink.main(argv) == 0
    assert opened == [True]
    assert placelink.main(argv + ["--apply"]) == 0
    assert opened == [True, False]


def test_only_the_exact_reading_moves(tmp_path):
    """The scans read `Yer.` and nothing else, so an entry reading another
    case of it is not moved on their evidence, even linked to the same place
    (none does on the served corpus of 2026-10-08)."""
    conn = corpus(tmp_path / "c.db")
    conn.execute("INSERT INTO entries VALUES (8, 'act-lower', 'yer', 31)")
    cells, _ = placelink.relink_proposals(conn, "Yer", 9, BECAUSE)
    assert "act-lower" not in {c["slug"] for c in cells}
    assert len(cells) == 4


def _gate(conn, ledger, monkeypatch):
    from etl import verify
    monkeypatch.setattr(placelink, "RELINK_LEDGER", ledger)
    ck = verify.Checks()
    verify.check_no_relinked_place_has_come_undone(conn, ck)
    return ck.results[-1]


def test_the_gate_fails_a_relink_a_rebuild_undid(tmp_path, monkeypatch):
    """No pass re-derives a relink, so the gate is all that sees a re-link
    over the old variants send `Yer` back to Kent: PASS with no ledger and
    after the relink, FAIL when a row holds the old link again, WARN when a
    later pass moved it to a third place."""
    conn = corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "relinks.csv")
    status, _, detail = _gate(conn, ledger, monkeypatch)
    assert status == "PASS" and "nothing was relinked" in detail
    cells, _ = placelink.relink_proposals(conn, "Yer", 9, BECAUSE)
    placelink.apply_relink(conn, cells, ledger)
    status, _, detail = _gate(conn, ledger, monkeypatch)
    assert status == "PASS" and "all 4 rows" in detail
    conn.execute("UPDATE entries SET location_id=31 WHERE slug='act-2966'")
    conn.commit()
    status, _, detail = _gate(conn, ledger, monkeypatch)
    assert status == "FAIL" and "act-2966" in detail
    conn.execute("UPDATE entries SET location_id=14 WHERE slug='act-2966'")
    conn.commit()
    status, _, detail = _gate(conn, ledger, monkeypatch)
    assert status == "WARN" and "act-2966" in detail


def test_the_held_back_ledger_asks_the_relink_ledger_only_about_its_cells(
        tmp_path, monkeypatch):
    """`regnalmisread.undone` passes its own cells to `_written_over`. The
    relink ledger holds a `location_variants` row, and the corpus the held
    back ledger is asked of need not have that table (none of its fixtures
    do): asked about every later row, it raises."""
    from etl import regnalmisread as rm
    relinks = str(tmp_path / "relinks.csv")
    with_variants = corpus(tmp_path / "a.db")
    cells, _ = placelink.relink_proposals(with_variants, "Yer", 9, BECAUSE)
    placelink.apply_relink(with_variants, cells, relinks)
    conn = sqlite3.connect(tmp_path / "held.db")
    conn.executescript(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " entry_date TEXT, year INTEGER, regnal_year INTEGER,"
        " date_confidence TEXT, raw_date_text TEXT, leaf INTEGER);"
        "INSERT INTO entries VALUES (1, 'a', '1442-03-23', 1442, 20,"
        " 'inferred', 'March 23', 5);")
    conn.commit()
    row = {"status": "acted", "slug": "a", "new_entry_date": "1442-03-23",
           "new_year": "1442", "new_regnal_year": "20",
           "new_date_confidence": "inferred", "raw_date_text": "March 23",
           "leaf": "5"}
    monkeypatch.setattr(refile, "LATER_LEDGERS", (relinks,))
    assert rm.undone(conn, [row]) == (1, [])


# ------------------------------- what the review of 2026-10-08 found

def test_undoing_the_place_pass_first_leaves_the_act_at_its_own_reading(
        tmp_path):
    """The review's wrong order. The place pass gave act-1278 `Yer` (and
    Wye); the relink moved `Yer` to York; then `--places --revert` put the
    act's own reading `Yor` back, its link already York. The relink's
    revert then put Wye back on it, so `Yor` sat in Kent. An entry no
    longer reading a spelling the ledger relinked is now left, by name."""
    conn = corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "relinks.csv")
    cells, _ = placelink.relink_proposals(conn, "Yer", 9, BECAUSE)
    placelink.apply_relink(conn, cells, ledger)
    conn.execute("UPDATE entries SET raw_location_text='Yor'"
                 " WHERE slug='act-1278'")      # the place pass undone
    conn.commit()
    n, left = placelink.revert_relinks(conn, ledger)
    assert n == 3                               # the variant and two acts
    assert len(left) == 1 and "act-1278" in left[0] and "'Yor'" in left[0]
    assert links(conn) == {"act-1278": 9, "act-2966": 31, "act-2970": 31,
                           "act-moved": 14, "act-york": 9, "act-wye": 31}
    status = {r["slug"]: r["status"] for r in csv.DictReader(open(ledger))}
    assert status["act-1278"] == "acted" and status["act-2966"] == "proposed"


def test_a_spelling_on_two_variant_rows_fails_the_gate_and_refuses_revert(
        tmp_path, monkeypatch):
    """The review's second: a rebuild re-mints `Yer` on Wye beside the
    relinked row. `_holds` reads a spelling on two rows as absent, so the
    gate passed and the revert put the entries back and left the variant
    on York, silently."""
    conn = corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "relinks.csv")
    cells, _ = placelink.relink_proposals(conn, "Yer", 9, BECAUSE)
    placelink.apply_relink(conn, cells, ledger)
    conn.execute("INSERT INTO location_variants VALUES (49500, 31, 'Yer', 7,"
                 " NULL)")
    conn.commit()
    status, _, detail = _gate(conn, ledger, monkeypatch)
    assert status == "FAIL" and "'Yer' 2 rows" in detail
    before = digest(conn)
    with pytest.raises(RuntimeError, match="2 variant rows carry 'Yer'"):
        placelink.revert_relinks(conn, ledger)
    assert digest(conn) == before
    conn.execute("DELETE FROM location_variants WHERE variant_name='Yer'")
    conn.commit()
    status, _, detail = _gate(conn, ledger, monkeypatch)
    assert status == "WARN" and "'Yer'" in detail


# `Ashbourn`, the second relink (2026-10-08): the whole link pass folded it
# into Sherburn by `misreading_of`, and after the relink one
# `link_places --apply` on a clone sent all 9 entries back. The fixture is
# that shape: a grounded Sherburn the link pass trusts, an unplaced
# Ashbourne, and nine entries reading `Ashbourn` linked to Sherburn through
# their variant row.
ASH = "every Ashbourn. prints Ashbourn. beside its own day on the scan"


def ashbourn(path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " canonical_name TEXT, county TEXT, latitude REAL, longitude REAL,"
        " geocoding_source TEXT, geocoding_confidence REAL,"
        " entry_count INTEGER DEFAULT 0);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " raw_location_text TEXT, location_id INTEGER);"
        "CREATE TABLE location_variants (id INTEGER PRIMARY KEY,"
        " location_id INTEGER NOT NULL, variant_name TEXT NOT NULL,"
        " frequency INTEGER DEFAULT 1, source TEXT,"
        " UNIQUE(location_id, variant_name));"
        "INSERT INTO locations VALUES"
        " (692, 'sherburn', 'Sherburn', 'Yorkshire', 54.18, -0.53,"
        "  'os_gazetteer', 0.9, 0),"
        " (3800, 'ashborn-in-the-peak', 'Ashborn-in- The-Peak', NULL, NULL,"
        "  NULL, 'none', 0.0, 0);"
        "INSERT INTO location_variants VALUES (718, 692, 'Sherburn', 30, NULL),"
        " (35200, 692, 'Ashbourn', 9, NULL),"
        " (36422, 3800, 'Ashborn-in- the-Peak', 10, NULL);")
    conn.executemany("INSERT INTO entries (slug, raw_location_text,"
                     " location_id) VALUES (?,?,?)",
                     [(f"sher-{i}", "Sherburn", 692) for i in range(50)]
                     + [(f"ash-{i}", "Ashbourn", 692) for i in range(9)]
                     + [(f"peak-{i}", "Ashborn-in- the-Peak", 3800)
                        for i in range(10)])
    conn.commit()
    return conn


def where(conn, reading) -> set:
    return {r[0] for r in conn.execute("SELECT location_id FROM entries"
                                       " WHERE raw_location_text=?", (reading,))}


def test_the_link_pass_folds_ashbourn_into_sherburn_without_a_relink(tmp_path):
    """The control: without it the test below would pass on a fixture the
    link pass never folds."""
    conn = ashbourn(tmp_path / "c.db")
    conn.execute("UPDATE location_variants SET location_id=3800 WHERE id=35200")
    conn.execute("UPDATE entries SET location_id=3800"
                 " WHERE raw_location_text='Ashbourn'")
    placelink.link_places(conn, None, apply=True, quiet=True,
                          relinks=str(tmp_path / "none.csv"))
    assert where(conn, "Ashbourn") == {692}


def test_the_link_pass_follows_a_relink_rather_than_folding_it_back(tmp_path):
    conn = ashbourn(tmp_path / "c.db")
    ledger = str(tmp_path / "relinks.csv")
    cells, _ = placelink.relink_proposals(conn, "Ashbourn", 3800, ASH)
    assert placelink.apply_relink(conn, cells, ledger) == 10
    assert placelink.relinked_spellings(conn, ledger) == {
        "Ashbourn": (692, 3800)}
    placelink.link_places(conn, None, apply=True, quiet=True, relinks=ledger)
    assert where(conn, "Ashbourn") == {3800}
    assert where(conn, "Sherburn") == {692}
    # no second `Ashbourn` row minted on Sherburn, which would leave the
    # relink unrepeatable and its revert refused
    assert conn.execute("SELECT location_id FROM location_variants WHERE"
                        " variant_name='Ashbourn'").fetchall() == [(3800,)]
    assert placelink.relinks_held(conn, ledger)["unwritten"] == []


def test_a_reverted_relink_pins_nothing(tmp_path):
    """The pin is read off the corpus, not the ledger's status: once the
    variant row is back where it was, the link pass decides as before."""
    conn = ashbourn(tmp_path / "c.db")
    ledger = str(tmp_path / "relinks.csv")
    cells, _ = placelink.relink_proposals(conn, "Ashbourn", 3800, ASH)
    placelink.apply_relink(conn, cells, ledger)
    placelink.revert_relinks(conn, ledger)
    assert placelink.relinked_spellings(conn, ledger) == {}
    placelink.link_places(conn, None, apply=True, quiet=True, relinks=ledger)
    assert where(conn, "Ashbourn") == {692}


@pytest.mark.parametrize("other", [692, 4000])
def test_a_spelling_on_two_variant_rows_pins_nothing(tmp_path, other):
    """A rebuild that re-mints the old row beside the relinked one leaves
    the corpus unable to say which link holds (the gate fails it); the pin
    must not pick whichever row an unordered read returns first (the
    independent review of 2026-10-08, a surviving mutation). The read
    follows the UNIQUE(location_id, variant_name) index, so the second row
    goes on either side of 3800."""
    conn = ashbourn(tmp_path / "c.db")
    conn.execute("INSERT INTO locations (id, slug, canonical_name)"
                 " VALUES (4000, 'elsewhere', 'Elsewhere')")
    ledger = str(tmp_path / "relinks.csv")
    cells, _ = placelink.relink_proposals(conn, "Ashbourn", 3800, ASH)
    placelink.apply_relink(conn, cells, ledger)
    conn.execute("INSERT INTO location_variants (location_id, variant_name)"
                 " VALUES (?, 'Ashbourn')", (other,))
    assert placelink.relinked_spellings(conn, ledger) == {}


def test_the_pin_follows_only_the_reading_the_relink_judged(tmp_path):
    """Keyed by the spelling as written and the places the relink knew: an
    entry it left linked elsewhere, and a punctuated twin it never read,
    are not swept to its target (the review of 2026-10-08 swept `Yer.`,
    `yer` and a left entry to York when the pin was keyed by the
    normalised key); an entry reading it and linked nowhere follows it."""
    conn = ashbourn(tmp_path / "c.db")
    conn.execute("INSERT INTO locations (id, slug, canonical_name)"
                 " VALUES (4000, 'elsewhere', 'Elsewhere')")
    conn.executemany("INSERT INTO entries (slug, raw_location_text,"
                     " location_id) VALUES (?,?,?)",
                     [("left", "Ashbourn", 4000), ("twin", "Ashbourn.", 692),
                      ("loose", "Ashbourn", None)])
    ledger = str(tmp_path / "relinks.csv")
    cells, got = placelink.relink_proposals(conn, "Ashbourn", 3800, ASH)
    assert ("left", 4000) in got["left"]
    placelink.apply_relink(conn, cells, ledger)
    placelink.link_places(conn, None, apply=True, quiet=True, relinks=ledger)
    at = dict(conn.execute("SELECT slug, location_id FROM entries"))
    assert {at[f"ash-{i}"] for i in range(9)} == {3800}
    assert at["loose"] == 3800
    assert at["left"] != 3800 and at["twin"] != 3800


def test_a_withdrawn_row_and_a_corpus_with_no_variants_pin_nothing(tmp_path):
    conn = ashbourn(tmp_path / "c.db")
    ledger = str(tmp_path / "relinks.csv")
    cells, _ = placelink.relink_proposals(conn, "Ashbourn", 3800, ASH)
    placelink.apply_relink(conn, cells, ledger)
    bare = sqlite3.connect(tmp_path / "bare.db")
    bare.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY)")
    assert placelink.relinked_spellings(bare, ledger) == {}
    rows = list(csv.DictReader(open(ledger, newline="")))
    for r in rows:
        r["status"] = "withdrawn"
    with open(ledger, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    assert placelink.relinked_spellings(conn, ledger) == {}


def test_a_variant_row_a_later_pass_moved_on_pins_nothing(tmp_path):
    """At the ledger's `new`, not merely away from its `old`: a row a
    later pass moved to a third place is no relink this pass can follow."""
    conn = ashbourn(tmp_path / "c.db")
    conn.execute("INSERT INTO locations (id, slug, canonical_name)"
                 " VALUES (4000, 'elsewhere', 'Elsewhere')")
    ledger = str(tmp_path / "relinks.csv")
    cells, _ = placelink.relink_proposals(conn, "Ashbourn", 3800, ASH)
    placelink.apply_relink(conn, cells, ledger)
    conn.execute("UPDATE location_variants SET location_id=4000"
                 " WHERE variant_name='Ashbourn'")
    assert placelink.relinked_spellings(conn, ledger) == {}
