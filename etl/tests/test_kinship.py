"""Family links measured against their own evidence."""
import sqlite3

from etl import kinship


def _db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " entry_text TEXT, entry_date TEXT, year INTEGER);"
        "CREATE TABLE persons (id INTEGER PRIMARY KEY, canonical_name TEXT,"
        " slug TEXT);"
        "CREATE TABLE person_relationships (id INTEGER PRIMARY KEY,"
        " person_id INTEGER, role TEXT, related_name TEXT,"
        " related_person_id INTEGER, entry_id INTEGER, event_type TEXT,"
        " confidence REAL, uncertain INTEGER DEFAULT 0, inferred INTEGER);")
    return conn


def _entry(conn, eid, text, date=None):
    conn.execute("INSERT INTO entries (id, slug, entry_text, entry_date, year)"
                 " VALUES (?,?,?,?,?)",
                 (eid, f"entry-{eid}", text, date,
                  int(date[:4]) if date else None))


def _person(conn, pid, name):
    conn.execute("INSERT INTO persons (id, canonical_name, slug)"
                 " VALUES (?,?,?)", (pid, name, name.lower().replace(" ", "-")))


def _rel(conn, pid, role, name, eid, uncertain=0):
    conn.execute("INSERT INTO person_relationships (person_id, role,"
                 " related_name, entry_id, uncertain) VALUES (?,?,?,?,?)",
                 (pid, role, name, eid, uncertain))


# ---------------------------------------------------------------------------
# Re-reading the cited entry
# ---------------------------------------------------------------------------

def test_the_cited_entry_still_states_the_claim():
    text = "Walter, son of Geoffrey de Preston, has letters."
    assert kinship.cites_its_evidence("son", "Geoffrey de Preston", text)


def test_the_reciprocal_wording_is_the_same_reading():
    # the row filed under the father says "father of Walter de Preston" (the
    # son is named by forename and takes his father's surname); it is the very
    # same sentence, so the entry evidences it too
    text = "Walter, son of Geoffrey de Preston, has letters."
    assert kinship.cites_its_evidence("father", "Walter de Preston", text)


def test_an_entry_that_does_not_say_it_is_not_evidence():
    text = "Walter, son of Geoffrey de Preston, has letters."
    assert not kinship.cites_its_evidence("son", "Paulinus de Preston", text)


def test_a_spelling_is_not_a_different_claim():
    # the stored name carries the clerk's suspension mark, the text does not
    text = "Walter, son of Geoffrey de Ewell, has letters."
    assert kinship.cites_its_evidence("son", "Geoffrey de Ewell'", text)


def test_a_link_quotes_the_words_it_was_read_from():
    text = ("Protection for one year for Walter, son of Geoffrey de Preston,"
            " going beyond seas.")
    assert (kinship.evidence_for("son", "Geoffrey de Preston", text)
            == "Walter, son of Geoffrey de Preston")


def test_the_quote_survives_a_line_break_in_the_source():
    # the printed calendars hard-wrap, so a clause straddles a newline
    text = "Grant to Walter, son of\nGeoffrey de Preston, of the manor."
    assert (kinship.evidence_for("son", "Geoffrey de Preston", text)
            == "Walter, son of Geoffrey de Preston")


def test_an_anaphoric_link_quotes_the_pronoun_that_carried_it():
    # the reader is shown that the entry said "his son", not the son's surname
    text = "Grant to Robert de Grey and John his son of the manor of Codnor."
    assert kinship.evidence_for("son", "Robert de Grey", text) == "John his son"


def test_no_quote_where_the_entry_does_not_state_the_claim():
    text = "Walter, son of Geoffrey de Preston, has letters."
    assert kinship.evidence_for("son", "Paulinus de Preston", text) is None


def test_a_named_second_party_is_not_matched_by_the_role_alone():
    # a servant clause names its master, so another master is a different claim
    text = "Pardon to Hugh de Test, steward of Ralph de Monte, of his outlawry."
    assert kinship.evidence_for("servant", "Ralph de Monte", text) is not None
    assert kinship.evidence_for("servant", "Alan de Elsewhere", text) is None


def test_a_role_that_names_nobody_is_matched_by_the_role():
    text = "Commission of oyer and terminer on complaint by Hugh de Test."
    assert kinship.evidence_for("complainant", None, text) == "complaint by Hugh de Test"


def test_verify_citations_names_the_unevidenced_row():
    conn = _db()
    _entry(conn, 1, "Walter, son of Geoffrey de Preston, has letters.")
    _rel(conn, 10, "son", "Geoffrey de Preston", 1)
    _rel(conn, 10, "son", "Stephen de Preston", 1)      # not in that entry
    got = kinship.verify_citations(conn)
    assert got["citations_checked"] == 2
    assert got["citations_confirmed"] == 1
    assert got["citations_unevidenced"] == 1
    assert got["unevidenced_examples"][0]["related_name"] == "Stephen de Preston"


def test_a_link_with_no_entry_text_is_counted_apart_never_as_evidenced():
    conn = _db()
    _rel(conn, 10, "son", "Geoffrey de Preston", None)
    got = kinship.verify_citations(conn)
    assert got["citations_absent"] == 1
    assert got["citations_checked"] == 0


# ---------------------------------------------------------------------------
# The parentage census
# ---------------------------------------------------------------------------

def test_two_spellings_of_one_father_are_not_a_contradiction():
    conn = _db()
    _entry(conn, 1, "x")
    _rel(conn, 10, "son", "Geoffrey de Ewell", 1)
    _rel(conn, 10, "son", "Geoffrey de Ewell'", 1)
    got = kinship.parentage_census(conn)
    assert got["people_with_a_parent"] == 1
    assert got["people_with_two_or_more_parents"] == 0


def test_two_fathers_are_counted_as_a_contradiction():
    conn = _db()
    _entry(conn, 1, "x")
    _rel(conn, 10, "son", "Geoffrey de Preston", 1)
    _rel(conn, 10, "son", "Paulinus de Preston", 1)
    got = kinship.parentage_census(conn)
    assert got["people_with_two_or_more_parents"] == 1
    assert got["most_parents_on_one_person"] == 2


def test_many_children_are_not_a_contradiction():
    # "father of" takes as many names as a man had children
    conn = _db()
    _entry(conn, 1, "x")
    _rel(conn, 10, "father", "Walter de Preston", 1)
    _rel(conn, 10, "father", "Hugh de Preston", 1)
    got = kinship.parentage_census(conn)
    assert got["people_with_a_parent"] == 0
    assert got["people_with_two_or_more_parents"] == 0


def test_a_record_read_as_both_son_and_daughter_is_flagged():
    conn = _db()
    _entry(conn, 1, "x")
    _rel(conn, 10, "son", "Geoffrey de Preston", 1)
    _rel(conn, 10, "daughter", "Geoffrey de Preston", 1)
    got = kinship.parentage_census(conn)
    assert got["people_read_as_son_and_daughter"] == 1


def test_audit_totals_are_counts_not_estimates():
    conn = _db()
    _entry(conn, 1, "Walter, son of Geoffrey de Preston, has letters.")
    _rel(conn, 10, "son", "Geoffrey de Preston", 1)
    _rel(conn, 10, "son", "Stephen de Preston", None)
    got = kinship.audit(conn)
    assert got["relationships"] == 2
    assert got["with_entry_id"] == 1
    assert got["entry_id_resolves"] == 1
    assert sum(r["n"] for r in got["by_role"]) == 2


# ---------------------------------------------------------------------------
# One father spelled twice is not two fathers
# ---------------------------------------------------------------------------

def test_one_father_spelled_two_ways_is_one_father():
    assert kinship.same_parent("Giles Daubeney", "Giles Daubeneye")
    assert kinship.same_parent("William de Burgo", "William Burgo")


def test_two_forenames_are_two_fathers_however_alike_the_surname():
    assert not kinship.same_parent("Jordan de Saukevill", "Andrew de Sakevill")


def test_a_father_and_a_mother_are_not_folded_together():
    # forename_key collapses a Latin feminine onto the masculine key, so
    # without the sex guard Nichola would be absorbed into Nicholas
    assert not kinship.same_parent("Nichola de Test", "Nicholas de Test")


def test_a_bare_forename_parent_does_not_absorb_a_named_one():
    assert not kinship.same_parent("Joan", "Joan de Test")


def test_a_spelling_variant_leaves_only_one_parent_on_the_record():
    conn = _db()
    _person(conn, 10, "Alice de Test")
    _entry(conn, 1, "x", "1300-01-01")
    _entry(conn, 2, "x", "1302-01-01")
    _rel(conn, 10, "daughter", "Giles Daubeney", 1)
    _rel(conn, 10, "daughter", "Giles Daubeneye", 2)
    assert kinship.conflicts(conn) == []


# ---------------------------------------------------------------------------
# What the dates may say
# ---------------------------------------------------------------------------

def test_a_generation_between_them_makes_two_men_probable():
    tier, why = kinship.date_verdict([(1290, 1295), (1350, 1360)])
    assert tier == "probable"
    assert "more than a generation" in why
    assert "1290 to 1295" in why and "1350 to 1360" in why


def test_a_short_separation_only_makes_it_possible():
    tier, why = kinship.date_verdict([(1290, 1295), (1305, 1310)])
    assert tier == "possible"
    assert "less than a generation" in why


def test_overlapping_years_are_not_proposed_at_all():
    # one span of life cannot hold two fathers, so a misread name is likelier
    tier, why = kinship.date_verdict([(1290, 1320), (1300, 1310)])
    assert tier == ""
    assert "overlap" in why


def test_the_weakest_separation_decides_it():
    # two clean generations and one near miss: the near miss is the verdict
    tier, _ = kinship.date_verdict([(1200, 1205), (1300, 1305), (1320, 1325)])
    assert tier == "possible"


def test_a_single_dated_parentage_decides_nothing():
    tier, why = kinship.date_verdict([(1290, 1295)], undated=1)
    assert tier == ""
    assert "fewer than two" in why
    assert "1 more parentage" in why


def test_no_verdict_is_ever_confirmed():
    # "confirmed" is a human's word, and this pass may not write it
    for windows in ([(1200, 1205), (1400, 1405)], [(1290, 1295), (1300, 1305)],
                    [(1290, 1320), (1300, 1310)], []):
        assert kinship.date_verdict(windows)[0] in ("", *kinship.MACHINE_TIERS)


def test_a_parentage_wider_than_a_life_fixes_no_window():
    conn = _db()
    _person(conn, 10, "Walter de Preston")
    for i, (yr, name) in enumerate([
            (1200, "Geoffrey de Preston"), (1290, "Geoffrey de Preston"),
            (1350, "Stephen de Preston")], start=1):
        _entry(conn, i, "x", f"{yr}-01-01")
        _rel(conn, 10, "son", name, i)
    c = kinship.conflicts(conn)[0]
    geoffrey = next(p for p in c["parents"] if p["name"].startswith("Geoffrey"))
    assert geoffrey["unusable"] is True
    assert c["tier"] == ""              # one usable window decides nothing
    assert "fewer than two" in c["why"]


# ---------------------------------------------------------------------------
# Proposals: written for a human, never acted on
# ---------------------------------------------------------------------------

def _three_prestons():
    conn = _db()
    _person(conn, 10, "Walter de Preston")
    for i, (yr, name) in enumerate([
            (1290, "Geoffrey de Preston"), (1295, "Geoffrey de Preston"),
            (1350, "Stephen de Preston"), (1360, "Stephen de Preston")], start=1):
        _entry(conn, i, "x", f"{yr}-01-01")
        _rel(conn, 10, "son", name, i)
    return conn


def _rows(path):
    import csv
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_a_separable_record_is_proposed_one_row_per_father(tmp_path):
    csv_path = tmp_path / "person_splits.csv"
    assert kinship.propose(_three_prestons(), str(csv_path), quiet=True) == 2
    rows = _rows(csv_path)
    assert {r["member"] for r in rows} == {"son of Geoffrey de Preston",
                                           "son of Stephen de Preston"}
    windows = {(r["from_year"], r["to_year"]) for r in rows}
    assert windows == {("1290", "1295"), ("1350", "1360")}


def test_every_proposed_row_is_proposed_and_says_who_proposed_it(tmp_path):
    csv_path = tmp_path / "person_splits.csv"
    kinship.propose(_three_prestons(), str(csv_path), quiet=True)
    for r in _rows(csv_path):
        assert r["status"] == "proposed"
        assert r["decided_by"] == kinship.PROPOSER
        assert "probable" in r["note"]
        assert "confirmed" not in r["note"]


def test_proposing_twice_does_not_duplicate_a_row(tmp_path):
    csv_path = tmp_path / "person_splits.csv"
    kinship.propose(_three_prestons(), str(csv_path), quiet=True)
    assert kinship.propose(_three_prestons(), str(csv_path), quiet=True) == 0
    assert len(_rows(csv_path)) == 2


def test_a_curators_decision_is_never_overwritten(tmp_path):
    import csv
    csv_path = tmp_path / "person_splits.csv"
    kinship.propose(_three_prestons(), str(csv_path), quiet=True)
    rows = _rows(csv_path)
    rows[0]["status"] = "confirmed"
    rows[0]["decided_by"] = "a human"
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    kinship.propose(_three_prestons(), str(csv_path), quiet=True)
    kept = [r for r in _rows(csv_path) if r["status"] == "confirmed"]
    assert len(kept) == 1 and kept[0]["decided_by"] == "a human"


def test_a_bare_forename_record_is_not_proposed(tmp_path):
    # "Joan" is a bucket a hundred women share; two fathers on it say nothing
    conn = _three_prestons()
    conn.execute("UPDATE persons SET canonical_name = 'Joan' WHERE id = 10")
    csv_path = tmp_path / "person_splits.csv"
    assert kinship.propose(conn, str(csv_path), quiet=True) == 0


def test_an_undated_parentage_is_written_with_its_reason_not_dropped(tmp_path):
    conn = _three_prestons()
    conn.execute("INSERT INTO entries (id, slug, entry_text) VALUES (9,'e9','x')")
    _rel(conn, 10, "son", "Paulinus de Preston", 9)
    csv_path = tmp_path / "person_splits.csv"
    kinship.propose(conn, str(csv_path), quiet=True)
    row = next(r for r in _rows(csv_path) if "Paulinus" in r["member"])
    assert row["from_year"] == "" and row["to_year"] == ""
    assert "no date" in row["note"]


def test_the_uncertainty_words_are_the_projects_own():
    # one scale, not a second one for the family layer to disagree with
    from etl.biography import _TIER_RANK
    assert set(kinship.TIERS) == set(_TIER_RANK)
    assert kinship.TIERS[-1] == "confirmed"
    assert "confirmed" not in kinship.MACHINE_TIERS


# ---------------------------------------------------------------------------
# Buckets: what propose() correctly declines to touch
# ---------------------------------------------------------------------------
# The owner, on /person/john-de-mowbray: "but also fyi parent events are also
# different? like you can't have 10 parents haha" -- eight distinct parents on
# one record. MAX_PARENTS=4 routes that population away from propose()'s
# per-parent date argument (unreliable at this scale) to propose_buckets,
# which flags the record as a whole instead.

def _mowbray_ish(n_parents=5):
    conn = _db()
    _person(conn, 10, "John de Mowbray")
    names = ["Roger de Mowbray", "William de Mowbray", "Thomas de Mowbray",
             "Richard de Mowbray", "Unger de Mowbray", "Fulk de Mowbray"]
    for i, name in enumerate(names[:n_parents], start=1):
        _entry(conn, i, "x", f"{1290 + i * 10}-01-01")
        _rel(conn, 10, "son", name, i)
    return conn


def test_a_bucket_is_not_proposed_by_propose(tmp_path):
    # more than MAX_PARENTS distinct parents: propose() correctly declines
    conn = _mowbray_ish(5)
    csv_path = tmp_path / "person_splits.csv"
    assert kinship.propose(conn, str(csv_path), quiet=True) == 0


def test_a_record_at_exactly_max_parents_is_propose_territory_not_buckets(tmp_path):
    conn = _mowbray_ish(kinship.MAX_PARENTS)
    csv_path = tmp_path / "person_splits.csv"
    assert kinship.propose_buckets(conn, str(csv_path), quiet=True) == 0


def test_propose_buckets_flags_it_with_every_parent_named(tmp_path):
    conn = _mowbray_ish(5)
    csv_path = tmp_path / "person_splits.csv"
    n = kinship.propose_buckets(conn, str(csv_path), quiet=True)
    assert n == 1
    rows = _rows(csv_path)
    assert len(rows) == 1
    row = rows[0]
    assert row["envelope"] == "johndemowbray"
    assert row["member"] == "many-parents"          # no space: a hint, not
    assert row["status"] == "proposed"               # an actionable name
    assert row["decided_by"] == kinship.BUCKET_PROPOSER
    assert row["from_year"] == "" and row["to_year"] == ""   # no window drawn
    for name in ("Roger de Mowbray", "William de Mowbray", "Thomas de Mowbray",
                 "Richard de Mowbray", "Unger de Mowbray"):
        assert name in row["evidence"]


def test_propose_buckets_skips_a_bare_forename_record(tmp_path):
    # "Joan" is a different, already-diagnosed bucket (is_unidentified_name)
    conn = _mowbray_ish(5)
    conn.execute("UPDATE persons SET canonical_name='Joan' WHERE id=10")
    csv_path = tmp_path / "person_splits.csv"
    assert kinship.propose_buckets(conn, str(csv_path), quiet=True) == 0


def test_propose_buckets_does_not_duplicate_on_rerun(tmp_path):
    csv_path = tmp_path / "person_splits.csv"
    kinship.propose_buckets(_mowbray_ish(5), str(csv_path), quiet=True)
    assert kinship.propose_buckets(_mowbray_ish(5), str(csv_path), quiet=True) == 0
    assert len(_rows(csv_path)) == 1


def test_child_role_counts_toward_parentage():
    # etl.people writes the sex-neutral "child" where the rolls do not say;
    # PARENT_ROLES omitting it undercounted every record read that way
    conn = _db()
    _entry(conn, 1, "x")
    _rel(conn, 10, "son", "Geoffrey de Preston", 1)
    _entry(conn, 2, "x")
    _rel(conn, 10, "child", "Paulinus de Preston", 2)
    got = kinship.parentage_census(conn)
    assert got["people_with_two_or_more_parents"] == 1


# ---------------------------------------------------------------------------
# Deciding, not queueing: act_on_unambiguous_parentage
# ---------------------------------------------------------------------------
# The owner: "i genearlly don't want to do a ton of editing (certainly not
# ~4000 things)... i mostly want to respond to flagged problems etc by
# readers." A proposal nobody will review is worse than a decision.

def _four_prestons_three_distinct():
    # three distinct fathers, all male-reading: Geoffrey, Paulinus, Stephen,
    # each pair more than a generation (40 years) apart at the narrowest
    conn = _db()
    _person(conn, 10, "Walter de Preston")
    for i, (yr, name) in enumerate([
            (1290, "Geoffrey de Preston"), (1295, "Geoffrey de Preston"),
            (1350, "Paulinus de Preston"), (1360, "Paulinus de Preston"),
            (1410, "Stephen de Preston"), (1415, "Stephen de Preston")], start=1):
        _entry(conn, i, "x", f"{yr}-01-01")
        _rel(conn, 10, "son", name, i)
    return conn


def test_three_distinct_parents_are_promoted_to_acted(tmp_path):
    csv_path = tmp_path / "person_splits.csv"
    kinship.propose(_four_prestons_three_distinct(), str(csv_path), quiet=True)
    n = kinship.act_on_unambiguous_parentage(str(csv_path), quiet=True)
    rows = _rows(csv_path)
    assert n == len(rows) == 3
    assert all(r["status"] == "acted" for r in rows)
    assert all(r["decided_by"] == kinship.PROPOSER for r in rows)   # unchanged
    assert all("distinct parents" in r["note"] for r in rows)


def test_two_same_sex_parents_are_promoted(tmp_path):
    # two different men both called father: Geoffrey and Paulinus, both male
    csv_path = tmp_path / "person_splits.csv"
    kinship.propose(_three_prestons(), str(csv_path), quiet=True)   # 2 fathers
    n = kinship.act_on_unambiguous_parentage(str(csv_path), quiet=True)
    rows = _rows(csv_path)
    assert n == 2
    assert all(r["status"] == "acted" for r in rows)
    assert all("same sex" in r["note"] for r in rows)


def test_two_opposite_sex_parents_are_left_proposed(tmp_path):
    # a father and a mother -- not a conflict, must not be promoted
    conn = _db()
    _person(conn, 10, "Walter de Preston")
    for i, (yr, name) in enumerate([
            (1290, "Geoffrey de Preston"), (1295, "Geoffrey de Preston"),
            (1350, "Isabel de Preston"), (1360, "Isabel de Preston")], start=1):
        _entry(conn, i, "x", f"{yr}-01-01")
        _rel(conn, 10, "son", name, i)
    csv_path = tmp_path / "person_splits.csv"
    kinship.propose(conn, str(csv_path), quiet=True)
    n = kinship.act_on_unambiguous_parentage(str(csv_path), quiet=True)
    assert n == 0
    assert all(r["status"] == "proposed" for r in _rows(csv_path))


def test_a_bucket_row_is_always_promoted(tmp_path):
    csv_path = tmp_path / "person_splits.csv"
    kinship.propose_buckets(_mowbray_ish(5), str(csv_path), quiet=True)
    n = kinship.act_on_unambiguous_parentage(str(csv_path), quiet=True)
    rows = _rows(csv_path)
    assert n == 1
    assert rows[0]["status"] == "acted"
    assert rows[0]["decided_by"] == kinship.BUCKET_PROPOSER   # unchanged
    assert rows[0]["member"] == "many-parents"                # never actioned
    # as a NAME: still a hint, not a surname-move -- apply_confirmed_splits
    # would skip it (" " not in "many-parents" is false; guarded by decided_by)


def test_a_confirmed_or_rejected_row_is_never_touched(tmp_path):
    csv_path = tmp_path / "person_splits.csv"
    kinship.propose(_four_prestons_three_distinct(), str(csv_path), quiet=True)
    rows = _rows(csv_path)
    rows[0]["status"] = "confirmed"
    rows[0]["decided_by"] = "a human"
    rows[1]["status"] = "rejected"
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        import csv as _csv
        w = _csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    n = kinship.act_on_unambiguous_parentage(str(csv_path), quiet=True)
    after = _rows(csv_path)
    assert n == 1                                    # only the third row moves
    kept = {r["member"]: r["status"] for r in after}
    statuses = list(kept.values())
    assert "confirmed" in statuses and "rejected" in statuses and "acted" in statuses


def test_promoting_twice_is_idempotent(tmp_path):
    csv_path = tmp_path / "person_splits.csv"
    kinship.propose(_four_prestons_three_distinct(), str(csv_path), quiet=True)
    kinship.act_on_unambiguous_parentage(str(csv_path), quiet=True)
    again = kinship.act_on_unambiguous_parentage(str(csv_path), quiet=True)
    assert again == 0
    assert all(r["status"] == "acted" for r in _rows(csv_path))


def test_a_non_kinship_row_is_never_promoted(tmp_path):
    # this function only ever moves its own two proposers' rows
    csv_path = tmp_path / "person_splits.csv"
    import csv as _csv
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        w = _csv.DictWriter(f, fieldnames=[
            "envelope", "member", "label", "from_year", "to_year",
            "evidence", "status", "decided_by", "note"])
        w.writeheader()
        w.writerow({"envelope": "someone", "member": "dead-by-1300",
                   "label": "x", "from_year": "", "to_year": "",
                   "evidence": "x", "status": "proposed",
                   "decided_by": "etl.personsplit.deaths", "note": ""})
    n = kinship.act_on_unambiguous_parentage(str(csv_path), quiet=True)
    assert n == 0
    assert _rows(csv_path)[0]["status"] == "proposed"
