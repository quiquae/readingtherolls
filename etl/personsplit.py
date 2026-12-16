"""Person-separation infrastructure (task #6): the conflation envelopes — one
"Hugh le Despenser" record standing for 3-4 real men — must be split so each entry
is attributed to the right individual.

Auto-clustering is genuinely hard: the Despensers were CONTEMPORANEOUS (father and
son both active 1310-26), so date gaps can't separate them — it needs the title /
relation / co-mention signals, and many bare-name entries stay ambiguous. So this
module builds the honest first piece: DETECTION + EVIDENCE into a review queue
(`person_split_candidates`), never an auto-split. A curator (or a later, richer
disambiguation pass) works the queue; nothing mutates the person graph here.

Deterministic, idempotent, no text generated.
"""
from __future__ import annotations

import json
import sqlite3

from etl.db import connect as db_connect
import sys


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        "CREATE TABLE IF NOT EXISTS person_split_candidates ("
        " person_id INTEGER PRIMARY KEY, canonical_name TEXT, n_entries INTEGER,"
        " year_min INTEGER, year_max INTEGER, span INTEGER, n_offices INTEGER,"
        " n_relations INTEGER, evidence TEXT, status TEXT DEFAULT 'open');")


def _decade_histogram(years: list[int]) -> dict:
    h: dict[int, int] = {}
    for y in years:
        d = (y // 10) * 10
        h[d] = h.get(d, 0) + 1
    return dict(sorted(h.items()))


def detect(conn: sqlite3.Connection, min_span: int = 70, min_entries: int = 8,
           quiet: bool = False) -> int:
    """Flag every person whose dated entries span more than a plausible lifetime,
    recording the evidence a reviewer needs to decide the split."""
    conn.row_factory = sqlite3.Row          # this function reads rows by column name
    ensure_schema(conn)
    conn.execute("DELETE FROM person_split_candidates")
    # death bounds (upper bounds, interval epistemology — etl.life_events):
    # attested-dead-by dates strengthen the evidence a reviewer sees
    try:
        from etl.life_events import death_boundaries
        deaths = death_boundaries(conn)
    except Exception:
        deaths = {}
    made = 0
    rows = conn.execute(
        "SELECT p.id, p.canonical_name,"
        " count(DISTINCT e.id) n,"
        " min(CAST(substr(e.entry_date,1,4) AS INT)) y0,"
        " max(CAST(substr(e.entry_date,1,4) AS INT)) y1"
        " FROM persons p JOIN entry_persons ep ON ep.person_id = p.id"
        " JOIN entries e ON e.id = ep.entry_id"
        " WHERE e.entry_date IS NOT NULL"
        " GROUP BY p.id HAVING (y1 - y0) > ? AND n >= ?", (min_span, min_entries))
    for r in rows.fetchall():
        pid, name, n, y0, y1 = r["id"], r["canonical_name"], r["n"], r["y0"], r["y1"]
        years = [x[0] for x in conn.execute(
            "SELECT CAST(substr(e.entry_date,1,4) AS INT) FROM entry_persons ep"
            " JOIN entries e ON e.id = ep.entry_id WHERE ep.person_id = ?"
            " AND e.entry_date IS NOT NULL", (pid,)).fetchall()]
        # distinguishing signals a splitter/curator will use
        offices = [x[0] for x in conn.execute(
            "SELECT DISTINCT title FROM offices o JOIN office_holders h ON h.office_id=o.id"
            " WHERE h.person_id=?", (pid,)).fetchall()] if _has(conn, "offices") else []
        n_rel = conn.execute(
            "SELECT count(*) FROM person_relationships WHERE person_id=? OR related_person_id=?",
            (pid, pid)).fetchone()[0] if _has(conn, "person_relationships") else 0
        ev = {"decades": _decade_histogram(years), "offices": offices[:12]}
        death = deaths.get(pid)
        if death:
            after = sum(1 for y in years if y > int(death[:4]))
            ev["death_bound"] = death
            ev["entries_after_death"] = after
        evidence = json.dumps(ev, ensure_ascii=False)
        conn.execute(
            "INSERT INTO person_split_candidates (person_id, canonical_name, n_entries,"
            " year_min, year_max, span, n_offices, n_relations, evidence)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (pid, name, n, y0, y1, y1 - y0, len(offices), n_rel, evidence))
        made += 1
    conn.commit()
    if not quiet:
        print(f"personsplit.detect: {made} conflation candidates flagged", file=sys.stderr)
    return made


def _has(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                        (table,)).fetchone() is not None


# ---------------------------------------------------------------------------
# Durable, editable splits — the person analogue of place_decisions.csv.
#
# The split evidence is the EDITORS' own: the printed indexes distinguish
# contemporaries with generational qualifiers ("Despenser, Hugh le, the
# elder" / "the younger" — 770 index records carry one; date arithmetic
# could never separate father and son active in the same years). A split
# row is keyed by the envelope's NAME FOLD, never a person id, so it
# survives every rebuild. Same provenance contract as places: machine rows
# are status=proposed and only ever produce a HINT on the person page;
# entry attribution (destructive display) waits for a human 'confirmed'.
# Attribution itself flows through the editors' page references — never
# through invented date windows.
# ---------------------------------------------------------------------------

PERSON_SPLITS_CSV = "data/aalt/person_splits.csv"
# Two surnames this alike are one name spelled twice, not two men. The same
# cut the place matcher uses, for the same reason.
SAME_NAME_RATIO = 0.66
# every row says who put it there; the file's contract is that nothing is
# unattributed
PROPOSER = "etl.personsplit"
# WHO COUNTS AS A MACHINE. The applier's contract is that a machine may not
# confirm its own proposal, and it used to test `decided_by in (PROPOSER, "")`
# against the single literal "etl.personsplit". Every other proposer in this
# file and in etl/kinship.py writes a LONGER name -- "etl.personsplit.deaths",
# "etl.personsplit.spouses", "etl.kinship", "etl.kinship.buckets" -- and a
# model writes its own ("claude-fable-5"). All of them passed the test, so
# 3,847 of the 3,985 rows in the file could have confirmed themselves. The
# gate is now a prefix test, because a name that starts with a module path or
# a model family is not a curator however it continues.
MACHINE_DECIDERS = ("etl.", "claude-", "gpt-", "gemini-", "llama-")


def decided_by_machine(decided_by: str | None) -> bool:
    """True when nothing human stands behind this row.

    Unattributed counts as machine: the file's contract is that every row
    says who put it there, so a blank is a row nobody has vouched for.
    """
    name = (decided_by or "").strip().lower()
    return not name or name.startswith(MACHINE_DECIDERS)
SPLIT_FIELDS = ["envelope", "member", "label", "from_year", "to_year",
                "evidence", "status", "decided_by", "note"]


def _append_split_rows(csv_path: str, rows: list) -> None:
    """Append proposal rows, migrating the file to the current column set
    first (older files lacked label/from_year/to_year); existing rows are
    preserved value-for-value, only widened.

    The envelope key is folded on the way out as well as on the way in. It is
    the key every reader looks a record up by, one proposer wrote it as the
    plain name, and a file whose key means two things is a file whose rows go
    unread."""
    import csv
    import os
    from etl.textnorm import fold_name
    existing_rows = []
    if os.path.exists(csv_path):
        with open(csv_path, encoding="utf-8", newline="") as f:
            rdr = csv.DictReader(f)
            existing_rows = list(rdr)
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=SPLIT_FIELDS)
        w.writeheader()
        for r in existing_rows + rows:
            out = {k: r.get(k, "") for k in SPLIT_FIELDS}
            out["envelope"] = fold_name(out["envelope"] or "")
            w.writerow(out)

# The editors' generational formulae, measured in the corpus (770 records);
# a closed printed vocabulary, not an invented list.
import re as _re

QUALIFIER_RE = _re.compile(
    r"\b(the elder|the younger|senior|junior|the father|the son)\b", _re.I)


def load_person_splits(path: str = PERSON_SPLITS_CSV) -> dict:
    """-> {envelope_fold: [rows]}. Any status may render a hint; only
    status=confirmed rows may drive entry attribution.

    The key is FOLDED on the way in. Every caller looks a record up by
    ``fold_name(canonical_name)``, and one proposer wrote the envelope as the
    plain name instead ("John Market" where the rest of the file says
    "johnmarket"), so 83 proposals -- including the Market/Weston finding the
    owner kept hitting -- were in the file and invisible on the page. Folding
    on read makes both spellings of the key resolve, whatever a hand-edited
    row says."""
    import csv
    import os
    from etl.textnorm import fold_name
    out: dict[str, list] = {}
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            env = fold_name((row.get("envelope") or "").strip())
            if env:
                out.setdefault(env, []).append(row)
    return out


def propose_from_index(conn: sqlite3.Connection, csv_path: str = PERSON_SPLITS_CSV,
                       quiet: bool = False) -> int:
    """Machine proposals from the editors' distinguishers: an envelope whose
    fold the indexes print with BOTH generations becomes proposed member
    rows. Appends only envelope+member keys not already in the file — the
    curator owns every existing row."""
    import csv
    import os
    from etl.forenames import ALL_FORENAMES_LC
    from etl.people import person_index
    from etl.textnorm import fold_name
    conn.row_factory = sqlite3.Row
    groups: dict[str, dict] = {}
    for r in conn.execute(
            "SELECT headword, forename, description, raw, volume_ia_id"
            " FROM printed_index WHERE entry_type='person' AND ("
            " forename LIKE '%elder%' OR forename LIKE '%younger%'"
            " OR description LIKE '%elder%' OR description LIKE '%younger%'"
            " OR forename LIKE '%senior%' OR forename LIKE '%junior%'"
            " OR description LIKE '%senior%' OR description LIKE '%junior%')"):
        if fold_name(r["headword"] or "") in ALL_FORENAMES_LC:
            continue                      # 'John, John' ditto artefacts
        text = f"{r['forename'] or ''} {r['description'] or ''}"
        m = QUALIFIER_RE.search(text)
        if not m:
            continue
        base = QUALIFIER_RE.sub("", f"{r['forename'] or ''} {r['headword']}")
        env = fold_name(base)
        if not env:
            continue
        g = groups.setdefault(env, {})
        g.setdefault(m.group(1).lower(), []).append(
            f"'{(r['raw'] or '').strip()[:90]}' ({r['volume_ia_id']})")
    pidx = person_index(conn)
    existing = {(r.get("envelope"), r.get("member"))
                for rows in load_person_splits(csv_path).values() for r in rows}
    new_rows = []
    for env, quals in sorted(groups.items()):
        if len(quals) < 2 or env not in pidx:
            continue
        for q, lines in sorted(quals.items()):
            if (env, q) in existing:
                continue
            new_rows.append({
                "envelope": env, "member": q,
                "evidence": "; ".join(lines[:2]),
                "status": "proposed", "decided_by": "claude-fable-5",
                "note": "the editors index both generations under this name"})
    if new_rows:
        _append_split_rows(csv_path, new_rows)
    if not quiet:
        print(f"personsplit: proposed {len(new_rows)} member rows"
              f" ({len({r['envelope'] for r in new_rows})} envelopes)"
              " from the editors' distinguishers", file=sys.stderr)
    return len(new_rows)


def propose_from_deaths(conn: sqlite3.Connection,
                        csv_path: str = PERSON_SPLITS_CSV,
                        quiet: bool = False) -> int:
    """Machine proposals from the rolls' OWN separations, not the editors'.

    Where a record buries a man and then names a man of that name alive with a
    DIFFERENT wife, it holds two households and so two men. `life_events.
    lifetimes` does the cutting; this writes each band out as a member row a
    curator can confirm, with the years it covers and the entry the death was
    read from. Deaths in isolation propose nothing: a record with one death and
    no life after it is one man, however long the entries run.

    Machine rows, so status='proposed'. The reader's page never lists them
    beside the editors' members -- the Lifetimes roster is where they are
    shown, with their sources -- until a human confirms one."""
    from etl.life_events import lifetimes
    from etl.textnorm import fold_name
    conn.row_factory = sqlite3.Row
    existing = {(r.get("envelope"), r.get("member"))
                for rows in load_person_splits(csv_path).values() for r in rows}
    new_rows: list[dict] = []
    for p in conn.execute(
            "SELECT id, canonical_name FROM persons WHERE id IN"
            " (SELECT person_id FROM person_split_candidates)").fetchall():
        lives = lifetimes(conn, p["id"])
        if not lives["cuts"]:
            continue
        env = fold_name(p["canonical_name"] or "")
        if not env:
            continue
        for b in lives["bands"]:
            # Keyed by the year the band closes, which is a fact of the rolls
            # and survives a rebuild; a band the rolls never close is keyed by
            # the year it opens. NO SPACE IN THE KEY, which is what tells
            # apply_confirmed_splits it is not a second surname to move entries
            # onto: a band is a window, and the window is what places it.
            member = (f"dead-by-{b['death'][:4]}" if b["death"]
                      else f"after-{b['y0']}")
            if (env, member) in existing:
                continue
            existing.add((env, member))
            why = (f"dead by {b['death'][:4]}, /entry/{b['death_slug']}"
                   if b["death"] else "no death recorded")
            if b["spouses"]:
                why += f"; wife {b['spouses'][0]['name']}"
            new_rows.append({
                "envelope": env, "member": member,
                # the key is machine-readable, the label is what a curator
                # reads, and they are not the same string
                "label": f"{p['canonical_name']}, "
                         + (f"dead by {b['death'][:4]}" if b["death"]
                            else f"after {b['y0']}"),
                "from_year": b["y0"] or "", "to_year": b["y1"] or "",
                "evidence": f"{b['n']} entries, {why}",
                "status": "proposed", "decided_by": "etl.personsplit.deaths",
                "note": "the rolls name a man of this name alive, with another"
                        " wife, after they have buried one"})
    if new_rows:
        _append_split_rows(csv_path, new_rows)
    if not quiet:
        print(f"personsplit: proposed {len(new_rows)} member rows"
              f" ({len({r['envelope'] for r in new_rows})} envelopes)"
              " from the deaths the rolls state", file=sys.stderr)
    return len(new_rows)


# ---------------------------------------------------------------------------
# The spouse-count signal: the parent count's softer cousin
# ---------------------------------------------------------------------------
# etl.kinship carries the hard-walled PARENT signal (a person has at most
# two, ever -- PARENT_ROLES, MAX_PARENTS, propose_buckets). A spouse has no
# such wall: remarriage across a long recorded life is real. This is that
# signal's spouse-side sibling anyway, offered as a softer one -- kept here
# rather than in etl.kinship because nothing else there reasons about
# spouses, and the dedup it needs (etl.people._dedup_related_claims) is
# general-purpose, not parent-specific.
SPOUSE_PROPOSER = "etl.personsplit.spouses"
# Chosen from the served corpus's own shape, not assumed: the distinct-
# spouse-count distribution falls away sharply after 4 (923 records sit at
# exactly 3, 337 at 4, versus 397 at 5 or more) -- 5 is where "more
# marriages than is typical" gives way to "more than a recorded life
# plausibly holds".
MIN_SPOUSES = 5


def propose_from_spouse_counts(conn: sqlite3.Connection,
                               csv_path: str = PERSON_SPLITS_CSV,
                               quiet: bool = False) -> int:
    """Flag every record with an implausible number of distinct spouses.

    A single hint per record, not a per-spouse date argument, for the same
    reason `etl.kinship.propose_buckets` does not draw one for a parent
    bucket either: most of a busy record's entries name no spouse at all,
    so there is no window to responsibly place them in.

    `_dedup_related_claims` (etl.people) collapses the raw claims onto the
    distinct people they actually name -- an OCR misreading of an already-
    counted spelling, or two bare forenames matching each other, are one
    person, not two -- before the count is taken, so this is a floor, not
    an inflated tally. A record already `is_unidentified_name` (a bare
    forename bucket like "Joan", pooling every unnamed woman the rolls call
    that) is excluded: it is a different, already-diagnosed fault, and
    would otherwise dominate this list with a symptom this function did not
    newly discover."""
    from etl.people import _dedup_related_claims, is_unidentified_name, parse_name
    from etl.textnorm import fold_name
    conn.row_factory = sqlite3.Row
    existing = {(env, r.get("member"))
                for env, rows in load_person_splits(csv_path).items()
                for r in rows}
    claim_rows = conn.execute(
        "SELECT person_id, related_person_id, related_name FROM"
        " person_relationships WHERE role IN ('wife','husband','spouse')").fetchall()
    by_person: dict = {}
    for r in claim_rows:
        by_person.setdefault(r["person_id"], []).append(
            (r["related_person_id"], r["related_name"]))
    out = []
    for pid, claims in by_person.items():
        groups = _dedup_related_claims(claims)
        others = [g for g in groups if not any(c[0] == pid for c in g["claims"])]
        if len(others) < MIN_SPOUSES:
            continue
        per = conn.execute(
            "SELECT canonical_name FROM persons WHERE id=?", (pid,)).fetchone()
        if per is None:
            continue
        p = parse_name(per["canonical_name"] or "")
        if is_unidentified_name(p["forename"], p["surname"]):
            continue
        env = fold_name(per["canonical_name"] or "")
        if not env or (env, "many-spouses") in existing:
            continue
        others.sort(key=lambda g: -len(g["claims"]))
        listing = "; ".join(f"{g['rep']} ({len(g['claims'])})" for g in others)
        out.append({
            "envelope": env, "member": "many-spouses",
            "label": f"{per['canonical_name']}, at least {len(others)}"
                    f" distinct spouses",
            "from_year": "", "to_year": "",
            "evidence": f"{len(others)} distinct spouses after collapsing"
                       f" OCR variants and matching bare forenames of each"
                       f" other: {listing}",
            "status": "proposed", "decided_by": SPOUSE_PROPOSER,
            "note": "remarriage across a recorded life is real, so this is"
                    " a softer signal than a parent count -- worth a"
                    " human's read, not treated as certain"})
    if out:
        _append_split_rows(csv_path, out)
    if not quiet:
        print(f"personsplit: flagged {len(out)} records with {MIN_SPOUSES}+"
              " distinct spouses for a human's attention", file=sys.stderr)
    return len(out)


def _one_man_after_all(a: str, b: str, xrefs) -> str:
    """Why these two surnames are the same man, or "" if they are not.

    Four innocent explanations, each checked before anything is proposed:
    the scanner misread a letter or two; the clerk suspended the name and
    marked it (Glouc' for Gloucestre); one is the tail of a Latin compound
    the entry dropped the head of (de Mortuo Mari -> de Mari); or the printed
    General Indexes themselves cross-reference the pair, which is the editors
    saying so (Luda -> Louth).
    """
    from etl.phonetic import skeleton
    from etl.nameparts import LATIN_SURNAME_HEADS
    from etl.textnorm import misreading_of
    a, b = (a or "").lower(), (b or "").lower()
    if not a or not b or a == b or skeleton(a) == skeleton(b):
        return "same spelling"
    if misreading_of(a, b, 2 if min(len(a), len(b)) >= 8 else 1):
        return "a misread letter or two"
    # the clerk's suspension mark: "Glouc'" is Gloucestre written short, and
    # the apostrophe is him saying so. The mark is required, because a bare
    # prefix proves nothing (Bath is not Bathonia unless it is marked).
    for short, full in ((a, b), (b, a)):
        stem = short.rstrip("'’")
        if stem != short and stem and full.rstrip("'’").startswith(stem):
            return "the name suspended, and marked as suspended"
    for whole, tail in ((a, b), (b, a)):
        if whole.endswith(" " + tail) and \
                whole[: -len(tail) - 1].strip() in LATIN_SURNAME_HEADS:
            return "the head of a Latin compound, dropped"
    if (skeleton(a), skeleton(b)) in xrefs or (skeleton(b), skeleton(a)) in xrefs:
        return "cross-referenced in the printed indexes"
    # Below this the two names simply are not the same word. Above it they
    # are close enough to be one name spelled two ways (Serop/Scrope,
    # Cambrugge/Cantebrigge, Cotom/Cotes), which is a matter for the family
    # layer, not a person split.
    import difflib
    if difflib.SequenceMatcher(None, a, b).ratio() >= SAME_NAME_RATIO:
        return "close enough to be one name spelled two ways"
    return ""


def headword_volumes(conn: sqlite3.Connection) -> dict:
    """Lowercased surname -> how many index VOLUMES print it as a person
    headword. The standing test for the printed indexes, which are scanned:
    one volume is a reading, more than one is a name. A curator reading a
    proposal wants this first, because a surname no index heads at all
    ('Bussell' beside 'Russel') is likelier a misreading than a second man."""
    out: dict[str, int] = {}
    try:
        rows = conn.execute(
            "SELECT headword, COUNT(DISTINCT volume_ia_id) FROM printed_index"
            " WHERE entry_type = 'person' GROUP BY headword")
    except sqlite3.OperationalError:
        return out                 # a corpus without the printed indexes
    for head, n in rows.fetchall():
        h = _headword_key(head)
        if h:
            out[h] = max(out.get(h, 0), n or 0)
    return out


def _headword_key(name: str) -> str:
    """How a surname is keyed for the volume counts, from either side: the
    headword's own spelling, before the index's ', of Kent' tail."""
    return (name or "").split(",")[0].strip().rstrip(" (.'").lower()


def _volumes(vols: dict, surname: str) -> int:
    return vols.get(_headword_key(surname), 0)


def _attestation_note(vols: dict, own: str, other: str) -> str:
    """What the volume counts alone are already enough to say."""
    if not vols:
        return ""
    a, b = _volumes(vols, own), _volumes(vols, other)
    if a > 1 and b > 1:
        return "both surnames are index headwords in their own right"
    if b <= 1:
        return ("no index heads this spelling; check it is not a misreading"
                " before splitting")
    return "the index heads the other spelling but not this record's own"


def two_surname_records(conn: sqlite3.Connection, min_frequency: int = 1):
    """Every record whose own attested spellings carry a SECOND surname.

    One walk of the spellings, for both proposers: the difference between them
    is what evidence they then require, not how they find the record. Yields
    the best-attested spelling of each foreign surname, once per surname sound
    (Sutton, Suttone and Sutton' are one finding), with the record's own
    surname, the count, and the innocent explanations already ruled out."""
    from etl.people import parse_name, _xref_pairs
    from etl.phonetic import skeleton
    xrefs = _xref_pairs(conn)      # empty on a corpus without the indexes
    seen = set()
    for r in conn.execute(
            "SELECT p.id, p.canonical_name, p.entry_count, v.variant_name,"
            " v.frequency FROM persons p JOIN person_variants v"
            " ON v.person_id = p.id WHERE v.frequency >= ?"
            " ORDER BY v.frequency DESC", (min_frequency,)):
        own = parse_name(r["canonical_name"])["surname"] or ""
        other = parse_name(r["variant_name"])["surname"] or ""
        if not own or not other:
            continue
        if _one_man_after_all(own, other, xrefs):
            continue
        key = (r["id"], skeleton(other))
        if key in seen:
            continue               # the best-attested spelling speaks for it
        seen.add(key)
        yield {"person_id": r["id"], "envelope": r["canonical_name"],
               "member": r["variant_name"], "own": own, "other": other,
               "frequency": r["frequency"], "entry_count": r["entry_count"] or 0}


def _new_split_rows(conn, csv_path: str, found, make_row) -> list:
    """The findings a curator does not already have, as file rows."""
    from etl.textnorm import fold_name
    have = load_person_splits(csv_path)
    rows = []
    for f in found:
        env = fold_name(f["envelope"])
        if any((x.get("member") or "") == f["member"]
               for x in have.get(env, ())):
            continue               # the curator already has this pair
        rows.append({"envelope": env, "member": f["member"],
                     "label": f["member"], "from_year": "", "to_year": "",
                     "status": "proposed", "decided_by": PROPOSER,
                     **make_row(f)})
    return rows


def propose_from_variant_surnames(conn: sqlite3.Connection,
                                  csv_path: str = PERSON_SPLITS_CSV,
                                  # 100 was above the conflations that matter:
                                  # Thomas Marshall holds 53 attestations of
                                  # Thomas Charleton, a different family the
                                  # index welded onto him, and sat under the
                                  # bar. Halving it takes the queue from 23
                                  # findings to 49, which is still a queue a
                                  # person can read in one sitting.
                                  min_frequency: int = 50,
                                  quiet: bool = False) -> int:
    """Machine proposals from the spellings themselves: a record whose
    well-attested variants carry two different SURNAMES is holding two men.

    William de Sutton carries 1,211 attestations of William de Bereford, and
    those are not two spellings of one name — they are two people who were
    given one record. The innocent explanations are ruled out first (see
    _one_man_after_all), so what is left is a real conflation.

    Nothing is merged or unmerged here: each pair lands in the review file as
    a proposal for a human, because deciding which entries belong to which man
    needs evidence this pass does not have."""
    conn.row_factory = sqlite3.Row
    vols = headword_volumes(conn)

    def row(f):
        own, other = f["own"], f["other"]
        return {"evidence": f"{f['frequency']} entries spell the surname"
                            f" '{other}', not '{own}'; the record holds"
                            f" {f['entry_count']}; the printed indexes head"
                            f" '{other}' in {_volumes(vols, other)} volumes"
                            f" and '{own}' in {_volumes(vols, own)}",
                "note": _attestation_note(vols, own, other)}

    rows = _new_split_rows(conn, csv_path,
                           two_surname_records(conn, min_frequency), row)
    if rows:
        _append_split_rows(csv_path, rows)
    if not quiet:
        print(f"  proposed {len(rows)} records that hold two surnames",
              file=sys.stderr)
    return len(rows)


# A spelling printed once is a reading; printed twice it is a name. The same
# cut the volume counts use, applied to the corpus: one attestation of a second
# surname on a record is not a second man, it is a line of type.
MIN_ATTESTATIONS = 2


def place_merged_records(conn: sqlite3.Connection,
                         min_frequency: int = MIN_ATTESTATIONS) -> list:
    """The records the printed indexes' PLACE lines welded together.

    "Market, Weston, co. Suffolk" is the Suffolk village Market Weston, filed
    under an inverted headword, and read as a man it put 1,030 attestations of
    John de Weston on a record displayed as John Market. The pairing is refused
    on a fresh build now (etl.people.place_names_read_as_people), but a refusal
    cannot un-merge what it did not prevent.

    A finding needs all three: the record carries a second surname, no innocent
    explanation covers the two words, and the editors print that very pairing
    on a line they type as a place. Each finding carries the printed line, so a
    curator confirms or rejects by reading the index rather than by trusting
    this pass."""
    from etl.people import (place_name_lines, _sound, _xref_pairs,
                            _same_name_spelt_differently)
    lines = place_name_lines(conn)
    if not lines:
        return []
    xrefs = _xref_pairs(conn)
    # the pairing is printed under the EDITORS' spelling and the record wears
    # the roll's, so the two must be allowed to meet: exact sound first, and a
    # spelling of the same word after
    by_sound: dict[str, list] = {}
    for (canon, var), printed in lines.items():
        a, b = _sound(canon), _sound(var)
        if not a or not b or a == b:
            continue
        # An inverted headword is two WORDS of one place name ("Market,
        # Weston"). A place line also prints plain spelling lists ("Hatton,
        # Hoton, co. Essex"), and those are one word twice: the same innocent
        # explanations that clear a record's two surnames clear the editors'
        # two, and a spelling list can no more prove a conflation than it can
        # prove a family.
        if _one_man_after_all(canon, var, xrefs):
            continue
        by_sound.setdefault(a, []).append((canon, var, printed, False))
        by_sound.setdefault(b, []).append((var, canon, printed, True))

    def printed_pairing(own, other):
        drift = None
        for mine, theirs, printed, flipped in by_sound.get(_sound(own), ()):
            if _sound(theirs) == _sound(other):
                return (mine, theirs, printed, "exact")
            if drift is None and _same_name_spelt_differently(theirs, other):
                drift = (mine, theirs, printed, "a spelling of")
        return drift

    out = []
    for f in two_surname_records(conn, min_frequency):
        hit = printed_pairing(f["own"], f["other"])
        if hit:
            f["printed"] = hit
            out.append(f)
    return out


def propose_from_place_lines(conn: sqlite3.Connection,
                             csv_path: str = PERSON_SPLITS_CSV,
                             min_frequency: int = MIN_ATTESTATIONS,
                             quiet: bool = False) -> int:
    """Put every place-line conflation in front of a curator, quoting the line.

    Splitting a record is destructive, so nothing is split here. The proposal
    is worth more than the two-surname one it extends because the evidence is
    the editors' own typing of their own line, which a curator can check in a
    minute."""
    conn.row_factory = sqlite3.Row

    def row(f):
        mine, theirs, printed, how = f["printed"]
        vol, _etype, raw = printed[0]
        return {"evidence": f"{f['frequency']} entries spell the surname"
                            f" '{f['other']}', not '{f['own']}'; the record"
                            f" holds {f['entry_count']}; the editors print"
                            f" '{(raw or '').strip()[:90]}' ({vol}) on a line"
                            f" they file as a place",
                "note": f"'{mine}' and '{theirs}' are the two words of one"
                        f" place name the index prints inverted"
                        + ("" if how == "exact" else
                           f" ({f['other']} is {how} {theirs})")
                        + "; read the printed line before confirming"}

    rows = _new_split_rows(conn, csv_path,
                           place_merged_records(conn, min_frequency), row)
    if rows:
        _append_split_rows(csv_path, rows)
    if not quiet:
        print(f"  proposed {len(rows)} records merged on a printed place line",
              file=sys.stderr)
    return len(rows)


def split_plan(conn: sqlite3.Connection, person_id: int, member: str) -> dict:
    """Which of a record's entries name the member, and which name the record.

    The rolls decide it, not a date window: an entry that spells the member's
    surname and never the record's own belongs to the member; one that spells
    both names both men; one that spells neither is not evidence either way and
    stays where it is. That is the same test retire_other_mens_names applies to
    a name it moves, which is why an entry never loses its attribution here.

    -> {"member_entries", "shared", "kept", "unnamed", "mine", "theirs"}"""
    from etl.people import parse_name, _sound
    own_sur = parse_name(
        conn.execute("SELECT canonical_name FROM persons WHERE id=?",
                     (person_id,)).fetchone()[0])["surname"] or ""
    mem_sur = parse_name(member)["surname"] or ""
    mine, theirs = set(), {member}
    for name, in conn.execute("SELECT canonical_name FROM persons WHERE id=?",
                              (person_id,)):
        mine.add(name)
    for name, in conn.execute(
            "SELECT variant_name FROM person_variants WHERE person_id=?",
            (person_id,)):
        s = _sound(parse_name(name)["surname"] or "")
        if s and s == _sound(own_sur):
            mine.add(name)
        elif s and s == _sound(mem_sur):
            theirs.add(name)
    out = {"mine": sorted(mine), "theirs": sorted(theirs),
           "member_entries": [], "shared": [], "kept": [], "unnamed": []}
    for eid, text in conn.execute(
            "SELECT e.id, e.entry_text FROM entry_persons ep"
            " JOIN entries e ON e.id = ep.entry_id WHERE ep.person_id = ?",
            (person_id,)):
        t = text or ""
        hasm, hast = any(s in t for s in mine), any(s in t for s in theirs)
        key = ("shared" if hasm and hast else "member_entries" if hast
               else "kept" if hasm else "unnamed")
        out[key].append(eid)
    return out


def apply_confirmed_splits(conn: sqlite3.Connection,
                           csv_path: str = PERSON_SPLITS_CSV,
                           quiet: bool = False) -> dict:
    """Unpick the records a human has confirmed, and only those.

    A split is destructive, so the gate is the file: status=confirmed, and a
    decided_by that is not this module's own. Machine rows stay proposals for
    ever. Each confirmed member gets his own record (or the one already
    standing under his name), the entries that spell HIS surname and not the
    envelope's move to him, and the spellings move with them. An entry that
    names both men keeps both links, and an entry that names neither stays on
    the envelope: nothing is deleted and no entry loses an attribution, so a
    split that a curator regrets is a merge away from undone.

    Idempotent: once the entries have moved, the plan for a second run is
    empty."""
    from etl.people import _make_person, person_index, recount
    from etl.textnorm import fold_name
    conn.row_factory = sqlite3.Row
    idx = person_index(conn)
    by_fold = {fold_name(r["canonical_name"]): r["id"]
               for r in conn.execute("SELECT id, canonical_name FROM persons")}
    done = {"records": 0, "people": 0, "entries": 0, "shared": 0, "skipped": 0}
    for env, rows in sorted(load_person_splits(csv_path).items()):
        pid = by_fold.get(env)
        if pid is None:
            continue
        for row in rows:
            if (row.get("status") or "").strip().lower() != "confirmed":
                continue
            if decided_by_machine(row.get("decided_by")):
                done["skipped"] += 1
                continue          # a machine cannot confirm its own proposal
            member = (row.get("member") or "").strip()
            # A QUALIFIER IS NOT A SURNAME, and there are two shapes of one.
            # The single-token test catches what the passes mint themselves
            # ("many-spouses" 387 rows, "many-parents" 372, "dead-by-1327" and
            # its siblings) and must stay. What it missed is the multi-word
            # half of QUALIFIER_RE's own vocabulary: "the elder", "the
            # younger", "the father", "the son", 46 rows in the file, each of
            # which would reach split_plan as the second man's SURNAME. Ask
            # the vocabulary as well, so a qualifier added there is excluded
            # here without anyone remembering to come back.
            if (not member or " " not in member
                    or QUALIFIER_RE.fullmatch(member)):
                continue
            plan = split_plan(conn, pid, member)
            if not plan["member_entries"]:
                continue
            new_id = (by_fold.get(fold_name(member))
                      or _make_person(conn, member, False,
                                      "Split from a conflated record on the"
                                      " printed index's own evidence.", idx))
            if new_id is None or new_id == pid:
                continue
            by_fold[fold_name(member)] = new_id
            conn.executemany(
                "UPDATE OR REPLACE entry_persons SET person_id = ?"
                " WHERE entry_id = ? AND person_id = ?",
                [(new_id, e, pid) for e in plan["member_entries"]])
            conn.executemany(
                "INSERT OR IGNORE INTO entry_persons (entry_id, person_id,"
                " confidence, method) VALUES (?,?,1.0,'person-split')",
                [(e, new_id) for e in plan["shared"]])
            for name in plan["theirs"]:
                conn.execute(
                    "INSERT INTO person_variants (person_id, variant_name,"
                    " frequency, source) SELECT ?, variant_name, frequency,"
                    " source FROM person_variants WHERE person_id = ?"
                    " AND variant_name = ? ON CONFLICT(person_id, variant_name)"
                    " DO UPDATE SET frequency = MAX(frequency,"
                    " excluded.frequency)", (new_id, pid, name))
                conn.execute("DELETE FROM person_variants WHERE person_id = ?"
                             " AND variant_name = ?", (pid, name))
            done["records"] += 1
            done["people"] += 1
            done["entries"] += len(plan["member_entries"])
            done["shared"] += len(plan["shared"])
    if done["entries"]:
        recount(conn)
    conn.commit()
    if not quiet:
        print(f"  {done['entries']} entries moved to {done['people']} men split"
              f" out of {done['records']} records"
              + (f"; {done['skipped']} rows are machine proposals a human has"
                 f" not signed" if done["skipped"] else ""), file=sys.stderr)
    return done


def lifespan_attribution(conn: sqlite3.Connection, person_id: int,
                         members: list[dict]) -> dict:
    """Soft, lifespan-INCLUSIVE attribution (the user's model): each member
    with a known window claims every envelope entry dated inside it; a year
    where two members' windows overlap is AMBIGUOUS and the entry counts for
    both, marked. Nothing is partitioned — a curator reads plausibility, the
    graph never mutates. Undated entries stay with the hub.

    -> {member_key: {"label", "from_year", "to_year", "solid", "ambiguous"},
        "_undated": n, "_outside": n}"""
    wins = []
    for m in members:
        try:
            a = int(m.get("from_year") or 0) or None
            b = int(m.get("to_year") or 0) or None
        except ValueError:
            a = b = None
        if a or b:
            wins.append((m.get("member"), m.get("label") or m.get("member"),
                         a or 0, b or 9999))
    out = {k: {"label": lab, "from_year": a or "", "to_year": b if b != 9999 else "",
               "solid": 0, "ambiguous": 0} for k, lab, a, b in wins}
    undated = outside = 0
    for (y,) in conn.execute(
            "SELECT e.year FROM entry_persons ep JOIN entries e ON e.id=ep.entry_id"
            " WHERE ep.person_id = ?", (person_id,)):
        if y is None:
            undated += 1
            continue
        fits = [k for k, _lab, a, b in wins if a <= y <= b]
        if not fits:
            outside += 1
        elif len(fits) == 1:
            out[fits[0]]["solid"] += 1
        else:
            for k in fits:
                out[k]["ambiguous"] += 1
    out["_undated"] = undated
    out["_outside"] = outside
    return out


def member_entries(conn: sqlite3.Connection, person_id: int, member: dict,
                   others: list[dict], limit: int = 300) -> list:
    """The lifespan-inclusive entry list for ONE member page, each row marked
    ambiguous when another member's window also covers its year."""
    try:
        a = int(member.get("from_year") or 0) or 0
        b = int(member.get("to_year") or 0) or 9999
    except ValueError:
        a, b = 0, 9999
    overlaps = []
    for o in others:
        try:
            oa = int(o.get("from_year") or 0) or 0
            ob = int(o.get("to_year") or 0) or 9999
        except ValueError:
            continue
        if o.get("member") != member.get("member"):
            overlaps.append((oa, ob, o.get("label") or o.get("member")))
    rows = conn.execute(
        "SELECT e.slug, e.entry_date, e.year,"
        " substr(e.entry_text, 1, 200) AS preview"
        " FROM entry_persons ep JOIN entries e ON e.id = ep.entry_id"
        " WHERE ep.person_id = ? AND e.year BETWEEN ? AND ?"
        " ORDER BY e.entry_date IS NULL, e.entry_date LIMIT ?",
        (person_id, a, b, limit)).fetchall()
    out = []
    for r in rows:
        also = [lab for oa, ob, lab in overlaps if oa <= r["year"] <= ob]
        out.append({"slug": r["slug"], "entry_date": r["entry_date"],
                    "preview": r["preview"], "also_fits": also})
    return out


def member_attribution(conn: sqlite3.Connection, envelope_fold: str,
                       members: list[str]) -> dict:
    """{member -> sorted entry ids} via the editors' PAGE REFERENCES: entries
    on the pages the index cites for records carrying that member's
    qualifier, gated on the text containing the surname fragment. Only ever
    called for CONFIRMED splits; covers the OCR volumes the page map knows."""
    import json as _json
    from etl.aalt.index_ingest import _frag, _volume_pages
    from etl.textnorm import fold_name
    conn.row_factory = sqlite3.Row
    vol_pages = _volume_pages(conn)
    out: dict[str, list] = {m: set() for m in members}
    for r in conn.execute(
            "SELECT headword, forename, description, page_refs, volume_ia_id"
            " FROM printed_index WHERE entry_type='person'"):
        text = f"{r['forename'] or ''} {r['description'] or ''}"
        m = QUALIFIER_RE.search(text)
        if not m or m.group(1).lower() not in out:
            continue
        base = QUALIFIER_RE.sub("", f"{r['forename'] or ''} {r['headword']}")
        if fold_name(base) != envelope_fold:
            continue
        frag = _frag(r["headword"])
        if len(frag) < 4:
            continue
        pages = vol_pages.get(r["volume_ia_id"]) or {}
        try:
            prefs = _json.loads(r["page_refs"] or "[]")
        except Exception:
            continue
        for pg in prefs:
            for eid, etext, _loc in pages.get(pg, ()):
                if frag in etext.replace(" ", ""):
                    out[m.group(1).lower()].add(eid)
    return {k: sorted(v) for k, v in out.items()}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="etl.personsplit", description=__doc__)
    ap.add_argument("--db", default="data/rolls_ocr_demo.db")
    ap.add_argument("--min-span", type=int, default=70)
    ap.add_argument("--propose", action="store_true",
                    help="append machine proposals to the review CSV"
                         " (the printed indexes' distinguishers, records whose"
                         " spellings carry two surnames, and records merged on"
                         " a printed place line)")
    ap.add_argument("--apply", action="store_true",
                    help="unpick the records a HUMAN has confirmed in the"
                         " review CSV; machine proposals are never acted on")
    ap.add_argument("--splits-csv", default=PERSON_SPLITS_CSV)
    ap.add_argument("--min-frequency", type=int, default=50,
                    help="how many entries must spell the other surname before"
                         " the pair is worth a curator's time")
    args = ap.parse_args(argv)
    conn = db_connect(args.db)
    conn.row_factory = sqlite3.Row      # detect() uses string-key row access
    out = {"candidates": detect(conn, min_span=args.min_span)}
    if args.propose:
        out["from_index"] = propose_from_index(conn, args.splits_csv)
        out["two_surnames"] = propose_from_variant_surnames(
            conn, args.splits_csv, min_frequency=args.min_frequency)
        out["place_lines"] = propose_from_place_lines(conn, args.splits_csv)
        out["deaths"] = propose_from_deaths(conn, args.splits_csv)
        out["spouse_counts"] = propose_from_spouse_counts(conn, args.splits_csv)
    if args.apply:
        out["applied"] = apply_confirmed_splits(conn, args.splits_csv)
    print(out)
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
