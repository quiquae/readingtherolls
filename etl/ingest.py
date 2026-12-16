"""Stand the fact layer on the corrected extraction the corpus already holds.

The spine was built from entry text, and then a survey found what it had walked
past: 255,540 relations in `person_relationships`, every one citing its entry
and many human-corrected; 160,699 per-entry office-holdings; 181,278
title-holdings; successions and life events. Re-deriving these from text is
slower, worse, and -- as the kin count showed -- easy to do while believing you
are adding something new.

So they are INGESTED. Each prior row becomes an `entry_fact` with its citation,
its provenance carried in `basis` (a flagged-inferred row stays inferred) and
`source` (which table it came from, so the cross-check in etl.factcheck can tell
an ingested fact from a freshly parsed one). Nothing is re-read; the corrected
data is the floor everything else stands on.

Bidirectionality is preserved, not computed: `person_relationships` already
stores both ends (a `parent` row and its mirror `son` row), so ingesting every
row gives a person page its relations in one direction without a UNION.
"""
from __future__ import annotations

# person_relationships.role values that are FAMILY -- rolled under predicate
# 'kin' with the role in the qualifier, so a person page gets all family in one
# index range. Everything else (beneficiary, complainant, servant) keeps its
# role as the predicate.
_FAMILY = {
    "parent", "child", "son", "daughter", "father", "mother",
    "sibling", "brother", "sister", "wife", "husband", "spouse",
    "uncle", "aunt", "nephew", "niece", "cousin", "kinsman", "kinswoman",
    "grandson", "granddaughter", "uncle or aunt", "nephew or niece",
    "kin", "heir",
}
_EVENTS = {"death", "dower", "marriage", "inheritance"}


def _basis(inferred, uncertain) -> str:
    return "inferred" if (inferred or uncertain) else "text"


def _has(conn, table: str) -> bool:
    return bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table,)).fetchone())


def ingest_relations(conn) -> list[tuple]:
    """person_relationships -> entry_fact (person subject).

    A family role becomes a `kin` fact with the role as qualifier; a non-family
    role keeps its own predicate; and a row carrying an event_type also emits
    that event as its own fact, so "married X" and "inherited from X" are each
    directly queryable.
    """
    out: list[tuple] = []
    for r in conn.execute(
            "SELECT person_id, role, related_name, related_person_id, entry_id,"
            "       event_type, inferred, uncertain FROM person_relationships"
            " WHERE person_id IS NOT NULL AND entry_id IS NOT NULL"):
        basis = _basis(r["inferred"], r["uncertain"])
        okind = "person"
        oref = r["related_person_id"]
        otext = r["related_name"] or ""
        role = (r["role"] or "").strip()
        if role in _FAMILY:
            pred, qual = "kin", role
        elif role:
            pred, qual = role, ""
        else:
            pred, qual = None, ""
        if pred:
            out.append((r["entry_id"], None, "person", r["person_id"], "",
                        pred, qual, okind, oref, otext, None, basis,
                        "relationships"))
        ev = (r["event_type"] or "").strip()
        if ev in _EVENTS:
            out.append((r["entry_id"], None, "person", r["person_id"], "",
                        ev, "", okind, oref, otext, None, basis,
                        "relationships"))
    return out


def ingest_offices(conn) -> list[tuple]:
    """office_holder_entries -> entry_fact, both directions.

    A person HOLDS an office, and an office IS HELD BY a person -- the second is
    what finally fills the `subject_kind='office'` dimension the spine reserved,
    so a title/office page is the same range scan as a person page.
    """
    out: list[tuple] = []
    for r in conn.execute(
            "SELECT office_id, person_id, entry_id FROM office_holder_entries"
            " WHERE office_id IS NOT NULL AND person_id IS NOT NULL"
            "   AND entry_id IS NOT NULL"):
        out.append((r["entry_id"], None, "person", r["person_id"], "",
                    "holds-office", "", "office", r["office_id"], "",
                    None, "text", "office_holder_entries"))
        out.append((r["entry_id"], None, "office", r["office_id"], "",
                    "office-held-by", "", "person", r["person_id"], "",
                    None, "text", "office_holder_entries"))
    return out


def ingest_titles(conn) -> list[tuple]:
    """entry_title_holders -> entry_fact. A title held by a person, per entry."""
    out: list[tuple] = []
    for r in conn.execute(
            "SELECT entry_id, title, office_id, person_id, reason"
            " FROM entry_title_holders WHERE person_id IS NOT NULL"
            "   AND entry_id IS NOT NULL"):
        basis = "inferred" if (r["reason"] or "").lower().startswith("infer") else "text"
        out.append((r["entry_id"], None, "person", r["person_id"], "",
                    "holds-title", (r["title"] or ""), "office", r["office_id"],
                    (r["title"] or ""), None, basis, "title_holders"))
    return out


def ingest_succession(conn) -> list[tuple]:
    """person_succession -> entry_fact. A dated handover event."""
    out: list[tuple] = []
    for r in conn.execute(
            "SELECT person_id, entry_id, year, father_name, act"
            " FROM person_succession WHERE person_id IS NOT NULL"
            "   AND entry_id IS NOT NULL"):
        out.append((r["entry_id"], None, "person", r["person_id"], "",
                    "succeeded", (r["act"] or ""), "person", None,
                    (r["father_name"] or ""), r["year"], "text", "succession"))
    return out


def ingest_life_events(conn) -> list[tuple]:
    """life_events -> entry_fact. Birth, death, and the like, where the older
    pass caught a dated life event the relations table did not."""
    out: list[tuple] = []
    for r in conn.execute(
            "SELECT entry_id, kind, subject_person_id, related_person_id,"
            "       related_name, role FROM life_events"
            " WHERE subject_person_id IS NOT NULL AND entry_id IS NOT NULL"):
        out.append((r["entry_id"], None, "person", r["subject_person_id"], "",
                    (r["kind"] or "event"), (r["role"] or ""), "person",
                    r["related_person_id"], (r["related_name"] or ""),
                    None, "text", "life_events"))
    return out


# entry_appellation.kind -> the predicate its appellation becomes. Status is a
# capacity (knight, clerk); an office appellation is a style ("earl of
# Cornwall") distinct from the resolved office link; generation (the elder/
# younger) and benefice keep their own predicates.
_APPEL_PRED = {"status": "capacity", "office": "styled",
               "generation": "generation", "benefice": "benefice"}


def ingest_appellations(conn) -> list[tuple]:
    """entry_appellation -> entry_fact. What each entry CALLS a person: their
    status, style, generation and benefice, already extracted and cited."""
    out: list[tuple] = []
    for r in conn.execute(
            "SELECT entry_id, person_id, appellation, kind, basis"
            " FROM entry_appellation WHERE person_id IS NOT NULL"
            "   AND entry_id IS NOT NULL"):
        pred = _APPEL_PRED.get(r["kind"])
        if not pred:
            continue
        out.append((r["entry_id"], None, "person", r["person_id"], "",
                    pred, (r["appellation"] or ""), "none", None, "",
                    None, (r["basis"] or "text"), "appellation"))
    return out


_SOURCES = (
    ("person_relationships", ingest_relations),
    ("office_holder_entries", ingest_offices),
    ("entry_title_holders", ingest_titles),
    ("person_succession", ingest_succession),
    ("life_events", ingest_life_events),
    ("entry_appellation", ingest_appellations),
)


def all_ingested(conn) -> list[tuple]:
    """Every prior source that is present. A missing table is skipped, not an
    error, so the fact layer degrades to what the corpus actually holds."""
    out: list[tuple] = []
    for table, fn in _SOURCES:
        if _has(conn, table):
            out += fn(conn)
    return out
