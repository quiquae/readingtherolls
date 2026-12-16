"""Anti-duplication guard: every shared vocabulary and helper lives in exactly
one designated home.

The 2026-07-20 audit found six name-folding implementations, five particle
lists, four forename lexicons, three Latin-surname-head sets, three act-type
vocabularies and ~30 hand-rolled sqlite connects — several already disagreeing
and producing wrong data. These tests make the codebase REJECT a second copy:
if one appears, the test names the offending file and where the one home is.

When a test here fails, the fix is almost never "update the test" — it is
"import from the home instead of re-declaring".
"""
from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


# NOT OURS OR NO LONGER OURS. `scripts/ref/.venv` is a 37 MB virtualenv of
# third-party packages sitting inside the tree (untracked, gitignored) and
# `scripts/archive/` is code kept for the record and deliberately frozen;
# holding either to a house rule is noise, and the first scan of scripts/
# duly reported pygments and geopy for declaring a User-Agent.
SKIP = (".venv", "site-packages", "archive", "__pycache__", "node_modules")


def _py_files(*roots: str):
    for root in roots:
        for p in (REPO / root).rglob("*.py"):
            if "tests" in p.parts or p.name.startswith("test_"):
                continue
            if any(s in p.parts for s in SKIP):
                continue
            yield p


def _offenders(pattern: str, *roots: str, allow: tuple[str, ...] = ()) -> list[str]:
    rx = re.compile(pattern)
    out = []
    for p in _py_files(*roots):
        rel = str(p.relative_to(REPO))
        if rel in allow:
            continue
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if rx.search(line):
                out.append(f"{rel}:{i}: {line.strip()[:80]}")
    return out


def test_one_sqlite_connect():
    """All DB opens go through etl.db.connect / web.db.connect (Row factory +
    busy_timeout against the OCR writers' locks)."""
    bad = _offenders(r"\bsqlite3\.connect\(", "etl", "web",
                     allow=("etl/db.py", "web/db.py",
                            "web/scripts/make_fixture_db.py"))
    assert not bad, "raw sqlite3.connect — use etl.db.connect:\n" + "\n".join(bad)


def test_one_curl():
    """All HTTP goes through etl.net (retries, exit-code checks, one UA).

    SCRIPTS TOO, since 2026-09-22. This rule read only etl/ and web/, and
    every instrument in scripts/ had therefore grown its own curl: eight of
    them, differing in whether they followed redirects, whether they sent a
    User-Agent, whether they could tell an unreachable host from a 404, and
    one that asked curl for %{header_json} and dug a header back out of the
    JSON with a regex. The rule was right and simply was not being applied
    where the duplication was. Nothing in scripts/ needs an exception."""
    # MATCHED ON THE LIST, NOT ON THE CALL. This read
    # `subprocess.run(["curl"` and so missed `cmd = ["curl", ...]` followed
    # by `subprocess.run(cmd)` one line later -- scripts/ia_volumes.py,
    # which built its argv in a variable because it had an optional flag.
    # A guard defeated by naming a variable is not a guard.
    bad = _offenders(r'=\s*\[\s*"curl"|\(\s*\[\s*"curl"', "etl", "web",
                     "scripts", allow=("etl/net.py",))
    assert not bad, "raw curl — use etl.net:\n" + "\n".join(bad)


def test_one_user_agent():
    """One User-Agent, built by etl.net.user_agent."""
    bad = _offenders(r'(?:UA|USER_AGENT)\s*=\s*\(?\s*["\']', "etl", "web",
                     "scripts", allow=("etl/net.py",))
    assert not bad, "hand-written User-Agent — use etl.net.user_agent:\n" + "\n".join(bad)


def test_one_ia_url_builder():
    """archive.org URLs come from etl.urls (ia_details/ia_download/…).

    scripts/ too, since 2026-09-22: ia_volumes.py hand-built a metadata URL
    beside an etl.urls.ia_metadata that already returned it."""
    bad = _offenders(r'f?"https?://archive\.org/(?:details|download|metadata)/',
                     "etl", "web", "scripts", allow=("etl/urls.py",))
    assert not bad, "hand-built IA URL — use etl.urls:\n" + "\n".join(bad)


def test_one_particle_lexicon():
    """Name particles are declared only in etl/nameparts.py."""
    bad = _offenders(r'^_?PARTICLES?\s*=\s*[\(\{\[]|^_?PARTICLES?\s*=\s*r?"',
                     "etl", "web", allow=("etl/nameparts.py",))
    # persons.py aliases the shared regex; an alias is fine, a literal is not
    bad = [b for b in bad if "PARTICLE_RE" not in b]
    assert not bad, "second particle list — etl/nameparts.py is the home:\n" + "\n".join(bad)


def test_one_forename_lexicon():
    """Forename sets are declared in etl/persons.py + etl/forenames.py only."""
    bad = _offenders(r"^_?FORENAMES?\s*=\s*\{", "etl", "web",
                     allow=("etl/persons.py",))
    bad = [b for b in bad if "ALL_FORENAMES_LC" not in b]
    assert not bad, ("second forename lexicon — persons.FORENAMES / "
                     "forenames.ALL_FORENAMES_LC are the homes:\n" + "\n".join(bad))


def test_one_latin_head_set():
    """Latin compound-surname heads live in etl/nameparts.py only."""
    bad = _offenders(r"LATIN_SURNAME_HEADS\s*=\s*\{", "etl", "web",
                     allow=("etl/nameparts.py",))
    bad = [b for b in bad if "NP_LATIN_HEADS" not in b]   # a derived alias is fine
    assert not bad, "second Latin-head set — etl/nameparts.py is the home:\n" + "\n".join(bad)


def test_one_month_table():
    """Month vocabulary is etl/dates.py's MONTHS/MONTH_ALT; no private month
    alternations elsewhere (the OCR repair map _MONTH_FIX is a repair table,
    not a vocabulary, and is allowed)."""
    bad = _offenders(r'"Jan\|Feb\|Mar|\bjan"?\s*:\s*1\b', "etl", "web",
                     allow=("etl/dates.py",))
    assert not bad, "second month table — etl/dates.py is the home:\n" + "\n".join(bad)


def test_one_reign_source():
    """Reign dates: etl/config.py MONARCHS (+ etl/aalt/reigns.py extension).
    Nobody else may restate an accession date."""
    bad = _offenders(r'"1272-11-(?:17|20)"', "etl", "web",
                     allow=("etl/config.py",))
    assert not bad, "restated accession date — import etl.config.MONARCHS:\n" + "\n".join(bad)


def test_title_vocabulary_superset():
    """The web layer's curated office lists stay within the one extraction
    vocabulary, so an office the site can single-out is always extractable."""
    import sys
    sys.path.insert(0, str(REPO))
    from etl.relations import TITLE_WORDS
    # web/offices.py, not web/app.py: the September route split moved
    # it there and left this import behind. Fixed on both sides of
    # this merge independently; the comment is the only difference.
    from web.offices import _SINGLE_HOLDER_OFFICES
    missing = set(_SINGLE_HOLDER_OFFICES) - set(TITLE_WORDS)
    assert not missing, (
        f"web office words not extractable by relations.TITLE_WORDS: {missing}")


def test_county_labels_are_derived_not_declared():
    """County-label aliases are LEARNED from the data (derive_county_aliases:
    the polygon file names the canon; co-occurrence votes map every other
    label). COUNTY_NORMALIZE holds only policy judgments evidence cannot
    settle, so it must stay small — if this fails, you have hand-declared a
    derivable fact; delete it and let the derivation learn it."""
    import sys
    sys.path.insert(0, str(REPO))
    from etl.geofill import COUNTY_NORMALIZE
    assert len(COUNTY_NORMALIZE) <= 60, (
        f"COUNTY_NORMALIZE has {len(COUNTY_NORMALIZE)} entries — labels like"
        " 'Salop'/'Berks' are derivable by derive_county_aliases(); only"
        " policy calls (Tyne and Wear, realm dedups) belong here")


def test_place_identities_live_in_decisions_csv():
    """Place identity/non-identity pairs live in data/aalt/place_decisions.csv
    (editable, each row citing its evidence), never in code dicts."""
    import csv as _csv
    import sys
    sys.path.insert(0, str(REPO))
    from etl.geofill import PLACE_DECISIONS_CSV, load_place_decisions
    path = REPO / PLACE_DECISIONS_CSV
    assert path.exists(), f"missing {PLACE_DECISIONS_CSV}"
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(_csv.DictReader(f))
    assert rows, "decisions file is empty"
    noteless = [r["name_a"] for r in rows if not (r.get("note") or "").strip()]
    assert not noteless, f"decisions without evidence notes: {noteless}"
    bad_verdict = {r.get("verdict") for r in rows} - {"same", "distinct"}
    assert not bad_verdict, f"unknown verdicts: {bad_verdict}"
    # provenance contract: every row says WHO decided and carries a status;
    # a bare 'proposed' same-row must not act, and an 'acted' one must carry
    # the measurement that let a pass take it without a person.
    unattributed = [r["name_a"] for r in rows
                    if not (r.get("decided_by") or "").strip()]
    assert not unattributed, f"decisions without decided_by: {unattributed}"
    from etl.io import ACTED, CONFIRMED, PROPOSED, REJECTED
    bad_status = ({(r.get("status") or "").strip() for r in rows}
                  - {PROPOSED, ACTED, CONFIRMED, REJECTED})
    assert not bad_status, f"unknown statuses: {bad_status}"
    same, distinct = load_place_decisions(str(path))
    assert distinct, "expected distinct decisions (they act at any status)"
    applied = {s for lst in same.values() for s in lst}
    proposed_same = [r for r in rows
                     if r["verdict"] == "same" and r["status"] == PROPOSED]
    held = [r for r in proposed_same if r["name_a"] not in applied]
    assert len(held) == len(proposed_same), (
        "a machine-proposed 'same' row was applied without confirmation")
    # An acted row is a decision the machine took for itself, so the file has
    # to hold enough to overrule it: who, and on what measure. A number in the
    # note is what makes it checkable rather than an assurance.
    acted = [r for r in rows if r["status"] == ACTED]
    assert acted, ("nothing is acted: every proposal is still a job for a"
                   " person, which is the queue this contract was widened for")
    thin = [r["name_a"] for r in acted
            if not any(ch.isdigit() for ch in (r.get("note") or ""))]
    assert not thin, f"acted without a measured reason: {thin}"
    unacted = [r["name_a"] for r in acted if r["name_a"] not in applied]
    assert not unacted, f"acted rows that do not act: {unacted}"
    # and no resurrected code-level identity dicts
    bad = _offenders(r"LOCATION_ALIASES\s*=\s*\{|PLACE_NOT_SAME\s*=\s*\{",
                     "etl", "web", allow=())
    assert not bad, ("place identities hardcoded again — the decisions CSV"
                     " is the home:\n" + "\n".join(bad))


def test_person_splits_follow_the_contract():
    """person_splits.csv obeys machine-proposes-human-disposes: attribution
    is confirmed-gated in the web layer, every row is attributed, and the
    file exists once proposals have run (it is created by the proposer)."""
    import csv as _csv
    import sys
    sys.path.insert(0, str(REPO))
    from etl.personsplit import PERSON_SPLITS_CSV
    path = REPO / PERSON_SPLITS_CSV
    if not path.exists():
        return                       # proposer not yet run in this checkout
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(_csv.DictReader(f))
    assert rows, "splits file exists but is empty"
    from etl.io import PROPOSED, ACTED, CONFIRMED, REJECTED
    for r in rows:
        assert (r.get("decided_by") or "").strip(), f"unattributed: {r}"
        # The vocabulary lives in etl.io, not here: ACTED is a pass promoting
        # its own proposal where the corpus answers mechanically; CONFIRMED
        # and REJECTED stay human words.
        assert (r.get("status") or "") in (PROPOSED, ACTED, CONFIRMED, REJECTED), r
        assert (r.get("evidence") or "").strip(), f"evidence-free: {r}"
