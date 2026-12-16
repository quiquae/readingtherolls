"""Every link in one corpus, counted together, and what the disagreements teach.

This corpus has accumulated a dozen kinds of link: person to entry, person to
person, entry to entry, place to entry, office to holder, name to printed
headword, person to external authority. Each was built by a separate pass with
its own rule, and each pass checks only itself. Nobody had a list of them all.

Two jobs, in that order:

1. INVENTORY. Which columns actually join one record to another, discovered by
   asking the database rather than by reading a list somebody typed. Every
   integer column is tested against every entity table and kept only where its
   values resolve; every provenance column (method, source, built_by, relation)
   is read for the vocabulary it really holds. A pass that was renamed, or a
   layer that was never built into this corpus, shows up here and cannot hide.

2. ANOMALIES, ranked by what they teach. An anomaly is not automatically an
   error. A clerk's habit, an editor's convention and a parser's mistake all
   look the same in an aggregate, and separating them is the whole exercise.
   So every class carries a verdict in one of three words:

       pass    a defect in a pass; the fix belongs in that pass
       source  a property of the printed calendars and their indexes
       rolls   a property of the medieval record itself; enrich, do not clean

   Classes that turn out to be uninteresting say so and keep their count, so
   the next reader does not have to re-derive the silence.

It only ever REPORTS, and it opens the corpus read-only. Its proposals go to
data/aalt/link_decisions.csv with status and decided_by, the same
machine-proposes/human-disposes contract as the other decision files; nothing
here changes the corpus and nothing here overwrites a curator's row.

    python3 -m etl.linkaudit data/rolls_ocr_demo.db
    python3 -m etl.linkaudit data/rolls_ocr_demo.db --json
    python3 -m etl.linkaudit data/rolls_ocr_demo.db --inventory
    python3 -m etl.linkaudit data/rolls_ocr_demo.db --verify --sample 30
    python3 -m etl.linkaudit data/rolls_ocr_demo.db --no-write
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys

from etl.db import connect as db_connect, table_exists
from etl.io import log, upsert_decision_csv

# The two graded vocabularies this project already speaks, imported from the
# modules that own them so a third scale cannot be born here.
#   exact/inferred/uncertain grades EVIDENCE (etl.backrefs owns the tuple and
#     puts it in a CHECK constraint).
#   possible/probable/confirmed grades an IDENTIFICATION, and 'confirmed' is a
#     human's word, so a machine may write only the two below it.
from etl.backrefs import CONFIDENCE as EVIDENCE_WORDS
from etl.kinship import MACHINE_TIERS

DECISIONS_CSV = "data/aalt/link_decisions.csv"
INVENTORY_CSV = "data/aalt/link_inventory.csv"
DECIDED_BY = "claude-opus-5"

DECISION_FIELDS = [
    "finding", "subject", "subject_url", "target", "target_url",
    "proposal", "evidence", "grade", "teaches", "status", "decided_by", "note",
]
INVENTORY_FIELDS = [
    "link", "table_name", "column_name", "parent", "rows", "linked",
    "unresolved", "subjects", "subject_pool", "coverage_pct", "provenance",
    "status", "decided_by", "note",
]

# What a verdict word means, spelled out once so the report can print it.
TEACHES = {
    "pass": "a defect in a pass; the fix belongs in that pass",
    "source": "a property of the printed calendars and their indexes",
    "rolls": "a property of the medieval record; enrich, do not clean",
}

# A life longer than this is not a life. The same number etl.quality uses, so
# the two reports cannot disagree about what a lifetime is.
from etl.quality import IMPOSSIBLE_SPAN_YEARS

# Columns that record WHICH PASS made a row. Read for their real values rather
# than assumed, because a renamed pass leaves its old name in the data.
PROVENANCE_COLUMNS = (
    "method", "source", "built_by", "relation", "type_source", "asserted_by",
    "geocoding_source", "county_source", "display_source", "signal",
    "confidence", "kind", "role", "register",
)

# How many distinct values a provenance column may hold before we stop calling
# it a vocabulary and start calling it free text.
MAX_VOCABULARY = 40


# ---------------------------------------------------------------------------
# 1. INVENTORY, discovered from the database
# ---------------------------------------------------------------------------

def _is_shadow(name: str) -> bool:
    """A full-text index's private storage, not a record anything links to.

    These carry an integer rowid over the same range as `entries` and would
    otherwise pass every resolution test, which is how a discovered inventory
    ends up naming a search index as the parent of half the corpus."""
    return ("_fts" in name or "_trgm" in name
            or name.endswith(("_data", "_idx", "_docsize", "_config", "_content")))


def entity_tables(conn: sqlite3.Connection) -> dict[str, tuple[int, int, int]]:
    """Tables a link can point AT: those with an integer `id` primary key.

    -> {table: (rows, min_id, max_id)}. The id range is what makes discovery
    cheap: a column whose values fall outside a table's id range cannot be
    pointing at that table, so only the survivors need a real anti-join."""
    out = {}
    for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table'"
                             " AND name NOT LIKE 'sqlite_%'"):
        if _is_shadow(t):
            continue
        cols = list(conn.execute(f"PRAGMA table_info({t})"))
        if not any(c[1] == "id" and c[5] for c in cols):
            continue
        r = conn.execute(f"SELECT COUNT(*), MIN(id), MAX(id) FROM {t}").fetchone()
        if r[0]:
            out[t] = (r[0], r[1], r[2])
    return out


def _candidate_columns(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    """(table, column) pairs that could be a link: an integer column whose name
    ends in _id and which is not the table's own primary key."""
    out = []
    for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table'"
                             " AND name NOT LIKE 'sqlite_%'"):
        for c in conn.execute(f"PRAGMA table_info({t})"):
            name, decl, pk = c[1], (c[2] or "").upper(), c[5]
            if pk and name == "id":
                continue
            if name.endswith("_id") and ("INT" in decl or not decl):
                out.append((t, name))
    return out


_DISCOVERED: dict[int, list[dict]] = {}


def discover_id_links(conn: sqlite3.Connection) -> list[dict]:
    """Every column that really joins one record to another, found by testing.

    For each candidate the values are matched against every entity table whose
    id range could hold them, and the table with no unresolved values wins. A
    column that resolves nowhere is reported with parent '(unresolved)', which
    is the honest answer for a link whose target has been dropped.

    Discovery rather than a hand-kept list because etl.db.PARENT_OF, the list
    the orphan sweep uses, is a hand-kept list, and what it omits is invisible
    to every check built on it. The naming convention IS used, but only to
    order the candidates: a corpus of this size cannot afford a full anti-join
    against nine tables per column, and testing the likely parent first turns
    almost every column into one query. The count that is reported is always a
    real anti-join, never an assumption."""
    if id(conn) in _DISCOVERED:
        return _DISCOVERED[id(conn)]
    from etl.db import PARENT_OF
    ents = entity_tables(conn)
    rows = []
    for table, col in _candidate_columns(conn):
        agg = conn.execute(
            f"SELECT COUNT(*), COUNT({col}), COUNT(DISTINCT {col}),"
            f" MIN({col}), MAX({col}) FROM {table}").fetchone()
        n_rows, n_set, n_distinct, lo, hi = agg
        if not n_set:
            rows.append({"table": table, "column": col, "parent": "(never set)",
                         "rows": n_rows, "linked": 0, "unresolved": 0,
                         "subjects": 0, "subject_pool": 0})
            continue
        # A parent must be able to hold every value: the id range must cover
        # them, and it must have at least as many rows as there are distinct
        # values. Both tests are free and they leave one or two candidates.
        possible = [p for p, (n, plo, phi) in ents.items()
                    if plo is not None and lo >= plo and hi <= phi
                    and n >= n_distinct]
        # Try the conventional parent first, then the smallest survivor: a
        # wrong guess costs a scan, and the smallest table fails fastest.
        hinted = PARENT_OF.get(col)
        guess = (col[:-3] if col.endswith("_id") else col)
        possible.sort(key=lambda p: (p != hinted, p not in (guess, guess + "s"),
                                     ents[p][0]))
        best, best_missing = None, None
        for p in possible:
            missing = conn.execute(
                f"SELECT COUNT(*) FROM {table} x LEFT JOIN {p} q"
                f" ON q.id = x.{col} WHERE x.{col} IS NOT NULL"
                f" AND q.id IS NULL").fetchone()[0]
            if best is None or missing < best_missing:
                best, best_missing = p, missing
            if missing == 0:
                break
        rows.append({
            "table": table, "column": col,
            "parent": best or "(unresolved)",
            "rows": n_rows, "linked": n_set,
            "unresolved": best_missing if best else n_set,
            "subjects": n_distinct,
            "subject_pool": ents.get(best, (0,))[0] if best else 0,
        })
    out = sorted(rows, key=lambda d: (d["table"], d["column"]))
    _DISCOVERED[id(conn)] = out
    return out


def discover_name_links(conn: sqlite3.Connection) -> list[dict]:
    """Links keyed by a NAME rather than an id, and how many of them land.

    A name-keyed link cannot be checked by the foreign-key machinery, so these
    are exactly the joins that rot silently. Each is measured against the
    column it is supposed to key into."""
    pairs = [
        # (table, column, parent table, parent column, what a landing means)
        ("index_names", "headword", "printed_index", "headword",
         "the headword the editors settled on is one they really printed"),
        ("person_name_merges", "headword", "printed_index", "headword",
         "the headword that justified a person merge is one they really printed"),
        ("name_xrefs", "target_name", "printed_index", "headword",
         "the editors' own See-reference points at a headword we hold"),
        ("printed_index", "see", "printed_index", "headword",
         "a See-reference resolves inside the index that printed it"),
        ("printed_index", "see_also", "printed_index", "headword",
         "a See-also reference resolves inside the index that printed it"),
        ("family_labels", "surname_key", "persons", "surname_key",
         "an indexed family has at least one person record in this corpus"),
        ("entry_subjects", "subject", "printed_index", "headword",
         "a subject tag is a headword the index really carries"),
        ("location_variants", "variant_name", "locations", "canonical_name",
         "a place spelling collides with some other place's settled name"),
        ("person_variants", "variant_name", "persons", "canonical_name",
         "a person spelling collides with some other person's settled name"),
    ]
    out = []
    for t, c, pt, pc, what in pairs:
        if not (table_exists(conn, t) and table_exists(conn, pt)):
            continue
        n = conn.execute(f"SELECT COUNT(*) FROM {t} WHERE {c} IS NOT NULL").fetchone()[0]
        if not n:
            continue
        # IN (SELECT ...) rather than a correlated EXISTS: the parent columns
        # are mostly unindexed, and the correlated form re-scans them per row.
        landed = conn.execute(
            f"SELECT COUNT(*) FROM {t} x WHERE x.{c} IS NOT NULL"
            f" AND x.{c} IN (SELECT {pc} FROM {pt} WHERE {pc} IS NOT NULL)"
        ).fetchone()[0]
        out.append({"table": t, "column": c, "parent": f"{pt}.{pc}",
                    "rows": n, "linked": landed, "means": what})
    return out


def provenance(conn: sqlite3.Connection, table: str) -> dict[str, dict]:
    """What each provenance column in `table` really holds, and how often.

    The pass that made a row names itself here. Reading the values is how a
    renamed pass, a value nobody declared, and a column graded with the wrong
    vocabulary all become visible."""
    cols = {c[1] for c in conn.execute(f"PRAGMA table_info({table})")}
    out = {}
    for col in PROVENANCE_COLUMNS:
        if col not in cols:
            continue
        vals = conn.execute(
            f"SELECT COALESCE(CAST({col} AS TEXT), '(null)') v, COUNT(*) n"
            f" FROM {table} GROUP BY 1 ORDER BY n DESC").fetchall()
        if len(vals) > MAX_VOCABULARY:
            out[col] = {"free_text": True, "distinct": len(vals)}
        else:
            out[col] = {"free_text": False,
                        "values": {r[0]: r[1] for r in vals}}
    return out


def inventory(conn: sqlite3.Connection) -> dict:
    """The whole link graph: id links, name links, and who built each."""
    ids = discover_id_links(conn)
    by_table: dict[str, list] = {}
    for r in ids:
        by_table.setdefault(r["table"], []).append(r)
    prov = {t: provenance(conn, t) for t in by_table}
    return {"entities": {t: n for t, (n, _, _) in entity_tables(conn).items()},
            "id_links": ids, "name_links": discover_name_links(conn),
            "provenance": prov,
            "absent_layers": absent_layers(conn)}


# Link layers the code knows how to build. Named here because a table that was
# never built cannot be discovered from a database that does not contain it,
# and its absence is a finding: the site has a pass whose links nobody sees.
CODE_BUILT_LAYERS = {
    "entry_backrefs": "etl.backrefs (entry to entry, by back-reference phrase)",
    "entry_title_holders": "etl.titlelinks (entry to the holder of a title named in it)",
    "office_grants": "etl.titlelinks (the act that granted an office)",
    "entry_rereadings": "etl.aalt.rereadings (a second reading of an entry's text)",
}


def absent_layers(conn: sqlite3.Connection) -> list[dict]:
    """Link tables the ETL can build that this corpus does not have."""
    return [{"table": t, "built_by": who}
            for t, who in sorted(CODE_BUILT_LAYERS.items())
            if not table_exists(conn, t)]


# ---------------------------------------------------------------------------
# 2. ANOMALIES
# ---------------------------------------------------------------------------
# Each returns a dict with: n, of, teaches, finding, sample.
# `n` and `of` are real counts, never a LIMIT; `sample` is for reading.

def _rows(conn, sql, args=(), limit=12):
    try:
        return [dict(r) for r in conn.execute(sql + f" LIMIT {int(limit)}", args)]
    except sqlite3.OperationalError:
        return []


def _n(conn, sql, args=()):
    try:
        r = conn.execute(sql, args).fetchone()
        return r[0] if r else 0
    except sqlite3.OperationalError:
        return None


def authority_on_an_envelope(conn, sample=12) -> dict:
    """An external authority hung on a record another pass calls several people.

    etl.reconcile says "this record IS Wikidata Q-something". etl.personsplit
    says "this record spans more than one life". Both cannot be right about the
    same row: an envelope holding four Hugh le Despensers is not any one of
    them, and a QID pinned to the envelope silently claims it is."""
    if not (table_exists(conn, "person_same_as")
            and table_exists(conn, "person_split_candidates")):
        return {"n": 0, "of": 0, "teaches": "pass", "finding": "not measurable"}
    of = _n(conn, "SELECT COUNT(DISTINCT person_id) FROM person_same_as")
    n = _n(conn, "SELECT COUNT(DISTINCT a.person_id) FROM person_same_as a"
                 " JOIN person_split_candidates s ON s.person_id = a.person_id")
    return {
        "n": n, "of": of, "teaches": "pass",
        "finding": "an external identifier is attached to a person record that"
                   " another pass has flagged as more than one person",
        "sample": _rows(conn,
            "SELECT p.slug, p.canonical_name AS name, p.n_entries,"
            " s.year_min, s.year_max, s.span, a.external_uri, a.relation"
            " FROM person_same_as a"
            " JOIN person_split_candidates s ON s.person_id = a.person_id"
            " JOIN persons p ON p.id = a.person_id"
            " ORDER BY s.span DESC, p.n_entries DESC", (), sample),
    }


def one_uri_many_people(conn, sample=12) -> dict:
    """Two of our person records claiming to be the same outside person."""
    if not table_exists(conn, "person_same_as"):
        return {"n": 0, "of": 0, "teaches": "pass", "finding": "not measurable"}
    of = _n(conn, "SELECT COUNT(DISTINCT external_uri) FROM person_same_as")
    n = _n(conn, "SELECT COUNT(*) FROM (SELECT external_uri FROM person_same_as"
                 " GROUP BY 1 HAVING COUNT(DISTINCT person_id) > 1)")
    return {
        "n": n, "of": of, "teaches": "pass",
        "finding": "one external identifier is claimed by more than one of our"
                   " person records, so at least two of ours are one person",
        "sample": _rows(conn,
            "SELECT a.external_uri, GROUP_CONCAT(p.slug, ' | ') AS records,"
            " COUNT(*) AS n FROM person_same_as a JOIN persons p"
            " ON p.id = a.person_id GROUP BY a.external_uri"
            " HAVING COUNT(DISTINCT a.person_id) > 1 ORDER BY n DESC", (), sample),
    }


def place_links_of_two_kinds(conn, sample=12) -> dict:
    """The dateline and the places named in the text are different facts.

    entries.location_id is WHERE THE LETTER WAS ISSUED, a fact about the
    chancery. entry_places is WHAT PLACES THE ACT IS ABOUT, a fact about the
    country. locations.entry_count counts only the first, so a place the rolls
    name ten thousand times can show a count of three thousand and a place the
    court never visited can show nothing at all. Neither number is wrong; they
    answer different questions and share one column."""
    of = _n(conn, "SELECT COUNT(*) FROM locations")
    dateline_only = _n(
        conn, "SELECT COUNT(*) FROM locations l WHERE NOT EXISTS"
              " (SELECT 1 FROM entry_places x WHERE x.location_id = l.id)"
              " AND EXISTS (SELECT 1 FROM entries e WHERE e.location_id = l.id)")
    counter_is_dateline = _n(
        conn, "SELECT COUNT(*) FROM locations l WHERE l.entry_count IS"
              " (SELECT COUNT(*) FROM entries e WHERE e.location_id = l.id)")
    counter_is_total = _n(
        conn, "SELECT COUNT(*) FROM locations l WHERE l.entry_count IS"
              " ((SELECT COUNT(*) FROM entries e WHERE e.location_id = l.id)"
              " + (SELECT COUNT(*) FROM entry_places x WHERE x.location_id = l.id))")
    return {
        "n": dateline_only, "of": of, "teaches": "rolls",
        "counter_matches_dateline": counter_is_dateline,
        "counter_matches_both": counter_is_total,
        "finding": "places known only as a dateline (where an act was issued),"
                   " never as a place the acts are about",
        "sample": _rows(conn,
            "SELECT l.slug, l.canonical_name AS place, l.county, l.entry_count,"
            " (SELECT COUNT(*) FROM entries e WHERE e.location_id = l.id) AS dateline,"
            " (SELECT COUNT(*) FROM entry_places x WHERE x.location_id = l.id) AS named_in_text"
            " FROM locations l ORDER BY"
            " ABS((SELECT COUNT(*) FROM entry_places x WHERE x.location_id = l.id)"
            " - l.entry_count) DESC", (), sample),
    }


def lifetimes_that_are_not_lives(conn, sample=12) -> dict:
    """Person records whose linked entries span more years than a person can.

    Not a bug in the linker: the linker joined every 'Hugh le Despenser' in the
    rolls, and the rolls do contain four of him. The record is a conflation
    envelope, which is what a name-matched person record IS until a human
    separates it."""
    of = _n(conn, "SELECT COUNT(*) FROM persons WHERE date_min IS NOT NULL"
                  " AND date_max IS NOT NULL")
    span = ("CAST(substr(date_max,1,4) AS INT) - CAST(substr(date_min,1,4) AS INT)")
    n = _n(conn, f"SELECT COUNT(*) FROM persons WHERE date_min IS NOT NULL"
                 f" AND date_max IS NOT NULL AND {span} > ?",
           (IMPOSSIBLE_SPAN_YEARS,))
    hubs = _n(conn, "SELECT COUNT(*) FROM persons WHERE n_entries >= 100")
    hubs_over = _n(conn, f"SELECT COUNT(*) FROM persons WHERE n_entries >= 100"
                         f" AND date_min IS NOT NULL AND date_max IS NOT NULL"
                         f" AND {span} > ?", (IMPOSSIBLE_SPAN_YEARS,))
    return {
        "n": n, "of": of, "teaches": "rolls",
        "hubs": hubs, "hubs_over_a_lifetime": hubs_over,
        "finding": f"person records linked across more than"
                   f" {IMPOSSIBLE_SPAN_YEARS} years of entries",
        "sample": _rows(conn,
            f"SELECT slug, canonical_name AS name, n_entries, date_min, date_max,"
            f" {span} AS span FROM persons WHERE date_min IS NOT NULL"
            f" AND date_max IS NOT NULL AND {span} > ?"
            f" ORDER BY n_entries DESC", (IMPOSSIBLE_SPAN_YEARS,), sample),
    }


def a_citation_with_several_targets(conn, sample=12) -> dict:
    """One cited act, resolved to more than one entry, every branch graded the same.

    'letters patent of 12 May, 2 Edward II' names ONE act. Where the pass found
    three entries of that date it kept all three, with one note and one grade
    copied across them. At most one can be the act cited, so the grade on the
    others overstates what is known."""
    if not table_exists(conn, "entry_links"):
        return {"n": 0, "of": 0, "teaches": "pass", "finding": "not measurable"}
    of = _n(conn, "SELECT COUNT(*) FROM (SELECT entry_id, note FROM entry_links"
                  " WHERE built_by='citation' GROUP BY entry_id, note)")
    n = _n(conn, "SELECT COUNT(*) FROM (SELECT entry_id, note FROM entry_links"
                 " WHERE built_by='citation' GROUP BY entry_id, note"
                 " HAVING COUNT(*) > 1)")
    graded_probable = _n(
        conn, "SELECT COUNT(*) FROM entry_links l JOIN (SELECT entry_id, note,"
              " COUNT(*) c FROM entry_links WHERE built_by='citation'"
              " GROUP BY 1,2 HAVING c > 1) g"
              " ON g.entry_id = l.entry_id AND g.note IS l.note"
              " WHERE l.confidence = 'probable'")
    return {
        "n": n, "of": of, "teaches": "pass",
        "links_graded_probable": graded_probable,
        "finding": "one cited act resolved to several entries, each branch"
                   " carrying the same grade as if it were the only one",
        "sample": _rows(conn,
            "SELECT e.slug AS citing, COUNT(*) AS targets,"
            " GROUP_CONCAT(o.slug, ' | ') AS resolved_to, l.kind, l.confidence,"
            " substr(l.note, 1, 90) AS note"
            " FROM entry_links l JOIN entries e ON e.id = l.entry_id"
            " JOIN entries o ON o.id = l.other_id"
            " WHERE l.built_by = 'citation' GROUP BY l.entry_id, l.note"
            " HAVING targets > 1 ORDER BY targets DESC", (), sample),
    }


def a_relationship_with_no_mirror(conn, sample=12) -> dict:
    """Relations stored under one party and not the other.

    etl.people writes a reciprocal row for every kin role it knows a mirror
    for, so the kin roles are mutual by construction and prove nothing. The
    roles OUTSIDE that map are the finding: they are stored one-way, so the
    other person's page cannot show them."""
    if not table_exists(conn, "person_relationships"):
        return {"n": 0, "of": 0, "teaches": "pass", "finding": "not measurable"}
    of = _n(conn, "SELECT COUNT(*) FROM person_relationships"
                  " WHERE related_person_id IS NOT NULL")
    n = _n(conn, "SELECT COUNT(*) FROM person_relationships r"
                 " WHERE r.related_person_id IS NOT NULL AND NOT EXISTS"
                 " (SELECT 1 FROM person_relationships q"
                 "  WHERE q.person_id = r.related_person_id"
                 "  AND q.related_person_id = r.person_id)")
    unresolved = _n(conn, "SELECT COUNT(*) FROM person_relationships"
                          " WHERE related_person_id IS NULL")
    return {
        "n": n, "of": of, "teaches": "pass",
        "no_second_party": unresolved,
        "finding": "a relation recorded under one person only, so it is"
                   " invisible on the other person's page",
        "sample": _rows(conn,
            "SELECT r.role, p.slug AS person, r.related_name,"
            " q.slug AS related, r.event_type, r.uncertain, r.inferred"
            " FROM person_relationships r JOIN persons p ON p.id = r.person_id"
            " LEFT JOIN persons q ON q.id = r.related_person_id"
            " WHERE r.related_person_id IS NOT NULL AND NOT EXISTS"
            " (SELECT 1 FROM person_relationships z"
            "  WHERE z.person_id = r.related_person_id"
            "  AND z.related_person_id = r.person_id)"
            " ORDER BY r.role", (), sample),
    }


def the_office_pass_saw_a_person_the_person_pass_did_not(conn, sample=12) -> dict:
    """office_holder_entries says this person is in this entry; entry_persons does not.

    Two passes read the same sentence. etl.offices read 'Walter de Bathonia,
    sheriff of Devon' and recorded the tenure against that entry; etl.people
    did not put the man in the entry. Where the name really is in the text this
    is a missing person link and can be proposed; where it is not, the office
    pass matched a name it should not have."""
    if not (table_exists(conn, "office_holder_entries")
            and table_exists(conn, "entry_persons")):
        return {"n": 0, "of": 0, "teaches": "pass", "finding": "not measurable"}
    of = _n(conn, "SELECT COUNT(*) FROM office_holder_entries")
    n = _n(conn, "SELECT COUNT(*) FROM office_holder_entries o WHERE NOT EXISTS"
                 " (SELECT 1 FROM entry_persons ep WHERE ep.entry_id = o.entry_id"
                 "  AND ep.person_id = o.person_id)")
    return {
        "n": n, "of": of, "teaches": "pass",
        "finding": "an office tenure cites an entry that the person layer does"
                   " not link to the same person",
        "sample": _rows(conn,
            "SELECT e.slug AS entry, p.slug AS person, p.canonical_name AS name,"
            " f.canonical_name AS office"
            " FROM office_holder_entries o JOIN entries e ON e.id = o.entry_id"
            " JOIN persons p ON p.id = o.person_id"
            " JOIN offices f ON f.id = o.office_id WHERE NOT EXISTS"
            " (SELECT 1 FROM entry_persons ep WHERE ep.entry_id = o.entry_id"
            "  AND ep.person_id = o.person_id)", (), sample),
    }


def an_office_held_beyond_a_life(conn, sample=12) -> dict:
    """A tenure that runs longer than a person can hold an office.

    An office record gathering sixty years of holders under one man is the same
    conflation as the person envelope, seen from the office side, and it is the
    cheapest way to find which envelopes matter: an envelope that also holds an
    office is one a reader will meet."""
    if not table_exists(conn, "office_holders"):
        return {"n": 0, "of": 0, "teaches": "rolls", "finding": "not measurable"}
    span = ("CAST(substr(last_date,1,4) AS INT) - CAST(substr(first_date,1,4) AS INT)")
    of = _n(conn, "SELECT COUNT(*) FROM office_holders WHERE first_date IS NOT NULL"
                  " AND last_date IS NOT NULL")
    n = _n(conn, f"SELECT COUNT(*) FROM office_holders WHERE first_date IS NOT NULL"
                 f" AND last_date IS NOT NULL AND {span} > ?",
           (IMPOSSIBLE_SPAN_YEARS,))
    return {
        "n": n, "of": of, "teaches": "rolls",
        "finding": f"one person recorded in one office across more than"
                   f" {IMPOSSIBLE_SPAN_YEARS} years",
        "sample": _rows(conn,
            f"SELECT f.slug AS office, f.canonical_name AS office_name,"
            f" p.slug AS person, p.canonical_name AS name, o.first_date,"
            f" o.last_date, {span} AS span, o.entry_count"
            f" FROM office_holders o JOIN offices f ON f.id = o.office_id"
            f" JOIN persons p ON p.id = o.person_id"
            f" WHERE o.first_date IS NOT NULL AND o.last_date IS NOT NULL"
            f" AND {span} > ? ORDER BY span DESC", (IMPOSSIBLE_SPAN_YEARS,), sample),
    }


def evidence_that_no_longer_says_it(conn, sample=12) -> dict:
    """Links whose stored evidence is not in the text any more.

    Entries have been reparsed many times. A link built from words that the
    current text does not contain is a citation of nothing, and only re-reading
    finds it. entry_links stores the shared rare tokens it was built from, so
    it can be re-read exactly."""
    if not table_exists(conn, "entry_links"):
        return {"n": 0, "of": 0, "teaches": "pass", "finding": "not measurable"}
    rows = conn.execute(
        "SELECT l.id, l.kind, l.built_by, l.evidence, e.slug AS a_slug,"
        " o.slug AS b_slug, lower(e.entry_text) AS a, lower(o.entry_text) AS b"
        " FROM entry_links l JOIN entries e ON e.id = l.entry_id"
        " JOIN entries o ON o.id = l.other_id").fetchall()
    stale, partial, ok, unevidenced = [], 0, 0, 0
    for r in rows:
        toks = [t.strip().lower() for t in (r["evidence"] or "").split(",") if t.strip()]
        if not toks:
            unevidenced += 1
            continue
        in_a = sum(1 for t in toks if t in r["a"])
        in_b = sum(1 for t in toks if t in r["b"])
        if in_a == len(toks) and in_b == len(toks):
            ok += 1
        elif in_a == 0 or in_b == 0:
            stale.append({"kind": r["kind"], "built_by": r["built_by"],
                          "evidence": r["evidence"], "a": r["a_slug"],
                          "b": r["b_slug"], "found_in_a": in_a, "found_in_b": in_b})
        else:
            partial += 1
    return {
        "n": len(stale), "of": len(rows), "teaches": "pass",
        "still_reads": ok, "partly_reads": partial, "no_evidence_stored": unevidenced,
        "finding": "a link whose stored evidence is absent from one or both of"
                   " the entries it joins",
        "sample": stale[:sample],
    }


def links_pointing_at_nothing(conn) -> dict:
    """Rows whose target record has been deleted.

    Measured over EVERY discovered link column, not the hand-kept list in
    etl.db.PARENT_OF, because the column nobody listed is the one that rots."""
    ids = discover_id_links(conn)
    bad = [r for r in ids if r["unresolved"]]
    return {
        "n": sum(r["unresolved"] for r in bad),
        "of": sum(r["linked"] for r in ids),
        "teaches": "pass",
        "finding": "a link whose target record no longer exists",
        "sample": [{"link": f"{r['table']}.{r['column']}", "parent": r["parent"],
                    "unresolved": r["unresolved"], "linked": r["linked"]}
                   for r in bad],
    }


def records_no_link_reaches(conn, sample=12) -> dict:
    """Entities with no link at all: nothing points at them and they point nowhere."""
    people = _n(conn, "SELECT COUNT(*) FROM persons p WHERE NOT EXISTS"
                      " (SELECT 1 FROM entry_persons x WHERE x.person_id = p.id)")
    places = _n(conn, "SELECT COUNT(*) FROM locations l WHERE NOT EXISTS"
                      " (SELECT 1 FROM entry_places x WHERE x.location_id = l.id)"
                      " AND NOT EXISTS (SELECT 1 FROM entries e WHERE e.location_id = l.id)")
    entries = _n(conn, "SELECT COUNT(*) FROM entries e WHERE NOT EXISTS"
                       " (SELECT 1 FROM entry_persons x WHERE x.entry_id = e.id)"
                       " AND NOT EXISTS (SELECT 1 FROM entry_places y WHERE y.entry_id = e.id)"
                       " AND e.location_id IS NULL")
    return {
        "n": people + places + entries, "of": _n(conn, "SELECT COUNT(*) FROM entries"),
        "teaches": "pass",
        "people_with_no_entry": people, "places_with_no_entry": places,
        "entries_with_no_person_or_place": entries,
        "finding": "records nothing links to and which link to nothing",
        "sample": _rows(conn,
            "SELECT slug, canonical_name AS name, n_entries FROM persons p"
            " WHERE NOT EXISTS (SELECT 1 FROM entry_persons x"
            " WHERE x.person_id = p.id) ORDER BY n_entries DESC", (), sample),
    }


def a_grade_from_the_wrong_vocabulary(conn) -> dict:
    """Confidence columns holding a word from neither graded vocabulary.

    Two three-level vocabularies exist and each belongs to a different
    question: exact/inferred/uncertain grades EVIDENCE, possible/probable/
    confirmed grades an IDENTIFICATION. A column mixing them, or holding a
    fourth word, is a column no reader can interpret."""
    findings = []
    checks = [("entry_links", "confidence", set(MACHINE_TIERS)),
              ("person_biography", "confidence", set(MACHINE_TIERS) | {"confirmed"}),
              ("entries", "date_confidence", set(EVIDENCE_WORDS)),
              ("printed_index", "confidence", None)]
    for table, col, allowed in checks:
        if not table_exists(conn, table):
            continue
        cols = {c[1] for c in conn.execute(f"PRAGMA table_info({table})")}
        if col not in cols:
            continue
        vals = {r[0]: r[1] for r in conn.execute(
            f"SELECT COALESCE({col}, '(null)'), COUNT(*) FROM {table} GROUP BY 1")}
        if allowed is None:
            findings.append({"column": f"{table}.{col}", "values": vals,
                             "verdict": "graded with a two-level scale of its"
                                        " own (high/low), not one of the two"
                                        " three-level vocabularies"})
            continue
        stray = {k: v for k, v in vals.items() if k not in allowed}
        if stray:
            findings.append({"column": f"{table}.{col}", "stray": stray,
                             "verdict": "holds a word outside its vocabulary"})
    return {"n": len(findings), "of": len(checks), "teaches": "pass",
            "finding": "a confidence column whose words come from no declared"
                       " vocabulary",
            "sample": findings}


def a_number_where_a_word_belongs(conn) -> dict:
    """Link tables grading themselves with a float instead of the three words.

    A reader cannot act on 0.65. The project's own rule is words, not scores,
    and these are the columns that still keep a score."""
    out = []
    for table, col in (("entry_persons", "confidence"),
                       ("entry_places", "confidence"),
                       ("person_relationships", "confidence"),
                       ("person_same_as", "confidence"),
                       ("person_assertions", "confidence"),
                       ("attestations", "confidence"),
                       ("locations", "geocoding_confidence"),
                       ("entry_links", "similarity")):
        if not table_exists(conn, table):
            continue
        cols = {c[1] for c in conn.execute(f"PRAGMA table_info({table})")}
        if col not in cols:
            continue
        vals = conn.execute(
            f"SELECT COUNT(*), COUNT(DISTINCT {col}), MIN({col}), MAX({col})"
            f" FROM {table} WHERE {col} IS NOT NULL").fetchone()
        if vals[0]:
            out.append({"column": f"{table}.{col}", "rows": vals[0],
                        "distinct_values": vals[1], "min": vals[2], "max": vals[3]})
    return {"n": len(out), "of": len(out), "teaches": "pass",
            "finding": "a link graded with a number, which a reader cannot act on",
            "sample": out}


def a_layer_the_corpus_never_got(conn) -> dict:
    """Link tables the ETL can build and this corpus does not have."""
    missing = absent_layers(conn)
    return {"n": len(missing), "of": len(CODE_BUILT_LAYERS), "teaches": "pass",
            "finding": "a link layer the code builds that is absent from the"
                       " served corpus, so its links reach no reader",
            "sample": missing}


def a_link_column_no_sweep_checks(conn) -> dict:
    """Discovered link columns that etl.db.PARENT_OF does not name.

    The orphan sweep (etl.verify.check_no_orphaned_layer_rows) walks
    PARENT_OF. A link column missing from that map is never swept, so it can
    rot with a clean bill of health."""
    from etl.db import PARENT_OF
    ids = discover_id_links(conn)
    unswept = [r for r in ids
               if r["parent"] not in ("(never set)", "(unresolved)")
               and PARENT_OF.get(r["column"]) != r["parent"]]
    return {"n": len(unswept), "of": len([r for r in ids if r["linked"]]),
            "teaches": "pass",
            "finding": "a link column the orphan sweep does not know about",
            "sample": [{"link": f"{r['table']}.{r['column']}",
                        "points_at": r["parent"], "rows": r["linked"],
                        "in_parent_of": PARENT_OF.get(r["column"]) or "(absent)"}
                       for r in unswept]}


# Order matters: it is the ranking, most instructive first.
CLASSES = [
    ("authority-on-an-envelope", authority_on_an_envelope),
    ("place-links-of-two-kinds", place_links_of_two_kinds),
    ("lifetimes-that-are-not-lives", lifetimes_that_are_not_lives),
    ("office-saw-a-person-the-person-pass-did-not",
     the_office_pass_saw_a_person_the_person_pass_did_not),
    ("a-citation-with-several-targets", a_citation_with_several_targets),
    ("an-office-held-beyond-a-life", an_office_held_beyond_a_life),
    ("a-link-column-no-sweep-checks", a_link_column_no_sweep_checks),
    ("a-layer-the-corpus-never-got", a_layer_the_corpus_never_got),
    ("a-number-where-a-word-belongs", a_number_where_a_word_belongs),
    ("a-grade-from-the-wrong-vocabulary", a_grade_from_the_wrong_vocabulary),
    ("a-relationship-with-no-mirror", a_relationship_with_no_mirror),
    ("one-uri-many-people", one_uri_many_people),
    ("records-no-link-reaches", records_no_link_reaches),
    ("evidence-that-no-longer-says-it", evidence_that_no_longer_says_it),
    ("links-pointing-at-nothing", links_pointing_at_nothing),
]


def anomalies(conn, only=None, sample=12) -> dict:
    out = {}
    for name, fn in CLASSES:
        if only and name != only:
            continue
        try:
            out[name] = fn(conn, sample) if fn.__code__.co_argcount > 1 else fn(conn)
        except sqlite3.OperationalError as exc:
            out[name] = {"n": 0, "of": 0, "teaches": "pass",
                         "finding": f"not measurable: {exc}"}
    return out


# ---------------------------------------------------------------------------
# 3. VERIFY BY READING
# ---------------------------------------------------------------------------

def verify_office_person_gap(conn, sample=30) -> dict:
    """Read the entries behind the office/person gap and count the real ones.

    A claim is REAL when the person's name is in the entry's own text, which is
    what a reader would check. Both tests are reported: the full canonical name
    and, more forgivingly, the surname, because the calendars print a man's
    surname alone once he has been named in full on the same page."""
    rows = conn.execute(
        "SELECT o.entry_id, p.canonical_name AS name, e.entry_text AS txt,"
        " e.slug, f.canonical_name AS office"
        " FROM office_holder_entries o JOIN persons p ON p.id = o.person_id"
        " JOIN entries e ON e.id = o.entry_id JOIN offices f ON f.id = o.office_id"
        " WHERE NOT EXISTS (SELECT 1 FROM entry_persons ep"
        "  WHERE ep.entry_id = o.entry_id AND ep.person_id = o.person_id)"
        f" ORDER BY o.entry_id % 9973 LIMIT {int(sample)}").fetchall()
    full = surname = 0
    read = []
    for r in rows:
        t = (r["txt"] or "").lower()
        nm = (r["name"] or "").lower()
        parts = [w for w in nm.split() if len(w) > 2]
        has_full = nm in t
        has_surname = bool(parts) and parts[-1] in t
        full += has_full
        surname += has_surname
        read.append({"entry": r["slug"], "name": r["name"], "office": r["office"],
                     "full_name_in_text": has_full, "surname_in_text": has_surname})
    return {"read": len(rows), "full_name_present": full,
            "surname_present": surname, "sample": read}


def verify_span_envelopes(conn, sample=20) -> dict:
    """Check that a long span really comes from entries at both ends.

    A span is only evidence of conflation if the corpus really holds entries at
    both dates. A single mis-parsed date would fake one, so the earliest and
    latest entries are counted and named."""
    span = "CAST(substr(p.date_max,1,4) AS INT) - CAST(substr(p.date_min,1,4) AS INT)"
    rows = conn.execute(
        f"SELECT p.id, p.slug, p.canonical_name AS name, p.n_entries,"
        f" p.date_min, p.date_max, {span} AS span FROM persons p"
        f" WHERE p.date_min IS NOT NULL AND p.date_max IS NOT NULL"
        f" AND {span} > ? ORDER BY p.n_entries DESC LIMIT {int(sample)}",
        (IMPOSSIBLE_SPAN_YEARS,)).fetchall()
    read = []
    genuine = 0
    for r in rows:
        early = conn.execute(
            "SELECT COUNT(*) FROM entry_persons ep JOIN entries e ON e.id = ep.entry_id"
            " WHERE ep.person_id = ? AND e.year <= ?",
            (r["id"], int(r["date_min"][:4]) + 5)).fetchone()[0]
        late = conn.execute(
            "SELECT COUNT(*) FROM entry_persons ep JOIN entries e ON e.id = ep.entry_id"
            " WHERE ep.person_id = ? AND e.year >= ?",
            (r["id"], int(r["date_max"][:4]) - 5)).fetchone()[0]
        real = early >= 2 and late >= 2
        genuine += real
        read.append({"person": r["slug"], "name": r["name"], "span": r["span"],
                     "entries": r["n_entries"], "at_early_end": early,
                     "at_late_end": late, "both_ends_populated": real})
    return {"read": len(rows), "both_ends_populated": genuine, "sample": read}


def verify_citation_fanout(conn, sample=20) -> dict:
    """Do the several targets of one citation really share the cited date?

    If they do, the citation is genuinely ambiguous and no pass can settle it:
    the chancery enrolled more than one act that day. If they do not, the
    resolver is matching on something looser than it claims."""
    groups = conn.execute(
        "SELECT entry_id, note, COUNT(*) n FROM entry_links"
        " WHERE built_by = 'citation' GROUP BY 1, 2 HAVING n > 1"
        f" ORDER BY n DESC, entry_id LIMIT {int(sample)}").fetchall()
    read, same_date = [], 0
    for g in groups:
        tgt = conn.execute(
            "SELECT o.slug, o.entry_date, o.year FROM entry_links l"
            " JOIN entries o ON o.id = l.other_id"
            " WHERE l.entry_id = ? AND l.note IS ?", (g["entry_id"], g["note"])
        ).fetchall()
        dates = {t["entry_date"] for t in tgt}
        agree = len(dates) == 1
        same_date += agree
        read.append({"citing_entry_id": g["entry_id"], "targets": g["n"],
                     "target_dates": sorted(d for d in dates if d),
                     "all_same_date": agree,
                     "slugs": [t["slug"] for t in tgt]})
    return {"read": len(groups), "all_targets_share_the_cited_date": same_date,
            "sample": read}


def verify_dateline_is_a_different_fact(conn, sample=12) -> dict:
    """Read entries whose dateline place is never in their own text.

    'Westminster' at the foot of a writ is where the chancery sealed it. If the
    word is genuinely absent from the entry's prose, the dateline is carrying a
    fact the text does not state, which is what makes it a second link type
    rather than a missed mention."""
    rows = conn.execute(
        "SELECT e.slug, l.canonical_name AS dateline, e.entry_text AS txt"
        " FROM entries e JOIN locations l ON l.id = e.location_id"
        " WHERE e.location_id IS NOT NULL AND NOT EXISTS"
        " (SELECT 1 FROM entry_places x WHERE x.entry_id = e.id"
        "  AND x.location_id = e.location_id)"
        f" ORDER BY e.id % 7919 LIMIT {int(sample)}").fetchall()
    absent = 0
    read = []
    for r in rows:
        in_text = (r["dateline"] or "").lower() in (r["txt"] or "").lower()
        absent += not in_text
        read.append({"entry": r["slug"], "dateline": r["dateline"],
                     "named_in_the_prose": in_text})
    return {"read": len(rows), "dateline_absent_from_prose": absent,
            "sample": read}


VERIFIERS = {
    "office-saw-a-person-the-person-pass-did-not": verify_office_person_gap,
    "lifetimes-that-are-not-lives": verify_span_envelopes,
    "a-citation-with-several-targets": verify_citation_fanout,
    "place-links-of-two-kinds": verify_dateline_is_a_different_fact,
}


def verify(conn, sample=30) -> dict:
    return {k: fn(conn, sample) for k, fn in VERIFIERS.items()}


# ---------------------------------------------------------------------------
# 4. PROPOSE
# ---------------------------------------------------------------------------

def _url(kind: str, slug: str) -> str:
    return f"/{kind}/{slug}" if slug else ""


def propose(conn, anom: dict, per_class: int = 200) -> list[dict]:
    """Rows for a human to dispose of, one per instance, each naming its evidence.

    Every row carries the words a reader can check, never a score, and a link
    to the page where the claim can be read. Grades use the evidence
    vocabulary (exact / inferred / uncertain), and a machine never writes the
    top word of the identification scale."""
    rows: list[dict] = []

    for r in conn.execute(
            "SELECT e.slug AS entry, p.slug AS person, p.canonical_name AS name,"
            " f.canonical_name AS office, e.entry_text AS txt"
            " FROM office_holder_entries o JOIN entries e ON e.id = o.entry_id"
            " JOIN persons p ON p.id = o.person_id JOIN offices f ON f.id = o.office_id"
            " WHERE NOT EXISTS (SELECT 1 FROM entry_persons ep"
            "  WHERE ep.entry_id = o.entry_id AND ep.person_id = o.person_id)"
            f" ORDER BY o.entry_id LIMIT {int(per_class)}"):
        text = (r["txt"] or "").lower()
        nm = (r["name"] or "").lower()
        parts = [w for w in nm.split() if len(w) > 2]
        if nm in text:
            grade, proposal = "exact", "add the person link"
            ev = f"the entry text contains \"{r['name']}\" in full"
        elif parts and parts[-1] in text:
            grade, proposal = "inferred", "add the person link"
            ev = (f"the entry text contains \"{parts[-1]}\" but not the full"
                  f" name \"{r['name']}\"")
        else:
            grade, proposal = "uncertain", "withdraw the office tenure for this entry"
            ev = f"the entry text contains no part of \"{r['name']}\""
        rows.append({
            "finding": "office-saw-a-person-the-person-pass-did-not",
            "subject": r["person"], "subject_url": _url("person", r["person"]),
            "target": r["entry"], "target_url": _url("entry", r["entry"]),
            "proposal": proposal, "evidence": ev, "grade": grade,
            "teaches": "pass", "status": "proposed", "decided_by": DECIDED_BY,
            "note": f"etl.offices records this man as {r['office']} on the"
                    f" strength of this entry; etl.people does not put him in it",
        })

    for r in conn.execute(
            "SELECT p.slug, p.canonical_name AS name, p.n_entries,"
            " s.year_min, s.year_max, s.span, a.external_uri, a.relation"
            " FROM person_same_as a"
            " JOIN person_split_candidates s ON s.person_id = a.person_id"
            " JOIN persons p ON p.id = a.person_id"
            f" ORDER BY s.span DESC, p.n_entries DESC LIMIT {int(per_class)}"):
        rows.append({
            "finding": "authority-on-an-envelope",
            "subject": r["slug"], "subject_url": _url("person", r["slug"]),
            "target": r["external_uri"], "target_url": r["external_uri"],
            "proposal": "hold the identifier at the constituent, not the record",
            "evidence": (f"{r['n_entries']} entries across {r['span']} years"
                         f" ({r['year_min']} to {r['year_max']}), which is more"
                         f" than one life"),
            "grade": "uncertain", "teaches": "pass",
            "status": "proposed", "decided_by": DECIDED_BY,
            "note": (f"etl.reconcile calls this record {r['relation']}"
                     f" {r['external_uri']}; etl.personsplit calls it more than"
                     f" one person. Split first, then say which man is the one"
                     f" the authority names"),
        })

    for r in conn.execute(
            "SELECT a.external_uri, GROUP_CONCAT(p.slug, ' ') AS slugs,"
            " COUNT(DISTINCT a.person_id) AS n FROM person_same_as a"
            " JOIN persons p ON p.id = a.person_id GROUP BY a.external_uri"
            f" HAVING n > 1 ORDER BY n DESC LIMIT {int(per_class)}"):
        slugs = (r["slugs"] or "").split()
        rows.append({
            "finding": "one-uri-many-people",
            "subject": slugs[0] if slugs else "",
            "subject_url": _url("person", slugs[0]) if slugs else "",
            "target": " ".join(slugs[1:]), "target_url": r["external_uri"],
            "proposal": "merge these records, or withdraw all but one identifier",
            "evidence": f"{r['n']} person records carry {r['external_uri']}",
            "grade": "inferred", "teaches": "pass",
            "status": "proposed", "decided_by": DECIDED_BY,
            "note": "two of our records claim to be one outside person; either"
                    " they are the same man and should be one record, or the"
                    " reconciliation matched on the name alone",
        })

    return rows


def write_decisions(rows: list[dict], path: str = DECISIONS_CSV) -> int:
    return upsert_decision_csv(path, DECISION_FIELDS, rows,
                               ("finding", "subject", "target"))


def write_inventory(inv: dict, path: str = INVENTORY_CSV) -> int:
    """The inventory as a curatable file: a human can mark a link retired."""
    rows = []
    for r in inv["id_links"]:
        if r["parent"] == "(never set)":
            continue
        prov = inv["provenance"].get(r["table"], {})
        words = []
        for col, info in prov.items():
            if info.get("free_text") or col in ("confidence",):
                continue
            words.append(f"{col}=" + "/".join(list(info["values"])[:6]))
        pool = r["subject_pool"] or 0
        rows.append({
            "link": f"{r['table']}.{r['column']} -> {r['parent']}",
            "table_name": r["table"], "column_name": r["column"],
            "parent": r["parent"], "rows": r["rows"], "linked": r["linked"],
            "unresolved": r["unresolved"], "subjects": r["subjects"],
            "subject_pool": pool,
            "coverage_pct": f"{100.0 * r['subjects'] / pool:.1f}" if pool else "",
            "provenance": "; ".join(words), "status": "proposed",
            "decided_by": DECIDED_BY, "note": "",
        })
    return upsert_decision_csv(path, INVENTORY_FIELDS, rows, ("link",))


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------

def _print_inventory(inv: dict) -> None:
    print("LINK INVENTORY, discovered from the database")
    print(f"  entity tables: " + ", ".join(
        f"{t} {n:,}" for t, n in sorted(inv["entities"].items(),
                                        key=lambda kv: -kv[1])))
    print("\n  links by id (rows, distinct subjects, share of the pool they reach)")
    for r in inv["id_links"]:
        if r["parent"] == "(never set)":
            print(f"    {r['table']}.{r['column']:<20} never set"
                  f" ({r['rows']:,} rows)")
            continue
        pool = r["subject_pool"] or 0
        cov = f"{100.0 * r['subjects'] / pool:5.1f}%" if pool else "    ?"
        bad = f"  UNRESOLVED {r['unresolved']:,}" if r["unresolved"] else ""
        print(f"    {r['table']}.{r['column']:<22} -> {r['parent']:<14}"
              f" {r['linked']:>9,} links  {r['subjects']:>8,} subjects"
              f" {cov} of {pool:,}{bad}")
    print("\n  links by name (these cannot be checked by any key)")
    for r in inv["name_links"]:
        pct = 100.0 * r["linked"] / r["rows"] if r["rows"] else 0
        print(f"    {r['table']}.{r['column']:<24} -> {r['parent']:<26}"
              f" {r['rows']:>8,} rows, {pct:5.1f}% land")
    print("\n  who built what (the values the rows carry)")
    for table in sorted(inv["provenance"]):
        for col, info in sorted(inv["provenance"][table].items()):
            if info.get("free_text"):
                continue
            vals = ", ".join(f"{k} {v:,}" for k, v in
                             list(info["values"].items())[:8])
            print(f"    {table}.{col:<18} {vals}")
    if inv["absent_layers"]:
        print("\n  layers the code builds that this corpus does not have")
        for r in inv["absent_layers"]:
            print(f"    {r['table']:<22} {r['built_by']}")


def _print_anomalies(anom: dict) -> None:
    print("\nANOMALIES, most instructive first")
    for name, _ in CLASSES:
        r = anom.get(name)
        if r is None:
            continue
        of = f" of {r['of']:,}" if r.get("of") else ""
        pct = (f" ({100.0 * r['n'] / r['of']:.1f}%)"
               if r.get("of") and r.get("n") else "")
        print(f"\n  {name}")
        print(f"    {r['n']:,}{of}{pct}: {r['finding']}")
        print(f"    teaches: {r['teaches']} ({TEACHES[r['teaches']]})")
        for k, v in r.items():
            if k in ("n", "of", "teaches", "finding", "sample"):
                continue
            print(f"    {k}: {v:,}" if isinstance(v, int) else f"    {k}: {v}")
        for s in (r.get("sample") or [])[:4]:
            print("      " + "  ".join(f"{k}={v}" for k, v in s.items())[:190])


def _print_verify(ver: dict) -> None:
    print("\nVERIFIED BY READING")
    for name, r in ver.items():
        print(f"  {name}: read {r['read']}")
        for k, v in r.items():
            if k in ("read", "sample"):
                continue
            print(f"    {k}: {v}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.linkaudit",
                                 description=__doc__.splitlines()[0])
    ap.add_argument("db")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--inventory", action="store_true",
                    help="the inventory only, no anomaly hunt")
    ap.add_argument("--anomaly", help="one class by name")
    ap.add_argument("--verify", action="store_true",
                    help="read the entries behind the samples and count the"
                         " ones that hold up")
    ap.add_argument("--sample", type=int, default=12)
    ap.add_argument("--out", default=DECISIONS_CSV)
    ap.add_argument("--no-write", action="store_true",
                    help="measure and report only; touch no file")
    args = ap.parse_args(argv)

    conn = db_connect(args.db, readonly=True)
    try:
        inv = inventory(conn)
        if args.json and args.inventory:
            print(json.dumps(inv, indent=2, default=str))
            return 0
        if not args.json:
            _print_inventory(inv)
        if args.inventory:
            if not args.no_write:
                n = write_inventory(inv)
                print(f"\n   wrote {n} new inventory rows -> {INVENTORY_CSV}")
            return 0
        anom = anomalies(conn, args.anomaly, args.sample)
        ver = verify(conn, args.sample) if args.verify else {}
        if args.json:
            print(json.dumps({"inventory": inv, "anomalies": anom,
                              "verified": ver}, indent=2, default=str))
        else:
            _print_anomalies(anom)
            if ver:
                _print_verify(ver)
        if not args.no_write:
            rows = propose(conn, anom)
            n = write_decisions(rows, args.out)
            m = write_inventory(inv)
            log(f"\n   wrote {n} new proposals -> {args.out}"
                f" and {m} new inventory rows -> {INVENTORY_CSV}"
                f" (status=proposed; nothing in the corpus was changed)")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
