"""Live summary analytics for a person or a place.

Both return the same shape (totals, a temporal series, an act-type breakdown,
top places/people) so one template component and one chart bundle render either
one. Computed on demand from the existing tables (no extra build step) and
fast because every join column is indexed.
"""
from __future__ import annotations

import sqlite3

from etl.canonical import canonical_sql, place_join_sql
from etl.textnorm import fold_name


def longest_silence(decades) -> dict | None:
    """The widest stretch with no entry in it, between two decades that have.

    The conflation warning used to draw its decades as a small bar chart. The
    chart existed to show a reader a GAP, since a name whose entries stop for
    two generations and start again is usually two men, so the gap is measured
    here and said in words instead. A sentence carries more of it than eight
    ink rectangles did, and unlike a canvas it prints and it reads aloud.

    Under twenty years is not a silence, it is two adjacent decades.
    """
    years = sorted(int(k) for k in (decades or {}) if str(k).isdigit())
    if len(years) < 2:
        return None
    a, b = max(zip(years, years[1:]), key=lambda p: p[1] - p[0])
    return {"from": a, "to": b, "years": b - a} if b - a >= 20 else None


def decade_index(per_decade, total: int, span=None) -> dict:
    """One record's entries in ten-year slices, with the residue counted.

    WHY THIS IS COMPUTED AND NOT STORED. The person page used to print this run
    from a snapshot the person-splitter had written beside its candidacy. The
    snapshot aged: Hugh le Despenser's read 1230s..1470s summing to 3,733 while
    the page's own total said 3,032, it showed 59 entries in a decade the
    corpus now holds none in, and the sentence beside it claimed 3,628 entries
    fell after a death bound the whole record has only 3,032 entries to draw
    on. A reader who adds a run of decades up must get the number printed at
    the top of the page, so the run is measured from the same live series the
    rest of the page counts from (`person_summary`/`place_summary`
    `per_decade`) and nothing is queried twice.

    WHY THE RESIDUE IS NAMED RATHER THAN DROPPED. `span` is `reign_span`: a
    year outside every reign the corpus holds is a misread numeral, and setting
    "1050s" in a run of a man's decades turns an OCR slip into a claim about
    his life. Those entries are counted and named instead of deleted, which is
    this project's rule for any reading it doubts, and so are the undated. The
    three numbers add up to `total`, which is what makes the run checkable.

    Returns rows in year order (only decades that hold something; the gaps are
    what `silence` measures), plus `dated` / `unreadable` / `undated`.
    """
    lo, hi = span if span else (None, None)

    def readable(decade: int) -> bool:
        # Generous at the ends on purpose: the 1190s hold 1199, which is inside
        # the first reign, so the decade is readable even though most of it
        # falls before the corpus begins.
        return span is None or (decade + 9 >= lo and decade <= hi)

    rows, unreadable = [], 0
    for d in per_decade or []:
        try:
            key = int(d["key"])
        except (TypeError, ValueError):
            continue
        if readable(key):
            rows.append({"decade": key, "n": d["n"]})
        else:
            unreadable += d["n"]
    rows.sort(key=lambda r: r["decade"])
    dated = sum(r["n"] for r in rows)
    return {
        "rows": rows, "dated": dated, "unreadable": unreadable,
        # Whatever the two dated buckets do not account for has no year at all.
        "undated": max(0, (total or 0) - dated - unreadable),
        "total": total or 0,
        "silence": longest_silence({r["decade"]: r["n"] for r in rows}),
    }


def _series(conn, where_entry_ids: str, args):
    """Entries per year over an entry set, in year order."""
    rows = conn.execute(
        f"SELECT e.year AS key, COUNT(*) AS n FROM entries e"
        f" WHERE e.id IN ({where_entry_ids}) AND e.year IS NOT NULL"
        f" GROUP BY key ORDER BY key", args).fetchall()
    return [{"key": r["key"], "n": r["n"]} for r in rows]


def _decades(per_year):
    """The decade series, summed from the year series rather than asked for.

    A decade is a fact about the years already counted, so a second GROUP BY
    over the same rows can only re-derive what the first one knows. On
    /place/westminster (183k entries) that second query measured 0.42s of the
    page's 6.7s, and person pages paid it too. Same numbers, one scan.

    Integer decades, so this matches SQLite's old `(e.year/10)*10` exactly:
    both floor, and every year in a corpus of royal calendars is positive.
    """
    out: dict[int, int] = {}
    for r in per_year:
        try:
            key = (int(r["key"]) // 10) * 10
        except (TypeError, ValueError):
            continue
        out[key] = out.get(key, 0) + r["n"]
    return [{"key": k, "n": out[k]} for k in sorted(out)]


def _act_breakdown(conn, where_entry_ids: str, args):
    """How many entries do what, and how many acts that is.

    TWO NUMBERS, BECAUSE THE QUESTION HAS TWO ANSWERS AND A CHIP CAN ONLY
    LINK TO ONE. `entry_items` is one row per ACT, and an entry can hold
    several: /person/hugh-le-despenser's "Writ" chip read 726 and opened a
    page of 159 entries, because 726 was the writs and 159 the entries with
    a writ in them. The chip's own macro promises "each chip's number is the
    length of the list it opens", and `?type=writ` filters entries.

    So `n` is entries, which is what a chip and a comparison table state,
    and `n_items` is acts, which is what a total called "acts" sums.
    """
    rows = conn.execute(
        f"SELECT item_type AS t, COUNT(DISTINCT entry_id) AS n,"
        f" COUNT(*) AS n_items FROM entry_items"
        f" WHERE entry_id IN ({where_entry_ids})"
        f" GROUP BY item_type ORDER BY n DESC", args).fetchall()
    return [{"type": r["t"], "n": r["n"], "n_items": r["n_items"]}
            for r in rows]


def person_summary(conn: sqlite3.Connection, person_id: int,
                   date_from: str | None = None,
                   date_to: str | None = None) -> dict:
    """Everything the profile page needs, optionally restricted to a date
    window (so a same-named father and son can be told apart)."""
    where = ["ep.person_id = ?"]
    args: list = [person_id]
    if date_from:
        where.append("e.entry_date >= ?")
        args.append(date_from)
    if date_to:
        where.append("e.entry_date <= ?")
        args.append(date_to)
    # THE CANONICAL FILTER, which every other count of this person's entries
    # applies and this one did not. A duplicate scan and a twice-enrolled
    # writ are collapsed at view time -- the profile heads its list with
    # 2,325 for Hugh le Despenser -- so a chip built on this set promised
    # 912 entries at Westminster and opened a page of 625. Fidelity to the
    # rolls means never DELETING a second reading; it also means not
    # counting it twice.
    where.append(canonical_sql(conn, "e"))
    base = (" FROM entry_persons ep JOIN entries e ON e.id = ep.entry_id"
            " WHERE " + " AND ".join(where))
    ids_sql = "SELECT e.id" + base
    totals = conn.execute(
        "SELECT COUNT(DISTINCT e.id) AS entries, MIN(e.entry_date) AS dmin,"
        " MAX(e.entry_date) AS dmax" + base, args).fetchone()
    acts_by_type = _act_breakdown(conn, ids_sql, args)
    # The act total is the breakdown summed. Every entry_items row falls in
    # exactly one GROUP BY bucket (a NULL item_type is its own), so asking
    # SQLite to COUNT(*) the same rows a second time re-reads them for a
    # number Python already holds.
    n_acts = sum(r["n_items"] for r in acts_by_type)
    locations = conn.execute(
        f"SELECT l.slug, l.canonical_name AS name, l.county, l.latitude AS lat,"
        f" l.longitude AS lon, COUNT(*) AS n FROM entries e"
        + place_join_sql(conn) +
        f" WHERE e.id IN ({ids_sql}) GROUP BY l.id ORDER BY n DESC LIMIT 20",
        args).fetchall()
    co_people = conn.execute(
        f"SELECT p.slug, p.canonical_name AS name, p.status, p.name_inferred,"
        f" COUNT(*) AS n FROM entry_persons ep2"
        f" JOIN persons p ON p.id = ep2.person_id"
        f" WHERE ep2.entry_id IN ({ids_sql}) AND ep2.person_id <> ?"
        f" GROUP BY p.id ORDER BY n DESC LIMIT 15", args + [person_id]).fetchall()
    # co_people is the 15 most often beside this one, so its length answers
    # "how many did we print", never "how many stand beside them". The counts
    # bar was printing its own cap, 15, as though it were the total; the same
    # trap place_summary already fixed for people_total. Counted, so the cell
    # is a real count and the list can say it is the first fifteen of it.
    n_co = conn.execute(
        f"SELECT COUNT(DISTINCT ep2.person_id) AS n FROM entry_persons ep2"
        f" WHERE ep2.entry_id IN ({ids_sql}) AND ep2.person_id <> ?",
        args + [person_id]).fetchone()["n"]
    # locations is the 20 most named and the page prints twelve of those, so
    # neither length is an answer to "how many places do these entries name".
    # Hugh le Despenser's name 297. Counted, so the list can say it is cut and
    # offer the rest, the same trap co_people_total already fixed.
    n_loc = conn.execute(
        f"SELECT COUNT(DISTINCT e.location_id) AS n FROM entries e"
        f" WHERE e.id IN ({ids_sql}) AND e.location_id IS NOT NULL",
        args).fetchone()["n"]
    per_year = _series(conn, ids_sql, args)
    return {
        "entries": totals["entries"], "acts": n_acts,
        "date_min": totals["dmin"], "date_max": totals["dmax"],
        "per_year": per_year,
        "per_decade": _decades(per_year),
        "acts_by_type": acts_by_type,
        "locations": [dict(r) for r in locations],
        "locations_total": n_loc,
        "geo": [dict(r) for r in locations if r["lat"] is not None],
        "co_people": [dict(r) for r in co_people],
        "co_people_total": n_co,
    }


def place_summary(conn: sqlite3.Connection, location_id: int,
                  corpus_n: int = 0) -> dict:
    """Everything /place/<slug> says about a place, from three passes.

    Westminster carries a third of the corpus (183k of 580k entries), so any
    query here is paid 183,000 times over and the page was running ten of
    them: measured 6.7s of SQL, against 0.13s for /browse on the same box.
    Six of the ten asked the same rows the same question in different words.
    Everything below is still a real count, summed from a real GROUP BY.

    `corpus_n` (entry_count(conn)) is what turns raw co-occurrence into lift,
    so the distinctive-people list comes out of the same pass as the most-named
    one. Passing 0 asks for no lift and returns `associated` empty.
    """
    ids_sql = "SELECT id FROM entries WHERE location_id = ?"
    args = [location_id]
    # ONE pass answers four questions that were four separate walks of this
    # place's entries: how many, first and last date, the run of years, and
    # the split by roll series. Grouping by (year, roll_type_id) gives ~500
    # rows for even the largest place and every figure below sums from them.
    # Measured on Westminster: 0.30 + 0.40 + 0.42 + 0.39 = 1.51s before,
    # 0.44s now, with all four answers verified identical.
    grid = conn.execute(
        "SELECT e.year AS year, e.roll_type_id AS rt, COUNT(*) AS n,"
        " MIN(e.entry_date) AS dmin, MAX(e.entry_date) AS dmax"
        " FROM entries e WHERE e.location_id = ?"
        " GROUP BY e.year, e.roll_type_id", args).fetchall()
    n_entries = sum(r["n"] for r in grid)
    dmin = min((r["dmin"] for r in grid if r["dmin"]), default=None)
    dmax = max((r["dmax"] for r in grid if r["dmax"]), default=None)
    years: dict[int, int] = {}
    by_roll: dict[int, int] = {}
    for r in grid:
        if r["year"] is not None:           # per_year excluded undated entries
            years[r["year"]] = years.get(r["year"], 0) + r["n"]
        if r["rt"] is not None:             # ... and rolls was an INNER JOIN
            by_roll[r["rt"]] = by_roll.get(r["rt"], 0) + r["n"]
    per_year = [{"key": y, "n": years[y]} for y in sorted(years)]
    roll_names = {r["id"]: r["name"]
                  for r in conn.execute("SELECT id, name FROM roll_types")}
    rolls = sorted(({"roll": roll_names[rid], "n": n}
                    for rid, n in by_roll.items() if rid in roll_names),
                   key=lambda d: -d["n"])
    acts_by_type = _act_breakdown(conn, ids_sql, args)
    n_acts = sum(r["n_items"] for r in acts_by_type)   # see person_summary
    # People: one grouped pass, not three. top_people is the 15 most named, so
    # its length answers "how many did we print", never "how many are named
    # here" (Westminster names 109,324), and the lift list beside it is a
    # third question about the same rows. See people_in_entries.
    people = people_in_entries(conn, "e.location_id = ?", args,
                               scope_n=n_entries, corpus_n=corpus_n, top_n=15)
    return {
        "entries": n_entries, "acts": n_acts,
        "date_min": dmin, "date_max": dmax,
        "per_year": per_year,
        "per_decade": _decades(per_year),
        "acts_by_type": acts_by_type,
        "top_people": people["top"],
        "people_total": people["total"],
        "associated": people["associated"],
        "rolls": rolls,
    }


import difflib as _difflib

try:
    from etl.persons import FORENAMES as _FORENAMES
    _FORE_LC = {f.lower() for f in _FORENAMES}
except Exception:  # pragma: no cover
    _FORE_LC = set()


# One implementation of "how many leading letters do these share", in
# etl.familymerge beside the rules that use it. This file had its own.
from etl.familymerge import shared_prefix as _shared_prefix  # noqa: E402


def _name_match(target: str, cand: str) -> float | None:
    """Score how likely two surnames/place-names are spelling variants of one
    name, or None if not a credible match. Compares the actual strings (not the
    lossy phonetic key): a real shared prefix or a high edit-similarity, which
    pairs Molis↔Molyns and Notingham↔Nottingham while rejecting Molis↔Lacy."""
    return name_match_folded(fold_name(target), fold_name(cand))


def name_match_folded(t: str, c: str) -> float | None:
    """`_name_match` for names that are ALREADY folded.

    Same rules, same answers; the only difference is who folds. A caller
    comparing every pair inside a bucket folds each name once and calls this,
    where calling `_name_match` folds both names again on every pair:
    /admin/family-suggestions walks 6,707,369 pairs over 100,204 families, so
    it was doing 13.4 million folds of 100,204 distinct strings and taking
    167 seconds. One implementation of the rules, two doors into it.
    """
    if len(t) < 3 or len(c) < 3 or t == c or c in _FORE_LC:
        return None
    if t[0] != c[0]:                      # variants almost always share letter 1
        return None
    # DIFFLIB ONLY WHERE IT COULD CHANGE THE ANSWER.
    #
    # This function is called once per candidate family, and
    # `similar_families` now hands it only candidates that share letter 1 --
    # which means every one of them used to reach SequenceMatcher, and
    # SequenceMatcher was the whole cost: 57,396 find_longest_match calls per
    # four requests, 670 ms of a family page.
    #
    # There are exactly two ways below to accept a pair: a shared prefix of
    # three, or a ratio of 0.82. The prefix is a character loop and costs
    # almost nothing, so it goes first. And a ratio of 0.82 has a cheap
    # NECESSARY condition: ratio() is 2M/T where M is the matched character
    # count and T the combined length, and M can never exceed the shorter
    # string, so ratio <= 2*min(lt,lc)/(lt+lc). When that ceiling is already
    # under the threshold, no amount of matching can reach it.
    #
    # So a pair with a short shared prefix AND mismatched lengths is rejected
    # without difflib, which is most pairs: "burgh" against "bradenestoke"
    # cannot score 0.82 and does not need measuring to prove it. Identical
    # results by construction -- the bound is an inequality, not a heuristic.
    pre = _shared_prefix(t, c)
    if pre < 3:
        lt, lc = len(t), len(c)
        if 2 * min(lt, lc) < 0.82 * (lt + lc):
            return None
    ratio = _difflib.SequenceMatcher(None, t, c).ratio()
    if pre >= 3 or ratio >= 0.82:
        return max(ratio, pre / max(len(t), len(c)))
    return None


def same_name(target: str, cand: str) -> bool:
    """Whether two surnames are one name, spelled the same way or differently.

    _name_match answers a different question, "is this a DIFFERENT family worth
    suggesting", so on its own it reports an identical pair as no match at all.
    Callers asking "is Burgherssh really Barton" need both cases folded in.
    """
    if not target or not cand:
        return False
    if fold_name(target) == fold_name(cand):
        return True
    return _name_match(target, cand) is not None


def family_label_index(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Every surname_key in the corpus, with its member count and its best-
    attested spelling (the surname with the most entries among persons who
    carry it): the candidate list similar_families compares a family
    against. This is the SAME list on every call, regardless of which family
    is being viewed: 79,019 rows on the served corpus, ~1.3-1.5s (a
    correlated subquery runs once per surname_key to pick its label). A
    single-pass rewrite (window functions) was tried and measured SLOWER
    (2.0-2.8s: SQLite sorts the whole persons table once instead of doing
    79,019 tiny in-group sorts, and loses here because the average family
    has under 4 members); worth recording so it isn't retried. Since the
    result does not depend on the request, app.py caches it keyed on the
    corpus file's mtime (the same pattern /coverage uses), so this runs
    once per corpus per worker rather than once per /family/* request."""
    return conn.execute(
        "SELECT surname_key, COUNT(*) AS n,"
        " (SELECT surname FROM persons p2 WHERE p2.surname_key = p.surname_key"
        "  AND surname IS NOT NULL AND surname <> '' ORDER BY entry_count DESC"
        "  LIMIT 1) AS label"
        " FROM persons p WHERE surname_key IS NOT NULL AND surname_key <> ''"
        " GROUP BY surname_key").fetchall()


# The family label index, bucketed by the first letter of its folded label.
# One entry, not a dict of every list ever seen: there is only one live
# corpus, so there is only one index to bucket, and keying on the list's
# IDENTITY means a rebuild (new corpus, or a caller passing a fresh fetch)
# is noticed without a flag to maintain.
_INITIALS: dict = {"of": None, "buckets": {}}


def _candidates_by_initial(rows, base: str) -> list:
    """The families whose label could be a variant of `base`.

    Pre-filters on the two cheap tests _name_match applies before it reaches
    difflib -- same first folded letter, at least three characters -- so the
    caller's loop sees only rows that might score. It applies no judgement of
    its own: _name_match still decides every match, and a row this returns
    can still be rejected.
    """
    if _INITIALS["of"] is not rows:
        buckets: dict = {}
        for r in rows:
            label = r["label"]
            if not label:
                continue
            folded = fold_name(label)
            if len(folded) < 3:           # _name_match rejects these anyway
                continue
            buckets.setdefault(folded[0], []).append(r)
        _INITIALS["of"], _INITIALS["buckets"] = rows, buckets
    folded_base = fold_name(base or "")
    if len(folded_base) < 3:              # _name_match would reject the target
        return []
    return _INITIALS["buckets"].get(folded_base[0], [])


def similar_families(conn: sqlite3.Connection, surname_key: str,
                     surname: str | None = None, limit: int = 8,
                     index: list[sqlite3.Row] | None = None) -> list[dict]:
    """Families whose *surname spelling* is close to this one but kept separate
    (Molis/Molyns, Warenna/Warenne). Suggestion only, never auto-merged; even
    genuine look-alikes (Clare/Claver) are shown for a human to judge.

    `index` lets a caller pass a pre-fetched (and possibly cached)
    `family_label_index(conn)`; omit it to fetch fresh (what every existing
    caller and test does; behaviour is unchanged either way)."""
    if not surname_key:
        return []
    rows = index if index is not None else family_label_index(conn)
    base = surname or surname_key
    out = []
    # ONLY THE CANDIDATES THAT COULD MATCH, which _name_match already decides
    # for us: its second test is `if t[0] != c[0]: return None` -- "variants
    # almost always share letter 1". Every family whose folded label starts
    # with another letter is therefore a guaranteed miss, and this loop was
    # walking all 100,204 of them to discover that, calling fold_name on each
    # and difflib on the near ones.
    #
    # Measured on the served corpus: _name_match ran 100,203 times PER
    # REQUEST and similar_families was 670 ms of a 529 ms median family page
    # (the two overlap because the page also waits on SQL) -- 356 ms of
    # Python on a family with two members, which is not per-member work and
    # was the whole reason to look.
    #
    # Bucketing by that first folded letter gives the IDENTICAL result set:
    # the bucket holds exactly the rows _name_match would not reject on
    # letter 1 or on length, and _name_match still makes every decision. The
    # biggest bucket is B with 11,272 families, so the worst case is a ninth
    # of the work and the median case far less.
    for r in _candidates_by_initial(rows, base):
        if r["surname_key"] == surname_key:
            continue
        label = r["label"]
        if not label:
            continue
        score = _name_match(base, label)
        if score is not None:
            out.append({"key": r["surname_key"], "label": label,
                        "members": r["n"], "score": round(score, 3)})

    # Editor-verified cross-references from the printed General Indexes
    # ("Boun. See Bohun.") outrank any string similarity, including pairs no
    # phonetic key connects. The table is an optional enrichment.
    try:
        # CARRY THE NAME THE INDEX PRINTED, not only the key it folds to.
        # A cross-reference names one name -- "March. See Mortuo Mari" --
        # but the key it folds to holds a whole phonetic bucket, and this
        # query used to throw the name away and leave the caller to guess
        # it back from the commonest surname in that bucket. SQLite returns
        # the other columns of the MAX(n_seen) row, so other_name is the
        # name as printed on the best-corroborated printing of the bridge.
        xrows = conn.execute(
            "SELECT CASE WHEN source_key = ? THEN target_key"
            " ELSE source_key END AS other_key, MAX(n_seen) AS n_seen,"
            " CASE WHEN source_key = ? THEN target_name"
            " ELSE source_name END AS other_name"
            " FROM name_xrefs WHERE ? IN (source_key, target_key)"
            " GROUP BY other_key",
            (surname_key, surname_key, surname_key)).fetchall()
    except sqlite3.OperationalError:        # table absent in older builds
        xrows = []
    for x in xrows:
        ok = x["other_key"]
        if not ok or ok == surname_key:
            continue
        fam = conn.execute(
            "SELECT COUNT(*) AS n, (SELECT surname FROM persons p2"
            " WHERE p2.surname_key = p.surname_key AND surname IS NOT NULL"
            " AND surname <> '' ORDER BY entry_count DESC LIMIT 1) AS label"
            " FROM persons p WHERE surname_key = ?", (ok,)).fetchone()
        if not fam or not fam["n"] or not fam["label"]:
            continue        # cross-ref points outside the extracted families
        # Spelling variants of one surname share their first letter (the same
        # rule _name_match uses). This drops the index's place and title
        # cross-refs (Hereford/Essex -> Bohun, Hamme -> Hamme Lacy) while
        # keeping true variants (Boun -> Bohun, Salvagius -> Sauvage).
        if fold_name(fam["label"])[:1] != fold_name(base)[:1]:
            continue
        # WHETHER THIS IS STRONG ENOUGH TO COMBINE IS NOT DECIDED HERE
        # ANY MORE. It used to be this line:
        #
        #   strong = (n_seen >= 3 or _shared_prefix(nb, nc) >= 4
        #             or ratio >= 0.82)
        #
        # three tests of the evidence, one file away from the two
        # refusals in web/routes/family.py that could overrule them and
        # three files away from the ledger. etl.familymerge.verdict owns
        # the whole ordered list now; this function's job is finding
        # candidates and saying what is true of them. The same three
        # tests run, with the same constants, on the same two folded
        # names: what changed is where they live.
        n_seen = x["n_seen"] or 1
        hit = next((o for o in out if o["key"] == ok), None)
        if hit:
            hit["score"] = 1.0
            hit["via"] = "index"
            hit["n_seen"] = n_seen
            hit["index_name"] = x["other_name"]
        else:
            out.append({"key": ok, "label": fam["label"], "members": fam["n"],
                        "score": 1.0, "via": "index", "n_seen": n_seen,
                        "index_name": x["other_name"]})

    out.sort(key=lambda x: (-x["score"], -x["members"]))
    return out[:limit]


def _node(pid, slug, name, group, center=False):
    return {"id": pid, "slug": slug, "name": name, "group": group,
            "center": center}


def person_network(conn: sqlite3.Connection, person, max_cooccur: int = 14) -> dict:
    """Ego network for one person: typed family/relationship edges plus
    'appears-with' co-occurrence edges. Family-key matches are flagged so the
    front end can colour kin distinctly (people can belong to several families,
    so this is per-edge, not per-node)."""
    pid = person["id"]
    skey = person["surname_key"] if "surname_key" in person.keys() else None
    nodes: dict[int, dict] = {pid: _node(pid, person["slug"],
                                         person["canonical_name"],
                                         "self", center=True)}
    edges: list[dict] = []

    def ensure(p_id, slug, name, this_skey):
        if p_id not in nodes:
            grp = "family" if (skey and this_skey == skey) else "person"
            nodes[p_id] = _node(p_id, slug, name, grp)

    # explicit relationships (both directions), resolved to known persons
    for r in conn.execute(
            "SELECT pr.role, pr.event_type, pr.confidence, pr.uncertain,"
            " p.id, p.slug, p.canonical_name AS name, p.surname_key"
            " FROM person_relationships pr JOIN persons p"
            " ON p.id = pr.related_person_id"
            " WHERE pr.person_id = ? AND pr.related_person_id IS NOT NULL"
            " UNION"
            " SELECT pr.role, pr.event_type, pr.confidence, pr.uncertain,"
            " p.id, p.slug, p.canonical_name AS name, p.surname_key"
            " FROM person_relationships pr JOIN persons p ON p.id = pr.person_id"
            " WHERE pr.related_person_id = ?", (pid, pid)).fetchall():
        if r["id"] == pid:
            continue
        ensure(r["id"], r["slug"], r["name"], r["surname_key"])
        edges.append({"source": pid, "target": r["id"],
                      "kind": "event" if r["event_type"] else "kin",
                      "label": r["event_type"] or r["role"],
                      "uncertain": bool(r["uncertain"])})
    # co-occurrence (named in the same entries)
    ids_sql = ("SELECT entry_id FROM entry_persons WHERE person_id = ?")
    for r in conn.execute(
            f"SELECT p.id, p.slug, p.canonical_name AS name, p.surname_key,"
            f" COUNT(*) AS n FROM entry_persons ep JOIN persons p"
            f" ON p.id = ep.person_id WHERE ep.entry_id IN ({ids_sql})"
            f" AND ep.person_id <> ? GROUP BY p.id ORDER BY n DESC LIMIT ?",
            (pid, pid, max_cooccur)).fetchall():
        ensure(r["id"], r["slug"], r["name"], r["surname_key"])
        # don't duplicate an existing kin edge; mark co-occur only if new
        if not any(e["target"] == r["id"] or e["source"] == r["id"] for e in edges):
            edges.append({"source": pid, "target": r["id"], "kind": "cooccur",
                          "label": f"{r['n']}×", "weight": r["n"]})
    return {"nodes": list(nodes.values()), "edges": edges}


def family_network(conn: sqlite3.Connection, surname_key: str,
                   max_members: int = 30) -> dict:
    """Network of a family: members as nodes, kin edges among them, and a light
    sketch of who they each appear with most."""
    members = conn.execute(
        "SELECT id, slug, canonical_name AS name, name_inferred FROM persons"
        " WHERE surname_key = ? ORDER BY entry_count DESC LIMIT ?",
        (surname_key, max_members)).fetchall()
    ids = {m["id"] for m in members}
    nodes = {m["id"]: _node(m["id"], m["slug"], m["name"],
                            "inferred" if m["name_inferred"] else "family")
             for m in members}
    edges = []
    if ids:
        ph = ",".join("?" for _ in ids)
        for r in conn.execute(
                f"SELECT person_id, related_person_id, role, event_type, uncertain"
                f" FROM person_relationships WHERE person_id IN ({ph})"
                f" AND related_person_id IN ({ph})",
                list(ids) + list(ids)).fetchall():
            if r["person_id"] != r["related_person_id"]:
                edges.append({"source": r["person_id"],
                              "target": r["related_person_id"],
                              "kind": "event" if r["event_type"] else "kin",
                              "label": r["event_type"] or r["role"],
                              "uncertain": bool(r["uncertain"])})
    return {"nodes": list(nodes.values()), "edges": edges}


def people_in_entries(conn: sqlite3.Connection, where_entries: str, args, *,
                      scope_n: int, corpus_n: int,
                      exclude_person: int | None = None, min_count: int = 3,
                      limit: int = 8, top_n: int = 0) -> dict:
    """Everything a page says about the people named in a set of entries, from
    ONE grouped pass. Returns {total, top, associated}:

      total       how many distinct people the entries name (a real count)
      top         the `top_n` most often named (empty unless asked for)
      associated  the `limit` most DISTINCTIVE, by lift (see below)

    Raw counts surface the same ubiquitous royal clerks on every page, so
    `associated` ranks each person by LIFT: their rate inside this set against
    their corpus-wide rate ((here/scope) / (entry_count/corpus)). `min_count`
    keeps one-off rare names off the top. Ranking needs a real count for every
    person in scope, so none of these three numbers is a LIMIT dressed up as a
    total.

    WHY ONE PASS. All three are the same GROUP BY over the same rows, and the
    place page ran it three times: on /place/westminster (183k entries, 528k
    entry_persons rows) that measured 1.86s (most-named) + 0.45s (distinct
    count) + 1.72s (lift) = 4.03s of a 6.7s page. Materialising the grouped
    counts once and answering all three from it: 0.64s.

    WHY THE persons JOIN IS LATE. Grouping `entry_persons JOIN persons` made
    SQLite do a rowid lookup into persons for all 528k rows before grouping
    them into 109k. Grouping on ep.person_id alone runs off covering indexes
    (measured 0.54s against 1.94s), and persons is then joined only for the
    rows that survive: 15 for `top`, and the 31,388 above `min_count` that lift
    must rank (0.13s), rather than half a million.

    A denormalized entry_persons.location_id + index would let SQLite walk
    pre-grouped instead, but was considered and rejected: location_id is not
    stable once entry_persons exists for an entry (etl.placelink --apply
    reassigns it on re-ingest, and etl.geofill's merge passes update it on the
    live served DB "by hand", both unordered against entry_persons' 7 own write
    sites), so a copy of it would be exactly the kind of derived value that has
    gone stale on this project before.
    """
    if not scope_n or not corpus_n:
        return {"total": 0, "top": [], "associated": []}
    exclude_sql = " AND ep.person_id <> ?" if exclude_person else ""
    exclude_args = (exclude_person,) if exclude_person else ()
    # MATERIALIZED, not merely CTE'd: without it SQLite inlines `g` into each
    # branch below and re-runs the whole grouped pass once per branch, which
    # is the cost this function exists to stop paying.
    sql = [
        f"WITH g AS MATERIALIZED (SELECT ep.person_id AS pid, COUNT(*) AS here"
        f" FROM entries e JOIN entry_persons ep ON ep.entry_id = e.id"
        f" WHERE {where_entries}{exclude_sql} GROUP BY ep.person_id)"
        f" SELECT 'n' AS kind, COUNT(*) AS here, NULL AS slug, NULL AS name,"
        f" NULL AS status, NULL AS name_inferred, NULL AS total, NULL AS lift"
        f" FROM g"]
    params: list = [*args, *exclude_args]
    if top_n:
        # ORDER/LIMIT first, join persons after: 15 lookups, not 109,324.
        # `pid` breaks ties. Neither this nor the query it replaces had any
        # tie-break, and York's 15th and 16th most-named are both on 101, so
        # which of the two the page printed was down to scan order and could
        # change under the reader between builds.
        sql.append(
            " UNION ALL SELECT * FROM (SELECT 'top', t.here, p.slug,"
            " p.canonical_name, p.status, p.name_inferred,"
            " MAX(COALESCE(p.entry_count, 0), t.here), NULL"
            " FROM (SELECT * FROM g ORDER BY here DESC, pid LIMIT ?) t"
            " JOIN persons p ON p.id = t.pid ORDER BY t.here DESC, t.pid)")
        params.append(top_n)
    # Rank by the ROUNDED lift, same as the old Python (it rounded before
    # sorting): raw lift has near-ties (dozens of people at 2.95..3.04) that
    # the display collapses to one figure, "3.0", and the tie-break below
    # that (here DESC) is only meaningful once ties are figured the same way.
    sql.append(
        " UNION ALL SELECT * FROM (SELECT 'lift', c.here, c.slug, c.name,"
        " NULL, NULL, c.total, c.lift FROM"
        " (SELECT t.here AS here, p.slug AS slug, p.canonical_name AS name,"
        "  MAX(COALESCE(p.entry_count, 0), t.here) AS total,"
        "  ROUND((CAST(t.here AS REAL) / ?)"
        "   / (CAST(MAX(COALESCE(p.entry_count, 0), t.here) AS REAL) / ?), 1)"
        "   AS lift"
        "  FROM (SELECT * FROM g WHERE here >= ?) t"
        "  JOIN persons p ON p.id = t.pid) c"
        " ORDER BY c.lift DESC, c.here DESC, c.slug LIMIT ?)")
    params += [scope_n, corpus_n, min_count, limit]
    out: dict = {"total": 0, "top": [], "associated": []}
    for r in conn.execute("".join(sql), params):
        if r["kind"] == "n":
            out["total"] = r["here"]
        elif r["kind"] == "top":
            out["top"].append({"slug": r["slug"], "name": r["name"],
                               "status": r["status"],
                               "name_inferred": r["name_inferred"],
                               "n": r["here"]})
        else:
            out["associated"].append({"slug": r["slug"], "name": r["name"],
                                      "here": r["here"], "total": r["total"],
                                      "lift": r["lift"]})
    return out


def associated_people(conn: sqlite3.Connection, where_entries: str, args,
                      scope_n: int, corpus_n: int, exclude_person: int | None = None,
                      min_count: int = 3, limit: int = 8) -> list[dict]:
    """The people most DISTINCTIVELY named in a set of entries, on its own.
    Pages that also want the most-named and the distinct total should call
    people_in_entries once instead of this three times."""
    return people_in_entries(
        conn, where_entries, args, scope_n=scope_n, corpus_n=corpus_n,
        exclude_person=exclude_person, min_count=min_count,
        limit=limit)["associated"]


def reign_span(conn) -> tuple[int, int] | None:
    """The years the reigns in this corpus cover, from the reigns themselves.

    Not a constant and not the advertised span: the monarchs table is the one
    place that says which reigns are here, so a corpus that gains Henry VIII
    widens this by itself.
    """
    try:
        row = conn.execute(
            "SELECT MIN(reign_start) AS a, MAX(reign_end) AS b FROM monarchs"
            " WHERE reign_start IS NOT NULL AND reign_end IS NOT NULL"
        ).fetchone()
    except sqlite3.OperationalError:
        return None
    if not row or not row["a"] or not row["b"]:
        return None
    try:
        return int(str(row["a"])[:4]), int(str(row["b"])[:4])
    except ValueError:
        return None


def readable_span(first, last, span):
    """A pair of attested dates with any unreadable end taken off.

    An office row read "Justice of North Wales, 1025 to 1330". 1025 is a
    misread numeral on one entry, and printing it turned a machine's slip into
    a claim about a man. A date outside every reign the corpus holds cannot
    have been enrolled under any of them, so it is dropped rather than shown,
    and the row says what is left: "before 1330" is true, "1025" is not.

    Returns (first, last, dropped) where `dropped` counts the ends removed, so
    the caller can word what is left instead of quietly showing a half span.
    """
    if not span:
        return first, last, 0
    lo, hi = span

    def ok(d):
        s = (d or "")[:4]
        return s.isdigit() and lo <= int(s) <= hi

    a, b = (first if ok(first) else None), (last if ok(last) else None)
    dropped = (1 if first and not a else 0) + (1 if last and not b else 0)
    return a, b, dropped


def span_timeline(rows, first="first_date", last="last_date", label="label",
                  min_rows: int = 2) -> dict | None:
    """Dated spans as rows: when, what, how many entries, and what they overlap.

    An office's holders, a person's titles, a place's occupants: all the same
    shape, so they share one layout instead of three. Returns None when there
    is too little to be worth setting out, and never invents an endpoint: a
    holder attested inside one year has one year, not a tenure.

    This used to return percentages for a bar chart and does not any more. The
    owner asked twice: "the bars just look bad", and they were carrying almost
    nothing, since a span inside one year drew as a 4px tick and most rows
    stand for one or two entries. What the shared axis alone could show, that
    two rows overlap, is now a fact ON the row (`overlaps`) that the caller can
    put in words, and the years are printed rather than plotted.

    A row stands for a set of entries, so a caller that can say where those
    entries are gives it a `row_href`. The row label carries no link of its
    own: callers pair this with a list that already links every name in it.
    """
    dated = [r for r in rows if (r.get(first) or "")[:4].isdigit()]
    if len(dated) < min_rows:
        return None

    def y(v, fallback):
        s = (v or "")[:4]
        return int(s) if s.isdigit() else fallback

    spans = []
    for r in dated:
        a = y(r[first], 0)
        spans.append((a, max(a, y(r.get(last), a))))
    bars = []
    for i, (r, (a, b)) in enumerate(zip(dated, spans)):
        # An overlap is with ANY other row, not only the one printed above:
        # a holder attested 1290 to 1300 overlaps one attested 1295 whether or
        # not a third sits between them.
        bars.append({
            "label": r.get(label) or "",
            "row_href": r.get("row_href"),
            "from": a, "to": b,
            "one_year": b == a,
            "overlaps": any(a <= d and c <= b
                            for j, (c, d) in enumerate(spans) if j != i),
            "n": r.get("n"),
        })
    return {"from": min(a for a, _b in spans), "to": max(b for _a, b in spans),
            "bars": bars,
            "linked": any(b["row_href"] for b in bars),
            "undated": len(rows) - len(dated)}


def worth_marking(n: int, total: int) -> bool:
    """Is a note on `n` of `total` rows a finding, or is it wallpaper?

    A NOTE ON A ROW HAS TO BE THE EXCEPTION. Nine rows of "held across the same
    years as another" out of eleven is not a finding: the reader skims past the
    two rows it was meant to single out. Where the flag is the rule rather than
    the exception the caller says it once, with the count, which is the more
    useful sentence anyway.

    Named here because three lists now share it (an office's holders, a
    person's offices, a family's members) and the test was written out twice
    before this existed.
    """
    return 0 < n * 2 <= total


def office_family(conn, merges: dict, slug: str) -> list:
    """Every office id that IS the office this slug names: the surviving one
    and every spelling settled onto it.

    One office and one link. A reader who follows "Earl of Pembroke" must be
    given the entries the rolls spell Penbruch and Pem as well, or the count
    beside the link is a count of something else -- which is the standing rule
    this project keeps about every number it prints.
    """
    row = conn.execute("SELECT id, canonical_name FROM offices WHERE slug = ?",
                       (slug,)).fetchone()
    if not row:
        return []
    # asked of a folded-away spelling, answer for the office it is a spelling
    # of: one office, one list, however a reader reached it
    head = merges.get((row["canonical_name"] or "").lower(),
                      (row["canonical_name"] or "").lower())
    names = [head] + [v for v, h in merges.items() if h == head]
    q = ",".join("?" * len(names))
    ids = {row["id"]} | {r[0] for r in conn.execute(
        f"SELECT id FROM offices WHERE LOWER(canonical_name) IN ({q})",
        tuple(names))}
    return sorted(ids)


def fold_offices(conn, rows: list, merges: dict, person_id: int) -> list:
    """One row per office, however the scanner spelled its place.

    The offices table is folded at build time; a corpus built before the last
    fold still carries the pieces, and this is where a reader meets them. It
    is the same decisions file either way, so the page and the build cannot
    disagree.

    The count is RE-COUNTED over the whole family from `office_holder_entries`
    rather than added up from the rows, because the rows carry a count of
    title MENTIONS and an entry can name a man's office twice: Laurence de
    Hastings reads 351 there and 295 entries in fact, and the number stands
    beside a link to those entries.
    """
    if not rows:
        return rows
    groups: dict = {}
    for r in rows:
        name = (r["canonical_name"] or "").lower()
        head = merges.get(name, name)
        g = groups.setdefault(head, {"rows": [], "ids": [], "spellings": [],
                                     "own": None})
        g["rows"].append(r)
        g["ids"].append(r["office_id"])
        if head == name:
            g["own"] = r
        else:
            g["spellings"].append(r["canonical_name"])
    out = []
    for head, g in groups.items():
        keep = g["own"]
        if keep is None:
            # this person is attested only under a folded-away spelling; the
            # row still belongs to the office that survives, so it is named
            # and linked as that one
            keep = conn.execute(
                "SELECT slug, canonical_name FROM offices"
                " WHERE LOWER(canonical_name) = ?", (head,)).fetchone()
            if keep is None:
                keep = g["rows"][0]         # nothing survives to fold onto
                g["spellings"] = [s for s in g["spellings"]
                                  if s != keep["canonical_name"]]
        row = {"slug": keep["slug"], "canonical_name": keep["canonical_name"],
               "spellings": sorted(set(g["spellings"])), "first_date": None,
               "last_date": None}
        for r in g["rows"]:
            for k, pick in (("first_date", min), ("last_date", max)):
                a, b = row[k], r[k]
                row[k] = pick(a, b) if a and b else (a or b)
        q = ",".join("?" * len(g["ids"]))
        # Counted through `entry_persons`, exactly as the page this links to
        # counts, and not off the junction alone: the office layer can tie a
        # man to an entry the person layer does not, and a row saying 51 over
        # a list of 47 is the count-is-a-real-count rule broken quietly.
        #
        # AND THROUGH etl.canonical, which is the half that was missing. The
        # chip for Earl of Winchester read 236 and opened a page that said
        # "175 of 2,325 entries, in this reading", because a duplicate scan
        # and a twice-enrolled writ are collapsed at view time everywhere
        # EXCEPT here. Going through entry_persons was the first half of this
        # fix; both halves are needed for the number to be the length of the
        # list it opens.
        row["entry_count"] = conn.execute(
            f"SELECT COUNT(DISTINCT e.id) FROM entry_persons ep"
            f" JOIN entries e ON e.id = ep.entry_id"
            f" WHERE ep.person_id = ? AND e.id IN (SELECT entry_id FROM"
            f" office_holder_entries WHERE office_id IN ({q})"
            f" AND person_id = ?) AND {canonical_sql(conn, 'e')}",
            (person_id, *g["ids"], person_id)).fetchone()[0]
        out.append(row)
    out.sort(key=lambda r: (r["first_date"] is None, r["first_date"] or "",
                            r["canonical_name"]))
    return out


def mark_overlaps(rows, first="first_date", last="last_date", key="slug"):
    """Which rows' dated spans run across another row's, and whether saying so
    row by row tells the reader anything.

    Two attestations across the same years usually mean one name standing for
    two men, and that is the ONE thing the retired shared axis showed which the
    words beside it did not. It is measured here rather than in two routes
    because both ends of the same relation print it: the office page (the
    holders of one office) and the person page (the offices of one holder) each
    kept their own copy of this idiom.

    Rows are keyed by `key`, which must be unique on the page. A label is not:
    two men can be written the same way, which is the very case this measures.

    Sets `row["overlaps"]`, and returns `{"n": how many, "dated": how many
    could have, "on_rows": bool}`.

    A NOTE ON A ROW HAS TO BE THE EXCEPTION. `on_rows` is False, and no row is
    marked, unless the overlapping rows are a minority: nine rows of "held
    across the same years as another" out of eleven is not a finding, it is
    wallpaper, and a reader skims past the two rows it was meant to single out.
    Where it is the rule rather than the exception the caller says it once,
    with the count, which is the more useful sentence anyway.

    A SPAN LONGER THAN A WORKING LIFE IS LEFT OUT of the measure altogether.
    `etl.titlelinks.MAX_TENURE_YEARS` is this project's own reading of such a
    row: it does not belong to one holder, it belongs to a person record that
    has swallowed a family. It overlaps everything by construction, so saying
    that it does tells a reader nothing they were not already told, in
    stronger words, by the conflation note at the top of the page. Laurence de
    Hastings held one earldom and one lordship and was warned that "2 of the 2
    dated offices here run across the same years as another".
    """
    from etl.titlelinks import MAX_TENURE_YEARS

    def a_life(r):
        a, b = (r[first] or "")[:4], (r.get(last) or "")[:4]
        return not (a.isdigit() and b.isdigit()
                    and int(b) - int(a) > MAX_TENURE_YEARS)

    tl = span_timeline([{"first_date": r[first], "last_date": r.get(last),
                         "row_href": r[key]} for r in rows if a_life(r)])
    bars = (tl or {}).get("bars") or []
    over = {b["row_href"]: b["overlaps"] for b in bars}
    n = sum(1 for v in over.values() if v)
    on_rows = worth_marking(n, len(bars))
    for r in rows:
        r["overlaps"] = on_rows and over.get(r[key], False)
    return {"n": n, "dated": len(bars), "on_rows": on_rows}


# ---------------------------------------------------------------------------
# The king's itinerary, read one stop at a time
#
# A chancery clerk wrote the issuing place in the margin of every writ, so the
# corpus holds where the great seal was on a given day, thousands of times
# over. Read in date order that is an itinerary: a sequence of stops, each with
# the dates it was attested, how many writs were sealed there, and how far and
# how long it was from the last one.
#
# The year-by-year animation this replaces drew a whole year at once, twelve
# circles sized by share with five overlapping labels and twelve crossing
# lines, and a reader could not tell which stop came first. A stop at a time
# can be read.

# A run at one seat continues while the next dated day there is within this
# many days. Beyond it the record has a hole, and two visits either side of a
# hole are two visits, not one long stay. Without this guard three writs at
# Lincoln in 1539, 1542 and 1582 read as a single stay of 15,707 days.
STAY_GAP_DAYS = 31

# We draw a line between two stops only when the datelines are this close.
# The page already uses a 60 day window for its "moves" explorer; a longer
# silence is a gap in what has been ingested, not a journey, and drawing it
# would be drawing a line the evidence does not support.
LEG_GAP_DAYS = 60

# Crow-flies km in a day at or above which no rider could have carried the
# seal. These legs are shown, not hidden: they are the honest evidence of our
# own wrong pins, our own date errors, and of the seal travelling without the
# king.
IMPOSSIBLE_KM_PER_DAY = 300

try:                                                    # pragma: no cover
    from etl.geofill import _NOT_IN_BRITAIN as _OVERSEAS_REGIONS
except Exception:                                       # pragma: no cover
    _OVERSEAS_REGIONS = frozenset({"Gascony", "France", "Italy",
                                   "Low Countries", "Papal court"})


def _hav_km(lat1, lon1, lat2, lon2) -> float:
    """Great-circle km between two points. Crow-flies, never travel time."""
    import math
    a1, o1, a2, o2 = map(math.radians, (lat1, lon1, lat2, lon2))
    h = (math.sin((a2 - a1) / 2) ** 2
         + math.cos(a1) * math.cos(a2) * math.sin((o2 - o1) / 2) ** 2)
    return 6371.0 * 2 * math.asin(math.sqrt(h))


def _days_between(a: str, b: str) -> int | None:
    """Whole days from date a to date b, or None if either will not parse.

    Julian-calendar arithmetic (etl.jdate), not datetime.date. entry_date is a
    Julian-calendar string (etl.jdate's own docstring, and etl.dates already
    uses it for the same reason). Julian and proleptic-Gregorian months are the
    same length everywhere except February in 1300, 1400 and 1500, which
    Julian's plain "every 4 years" rule keeps at 29 days and Gregorian's
    century exception does not. datetime.date does not merely reject
    1300-02-29, it silently undercounts by one day any pair straddling
    February of those three years: Jan 15 to Mar 15, 1300 comes back 59 days
    the Gregorian way and 60 the Julian way, and 60 is the one the calendar on
    the roll actually held. Three springs of the king's itinerary, not an edge
    case.
    """
    from etl.jdate import diff_days, is_valid, parse_iso
    try:
        ya, ma, da = parse_iso(a)
        yb, mb, db = parse_iso(b)
    except (ValueError, IndexError):
        return None
    if not (is_valid(ya, ma, da) and is_valid(yb, mb, db)):
        return None
    return diff_days(a, b)


def _realm(name: str | None, county: str | None) -> str:
    """Which landmass this place sits on, so a sea crossing can be named.

    Scotland and Wales are Britain. They share a coastline with England and a
    rider crossed no water to reach them, and calling Roxburgh overseas made
    the reader a promise about a boat that was never taken. Only Ireland and
    the continental realms are across water, and the set of those is the one
    etl.geofill already keeps, so the two cannot drift apart.

    Asked of the NAME first and the county second, because the county was
    often read off the very dot in question: Saintes is filed under Gascony
    and pinned in Birmingham, and only the name knows better.
    """
    import re
    try:
        from etl.geofill import FOREIGN_REGION
    except Exception:                                   # pragma: no cover
        FOREIGN_REGION = {}
    region = (FOREIGN_REGION.get(re.sub(r"[^a-z]", "", (name or "").lower()))
              or (county or ""))
    if region == "Ireland":
        return "Ireland"
    return "overseas" if region in _OVERSEAS_REGIONS else "Britain"


def pin_certainty(certainty, confidence, name=None, county=None,
                  source=None) -> str:
    """How sure we are of this pin, in one of the project's three words.

    The corpus writes `locations.geocoding_certainty` once etl.geofill's
    restate_certainty has run. Where it has not, the word is read back out of
    the number using that pass's own thresholds, so the two can never disagree,
    and the same pass's rule about places abroad is applied here too: a place
    the corpus files overseas whose dot came from a British gazetteer cannot be
    both, whatever number is beside it. Saintes carries confidence 0.9 and sits
    in Birmingham.
    """
    if certainty:
        return str(certainty)
    try:
        from etl.geofill import geocode_identifies_a_place
        if _realm(name, county) == "overseas" \
                and not geocode_identifies_a_place(source):
            return "uncertain"
    except Exception:                                   # pragma: no cover
        pass
    c = confidence or 0
    return "exact" if c >= 0.9 else "inferred" if c >= 0.6 else "uncertain"


def _gap_words(days: int | None) -> str:
    """A gap between two datelines, in words a reader can picture."""
    if days is None:
        return ""
    if days <= 0:
        return "the same day"
    if days == 1:
        return "the next day"
    if days < 7:
        return f"{days} days later"
    if days < 14:
        return "a week later" if days < 11 else "under a fortnight later"
    if days < 63:
        return f"{round(days / 7)} weeks later"
    return f"{round(days / 30.4)} months later"


def itinerary_years(conn: sqlite3.Connection) -> list[dict]:
    """Every year that has an itinerary to read, with how much is in it.

    Counted, not sampled, and bounded by the reigns the corpus actually holds:
    the old animation opened on the year 1025, one misread numeral on four
    entries, drawn as the largest circle on the map because its size was a
    share of that year and one place held all of it.
    """
    span = reign_span(conn)
    lo, hi = span if span else (0, 9999)
    rows = conn.execute(
        "SELECT CAST(substr(e.entry_date, 1, 4) AS INTEGER) AS y,"
        " COUNT(*) AS writs, COUNT(DISTINCT l.id) AS seats,"
        " COUNT(DISTINCT e.entry_date) AS days"
        " FROM entries e" + place_join_sql(conn) +
        " WHERE e.entry_date IS NOT NULL AND length(e.entry_date) = 10"
        " AND l.latitude IS NOT NULL AND l.longitude IS NOT NULL"
        " AND l.geocoding_source IS NOT 'os_gazetteer_disputed'"
        " GROUP BY y HAVING y BETWEEN ? AND ? ORDER BY y", (lo, hi)).fetchall()
    reigns = conn.execute(
        "SELECT name, reign_start, reign_end FROM monarchs"
        " WHERE reign_start IS NOT NULL ORDER BY reign_start").fetchall()

    def reign_of(y: int) -> str:
        for m in reigns:
            if str(m["reign_start"])[:4] <= str(y) <= str(m["reign_end"])[:4]:
                return m["name"]
        return "Outside the reigns in this corpus"

    return [{"year": r["y"], "writs": r["writs"], "seats": r["seats"],
             "days": r["days"], "reign": reign_of(r["y"])} for r in rows]


def _day_seats(conn: sqlite3.Connection, first: str, last: str):
    """Every (day, place) the seal is attested at, busiest place of a day first."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(locations)")}
    cert = ("l.geocoding_certainty" if "geocoding_certainty" in cols
            else "NULL")
    return conn.execute(
        "SELECT e.entry_date AS d, l.slug AS slug, l.canonical_name AS name,"
        " l.county AS county, l.latitude AS lat, l.longitude AS lon,"
        " l.geocoding_confidence AS conf, l.geocoding_source AS src,"
        f" {cert} AS cert, COUNT(*) AS n"
        " FROM entries e" + place_join_sql(conn) +
        " WHERE e.entry_date >= ? AND e.entry_date <= ?"
        " AND length(e.entry_date) = 10"
        " AND l.latitude IS NOT NULL AND l.longitude IS NOT NULL"
        " AND l.geocoding_source IS NOT 'os_gazetteer_disputed'"
        " GROUP BY e.entry_date, l.id ORDER BY e.entry_date, n DESC, l.slug",
        (first, last)).fetchall()


def king_itinerary(conn: sqlite3.Connection, year: int,
                   to_year: int | None = None) -> dict:
    """One year of the seal's travels, as stops and the legs between them.

    A stop is a run of consecutive dated days at one seat (see STAY_GAP_DAYS).
    A leg joins two stops whose datelines are near enough to be one journey
    (LEG_GAP_DAYS); a longer silence is left as a break in the record, because
    a line drawn across it would claim a journey nobody recorded.

    Distances are crow-flies and are labelled as crow-flies wherever they are
    shown. They are a lower bound on the road and they are not travel time.
    """
    # A SPAN, not always one year. "can we do some option like as to the
    # size of time or something (so i can go through all if I want vs just
    # zoom in on a year)". The query already took two dates; only the
    # caller was pinning them to one calendar year.
    last = to_year or year
    rows = _day_seats(conn, f"{year}-01-01", f"{last}-12-31")
    if not rows:
        return {"year": year, "stops": [], "legs": [], "elsewhere": [],
                "writs": 0, "days": 0}

    by_day: dict[str, list] = {}
    for r in rows:
        by_day.setdefault(r["d"], []).append(r)
    days = sorted(by_day)

    # The busiest seat of a day is the day's principal seat. Where a second
    # seat sealed a long way off the same day, that is worth saying: the
    # chancery could sit apart from the king, and it did so more often late in
    # the period.
    elsewhere = []
    stops: list[dict] = []
    for d in days:
        here = by_day[d]
        p = here[0]
        for other in here[1:]:
            km = _hav_km(p["lat"], p["lon"], other["lat"], other["lon"])
            if km >= 100:
                elsewhere.append({
                    "date": d, "a": p["name"], "a_slug": p["slug"],
                    "b": other["name"], "b_slug": other["slug"],
                    "km": round(km), "a_writs": p["n"], "b_writs": other["n"]})
        prev = stops[-1] if stops else None
        near = prev and (_days_between(prev["last"], d) or 0) <= STAY_GAP_DAYS
        if prev and prev["slug"] == p["slug"] and near:
            prev["last"] = d
            prev["writs"] += p["n"]
            prev["dated_days"] += 1
        else:
            stops.append({
                "slug": p["slug"], "name": p["name"], "county": p["county"],
                "lat": round(p["lat"], 4), "lon": round(p["lon"], 4),
                "first": d, "last": d, "writs": p["n"], "dated_days": 1,
                "certainty": pin_certainty(p["cert"], p["conf"], p["name"],
                                           p["county"], p["src"]),
                "realm": _realm(p["name"], p["county"])})
    for i, s in enumerate(stops):
        s["i"] = i
        held = _days_between(s["first"], s["last"])
        s["held_days"] = held if held is not None else 0

    legs = []
    for a, b in zip(stops, stops[1:]):
        gap = _days_between(a["last"], b["first"])
        km = _hav_km(a["lat"], a["lon"], b["lat"], b["lon"])
        within = gap is not None and gap <= LEG_GAP_DAYS
        per_day = km / max(gap or 1, 1)
        legs.append({
            "i": a["i"], "from": a["name"], "to": b["name"],
            "from_slug": a["slug"], "to_slug": b["slug"],
            "lat1": a["lat"], "lon1": a["lon"],
            "lat2": b["lat"], "lon2": b["lon"],
            "depart": a["last"], "arrive": b["first"],
            "gap_days": gap, "gap_words": _gap_words(gap),
            "km": round(km),
            # Drawn only when the two datelines are near enough to be one
            # journey. Beyond that the map shows a break, not a line.
            "drawn": bool(within),
            "crosses_water": a["realm"] != b["realm"],
            "impossible": bool(within and per_day >= IMPOSSIBLE_KM_PER_DAY),
            "uncertain_end": "uncertain" in (a["certainty"], b["certainty"]),
        })

    return {
        "year": year,
        "stops": stops,
        "legs": legs,
        "elsewhere": elsewhere,
        "writs": sum(s["writs"] for s in stops),
        "days": len(days),
        "km": round(sum(g["km"] for g in legs if g["drawn"])),
        "breaks": sum(1 for g in legs if not g["drawn"]),
    }


# ── the cluster rail ──────────────────────────────────────────────────────
#
# WHY THE DATA MAKES THE BUCKETS. A decade rail and a reign rail were both
# offered and both turned down, correctly: "a decade doesn't say anything
# about how we group events", and Edward III is fifty years wide. So the
# entries are asked where their own boundaries are, and the answer for John de
# Rithre is a working life, a thin tail and one stray 139 years later, which
# no grid shows.
#
# TWO DISCRIMINATORS, AND THE SECOND ONE IS THE POINT. A gap in the years
# splits a series; so does a change in WHAT THE ENTRIES ARE. A man holding
# royal commissions and then appearing only in debt bonds is either old or a
# different man, and it is the subject mix that says so, not the dates:
#
#     1308-1335  commissions, orders, inquisitions   148
#     1336-1363  recognisances only                   13
#
# Neither test is a claim about identity. The rail draws what the record does
# and leaves the reading to the reader.

# The plural of an act, for a label that has to read as a phrase rather than a
# column head. Taken from the CODE and not from TYPE_LABELS, because the label
# of `inquisition` is "Inquisition post mortem" and three of those in one line
# is a sentence nobody finishes.
_TYPE_PLURAL = {
    "inspeximus": "inspeximus", "letters": "letters of attorney",
    "latin": "Latin acts", "other": "unclassified",
    "election": "licences to elect", "note": "administrative notes",
    "signification": "significations of assent", "safe_conduct": "safe conducts",
}


def type_plural(code: str) -> str:
    """`commission` -> `commissions`, and the handful that do not take an -s."""
    code = (code or "").strip()
    if not code:
        return ""
    return _TYPE_PLURAL.get(code, code.replace("_", " ") + "s")


def _mix(counts: dict) -> dict:
    """A cluster's subject profile, with `other` dropped.

    `other` is 27% of the corpus, so leaving it in makes every profile look
    alike and the similarity test below stops discriminating. It is still
    counted in the cluster's total; it just does not get a vote on where the
    boundary falls.
    """
    return {k: v for k, v in counts.items() if k and k != "other" and v}


def _cosine(a: dict, b: dict) -> float:
    """1.0 is the same subject mix, 0.0 shares no act type at all."""
    if not a or not b:
        return 1.0                      # nothing to disagree about
    dot = sum(v * b.get(k, 0) for k, v in a.items())
    na = sum(v * v for v in a.values()) ** 0.5
    nb = sum(v * v for v in b.values()) ** 0.5
    return (dot / (na * nb)) if na and nb else 1.0


def _best_boundary(rows) -> tuple:
    """(score, index) of the best cut of one gapless run, or (0.0, None).

    THE SCORE IS NOT SIMILARITY, and that correction is the difference
    between a rail that divides a record and one that shaves its edges. The
    least-similar boundary in Hugh le Despenser's 2,261 entries is a
    thirteen-entry tail at 0.07 -- a sparse edge has a distinctive subject
    profile precisely because there is almost nothing in it -- so a
    least-similar rule spent the whole budget on tails and left 2,156 entries
    as one bar. The score therefore weights how decisively the mix changes by
    how much of the record sits on each side:

        (1 - cosine) x min(left, right) / total

    which is 0.5 for an even cut between two disjoint subject mixes and near
    zero for any cut that only trims an end.

    Prefix sums, so one pass costs O(years x act types) rather than squaring
    the run: a 161-year record is the normal case here, not the extreme one.
    A candidate has to leave two years and three entries on each side.
    """
    if len(rows) < 4:
        return 0.0, None
    keys = sorted({t for r in rows for t in (r.get("types") or {})} - {"other"})
    if not keys:
        return 0.0, None
    pre = [[0] * len(keys)]
    ns = [0]
    for r in rows:
        ts = r.get("types") or {}
        pre.append([pre[-1][i] + ts.get(k, 0) for i, k in enumerate(keys)])
        ns.append(ns[-1] + r["n"])
    tot = pre[-1]
    total = ns[-1] or 1
    best, at = 0.0, None
    for i in range(2, len(rows) - 1):
        if ns[i] < 3 or total - ns[i] < 3:
            continue
        la = {keys[j]: pre[i][j] for j in range(len(keys)) if pre[i][j]}
        ra = {keys[j]: tot[j] - pre[i][j] for j in range(len(keys))
              if tot[j] - pre[i][j]}
        score = (1.0 - _cosine(la, ra)) * min(ns[i], total - ns[i]) / total
        if score > best:
            best, at = score, i
    return best, at


def _split_run(rows, min_entries=8, min_score=0.24, wide=45, budget=8) -> list:
    """Cut one gapless run wherever its subject mix changes, or it is too wide.

    Deliberately hard to satisfy. A boundary has to score `min_score` on the
    measure `_best_boundary` explains; anything less decisive is left as one
    cluster, because a rail that splits on noise argues for two men who are
    one.

    ONE EXCEPTION, AND IT IS THE OWNER'S OWN FRAME: "early lifetime cluster
    maybe not the same as late lifetime cluster". A run WIDER than `wide`
    years is longer than a working life, so it is cut anyway -- at the
    least-similar point the subject test can find, so the boundary is still
    chosen by what the entries are rather than by a grid. Hugh le Despenser
    is 2,252 entries with no gap over eight years anywhere in 181 of them;
    left alone the rail draws him one bar reading "1221-1402" and answers
    none of the four questions the page is for.

    Splits BIGGEST-FIRST under a fixed budget, so the work is bounded by the
    number of clusters the rail can show and not by the size of the record.
    Biggest by entries, not widest by years, and that is the whole difference
    between a useful rail and a decorative one: a widest-first pass spent its
    whole budget cutting Despenser's sparse 13-entry edges, where a subject
    profile is distinctive precisely because there is almost nothing in it,
    and left the 2,156 entries in the middle as one bar. A part holding less
    than a twentieth of the record is left alone for the same reason.
    """
    parts = [rows]
    done: list = []
    floor = max(min_entries, sum(r["n"] for r in rows) // 20)
    while parts and len(parts) + len(done) < budget:
        parts.sort(key=lambda p: sum(r["n"] for r in p))
        run = parts.pop()
        span = run[-1]["year"] - run[0]["year"]
        if sum(r["n"] for r in run) < floor:
            done.append(run)
            continue
        score, at = _best_boundary(run)
        if at is None or (score < min_score and span <= wide):
            done.append(run)
            continue
        parts += [run[:at], run[at:]]
    out = done + parts
    out.sort(key=lambda p: p[0]["year"])
    return out


def year_clusters(rows, gap: int = 8, cap: int = 10) -> list:
    """The natural clusters of a year series, each labelled with its character.

    `rows` is [{"year": int, "n": int, "types": {code: n}}] in year order --
    the same per-year measurement the timebar is drawn over, with the act
    types added. Returns one dict per cluster:

        y0, y1    the span the entries themselves define
        n         entries in it
        years     [{"key": year, "n": n}] for drawing, gaps left empty
        types     [(code, n), ...] biggest first
        label     "commissions, orders, inquisitions", or "" when there is
                  nothing honest to say
        only      True when one act type is effectively the whole cluster

    Degenerates gracefully by construction: two entries 142 years apart are
    two clusters of one, which is the argument the old "142 years... nothing
    for 140 years" paragraph was making in prose.
    """
    rows = [r for r in rows if r.get("year")]
    if not rows:
        return []
    rows.sort(key=lambda r: r["year"])
    runs, cur = [], [rows[0]]
    for prev, r in zip(rows, rows[1:]):
        if r["year"] - prev["year"] > gap:
            runs.append(cur)
            cur = [r]
        else:
            cur.append(r)
    runs.append(cur)
    parts = [p for run in runs for p in _split_run(run)]
    # A rail with thirty labels is a grid again. Past the cap the smallest
    # neighbours are re-joined, so what survives is the coarse shape rather
    # than an arbitrary first ten.
    while len(parts) > cap:
        i = min(range(len(parts) - 1),
                key=lambda j: sum(r["n"] for r in parts[j])
                + sum(r["n"] for r in parts[j + 1]))
        parts[i:i + 2] = [parts[i] + parts[i + 1]]
    out = []
    for p in parts:
        counts: dict = {}
        for r in p:
            for t, n in (r.get("types") or {}).items():
                counts[t] = counts.get(t, 0) + n
        n = sum(r["n"] for r in p)
        named = sorted(_mix(counts).items(), key=lambda kv: (-kv[1], kv[0]))
        top = named[:3]
        only = bool(named) and named[0][1] >= 0.8 * sum(v for _, v in named)
        if not named:
            label = ""
        elif only:
            label = type_plural(named[0][0]) + " only"
        else:
            label = ", ".join(type_plural(t) for t, _ in top)
        out.append({"y0": p[0]["year"], "y1": p[-1]["year"], "n": n,
                    "years": [{"key": r["year"], "n": r["n"]} for r in p],
                    "types": sorted(counts.items(), key=lambda kv: -kv[1]),
                    "label": label, "only": only})
    return out
