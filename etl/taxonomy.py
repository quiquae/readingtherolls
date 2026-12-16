"""A faceted, hierarchical subject vocabulary -- the SKOS tree the tags hang on.

The old tags were flat: an act was 'offence' or it was not. That answers no
useful question, because 'offence' tags a fifth of the corpus. A reader wants
"highway robbery", and a scholar wants to roll it up to "theft" and then to
"offence" -- three levels, each independently filterable. This module builds
that tree.

The 100 leaves come from the project's authority map
(data/aalt/tag_authority_map.csv), each already anchored to a Wikidata QID and a
definition. This module gives them PARENTS: a 2-3 level tree per facet, with the
offence facet following the Old Bailey Online taxonomy's shape (killing >
homicide > murder; theft > robbery > highway robbery), the standard reference
structure for medieval-through-modern English crime.

The tree is stored so a query for a parent returns all its descendants by
transitive closure -- the roll-up. External anchors (Getty AAT ids, richer
definitions) attach to any node without reshaping, filled by etl.taxonomy_enrich.

    python3 -m etl.taxonomy data/rolls_current.db
"""
from __future__ import annotations

import csv
import os
import sys

from .db import connect
from .cli import db_from_argv

_AUTHORITY_CSV = "data/aalt/tag_authority_map.csv"

SCHEMA = """
CREATE TABLE IF NOT EXISTS taxonomy (
  tag_id      TEXT PRIMARY KEY,          -- slug, stable
  parent_id   TEXT,                      -- NULL at a facet root
  facet       TEXT NOT NULL,
  label       TEXT NOT NULL,             -- human label
  depth       INTEGER NOT NULL,          -- 0 facet, 1 mid, 2+ leaf
  wikidata_qid TEXT,
  aat_id      TEXT,                      -- Getty AAT, filled by enrich
  definition  TEXT,
  n_entries   INTEGER DEFAULT 0,         -- corpus hit-count of the leaf itself
  kind        TEXT NOT NULL DEFAULT 'leaf'   -- facet|branch|leaf
);
CREATE INDEX IF NOT EXISTS idx_taxonomy_parent ON taxonomy(parent_id);
CREATE INDEX IF NOT EXISTS idx_taxonomy_facet ON taxonomy(facet);

-- the transitive closure, so a parent -> all descendants is one range scan
CREATE TABLE IF NOT EXISTS taxonomy_closure (
  ancestor   TEXT NOT NULL,
  descendant TEXT NOT NULL,
  depth      INTEGER NOT NULL,           -- 0 = self
  PRIMARY KEY (ancestor, descendant)
);
CREATE INDEX IF NOT EXISTS idx_closure_desc ON taxonomy_closure(descendant);
"""

# ---------------------------------------------------------------------------
# The tree. Branch nodes (intermediate categories) declared first with their
# facet; then every authority-map leaf is given a parent. A leaf with no entry
# here hangs directly off its facet.
# ---------------------------------------------------------------------------

# branch_id -> (facet, parent_or_None, label)
BRANCHES = {
    # offence, after the Old Bailey shape
    "violent-offence":   ("offence", None, "Violent offence"),
    "homicide-grp":      ("offence", "violent-offence", "Homicide"),
    "theft-grp":         ("offence", None, "Theft"),
    "robbery-grp":       ("offence", "theft-grp", "Robbery"),
    "fraud-offence":     ("offence", None, "Fraud and deception"),
    "public-order":      ("offence", None, "Public order and process"),
    "grave-offence":     ("offence", None, "Offence against crown or realm"),
    # ecclesiastical
    "benefice-grp":      ("ecclesiastical", None, "Benefice and patronage"),
    "eccl-property":     ("ecclesiastical", None, "Church property and dues"),
    "eccl-privilege":    ("ecclesiastical", None, "Spiritual privilege"),
    # tenure
    "landholding":       ("tenure", None, "Landholding"),
    "feudal-incident":   ("tenure", None, "Feudal incident"),
    # trade
    "customs-grp":       ("trade", None, "Customs and subsidy"),
    "commodity":         ("trade", None, "Commodity"),
    "market-right":      ("trade", None, "Market and toll right"),
    # office
    "shrieval":          ("office", None, "Shrieval and county office"),
    # law
    "commission-court":  ("law", None, "Judicial commission"),
    # military / travel
    "war-service":       ("military", None, "War service"),
    # pilgrimage
    "holy-place":        ("pilgrimage", None, "Holy place"),
    "crusade-order":     ("pilgrimage", None, "Crusade and military order"),
}

# leaf tag_id -> parent (a branch id, or a facet name for a direct child)
LEAF_PARENT = {
    # offence
    "homicide": "homicide-grp", "homicide-pardon": "homicide-grp",
    "murder": "homicide-grp", "assault": "violent-offence",
    "rape-ravishment": "violent-offence",
    "larceny-theft": "theft-grp", "robbery": "robbery-grp",
    "highway-robbery": "robbery-grp", "burglary": "theft-grp",
    "receiving-felons": "theft-grp",
    "extortion": "fraud-offence", "counterfeiting": "fraud-offence",
    "forgery": "fraud-offence", "conspiracy": "fraud-offence",
    "outlawry": "public-order", "prison-escape": "public-order",
    "approver": "public-order", "felony": "public-order",
    "treason": "grave-offence", "arson": "grave-offence",
    # ecclesiastical
    "advowson": "benefice-grp", "church-presentation": "benefice-grp",
    "prebend": "benefice-grp", "election-conge": "benefice-grp",
    "vicarage": "benefice-grp", "chantry": "benefice-grp",
    "mortmain": "eccl-property", "appropriation": "eccl-property",
    "tithe": "eccl-property", "alien-priory": "eccl-property",
    "church-fabric-art": "eccl-property",
    "indulgence": "eccl-privilege",
    # tenure
    "grant-for-life": "landholding", "seisin": "landholding",
    "in-fee": "landholding", "ad-quod-damnum": "landholding",
    "escheat": "feudal-incident", "wardship-minority": "feudal-incident",
    "dower": "feudal-incident",
    # trade
    "custom-subsidy": "customs-grp", "prise-purveyance": "customs-grp",
    "wool": "commodity", "wine": "commodity",
    "foreign-merchant": "trade", "staple": "customs-grp",
    "toll-grant": "market-right", "market-fair": "market-right",
    # office
    "sheriff": "shrieval", "escheator": "shrieval", "coroner": "shrieval",
    "bailiff": "shrieval", "collector": "shrieval",
    "keeper": "office", "constable": "office",
    # law
    "oyer-terminer": "commission-court", "assize": "commission-court",
    "eyre": "commission-court", "gaol-delivery": "commission-court",
    "keepers-of-peace": "commission-court",
    # military
    "safe-conduct": "military", "men-at-arms": "war-service",
    "admiral-fleet": "war-service", "array": "war-service",
    "garrison": "war-service", "muster": "war-service",
    # pilgrimage
    "jerusalem": "holy-place", "holy-land": "holy-place",
    "compostela": "holy-place",
    "military-orders": "crusade-order", "crusade": "crusade-order",
    "pilgrimage": "pilgrimage",
    # facets with a flat leaf set keep the leaf directly under the facet:
    # occupation/*, status/*, jewry/*, admin/*, finance/*, language/*,
    # university/* fall through to facet parent below.
}


# Scope notes for the branch nodes and the project-specific leaves that have no
# external concept -- hand-written, because Getty AAT is an art thesaurus that
# does not hold medieval English legal terms, and these have no Wikidata QID.
# The 88 anchored leaves keep their authority definition (docs/FINDINGS.md).
NODE_DEF = {
    # branches
    "violent-offence": "An offence of force against the person.",
    "homicide-grp": "The unlawful killing of a person.",
    "theft-grp": "The dishonest taking of property.",
    "robbery-grp": "Theft with force or the threat of it.",
    "fraud-offence": "An offence of deceit, forgery or conspiracy.",
    "public-order": "An offence against public order, or a stage of criminal process.",
    "grave-offence": "An offence against the crown or the realm.",
    "benefice-grp": "A church living and the right to present to it.",
    "eccl-property": "Church property, dues and their alienation.",
    "eccl-privilege": "A spiritual privilege or dispensation.",
    "landholding": "The holding of land and the estate held in it.",
    "feudal-incident": "A right falling to a lord: wardship, escheat, dower.",
    "customs-grp": "A duty on trade, or the purveyance of goods for the crown.",
    "commodity": "A traded good named as the subject of the act.",
    "market-right": "A grant of a market, fair or toll.",
    "shrieval": "A county office: sheriff, escheator, coroner, bailiff.",
    "commission-court": "A judicial commission or itinerant court.",
    "war-service": "Service in war: array, muster, garrison, fleet.",
    "holy-place": "A place of pilgrimage.",
    "crusade-order": "A crusade or a military religious order.",
    # project-specific leaves without an external concept
    "during-pleasure": "Held at the king's will, revocable at any time.",
    "protection-with-clause": "A royal protection carrying the clause volumus or nolumus.",
    "trent-jurisdiction": "A matter divided by the river Trent, north or south.",
    "payment-levy": "A payment made or a sum levied at the exchequer.",
    "latin-entry": "An entry enrolled in Latin rather than the calendar's English.",
    "keepers-of-peace": "Commissioners keeping the peace in a county, forerunners of the JP.",
    "overseas-absence": "Licence or protection for a person going beyond the seas.",
    "custom-subsidy": "A customs duty or parliamentary subsidy on merchandise.",
}


def _load_leaves() -> list[dict]:
    path = _AUTHORITY_CSV
    if not os.path.exists(path):
        return []
    return list(csv.DictReader(open(path, encoding="utf-8")))


def build(conn) -> dict:
    conn.executescript(SCHEMA)
    conn.execute("DELETE FROM taxonomy")
    conn.execute("DELETE FROM taxonomy_closure")

    nodes: dict[str, dict] = {}

    def add(tag_id, parent, facet, label, kind, qid=None, defn=None, n=0):
        nodes[tag_id] = dict(tag_id=tag_id, parent_id=parent, facet=facet,
                             label=label, kind=kind, wikidata_qid=qid,
                             definition=defn, n_entries=n)

    leaves = _load_leaves()
    facets = sorted({r["facet"] for r in leaves})

    # facet roots
    for f in facets:
        add(f, None, f, f.replace("-", " ").title(), "facet")
    # branch nodes
    for bid, (facet, parent, label) in BRANCHES.items():
        add(bid, parent or facet, facet, label, "branch")
    # leaves
    for r in leaves:
        tag, facet = r["tag"], r["facet"]
        if tag == facet:
            # the leaf IS its facet (pilgrimage, jewry, university): do not make
            # a self-parented duplicate; carry its anchor onto the facet node.
            fn = nodes[facet]
            fn["wikidata_qid"] = r["qid"] or fn["wikidata_qid"]
            fn["definition"] = r["wd_definition"] or fn["definition"]
            fn["n_entries"] = int(r["n_entries"] or 0)
            continue
        parent = LEAF_PARENT.get(tag, facet)
        if parent == tag:            # never self-parent
            parent = facet
        add(tag, parent, facet, tag.replace("-", " "), "leaf",
            r["qid"] or None, r["wd_definition"] or None,
            int(r["n_entries"] or 0))

    # depth by walking to root
    def depth(tid, seen=()):
        n = nodes[tid]
        p = n["parent_id"]
        if p is None or p not in nodes or tid in seen:
            return 0
        return 1 + depth(p, seen + (tid,))

    rows = []
    for tid, n in nodes.items():
        defn = n["definition"] or NODE_DEF.get(tid)
        rows.append((tid, n["parent_id"], n["facet"], n["label"], depth(tid),
                     n["wikidata_qid"], None, defn, n["n_entries"],
                     n["kind"]))
    conn.executemany(
        "INSERT INTO taxonomy (tag_id, parent_id, facet, label, depth,"
        " wikidata_qid, aat_id, definition, n_entries, kind)"
        " VALUES (?,?,?,?,?,?,?,?,?,?)", rows)

    # the closure, and taxonomy.depth with it, from the one builder
    clo = rebuild_closure(conn)
    return {"nodes": len(nodes), "facets": len(facets),
            "branches": len(BRANCHES), "leaves": len(leaves),
            "closure": clo["closure"], "orphans": clo["orphans"],
            "max_depth": clo["max_depth"]}


# ---------------------------------------------------------------------------
# ONE CLOSURE BUILDER, USED BY EVERY PASS THAT MOVES A NODE
#
# There were three. build() walked an in-memory dict, etl.foldheads walked
# parent_id out of the table after a rename, and etl.indexheads inserted a
# self-row per new head and nothing else. Three implementations of one
# concept is how /tag/ireland came to say "0 entries" over 2,727 of them:
# foldheads renamed the node and the closure still pointed at `treland`.
#
# taxonomy.depth is rebuilt here too, because a node's depth IS its distance
# to its root and a pass that changes parent_id without changing depth leaves
# the two disagreeing. Callers that change a parent call this and are done.
# ---------------------------------------------------------------------------

MAX_TAXONOMY_DEPTH = 12          # bounds a cycle; the real tree is 3 deep


def rebuild_closure(conn, commit: bool = True) -> dict:
    """Recompute ``taxonomy.depth`` and all of ``taxonomy_closure`` from
    ``taxonomy.parent_id``. Idempotent, and safe to call after any pass that
    inserts, renames, deletes or re-parents a node.

    ``commit=False`` for a caller that still has a check to run: committing
    here would put the rest of that caller's work beyond its own rollback."""
    parent = {r[0]: r[1] for r in
              conn.execute("SELECT tag_id, parent_id FROM taxonomy")}

    def line(node):
        """The node's ancestors, nearest first. Stops on a cycle."""
        seen, cur, out = {node}, parent.get(node), []
        while cur is not None and cur in parent and cur not in seen:
            seen.add(cur)
            out.append(cur)
            cur = parent.get(cur)
        return out[:MAX_TAXONOMY_DEPTH]

    rows, depths = [], []
    for node in parent:
        anc = line(node)
        rows.append((node, node, 0))
        for d, a in enumerate(anc, start=1):
            rows.append((a, node, d))
        depths.append((len(anc), node))

    conn.execute("DELETE FROM taxonomy_closure")
    conn.executemany("INSERT OR IGNORE INTO taxonomy_closure"
                     " (ancestor, descendant, depth) VALUES (?,?,?)", rows)
    conn.executemany("UPDATE taxonomy SET depth = ? WHERE tag_id = ?", depths)
    if commit:
        conn.commit()
    return {"nodes": len(parent), "closure": len(rows),
            "max_depth": max((d for d, _ in depths), default=0),
            "orphans": sorted(t for t, pa in parent.items()
                              if pa is not None and pa not in parent)}


def run(db_path: str) -> dict:
    conn = connect(db_path)
    try:
        return build(conn)
    finally:
        conn.close()


USAGE = """etl.taxonomy: rebuild the subject taxonomy and its closure.

    python3 -m etl.taxonomy <db>

THE DATABASE IS REQUIRED and there is deliberately no default. This pass
WRITES, and the default used to be data/rolls_current.db, which is a symlink
to the SERVED corpus. On 21 September somebody ran `python3 -m etl.taxonomy`
with no arguments to read its help; `--help` starts with "--" so it was
skipped as a path, the default was used, and the live site's taxonomy went
from 6,115 nodes to 131 with its closure from 6,304 rows to 320. /tag/murage
and /tag/ireland were 404 within the second. It printed a summary and exited 0.

Recovering from that: the 6,115 nodes are the printed-index heads, not a
curated artefact, so `python3 -m etl.indexheads --db <db> --apply` rebuilds
them.
"""


def main(argv):
    db = db_from_argv(argv, USAGE, default=None)
    if not db:
        print(USAGE)
        return 2
    n = run(db)
    print(f"{n['nodes']} taxonomy nodes: {n['facets']} facets, {n['branches']} "
          f"branches, {n['leaves']} leaves; max depth {n['max_depth']}; "
          f"{n['closure']} closure rows")
    if n["orphans"]:
        print("  ORPHANS (parent missing):", n["orphans"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
