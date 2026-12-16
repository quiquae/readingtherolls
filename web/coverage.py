"""What has been processed for a reign, against what exists.

A reign page that lists what we hold answers half a question. The other half,
the one a reader actually has, is "and what is missing?" A reign showing no
records might have none surviving, or might have a shelf of printed volumes
nobody has digitised, and those are entirely different facts.

The states are worded as claims we can defend. "No scan found yet" is about
our searching: etl.aalt.discover asks the Internet Archive directly and
regularly turns up scans this inventory never listed. "Another site's
transcription" is about where a digital text lives, not about copyright: the
printed volumes are out of Crown copyright, and only somebody's transcription
of one can be licensed.

The volume inventory records every published calendar volume we know of, with
its reign, series and whether a public scan exists. Comparing it against the
volumes actually ingested gives each reign an honest breakdown, and the counts
are derived at request time so they cannot drift from the corpus.

The inventory is one bibliography's link list, not the corpus. Asking the
Internet Archive directly (etl.aalt.discover) has turned up scans it never
mentioned, so a volume it files under "no scan found yet" may well have been
read here from another copy. The measure that settles it is years: a volume's
printed years either appear in the corpus for that series or they do not, and
that is checked here against the entries themselves.
"""
from __future__ import annotations

import functools
import json
import re
import sqlite3
from pathlib import Path

# How a volume stands relative to this project, in the order a reader cares.
# "no scan found" is a statement about our searching, not about the world:
# the inventory comes from one bibliography's link list, and asking the
# Internet Archive directly turns up scans it never mentioned. Likewise
# "another site's transcription", these volumes are Victorian and Edwardian
# government publications, long out of Crown copyright. What a licence covers
# is somebody's transcription of one, never the printed volume.
STATES = ("processed", "awaiting processing", "no scan found yet",
          "another site's transcription")


@functools.lru_cache(maxsize=4)
def _inventory(path: str) -> tuple:
    try:
        rows = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    return tuple(rows)


def inventory_path(db_path) -> str:
    """Beside the database first, then beside the code: a deployment may ship
    the app and a corpus without the working data directory."""
    for d in (Path(db_path).resolve().parent,
              Path(__file__).resolve().parent.parent / "data"):
        p = d / "aalt" / "aalt_calendar_inventory.json"
        if p.exists():
            return str(p)
    return ""


def _state(row: dict, ingested: set) -> str:
    ident = (row.get("ia_identifier") or "").strip()
    if ident and ident in ingested:
        return "processed"
    if ident or (row.get("ia_text_url") or "").strip():
        return "awaiting processing"
    if "reference.example" in (row.get("host") or ""):
        return "another site's transcription"
    return "no scan found yet"


def _ingested(conn) -> set:
    """The Internet Archive identifiers behind the volumes actually read."""
    return {m.group(1) for (v,) in conn.execute("SELECT volume_code FROM volumes")
            if (m := re.search(r"ia_(.+)$", v))}


def _series_roll(name: str) -> str:
    """An inventory series name reduced to a roll-type name.

    The bibliography writes "Calendar of Patent Rolls" and "Close Rolls (Latin
    edition)"; the corpus calls the same series "Patent Rolls" and "Close
    Rolls". Normalising is how the two vocabularies meet, so neither has to
    carry a hardcoded map of the other."""
    s = re.sub(r"\s*\([^)]*\)", "", name or "").strip()
    return re.sub(r"^Calendar of\s+", "", s)


def roll_years(conn, y0: int | None = None, y1: int | None = None) -> dict:
    """Years each series actually holds entries in, keyed by roll-type code.

    Only dates the corpus is willing to defend: an entry whose marginal date
    could not be read is left out, so one misread numeral cannot stretch a
    series over a century it never covered.
    """
    sql = ("SELECT rt.code AS code, e.year AS year FROM entries e"
           " JOIN roll_types rt ON rt.id = e.roll_type_id"
           " WHERE e.year IS NOT NULL"
           " AND COALESCE(e.date_confidence,'') <> 'uncertain'")
    args: tuple = ()
    if y0 and y1:
        sql += " AND e.year BETWEEN ? AND ?"
        args = (y0, y1)
    out: dict[str, set] = {}
    try:
        rows = conn.execute(sql + " GROUP BY 1, 2", args).fetchall()
    except sqlite3.OperationalError:
        return {}          # a corpus without the entry tables knows no years
    for r in rows:
        out.setdefault(r[0], set()).add(r[1])
    return out


def roll_codes(conn) -> dict:
    """Roll-type name to code, empty where the corpus does not name them."""
    try:
        return {r["name"]: r["code"] for r in
                conn.execute("SELECT code, name FROM roll_types")}
    except sqlite3.OperationalError:
        return {}


def _years_here(row: dict, years: set) -> bool | None:
    """Are the years this volume prints already in the corpus for its series?

    None where the row gives no years to check. True is a claim about years,
    never about the volume: another scan of the same span can supply them.
    """
    y0, y1 = row.get("year_first"), row.get("year_last")
    if not y0 or not y1 or y1 < y0:
        return None
    return all(y in years for y in range(int(y0), int(y1) + 1))


def reign_coverage(conn, db_path, reign_name: str) -> dict | None:
    """Per-series counts of what is processed and what is not, for one reign.

    Returns None when the inventory is unavailable, so the page can stay quiet
    rather than implying that nothing exists."""
    path = inventory_path(db_path)
    if not path:
        return None
    rows = [r for r in _inventory(path)
            if (r.get("reign") or "").strip() == reign_name]
    if not rows:
        return None
    ingested = _ingested(conn)
    spans = [(int(r["year_first"]), int(r["year_last"])) for r in rows
             if r.get("year_first") and r.get("year_last")]
    years = roll_years(conn, min(y for y, _ in spans), max(y for _, y in spans)) \
        if spans else {}
    roll_of = roll_codes(conn)
    series: dict[str, dict] = {}
    for r in rows:
        name = (r.get("series") or "Other").strip()
        bucket = series.setdefault(name, {s: 0 for s in STATES} | {"years_here": 0})
        state = _state(r, ingested)
        bucket[state] += 1
        # A volume nobody has scanned may still have had its years read here
        # from another copy. Saying "no scan found yet" without saying that
        # would contradict the volume list further down the same page.
        if state != "processed" and _years_here(
                r, years.get(roll_of.get(_series_roll(name), ""), set())):
            bucket["years_here"] += 1
    totals = {s: sum(b[s] for b in series.values()) for s in STATES}
    totals["years_here"] = sum(b["years_here"] for b in series.values())
    return {"series": dict(sorted(series.items())), "totals": totals,
            "volumes": len(rows)}


def _bands(years: set, y0: int, y1: int) -> list[dict]:
    """The span cut into runs of years held and years holding nothing."""
    out: list[dict] = []
    for y in range(y0, y1 + 1):
        held = y in years
        if out and out[-1]["held"] == held:
            out[-1]["y1"] = y
            out[-1]["n"] += 1
        else:
            out.append({"y0": y, "y1": y, "n": 1, "held": held})
    return out


def corpus_coverage(conn, db_path) -> dict:
    """Every series in the corpus, reign by reign, and what is not here.

    Two measures, kept apart because they answer different questions. What the
    corpus holds is counted from the entries themselves: volumes, entries, and
    the years those entries fall in. What is missing is read from the volume
    inventory, which lists the published volumes; a reign for which a series
    was never published simply does not appear under it, because an absent
    volume is not a gap.
    """
    rolls = {r["id"]: {"code": r["code"], "name": r["name"]}
             for r in conn.execute("SELECT id, code, name FROM roll_types")}
    # short_code as well as the name: it is what /search calls a reign, and
    # without it the table can name a reign but not lead anywhere from it.
    _monarchs = conn.execute(
        "SELECT id, short_code, name FROM monarchs ORDER BY reign_start"
    ).fetchall()
    reign_of = {r["id"]: r["name"] for r in _monarchs}
    reign_code = {r["id"]: r["short_code"] for r in _monarchs}
    order = {name: i for i, name in enumerate(reign_of.values())}
    vols: dict = {}
    for r in conn.execute("SELECT roll_type_id, monarch_id, COUNT(*) AS n"
                          " FROM volumes GROUP BY 1, 2"):
        vols[(r[0], r[1])] = r[2]
    # A volume filed under one reign can hold the next one's entries (Patent
    # Rolls 1476-1485 holds Edward V's 37 and Richard III's 1,571), and the
    # count of volumes filed under a reign left those rows blank beside their
    # entries. Such a row counts the volumes its entries were read from.
    read_from: dict = {}
    for r in conn.execute("SELECT roll_type_id, monarch_id,"
                          " COUNT(DISTINCT volume_id) FROM entries GROUP BY 1, 2"):
        read_from[(r[0], r[1])] = r[2]
    # One pass over the entries: totals, undatable entries and the year sets
    # all fall out of it, and none of them is a stored number.
    held: dict = {}
    for rid, mid, year, dc, n in conn.execute(
            "SELECT roll_type_id, monarch_id, year, date_confidence, COUNT(*)"
            " FROM entries GROUP BY 1, 2, 3, 4"):
        s = held.setdefault(rid, {"entries": 0, "undated": 0, "years": set(),
                                  "reigns": {}})
        rg = s["reigns"].setdefault(mid, {"entries": 0, "years": set()})
        s["entries"] += n
        rg["entries"] += n
        if year is None or dc == "uncertain":
            s["undated"] += n
        else:
            s["years"].add(year)
            rg["years"].add(year)

    inv = _inventory(inventory_path(db_path))
    ingested = _ingested(conn) if inv else set()
    code_of = {v["name"]: v["code"] for v in rolls.values()}
    years_of = {v["code"]: held.get(i, {}).get("years", set())
                for i, v in rolls.items()}
    pub: dict = {}
    for r in inv:
        name = (r.get("series") or "Other").strip()
        code = code_of.get(_series_roll(name))
        key = (code or name, (r.get("reign") or "").strip())
        b = pub.setdefault(key, {s: 0 for s in STATES} | {"years_here": 0,
                                                          "label": name})
        state = _state(r, ingested)
        b[state] += 1
        if state != "processed" and code and \
                _years_here(r, years_of.get(code, set())):
            b["years_here"] += 1

    series = []
    for rid, s in sorted(held.items(), key=lambda kv: -kv[1]["entries"]):
        code = rolls[rid]["code"]
        reigns = []
        names = set(s["reigns"]) | {mid for mid, n in reign_of.items()
                                    if (code, n) in pub}
        for mid in sorted(names, key=lambda m: order.get(reign_of.get(m, ""), 99)):
            r = s["reigns"].get(mid, {"entries": 0, "years": set()})
            p = pub.get((code, reign_of.get(mid, "")), {})
            reigns.append({"reign": reign_of.get(mid, ""), "id": mid,
                           "code": reign_code.get(mid),
                           "entries": r["entries"],
                           "volumes": vols.get((rid, mid)) or read_from.get((rid, mid), 0),
                           "volumes_shared": not vols.get((rid, mid))
                           and bool(read_from.get((rid, mid))),
                           "published": sum(p.get(x, 0) for x in STATES),
                           "years_here": p.get("years_here", 0),
                           **{x: p.get(x, 0) for x in STATES}})
        y0, y1 = (min(s["years"]), max(s["years"])) if s["years"] else (0, 0)
        series.append({
            "code": code, "name": rolls[rid]["name"],
            "volumes": sum(n for (r_, _), n in vols.items() if r_ == rid),
            "entries": s["entries"], "undated": s["undated"],
            "y0": y0, "y1": y1,
            "years_held": len(s["years"]),
            "years_span": (y1 - y0 + 1) if s["years"] else 0,
            "bands": _bands(s["years"], y0, y1) if s["years"] else [],
            "gaps": [b for b in _bands(s["years"], y0, y1) if not b["held"]]
                    if s["years"] else [],
            "reigns": reigns,
            "published": sum(b[x] for k, b in pub.items() if k[0] == code
                             for x in STATES),
            "not_here": sum(b[x] for k, b in pub.items() if k[0] == code
                            for x in STATES if x != "processed"),
            "years_here": sum(b["years_here"] for k, b in pub.items()
                              if k[0] == code),
        })
    # Series the inventory lists that this corpus holds nothing of. Named
    # rather than dropped: silence would read as a gap in the corpus.
    elsewhere = []
    for key, b in pub.items():
        if key[0] in {s["code"] for s in series}:
            continue
        e = next((x for x in elsewhere if x["name"] == b["label"]), None)
        if e is None:
            e = {"name": b["label"], "reigns": [], "published": 0,
                 **{s: 0 for s in STATES}}
            elsewhere.append(e)
        e["reigns"].append(key[1])
        for s in STATES:
            e[s] += b[s]
            e["published"] += b[s]
    # Which of those reigns this corpus holds at all. The page used to close
    # every one of these with the flat sentence "Later than the reigns this
    # corpus covers", which was hand-written prose about a machine-built list:
    # true of the Privy Council registers, and a claim nobody would notice
    # going false when the corpus reached back to John. Measured instead.
    for e in elsewhere:
        e["reigns_here"] = [r for r in e["reigns"] if r in set(reign_of.values())]
    return {"series": series, "elsewhere": elsewhere,
            "volumes": sum(vols.values()),
            "entries": sum(s["entries"] for s in series),
            "undated": sum(s["undated"] for s in series),
            "published": sum(b[s] for b in pub.values() for s in STATES),
            "not_here": sum(s["not_here"] for s in series),
            "years_here": sum(s["years_here"] for s in series),
            "has_inventory": bool(inv)}
