"""Typed, dated, cited statements the rolls make about a person.

Eleven questions -- who holds what, who is lord of whom, who went to war, whose
side were they on, who was ward to whom, where was their power -- are not
eleven problems. They are one problem asked eleven times, because every answer
is the same sentence: a SUBJECT, a PREDICATE, an OBJECT, a year, and the entry
that says so.

    "the wardship of the lands late of John de Grey"
        -> X  has-wardship-of  John de Grey        [entry 1234, 1327]
    "Alice, his aunt"
        -> Alice  kin-of(aunt)  X                  [entry 5678, 1301]

So there is one table and one runner, and a new question is a new pattern
rather than a new schema. "Where does their power shift" is not a twelfth
predicate at all: it is these facts grouped by decade.

THE BINDING PROBLEM, which is what makes this hard. An entry names five people
and a manor; the manor belongs to one of them. A pattern is only admitted here
if it BINDS -- if the roll's own word order ties the object to a particular
name -- and the name must fold onto a person the entry already links to. A
pattern that merely proves a manor and a man appear together is not evidence
and is not extracted.

    python3 -m etl.facts data/rolls_current.db
"""
from __future__ import annotations

import re
import sys
from collections import defaultdict

from .db import connect
from .mentions import by_entry, whose
from .cli import db_from_argv

SCHEMA = """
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

_N = (r"[A-Z][a-z]{2,12}"
      r"(?:\s+(?:de|le|la|del|atte|of)\s+[A-Z]?[a-z]{2,18}|\s+[A-Z][a-z]{2,18}){0,2}")

# Every pattern binds: the roll's own word order ties the object to a name.
# (predicate, role-group, subject-group, object-group, object kind, regex)
PATTERNS: tuple[tuple, ...] = (
    # "Alice, his aunt" / "Ralph his brother" -- the kin word follows the name
    # it describes, which is the tightest binding in the corpus.
    ("kin-of", 2, 1, None, "none",
     re.compile(rf"({_N}),?\s+(?:his|her|their)\s+"
                r"(uncle|aunt|nephew|niece|cousin|grandfather|grandmother"
                r"|brother|sister|kinsman|kinswoman|godson|goddaughter)\b")),
    # "the king's kinsman John de Warenna" -- kinship to the CROWN, which the
    # rolls state 2,464 times and which the possessive pattern above cannot
    # see because the king is not a named person in the entry. It is the single
    # commonest kin statement in the corpus and it is a political fact as much
    # as a family one.
    ("king's-kin", 1, 2, None, "none",
     # THE APOSTROPHE IS NOT THERE. Measured: "the king s kinsman" occurs 1,327
     # times against 43 for "the king's kinsman" -- the scanner drops it, so a
     # pattern that requires it reads 3% of the corpus. This is true of every
     # possessive here, not just this one.
     re.compile(rf"(?:the\s+)?king\s*(?:'|\u2019)?\s*s\s+"
                r"(kinsman|kinswoman|cousin|uncle|nephew|brother|sister|son"
                rf"|daughter|mother|consort)\s+({_N})")),
    # "the wardship of the lands late of John de Grey" -- names the DEAD man
    # whose heir is in ward. The guardian is whoever the grant is to, which the
    # entry's own grantee clause supplies; where it does not, the fact is still
    # worth having against the dead man's record.
    # WHAT A WARDSHIP IS OF, counted rather than guessed. Requiring the literal
    # word "lands" caught 480 facts from 3,130 wardship entries -- 15% recall --
    # because the clerks also write it of a manor (586), a castle (295), "all
    # the" (696), "the said" (605) and "two parts" (248). The gap is bounded
    # and may not cross a full stop, so the name stays inside the clause.
    ("lands-in-ward", None, None, 1, "person",
     # GREEDY, deliberately. The clause is "wardship of the manor of Wath late
     # of John de Grey": a lazy gap stops at the first "of <Name>" and captures
     # the MANOR. The person is the last "of" in the clause, and the gap may
     # not cross a stop or a semicolon, so it stays inside one clause.
     re.compile(rf"(?:wardship|custody|keeping)\s+of\s+"
                rf"[^.;]{{0,70}}\s+(?:late\s+)?of\s+({_N})")),
    # holds-of is NOT here, and the reason is worth keeping. "held of the king
    # in chief" names the LORD, never the tenant, and the tenant is whoever the
    # inquisition is about -- a man the corpus links reliably only 7.9% of the
    # time, because his name is printed in small caps and is the worst-OCR'd
    # string in the entry. Extracting it against everyone else the entry names
    # produced 761,505 facts recording jurors as tenants-in-chief. A lordship
    # layer needs decedent extraction first.
    # "nominating Ralph de Nevill ... his attorney" -- a chosen tie, and a
    # stronger one than appearing in the same document.
    ("attorney-for", None, None, 1, "person",
     re.compile(rf"nominat(?:ing|es)\s+({_N})")),
)


def find(conn) -> list[tuple]:
    linked = by_entry(conn)
    out: list[tuple] = []
    for r in conn.execute("SELECT id, year, entry_text FROM entries"
                          " WHERE entry_text IS NOT NULL"):
        here = linked.get(r["id"])
        if not here:
            continue
        text = r["entry_text"]
        for predicate, g_role, g_subj, g_obj, obj_kind, rx in PATTERNS:
            for m in rx.finditer(text):
                role = (m.group(g_role).lower() if g_role else "")
                obj = (m.group(g_obj).strip() if g_obj else "")
                if g_subj:
                    # the name IS the subject: "Alice, his aunt"
                    pid = whose(m.group(g_subj), here)
                    if pid is None:
                        continue
                    out.append((pid, predicate, role, obj_kind, obj,
                                r["id"], r["year"], "text"))
                else:
                    # The captured name IS the person the fact is about: the man
                    # whose lands went into ward, the man made an attorney. It
                    # is recorded against HIM and nobody else.
                    #
                    # Attaching it to everyone else the entry named instead --
                    # on the theory that the roll's subject is the grantee --
                    # is broadcasting, not binding, and it generated three
                    # quarters of a million false facts before this was caught.
                    pid = whose(obj, here)
                    if pid is not None:
                        out.append((pid, predicate, role, obj_kind, obj,
                                    r["id"], r["year"], "text"))
    return out


def run(db_path: str) -> dict:
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        rows = find(conn)
        conn.execute("DELETE FROM person_fact")
        conn.executemany(
            "INSERT OR IGNORE INTO person_fact (person_id, predicate, role,"
            " object_kind, object_text, entry_id, year, basis)"
            " VALUES (?,?,?,?,?,?,?,?)", rows)
        conn.commit()
        by = {r["predicate"]: (r["n"], r["people"]) for r in conn.execute(
            "SELECT predicate, count(*) AS n, count(DISTINCT person_id) AS people"
            "  FROM person_fact GROUP BY predicate")}
        total = conn.execute("SELECT count(*) FROM person_fact").fetchone()[0]
        return {"rows": total, "by_predicate": by}
    finally:
        conn.close()


def main(argv: list[str]) -> int:
    db = db_from_argv(argv, "", default="data/rolls_current.db")
    n = run(db)
    print(f"{n['rows']:,} facts")
    for pred, (rows, people) in sorted(n["by_predicate"].items(),
                                       key=lambda kv: -kv[1][0]):
        print(f"  {pred:16s} {rows:8,} over {people:7,} people")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
