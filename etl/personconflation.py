"""Which person records hold more than one person, and how we know.

62% of the attestations on this site sit in a person record whose span exceeds
sixty years. Those records are not people; they are names, and the page that
presents them as biographies is lying quietly. This module decides, for each
record, the STRONGEST thing that can honestly be said about it, and writes one
row for the page to read.

The rungs, best evidence first. A record takes the highest rung it reaches:

* **clerk**       a clerk wrote both men into one document and had to tell them
                  apart: "James de Watenhull the elder and James de Watenhull
                  the younger". The only signal that works BECAUSE father and
                  son were alive at once. 76 of the records it reaches have a
                  span under 70 years, so the span queue cannot see them.
* **self_parent** the record is formally recorded as its own father —
                  "Robert, son and heir of Robert de Bourstalle". A hard
                  contradiction, no dates needed, and it too fires on
                  contemporaries.
* **editors**     the printed General Index prints two or more substantive
                  descriptions under the headword. The edition's own judgement,
                  which is the strongest class of evidence the site has.
* **arithmetic**  nobody lived 106 years. States the contradiction and refuses
                  to guess where one man ends.

Nothing here splits a record. Detection is not attribution: only 6.7% of the
entries in a two-generation record carry a qualifier of their own, and about a
third fall in the window where both men were alive and no evidence can place
them. The page says "this name holds two men, and here is what we cannot tell".

    python3 -m etl.personconflation data/rolls_current.db
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict

from .db import connect, table_exists
from .textnorm import fold_name
from .cli import db_from_argv

SCHEMA = """
CREATE TABLE IF NOT EXISTS person_conflation (
  person_id INTEGER PRIMARY KEY,
  rung      TEXT    NOT NULL,
  footing   TEXT    NOT NULL,
  headline  TEXT    NOT NULL,
  detail    TEXT    NOT NULL,
  n_men     INTEGER,
  evidence  TEXT    NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_person_conflation_rung ON person_conflation(rung);

CREATE TABLE IF NOT EXISTS person_epithets (
  person_id INTEGER NOT NULL,
  epithet   TEXT    NOT NULL,
  n_refs    INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY (person_id, epithet)
);

CREATE TABLE IF NOT EXISTS person_lives (
  person_id  INTEGER NOT NULL,
  seq        INTEGER NOT NULL,
  date_from  TEXT,
  date_to    TEXT,
  y0         INTEGER,
  y1         INTEGER,
  n_entries  INTEGER NOT NULL DEFAULT 0,
  death_date TEXT,
  death_slug TEXT,
  widow      TEXT,
  band       TEXT NOT NULL DEFAULT '{}',
  PRIMARY KEY (person_id, seq)
);
CREATE INDEX IF NOT EXISTS idx_person_lives_death ON person_lives(death_date);

CREATE TABLE IF NOT EXISTS person_married_alias (
  person_id       INTEGER NOT NULL,
  alias_person_id INTEGER NOT NULL,
  n_husbands      INTEGER NOT NULL DEFAULT 1,
  why             TEXT    NOT NULL,
  PRIMARY KEY (person_id, alias_person_id)
);
"""

# "John Bovy the elder" — a forename, optionally a particle and a byname.
QUALIFIER_RE = re.compile(
    r"\b([A-Z][a-z]{2,12}"
    r"(?:\s+(?:de|le|la|del|atte|of)\s+[A-Z]?[a-z]{2,18}|\s+[A-Z][a-z]{2,18}){0,2})"
    r"\s*,?\s+the\s+(elder|younger)\b")

# Both qualifiers must sit inside one clause. Measured: at >400 characters the
# signal is junk — "Henry, the elder" and "Henry, the younger" 384,000
# characters apart in one paratext index page are two different Henrys.
NEAR = 150

# A description the editors wrote is only a distinguisher if it survives these.
# 28.5% of them do not: "son of" and "wife of" are truncated at the preposition
# with the object lost, and printing "Hugh le Despenser (? son of)" is worse
# than printing nothing.
_DANGLING = re.compile(r"\b(of|de|la|le|del|atte|in|to|the|and)$", re.I)
_JUNK = re.compile(r"^[^a-z]*$|^.{1,2}$|cont$", re.I)
_NOT_A_PERSON = {"manor", "manors", "county", "co", "the same", "ditto"}

# The printed indexes NEST: under the headword "Despenser, Hugh le" the editors
# also list his relatives. "his son" and "wife of Hugh le, the younger" describe
# a DIFFERENT man from the one the headword names, so they cannot label him.
# A patronym is the exception — "son of Ivo, of York" is exactly how the editors
# tell one John de Gray from another — so `son of <name>` is kept.
_SOMEONE_ELSE = re.compile(
    r"^(his|her|their|and)\b"
    r"|^(wife|widow|daughter|mother|sister|brother|heir|relict)\s+of\b", re.I)


def substantive(description: str, forenames: set[str]) -> str | None:
    """The editors' description, if it can stand alone as a distinguisher."""
    d = (description or "").strip().lower().rstrip(".,;:")
    if not d or _JUNK.search(d) or _DANGLING.search(d):
        return None
    if d in _NOT_A_PERSON or d in forenames:
        return None
    if _SOMEONE_ELSE.search(d):
        return None
    return d


# OCR wreckage in an index line: stray brackets and semicolons, a word repeated
# where the scanner doubled a column. "earl of surrey, earl of surrey, )".
_WRECK = re.compile(r"[;)(\[\]{}|]|\d")


def canon(epithet: str) -> str:
    """One spelling for one distinguisher, so counting them counts MEN.

    The indexes are OCR'd, so `earl of surrey`, `earl of surreyand warrewyk`
    and `earl of surrey, earl of surrey, )` are one epithet read three ways.
    Counting them raw told John de Warenna's page it held ten people; it holds
    two or three earls of Surrey.
    """
    d = re.sub(r"[^a-z\s]", " ", (epithet or "").lower())
    # "late earl of Surrey" is the earl of Surrey, written after his death.
    d = re.sub(r"^\s*(late|the late|sometime)\s+", "", d)
    words: list[str] = []
    for w in d.split():
        if not words or words[-1] != w:        # a stuttered word
            words.append(w)
    # A doubled column repeats the whole phrase, not a word: "earl of surrey,
    # earl of surrey, )". Keep the shortest unit the line is built from.
    for k in range(1, len(words) // 2 + 1):
        if len(words) % k == 0 and words == words[:k] * (len(words) // k):
            words = words[:k]
            break
    return " ".join(words).strip()


_ROLE = re.compile(
    r"^(earl|countess|duke|duchess|bishop|archbishop|abbot|abbess|prior|"
    r"prioress|dean|archdeacon|sheriff|constable|keeper|mayor|bailiff|"
    r"escheator|justice|chancellor|treasurer|parson|rector|vicar|coroner|"
    r"lord|lady)\b")


def place_authority(conn) -> dict[str, int]:
    """The gazetteer, folded: every spelling of a place that resolves."""
    out: dict[str, int] = {}
    for r in conn.execute("SELECT id, canonical_name FROM locations"
                          " WHERE canonical_name IS NOT NULL"):
        f = fold_name(r["canonical_name"])
        if f:
            out.setdefault(f, r["id"])
    if table_exists(conn, "location_variants"):
        for r in conn.execute("SELECT location_id, variant_name"
                              "  FROM location_variants"):
            f = fold_name(r["variant_name"] or "")
            if f:
                out.setdefault(f, r["location_id"])
    return out


def epithet_key(epithet: str, places: dict[str, int]) -> tuple:
    """What an epithet IS, rather than how the scanner read it.

    `earl of lincoln`, `earl of lincoin` and `earl of lincoln (` are one
    office read three ways, and no prefix rule catches that -- they diverge in
    the middle. Resolving the place half against the gazetteer does: all three
    key on (earl, Lincoln). This is the repo's standing rule applied to
    epithets, that a safe merge needs an authority and not string similarity.

    An unresolved place is NOT treated as a distinct place, because two
    unreadable places would then look like two offices.
    """
    c = canon(epithet)
    m = _ROLE.match(c)
    if not m:
        return ("literal", c)
    role = m.group(1)
    for tok in re.split(r"[^a-z]+", c[m.end():]):
        if len(tok) > 2 and tok not in ("the", "and", "of") and tok in places:
            return (role, places[tok])
    return (role, None)


def distinct_epithets(epithets: dict[str, int],
                      places: dict[str, int] | None = None) -> list[str]:
    """The distinguishers, deduplicated twice over: by the office they name
    once the place is resolved, and then by prefix for what is left."""
    places = places or {}
    groups: dict[tuple, dict[str, int]] = defaultdict(dict)
    for e, n in epithets.items():
        if _WRECK.search(e):
            continue
        c = canon(e)
        if len(c) > 3:
            g = groups[epithet_key(e, places)]
            g[c] = g.get(c, 0) + n
    # An unreadable place must not INVENT an office. Where a role has exactly
    # one place the gazetteer could read, anything else under that role folds
    # into it: "earl of wassand" beside "earl of Lincoln" is the scanner, not a
    # second earldom. Where a role has two readable places it stays split,
    # because then we genuinely cannot tell.
    by_role: dict[str, list[tuple]] = defaultdict(list)
    for k in groups:
        if k[0] != "literal":
            by_role[k[0]].append(k)
    for role, keys in by_role.items():
        resolved = [k for k in keys if k[1] is not None]
        if len(resolved) == 1 and (role, None) in groups:
            groups[resolved[0]].update(groups.pop((role, None)))

    # Longest reading per group: "earl of Surrey" is a label a reader can use,
    # bare "earl" is not.
    seen: dict[str, int] = {}
    for g in groups.values():
        label = max(g, key=len)
        seen[label] = sum(g.values())
    kept: list[str] = []
    for c in sorted(seen, key=len, reverse=True):
        if not any(k.startswith(c + " ") for k in kept):
            kept.append(c)
    return sorted(kept, key=lambda c: -seen[c])


def _person_folds(conn) -> dict[str, list[int]]:
    """Name fold -> the person records that answer to it."""
    out: dict[str, list[int]] = defaultdict(list)
    for r in conn.execute("SELECT id, canonical_name FROM persons"
                          " WHERE canonical_name IS NOT NULL"):
        f = fold_name(r["canonical_name"])
        if f:
            out[f].append(r["id"])
    return out


def clerk_distinguished(conn) -> dict[int, list[int]]:
    """Records whose two generations one clerk separated in one document.

    Three guards, each measured. The envelope must carry more than a bare
    forename (a lone "Henry" is not a name — the same failure the name-folding
    work found); the two qualifiers must fall within NEAR characters of each
    other; and the entry must not be paratext or damaged.
    """
    from .forenames import ALL_FORENAMES_LC
    bad = {r["entry_id"] for r in conn.execute(
        "SELECT entry_id FROM entry_text_class WHERE text_class <> 'record'")} \
        if table_exists(conn, "entry_text_class") else set()

    hits: dict[str, set[int]] = defaultdict(set)
    for r in conn.execute(
            "SELECT id, entry_text FROM entries"
            " WHERE entry_text LIKE '% the elder%'"
            "    OR entry_text LIKE '% the younger%'"):
        if r["id"] in bad:
            continue
        found: dict[str, list[tuple[str, int]]] = defaultdict(list)
        for m in QUALIFIER_RE.finditer(r["entry_text"] or ""):
            name = m.group(1)
            parts = name.strip().split()
            if len(parts) == 1 and parts[0].lower() in ALL_FORENAMES_LC:
                continue                      # a bare forename is not a name
            env = fold_name(name)
            if len(env) >= 5:
                found[env].append((m.group(2).lower(), m.start()))
        for env, qs in found.items():
            if len({q for q, _ in qs}) != 2:
                continue
            e = min(p for q, p in qs if q == "elder")
            y = min(p for q, p in qs if q == "younger")
            if abs(e - y) <= NEAR:
                hits[env].add(r["id"])

    folds = _person_folds(conn)
    return {pid: sorted(eids) for env, eids in hits.items()
            for pid in folds.get(env, ())}


def own_father(conn) -> dict[int, int]:
    """Records recorded as their own father. 3,309 of them, 87% verifiable in
    the backing text: "Roger son and heir of Roger de Puttenham"."""
    if not table_exists(conn, "person_relationships"):
        return {}
    return {r["person_id"]: r["n"] for r in conn.execute(
        "SELECT person_id, count(*) AS n FROM person_relationships"
        " WHERE role IN ('parent','son') AND person_id = related_person_id"
        " GROUP BY person_id")}


def editor_epithets(conn) -> dict[int, dict[str, int]]:
    """The distinguishers the volume editors printed, per person record."""
    if not table_exists(conn, "printed_index"):
        return {}
    from .forenames import ALL_FORENAMES_LC
    by_fold: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for r in conn.execute(
            "SELECT name_fold, description FROM printed_index"
            " WHERE entry_type='person' AND confidence='high'"
            "   AND name_fold IS NOT NULL AND name_fold <> ''"
            "   AND description IS NOT NULL AND trim(description) <> ''"):
        d = substantive(r["description"], ALL_FORENAMES_LC)
        if d:
            by_fold[r["name_fold"]][d] += 1

    variants: dict[int, set[str]] = defaultdict(set)
    if table_exists(conn, "person_variants"):
        for r in conn.execute("SELECT person_id, variant_name FROM person_variants"):
            variants[r["person_id"]].add(fold_name(r["variant_name"] or ""))

    out: dict[int, dict[str, int]] = {}
    for r in conn.execute("SELECT id, canonical_name FROM persons"
                          " WHERE canonical_name IS NOT NULL"):
        got: dict[str, int] = defaultdict(int)
        for f in {fold_name(r["canonical_name"])} | variants.get(r["id"], set()):
            for d, n in by_fold.get(f, {}).items():
                got[d] += n
        if got:
            out[r["id"]] = dict(got)
    return out


def spans(conn) -> dict[int, tuple[int, int, int]]:
    """person -> (first year, last year, entries), measured off the ENTRIES.

    Not off `persons.date_min`/`date_max`: those are derived by a different
    join and they disagree. Robert de Burghcher's row reads 1320-1354, and his
    entries run 1320-1436 -- a 34-year record on one reading and a 116-year
    one on the other. Trusting the row silently dropped 88 records that the
    old split queue had rightly flagged.

    Inferred dates, all of them: no entry in this corpus is dated 'exact'.
    """
    out: dict[int, tuple[int, int, int]] = {}
    for r in conn.execute(
            "SELECT ep.person_id AS pid, min(e.year) AS lo, max(e.year) AS hi,"
            "       count(DISTINCT e.id) AS n"
            "  FROM entry_persons ep JOIN entries e ON e.id = ep.entry_id"
            " WHERE e.year IS NOT NULL GROUP BY ep.person_id"):
        out[r["pid"]] = (r["lo"], r["hi"], r["n"])
    return out


def lives(conn) -> list[tuple]:
    """The bands `life_events.lifetimes()` can cut, materialised.

    Only records the rolls actually bury can be cut, so the pass is gated on a
    stated death: 13,236 records rather than 285,423, and 3.6 minutes rather
    than a day. The band is stored whole, because it carries the widow, the
    spouses and the offices the page prints beside each life, and mirroring a
    nested structure into columns buys nothing here.
    """
    from .life_events import lifetimes
    ids = [r["person_id"] for r in conn.execute(
        "SELECT DISTINCT person_id FROM person_relationships"
        " WHERE event_type='death' AND person_id IS NOT NULL")] \
        if table_exists(conn, "person_relationships") else []
    out: list[tuple] = []
    for pid in ids:
        try:
            lt = lifetimes(conn, pid)
        except Exception:                     # one bad record must not stop a build
            continue
        if not lt.get("cuts"):
            continue                          # one life is no register at all
        for i, b in enumerate(lt["bands"]):
            out.append((pid, i, b.get("date_from"), b.get("date_to"),
                        int(b["y0"]) if b.get("y0") else None,
                        int(b["y1"]) if b.get("y1") else None,
                        b.get("n") or 0, b.get("death"), b.get("death_slug"),
                        b.get("widow"), json.dumps(b, default=str)))
    return out


def married_aliases(conn) -> list[tuple]:
    """One woman, filed twice, because she married twice.

    Everything else in this module is about records holding too MANY people.
    Women have the opposite problem, and it is caused by the same surname key:
    a woman takes her husband's name, so Isabella de Beaumont becomes Isabella
    de Vescy and the site files her under `belmnt` and again under `ves` —
    two records, 201 and 274 entries, both 1280-1371, one woman.

    Men are over-merged; women are over-split.

    The link is a shared husband, never a name: two wife-records with the same
    forename, a husband resolved to the SAME person record, and lifetimes that
    overlap. Measured: 163 pairs, and the large ones are right — Margaret de
    Badelesmere is Margaret de Umframvill, Isabella de Hastinges is Isabella de
    Monte Hermerii, Alice de Bello Campo is Alice la Zouche.

    The one guard that matters is the one name folding already taught us: a
    record whose whole name is a forename ("Elizabeth", "Joan") is a parse
    failure, and it pairs with everything.
    """
    if not table_exists(conn, "person_relationships"):
        return []
    from .forenames import ALL_FORENAMES_LC
    info = {r["id"]: r for r in conn.execute(
        "SELECT id, canonical_name, forename, surname, surname_key, n_entries,"
        " date_min, date_max FROM persons")}

    def is_only_a_forename(r) -> bool:
        n = (r["canonical_name"] or "").strip()
        return not (r["surname"] or "").strip() or n.lower() in ALL_FORENAMES_LC

    husbands: dict[int, set[int]] = defaultdict(set)
    for r in conn.execute(
            "SELECT person_id, related_person_id FROM person_relationships"
            " WHERE role='wife' AND person_id IS NOT NULL"
            "   AND related_person_id IS NOT NULL"):
        husbands[r["person_id"]].add(r["related_person_id"])

    shared: dict[tuple[str, int], set[int]] = defaultdict(set)
    for pid, hs in husbands.items():
        r = info.get(pid)
        if not r or is_only_a_forename(r):
            continue
        f = (r["forename"] or "").lower()
        if f:
            for h in hs:
                shared[(f, h)].add(pid)

    def years(r):
        try:
            return int(r["date_min"][:4]), int(r["date_max"][:4])
        except (TypeError, ValueError):
            return None

    found: dict[tuple[int, int], int] = defaultdict(int)
    for pids in shared.values():
        ordered = sorted(pids)
        for i, a in enumerate(ordered):
            for b in ordered[i + 1:]:
                if info[a]["surname_key"] == info[b]["surname_key"]:
                    continue                  # same key: not a married alias
                ya, yb = years(info[a]), years(info[b])
                if not ya or not yb or ya[0] > yb[1] or yb[0] > ya[1]:
                    continue                  # she cannot be both if they miss
                found[(a, b)] += 1

    # Two causes, one shape. `Eleanor de Percy` / `Eleanor de Perey` is one
    # surname the scanner read twice; `Margaret de Badelesmere` / `Margaret de
    # Umframvill` is a woman who married twice. The page should say which.
    from difflib import SequenceMatcher
    rows: list[tuple] = []
    for (a, b), n in found.items():
        sa = (info[a]["surname"] or "").lower()
        sb = (info[b]["surname"] or "").lower()
        if SequenceMatcher(None, sa, sb).ratio() >= 0.75:
            why = "One surname, read two ways: the same woman, filed twice."
        else:
            why = (f"Named as the wife of the same "
                   f"{'man' if n == 1 else f'{n} men'}, with overlapping "
                   f"years: she took a second husband's name.")
        rows.append((a, b, n, why))
        rows.append((b, a, n, why))
    return rows


def verdicts(conn, min_span: int = 60) -> list[tuple]:
    """One row per doubted record: the highest rung it reaches, in words."""
    clerk, father = clerk_distinguished(conn), own_father(conn)
    epi, sp = editor_epithets(conn), spans(conn)
    places = place_authority(conn)
    rows: list[tuple] = []
    for pid in set(clerk) | set(father) | set(epi) | set(sp):
        lo, hi, n = sp.get(pid, (None, None, 0))
        span = (hi - lo) if lo and hi else 0
        if pid in clerk:
            eids = clerk[pid]
            rows.append((pid, "clerk", "evidence",
                         "Two men of this name, told apart by the clerk.",
                         "A clerk writing both into one document had to "
                         "distinguish them, and called one the elder and one "
                         "the younger.", 2,
                         json.dumps({"entries": eids[:20], "n": len(eids)})))
        elif pid in father:
            rows.append((pid, "self_parent", "evidence",
                         "This record is its own father.",
                         "The rolls name a man of this name as the son of a "
                         "man of this name, so the record holds at least two "
                         "generations.", 2,
                         json.dumps({"links": father[pid]})))
        elif n >= 20 and len(distinct_epithets(epi.get(pid, {}), places)) >= 2:
            got = distinct_epithets(epi[pid], places)
            # No count. The indexes are OCR'd, and `earl of surrey`, `earl of
            # surreyand warrewyk` and `earl of wassand` are one earl read three
            # ways -- a divergence no prefix rule catches and no string
            # similarity can safely decide (see the name-folding spec). The
            # editors' words are worth printing; a number over them is not.
            rows.append((pid, "editors", "evidence",
                         "The volume editors distinguish more than one person "
                         "under this name.",
                         "These are the editors' own words from the printed "
                         "General Index, spelling and all.", None,
                         json.dumps({"epithets": got[:6]})))
        elif span > min_span:
            # "Nobody lived 61 years" is false, and a page that says it has
            # lost the reader. Above eighty the arithmetic is decisive; between
            # sixty and eighty it is strong and must be worded as strong.
            # "Person", not "man": these records hold women too, and the woman
            # filed twice under two married surnames is a different failure
            # the same key causes.
            if span > 80:
                detail = (f"Nobody lived {span} years, so this record holds "
                          "more than one person. The rolls state no death "
                          "here, so we cannot say where one ends.")
            else:
                detail = (f"{span} years is longer than almost any medieval "
                          "life, so this record probably holds more than one "
                          "person. The rolls state no death here, so we "
                          "cannot say where one ends.")
            rows.append((pid, "arithmetic", "evidence",
                         f"{span} years under one name.", detail, None,
                         json.dumps({"span": span, "from": lo, "to": hi})))
    return rows


def run(db_path: str, min_span: int = 60) -> dict:
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        rows = verdicts(conn, min_span)
        conn.execute("DELETE FROM person_conflation")
        conn.executemany(
            "INSERT INTO person_conflation (person_id, rung, footing, headline,"
            " detail, n_men, evidence) VALUES (?,?,?,?,?,?,?)", rows)

        epi = editor_epithets(conn)
        conn.execute("DELETE FROM person_epithets")
        conn.executemany(
            "INSERT INTO person_epithets (person_id, epithet, n_refs)"
            " VALUES (?,?,?)",
            [(pid, e, n) for pid, d in epi.items() for e, n in d.items()])

        alias_rows = married_aliases(conn)
        conn.execute("DELETE FROM person_married_alias")
        conn.executemany(
            "INSERT INTO person_married_alias (person_id, alias_person_id,"
            " n_husbands, why) VALUES (?,?,?,?)", alias_rows)

        band_rows = lives(conn)
        conn.execute("DELETE FROM person_lives")
        conn.executemany(
            "INSERT INTO person_lives (person_id, seq, date_from, date_to,"
            " y0, y1, n_entries, death_date, death_slug, widow, band)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)", band_rows)
        conn.commit()
        by_rung: dict[str, int] = defaultdict(int)
        for r in rows:
            by_rung[r[1]] += 1
        return {"records": len(rows), "by_rung": dict(by_rung),
                "epithets": sum(len(d) for d in epi.values()),
                "lives": len(band_rows),
                "with_lives": len({r[0] for r in band_rows}),
                "aliases": len(alias_rows) // 2}
    finally:
        conn.close()


def relives(db_path: str) -> dict:
    """Re-materialise person_lives and nothing else.

    The band counts are computed in life_events.lifetimes(), so a fix there
    is invisible until this table is rewritten -- /person/hugh-le-despenser
    went on saying "the bands hold 3,187 of 2,325 entries" with the corrected
    query already in the tree. The full pass rebuilds four tables and takes
    the better part of an hour; this is the 3.6 minutes that actually moved.
    """
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        band_rows = lives(conn)
        before = conn.execute("SELECT count(*) FROM person_lives").fetchone()[0]
        conn.execute("DELETE FROM person_lives")
        conn.executemany(
            "INSERT INTO person_lives (person_id, seq, date_from, date_to,"
            " y0, y1, n_entries, death_date, death_slug, widow, band)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)", band_rows)
        conn.commit()
        return {"before": before, "after": len(band_rows),
                "records": len({r[0] for r in band_rows})}
    finally:
        conn.close()


def main(argv: list[str]) -> int:
    db = db_from_argv(argv, "", default="data/rolls_current.db")
    if "--lives-only" in argv:
        n = relives(db)
        print(f"person_lives {n['before']:,} -> {n['after']:,} bands over"
              f" {n['records']:,} records")
        return 0
    n = run(db)
    print(f"{n['records']:,} records carry doubt; {n['epithets']:,} epithets; "
          f"{n['lives']:,} lives across {n['with_lives']:,} records")
    print(f"{n['aliases']:,} women filed twice under a married surname")
    for rung in ("clerk", "self_parent", "editors", "arithmetic"):
        if rung in n["by_rung"]:
            print(f"  {rung:12s} {n['by_rung'][rung]:7,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
