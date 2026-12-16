"""Subject-term proposals: the curator owns the file, and nothing acts unread."""
import csv
import pathlib

from etl.subjecttags import (SUBJECT_TERMS_CSV, TERM_FIELDS, approved_terms,
                             load_subject_terms, propose, tagged_entries)
from etl.tests.test_subjectvocab import _db

REPO = pathlib.Path(__file__).resolve().parents[2]


def _rows(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_every_proposal_is_attributed_and_carries_its_evidence(tmp_path):
    conn = _db()
    path = str(tmp_path / "subject_terms.csv")
    n = propose(conn, path, quiet=True, min_uses=1)
    assert n == 4
    for r in _rows(path):
        assert r["status"] == "proposed"
        assert r["decided_by"].strip()
        assert r["evidence"].strip(), f"no evidence grade: {r}"
        assert r["note"].strip(), f"no note: {r}"
        assert r["index_volumes"] and r["corpus_volumes"]
        assert r["confidence"] in ("exact", "inferred", "uncertain"), r


def test_a_proposal_says_how_far_its_evidence_goes_and_why_it_is_here(tmp_path):
    """The two columns that are easy to confuse: `status` is the human's, and
    it is 'proposed' on every row here; `confidence` is the machine's."""
    conn = _db()
    path = str(tmp_path / "subject_terms.csv")
    propose(conn, path, quiet=True, min_uses=1)
    rows = {r["term"].lower(): r for r in _rows(path)}
    borne_out = rows["pardon"]
    assert borne_out["status"] == "proposed"
    assert borne_out["confidence"] == "exact"
    assert borne_out["evidence"] == "cited pages bear it out"
    assert "family name" in borne_out["note"], "a contested row says so"


def test_the_machine_may_correct_its_own_numbers_and_only_its_own(tmp_path):
    """A stale count is worse than no count: the first pass reported entry
    totals from the full-text index, which offered 34,030 entries for
    "Herrings" where 451 say the word. Re-running fixes the machine's own rows
    and nobody else's."""
    conn = _db()
    path = str(tmp_path / "subject_terms.csv")
    propose(conn, path, quiet=True, min_uses=1)
    rows = _rows(path)
    for r in rows:
        r["corpus_entries"] = "999999"
    rows[0]["status"] = "confirmed"
    rows[0]["decided_by"] = "a curator"
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=TERM_FIELDS)
        w.writeheader()
        w.writerows(rows)
    assert propose(conn, path, quiet=True, min_uses=1) == 0
    after = load_subject_terms(path)
    assert after[rows[0]["term"].lower()]["corpus_entries"] == "999999", \
        "a decided row is left exactly as found"
    for term, r in after.items():
        if term != rows[0]["term"].lower():
            assert r["corpus_entries"] != "999999", f"not refreshed: {term}"


def test_a_proposal_the_machine_stops_making_is_withdrawn(tmp_path):
    """Refreshing only what still fires is not enough. Fixing the matcher
    stopped some rows firing at all, and one of them was the Alien/Alienations
    pair that motivated the fix: it would have stayed in the file asserting the
    two are one thing, with the numbers that first put it there."""
    conn = _db()
    path = str(tmp_path / "subject_terms.csv")
    propose(conn, path, quiet=True, min_uses=1)
    rows = _rows(path)
    stale = dict(rows[0], term="Nolongeraterm", status="proposed",
                 decided_by="claude-opus-5")
    curated = dict(rows[0], term="Curatorskeep", status="confirmed",
                   decided_by="a curator")
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=TERM_FIELDS)
        w.writeheader()
        w.writerows(rows + [stale, curated])
    propose(conn, path, quiet=True, min_uses=1)
    after = load_subject_terms(path)
    assert "nolongeraterm" not in after, "the machine's own dead row stays"
    assert "curatorskeep" in after, "a human's row is never withdrawn"


def test_a_rerun_does_not_touch_a_row_a_human_has_decided(tmp_path):
    """The failure this guards against has happened here before: a pass that
    rewrites its own audit file destroys the curator's work silently."""
    conn = _db()
    path = str(tmp_path / "subject_terms.csv")
    propose(conn, path, quiet=True, min_uses=1)
    rows = _rows(path)
    rows[0]["status"] = "confirmed"
    rows[0]["decided_by"] = "a curator"
    rows[0]["note"] = "checked against the 1327 volume by hand"
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=TERM_FIELDS)
        w.writeheader()
        w.writerows(rows)
    decided = rows[0]["term"]
    assert propose(conn, path, quiet=True, min_uses=1) == 0
    after = load_subject_terms(path)[decided.lower()]
    assert after["status"] == "confirmed"
    assert after["decided_by"] == "a curator"
    assert after["note"] == "checked against the 1327 volume by hand"


def test_only_a_confirmed_term_is_allowed_to_act(tmp_path):
    conn = _db()
    path = str(tmp_path / "subject_terms.csv")
    propose(conn, path, quiet=True, min_uses=1)
    assert approved_terms(path) == set()
    rows = _rows(path)
    rows[0]["status"] = "confirmed"
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=TERM_FIELDS)
        w.writeheader()
        w.writerows(rows)
    assert approved_terms(path) == {rows[0]["term"].lower()}


def test_a_term_reaches_every_volume_that_uses_the_word(tmp_path):
    """The point of the exercise: volume B never indexed 'pilgrimage', and its
    entry is still about it."""
    conn = _db()
    ids = tagged_entries(conn, "pilgrimage")
    vols = {r[0] for r in conn.execute(
        f"SELECT volume_id FROM entries WHERE id IN"
        f" ({','.join(str(i) for i in sorted(ids))})")}
    assert vols == {1, 2}


def test_the_shipped_file_obeys_the_provenance_contract():
    """data/aalt/subject_terms.csv is a decisions file like person_splits.csv:
    attributed, statused, never a bare assertion."""
    path = REPO / SUBJECT_TERMS_CSV
    if not path.exists():
        return                        # proposer not yet run in this checkout
    rows = _rows(path)
    assert rows, "terms file exists but is empty"
    assert set(rows[0]) == set(TERM_FIELDS)
    for r in rows:
        assert (r.get("decided_by") or "").strip(), f"unattributed: {r}"
        assert (r.get("status") or "") in ("proposed", "confirmed"), r
        assert (r.get("note") or "").strip(), f"note-free: {r}"
    terms = [r["term"].lower() for r in rows]
    assert len(terms) == len(set(terms)), "the same term proposed twice"
