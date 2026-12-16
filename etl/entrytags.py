"""What each ACT is about, tagged against the SKOS taxonomy, per act.

A reader asks for every act of theft; a scholar rolls "highway robbery" up to
"theft" and then "offence". That needs two things this layer supplies: a tag
that is a NODE in the taxonomy tree (so it rolls up through taxonomy_closure),
and a tag placed on the ACT rather than the entry (so a two-act entry cannot
answer for its other half).

Every tag comes from something already disambiguated -- never a bare keyword,
which is how the old entry_themes tagged 42,419 entries 'war' off the status
word 'knight':

  * a bound FACT -- an act whose person holds the office of sheriff is about the
    shrievalty; a person of capacity 'knight' makes it a knighthood act. The
    fact resolved the person and the role already.
  * the ACT TYPE -- a segmenter's classification, carried as the 'form' facet.
  * a distinctive PHRASE -- "advowson", "mortmain", "oyer and terminer": words
    with one meaning in these rolls, matched whole and anchored to the act.

The context-sensitive residue (was this 'castle' war or tenure?) waits for the
constrained-inference layer. This table is built so it only INSERTs.

    python3 -m etl.entrytags data/rolls_current.db
"""
from __future__ import annotations

import re
import sys
from collections import defaultdict

from .db import connect
from .cli import db_from_argv

SCHEMA = """
CREATE TABLE IF NOT EXISTS entry_tag (
  item_id  INTEGER NOT NULL,
  entry_id INTEGER NOT NULL,
  facet    TEXT NOT NULL,
  tag_id   TEXT NOT NULL,                 -- a taxonomy node, or an act-type form
  basis    TEXT NOT NULL DEFAULT 'phrase', -- fact|form|phrase|index|skeleton
  source   TEXT NOT NULL DEFAULT 'text-inferred',  -- index-stated | text-inferred
  -- HOW THE TAG GOT HERE, in one of five words etl.tagconfidence writes:
  -- stated | sole-on-page | superseded | page-only | textual. It belongs in
  -- the table's own schema and not only in the pass that fills it: it used
  -- to be added by an ALTER at the END of the chain, so etl.foldheads, which
  -- runs BEFORE that and carries the column through a merge, died with
  -- "table entry_tag has no column named confidence" on any corpus that had
  -- not already been through tagconfidence once. The served corpus had, so
  -- nothing caught it until a rebuild.
  confidence TEXT,
  PRIMARY KEY (item_id, tag_id)
);
CREATE INDEX IF NOT EXISTS idx_entry_tag_search ON entry_tag(tag_id, entry_id);
CREATE INDEX IF NOT EXISTS idx_entry_tag_facet  ON entry_tag(facet, tag_id);
CREATE INDEX IF NOT EXISTS idx_entry_tag_entry  ON entry_tag(entry_id);
"""

# ---------------------------------------------------------------------------
# Distinctive phrases -> taxonomy leaf. Each is a word or fixed phrase with one
# meaning in the rolls; the ambiguous ones (castle, knight-as-war) are left out
# on purpose and handled from facts or deferred. tag_id must exist in taxonomy.
# ---------------------------------------------------------------------------
_PHRASE = {
    # offence
    "murder": r"\bmurder(?:ed|er)?\b",
    "robbery": r"\brobber(?:y|ies)\b|\brobbed\b",
    "highway-robbery": r"\brobbed[^.]{0,30}\bhighway\b|\bhighway\b[^.]{0,20}robb",
    "burglary": r"\bburglar(?:y|ies|iously)?\b",
    "larceny-theft": r"\blarcen|\btheft\b|\bstole\b|\bstolen\b",
    "arson": r"\barson\b|\bfeloniously burn",
    "treason": r"\btreason\b|\btraitor",
    "outlawry": r"\boutlaw(?:ed|ry|s)?\b",
    "extortion": r"\bextortion",
    "forgery": r"\bforg(?:ery|ed)\b",
    "counterfeiting": r"\bcounterfeit",
    "conspiracy": r"\bconspir(?:acy|ators?|ed)\b",
    "rape-ravishment": r"\bravish|\brape\b",
    "receiving-felons": r"\breceiv[^.]{0,20}felon",
    "prison-escape": r"\bbroke[^.]{0,12}(?:prison|gaol)\b|\bescap[^.]{0,10}(?:prison|gaol)",
    "approver": r"\bapprover",
    "felony": r"\bfelon(?:y|ies|ious)\b",
    # ecclesiastical
    "advowson": r"\badvowson",
    "prebend": r"\bprebend",
    "vicarage": r"\bvicarage\b",
    "chantry": r"\bchantr(?:y|ies)\b",
    "mortmain": r"\bmortmain\b",
    "appropriation": r"\bappropriat",
    "tithe": r"\btithe",
    "alien-priory": r"\balien priory|alien religious",
    "indulgence": r"\bindulgence\b|relaxation of[^.]{0,20}penance",
    "election-conge": r"licence to elect\b|cong[eé] d",
    # tenure
    "escheat": r"\bescheat",
    "seisin": r"\bseisin\b",
    "dower": r"\bdower\b",
    "in-fee": r"\bin fee\b|fee simple|fee tail|fee farm",
    "ad-quod-damnum": r"ad quod damnum",
    # trade
    "wool": r"\bwool\b|\bwools\b|\bwoollen\b",
    "wine": r"\btuns? of wine\b|\bwine\b[^.]{0,15}\b(?:gauge|prise|custom|import)|\bgauger of wine",
    "staple": r"\bstaple\b",
    "toll-grant": r"\btoll\b|\bpontage\b|\bmurage\b|\bpavage\b",
    "market-fair": r"\bweekly market\b|\bfree market\b|\bmarket and fair\b|yearly fair\b|\bfair\b[^.]{0,20}\b(?:days?|held)\b",
    "prise-purveyance": r"\bpurvey|\bprise\b",
    "custom-subsidy": r"customs? and subsidies|custom(?:s)? (?:of|on)\b|\bsubsidy of\b|new custom\b|petty custom",
    # law
    "oyer-terminer": r"oyer and terminer",
    "assize": r"\bassize",
    "eyre": r"\beyre\b",
    "gaol-delivery": r"gaol delivery|delivery of[^.]{0,12}gaol",
    "keepers-of-peace": r"keepers? of the peace",
    # military / travel
    "safe-conduct": r"safe[- ]conduct",
    "men-at-arms": r"men[- ]at[- ]arms|man[- ]at[- ]arms",
    "admiral-fleet": r"\badmiral\b|\bfleet\b",
    "array": r"commission of array|\barray\b",
    "garrison": r"\bgarrison",
    "muster": r"\bmuster",
    # pilgrimage
    "pilgrimage": r"\bpilgrimage\b",
    "jerusalem": r"\bJerusalem\b",
    "holy-land": r"\bHoly Land\b",
    "compostela": r"\bCompostella?\b|\bSantiago\b|\bSt\.? James of\b",
    "crusade": r"\bcrusade\b",
    "military-orders": r"\bTemplars?\b|\bHospitaller|St\.? John of Jerusalem",
    # jewry
    "jews": r"\bJews?\b|\bJewry\b",
    "chirograph": r"\bchirograph",
    "usury": r"\busur(?:y|ious)\b",
    "jewish-convert": r"convert[^.]{0,15}Jew|converted Jew",
    # admin
    "protection-with-clause": r"protection with clause",
    "during-pleasure": r"during (?:the king'?s? )?pleasure",
    "ad-quod-damnum2": None,
}
_PHRASE_RE = {tag: re.compile(pat, re.I) for tag, pat in _PHRASE.items() if pat}

# fact predicate / qualifier -> taxonomy leaf (precise, from resolved facts)
_PRED_TAG = {
    "lands-in-ward": "wardship-minority", "owes": "payment-levy",
    "goes-abroad": "overseas-absence", "attorney-for": "letters-of-attorney",
    "holds-title": None,
}
# a capacity/status/office qualifier substring -> taxonomy leaf
_CAP_TAG = {
    "knight": "knight", "citizen": "citizen", "yeoman": "yeoman",
    "burgess": "burgess", "esquire": "esquire", "mercer": "mercer",
    "draper": "draper", "baker": "baker", "vintner": "vintner",
    "goldsmith": "goldsmith", "fishmonger": "fishmonger", "skinner": "skinner",
    "tailor": "tailor", "sheriff": "sheriff", "escheator": "escheator",
    "coroner": "coroner", "bailiff": "bailiff", "collector": "collector",
    "constable": "constable", "keeper": "keeper",
}


def build(conn) -> dict:
    conn.execute("DROP TABLE IF EXISTS entry_tag")   # schema grows; rebuild clean
    conn.executescript(SCHEMA)
    facet_of = {r["tag_id"]: r["facet"] for r in conn.execute(
        "SELECT tag_id, facet FROM taxonomy")} if _has(conn, "taxonomy") else {}

    dead = {r["item_id"] for r in conn.execute("SELECT item_id FROM act_quarantine")} \
        if _has(conn, "act_quarantine") else set()
    seen: set[tuple] = set()
    rows: list[tuple] = []

    def add(item_id, entry_id, tag_id, basis, source="text-inferred"):
        # Every row says where it came from. Nothing this module writes was
        # stated by a volume editor -- form, phrase and fact are all machine
        # readings of the text -- so they are all proposals.
        facet = facet_of.get(tag_id, "form")
        key = (item_id, tag_id)
        if item_id not in dead and key not in seen and (tag_id in facet_of or basis == "form"):
            seen.add(key)
            rows.append((item_id, entry_id, facet, tag_id, basis, source))

    # 1. act type -> the 'form' facet (kept as a separate axis)
    for r in conn.execute("SELECT id, entry_id, item_type FROM entry_items"):
        if r["id"] not in dead and r["item_type"] not in ("other", "order", "note"):
            add(r["id"], r["entry_id"], r["item_type"].replace("_", "-"), "form")
        # phrases are matched below on item_text

    # 2. distinctive phrases, anchored to the act
    for r in conn.execute("SELECT id, entry_id, item_text FROM entry_items"):
        if r["id"] in dead:
            continue
        text = r["item_text"] or ""
        for tag, rx in _PHRASE_RE.items():
            if rx.search(text):
                add(r["id"], r["entry_id"], tag, "phrase")

    # 3. bound facts -> their act
    if _has(conn, "entry_fact"):
        for r in conn.execute(
                "SELECT item_id, entry_id, predicate, qualifier FROM entry_fact"
                " WHERE item_id IS NOT NULL"):
            t = _PRED_TAG.get(r["predicate"])
            if t:
                add(r["item_id"], r["entry_id"], t, "fact")
            if r["predicate"] in ("capacity", "styled"):
                q = (r["qualifier"] or "").lower()
                for word, tag in _CAP_TAG.items():
                    if word in q:
                        add(r["item_id"], r["entry_id"], tag, "fact")
                        break

    for i in range(0, len(rows), 100_000):
        conn.executemany(
            "INSERT OR IGNORE INTO entry_tag"
            " (item_id, entry_id, facet, tag_id, basis, source)"
            " VALUES (?,?,?,?,?,?)", rows[i:i + 100_000])
        conn.commit()
    return {"tags": conn.execute("SELECT count(*) FROM entry_tag").fetchone()[0],
            "acts_tagged": conn.execute(
                "SELECT count(DISTINCT item_id) FROM entry_tag").fetchone()[0],
            "by_facet": dict(conn.execute(
                "SELECT facet, count(*) FROM entry_tag GROUP BY 1 ORDER BY 2 DESC").fetchall())}


def _has(conn, table: str) -> bool:
    return bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table,)).fetchone())


def run(db_path: str) -> dict:
    conn = connect(db_path)
    try:
        return build(conn)
    finally:
        conn.close()


def main(argv: list[str]) -> int:
    db = db_from_argv(argv, "", default="data/rolls_current.db")
    n = run(db)
    print(f"{n['tags']:,} tags over {n['acts_tagged']:,} acts")
    for facet, c in n["by_facet"].items():
        print(f"   {facet:15s} {c:8,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
