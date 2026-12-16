"""The disposing half: the admin curation queue.

What these guard, in order of how much it would cost to get wrong:

1. it is admin-only and out of every sitemap;
2. a decision reaches the CSV in the file's own vocabulary, with the human's
   name on it, and never overwrites a row somebody already ruled on;
3. a group action covers only rows the reviewer actually saw;
4. a group that is not one proposition offers no button at all;
5. every page says whether a decision on that file does anything.
"""
from __future__ import annotations

import csv
import re
import threading
import time

import pytest

from web import curate

from .conftest import TEST_ADMIN_TOKEN

TOK = {"token": TEST_ADMIN_TOKEN}

HOUSE_HEAD = ["key", "name", "kind", "county", "place", "place_slug",
              "mentions", "entries", "confidence", "evidence",
              "example_entries", "status", "decided_by", "note"]
HOUSES = [
    ["shrewsbury", "Shrewsbury", "abbey", "Shropshire", "Shrewsbury",
     "shrewsbury", "42", "40", "exact",
     "the printed index names it in 3 volumes", "patent-edw1-vol1-1",
     "proposed", "claude-opus-5", ""],
    ["stoswald", "St. Oswald", "priory", "", "", "", "31", "30", "exact",
     "the printed index names it in 2 volumes", "not-a-real-slug",
     "proposed", "claude-opus-5", ""],
    ["bromfeld", "Bromfeld", "priory", "", "", "", "12", "11", "inferred",
     "12 mentions in 11 entries; place resolved to Bromfield", "",
     "proposed", "claude-opus-5", ""],
    ["oldminster", "Old Minster", "abbey", "", "", "", "2", "2", "uncertain",
     "2 mentions in 2 entries", "", "confirmed", "creaghfactor", "kept"],
]


@pytest.fixture()
def aalt(tmp_path, monkeypatch):
    """A decisions directory of our own, so a test never writes the corpus."""
    d = tmp_path / "aalt"
    d.mkdir()
    with open(d / "religious_houses.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(HOUSE_HEAD)
        w.writerows(HOUSES)
    with open(d / "latin_heads.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["head", "kind", "share_compound", "with_noun", "alone",
                    "distinct_tails", "examples", "status", "decided_by", "note"])
        w.writerow(["rupe", "compound-head", "0.9", "250", "20", "12",
                    "baion canardi", "proposed", "etl.latinheads", ""])
    with open(d / "scan_duplicates.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["roll", "volume", "identifier", "entries", "dated",
                    "words", "year_first", "year_last", "chosen", "over",
                    "margin", "shared", "unmatched", "status", "decided_by",
                    "note"])
        w.writerow(["close", "close 1", "close/ia_a", "3045", "2013",
                    "167846", "1221", "1231", "", "close/ia_b", "7.2", "74.7",
                    "12", "proposed", "etl.aalt.pickscan", ""])
    monkeypatch.setenv("ROLLS_AALT_DIR", str(d))
    curate._read_cached.cache_clear()
    yield d
    curate._read_cached.cache_clear()


def rows_of(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def csrf_of(text):
    m = re.search(r'name="csrf" value="([0-9a-f]{64})"', text)
    assert m, "no csrf token on the page"
    return m.group(1)


# ---------------------------------------------------------------- access ---

def test_curate_needs_the_admin_token(client, aalt):
    assert client.get("/admin/curate").status_code == 403
    assert client.get("/admin/curate", params={"token": "wrong"}).status_code == 403
    assert client.get("/admin/curate/religious-houses").status_code == 403
    r = client.post("/admin/curate/religious-houses",
                    data={"decision": "accept", "csrf": "x"})
    assert r.status_code == 403


def test_curate_is_in_no_sitemap(client, aalt):
    seen = [client.get("/sitemap.xml").text]
    for child in re.findall(r"<loc>([^<]+)</loc>", seen[0]):
        seen.append(client.get(child.split("/", 3)[-1] and
                               "/" + child.split("/", 3)[-1]).text)
    assert not any("/admin" in s for s in seen)
    assert "Disallow: /admin" in client.get("/robots.txt").text


def test_curate_page_is_noindex(client, aalt):
    r = client.get("/admin/curate", params=TOK)
    assert 'content="noindex, nofollow"' in r.text


# ------------------------------------------------------------- the pages ---

def test_index_lists_every_file_and_says_which_act(client, aalt):
    r = client.get("/admin/curate", params=TOK)
    assert r.status_code == 200
    assert "Religious houses" in r.text
    assert "no applier" in r.text          # houses: the applier is unwired
    assert "acts" in r.text                # person splits: it does act


def test_index_shows_a_running_settled_total(client, aalt):
    """'Rows decided' has to be a real, growing count, not buried inside one
    file's own page: a curator working this queue over many sessions wants
    to see the total move."""
    page = client.get("/admin/curate", params=TOK).text
    assert "Rows decided" in page
    before = int(re.search(
        r'count-num">([\d,]+)</span><span class="count-label">Rows decided',
        page).group(1).replace(",", ""))
    client.post("/admin/curate/religious-houses", data={
        "decision": "accept", "csrf": csrf_of(
            client.get("/admin/curate/religious-houses", params=TOK).text),
        "token": TEST_ADMIN_TOKEN, "scope": "row", "k": ["bromfeld"],
        "by": "creaghfactor"}, follow_redirects=False)
    after = int(re.search(
        r'count-num">([\d,]+)</span><span class="count-label">Rows decided',
        client.get("/admin/curate", params=TOK).text).group(1).replace(",", ""))
    assert after == before + 1


def test_index_puts_acting_files_before_inert_ones(client, aalt):
    """religious_houses.csv (no applier) and latin_heads.csv (acts, and
    inverts its own gate) are both in the fixture. A decision on the acting
    file does something; the index page must not bury that choice below a
    bigger pile of files a decision does nothing to."""
    page = client.get("/admin/curate", params=TOK).text
    assert page.index("Latin words that open a compound surname") \
        < page.index("Religious houses")


def test_file_page_shows_the_evidence_not_the_row(client, aalt):
    r = client.get("/admin/curate/religious-houses", params=TOK)
    assert r.status_code == 200
    # the evidence column, verbatim, and an entry link that resolves
    assert "the printed index names it in 3 volumes" in r.text
    assert '/entry/patent-edw1-vol1-1"' in r.text
    # a reference the served corpus does not hold is NOT linked, and is named
    assert "not in the corpus served here" in r.text
    assert '/entry/not-a-real-slug"' not in r.text


def test_file_page_counts_are_real_counts(client, aalt):
    r = client.get("/admin/curate/religious-houses", params=TOK)
    assert ">4<" in r.text or "4</span>" in r.text     # rows in the file
    # the confirmed row is counted apart from the three waiting
    assert "confirmed" in r.text


def test_unknown_file_is_404(client, aalt):
    assert client.get("/admin/curate/no-such-file",
                      params=TOK).status_code == 404
    assert client.get("/admin/curate/religious-houses",
                      params={**TOK, "group": "nope"}).status_code == 404


# ---------------------------------------------------------- the decisions ---

def test_one_row_is_confirmed_with_the_human_on_it(client, aalt):
    page = client.get("/admin/curate/religious-houses", params=TOK).text
    r = client.post("/admin/curate/religious-houses", data={
        "decision": "accept", "csrf": csrf_of(page), "token": TEST_ADMIN_TOKEN,
        "scope": "row", "k": ["shrewsbury"], "by": "creaghfactor",
        "note": "checked against the VCH"}, follow_redirects=False)
    assert r.status_code == 303
    rows = {x["key"]: x for x in rows_of(aalt / "religious_houses.csv")}
    assert rows["shrewsbury"]["status"] == "confirmed"
    assert rows["shrewsbury"]["decided_by"] == "creaghfactor"
    assert "checked against the VCH" in rows["shrewsbury"]["note"]
    # the machine's evidence is untouched, and so is every other row
    assert rows["shrewsbury"]["evidence"].startswith("the printed index")
    assert rows["bromfeld"]["status"] == "proposed"
    assert rows["oldminster"]["decided_by"] == "creaghfactor"


def test_a_note_is_added_to_the_machines_note_never_over_it(client, aalt):
    page = client.get("/admin/curate/religious-houses", params=TOK).text
    client.post("/admin/curate/religious-houses", data={
        "decision": "reject", "csrf": csrf_of(page), "token": TEST_ADMIN_TOKEN,
        "scope": "row", "k": ["oldminster"], "by": "creaghfactor",
        "note": "second look"}, follow_redirects=False)
    rows = {x["key"]: x for x in rows_of(aalt / "religious_houses.csv")}
    assert rows["oldminster"]["note"] == "kept; second look"


def test_group_action_covers_the_group_and_nothing_else(client, aalt):
    page = client.get("/admin/curate/religious-houses", params=TOK).text
    r = client.post("/admin/curate/religious-houses", data={
        "decision": "accept", "csrf": csrf_of(page), "token": TEST_ADMIN_TOKEN,
        "scope": "group", "group": "exact", "expect": "2",
        "by": "creaghfactor"}, follow_redirects=False)
    assert r.status_code == 303
    assert "done=2" in r.headers["location"]
    rows = {x["key"]: x for x in rows_of(aalt / "religious_houses.csv")}
    assert rows["shrewsbury"]["status"] == "confirmed"
    assert rows["stoswald"]["status"] == "confirmed"
    assert rows["bromfeld"]["status"] == "proposed"     # a different group


def test_group_action_refuses_when_the_file_moved_under_it(client, aalt):
    page = client.get("/admin/curate/religious-houses", params=TOK).text
    r = client.post("/admin/curate/religious-houses", data={
        "decision": "accept", "csrf": csrf_of(page), "token": TEST_ADMIN_TOKEN,
        "scope": "group", "group": "exact", "expect": "9",
        "by": "creaghfactor"}, follow_redirects=False)
    assert r.status_code == 303
    assert "changed=2" in r.headers["location"]
    assert all(x["status"] == "proposed"
               for x in rows_of(aalt / "religious_houses.csv")
               if x["confidence"] == "exact")


def test_group_action_never_reverses_an_existing_decision(client, aalt):
    page = client.get("/admin/curate/religious-houses", params=TOK).text
    # 'uncertain' holds one row, and a human already confirmed it
    r = client.post("/admin/curate/religious-houses", data={
        "decision": "reject", "csrf": csrf_of(page), "token": TEST_ADMIN_TOKEN,
        "scope": "group", "group": "uncertain", "expect": "0",
        "by": "someone-else"}, follow_redirects=False)
    assert r.status_code == 303
    rows = {x["key"]: x for x in rows_of(aalt / "religious_houses.csv")}
    assert rows["oldminster"]["status"] == "confirmed"
    assert rows["oldminster"]["decided_by"] == "creaghfactor"


def test_a_group_that_is_not_one_proposition_offers_no_button(client, aalt):
    page = client.get("/admin/curate/religious-houses", params=TOK).text
    assert "Accept these 2" in page              # the index-attested group
    assert "Accept these 1" not in page          # 'inferred' is refused
    assert "one at a time" in page or "Open them." in page
    # and the server refuses it too, not only the template
    r = client.post("/admin/curate/religious-houses", data={
        "decision": "accept", "csrf": csrf_of(page), "token": TEST_ADMIN_TOKEN,
        "scope": "group", "group": "inferred", "expect": "1",
        "by": "creaghfactor"})
    assert r.status_code == 400
    assert all(x["status"] == "proposed"
               for x in rows_of(aalt / "religious_houses.csv")
               if x["confidence"] == "inferred")


def test_bad_csrf_writes_nothing(client, aalt):
    r = client.post("/admin/curate/religious-houses", data={
        "decision": "accept", "csrf": "nope", "token": TEST_ADMIN_TOKEN,
        "scope": "row", "k": ["shrewsbury"], "by": "creaghfactor"})
    assert r.status_code == 403
    rows = {x["key"]: x for x in rows_of(aalt / "religious_houses.csv")}
    assert rows["shrewsbury"]["status"] == "proposed"


# --------------------------------------------------------- consequence ---
# Rule 2 of the brief this queue was built against: a row worth 3,000 entries
# and a row worth one must not arrive in the same order they were written.

def test_rows_are_ordered_by_biggest_stake_not_file_order(client, aalt):
    """'small' is written to the file before 'big', so file order would show
    it first. It carries a fifth of the entries, so a queue ordered by what
    is worth deciding shows 'big' first instead."""
    with open(aalt / "religious_houses.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(curate.BY_NAME["religious-houses"].key + (
            "name", "kind", "county", "place", "place_slug", "mentions",
            "entries", "confidence", "evidence", "example_entries", "status",
            "decided_by", "note"))
        w.writerow(["small", "Small Priory", "priory", "", "", "", "5", "5",
                    "exact", "the printed index names it", "", "proposed",
                    "etl.houses", ""])
        w.writerow(["big", "Big Abbey", "abbey", "", "", "", "500", "500",
                    "exact", "the printed index names it", "", "proposed",
                    "etl.houses", ""])
    page = client.get("/admin/curate/religious-houses", params=TOK).text
    assert page.index("Big Abbey") < page.index("Small Priory")
    # the number itself is on the page, not just the ordering
    assert "500 entries" in page


def test_groups_are_ordered_by_total_stake(client, aalt):
    """forename-forms carries no fixture row here; religious-houses' three
    open tiers (exact 40+30, inferred 11, uncertain: none open) already
    differ in total entries as well as open count, so the group table's
    order is a real assertion, not a coincidence of row counts."""
    page = client.get("/admin/curate/religious-houses", params=TOK).text
    exact_at = page.index("the volume indexes name this house")
    inferred_at = page.index("not in the indexes, named 10 or more times")
    assert exact_at < inferred_at   # 70 entries at stake beats 11


def test_places_impact_is_measured_live_not_hardcoded(client, aalt):
    """place_decisions.csv carries no count column at all. The fixture DB's
    Westminster (entry_count 3) and Canterbury (entry_count 1) stand in for
    Tower / Tower of London: the number on the row has to come from the
    corpus this request is actually serving, not from a column in the CSV
    (there is none) or a sentence typed in ahead of time."""
    with open(aalt / "place_decisions.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["name_a", "name_b", "verdict", "status", "decided_by", "note"])
        w.writerow(["Westminster", "Canterbury", "same", "proposed",
                    "etl.geofill", "test pair"])
    page = client.get("/admin/curate/places", params=TOK).text
    assert "4 entries at either name" in page   # 3 + 1, read off the corpus


def test_enrich_rows_leaves_other_files_alone(aalt):
    """The live lookup is special-cased to place_decisions.csv. Every other
    spec's rows must come back byte-for-byte identical, even when handed a
    live connection, so a file with no count column never grows one."""
    spec = curate.BY_NAME["religious-houses"]
    _f, rows = curate.read_rows(str(spec.path()))
    out = curate.enrich_rows(object(), spec, [dict(r) for r in rows])
    assert out == rows


# --------------------------------------------------------- concurrency ---
# etl.io.upsert_decision_csv exists so a machine rerun can never destroy a
# curator's ruling. decide() read the file, mutated rows in memory, and
# replaced the whole file with that snapshot; nothing stopped a SECOND
# decide() landing in that same window from doing exactly what upsert was
# built to prevent. These pin the fix (web.curate._locked).

def test_concurrent_decisions_on_the_same_file_do_not_clobber_each_other(
        client, aalt, monkeypatch):
    """Two decisions on two different rows of the SAME file, forced to
    overlap: without a lock around the whole read-modify-write, the second
    to finish writing wins whole and silently reverts the first back to
    'proposed'. uvicorn's own worker pool (this project runs --workers 4)
    makes this an ordinary Tuesday, not a contrived accident."""
    spec = curate.BY_NAME["religious-houses"]
    orig_read_fresh = curate.read_fresh

    def slow_read_fresh(path):
        result = orig_read_fresh(path)
        time.sleep(0.3)          # hold the lock open long enough to overlap
        return result

    monkeypatch.setattr(curate, "read_fresh", slow_read_fresh)

    outcomes = {}

    def run(name, key, status):
        outcomes[name] = curate.decide(spec, [(key,)], status, "creaghfactor")

    t1 = threading.Thread(target=run, args=("t1", "shrewsbury", "confirmed"))
    t2 = threading.Thread(target=run, args=("t2", "stoswald", "rejected"))
    t1.start()
    time.sleep(0.05)              # t1 is inside the lock before t2 tries
    t2.start()
    t1.join(timeout=5)
    t2.join(timeout=5)

    rows = {x["key"]: x for x in rows_of(aalt / "religious_houses.csv")}
    assert rows["shrewsbury"]["status"] == "confirmed", (
        "lost to the race: the second decide() overwrote it")
    assert rows["stoswald"]["status"] == "rejected", (
        "lost to the race: the second decide() overwrote it")
    assert outcomes["t1"] == (1, 0)
    assert outcomes["t2"] == (1, 0)


def test_lock_is_per_file_not_global(aalt):
    """Two different decision files must not serialize against each other:
    that would make one curator's slow group action stall every other page
    for no reason. Each decide() takes its own file's lock and releases it
    on return, so a second call on a DIFFERENT file never blocks."""
    spec = curate.BY_NAME["religious-houses"]
    other = curate.BY_NAME["latin-heads"]
    with curate._locked(str(spec.path())):
        # a lock on religious_houses.csv must not block latin_heads.csv
        done, left = curate.decide(other, [("rupe",)], "rejected", "tester")
    assert (done, left) == (1, 0)


# -------------------------------------------------- the file's own words ---

def test_scan_duplicates_accepts_in_its_own_vocabulary(client, aalt):
    """etl.aalt.rereadings acts on 'connect' and refuses everything else,
    'confirmed' included, so this page must not write 'confirmed' here."""
    page = client.get("/admin/curate/scan-duplicates", params=TOK).text
    assert "connect" in page
    client.post("/admin/curate/scan-duplicates", data={
        "decision": "accept", "csrf": csrf_of(page), "token": TEST_ADMIN_TOKEN,
        "scope": "row", "k": ["close", "close 1", "close/ia_a"],
        "by": "creaghfactor"}, follow_redirects=False)
    assert rows_of(aalt / "scan_duplicates.csv")[0]["status"] == "connect"


def test_a_scan_row_is_found_by_its_identifier_whatever_its_label(client,
                                                                  aalt):
    """`etl.aalt.pickscan` keys a row by its identifier, and its `volume`
    label is restated with the survey: a page keyed on the label looked a
    row decided under one label up under another (2026-11-10). The fixture's
    row still carries an old numbered label, `close 1`."""
    page = client.get("/admin/curate/scan-duplicates", params=TOK).text
    assert '<input type="hidden" name="k" value="close/ia_a">' in page
    client.post("/admin/curate/scan-duplicates", data={
        "decision": "accept", "csrf": csrf_of(page), "token": TEST_ADMIN_TOKEN,
        "scope": "row", "k": ["close/ia_a"], "by": "creaghfactor"},
        follow_redirects=False)
    assert rows_of(aalt / "scan_duplicates.csv")[0]["status"] == "connect"


def test_a_form_drawn_under_an_old_label_still_lands(client, aalt):
    """A page drawn before a restatement posts the three-part key it was
    drawn with, its label since restated. It is read by its identifier, so
    the decision lands on the row it was made on."""
    page = client.get("/admin/curate/scan-duplicates", params=TOK).text
    client.post("/admin/curate/scan-duplicates", data={
        "decision": "accept", "csrf": csrf_of(page), "token": TEST_ADMIN_TOKEN,
        "scope": "row", "k": ["close", "close 7", "close/ia_a"],
        "by": "creaghfactor"}, follow_redirects=False)
    rows = rows_of(aalt / "scan_duplicates.csv")
    assert [(r["identifier"], r["status"]) for r in rows] == [
        ("close/ia_a", "connect")]
    assert rows[0]["volume"] == "close 1"       # the label is not the key


def test_an_old_key_of_another_shape_is_still_refused(client, aalt):
    page = client.get("/admin/curate/scan-duplicates", params=TOK).text
    got = client.post("/admin/curate/scan-duplicates", data={
        "decision": "accept", "csrf": csrf_of(page), "token": TEST_ADMIN_TOKEN,
        "scope": "row", "k": ["close", "close/ia_a"], "by": "creaghfactor"},
        follow_redirects=False)
    assert got.status_code == 400
    assert rows_of(aalt / "scan_duplicates.csv")[0]["status"] == "proposed"


def test_an_inverted_gate_says_so(client, aalt):
    page = client.get("/admin/curate/latin-heads", params=TOK).text
    assert "INVERTED" in page
    assert "Rejecting is the only action" in page


def test_a_file_with_no_applier_says_so(client, aalt):
    page = client.get("/admin/curate/title-merges", params=TOK).text
    assert "no applier" in page
    assert "Nothing in the pipeline reads this file." in page


# ------------------------------------------------------------ the module ---

def test_specs_key_on_the_columns_the_writers_key_on():
    """A key that disagreed with the writer's would make the tool decide one
    row and the next machine run append a second copy of it."""
    fields = {s.name: s.key for s in curate.SPECS}
    assert fields["religious-houses"] == ("key",)
    assert fields["person-splits"] == ("envelope", "member")
    assert fields["counties"] == ("slug", "verdict")
    assert fields["title-merges"] == ("head", "variant")
    assert fields["latin-heads"] == ("head",)


def test_every_spec_says_what_a_decision_does():
    for s in curate.SPECS:
        assert s.acts, f"{s.name} does not say what a decision does"
        assert s.what, f"{s.name} does not say what one row claims"


def test_decide_leaves_rows_it_was_not_asked_about(aalt, monkeypatch):
    spec = curate.BY_NAME["religious-houses"]
    n, left = curate.decide(spec, [("bromfeld",)], "rejected", "creaghfactor")
    assert (n, left) == (1, 0)
    rows = {x["key"]: x for x in rows_of(aalt / "religious_houses.csv")}
    assert rows["bromfeld"]["status"] == "rejected"
    assert [x["key"] for x in rows_of(aalt / "religious_houses.csv")] == \
        ["shrewsbury", "stoswald", "bromfeld", "oldminster"]   # order kept


# ------------------------------------------------------- covering the queue ---
# The tool went out covering fifteen files while the passes went on writing.
# Nineteen more decision files accumulated under data/aalt/ before anyone
# noticed, each one invisible to the only page that can dispose of it. A file
# that carries a `status` column now has to be either described here or named
# as not a decision, and this test is what makes that true tomorrow as well.

REAL_AALT = curate.REPO_ROOT / "data" / "aalt"


def _decision_files() -> list[str]:
    """Every file under data/aalt/ that carries a status column."""
    out = []
    for p in sorted(REAL_AALT.glob("*.csv")):
        with open(p, encoding="utf-8-sig", newline="") as f:
            head = csv.reader(f)
            try:
                cols = next(head)
            except StopIteration:
                continue
        if "status" in [c.strip() for c in cols]:
            out.append(p.name)
    return out


@pytest.mark.skipif(not REAL_AALT.is_dir(), reason="no decision files here")
def test_every_decision_file_is_reachable_or_explained():
    described = {s.filename for s in curate.SPECS} | set(curate.NOT_DECISIONS)
    missing = [n for n in _decision_files() if n not in described]
    assert not missing, (
        "these files under data/aalt/ carry a status column and no page can"
        " dispose of them; give each one a Spec in web/curate.py, or name it"
        " in NOT_DECISIONS with the reason:\n  " + "\n  ".join(missing))


def _settled(names: list[str], tries: int = 4) -> list[str]:
    """Of these filenames, the ones still absent after a moment.

    etl.io.atomic_write is a write to a neighbour plus a rename, and these
    passes are run by hand while this suite runs. A file caught inside that
    rename is not a missing file, and a test that failed on it would be a
    flake, and a flake gets ignored, and then the check is worth nothing.
    """
    for _ in range(tries):
        names = [n for n in names if not (REAL_AALT / n).exists()]
        if not names:
            return []
        time.sleep(0.25)
    return names


@pytest.mark.skipif(not REAL_AALT.is_dir(), reason="no decision files here")
def test_no_spec_names_a_file_that_is_not_there():
    """A spec for a file nobody writes is a page that says nothing."""
    there = set(_decision_files())
    gone = _settled([s.filename for s in curate.SPECS
                     if s.filename not in there])
    assert not gone, ("these specs name a file data/aalt/ does not hold:\n  "
                      + "\n  ".join(gone))


@pytest.mark.skipif(not REAL_AALT.is_dir(), reason="no decision files here")
def test_every_spec_keys_on_columns_its_file_really_has():
    """A key column the file lacks would key every row on the empty string,
    so one decision would settle the whole file."""
    bad = []
    for s in curate.SPECS:
        try:
            with open(REAL_AALT / s.filename, encoding="utf-8-sig",
                      newline="") as f:
                cols = set(next(csv.reader(f)))
        except (FileNotFoundError, StopIteration):
            continue              # mid-rename, or empty: the test above owns it
        for c in s.key:
            if c not in cols:
                bad.append(f"{s.filename}: no column {c!r}")
    assert not bad, "\n".join(bad)


@pytest.mark.skipif(not REAL_AALT.is_dir(), reason="no decision files here")
def test_every_spec_groups_every_row_of_its_file():
    """A grouping that raises, or that drops a row into no group at all,
    hides rows from the only page that can settle them."""
    for s in curate.SPECS:
        _f, rows = curate.read_rows(str(REAL_AALT / s.filename))
        groups = curate.groups_of(s, rows)
        assert sum(g["n"] for g in groups) == len(rows), s.name
        for g in groups:
            assert g["label"], f"{s.name}: group {g['gid']!r} has no words"


def test_a_file_that_inverts_its_buttons_offers_no_bulk_accept():
    """Where 'confirmed' does not mean 'the row is right', a group action
    reading 'Accept these 20' would be a trap. The two must not coexist."""
    for s in curate.SPECS:
        if s.accept_label == "Accept":
            continue
        _f, rows = curate.read_rows(str(s.path()))
        for g in curate.groups_of(s, rows):
            assert not g["bulk"].accept, (
                f"{s.name} renames its accept button to {s.accept_label!r}"
                f" and still offers a bulk accept on {g['gid']!r}")


def test_display_takes_the_dashes_out():
    """597 cells across four decision files carry an en or an em dash. The
    house style bans both and the guard cannot see inside data/."""
    assert curate.plain("Tower of London \u2014 a See-ref") == \
        "Tower of London, a See-ref"
    assert curate.plain("1232\u20131247") == "1232 to 1247"
    assert curate.plain("1232 \u2013 1247") == "1232 to 1247"
    assert curate.plain("") == "" and curate.plain(None) == ""
    assert curate.plain("no dash here") == "no dash here"


@pytest.mark.skipif(not REAL_AALT.is_dir(), reason="no decision files here")
def test_the_biggest_win_is_named_on_the_page():
    """One row in place_decisions.csv takes a map pin from 3,662 entries to
    10,071. A queue of 12,000 rows needs to say where to start."""
    spec = curate.BY_NAME["places"]
    assert "Tower of London" in spec.banner
    _f, rows = curate.read_rows(str(spec.path()))
    assert any(r.get("name_a") == "Tower"
               and r.get("name_b") == "Tower of London"
               and r.get("verdict") == "same" for r in rows), \
        "the row the banner points at is not in the file any more"
