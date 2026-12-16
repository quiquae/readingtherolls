"""One statement the rolls make, in a shape that serves every page.

Eleven questions -- who holds what, who is lord of whom, who was ward to whom,
where does a family's power sit -- are one question asked eleven times, and the
answer is always the same sentence: a SUBJECT, a PREDICATE, an OBJECT, the act
that says so, and a year. `person_fact` answered it for one kind of subject.
This answers it for every kind, because the subject is tagged:

    subject_kind='person'  a person page       John de Grey  has-ward  ...
    subject_kind='place'   a place page         manor of Wath held-of  the king
    subject_kind='office'  a title page         (later)

That one column is what lets a place page and a title page be the same query
with a different WHERE. Today the table holds person-subject facts and carries
the `item_id` of the act each one sits in -- the capability `person_fact` never
had, so a two-act entry's facts are separable. The place and office rows the
schema is built for are the next layer's to fill; the first candidate,
`holds-of`, is written and measured but not yet trustworthy (see the note by
its import).

BUILT BY PROJECTION, NOT BY PARSING AGAIN. Every fact is bound through the
mention layer: a rule finds its phrase, and the subject and object resolve to
mentions the parser already placed at their offsets, in the same act. So the
binding that produced 761,505 false facts is not re-solved per predicate -- it
is `entry_mention`, solved once, and a fact that cannot find its parties among
an act's mentions is not emitted.

`person_fact` is rebuilt here as a projection -- the person-subject rows of this
table -- so nothing downstream that reads it has to change while it gains a
place and a title layer beside it.

    python3 -m etl.entryfact data/rolls_current.db
"""
from __future__ import annotations

import sys
from collections import defaultdict

from .db import connect
from .debt import debt_facts               # the recognisance, bound through mentions
from .facts import PATTERNS, _N            # the proven person rules, not a copy
from .ingest import all_ingested           # the corrected prior extraction, the floor
from .travel import travel_facts          # who left the realm, and why
from .mentions import by_entry, whose
from .cli import db_from_argv

# holds-of -- a place fact -- is written and measured (etl/holdsof.py) but NOT
# built here yet, and the reason is in docs/FINDINGS.md: bound to the nearest
# place mention, its subject is the IPM's COUNTY heading (Sussex, Berks) far
# more often than the tenement, because the manor is usually an unresolved vill
# and the county is the only gazetteer place in reach. It needs the
# inquisition's own vill heading as the subject, which is section-parsing, not
# phrase-matching -- the frame layer's job. Shipping it now would be 74,743
# facts with the wrong subject, so it waits.

SCHEMA = """
CREATE TABLE IF NOT EXISTS entry_fact (
  id          INTEGER PRIMARY KEY,
  entry_id    INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
  item_id     INTEGER,                       -- the act, where known
  subject_kind TEXT   NOT NULL,              -- person|place|office
  subject_ref INTEGER,                       -- persons.id / locations.id
  subject_text TEXT   NOT NULL DEFAULT '',   -- surface, for the unresolved
  predicate   TEXT    NOT NULL,
  qualifier   TEXT    NOT NULL DEFAULT '',   -- the aunt/juror detail of the fact
  object_kind TEXT    NOT NULL DEFAULT 'none',
  object_ref  INTEGER,
  object_text TEXT    NOT NULL DEFAULT '',
  year        INTEGER,
  basis       TEXT    NOT NULL DEFAULT 'text',   -- text|index|inferred|corrected
  source      TEXT    NOT NULL DEFAULT 'text'    -- which pass produced it
);
-- read forward: a person / place / title page is a range scan, no join
CREATE INDEX IF NOT EXISTS idx_entry_fact_subject
  ON entry_fact(subject_kind, subject_ref, predicate, year);
-- read backward: who held of this lord, who was ward to this man
CREATE INDEX IF NOT EXISTS idx_entry_fact_object
  ON entry_fact(object_kind, object_ref, predicate);
CREATE INDEX IF NOT EXISTS idx_entry_fact_entry ON entry_fact(entry_id);

-- person_fact is now a VIEW of this table's person-subject rows, so its one
-- reader keeps working unchanged. Kept as a real table (rebuilt below) rather
-- than a SQL view because its indexes are tuned separately.
CREATE TABLE IF NOT EXISTS person_fact (
  person_id   INTEGER NOT NULL,
  predicate   TEXT    NOT NULL,
  role        TEXT    NOT NULL DEFAULT '',
  object_kind TEXT    NOT NULL DEFAULT 'none',
  object_text TEXT    NOT NULL DEFAULT '',
  entry_id    INTEGER NOT NULL,
  year        INTEGER,
  basis       TEXT    NOT NULL DEFAULT 'text',
  PRIMARY KEY (person_id, predicate, object_text, entry_id)
);
CREATE INDEX IF NOT EXISTS idx_person_fact_read
  ON person_fact(person_id, predicate, year);
CREATE INDEX IF NOT EXISTS idx_person_fact_object
  ON person_fact(object_kind, object_text);
"""


def _act_spans(conn) -> dict[int, list[tuple[int, int, int]]]:
    """entry id -> [(char_start, char_end, item_id)], minable acts only.

    A fact inherits the act its subject phrase falls in, so a two-act entry's
    facts are separable. Quarantined acts are absent, so a fact cannot be bound
    inside one.
    """
    dead = {r["item_id"] for r in conn.execute("SELECT item_id FROM act_quarantine")} \
        if _has(conn, "act_quarantine") else set()
    out: dict[int, list[tuple[int, int, int]]] = defaultdict(list)
    for r in conn.execute("SELECT id, entry_id, char_start, char_end FROM entry_items"):
        if r["id"] not in dead:
            out[r["entry_id"]].append((r["char_start"], r["char_end"], r["id"]))
    return out


def _has(conn, table: str) -> bool:
    return bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table,)).fetchone())


def _act_of(spans: list[tuple[int, int, int]], pos: int) -> int | None:
    for lo, hi, item in spans:
        if lo <= pos < hi:
            return item
    return None


def person_facts(conn) -> list[tuple]:
    """The four person predicates, bound as before but tagged with their act.

    The rules and their binding are imported from etl.facts unchanged -- this is
    the same extraction, projected into the wider table, so its counts are a
    regression check on the move rather than a new number to trust.
    """
    linked = by_entry(conn)
    spans_by_entry = _act_spans(conn)
    out: list[tuple] = []
    for r in conn.execute("SELECT id, year, entry_text FROM entries"
                          " WHERE entry_text IS NOT NULL"):
        here = linked.get(r["id"])
        if not here:
            continue
        text = r["entry_text"]
        spans = spans_by_entry.get(r["id"], [])
        for predicate, g_role, g_subj, g_obj, obj_kind, rx in PATTERNS:
            # kin-of is retired as a SOURCE: person_relationships already holds
            # 204,061 kin relations, cited and corrected, and ingest_relations
            # brings them in. The pattern lives on only as the Phase-2
            # cross-check (etl.factcheck), never writing a fact here.
            if predicate == "kin-of":
                continue
            for m in rx.finditer(text):
                role = (m.group(g_role).lower() if g_role else "")
                obj = (m.group(g_obj).strip() if g_obj else "")
                name_grp = g_subj if g_subj else g_obj
                pid = whose(m.group(name_grp), here)
                if pid is None:
                    continue
                item = _act_of(spans, m.start(name_grp))
                if item is None:      # the phrase fell in a quarantined act
                    continue
                # subject is the person; object carried only when the pattern
                # names a second party (kin to the crown records the crown as
                # object_text, the ward's father records nobody).
                out.append((r["id"], item, "person", pid, "",
                            predicate, role, obj_kind,
                            None, obj if g_subj else "",
                            r["year"], "text", "text"))
    return out


def _src(rows: list[tuple], source: str) -> list[tuple]:
    """Stamp a text-pass's 12-field tuples with their source (the 13th field)."""
    return [t + (source,) if len(t) == 12 else t for t in rows]


def build(conn) -> dict:
    # entry_fact is fully derived and rebuilt every run, so it is dropped rather
    # than emptied: a DELETE keeps a stale schema, and this table's columns grow
    # as sources are added (the `source` column did exactly that).
    conn.execute("DROP TABLE IF EXISTS entry_fact")
    conn.executescript(SCHEMA)

    # The corrected floor first, then the text passes that supplement it.
    rows = all_ingested(conn)
    rows += _src(person_facts(conn), "text")
    rows += _src(debt_facts(conn), "text")
    rows += _src(travel_facts(conn), "text")
    conn.executemany(
        "INSERT INTO entry_fact (entry_id, item_id, subject_kind, subject_ref,"
        " subject_text, predicate, qualifier, object_kind, object_ref,"
        " object_text, year, basis, source) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)

    # person_fact = the person-subject rows, in the old shape.
    conn.execute("DELETE FROM person_fact")
    conn.execute(
        "INSERT OR IGNORE INTO person_fact (person_id, predicate, role,"
        " object_kind, object_text, entry_id, year, basis)"
        " SELECT subject_ref, predicate, qualifier, object_kind, object_text,"
        "        entry_id, year, basis FROM entry_fact"
        " WHERE subject_kind='person' AND subject_ref IS NOT NULL")
    conn.commit()

    by_kind = dict(conn.execute(
        "SELECT subject_kind, count(*) FROM entry_fact GROUP BY 1").fetchall())
    by_pred = dict(conn.execute(
        "SELECT predicate, count(*) FROM entry_fact GROUP BY 1").fetchall())
    by_source = dict(conn.execute(
        "SELECT source, count(*) FROM entry_fact GROUP BY 1").fetchall())
    return {"facts": conn.execute("SELECT count(*) FROM entry_fact").fetchone()[0],
            "person_fact": conn.execute("SELECT count(*) FROM person_fact").fetchone()[0],
            "by_kind": by_kind, "by_predicate": by_pred, "by_source": by_source}


def run(db_path: str) -> dict:
    conn = connect(db_path)
    try:
        return build(conn)
    finally:
        conn.close()


def main(argv: list[str]) -> int:
    db = db_from_argv(argv, "", default="data/rolls_current.db")
    n = run(db)
    kinds = ", ".join(f"{v:,} {k}" for k, v in sorted(
        n["by_kind"].items(), key=lambda kv: -kv[1]))
    print(f"{n['facts']:,} facts ({kinds}); person_fact projection {n['person_fact']:,}")
    print("by source: " + ", ".join(f"{v:,} {k}" for k, v in sorted(
        n["by_source"].items(), key=lambda kv: -kv[1])))
    for pred, c in sorted(n["by_predicate"].items(), key=lambda kv: -kv[1])[:16]:
        print(f"  {pred:16s} {c:8,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
