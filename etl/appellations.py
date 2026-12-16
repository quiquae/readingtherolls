"""What each entry CALLS a person, so a reader can sort one name into its people.

A record holding several men cannot be safely partitioned. Measured three ways:
88% of records hold fewer than twenty entries, so there is nothing to cut; the
two Despensers died four weeks apart, so no date cut separates them; and the
printed index's descriptions are a CAREER, not a crowd -- one man is knight,
then sheriff, then of Codnor. Splitting on descriptions is the failure the
owner named: five pages for one man.

So nothing here partitions anything. An APPELLATION is what one document says
about one person -- "the elder", "earl of Winchester", "parson of Wath" -- and
it is a property of the (entry, person) LINK. The page then offers them as a
filter, and a name sorts itself into its people without any of them being
invented.

Why this works where cutting failed:

* a four-entry record where two entries say "the elder" and two say "the
  younger" is legible at once. Measured: 15,988 records of 2-4 entries carry an
  appellation, 6,725 of them attest both generations.
* one man who remarries, or holds three offices, has appellations that CO-OCCUR
  rather than compete. A partition would have to choose; this does not.
* an entry that says nothing extra is shown under every appellation, marked as
  not choosing, which is what "accessible from both" means.

THE PRECISION RULE. An appellation attaches to the person whose NAME it
follows, matched by name fold. Never to every person the entry names. An entry
reading "John Bovy the elder ... Hugh le Despenser" must not call Hugh the
elder, and without this rule the layer is worse than nothing.

    python3 -m etl.appellations data/rolls_current.db
"""
from __future__ import annotations

import re
import sys
from collections import defaultdict

from .db import connect, table_exists
from .mentions import by_entry, whose
from .textnorm import fold_name
from .cli import db_from_argv

SCHEMA = """
CREATE TABLE IF NOT EXISTS entry_appellation (
  entry_id    INTEGER NOT NULL,
  person_id   INTEGER NOT NULL,
  appellation TEXT    NOT NULL,
  kind        TEXT    NOT NULL,
  basis       TEXT    NOT NULL,
  PRIMARY KEY (entry_id, person_id, appellation)
);
CREATE INDEX IF NOT EXISTS idx_entry_appellation_person
  ON entry_appellation(person_id, appellation);
"""

# A name, then what the clerk added to tell this man from another of the name.
_NAME = (r"([A-Z][a-z]{2,12}"
         r"(?:\s+(?:de|le|la|del|atte|of)\s+[A-Z]?[a-z]{2,18}"
         r"|\s+[A-Z][a-z]{2,18}){0,2})")
_PLACE = r"[A-Z][A-Za-z']{2,20}(?:\s+[A-Z][A-Za-z']{2,20}){0,2}"

# Ordered: the first alternative that matches wins, so "earl of Winchester"
# is never read as the bare status "earl".
APPELLATIONS: tuple[tuple[str, str], ...] = (
    ("generation", r"the elder|the younger|senior|junior"),
    ("office", rf"(?:earl|countess|duke|duchess|bishop|archbishop|abbot|abbess|"
               rf"prior|prioress|dean|archdeacon|sheriff|escheator|constable|"
               rf"keeper|mayor|bailiff|justice|chancellor|treasurer|coroner|"
               rf"lord|lady)\s+of\s+{_PLACE}"),
    ("benefice", rf"(?:parson|rector|vicar)\s+of\s+{_PLACE}"),
    ("status", r"knight|knt|clerk|esquire|chaplain|merchant|burgess|citizen"),
)
_RE = re.compile(
    _NAME + r"\s*,?\s+(?:the\s+)?(" +
    "|".join(pat for _k, pat in APPELLATIONS) + r")\b")
_KIND = [(k, re.compile(rf"^(?:the\s+)?(?:{p})$", re.I)) for k, p in APPELLATIONS]


_ANY = [(k, re.compile(p, re.I)) for k, p in APPELLATIONS]


def kind_of(appellation: str) -> str:
    """Which facet an appellation belongs to. Office before status, so
    "earl of Winchester" is an office and not the bare rank "earl".

    An index description can be compound -- "the elder, earl of Winchester" --
    so a whole-string match is tried first and a contained one after, rather
    than letting anything unmatched fall through to "status".
    """
    a = appellation.strip()
    for kind, rx in _KIND:
        if rx.match(a):
            return kind
    for kind, rx in _ANY:
        if rx.search(a):
            return kind
    return "status"


def normalise_office(appellation: str, places: dict[str, int],
                     names: dict[int, str]) -> str:
    """One office, however the scanner read its place.

    "lord of Glamorgan", "of Glaumorgan", "of Glomorgan" and "of Glammorgan"
    are one lordship, and no string rule joins them -- they diverge in the
    middle. Resolving the place through the gazetteer does, which is the same
    authority-over-similarity rule the epithet layer uses; this calls that code
    rather than restating it.
    """
    m = re.match(r"^([a-z]+)\s+of\s+(.+)$", appellation)
    if not m:
        return appellation
    for tok in re.split(r"[^a-z]+", m.group(2)):
        if len(tok) > 2 and tok in places:
            canonical = names.get(places[tok])
            if canonical:
                return f"{m.group(1)} of {canonical.lower()}"
    return appellation


def normalise(appellation: str) -> str:
    """One spelling per appellation, so counting them counts documents."""
    a = re.sub(r"\s+", " ", (appellation or "").strip().lower())
    a = re.sub(r"^the\s+(?=elder|younger)", "the ", a)
    return {"knt": "knight", "senior": "the elder",
            "junior": "the younger"}.get(a, a)


def _gazetteer(conn):
    """The place authority, and the canonical name behind each id."""
    from .personconflation import place_authority
    names = {r["id"]: r["canonical_name"] for r in conn.execute(
        "SELECT id, canonical_name FROM locations"
        " WHERE canonical_name IS NOT NULL")}
    return place_authority(conn), names


def from_text(conn, places=None, names=None) -> list[tuple]:
    """Appellations an entry states in its own words, matched to the person by
    name. The strongest evidence there is: the clerk had both men in front of
    him and had to tell them apart."""
    people = by_entry(conn)

    out: list[tuple] = []
    for r in conn.execute("SELECT id, entry_text FROM entries"
                          " WHERE entry_text IS NOT NULL"):
        here = people.get(r["id"])
        if not here:
            continue
        for m in _RE.finditer(r["entry_text"]):
            # THE PRECISION RULE: the appellation belongs to the name in front
            # of it, and to nobody else in the entry.
            pid = whose(m.group(1), here)
            if pid is None:
                continue
            a = normalise(m.group(2))
            if a and places is not None:
                a = normalise_office(a, places, names)
            if a:
                out.append((r["id"], pid, a, kind_of(a), "text"))
    return out


def from_index(conn, known, places=None, names=None) -> list[tuple]:
    """Where an entry says nothing extra, the editors may still have placed it.

    Every one of the 590,671 person index rows carries page references, and the
    editors wrote a description beside them. For an entry printed on a cited
    page whose text carries the surname, that description is what the edition
    calls the man there. Gated on the same surname fragment the rest of the
    page-reference linking uses, because a busy page holds about seven acts.
    """
    if not table_exists(conn, "printed_index"):
        return []
    from .aalt.index_ingest import _frag, _volume_pages
    from .personconflation import substantive
    from .forenames import ALL_FORENAMES_LC

    vol_pages = _volume_pages(conn)
    by_fold: dict[str, int] = {}
    for r in conn.execute("SELECT id, canonical_name FROM persons"
                          " WHERE canonical_name IS NOT NULL"):
        f = fold_name(r["canonical_name"])
        if f:
            by_fold.setdefault(f, r["id"])

    out: list[tuple] = []
    import json as _json
    for r in conn.execute(
            "SELECT headword, forename, description, page_refs, volume_ia_id"
            "  FROM printed_index WHERE entry_type='person' AND confidence='high'"
            "   AND page_refs IS NOT NULL AND page_refs NOT IN ('','[]')"):
        a = substantive(r["description"], ALL_FORENAMES_LC)
        if not a:
            continue
        pid = by_fold.get(fold_name(f"{r['forename'] or ''} {r['headword'] or ''}"))
        if pid is None:
            continue
        frag = _frag(r["headword"])
        if len(frag) < 4:
            continue
        try:
            refs = _json.loads(r["page_refs"])
        except (ValueError, TypeError):
            continue
        pages = vol_pages.get(r["volume_ia_id"]) or {}
        a = normalise(a)
        if places is not None:
            a = normalise_office(a, places, names)
        for pg in refs:
            for eid, etext, _loc in pages.get(pg, ()):
                if (eid, pid) in known or frag not in etext.replace(" ", ""):
                    continue
                out.append((eid, pid, a, kind_of(a), "index"))
    return out


def run(db_path: str) -> dict:
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        places, names = _gazetteer(conn)
        text = from_text(conn, places, names)
        # The entry's own words always win: an editor's later description never
        # overrides what the document itself said.
        known = {(e, p) for e, p, _a, _k, _b in text}
        idx = from_index(conn, known, places, names)
        conn.execute("DELETE FROM entry_appellation")
        conn.executemany(
            "INSERT OR IGNORE INTO entry_appellation"
            " (entry_id, person_id, appellation, kind, basis)"
            " VALUES (?,?,?,?,?)", text + idx)
        conn.commit()
        n = conn.execute("SELECT count(*) FROM entry_appellation").fetchone()[0]
        people = conn.execute("SELECT count(DISTINCT person_id)"
                              " FROM entry_appellation").fetchone()[0]
        return {"rows": n, "from_text": len(text), "from_index": len(idx),
                "people": people}
    finally:
        conn.close()


def main(argv: list[str]) -> int:
    db = db_from_argv(argv, "", default="data/rolls_current.db")
    n = run(db)
    print(f"{n['rows']:,} appellations over {n['people']:,} people "
          f"({n['from_text']:,} from the entry's own words, "
          f"{n['from_index']:,} from the printed index)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
