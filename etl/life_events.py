"""Deterministic life-event extraction from the roll text — a person-separation and
life-coverage layer (tasks #6 + life dates). NOTHING is generated; every event is a
regex match on the calendar's own formulaic language, carrying the exact phrase as
evidence.

The key idea (the user's): the rolls state deaths implicitly and reliably. "executors
of X", "heir(s) of X", "widow/relict of X", "the late X", "X ... deceased" all mean X
is DEAD by that entry's date. That gives a hard DEATH BOUNDARY: a later entry naming X
cannot be the same individual, so it splits a conflation envelope. Marriage ("X and Y
his wife") and filiation ("X son/daughter of Y") add relationships and life coverage.

Deterministic, idempotent, no text generated.
"""
from __future__ import annotations

import re
import sqlite3
import sys

from etl.people import person_index
from etl.textnorm import fold_name

# A person name as the rolls write it: a capitalised forename, then optional particles
# and further capitalised tokens (surname / locative), no trailing punctuation.
_NAME = r"[A-Z][A-Za-z']+(?:\s+(?:de|del|la|le|of|the|son|daughter)\s+[A-Z][A-Za-z']+|\s+[A-Z][A-Za-z']+){0,3}"

# --- DEATH signals: the captured person is dead by the entry's date -----------------
_DEATH = [
    (re.compile(rf"\bexecutors?\s+of\s+(?:the\s+will\s+of\s+)?({_NAME})"), "executor"),
    (re.compile(rf"\b(?:widow|relict)\s+of\s+({_NAME})"), "widow"),
    (re.compile(rf"\bheirs?\s+of\s+({_NAME})"), "heir"),
    (re.compile(rf"\b(?:the\s+)?late\s+({_NAME})"), "late"),
    (re.compile(rf"({_NAME}),?\s+deceased\b"), "deceased"),
]
# --- RELATIONSHIPS (life coverage) --------------------------------------------------
_MARRIAGE = re.compile(rf"({_NAME})\s+and\s+({_NAME}),?\s+his\s+wife")
_WIFE_OF = re.compile(rf"({_NAME}),?\s+(?:the\s+)?wife\s+of\s+({_NAME})")
_FILIATION = re.compile(rf"({_NAME})\s+(son|daughter)\s+of\s+({_NAME})")

# --- Inquisitions Post Mortem: each record IS a death record -----------------------
# The numbered heading names the deceased ("154. John de Maundeville."), and the
# heir clauses name the next generation with a stated kinship and often an age —
# the strongest lifespan evidence the corpus holds ("Matthew Huse, her son, is
# her heir", "Edmund, his son and heir, aged 30"). The pronoun refers to the
# heading's deceased, so the heading supplies the parent for those clauses.
_IPM_HEAD_NAME = re.compile(r"^\s*\d{1,4}\.\s+([A-Z][A-Za-z' .]{3,60}?)\.(?:\s|$)")
_KIN = r"son|daughter|brother|sister|nephew|niece|kinsman|kinswoman|grandson|granddaughter|cousin"
_HEIR_IS = re.compile(
    rf"({_NAME}),?\s+(?:his|her)\s+({_KIN}),?\s+is\s+(?:his|her)\s+(?:next\s+)?heir"
    rf"(?:,?\s+aged\s+(\d{{1,3}}))?", re.I)
_KIN_AND_HEIR = re.compile(
    rf"({_NAME}),?\s+(?:his|her)\s+({_KIN})\s+and\s+(?:next\s+)?heir"
    rf"(?:,?\s+aged\s+(\d{{1,3}}))?", re.I)

# words a capture must not START with (clause fragments the name regex can grab)
_BAD_LEAD = {"The", "To", "Order", "Grant", "Whereas", "Writ", "Mandate", "Licence",
             "Presentation", "Pardon", "Protection", "Appointment", "Letters"}


def _clean(name: str) -> str | None:
    name = re.sub(r"\s+", " ", (name or "").strip(" ,.;:"))
    if not name or name.split()[0] in _BAD_LEAD or len(name) < 4:
        return None
    return name


def extract(text: str, ipm: bool = False) -> list[dict]:
    """Return the life events a single entry states, each with its evidence phrase.
    With `ipm` set (an Inquisitions Post Mortem record) the numbered heading's
    deceased gains a death event, and pronoun heir clauses resolve to them."""
    out: list[dict] = []
    if not text:
        return out
    deceased = None
    if ipm:
        hm = _IPM_HEAD_NAME.match(text)
        if hm:
            deceased = _clean(hm.group(1).split(" alias ")[0])
        if deceased:
            out.append({"subject": deceased, "kind": "death",
                        "signal": "inquisition", "evidence": hm.group(0)[:120]})
        for rx in (_HEIR_IS, _KIN_AND_HEIR):
            for m in rx.finditer(text):
                heir = _clean(m.group(1))
                if not heir:
                    continue
                role = m.group(2).lower()
                if m.group(3):
                    role += f" aged {m.group(3)}"
                out.append({"subject": heir, "kind": "child_of",
                            "related": deceased, "role": role,
                            "evidence": m.group(0)[:120]})
    for rx, kind in _DEATH:
        for m in rx.finditer(text):
            who = _clean(m.group(1))
            if who:
                out.append({"subject": who, "kind": "death", "signal": kind,
                            "evidence": m.group(0)[:120]})
    for m in _MARRIAGE.finditer(text):
        a, b = _clean(m.group(1)), _clean(m.group(2))
        if a and b:
            out.append({"subject": a, "kind": "marriage", "related": b,
                        "evidence": m.group(0)[:120]})
    for m in _WIFE_OF.finditer(text):
        w, h = _clean(m.group(1)), _clean(m.group(2))
        if w and h:
            out.append({"subject": h, "kind": "marriage", "related": w,
                        "evidence": m.group(0)[:120]})
    for m in _FILIATION.finditer(text):
        child, rel, parent = _clean(m.group(1)), m.group(2), _clean(m.group(3))
        if child and parent:
            out.append({"subject": child, "kind": "child_of", "related": parent,
                        "role": rel, "evidence": m.group(0)[:120]})
    return out


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        "CREATE TABLE IF NOT EXISTS life_events ("
        " entry_id INTEGER, entry_date TEXT, subject_name TEXT, subject_person_id INTEGER,"
        " kind TEXT, signal TEXT, related_name TEXT, related_person_id INTEGER,"
        " role TEXT, evidence TEXT);"
        "CREATE INDEX IF NOT EXISTS ix_life_subject ON life_events(subject_person_id);"
        "CREATE INDEX IF NOT EXISTS ix_life_kind ON life_events(kind);")


def build(conn: sqlite3.Connection, quiet: bool = False) -> dict:
    """Extract life events across the corpus into the life_events table (idempotent)."""
    ensure_schema(conn)
    conn.execute("DELETE FROM life_events")
    idx = person_index(conn)
    n_ev = n_death = 0
    rows = conn.execute(
        "SELECT id, entry_date, entry_text, primary_type FROM entries").fetchall()
    for eid, edate, text, ptype in rows:
        for ev in extract(text, ipm=(ptype == "inquisition")):
            sid = idx.get(fold_name(ev["subject"]))
            rid = idx.get(fold_name(ev.get("related", ""))) if ev.get("related") else None
            conn.execute(
                "INSERT INTO life_events (entry_id, entry_date, subject_name,"
                " subject_person_id, kind, signal, related_name, related_person_id,"
                " role, evidence) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (eid, edate, ev["subject"], sid, ev["kind"], ev.get("signal"),
                 ev.get("related"), rid, ev.get("role"), ev["evidence"]))
            n_ev += 1
            if ev["kind"] == "death":
                n_death += 1
    conn.commit()
    if not quiet:
        print(f"life_events: {n_ev} events ({n_death} death boundaries)", file=sys.stderr)
    return {"events": n_ev, "deaths": n_death}


def death_years(conn: sqlite3.Connection) -> dict:
    """person_id -> every YEAR the rolls state them dead in.

    One statement of "where the deaths are", because there are two places they
    are written and only one of them is built. `etl.network` asked the same
    question twice, of `life_events` alone, and got 172 people on the served
    corpus where `person_relationships` holds 6,196: it derives the corpus's
    career window from that population, so the sample it was reading was 3% of
    the sample it meant to read."""
    out: dict[int, set] = {}
    for sql in (
        "SELECT subject_person_id, entry_date FROM life_events"
        " WHERE kind='death' AND subject_person_id IS NOT NULL"
        " AND entry_date IS NOT NULL AND length(entry_date) >= 4",
        "SELECT pr.person_id, e.entry_date FROM person_relationships pr"
        " JOIN entries e ON e.id = pr.entry_id"
        " WHERE pr.role = 'husband' AND pr.event_type = 'death'"
        " AND e.entry_date IS NOT NULL AND length(e.entry_date) >= 4",
    ):
        try:
            rows = conn.execute(sql).fetchall()
        except sqlite3.OperationalError:
            continue                      # a corpus without that table
        for pid, d in rows:
            if pid is None or not d:
                continue
            try:
                out.setdefault(int(pid), set()).add(int(str(d)[:4]))
            except ValueError:
                continue                  # a year the OCR could not read
    return out


def death_boundaries(conn: sqlite3.Connection) -> dict:
    """person_id -> earliest date they are attested DEAD — an UPPER bound (the
    roll records a death only after it happened, at an unknown lag).

    Interval epistemology, not a point: later entries naming the same name are
    NOT automatically a second man — posthumous mentions ('late X' in dower
    and estate business) run for years. The bound is EVIDENCE for the split
    queue: heavy, long-running activity after it is what wants a curator's
    eye.

    BOTH readings of the same clause, because only one of them is built. The
    `life_events` table holds 1,044 rows on the served corpus against 34,128
    entries that say "heirs of" and 16,949 that say "deceased": nothing in
    `etl.build` ever calls `build()` above, so the table is whatever the last
    hand-run left, and the public strip then took 97% of those rows out with
    the source they were read from. `person_relationships` is written by
    `etl.people` on every build and carries the same clauses under
    `event_type`, so the bound is taken from whichever of the two the corpus
    in hand actually holds, and from the earlier where it holds both."""
    ensure_schema(conn)
    out: dict[int, str] = {}
    for sql in (
        "SELECT subject_person_id, min(entry_date) FROM life_events"
        " WHERE kind='death' AND subject_person_id IS NOT NULL"
        " AND entry_date IS NOT NULL GROUP BY subject_person_id",
        # the widow's side of the clause names HIM: "Joan, late the wife of
        # John" is stored twice, and the row whose role is 'husband' is the
        # man she buried. See STATED_DEAD.
        "SELECT pr.person_id, min(e.entry_date) FROM person_relationships pr"
        " JOIN entries e ON e.id = pr.entry_id"
        " WHERE pr.role = 'husband' AND pr.event_type = 'death'"
        " AND e.entry_date IS NOT NULL AND e.entry_date <> ''"
        " GROUP BY pr.person_id",
    ):
        try:
            rows = conn.execute(sql).fetchall()
        except sqlite3.OperationalError:
            continue                      # a corpus built before that table
        for pid, d in rows:
            if pid is not None and d and (pid not in out or d < out[pid]):
                out[pid] = d
    return out


# ---------------------------------------------------------------------------
# ONE RECORD, CUT INTO THE LIVES IT CAN HOLD
#
# A pooled record was a single thing with a warning on it: "the entries here
# span 258 years, so this stands for several men". True, and no use — it tells
# a reader the record is wrong without showing which men are in it.
#
# The rolls state the two facts that cut it. They bury a man ("Isabel, late the
# wife of Hugh le Despenser", 1296) and they name a man of that name alive with
# a wife ("Hugh le Despenser and Eleanor his wife", 1314). A man attested dead
# cannot be married eighteen years later, so THAT PAIR IS TWO MEN, and the pair
# is a measurement, not a guess: no lifetime arithmetic, no threshold, no
# invented dates.
#
# Both readings come out of one clause stored twice. `etl.relations` reads
# "Joan, late the wife of John" and `etl.people` writes a row for each of them
# with the same event_type; the ROLE is the whole difference between the widow
# and the man she buried. So the vocabulary below is not a list of guesses, it
# is which side of the calendar's own formula this person stands on.
# ---------------------------------------------------------------------------

# HE IS DEAD by this entry's date, because his wife is named as his widow.
STATED_DEAD = {("husband", "death")}
# He is dead, on a clause that implies it rather than saying it: dower is a
# widow's third of her husband's land, and "X, son and heir of Y" is normally
# enrolled once Y is gone. Normally, not always — an heir can be named in his
# father's lifetime — so these are read as inferred and never cut a record.
IMPLIED_DEAD = {("husband", "dower"), ("father", "inheritance"),
                ("mother", "inheritance")}
# ALIVE, and named as a party to the act: a couple in the present tense, or a
# widow taking what her husband left. This is the knife.
STATED_ALIVE = {("husband", "marriage"), ("wife", "marriage"),
                ("spouse", "marriage"), ("wife", "death"), ("wife", "dower")}
# The widow's own side of the death clause, which for 7,722 people here is the
# only fixed point their record has: a woman the rolls name once, as somebody's
# relict, taking her dower. It is not a bound on HER life, it is a date she was
# certainly alive on and her husband certainly was not, and it is the fact her
# page exists to state.
WIDOWED = {("wife", "death"), ("wife", "dower")}


def _anchors(conn: sqlite3.Connection, person_id: int) -> list[dict]:
    """Every dated life clause this record carries, in date order, each with
    the entry it was read from so the page can link it."""
    try:
        rows = conn.execute(
            "SELECT pr.role, pr.event_type, pr.related_name, pr.related_person_id,"
            " e.slug, e.entry_date FROM person_relationships pr"
            " JOIN entries e ON e.id = pr.entry_id"
            " WHERE pr.person_id = ? AND e.entry_date IS NOT NULL"
            " AND e.entry_date <> '' ORDER BY e.entry_date, e.slug",
            (person_id,)).fetchall()
    except sqlite3.OperationalError:
        return []
    out = []
    for role, ev, name, rel_pid, slug, date in rows:
        pair = (role or "", ev or "")
        if pair in STATED_DEAD:
            kind = "dead"
        elif pair in IMPLIED_DEAD:
            kind = "dead_implied"
        elif pair in STATED_ALIVE:
            kind = "alive"
        elif role in ("son", "daughter"):
            kind = "child"            # this person IS the child: a parent named
        elif role in ("father", "mother"):
            kind = "parent"           # this person IS the parent: a child named
        else:
            continue
        out.append({"kind": kind, "role": role, "event": ev, "name": name,
                    "person_id": rel_pid, "slug": slug, "date": date,
                    "widowed": pair in WIDOWED})
    return out


def _office_anchors(conn: sqlite3.Connection, person_id: int) -> list[dict]:
    """An office is the other thing that separates same-named men, and it is
    the case the owner raised: "Earl of Pembroke" attested from 1325 to 1463 is
    two or three earls. Read per ENTRY rather than off the holder's stored
    first/last dates, because a window that wide overlaps every band and so
    tells a reader nothing; the entries fall where they fall, and an office
    attested only inside one band belongs to the man in it.

    Never a cut. An office does not say a man is alive or dead, and the roll
    entry naming him in it may be years after he left it."""
    try:
        rows = conn.execute(
            "SELECT o.canonical_name, o.slug, e.slug AS entry_slug, e.entry_date"
            " FROM office_holder_entries oh"
            " JOIN offices o ON o.id = oh.office_id"
            " JOIN entries e ON e.id = oh.entry_id"
            " WHERE oh.person_id = ? AND e.entry_date IS NOT NULL"
            " AND e.entry_date <> '' ORDER BY e.entry_date, e.slug",
            (person_id,)).fetchall()
    except sqlite3.OperationalError:
        return []                         # a corpus built before offices
    return [{"kind": "office", "role": "office", "event": None,
             "name": name, "person_id": None, "office_slug": oslug,
             "slug": eslug, "date": date}
            for name, oslug, eslug, date in rows]


def _offices_in(anchors: list[dict], lo, hi) -> list[dict]:
    """The offices attested inside one band, the best-attested first.

    By how many of the band's entries name him in it, not by date: a man is
    "Knight" in his first entry and earl of Winchester in two hundred, and a
    row that shows the earliest shows the one that separates nobody."""
    seen: dict[str, dict] = {}
    for a in anchors:
        if a["kind"] != "office" or not a["name"]:
            continue
        if (lo and a["date"] <= lo) or (hi and a["date"] > hi):
            continue
        got = seen.get(a["name"])
        if got is None:
            seen[a["name"]] = {"name": a["name"], "office_slug": a["office_slug"],
                               "slug": a["slug"], "date": a["date"], "n": 1}
        else:
            got["n"] += 1
    return sorted(seen.values(), key=lambda o: (-o["n"], o["date"]))


def _identity(name: str):
    """The key two spellings of one person share.

    The same fold the person page merges its kin under, imported rather than
    written again: Laurence de Hastynges is "son of John de Hastynges" in
    eleven spellings, and counting those as eleven relatives would put a
    number on the page that is a count of scribal variants and reads as a
    count of people."""
    from etl.forenames import forename_key
    from etl.phonetic import skeleton
    toks = (name or "").split()
    if len(toks) >= 2:
        return (forename_key(toks[0]), skeleton(toks[-1]))
    return skeleton(name or "") or (name or "").lower()


def _named(anchors: list[dict], kinds: tuple, lo, hi) -> list[dict]:
    """The distinct people named by clauses of these kinds inside one band,
    earliest first. Deduplicated by identity, because one marriage is enrolled
    twenty times and a reader wants the wife, not twenty of her."""
    seen, out = set(), []
    for a in anchors:
        if a["kind"] not in kinds or not a["name"]:
            continue
        if (lo and a["date"] <= lo) or (hi and a["date"] > hi):
            continue
        key = _identity(a["name"])
        if key in seen:
            continue
        seen.add(key)
        out.append({"name": a["name"], "person_id": a["person_id"],
                    "slug": a["slug"], "date": a["date"], "role": a["role"],
                    "office_slug": a.get("office_slug")})
    return out


def _is_a_widow(conn: sqlite3.Connection, person_id: int) -> bool:
    """Can this record be the widow the clause names?

    A widow clause on a record called Henry or William is the parser reading
    the wrong side of "Elizabeth, late the wife of Henry le Scrope", and the
    conflated records are exactly where it happens. "Widowed by 1440" belongs
    on her page and would be a claim about a man on his, so the question is
    asked of the project's own forename lexicon rather than of a list written
    here."""
    from etl.forenames import is_female_forename
    row = conn.execute("SELECT forename, canonical_name FROM persons"
                       " WHERE id = ?", (person_id,)).fetchone()
    if not row:
        return False
    fore = row[0] or (row[1] or "").split(" ")[0]
    return is_female_forename(fore)


def lifetimes(conn: sqlite3.Connection, person_id: int) -> dict:
    """One person record, cut into the lives it can hold.

    A band closes at the first death the rolls STATE inside it, and a new one
    opens at the first clause naming someone of that name alive afterwards.
    Deaths restated later — the same man's estate still being wound up — fall
    inside the band they closed and do not cut it again, which is why the
    knife is life-after-death rather than a count of death clauses.

    Every band is measured: its years are the first and last entry that falls
    in it, its count is a count. The bands partition the record's DATED
    entries, so they add up with the undated to the whole of it, and each one
    can be reached by the date window the person page already takes.

    -> {"bands": [...], "cuts": n, "dated": n, "undated": n, "total": n}
    """
    anchors = _anchors(conn, person_id) + _office_anchors(conn, person_id)
    anchors.sort(key=lambda a: (a["date"], a["slug"]))
    # cut points: the first stated death, then the first life attested after
    # it, then the first stated death after THAT.
    #
    # THE WIDOW IS WHAT TELLS THE TWO APART, and without her the knife cuts
    # far too eagerly. "Grant to Isabel, late the wife of Gilbert de Clare"
    # and, two days later, "the manor which Gilbert de Clare and Isabel his
    # wife held" are one man: the second clause is his estate written in the
    # present tense, which is how the calendars write a holding. Measured on
    # the served corpus, 489 of 1,384 life-after-death pairs name the SAME
    # woman on both sides, and every one of them is that. Where the wife is a
    # different woman the record is naming a second household, which is a
    # second man -- and it can be the same year, because the Despensers, both
    # Hughs, were hanged four weeks apart in 1326.
    #
    # A name, not a number: no interval was picked, because the gap between
    # the two clauses runs smoothly from days to 170 years with no break in it
    # to pick.
    cuts: list[str] = []
    open_death = None
    widow = None
    for a in anchors:
        if a["kind"] == "dead" and open_death is None:
            open_death, widow = a["date"], _identity(a["name"] or "")
        elif a["kind"] == "alive" and open_death and a["date"] > open_death \
                and _identity(a["name"] or "") != widow:
            cuts.append(open_death)
            open_death = widow = None
    # entry dates, bucketed into the bands the cuts make
    # COUNTED THE WAY THE RECORD IS COUNTED. Without DISTINCT and without the
    # canonical filter this took every entry_persons row and every duplicate
    # reading, so the bands held 3,187 entries over a record of 2,325 and a
    # reader adding them up got a number the site does not have. The profile
    # heads its list with the canonical count; the bands divide that same list
    # and have to be measured against the same thing.
    from etl.canonical import canonical_sql
    _canon = canonical_sql(conn, "e")
    dates = [d for (_id, d) in conn.execute(
        "SELECT DISTINCT e.id, e.entry_date"
        "  FROM entry_persons ep JOIN entries e ON e.id = ep.entry_id"
        f" WHERE ep.person_id = ? AND {_canon}", (person_id,))]
    undated = sum(1 for d in dates if not d)
    dated = sorted(d for d in dates if d)
    buckets: list[list[str]] = [[] for _ in range(len(cuts) + 1)]
    for d in dated:
        i = 0
        while i < len(cuts) and d > cuts[i]:
            i += 1
        buckets[i].append(d)
    she = any(a.get("widowed") for a in anchors) and _is_a_widow(conn, person_id)
    bands = []
    for i, held in enumerate(buckets):
        lo = cuts[i - 1] if i else None
        hi = cuts[i] if i < len(cuts) else None
        # The death that CLOSES this band is the one a later life contradicted,
        # which is the cut itself. A death restated inside the band is the same
        # estate still being wound up, and saying "dead by 1306" over a band
        # running to 1326 would be reading one man's probate as another man.
        # The last band has no cut, so it takes whatever death the rolls state
        # in it and nothing ever contradicted.
        death = next((a for a in anchors if a["kind"] == "dead"
                      and (a["date"] == hi if hi
                           else (not lo or a["date"] > lo))), None)
        implied = next((a for a in anchors if a["kind"] == "dead_implied"
                        and (not lo or a["date"] > lo)
                        and (not hi or a["date"] <= hi)), None)
        widowed = next((a for a in anchors if a.get("widowed") and she
                        and (not lo or a["date"] > lo)
                        and (not hi or a["date"] <= hi)), None)
        bands.append({
            "y0": held[0][:4] if held else None,
            "y1": held[-1][:4] if held else None,
            "date_from": held[0] if held else None,
            "date_to": held[-1] if held else None,
            "n": len(held),
            # dead, and the roll says so: the date is an UPPER bound, never a
            # death date, because a death is enrolled only after it happened.
            "death": death["date"] if death else None,
            "death_slug": death["slug"] if death else None,
            "widow": death["name"] if death else None,
            # Entries still running after the death that closes the band. A
            # cut band cannot have any (the cut is its upper edge), so this is
            # the LAST band's number and only ever appears once: the entries
            # that are either this man's estate or the next man of his name.
            "after": sum(1 for d in held if death and d > death["date"]),
            # dead, on a clause that implies it: an heir, or a widow's dower.
            "heir": implied["date"] if implied else None,
            "heir_slug": implied["slug"] if implied else None,
            "heir_who": implied["name"] if implied else None,
            # alive, and her husband dead: the one date a woman named only
            # through a husband has.
            "widowed": widowed["date"] if widowed else None,
            "widowed_slug": widowed["slug"] if widowed else None,
            "widowed_by": widowed["name"] if widowed else None,
            "spouses": _named(anchors, ("alive",), lo, hi),
            "parents": _named(anchors, ("child",), lo, hi),
            "children": _named(anchors, ("parent",), lo, hi),
            "offices": _offices_in(anchors, lo, hi),
            # the site's three words, and no fourth. A death the roll states is
            # exact; one it implies through an heir or a dower is inferred; a
            # band the rolls anchor at neither end is uncertain, and says so.
            "certainty": "exact" if (death or widowed) else (
                "inferred" if implied else "uncertain"),
        })
    return {"bands": bands, "cuts": len(cuts), "dated": len(dated),
            "undated": undated, "total": len(dates)}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="etl.life_events", description=__doc__)
    ap.add_argument("--db", default="data/rolls_ocr_demo.db")
    args = ap.parse_args(argv)
    from etl import db
    conn = db.connect(args.db)
    print(build(conn))
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
