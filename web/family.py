"""A person's family as the rolls state it: two generations up, two down.

The owner, December 2026: "a proper useful research/genealogy tool". A
genealogist arrives asking whether their family is in the rolls (docs/IA.md),
and /connections answers one generation: parents, marriages, children. The
corpus states more. Measured on the served corpus, 14 December 2026:
49,617 parent links and 42,050 marriages joined to a record, each with the
entry it was read from; 8,661 of the 51,986 parent rows join a record to
itself (a father and son of one name in one record), and those are dropped.

Every tie here is one the calendars state (`person_relationships`), read
through `web.circle.stated`, so each card carries how sure the reading is
and the entry it came from. Nothing is inferred: a grandparent is a parent's
stated parent. A record that holds more than one person of the name says so
in the site's own words (`person_conflation`), and a bare forename (a record
the rolls never named) is left out, as on /connections. Scope as the PRD
sets it: family reconstruction only as far as the documents support, with
provenance.

The same family downloads as GEDCOM 5.5.1, each family citing its entries.
"""
from __future__ import annotations

import collections
import sqlite3

from web.circle import stated

UP, DOWN = 2, 2
#: cards on one page; the rest are counted and said, never dropped silently
CAP = 80

ROWS = {-2: "Grandparents", -1: "Parents", 0: "", 1: "Children",
        2: "Grandchildren"}

_MALE = {"son", "father", "husband", "brother", "nephew", "uncle", "grandson",
         "kinsman"}
_FEMALE = {"daughter", "mother", "wife", "sister", "niece", "aunt",
           "granddaughter", "kinswoman"}


def _years(a, b) -> str:
    a, b = (str(a or "")[:4], str(b or "")[:4])
    return a if a == b else f"{a} to {b}" if a and b else a or b


def _people(conn: sqlite3.Connection, ids) -> dict:
    ids = sorted(set(ids))
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    cols = {r[1] for r in conn.execute("PRAGMA table_info(persons)")}
    unid = "unidentified" if "unidentified" in cols else "0"
    out = {r["id"]: dict(r) for r in conn.execute(
        "SELECT id, slug, display_name, canonical_name, forename, surname,"
        f" date_min, date_max, {unid} AS unidentified FROM persons"
        f" WHERE id IN ({marks})", ids)}
    try:
        for pid, head in conn.execute(
                "SELECT person_id, headline FROM person_conflation"
                f" WHERE person_id IN ({marks})", ids):
            if pid in out:
                out[pid]["pooled"] = head
    except sqlite3.OperationalError:
        pass
    return out


def _node(p: dict) -> dict:
    return {"id": p["id"], "slug": p["slug"],
            "name": p["display_name"] or p["canonical_name"],
            "years": _years(p.get("date_min"), p.get("date_max")),
            "pooled": p.get("pooled") or "", "ties": [], "spouses": []}


def family(conn: sqlite3.Connection, per) -> dict:
    """-> {"rows": [(gen, label, [node])], "shown": n, "more": n}.

    A node's `ties` say how it joins the row nearer the person ("parent of
    X", "child of X"); its `spouses` are stated marriages, not expanded."""
    root = _people(conn, [per["id"]]).get(per["id"])
    if not root or root.get("unidentified"):
        return {"rows": [], "shown": 0, "cards": 0, "more": 0, "placed": set(),
                "people": {}}
    nodes = {root["id"]: _node(root)}
    gens = {0: [root["id"]]}
    more = 0
    asked: dict = {}

    def kin(pid):
        if pid not in asked:
            asked[pid] = stated(conn, pid)
        return asked[pid]

    def grow(step: int, group: str, rel: str):
        nonlocal more
        frontier = [root["id"]]
        for g in range(1, (UP if step < 0 else DOWN) + 1):
            found = []
            for pid in frontier:
                recs = [r for r in kin(pid) if r["group"] == group]
                info = _people(conn, [r["id"] for r in recs])
                for r in recs:
                    p = info.get(r["id"])
                    if not p or p.get("unidentified"):
                        continue
                    tie = {"rel": rel, "to": nodes[pid]["name"],
                           "to_slug": nodes[pid]["slug"], "word": r["word"],
                           "certainty": r["certainty"], "src": r["src"],
                           "n": r["entries"], "to_id": pid}
                    if r["id"] in nodes:
                        # placed already: a record of one name across
                        # generations (Bohun's is its own father) keeps the
                        # tie that placed it, never a second that contradicts
                        continue
                    if len(nodes) >= CAP:
                        more += 1
                        continue
                    nodes[r["id"]] = _node(p)
                    nodes[r["id"]]["ties"].append(tie)
                    found.append(r["id"])
            gens[step * g] = found
            frontier = found

    grow(-1, "up", "parent of")
    grow(1, "down", "child of")
    for pid in [i for g in sorted(gens) for i in gens[g]]:
        recs = [r for r in kin(pid) if r["group"] == "marriage"]
        info = _people(conn, [r["id"] for r in recs])
        for r in recs:
            p = info.get(r["id"])
            if not p or p.get("unidentified"):
                continue
            nodes[pid]["spouses"].append({
                "id": p["id"], "slug": p["slug"],
                "name": p["display_name"] or p["canonical_name"],
                "years": _years(p.get("date_min"), p.get("date_max")),
                "word": r["word"], "certainty": r["certainty"],
                "src": r["src"], "n": r["entries"],
                "forename": p.get("forename"), "surname": p.get("surname")})
    rows = [(g, ROWS[g], [nodes[i] for i in gens.get(g, [])])
            for g in sorted(ROWS) if gens.get(g)]
    shown = len(nodes)
    # the cards a reader sees: each relative, and the person's own marriages
    cards = shown - 1 + len(nodes[root["id"]]["spouses"])
    return {"rows": rows, "shown": shown, "cards": cards, "more": more,
            "placed": set(nodes), "people": _people(conn, list(nodes))}


# ---------------------------------------------------------------------------
# GEDCOM 5.5.1
# ---------------------------------------------------------------------------
def _sexes(conn: sqlite3.Connection, ids) -> dict:
    """id -> 'M' or 'F' where the rolls' own word for the person says so in
    a clause read as written (`inferred = 0`), never from a mirrored row:
    the mirror calls a mother "father" (web.circle._word)."""
    ids = sorted(set(ids))
    if not ids:
        return {}
    seen = collections.defaultdict(set)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(person_relationships)")}
    plain = " AND inferred = 0" if "inferred" in cols else ""
    for pid, role in conn.execute(
            "SELECT person_id, role FROM person_relationships"
            f" WHERE person_id IN ({','.join('?' * len(ids))}){plain}", ids):
        role = (role or "").lower()
        if role in _MALE:
            seen[pid].add("M")
        elif role in _FEMALE:
            seen[pid].add("F")
    return {i: s.pop() for i, s in seen.items() if len(s) == 1}


def _esc(text) -> str:
    """One GEDCOM line value: no line breaks, no leading @."""
    s = " ".join(str(text or "").split())
    return s.replace("@", "@@")


def gedcom(conn: sqlite3.Connection, per, fam: dict, base_url: str) -> str:
    """The family as GEDCOM 5.5.1, UTF-8, each tie citing its entry."""
    base = base_url.rstrip("/")
    nodes = {n["id"]: n for _, _, row in fam["rows"] for n in row}
    spouses = {s["id"]: s for n in nodes.values() for s in n["spouses"]}
    everyone = {**{i: {"name": s["name"], "slug": s["slug"], "years": s["years"]}
                   for i, s in spouses.items()}, **nodes}
    people = fam.get("people", {})
    extra = _people(conn, [i for i in everyone if i not in people])
    people = {**extra, **people}
    sex = _sexes(conn, everyone)
    ref = {pid: f"@I{k}@" for k, pid in enumerate(sorted(everyone), 1)}

    # families: a child's stated parents (two at most, else one family each),
    # and each stated marriage
    fams: dict = {}
    def fam_of(parents):
        key = tuple(sorted(parents))
        return fams.setdefault(key, {"parents": key, "children": [], "cites": []})
    parents_of = collections.defaultdict(list)
    for n in nodes.values():
        for t in n["ties"]:
            if t["rel"] == "parent of":
                parents_of[t["to_id"]].append((n["id"], t))
            else:
                parents_of[n["id"]].append((t["to_id"], t))
    for child, ps in parents_of.items():
        uniq = {}
        for pid, t in ps:
            uniq.setdefault(pid, t)
        groups = [list(uniq)] if len(uniq) <= 2 else [[p] for p in uniq]
        for g in groups:
            f = fam_of(g)
            if child not in f["children"]:
                f["children"].append(child)
            f["cites"] += [uniq[p] for p in g]
    for n in nodes.values():
        for s in n["spouses"]:
            f = fam_of([n["id"], s["id"]])
            f["cites"].append(s)
    fref = {key: f"@F{k}@" for k, key in enumerate(sorted(fams), 1)}

    sources: dict = {}
    def cite(t) -> list[str]:
        if not t.get("src"):
            return []
        sid = sources.setdefault(t["src"], f"@S{len(sources) + 1}@")
        q = "1" if t.get("certainty") == "uncertain" else "2"
        lines = [f"1 SOUR {sid}", f"2 PAGE {_esc(t.get('word') or t.get('rel'))}"
                 f"{'; read with doubt' if q == '1' else ''};"
                 f" {t.get('n') or 1} entr{'y' if (t.get('n') or 1) == 1 else 'ies'}",
                 f"2 QUAY {q}"]
        return lines

    name = (per["display_name"] or per["canonical_name"]) if hasattr(per, "keys") else ""
    out = ["0 HEAD", "1 SOUR READING_THE_ROLLS", "2 NAME Reading the Rolls",
           "1 GEDC", "2 VERS 5.5.1", "2 FORM LINEAGE-LINKED", "1 CHAR UTF-8",
           f"1 NOTE {_esc(name)}'s family as the Calendars of the Patent and"
           f" Close Rolls state it, two generations up and two down, from"
           f" {base}/person/{per['slug']}/family. Every family cites the"
           f" entry it was read from. Nothing is inferred."
           + (f" {fam['more']} more people the rolls name are not in this file."
              if fam.get("more") else "")]
    for pid in sorted(everyone):
        p, e = people.get(pid) or {}, everyone[pid]
        fore, sur = (p.get("forename") or "").strip(), (p.get("surname") or "").strip()
        nm = f"{fore} /{sur}/" if fore and sur else _esc(e["name"])
        out += [f"0 {ref[pid]} INDI", f"1 NAME {_esc(nm)}"]
        if pid in sex:
            out.append(f"1 SEX {sex[pid]}")
        span = e.get("years")
        out.append(f"1 NOTE Named in the rolls{' ' + span if span else ''}:"
                   f" {base}/person/{e['slug']}")
        if p.get("pooled"):
            out.append(f"1 NOTE {_esc(p['pooled'])}")
        for key, f in fams.items():
            if pid in f["children"]:
                out.append(f"1 FAMC {fref[key]}")
            if pid in f["parents"]:
                out.append(f"1 FAMS {fref[key]}")
    for key in sorted(fams):
        f = fams[key]
        out.append(f"0 {fref[key]} FAM")
        a = sorted(f["parents"], key=lambda i: (sex.get(i) == "F", i))
        slots = ["HUSB", "WIFE"]
        if len(a) == 1 and sex.get(a[0]) == "F":
            slots = ["WIFE"]
        out += [f"1 {slot} {ref[i]}" for slot, i in zip(slots, a)]
        out += [f"1 CHIL {ref[c]}" for c in f["children"]]
        seen = set()
        for t in f["cites"]:
            if t.get("src") and t["src"] not in seen:
                seen.add(t["src"])
                out += cite(t)
    for slug, sid in sources.items():
        out += [f"0 {sid} SOUR", f"1 TITL Reading the Rolls, entry {_esc(slug)}",
                f"1 NOTE {base}/entry/{slug}"]
    out.append("0 TRLR")
    return "\n".join(out) + "\n"
