"""What `etl.placelink --relink ... --only` leaves is recorded, and the link
pass leaves it nowhere.

On 2026-10-24 a relink from nowhere named two of the five entries reading
`Ashbourn-in- the-Peak` (`-01982`, `-01984`, beside `Ashbourn-in- /
the-Peak.` on leaf 348) and left three: the second copy's `-01952`, six acts
in one entry opening beside `Aug. 27. Kingscliffe.`, and the memoranda
`-01985` and `-01953`, beside no margin. The report was the only record of
that, and the link pass decides an entry it has no record of. Its
independent review (F2) gave 3800 a point under its own name and the pass
folded the reading into it by `misreading_of`, `index-silent`, and linked
all five. The fixture is that probe's shape.
"""
import csv
import hashlib
import os
import sqlite3

import pytest

from etl import placelink

READING = "Ashbourn-in- the-Peak"
TO = 3800
SCANS = ("leaf 348 prints Sept. 3. / Ashbourn-in- / the-Peak. beside the"
         " recognizances and Sept. 4. beside the order to William de Clynton")
A, B = "close-01982", "close-01984"
OTHERS = ["close-01985", "close2-01952", "close2-01953"]


@pytest.fixture(autouse=True)
def _scratch_ledgers(tmp_path, monkeypatch):
    """Every default ledger points at a scratch file, so a guard that
    regresses cannot write the tracked ones."""
    for name in ("RELINK_LEDGER", "PLACE_LEDGER", "LEFT_LEDGER",
                 "PLACED_LEDGER"):
        monkeypatch.setattr(placelink, name,
                            str(tmp_path / f"tracked_{name.lower()}.csv"))


def corpus(path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " canonical_name TEXT NOT NULL, county TEXT, latitude REAL,"
        " longitude REAL, geocoding_source TEXT, geocoding_confidence REAL,"
        " entry_count INTEGER DEFAULT 0, display_name TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " raw_location_text TEXT, location_id INTEGER);"
        "CREATE TABLE location_variants (id INTEGER PRIMARY KEY,"
        " location_id INTEGER NOT NULL, variant_name TEXT NOT NULL,"
        " frequency INTEGER DEFAULT 1, source TEXT,"
        " UNIQUE(location_id, variant_name));"
        "INSERT INTO locations (id, slug, canonical_name, entry_count) VALUES"
        " (3800, 'ashborn-in-the-peak', 'Ashborn-in- The-Peak', 0),"
        " (692, 'sherburn', 'Sherburn', 0),"
        " (4000, 'kingscliffe', 'Kingscliffe', 0);"
        "INSERT INTO location_variants VALUES (35200, 3800, 'Ashbourn', 9,"
        " NULL);")
    # 3800 as the review's probe built it from the journal: its own name's
    # readings, and the 9 `Ashbourn` entries relinked there on 2026-10-08
    conn.executemany("INSERT INTO entries (slug, raw_location_text,"
                     " location_id) VALUES (?, ?, ?)",
                     [(f"own-{i}", "Ashborn-in- The-Peak", TO)
                      for i in range(10)]
                     + [(f"ash-{i}", "Ashbourn", TO) for i in range(9)]
                     + [(s, READING, None) for s in [A, B] + OTHERS])
    placelink.recount(conn)
    conn.commit()
    return conn


def grounded(conn) -> None:
    """What `TODO.md`'s next item does: 3800 given a point, after the
    relink's companions recounted it."""
    placelink.recount(conn)
    conn.execute("UPDATE locations SET latitude=53.016, longitude=-1.733,"
                 " geocoding_source='wikidata:Q1' WHERE id=3800")
    conn.commit()


def links(conn) -> dict:
    return dict(conn.execute("SELECT slug, location_id FROM entries WHERE"
                             " slug IN (?,?,?,?,?)", [A, B] + OTHERS))


def digest(conn) -> str:
    h = hashlib.sha256()
    for table in ("locations", "entries", "location_variants"):
        for row in conn.execute(f"SELECT * FROM {table} ORDER BY id"):
            h.update(repr(tuple(row)).encode())
    return h.hexdigest()


def rows(path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def argv(db, tmp_path, *extra) -> list[str]:
    return [str(db), "--relink", READING, "--to", str(TO), "--because", SCANS,
            "--ledger", str(tmp_path / "rel.csv"), "--left-ledger",
            str(tmp_path / "left.csv"), "--only", A, "--only", B, *extra]


def link_pass(conn, tmp_path, left=None) -> dict:
    return placelink.link_places(
        conn, None, apply=True, quiet=True, relinks=str(tmp_path / "rel.csv"),
        places=str(tmp_path / "pl.csv"),
        left=left or str(tmp_path / "left.csv"))


def test_without_the_record_the_link_pass_links_all_five(tmp_path):
    """The negative control, F2 as the review measured it: a relink that
    names two, and nothing records the three, so once 3800 has a point the
    pass folds the reading into it and links all five."""
    conn = corpus(tmp_path / "c.db")
    placelink.apply_relink(conn, placelink.relink_proposals(
        conn, READING, TO, SCANS, only={A, B})[0], str(tmp_path / "rel.csv"))
    grounded(conn)
    got = link_pass(conn, tmp_path)
    assert got["folded"] == 1 and got["left_nowhere"] == 0
    assert links(conn) == {s: TO for s in [A, B] + OTHERS}


def test_the_command_records_what_only_left_and_the_pass_keeps_it(
        tmp_path, capsys):
    db = tmp_path / "c.db"
    corpus(db).close()
    assert placelink.main(argv(db, tmp_path)) == 0          # report only
    assert not os.path.exists(tmp_path / "left.csv")
    out = capsys.readouterr().out
    for s in OTHERS:
        assert (f"LEFT {s}: linked nowhere, not named by --only; --apply"
                " records it") in out
    assert placelink.main(argv(db, tmp_path, "--apply")) == 0
    out = capsys.readouterr().out
    assert "recorded 3 entries left nowhere" in out
    assert "wrote 2 cells" in out
    got = rows(tmp_path / "left.csv")
    assert [r["slug"] for r in got] == sorted(OTHERS)
    assert {(r["reading"], r["relinked_to"], r["status"]) for r in got} == {
        (READING, "3800", "acted")}
    assert all(SCANS in r["why"] and "--only" in r["why"] for r in got)
    conn = sqlite3.connect(db)
    grounded(conn)
    got = link_pass(conn, tmp_path)
    assert got["left_nowhere"] == 3
    assert links(conn) == {A: TO, B: TO, **{s: None for s in OTHERS}}
    # and again: the pass is not what moves them
    assert link_pass(conn, tmp_path)["left_nowhere"] == 3
    assert links(conn) == {A: TO, B: TO, **{s: None for s in OTHERS}}


def test_on_a_corpus_already_relinked_the_command_records_only_the_left(
        tmp_path, capsys):
    """The served corpus's case: the relink was written on 2026-10-24 and
    its record was not. The same command again writes no cell and leaves
    the relink ledger byte for byte; it records the three; and a third run
    records nothing and rewrites nothing."""
    db = tmp_path / "c.db"
    conn = corpus(db)
    rel = str(tmp_path / "rel.csv")
    placelink.apply_relink(conn, placelink.relink_proposals(
        conn, READING, TO, SCANS, only={A, B})[0], rel)
    before, ledger = digest(conn), open(rel, "rb").read()
    conn.close()
    assert placelink.main(argv(db, tmp_path, "--apply")) == 0
    out = capsys.readouterr().out
    assert f"ALREADY {A}" in out and f"ALREADY {B}" in out
    assert "recorded 3 entries left nowhere" in out and "wrote" not in out
    assert digest(sqlite3.connect(db)) == before
    assert open(rel, "rb").read() == ledger
    left = open(tmp_path / "left.csv", "rb").read()
    assert placelink.main(argv(db, tmp_path, "--apply")) == 0
    assert ("recorded 0 entries left nowhere in" in capsys.readouterr().out)
    assert open(tmp_path / "left.csv", "rb").read() == left


@pytest.mark.parametrize("change", ["reads another place", "linked"])
def test_a_record_holds_only_while_the_entry_is_as_it_was_left(tmp_path,
                                                               change):
    """Keyed by the entry AND its reading: given its own reading by a later
    pass, `-01952` is decided as any other entry reading Kingscliffe; linked
    by a later relink, it is that relink's."""
    db = tmp_path / "c.db"
    corpus(db).close()
    assert placelink.main(argv(db, tmp_path, "--apply")) == 0
    conn = sqlite3.connect(db)
    if change == "reads another place":
        conn.execute("UPDATE entries SET raw_location_text='Kingscliffe'"
                     " WHERE slug='close2-01952'")
    else:                         # a later judgement on its scan
        conn.commit()
        assert placelink.main([str(db), "--relink", READING, "--to", "692",
                               "--because", "its scan", "--ledger",
                               str(tmp_path / "rel.csv"), "--left-ledger",
                               str(tmp_path / "left.csv"), "--only",
                               "close2-01952", "--apply"]) == 0
    conn.commit()
    held = placelink.left_nowhere(conn, str(tmp_path / "left.csv"))
    assert sorted(held.values()) == ["close-01985", "close2-01953"]
    grounded(conn)
    link_pass(conn, tmp_path)
    assert links(conn)["close2-01952"] == (
        4000 if change == "reads another place" else 692)
    assert links(conn)["close-01985"] is None


@pytest.mark.parametrize("status", ["rejected", "withdrawn", "Rejected"])
def test_a_refused_row_releases_its_entry(tmp_path, status):
    db = tmp_path / "c.db"
    corpus(db).close()
    assert placelink.main(argv(db, tmp_path, "--apply")) == 0
    left = str(tmp_path / "left.csv")
    got = rows(left)
    for r in got:
        if r["slug"] == "close-01985":
            r["status"] = status
    with open(left, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=placelink.LEFT_FIELDS)
        w.writeheader()
        w.writerows(got)
    conn = sqlite3.connect(db)
    grounded(conn)
    link_pass(conn, tmp_path)
    assert links(conn) == {A: TO, B: TO, "close-01985": TO,
                           "close2-01952": None, "close2-01953": None}


def test_a_rerun_never_revives_a_refused_row(tmp_path):
    db = tmp_path / "c.db"
    corpus(db).close()
    assert placelink.main(argv(db, tmp_path, "--apply")) == 0
    left = str(tmp_path / "left.csv")
    got = rows(left)
    got[0]["status"] = "rejected"
    with open(left, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=placelink.LEFT_FIELDS)
        w.writeheader()
        w.writerows(got)
    held = open(left, "rb").read()
    assert placelink.main(argv(db, tmp_path, "--apply")) == 0
    assert open(left, "rb").read() == held


def test_a_rehearsals_ledger_needs_its_own_left_ledger(tmp_path, capsys):
    """`--ledger` names a scratch relink ledger, and the record would have
    gone to the tracked file: refused, nothing written anywhere."""
    db = tmp_path / "c.db"
    conn = corpus(db)
    before = digest(conn)
    conn.close()
    cmd = [str(db), "--relink", READING, "--to", str(TO), "--because", SCANS,
           "--ledger", str(tmp_path / "rel.csv"), "--only", A, "--apply"]
    assert placelink.main(cmd) == 2
    assert "--left-ledger" in capsys.readouterr().err
    assert digest(sqlite3.connect(db)) == before
    assert not os.path.exists(tmp_path / "rel.csv")
    assert not os.path.exists(placelink.LEFT_LEDGER)


def test_without_a_ledger_the_record_goes_to_the_default(tmp_path):
    db = tmp_path / "c.db"
    corpus(db).close()
    assert placelink.main([str(db), "--relink", READING, "--to", str(TO),
                           "--because", SCANS, "--only", A, "--only", B,
                           "--apply"]) == 0
    assert [r["slug"] for r in rows(placelink.LEFT_LEDGER)] == sorted(OTHERS)


def test_a_relink_without_only_leaves_nothing_to_record(tmp_path):
    db = tmp_path / "c.db"
    corpus(db).close()
    assert placelink.main([str(db), "--relink", READING, "--to", str(TO),
                           "--because", SCANS, "--apply"]) == 0
    assert not os.path.exists(placelink.LEFT_LEDGER)
    assert links(sqlite3.connect(db)) == {s: TO for s in [A, B] + OTHERS}


@pytest.mark.parametrize("extra", [
    ["--apply"],                                     # the whole link pass
    ["--relink", READING, "--to", "3800", "--because", "b", "--apply"],
    ["--revert"],
    ["--write-place", "X", "--at", "1,2", "--source", "wikidata:Q1",
     "--because", "b", "--apply"],
    ["--revert-places"],
])
def test_a_left_ledger_without_a_relink_with_only_is_refused(tmp_path, extra,
                                                             capsys):
    db = tmp_path / "c.db"
    conn = corpus(db)
    before = digest(conn)
    conn.close()
    assert placelink.main([str(db), "--left-ledger",
                           str(tmp_path / "left.csv"), *extra]) == 2
    assert "Nothing written" in capsys.readouterr().err
    assert digest(sqlite3.connect(db)) == before
    assert not os.path.exists(tmp_path / "left.csv")


@pytest.mark.parametrize("slug, how", [
    (A, "linked"), ("no-such-entry", "missing"), ("own-0", "reads another")])
def test_only_an_entry_the_relink_left_is_recorded(tmp_path, slug, how):
    conn = corpus(tmp_path / "c.db")
    if how == "linked":
        conn.execute("UPDATE entries SET location_id=3800 WHERE slug=?",
                     (A,))
    with pytest.raises(placelink.NotThisRepair, match="did not leave it"):
        placelink.record_left(conn, READING, TO, [OTHERS[0], slug], SCANS,
                              str(tmp_path / "left.csv"))
    assert not os.path.exists(tmp_path / "left.csv")


def test_a_record_needs_its_evidence(tmp_path):
    conn = corpus(tmp_path / "c.db")
    with pytest.raises(placelink.NotThisRepair, match="--because"):
        placelink.record_left(conn, READING, TO, OTHERS, " ",
                              str(tmp_path / "left.csv"))


@pytest.mark.parametrize("bad", [
    "slug,reading,status\n,Ashbourn-in- the-Peak,acted\n",
    "slug,reading,status\nclose-01985,,acted\n",
    "slug,status\nclose-01985,acted\n",
])
def test_a_row_naming_nothing_stops_the_link_pass(tmp_path, bad):
    conn = corpus(tmp_path / "c.db")
    left = tmp_path / "left.csv"
    left.write_text(bad, encoding="utf-8")
    before = digest(conn)
    with pytest.raises(ValueError):
        link_pass(conn, tmp_path, str(left))
    assert digest(conn) == before


def test_the_tracked_ledger_reads():
    """The repository's own file parses, and every row names a reading."""
    path = os.path.join(placelink.ROOT, "data", "aalt",
                        "place_left_nowhere.csv")
    if not os.path.exists(path):
        pytest.skip("no tracked ledger here")
    got = placelink.read_left_ledger(path)
    assert got and all(r["reading"] and r["slug"] for r in got)


# The review of 2026-10-25 (`~/worktrees/scratch-nowhere-review/`), each
# finding pinned.

@pytest.mark.parametrize("which", ["relink ledger", "place ledger",
                                   "a file with other columns"])
def test_a_record_written_over_another_ledger_is_refused(tmp_path, which,
                                                         capsys):
    """F1: the upsert writes back only its own seven columns, so pointed at
    the relink ledger it kept seven of its columns and every original it
    held was lost, exit 0."""
    db = tmp_path / "c.db"
    conn = corpus(db)
    other = tmp_path / "other.csv"
    if which == "relink ledger":
        placelink.apply_relink(conn, placelink.relink_proposals(
            conn, READING, TO, SCANS, only={A})[0], str(other))
    elif which == "place ledger":
        other.write_text("id,slug,canonical_name,status\n4815,pontoise,"
                         "Pontoise,acted\n", encoding="utf-8")
    else:
        other.write_text("slug,reading,status,note\nx,y,acted,kept\n",
                         encoding="utf-8")
    conn.close()
    held = other.read_bytes()
    with pytest.raises(ValueError):
        placelink.record_left(sqlite3.connect(db), READING, TO, OTHERS,
                              SCANS, str(other))
    assert other.read_bytes() == held
    assert placelink.main(argv(db, tmp_path, "--apply")[:-1] + [
        "--left-ledger", str(other), "--apply"]) == 1
    assert "NOT WRITTEN" in capsys.readouterr().err
    assert other.read_bytes() == held


@pytest.mark.parametrize("flags", [
    ["--ledger", "REL", "--left-ledger", ""],      # an unset variable
    ["--ledger", "", "--left-ledger", "LEFT"],
    ["--left-ledger", "LEFT"],                     # F2's mirror: no --ledger
    ["--ledger", "REL", "--left-ledger", "REL"],   # one file for both
])
def test_a_rehearsal_cannot_reach_a_tracked_ledger(tmp_path, flags, capsys):
    """F2: `--left-ledger ""` fell back to the tracked record, and
    `--left-ledger` without `--ledger` wrote the tracked relink ledger and
    the corpus."""
    db = tmp_path / "c.db"
    conn = corpus(db)
    before = digest(conn)
    conn.close()
    names = {"REL": str(tmp_path / "rel.csv"), "LEFT": str(tmp_path /
                                                           "left.csv")}
    cmd = [str(db), "--relink", READING, "--to", str(TO), "--because", SCANS,
           "--only", A, "--only", B, "--apply"] + [names.get(f, f)
                                                  for f in flags]
    assert placelink.main(cmd) == 2
    assert "Nothing written" in capsys.readouterr().err
    assert digest(sqlite3.connect(db)) == before
    for path in (placelink.RELINK_LEDGER, placelink.LEFT_LEDGER,
                 *names.values()):
        assert not os.path.exists(path), path


@pytest.mark.parametrize("reading", ["Ashbourn-in- The-Peak",
                                     "Ashbourn-in- the-Peak ",
                                     "ASHBOURN-IN- THE-PEAK"])
def test_a_reading_changed_only_in_case_or_space_is_still_held(tmp_path,
                                                              reading,
                                                              capsys):
    """F4: the writer dedupes rows on stripped, lower-cased keys and the
    reader compared exactly, so a re-OCR printing 3800's own `The-Peak`
    was "recorded there already" and held by nothing. One key now."""
    db = tmp_path / "c.db"
    corpus(db).close()
    assert placelink.main(argv(db, tmp_path, "--apply")) == 0
    conn = sqlite3.connect(db)
    conn.execute("UPDATE entries SET raw_location_text=? WHERE slug IN"
                 " (?,?,?)", [reading] + OTHERS)
    conn.commit()
    capsys.readouterr()
    assert sorted(placelink.left_nowhere(
        conn, str(tmp_path / "left.csv")).values()) == sorted(OTHERS)
    grounded(conn)
    assert link_pass(conn, tmp_path)["left_nowhere"] == 3
    assert all(links(conn)[s] is None for s in OTHERS)


def test_an_entry_left_again_under_a_new_reading_gets_a_row_of_its_own(
        tmp_path):
    """Keyed on slug AND reading on the write side too: left again under a
    reading of its own, `-01952` gets a second row, and only that one
    holds it (mutant m24, a slug-only key, survived)."""
    conn = corpus(tmp_path / "c.db")
    left = str(tmp_path / "left.csv")
    assert placelink.record_left(conn, READING, TO, OTHERS, SCANS, left) == 3
    conn.execute("UPDATE entries SET raw_location_text='Kingsclif' WHERE"
                 " slug='close2-01952'")
    assert placelink.record_left(conn, "Kingsclif", 4000, ["close2-01952"],
                                 "its scan", left) == 1
    assert [(r["slug"], r["reading"]) for r in rows(left)
            if r["slug"] == "close2-01952"] == [
        ("close2-01952", READING), ("close2-01952", "Kingsclif")]
    assert "close2-01952" in placelink.left_nowhere(conn, left).values()


def test_an_entry_linked_nowhere_under_another_reading_is_not_recorded(
        tmp_path):
    """The reading half of `record_left`'s test (mutant: its reading check
    removed survived, because the one case reading another place was
    refused for being linked)."""
    conn = corpus(tmp_path / "c.db")
    conn.execute("INSERT INTO entries (slug, raw_location_text, location_id)"
                 " VALUES ('kings-0', 'Kingscliffe', NULL)")
    with pytest.raises(placelink.NotThisRepair, match="did not leave it"):
        placelink.record_left(conn, READING, TO, ["kings-0"], SCANS,
                              str(tmp_path / "left.csv"))
    assert not os.path.exists(tmp_path / "left.csv")


def test_a_zero_byte_record_is_an_empty_one(tmp_path, capsys):
    """N1 (the review of 87b6032e): a `--left-ledger` made by `mktemp` or
    `touch` raised "I/O operation on closed file", and the link pass did
    the same on an empty tracked record. It is a record holding nothing,
    and the command fills it."""
    db = tmp_path / "c.db"
    conn = corpus(db)
    left = tmp_path / "left.csv"
    left.write_bytes(b"")
    assert placelink.left_nowhere(conn, str(left)) == {}
    assert link_pass(conn, tmp_path, str(left))["left_nowhere"] == 0
    conn.close()
    db2 = tmp_path / "c2.db"
    corpus(db2).close()
    left.write_bytes(b"")
    assert placelink.main(argv(db2, tmp_path, "--apply")) == 0
    out = capsys.readouterr().out
    assert "recorded 3 entries left nowhere" in out
    assert "so the link pass leaves them nowhere" in out
    assert [r["slug"] for r in rows(left)] == sorted(OTHERS)


def test_a_refused_record_never_says_recorded(tmp_path, capsys):
    """N2: the LEFT lines said "recorded" before the record was written,
    so a refusal printed "recorded" on stdout and NOT WRITTEN on
    stderr."""
    db = tmp_path / "c.db"
    corpus(db).close()
    other = tmp_path / "other.csv"
    other.write_text("slug,reading,status,note\nx,y,acted,kept\n",
                     encoding="utf-8")
    assert placelink.main(argv(db, tmp_path)[:-4] + [
        "--left-ledger", str(other), "--only", A, "--only", B,
        "--apply"]) == 1
    out = capsys.readouterr().out
    assert "LEFT close2-01952: linked nowhere, not named by --only" in out
    assert "recorded" not in out
