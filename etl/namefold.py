"""Which surname groupings should a human look at first?

`persons.surname_key` is a phonetic skeleton, and it is mostly RIGHT: it joins
Nevill to Nevyle, and — the join a reader could never make alone — Mortuo Mari
to Mortimer, Bello Campo to Beauchamp. It is also sometimes catastrophically
wrong: `er` gathers Eure, Eyre, *Henry* and the OCR'd noun *heir*; `burg` fuses
the de Burgh lineage with anyone living atte Brigge.

Three string-similarity approaches were tested and all three failed, because
the errors are not spelling errors (see the 2026-08-23 spec). So this module
does not try to decide. It **measures suspicion** and ranks, so the 475 keys
carrying a third of the corpus can be adjudicated in the order that removes
the most damage per decision.

Two signals, both cheap, neither a verdict:

* **clusters** — single-linkage over the spellings inside the key. One cluster
  is a family spelled many ways; several means the key may hold several names.
* **particle classes** — a particle says what KIND of byname a name is.
  `de Burgh` is where a man is from; `atte Brigge` is what he lives beside;
  `le Heir` is what he is. Disagreement inside one key is real evidence,
  where letter-similarity is not.

    python3 -m etl.namefold data/rolls_current.db --top 40
"""
from __future__ import annotations

import re
import sys
from difflib import SequenceMatcher

from .db import connect, table_exists
from .nameparts import PARTICLES
from .cli import db_from_argv

# A clerk drops "de" as freely as he keeps it, so bare and de- forms are one
# class. atte/le/fitz are not: they say something different about the man.
PARTICLE_CLASS: dict[str, str] = {"": "topo", "de": "topo", "of": "topo", "d": "topo"}
for _p in PARTICLES:
    _q = _p.lower().replace(" ", "")
    if _q in PARTICLE_CLASS:
        continue
    PARTICLE_CLASS[_q] = ("locative" if _q.startswith(("att", "ate", "del", "dele", "bythe"))
                          else "patronymic" if _q.startswith(("fitz", "fil", "ap"))
                          else "byname")

_PART_RE = re.compile(
    r"\b(atte|atter|att|ate|de\s+la|dela|del|dele|de|of|le|la|fitz|filius|ap)\s+(\S.*)$",
    re.I)

SCHEMA = """
CREATE TABLE IF NOT EXISTS name_suspicion (
  surname_key  TEXT PRIMARY KEY,
  label        TEXT,
  people       INTEGER NOT NULL,
  attestations INTEGER NOT NULL,
  clusters     INTEGER NOT NULL,
  classes      INTEGER NOT NULL,
  suspect      INTEGER NOT NULL,
  note         TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS person_name_doubt (
  person_id INTEGER PRIMARY KEY,
  reason    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_name_suspicion_rank
  ON name_suspicion(suspect, attestations);
"""


def particle_class(name: str) -> str:
    """What kind of byname this is, by its particle."""
    m = _PART_RE.search(name or "")
    p = re.sub(r"\s+", "", m.group(1).lower()) if m else ""
    return PARTICLE_CLASS.get(p, "byname")


def surname_is_a_stray_forename(canonical_name: str, surname: str,
                                forenames: set[str]) -> bool:
    """A bare forename in the surname column is a parse failure, not a name.

    39 people carry the surname "Henry", 88 carry "John". But the word alone
    does not decide it: `de Lucy` is the chief justiciar's family and `de
    Pateshull` is a Northamptonshire village, and both words are also
    forenames. The particle is what separates them — `de Lucy` and `fitz
    Henry` are surnames, a bare "Henry" is the forename column bleeding
    across. Measured: Lucy carries a particle on 33 of 37 people, Pateshull
    on 22 of 22, Walerand on 0 of 11.

    Flagged, never deleted: the person keeps their record and their serial.
    """
    if not surname or " " in surname.strip():
        return False
    if surname.strip().lower() not in forenames:
        return False
    return particle_class(canonical_name or "") == "topo" and \
        not _PART_RE.search(canonical_name or "")


def clusters(spellings: list[str], threshold: float = 0.72) -> int:
    """Single-linkage groups among the spellings. Deliberately single and not
    complete linkage: complete linkage splits Nevill from Nevyle and tears
    Mortuo Mari off Mortimer, which is the merge worth keeping."""
    names = [s.lower() for s in spellings if s]
    if len(names) < 2:
        return 1
    parent = {n: n for n in names}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if SequenceMatcher(None, a, b).ratio() >= threshold:
                parent[find(a)] = find(b)
    return len({find(n) for n in names})


def score(spellings: list[str], names: list[str]) -> tuple[int, int, bool, str]:
    """(clusters, particle classes, suspect, why) for one surname key."""
    n_cl = clusters(spellings)
    kinds = {particle_class(n) for n in names if n}
    why = []
    if n_cl > 1:
        why.append(f"{n_cl} spelling clusters")
    # Only SOME particle disagreements are evidence. "le Gray" beside "de Gray"
    # is one family and a clerk's whim, and flagging it buries the queue in
    # Smiths and Tailors. "atte Brigge" beside "de Burgh" is two families:
    # a locative says what a man lives beside, a toponymic where he is from.
    if kinds & {"locative", "patronymic"} and kinds & {"topo", "byname"}:
        why.append("mixed " + "/".join(sorted(kinds)))
    return n_cl, len(kinds), bool(why), "; ".join(why) or "one name, many spellings"


def build(conn, limit_spellings: int = 15) -> list[tuple]:
    rows = conn.execute(
        "SELECT p.surname_key AS k, count(*) AS people,"
        "       COALESCE(sum(p.entry_count), 0) AS attest"
        "  FROM persons p WHERE p.surname_key IS NOT NULL AND p.surname_key <> ''"
        " GROUP BY p.surname_key HAVING people > 1"
    ).fetchall()
    labels = ({r["surname_key"]: r["label"]
               # NOT a verdict. "Henry Robert" is the forename column bleeding
             # across; "John Sampson" is a hardened patronymic and a real
             # name, and no signal in this corpus separates them — Sampson
             # scores 17/17 exactly as Walerand scores 10/11. So this records
             # doubt for a reader's eye and changes nothing.
             for r in conn.execute("SELECT surname_key, label FROM family_labels")}
              if table_exists(conn, "family_labels") else {})

    out: list[tuple] = []
    for r in rows:
        got = conn.execute(
            "SELECT surname, canonical_name FROM persons WHERE surname_key = ?"
            " AND surname <> '' ORDER BY entry_count DESC LIMIT ?",
            (r["k"], limit_spellings)).fetchall()
        n_cl, n_kind, suspect, why = score([g["surname"] for g in got],
                                           [g["canonical_name"] for g in got])
        out.append((r["k"], labels.get(r["k"]), r["people"], r["attest"],
                    n_cl, n_kind, int(suspect), why))
    return out


def flag_stray_forenames(conn) -> int:
    """Record every person whose surname is a forename with no particle."""
    from .forenames import ALL_FORENAMES_LC
    doubt = [(r["id"], f"surname {r['surname']!r} is also a forename and the "
                      "name carries no particle: either the forename column "
                      "bled across, or it is a hardened patronymic")
             for r in conn.execute(
                 "SELECT id, canonical_name, surname FROM persons"
                 " WHERE surname IS NOT NULL AND surname <> ''")
             if surname_is_a_stray_forename(r["canonical_name"], r["surname"],
                                            ALL_FORENAMES_LC)]
    conn.execute("DELETE FROM person_name_doubt")
    conn.executemany("INSERT INTO person_name_doubt (person_id, reason)"
                     " VALUES (?,?)", doubt)
    return len(doubt)


def run(db_path: str) -> dict:
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        n_doubt = flag_stray_forenames(conn)
        rows = build(conn)
        conn.execute("DELETE FROM name_suspicion")
        conn.executemany(
            "INSERT INTO name_suspicion (surname_key, label, people, attestations,"
            " clusters, classes, suspect, note) VALUES (?,?,?,?,?,?,?,?)", rows)
        conn.commit()
        susp = [r for r in rows if r[6]]
        return {"keys": len(rows), "suspect": len(susp),
                "attest_at_risk": sum(r[3] for r in susp), "doubt": n_doubt}
    finally:
        conn.close()


def main(argv: list[str]) -> int:
    top = 25
    if "--top" in argv:
        top = int(argv[argv.index("--top") + 1])
    # `--top 25` puts a bare number in argv, which is what skip_digits is
    # for. One reader, so the help check cannot go missing in a second copy.
    db = db_from_argv(argv, "", skip_digits=True)
    n = run(db)
    print(f"{n['keys']:,} multi-person keys; {n['suspect']:,} suspect, "
          f"holding {n['attest_at_risk']:,} attestations")
    print(f"{n['doubt']:,} people carry a forename in the surname column")
    conn = connect(db, readonly=True)
    try:
        print(f"\n{'key':12s} {'label':14s} {'people':>7s} {'attest':>7s}  why")
        for r in conn.execute(
                "SELECT * FROM name_suspicion WHERE suspect = 1"
                " ORDER BY attestations DESC LIMIT ?", (top,)):
            print(f"{r['surname_key']:12s} {(r['label'] or '?'):14s}"
                  f" {r['people']:7d} {r['attestations']:7d}  {r['note']}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
