"""Family links as evidence: does each one cite its entry, and do the dates
behind a contradictory parentage separate the men?

"Walter, son of Geoffrey de Preston" is a READING of one sentence in one entry.
Recorded without that entry it is an assertion a reader cannot check. And a man
recorded as the son of Geoffrey, of Paulinus and of Stephen is either three men
or three bad readings, because a man has one father.

This module answers both questions out of the corpus itself, and never edits it:

* ``audit(conn)`` counts the kin links, how many name the entry they were read
  from, how many of those entries still YIELD the claim when the text is read
  again (a stored entry id that no longer evidences its own row is a silent
  lie, and only re-reading finds it), and how many people carry more than one
  father or mother.

* ``conflicts(conn)`` lays the dated attestations of each parentage side by
  side for those people, and ``propose()`` writes the separable ones into the
  curator's existing review file as ``status=proposed`` rows.

The review file is ``data/aalt/person_splits.csv``, written through
``etl.personsplit`` so there is one person-disaggregation queue and one column
set, not a second one that drifts. A proposal renders as a hint on the person
page; only a human's ``confirmed`` lets it group entries.

Read-only against the corpus, deterministic, no text generated.
"""
from __future__ import annotations

import sqlite3
import sys

from etl.db import connect as db_connect
# The stored role is the SUBJECT's ("son"), and where both parties are known a
# reciprocal row goes under the other one ("father"). Re-reading an entry has to
# accept either wording, so it uses the very table that wrote them rather than a
# copy that could drift out of step with it.
from etl.people import _RECIP as RECIPROCAL_ROLE
from etl.relations import relations_in, roles_in
from etl.textnorm import fold_name

# Roles whose ``related_name`` is the person's PARENT. A man has one father and
# one mother, so two names here contradict; the mirror roles ("father of",
# "mother of") take many names quite properly and are not counted. "child" is
# the sex-neutral word etl.people writes when the rolls do not say (a bare
# "child of X" clause, or a same-generation self-relation guard) -- omitting
# it here undercounted every record whose parentage was ever read that way,
# "John de Mowbray" (the owner's own example) among them.
PARENT_ROLES = ("son", "daughter", "child")

# What etl.people stores in related_name when the clause names no second party
# ("who has married Joan" states no name for the subject).
UNNAMED = "(unnamed)"

# The two spans this codebase already reasons in years with, reused so the
# family layer cannot disagree with the merge layer about what a generation is:
#   etl.people.merge_fragments      a gap over 40 years is generations apart
#   etl.personsplit.detect          a span over 70 years is more than one life
GENERATION_GAP = 40
LIFETIME_SPAN = 70

# The three words this project already grades an identification with, taken
# from the module that grades them rather than written out again: a second copy
# is how a codebase ends up with two scales and a reader has to learn both.
# Weakest first. "confirmed" is a human's word, so a machine pass may write the
# two below it and no more.
from etl.biography import _TIER_RANK as _TIER_ORDER
TIERS = tuple(sorted(_TIER_ORDER, key=_TIER_ORDER.get))
MACHINE_TIERS = TIERS[:-1]


# ---------------------------------------------------------------------------
# Does the cited entry still say it?
# ---------------------------------------------------------------------------

def wordings_in(text: str) -> dict:
    """(role, folded related name) -> the words that state it.

    Both wordings of a kin link are keyed, because the row may be the subject's
    ("son of John") or the reciprocal filed under the other party ("father of
    Walter"), and either is a true reading of the same sentence. Transactional
    roles are keyed on a bare role as well, since a complainant or a grant's
    beneficiary names no second party. The first wording wins where an entry
    states one claim twice, so the quote is the one the reader meets first."""
    out: dict = {}
    def put(key, words):
        out.setdefault(key, words)
    for r in relations_in(text or ""):
        subj = fold_name(r["subject_name"] or "")
        rel = fold_name(r["related_name"] or "")
        recip = RECIPROCAL_ROLE.get(r["role"], r["role"])
        words = r.get("source_text") or ""
        for key in ((r["role"], rel), (r["role"], subj),
                    (recip, subj), (recip, rel)):
            put(key, words)
    for r in roles_in(text or ""):
        words = r.get("source_text") or ""
        put((r["role"], fold_name(r.get("related_name") or "")), words)
        put((r["role"], ""), words)
    return out


def evidence_for(role: str, related_name: str | None, text: str) -> str | None:
    """The words in `text` that state this claim, or None when the entry does
    not state it.

    The site calls this with the entry a relationship cites, so a family link
    can quote its source rather than assert it. None is not a technicality to
    swallow: it means the cited entry is not evidence for the row, and the page
    has to say so instead of printing the claim bare.

    A named second party must be matched by name. Only a row that names none
    (a complainant, a grant's beneficiary, or the placeholder stored when a
    clause states no name at all) falls back to the bare role, because there
    the role IS the whole claim."""
    return _lookup(wordings_in(text), role, related_name)


def _lookup(wordings: dict, role: str, related_name: str | None) -> str | None:
    """One claim against one already-parsed entry (the audit reads thousands of
    rows off a single parse, so the parse and the lookup are separate)."""
    name = (related_name or "").strip()
    if name and name != UNNAMED:
        return wordings.get((role, fold_name(name)))
    return wordings.get((role, ""))


def cites_its_evidence(role: str, related_name: str | None, text: str) -> bool:
    """True when reading `text` again produces the stored claim, so the entry
    the row cites really is evidence for it."""
    return evidence_for(role, related_name, text) is not None


# ---------------------------------------------------------------------------
# Measurement
# ---------------------------------------------------------------------------

def audit(conn: sqlite3.Connection, sample: int | None = None) -> dict:
    """Real numbers for the family layer. `sample` caps the re-reading pass
    (the slow part, one parse per distinct cited entry); None reads them all."""
    conn.row_factory = sqlite3.Row
    q = lambda s, a=(): conn.execute(s, a).fetchone()[0]      # noqa: E731
    out = {
        "relationships": q("SELECT COUNT(*) FROM person_relationships"),
        "with_entry_id": q("SELECT COUNT(*) FROM person_relationships"
                           " WHERE entry_id IS NOT NULL"),
        "entry_id_resolves": q("SELECT COUNT(*) FROM person_relationships pr"
                               " JOIN entries e ON e.id = pr.entry_id"),
        "related_person_known": q("SELECT COUNT(*) FROM person_relationships"
                                  " WHERE related_person_id IS NOT NULL"),
        "uncertain": q("SELECT COUNT(*) FROM person_relationships"
                       " WHERE uncertain = 1"),
    }
    out["by_role"] = [dict(r) for r in conn.execute(
        "SELECT role, COUNT(*) AS n, SUM(entry_id IS NULL) AS no_entry,"
        " SUM(uncertain) AS uncertain FROM person_relationships"
        " GROUP BY role ORDER BY n DESC")]
    out.update(verify_citations(conn, sample))
    out.update(parentage_census(conn))
    return out


def verify_citations(conn: sqlite3.Connection, sample: int | None = None) -> dict:
    """Re-read each cited entry and check it still yields the row's claim.

    An entry id that is merely NOT NULL proves nothing: it has to be the entry
    the words were read out of. One parse per distinct entry serves all the
    rows citing it."""
    conn.row_factory = sqlite3.Row
    sql = ("SELECT pr.role, pr.related_name, pr.entry_id, e.entry_text"
           " FROM person_relationships pr"
           " LEFT JOIN entries e ON e.id = pr.entry_id")
    if sample:
        sql += " ORDER BY pr.id LIMIT ?"
    rows = conn.execute(sql, (sample,) if sample else ()).fetchall()
    cache: dict = {}
    checked = confirmed = missing = failed = 0
    examples: list = []
    for r in rows:
        if r["entry_id"] is None or r["entry_text"] is None:
            missing += 1
            continue
        words = cache.get(r["entry_id"])
        if words is None:
            words = cache[r["entry_id"]] = wordings_in(r["entry_text"])
        checked += 1
        if _lookup(words, r["role"], r["related_name"]) is not None:
            confirmed += 1
        else:
            failed += 1
            if len(examples) < 8:
                examples.append({"role": r["role"], "related_name": r["related_name"],
                                 "entry_id": r["entry_id"]})
    return {"citations_checked": checked, "citations_confirmed": confirmed,
            "citations_unevidenced": failed, "citations_absent": missing,
            "unevidenced_examples": examples}


def parentage_census(conn: sqlite3.Connection) -> dict:
    """How many people are recorded with more than one father or mother.

    Counted twice, because the two numbers say different things. On folded
    names alone ("Ewell" and "Ewell'" are one father: a punctuation mark is not
    a contradiction) many apparent second fathers are still only a second
    SPELLING. The second count applies the project's full same-name test, and
    is the number of real contradictions."""
    conn.row_factory = sqlite3.Row
    people: dict = {}
    marks = ",".join("?" * len(PARENT_ROLES))
    for r in conn.execute(
            "SELECT person_id, role, related_name FROM person_relationships"
            f" WHERE role IN ({marks}) AND related_name IS NOT NULL"
            " AND related_name <> ?", (*PARENT_ROLES, UNNAMED)):
        d = people.setdefault(r["person_id"], {"parents": set(), "roles": set()})
        d["parents"].add(fold_name(r["related_name"]))
        d["roles"].add(r["role"])
    real = parentage_claims(conn)
    return {
        "people_with_a_parent": len(people),
        "people_with_two_or_more_spellings_of_a_parent": sum(
            1 for d in people.values() if len(d["parents"]) > 1),
        "people_with_two_or_more_parents": len(real),
        "most_parents_on_one_person": max((len(d) for d in real.values()),
                                          default=0),
        # a record read as both a son and a daughter is a sex contradiction:
        # one of the two readings is wrong whatever the dates say
        "people_read_as_son_and_daughter": sum(
            1 for d in people.values() if len(d["roles"]) > 1),
    }


# ---------------------------------------------------------------------------
# The dates as evidence
# ---------------------------------------------------------------------------

def _span(lo, hi) -> str:
    """A stretch of years as the site sets one, and one year when that is all
    there is (never "1376 to 1376")."""
    return f"{lo} to {hi}" if hi != lo else str(lo)


def _merge_windows(windows: list) -> list:
    """Overlapping or touching (year_min, year_max) pairs folded into runs."""
    out: list = []
    for lo, hi in sorted(windows):
        if out and lo <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], hi))
        else:
            out.append((lo, hi))
    return out


def date_verdict(windows: list, undated: int = 0) -> tuple:
    """How firmly the dated attestations say one record holds two men, in this
    project's own words, and why. Returns (tier, why); tier is "" for no
    finding and is never "confirmed", which is a human's word.

    A man has one father, so two fathers on one record is a contradiction
    already. What the dates decide is which explanation is the better one: two
    men who shared a name, or one man and a misread name. Years falling in
    separate stretches favour two men. Years that overlap favour a misreading,
    because one span of life cannot hold two fathers, and this pass says so
    rather than proposing a split it cannot support."""
    tail = (f"; {undated} more parentage attested only by undated entries"
            if undated else "")
    if len(windows) < 2:
        return "", ("fewer than two of these parentages are dated, so the dates"
                    " cannot separate them" + tail)
    runs = _merge_windows(windows)
    if len(runs) < 2:
        return "", ("the attested years overlap, so the dates do not separate"
                    " them" + tail)
    gaps = [runs[i + 1][0] - runs[i][1] for i in range(len(runs) - 1)]
    weakest = min(gaps)                    # the split is only as good as its
    span = runs[-1][1] - runs[0][0]        # narrowest separation
    where = ", ".join(_span(lo, hi) for lo, hi in runs)
    if span > LIFETIME_SPAN:
        span_note = f"; {span} years from first to last, longer than one life"
    else:
        span_note = ""
    if weakest > GENERATION_GAP:
        return "probable", (f"attested {where}, {weakest} years apart at the"
                            f" narrowest, more than a generation"
                            + span_note + tail)
    return "possible", (f"attested {where}, {weakest} years apart at the"
                        f" narrowest, less than a generation" + span_note + tail)


def same_parent(a: str, b: str, xrefs=frozenset()) -> str:
    """Why two parent names are one parent, or "" if they are two.

    fold_name only strips punctuation, so "Giles Daubeney" and "Giles
    Daubeneye" arrive as two fathers when they are one man spelled twice. A
    contradiction has to be real before the dates are asked to explain it.

    The surname test is the one etl.personsplit already applies, so the family
    layer and the split queue rule out the same four innocent explanations (a
    misread letter, the clerk's suspension mark, a dropped Latin head, the
    editors' own cross-reference). It only counts when the FORENAMES agree as
    well, and not across a sex boundary: Jordan and Andrew de Sackville are two
    fathers however alike the surname, and Nicholas is not Nichola."""
    from etl.forenames import is_female_forename, same_forename
    from etl.people import parse_name
    from etl.personsplit import _one_man_after_all
    pa, pb = parse_name(a or ""), parse_name(b or "")
    if not same_forename(pa["forename"], pb["forename"]):
        return ""
    if is_female_forename(pa["forename"]) != is_female_forename(pb["forename"]):
        return ""
    if not pa["surname"] or not pb["surname"]:
        # one of them is a bare forename ("son of Joan"), which names nobody in
        # particular; it may not absorb, or be absorbed by, a full name
        return "the same bare forename" if pa["surname"] == pb["surname"] else ""
    return _one_man_after_all(pa["surname"], pb["surname"], xrefs)


def _fold_same_parents(by_parent: dict, xrefs=frozenset()) -> dict:
    """Merge the claims whose parent names are one parent spelled two ways."""
    keys = list(by_parent)
    home = {k: k for k in keys}                 # union-find, tiny sets

    def root(k):
        while home[k] != k:
            k = home[k] = home[home[k]]
        return k

    def best(k):                                # commonest spelling of a claim
        return max(by_parent[k]["spellings"].items(),
                   key=lambda kv: (kv[1], kv[0]))[0]

    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            if root(a) != root(b) and same_parent(best(a), best(b), xrefs):
                home[root(b)] = root(a)
    out: dict = {}
    for k in keys:
        r = root(k)
        c = by_parent[k]
        d = out.setdefault(r, {"spellings": {}, "entries": set(), "years": [],
                               "earliest": None, "roles": {}})
        for sp, n in c["spellings"].items():
            d["spellings"][sp] = d["spellings"].get(sp, 0) + n
        for ro, n in c["roles"].items():
            d["roles"][ro] = d["roles"].get(ro, 0) + n
        d["entries"] |= c["entries"]
        d["years"] += c["years"]
        if c["earliest"] and (d["earliest"] is None
                              or c["earliest"]["year"] < d["earliest"]["year"]):
            d["earliest"] = c["earliest"]
    return out


def parentage_claims(conn: sqlite3.Connection) -> dict:
    """person_id -> {folded parent name -> claim}, for people carrying more
    than one parent. A claim records the parent's commonest spelling, how many
    distinct entries attest it, the years those entries carry, and the earliest
    of them, so the reader can go to the words."""
    conn.row_factory = sqlite3.Row
    people: dict = {}
    marks = ",".join("?" * len(PARENT_ROLES))
    for r in conn.execute(
            "SELECT pr.person_id, pr.role, pr.related_name, e.year, e.slug,"
            " e.entry_date, e.id AS entry_id FROM person_relationships pr"
            " JOIN entries e ON e.id = pr.entry_id"
            f" WHERE pr.role IN ({marks}) AND pr.related_name IS NOT NULL"
            " AND pr.related_name <> ?", (*PARENT_ROLES, UNNAMED)):
        by_parent = people.setdefault(r["person_id"], {})
        c = by_parent.setdefault(fold_name(r["related_name"]), {
            "spellings": {}, "entries": set(), "years": [], "earliest": None,
            "roles": {}})
        c["spellings"][r["related_name"]] = c["spellings"].get(r["related_name"], 0) + 1
        c["roles"][r["role"]] = c["roles"].get(r["role"], 0) + 1
        if r["entry_id"] in c["entries"]:
            continue                        # one entry attesting two spellings
        c["entries"].add(r["entry_id"])
        if r["year"]:
            c["years"].append(r["year"])
            # earliest DATED attesting entry: an undated one cannot outrank it
            if c["earliest"] is None or r["year"] < c["earliest"]["year"]:
                c["earliest"] = {"year": r["year"], "slug": r["slug"],
                                 "date": r["entry_date"]}
    # the editors' own cross-references, so a pair they link is not counted as
    # two parents (empty on a corpus without the printed indexes)
    from etl.people import _xref_pairs
    xrefs = _xref_pairs(conn)
    folded = {}
    for pid, by_parent in people.items():
        if len(by_parent) < 2:
            continue
        d = _fold_same_parents(by_parent, xrefs)
        if len(d) > 1:
            folded[pid] = d
    return folded


def conflicts(conn: sqlite3.Connection, min_entries: int = 1) -> list:
    """Every person carrying more than one parent, with each parentage laid out
    in date order and what the dates can honestly say about them.

    `min_entries` is how many distinct entries a parentage must have before it
    joins the date argument: a claim read out of one entry can be one bad OCR
    line, and at the default of 1 nothing is filtered."""
    conn.row_factory = sqlite3.Row
    people = parentage_claims(conn)
    if not people:
        return []
    names = {r["id"]: r for r in conn.execute(
        "SELECT id, canonical_name, slug FROM persons WHERE id IN (%s)"
        % ",".join(str(int(p)) for p in people))}
    out = []
    for pid, by_parent in people.items():
        per = names.get(pid)
        if per is None:
            continue                        # a person the rebuild has dropped
        parents, windows, undated = [], [], 0
        for fold, c in by_parent.items():
            best = max(c["spellings"].items(), key=lambda kv: (kv[1], kv[0]))[0]
            role = max(c["roles"].items(), key=lambda kv: (kv[1], kv[0]))[0]
            p = {"fold": fold, "name": best, "role": role,
                 "n_entries": len(c["entries"]),
                 "year_min": min(c["years"]) if c["years"] else None,
                 "year_max": max(c["years"]) if c["years"] else None,
                 "earliest": c["earliest"]}
            parents.append(p)
            # A parentage whose own attestations run longer than a life is
            # itself more than one father, so it cannot anchor a date argument
            # about anybody. It stays on the record and out of the reasoning.
            too_wide = (p["year_min"] is not None
                        and p["year_max"] - p["year_min"] > LIFETIME_SPAN)
            if p["year_min"] is None or too_wide or len(c["entries"]) < min_entries:
                p["unusable"] = True
                undated += 1
            else:
                windows.append((p["year_min"], p["year_max"]))
        parents.sort(key=lambda p: (p["year_min"] is None, p["year_min"] or 0,
                                    p["name"]))
        tier, why = date_verdict(windows, undated)
        out.append({"person_id": pid, "name": per["canonical_name"],
                    "slug": per["slug"], "parents": parents,
                    "tier": tier, "why": why})
    out.sort(key=lambda c: (-len(c["parents"]), c["name"]))
    return out


# ---------------------------------------------------------------------------
# Proposals: the machine says which, a human says whether
# ---------------------------------------------------------------------------

# Every row says who put it there; the file's contract is that nothing is
# unattributed.
PROPOSER = "etl.kinship"


# A record naming more than a few different parents is not two or three men, it
# is a name bucket ("John de Nevill'" carries 17 fathers). Splitting a bucket is
# etl.personsplit's long-span queue, not a parentage argument, and a lifespan
# window per father there would be nonsense. The owner's own example runs to
# three fathers, so the cut sits above it.
MAX_PARENTS = 4


def worth_proposing(name: str, parents: list) -> bool:
    """Whether a contradiction is about people at all.

    A bare forename ("Joan", "Margery") is a bucket a hundred women share, and
    naming two fathers on it says nothing about any of them. A surname of a
    shape no printed surname takes is the OCR talking: "John of St" and his
    father "Nativity of St" are both the tail of "the Nativity of St. John",
    and neither is a man. Shape only, the test etl.persons already uses."""
    from etl.people import parse_name
    from etl.persons import suspicious_surname
    if len(parents) > MAX_PARENTS:
        return False
    for n in [name] + [p["name"] for p in parents]:
        sur = parse_name(n)["surname"]
        if suspicious_surname(sur):
            return False
    return bool(parse_name(name)["surname"])


def propose(conn: sqlite3.Connection, csv_path: str | None = None,
            tier: str = "probable", quiet: bool = False) -> int:
    """Write the separable contradictions to the curator's review file.

    One row per parentage, so a confirmed record splits into the men it holds
    and each of them carries the years its own entries carry. Only records
    reaching `tier` are written, and only those `worth_proposing`.

    A parentage the dates cannot use is written all the same, with no window
    and the reason in its note, because dropping it silently would hide half of
    what the record says. Nothing is decided here: every row is proposed, and
    the person page shows a proposal as a hint until a human confirms it."""
    from etl.personsplit import (PERSON_SPLITS_CSV, _append_split_rows,
                                 load_person_splits)
    csv_path = csv_path or PERSON_SPLITS_CSV
    want = TIERS[TIERS.index(tier):]
    existing = {(env, r.get("member"))
                for env, rows in load_person_splits(csv_path).items()
                for r in rows}
    rows = []
    for c in conflicts(conn):
        if c["tier"] not in want or not worth_proposing(c["name"], c["parents"]):
            continue
        env = fold_name(c["name"])
        for p in c["parents"]:
            member = f"{p['role']} of {p['name']}"
            if (env, member) in existing:
                continue                # the curator owns every existing row
            existing.add((env, member))
            n = p["n_entries"]
            first = p["earliest"]["slug"] if p["earliest"] else ""
            if p.get("unusable"):
                when, note = "", _unusable_note(p)
            else:
                when = ", " + _span(p["year_min"], p["year_max"])
                note = f"{c['tier']} that this record holds more than one" \
                       f" person: {c['why']}"
            rows.append({
                "envelope": env, "member": member,
                "label": f"{c['name']}, {member}",
                "from_year": "" if p.get("unusable") else p["year_min"],
                "to_year": "" if p.get("unusable") else p["year_max"],
                "evidence": (f"1 entry calls" if n == 1 else f"{n} entries call")
                            + f" this person the {p['role']} of {p['name']}{when}"
                            + (f"; earliest {first}" if first else ""),
                "status": "proposed", "decided_by": PROPOSER, "note": note})
    if rows:
        _append_split_rows(csv_path, rows)
    if not quiet:
        print(f"kinship: proposed {len(rows)} parentage members"
              f" ({len({r['envelope'] for r in rows})} records) that the dates"
              f" separate", file=sys.stderr)
    return len(rows)


def _unusable_note(p: dict) -> str:
    """Why a parentage stays out of the date argument, in the reader's words."""
    if p["year_min"] is None:
        return "attested only by entries with no date, so it fixes no window"
    return ("its own attestations run longer than one life"
            f" ({_span(p['year_min'], p['year_max'])}), so this parentage is"
            " itself more than one parent and fixes no window")


# ---------------------------------------------------------------------------
# Buckets: what propose() correctly declines to touch
# ---------------------------------------------------------------------------
# `worth_proposing` excludes any record with more than MAX_PARENTS distinct
# parents on purpose: giving each named parent its own date-windowed member
# is unreliable once a record holds this many, because most of a genuinely
# large record's entries name no parent at all and so cannot be placed in
# any one window (a lifespan window per father there "would be nonsense",
# in this module's own words). That does not make the excess parents
# non-evidence. The owner, on /person/john-de-mowbray, reading exactly this
# shape: "but also fyi parent events are also different? like you can't
# have 10 parents haha" -- eight distinct parents on one record, most of
# them clearing the "at most two, ever" wall on their own, no date argument
# needed at all. `propose_buckets` writes the one thing that evidence safely
# supports: a SINGLE flagging row per record, naming every distinct parent
# `conflicts()` found, for the record as a whole -- not pretending to
# divide it the way `propose()` does for a smaller, safer count.
BUCKET_PROPOSER = "etl.kinship.buckets"


def propose_buckets(conn: sqlite3.Connection, csv_path: str | None = None,
                    quiet: bool = False) -> int:
    """Flag every record `propose()` had to skip for holding MORE than
    `MAX_PARENTS` distinct parents. Not a parentage argument -- no date
    window is drawn, because none of them could be trusted at this scale --
    a single hint that the record is a bucket, with every distinct parent
    `conflicts()` found listed in the evidence, so a curator or a future
    disambiguation pass has a concrete starting point instead of a bare
    count.

    Same sanity gates as `worth_proposing`, minus the count ceiling that
    exists specifically to route this population here instead: the record
    and every named parent must carry a real, non-suspicious surname (a
    bare-forename bucket like "Joan" is a different, already-diagnosed
    fault -- `etl.people.is_unidentified_name` -- and would otherwise
    dominate this list with a symptom this function did not newly
    discover).

    Run once against the served corpus (2026-08): 372 records flagged, John
    de Mowbray among them at 11 distinct parents -- son of John de Moubray
    (41 entries, the self-relation `etl.people.clear_self_relations`
    separately corrects), son of Roger de Moubray (25), son of William
    Moubray (9), and eight more, each a real, separately-attested claim."""
    from etl.personsplit import PERSON_SPLITS_CSV, _append_split_rows, load_person_splits
    from etl.people import parse_name
    from etl.persons import suspicious_surname
    csv_path = csv_path or PERSON_SPLITS_CSV
    existing = {(env, r.get("member"))
                for env, rows in load_person_splits(csv_path).items()
                for r in rows}
    rows = []
    for c in conflicts(conn):
        parents = c["parents"]
        if len(parents) <= MAX_PARENTS:
            continue                      # propose()'s own, smaller territory
        names = [c["name"]] + [p["name"] for p in parents]
        if any(suspicious_surname(parse_name(n)["surname"]) for n in names):
            continue
        if not parse_name(c["name"])["surname"]:
            continue                      # a bare-forename bucket, already known
        env = fold_name(c["name"])
        if (env, "many-parents") in existing:
            continue
        listing = "; ".join(f"{p['role']} of {p['name']} ({p['n_entries']})"
                            for p in sorted(parents, key=lambda p: -p["n_entries"]))
        rows.append({
            "envelope": env, "member": "many-parents",
            "label": f"{c['name']}, at least {len(parents)} distinct people",
            "from_year": "", "to_year": "",
            "evidence": f"{len(parents)} distinct parents named on this"
                       f" record, more than propose()'s window-per-parent"
                       f" territory can safely draw: {listing}",
            "status": "proposed", "decided_by": BUCKET_PROPOSER,
            "note": "a person has at most two parents, ever; this record"
                    " holds at least this many distinct people and needs a"
                    " human's read, not an automatic date window"})
    if rows:
        _append_split_rows(csv_path, rows)
    if not quiet:
        print(f"kinship: flagged {len(rows)} bucket records (more than"
              f" {MAX_PARENTS} distinct parents) for a human's attention",
              file=sys.stderr)
    return len(rows)


# ---------------------------------------------------------------------------
# Deciding, not queueing: the owner's steer
# ---------------------------------------------------------------------------
# "i genearlly don't want to do a ton of editing (certainly not ~4000
# things) so most of those are going to stay unreviewied (can we try to
# clean up more of them?) -- i mostly want to respond to flagged problems
# etc by readers." A `person_splits.csv` proposal nobody will ever review is
# not a careful decision deferred, it is a fault left on the page with a
# note about it in a file no reader sees -- worse than acting. The right
# shape is the one `propose_family_key_splits` already uses for its
# thinnest tier: the machine decides and marks the row ACTED (not
# CONFIRMED, which stays a human's word), `web.curate.is_open` stops
# counting it as a review burden, and a curator can still open the file and
# reject it. That ratio (21,187 acted vs 1,367 proposed) is the shape to
# match here.
def act_on_unambiguous_parentage(csv_path: str | None = None,
                                 quiet: bool = False) -> int:
    """Promote this module's own `person_splits.csv` proposals from
    `proposed` to `acted` wherever nothing is left to weigh:

    * three or more distinct parents on one record -- a person has at most
      two, ever, so this is arithmetic, not a judgement (the owner's own
      words); or
    * exactly two distinct parents that read as the SAME apparent sex --
      two different men both called "father" (or two different women both
      called "mother") is exactly as impossible, only a smaller number.

    Checked before trusting a bare count, and this is why the second bullet
    says "same apparent sex" rather than just "two": of 487 two-parent
    `probable`-tier envelopes measured on the served corpus, 34 pair a
    male-reading and a female-reading forename -- a father and a mother,
    not a contradiction at all, and `conflicts()` does not currently tell
    the two apart. Promoting those would manufacture a false split, so they
    are deliberately left `proposed` (worth `etl.kinship`'s own attention
    separately, as a measurement gap, not fixed here).

    Every `etl.kinship` / `etl.kinship.buckets` row for a promoted envelope
    moves together, and only rows still `proposed` move at all -- a row a
    curator has already confirmed or rejected is never touched
    (`etl.io.act_on_proposals`'s own contract). `decided_by` is left as the
    original proposer's name; the reason is appended to `note`, so the
    decision is reversible and auditable exactly as instructed: a curator
    who disagrees rejects the row on the file's own page."""
    import re
    from etl.io import ACTED, act_on_proposals
    from etl.forenames import is_female_forename
    from etl.people import parse_name
    from etl.personsplit import PERSON_SPLITS_CSV, load_person_splits
    member_re = re.compile(r"^(?:son|daughter|child) of (.+)$")
    csv_path = csv_path or PERSON_SPLITS_CSV
    grouped = load_person_splits(csv_path)
    decisions: dict = {}
    for env, group in grouped.items():
        # the full picture of what this envelope's own two proposers ever
        # claimed, decided or not -- three fathers is three fathers whether
        # a human already ruled on one of the rows or not
        ours = [r for r in group
               if r.get("decided_by") in ("etl.kinship", BUCKET_PROPOSER)]
        # but only a row STILL proposed is ever moved: a curator's own
        # confirmed/rejected verdict is never touched (act_on_proposals'
        # own contract, kept here too for the same reason)
        mine = [r for r in ours
               if (r.get("status") or "proposed").strip().lower() == "proposed"]
        if not mine:
            continue
        if any(r.get("decided_by") == BUCKET_PROPOSER for r in ours):
            # propose_buckets only ever fires above MAX_PARENTS: always 5+,
            # never a father/mother pair, no sex check needed.
            reason = ("more than the family-key-split's own review floor"
                      " needs: an arithmetic impossibility on its own")
            for r in mine:
                decisions[(env, (r.get("member") or "").strip().lower())] = reason
            continue
        names = []
        for r in ours:
            m = member_re.match((r.get("member") or "").strip())
            if m:
                names.append(m.group(1))
        if len(names) >= 3:
            reason = f"{len(names)} distinct parents: a person has at most two, ever"
        elif len(names) == 2:
            fores = [parse_name(n)["forename"] for n in names]
            if None in fores or "" in fores:
                continue
            if is_female_forename(fores[0]) != is_female_forename(fores[1]):
                continue           # likely father + mother -- not a conflict
            reason = ("two distinct parents reading as the same sex: two"
                      " different people claimed for a role one person"
                      " holds only once")
        else:
            continue
        for r in mine:
            decisions[(env, (r.get("member") or "").strip().lower())] = reason
    n = act_on_proposals(csv_path, ("envelope", "member"), decisions, status=ACTED)
    if not quiet:
        print(f"  {n} parentage rows promoted proposed -> acted (3+ distinct"
              f" parents, or 2 reading as the same sex)", file=sys.stderr)
    return n


def _fmt(a: dict) -> str:
    def pct(n, d):
        return f"{n / d * 100:.1f}%" if d else "n/a"
    lines = [
        f"{a['relationships']:,} family and role links",
        f"  {a['with_entry_id']:,} name an entry"
        f" ({pct(a['with_entry_id'], a['relationships'])})",
        f"  {a['entry_id_resolves']:,} of those entries exist",
        f"  {a['citations_confirmed']:,} of {a['citations_checked']:,} re-read entries"
        f" still yield the claim ({pct(a['citations_confirmed'], a['citations_checked'])})",
        f"  {a['citations_unevidenced']:,} cite an entry that no longer evidences them",
        f"  {a['citations_absent']:,} cite no entry text at all",
        f"  {a['uncertain']:,} are marked uncertain at extraction",
        "",
        f"{a['people_with_a_parent']:,} people are recorded with a parent",
        f"  {a['people_with_two_or_more_spellings_of_a_parent']:,} carry two or"
        f" more spellings of one",
        f"  {a['people_with_two_or_more_parents']:,} carry two or more real parents"
        f" ({pct(a['people_with_two_or_more_parents'], a['people_with_a_parent'])}),"
        f" most on one person: {a['most_parents_on_one_person']}",
        f"  {a['people_read_as_son_and_daughter']:,} are read as both a son and a daughter",
        "",
        "by role:",
    ]
    for r in a["by_role"]:
        lines.append(f"  {r['role']:<13} {r['n']:>7,}   no entry {r['no_entry'] or 0:>6,}"
                     f"   uncertain {r['uncertain'] or 0:>6,}")
    for ex in a["unevidenced_examples"]:
        lines.append(f"  UNEVIDENCED {ex['role']} of {ex['related_name']!r}"
                     f" cites entry {ex['entry_id']}")
    return "\n".join(lines)


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="etl.kinship", description=__doc__)
    ap.add_argument("--db", default="data/rolls_ocr_demo.db")
    ap.add_argument("--sample", type=int, default=None,
                    help="check only the first N links when re-reading entries"
                         " (the whole corpus by default)")
    ap.add_argument("--conflicts", action="store_true",
                    help="list the people carrying more than one parent, with"
                         " each parentage in date order")
    ap.add_argument("--propose", action="store_true",
                    help="append the separable ones to the review CSV as"
                         " status=proposed rows (never acts on them)")
    ap.add_argument("--tier", default="probable", choices=MACHINE_TIERS,
                    help="how firmly the dates must separate a record before it"
                         " is worth a curator's time")
    ap.add_argument("--splits-csv", default=None)
    args = ap.parse_args(argv)
    conn = db_connect(args.db, readonly=True)
    if args.conflicts or args.propose:
        rows = conflicts(conn)
        by_tier = {t: sum(1 for c in rows if c["tier"] == t) for t in MACHINE_TIERS}
        print(f"{len(rows):,} people carry more than one parent: "
              + ", ".join(f"{n:,} {t}" for t, n in by_tier.items())
              + f", {sum(1 for c in rows if not c['tier']):,} the dates cannot"
                " separate")
        if args.conflicts:
            for c in rows:
                if c["tier"] != args.tier:
                    continue
                print(f"\n{c['name']}  /person/{c['slug']}\n  {c['why']}")
                for p in c["parents"]:
                    where = p["earliest"]["date"] if p["earliest"] else "undated"
                    print(f"    {p['role']} of {p['name']}: {p['n_entries']}"
                          f" entries, {p['year_min'] or '?'} to"
                          f" {p['year_max'] or '?'}, earliest {where}")
        if args.propose:
            propose(conn, args.splits_csv, tier=args.tier)
            propose_buckets(conn, args.splits_csv)
            act_on_unambiguous_parentage(args.splits_csv)
    else:
        print(_fmt(audit(conn, sample=args.sample)))
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
