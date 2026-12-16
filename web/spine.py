"""A person's life, read as plain data. Pure query, no request object.

`profile(conn, person_id)` returns the whole page except the entry list --
identity and its doubt, the structured facts (family, offices, holdings), the
reconstructed lives for the timeline, and the appellations that sort one name
into its several people. `person_entries(...)` returns one filterable, sortable
page of the entries that name the person.

There was an `entries_index(...)` here that returned a sampled index of the
dated entries so a client-side timeline brush could filter without a
round-trip. Removed 13 September 2026: the brush was replaced by the shared
timebar, which submits to the route and re-queries, so filtering client-side
is the thing that pattern exists to avoid. Nothing had called it since, and
it carried a cap of 1,500 that sampled one entry in N above that figure,
which is below what real people hold (Hugh le Despenser has 2,325).

Two rules from the code review of the old page hold here:
  * every named entity is a link, with a `/people?q=` search fallback when it
    has no profile -- nothing renders as dead text;
  * object identities are resolved in ONE batched query, never one-per-fact.

Read from the tables the public database actually carries -- `person_fact`,
`person_relationships`, `person_lives`, `entry_appellation`, `entry_persons` --
so the page is populated on the served corpus, not only on a spine rebuild.
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import defaultdict

from etl.phonetic import skeleton

from etl.canonical import canonical_sql, fold_group, fold_head, place_county_sql
from etl.db import table_exists
from etl.precompute import read_subject_facts, subject_facts_live
from etl.taxonomy import NODE_DEF
from .db import memo_whole_corpus
from .seo import count_of
from .offices import office_resolver
from .people import kin_display_name, entry_count

# ── small helpers ─────────────────────────────────────────────────────────

def authority_record(url: str | None) -> str | None:
    """A URL only where it names a RECORD, never a search for a name.

    `persons.odnb_url` and `persons.wikidata_url` are filled for ALL 293,705
    persons, and 293,668 of the ODNB values and 293,663 of the Wikidata ones
    are a search box with the name typed into it:
    `oxforddnb.com/search?q=Hugh+le+Despenser`. So every person page offered
    "Oxford DNB" and "Wikidata" as though an authority record existed. For
    these people it almost never does, and nothing flagged it because the
    search page loads: a link that always resolves and never answers is worse
    than no link, because it implies a record.

    Real, and still shown: 37 ODNB (/view/10.1093/ref:odnb/942) and 42
    Wikidata (/wiki/Q...). The other 587,331 are dropped.
    """
    if not url:
        return None
    u = url.strip()
    if "/view/10.1093/ref:odnb/" in u:
        return u
    if re.search(r"/wiki/Q\d+$", u):
        return u
    return None


def _has(conn, table: str) -> bool:
    """Whether the corpus carries this table.

    Was its own copy of the sqlite_master lookup, which is the "open-code
    this SQL a dozen ways" that etl.db.table_exists was written to end --
    and this file calls it 24 times on a person page, so it was 24 round
    trips to sqlite_master for a set that cannot change while a request
    runs. table_exists now caches the table list against the database's
    path and schema version, so the same 24 calls are one read.

    Kept as a one-line alias rather than replaced at 24 call sites: the
    name reads well at the point of use and the indirection costs nothing.
    """
    return table_exists(conn, table)


def _has_col(conn, table: str, col: str) -> bool:
    """Whether a column exists -- so a corpus built before a column was added
    keeps working instead of erroring on a hard SELECT."""
    try:
        return any(r[1] == col for r in conn.execute(f"PRAGMA table_info({table})"))
    except sqlite3.OperationalError:
        return False


def _slugs(conn, ids) -> dict:
    """{person_id: slug} for a set of ids, in one query (no per-row lookups)."""
    ids = [i for i in {*ids} if i]
    if not ids:
        return {}
    q = ",".join("?" * len(ids))
    return {r["id"]: r["slug"] for r in conn.execute(
        f"SELECT id, slug FROM persons WHERE id IN ({q})", ids)}


def _slug_names(conn, ids) -> dict:
    """{person_id: (slug, display_name)} in one query -- so a relative that
    resolves to a record is named as THAT record names itself, and the spelling
    the clause used can be kept as a spelling, not a second person."""
    ids = [i for i in {*ids} if i]
    if not ids:
        return {}
    q = ",".join("?" * len(ids))
    # a corpus (or a minimal test fixture) without a display_name column falls
    # back to the canonical name, the same graceful degradation the rest of the
    # spine uses for columns that ride a rebuild.
    disp = "display_name" if _has_col(conn, "persons", "display_name") else "canonical_name"
    return {r["id"]: (r["slug"], r["dn"] or r["canonical_name"])
            for r in conn.execute(
        f"SELECT id, slug, {disp} AS dn, canonical_name FROM persons"
        f" WHERE id IN ({q})", ids)}


def _search(name: str) -> str:
    """The fallback link for a named person with no profile of their own."""
    from urllib.parse import quote
    return "/people?q=" + quote((name or "").strip())


def _norm(name: str) -> str:
    """Fold the commonest OCR spelling split so 'le Dispenser' and
    'le Despenser' do not show as two different relatives."""
    return re.sub(r"\bDispens", "Despens", (name or "").strip())


def _year(s):
    return int(s[:4]) if s and s[:4].isdigit() else None


def _rg(row, key, default=None):
    """A column value, or a default where a leaner corpus (or a test fixture)
    lacks the column -- the same graceful degradation the rest of the spine uses
    so a page populates on whatever the served database happens to carry."""
    try:
        return row[key]
    except (IndexError, KeyError):
        return default


# ── the profile ───────────────────────────────────────────────────────────

def profile(conn, person_id: int) -> dict:
    p = conn.execute(
        "SELECT id, slug, canonical_name, date_min, date_max, n_entries,"
        " n_acts, odnb_url, wikidata_url, titles, status, is_religious,"
        " name_inferred, entry_count FROM persons WHERE id=?",
        (person_id,)).fetchone()
    if not p:
        return {}

    # etl.people's own verdict: a record that is a forename and nothing else is
    # a bucket of many people, not one. The column rides a rebuild, so a corpus
    # built before it behaves as today. The entries stay (they are real
    # readings, reachable below); the apparatus read off "one record is one
    # person" -- the kin, the family, the co-occurrence -- is suppressed.
    unident = False
    if _has_col(conn, "persons", "unidentified"):
        r = conn.execute("SELECT unidentified FROM persons WHERE id=?",
                         (person_id,)).fetchone()
        unident = bool(r and r["unidentified"])

    apps = _appellations(conn, person_id)          # also feeds per-life labels
    ident = _identity(conn, p, apps, unidentified=unident)
    if unident:
        return dict(
            identity=ident, conflation=None,
            authority=_authority(conn, person_id),
            family=[], offices=[], holdings=[], lives=[],
            appellations=apps["counts"],
            variants=_variants(conn, person_id, p["canonical_name"]),
            families=[], places=_places(conn, person_id),
            associates=[], aliases=[], successions=[],
        )
    return dict(
        identity=ident,
        conflation=_conflation(conn, person_id, ident["y0"], ident["y1"]),
        authority=_authority(conn, person_id),
        family=_family(conn, person_id),
        offices=_offices(conn, person_id),
        holdings=_holdings(conn, person_id),
        lives=_lives(conn, person_id, apps["by_year"]),
        appellations=apps["counts"],
        variants=_variants(conn, person_id, p["canonical_name"]),
        families=_families(conn, person_id),
        places=_places(conn, person_id),
        associates=_associates(conn, person_id),
        aliases=_aliases(conn, person_id),
        successions=_successions(conn, person_id),
    )


def own_years(conn, person_id: int) -> tuple:
    """The first and last year of the entries a person's page lists:
    counted, and dated with some confidence (decision 3). The person page
    and the lists that name a person (/people, /browse) all print these."""
    sure = (" AND coalesce(e.date_confidence, '') <> 'uncertain'"
            if _has_col(conn, "entries", "date_confidence") else "")
    row = conn.execute(
        "SELECT MIN(e.year), MAX(e.year) FROM entry_persons ep"
        " JOIN entries e ON e.id = ep.entry_id"
        f" WHERE ep.person_id = ? AND {canonical_sql(conn, 'e')}"
        " AND e.year IS NOT NULL" + sure, (person_id,)).fetchone()
    return (row[0], row[1]) if row and row[0] else (None, None)


def _identity(conn, p, apps, unidentified=False) -> dict:
    # A PERSON'S YEARS ARE THEIR OWN ENTRIES'. persons.date_min and date_max
    # are an envelope that can reach past every entry the page lists:
    # /person/alice-de-warenna said "named 1265 to 1365" over one entry of
    # 23 October 1365, and 4,257 people named once carried a span of more
    # than a year (SEO audit, 10 December 2026, item 16).
    y0, y1 = own_years(conn, p["id"])
    # the count the page can actually list and reach: the canonical entries,
    # as the search and the entries page count them, not the stale
    # persons.n_entries denormalisation (which overcounts by ~1,200 for Hugh)
    n_entries = entry_count(conn, p["id"])
    variants = [r["variant_name"] for r in conn.execute(
        "SELECT variant_name FROM person_variants WHERE person_id=?"
        " ORDER BY frequency DESC LIMIT 8", (p["id"],))] if _has(conn, "person_variants") else []
    variants = [v for v in variants if v and v != p["canonical_name"]][:5]

    # doubt: how many distinct men this one name reconstructs into
    lives = conn.execute(
        "SELECT count(*) n FROM person_lives WHERE person_id=?",
        (p["id"],)).fetchone()["n"] if _has(conn, "person_lives") else 0
    doubt = None
    if lives and lives > 1:
        doubt = dict(men=lives)

    # titles the person was styled with, cleaned of exact-duplicate spellings
    # THROUGH THE CORPUS'S OWN RESOLVER, not a second spelling rule here.
    # This deduped on `re.sub(r"[^a-z]", "", t.lower())`, which is exact
    # after punctuation, so a person's titles listed "Earl of Win", "Earl of
    # Winchestef" and "Earl of Winchester" as three dignities. Owner-
    # reported 2026-08-10 and still open on 2026-09-26.
    #
    # `etl.offices` already folded those: `offices.also_known_as` records
    # "Earl of Winchestef" under Earl of Winchester across 1,682 offices,
    # and `web.offices.office_resolver` reads it -- and says so in its own
    # docstring, naming this very pair. The resolver was written for this
    # and this page never called it. Asked here, it answers "Earl of
    # Winchester" for all three.
    #
    # A title the corpus cannot place (a bare "Chancellor", held by many at
    # once and not an office OF anywhere) keeps its own text: resolving to
    # None must not delete a title.
    resolve = office_resolver(conn)
    titles, seen = [], set()
    for t in (p["titles"] or "").split(";"):
        t = t.strip()
        if not t or len(t) <= 3:
            continue
        label = resolve(t) or t
        k = re.sub(r"[^a-z]", "", label.lower())
        if k not in seen:
            seen.add(k)
            titles.append(dict(label=label,
                               slug=re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")))
    return dict(
        id=p["id"], slug=p["slug"], name=p["canonical_name"],
        y0=y0, y1=y1, n_entries=n_entries, n_acts=p["n_acts"],
        odnb=authority_record(p["odnb_url"]),
        wikidata=authority_record(p["wikidata_url"]),
        titles=titles[:5], variants=variants, doubt=doubt,
        verified=(p["status"] == "confirmed"),
        single=(p["entry_count"] == 1),
        religious=bool(p["is_religious"]),
        name_inferred=bool(p["name_inferred"]),
        unidentified=unidentified)


def _matchword(confidence) -> str:
    """The site's three words for how sure an external match is -- the same
    three the relationship and date badges use -- named for what they grade.
    Wikidata gives a float; the biographical registers a word."""
    if isinstance(confidence, str):
        return {"confirmed": "exact", "identified": "exact",
                "probable": "inferred", "likely": "inferred",
                "possible": "uncertain"}.get(confidence.lower(), "uncertain")
    c = confidence or 0
    return "exact" if c >= 0.9 else "inferred" if c >= 0.5 else "uncertain"


def _authority(conn, person_id: int) -> dict | None:
    """Named candidate identities beyond the rolls: the Wikidata records this
    name may be (several is normal -- a grandfather, a father and a son of one
    name), each NAMED and described so 'Wikidata · Wikidata' is not the only
    choice offered; plus any biographical-register match. This is where the
    resolved authority IDs (QIDs) live -- leads to check, not asserted identity."""
    cands, bios = [], []
    if _has(conn, "person_same_as"):
        _rel = ", relation" if _has_col(conn, "person_same_as", "relation") else ""
        rows = conn.execute(
            f"SELECT external_uri, confidence{_rel} FROM person_same_as"
            " WHERE person_id=? ORDER BY confidence DESC, external_uri",
            (person_id,)).fetchall()
        # the years these entries run over: a name match will happily propose a
        # man born a century too late, so where both are known and cannot meet,
        # we say so on the badge's title instead of ranking him a likely lead.
        per = conn.execute("SELECT date_min, date_max FROM persons WHERE id=?",
                           (person_id,)).fetchone()
        py0 = _year(per["date_min"]) if per else None
        py1 = _year(per["date_max"]) if per else None
        qids = [m.group(1) for r in rows
                for m in [re.search(r"(Q\d+)$", r["external_uri"] or "")] if m]
        labels = {}
        if _has(conn, "wikidata_labels") and qids:
            labels = {r["qid"]: r for r in conn.execute(
                "SELECT qid, label, description, birth_year, death_year"
                " FROM wikidata_labels WHERE qid IN (%s)"
                % ",".join("?" * len(qids)), qids)}
        for r in rows:
            m = re.search(r"(Q\d+)$", r["external_uri"] or "")
            qid = m.group(1) if m else None
            lab = labels.get(qid) if qid else None
            yrs = None
            if lab and (lab["birth_year"] or lab["death_year"]):
                yrs = f'{lab["birth_year"] or "?"} to {lab["death_year"] or "?"}'
            # graded in the site's three words, off the RELATION (a resolved
            # sameAs is exact) then the confidence -- never a fourth word.
            rel = (r["relation"] if _rel else "").lower()
            conf = r["confidence"] or 0
            match = ("exact" if rel == "sameas"
                     else "inferred" if conf >= 0.6 else "uncertain")
            # dates that cannot meet these entries: a finding about the dates,
            # not a fourth confidence word -- it downgrades and says why.
            meets = True
            if lab and py0 and (lab["birth_year"] or lab["death_year"]):
                b, d = lab["birth_year"], lab["death_year"]
                if (d and d < py0) or (b and b > (py1 or py0)):
                    meets = False
            if not meets:
                match = "uncertain"
            cands.append(dict(uri=r["external_uri"], qid=qid,
                              label=(lab["label"] if lab else None) or "Wikidata record",
                              description=(lab["description"] if lab else None),
                              years=yrs, match=match, meets=meets))
    if _has(conn, "person_biography"):
        bios = [dict(name=r["headword_name"], offices=r["offices"],
                     year=r["register_year"], url=r["source_url"],
                     register=r["register"], match=_matchword(r["confidence"]))
                for r in conn.execute(
                "SELECT headword_name, offices, register_year, source_url, register,"
                " confidence FROM person_biography WHERE person_id=?"
                " ORDER BY confidence DESC LIMIT 6", (person_id,))]
    if not cands and not bios:
        return None
    return dict(candidates=cands[:8], biography=bios)


# role in person_relationships is the SUBJECT's role toward related_name:
#   husband -> related is a wife; parent/mother/father -> related is a child;
#   son/daughter/child -> related is a parent; sibling/brother/sister -> a
#   sibling; the extended kin fold into one 'kin' rung; and the ties the record
#   states that are not kinship at all (beneficiary of a grant, complainant,
#   servant) into 'ties', so NO stated relationship is dropped from the page.
_FAM_ROLE = {
    "husband": "spouses", "wife": "spouses", "spouse": "spouses",
    "parent": "children", "mother": "children", "father": "children",
    "son": "parents", "daughter": "parents", "child": "parents",
    "sibling": "siblings", "brother": "siblings", "sister": "siblings",
    "kinsman": "kin", "kinswoman": "kin", "kin": "kin", "cousin": "kin",
    "heir": "kin", "uncle": "kin", "aunt": "kin", "uncle or aunt": "kin",
    "nephew": "kin", "niece": "kin", "nephew or niece": "kin",
    "grandson": "kin", "granddaughter": "kin",
    "beneficiary": "ties", "complainant": "ties", "servant": "ties",
}
_FAM_ORDER = ("spouses", "children", "parents", "siblings", "kin", "ties")
_FAM_LABEL = {"spouses": "Married", "children": "Children",
              "parents": "Parents", "siblings": "Siblings",
              "kin": "Kin", "ties": "Other ties"}


# One particle lexicon, in etl/nameparts.py. This was a second copy,
# and a shorter one: it never knew "atten", "ate", "der", "di", "da"
# or "les", so those stayed in a foldkey and split one name in two.
from etl.nameparts import FOLD_STOP_TOKENS as _PARTICLES


def _foldkey(name: str) -> str:
    """Merge spelling variants of one name -- 'Ewell'/'Ewell'', 'le Dispenser'/
    'le Despenser', 'Andrew de Saukevill'/'Andrew Sakeville' -- so two clauses
    do not become two relatives and the entries attesting them are counted
    once. The particles are dropped and each word is reduced to its phonetic
    skeleton (etl.phonetic), which is how the family pages already decide that
    Sackville, Sakeville and Saukevill are one name. The fold is only ever
    applied within one relationship bucket of one person's page, so a husband
    Andrew and a son Andrew, being in different buckets, stay two men."""
    words = [w for w in re.sub(r"[^a-z0-9 ]", " ", _norm(name).lower()).split() if w not in _PARTICLES]
    return "".join(skeleton(w) if w.isalpha() else w for w in words) or re.sub(r"[^a-z0-9]", "", _norm(name).lower())


def _family(conn, person_id: int) -> list:
    """Family grouped for reading. Each relative links (resolved -> their page,
    otherwise a name search) and CITES the entries it was read from: one source
    is a single link, several open a disclosure listing every one, earliest
    dated first. Enriched with the years, whether the tie is inferred or an
    uncertain reading; spelling variants merged; nameless ties (a beneficiary
    with no name) kept by their role so nothing stated is dropped."""
    if not _has(conn, "person_relationships"):
        return []
    rows = conn.execute(
        "SELECT pr.role, pr.related_name, pr.related_person_id, pr.entry_id,"
        "  pr.event_type, COALESCE(pr.inferred,0) inf, COALESCE(pr.uncertain,0) unc,"
        "  e.slug, e.entry_date, e.year"
        " FROM person_relationships pr LEFT JOIN entries e ON e.id=pr.entry_id"
        " WHERE pr.person_id=?", (person_id,)).fetchall()
    names = _slug_names(conn, [r["related_person_id"] for r in rows])
    self_row = conn.execute(
        "SELECT canonical_name" + (", surname" if _has_col(conn, "persons", "surname") else "")
        + " FROM persons WHERE id=?", (person_id,)).fetchone()
    self_name = (self_row["canonical_name"] or "").lower()
    self_surname = _rg(self_row, "surname") or ""

    # group by (bucket, folded name-or-role); collect DISTINCT attesting entries
    groups: dict[str, dict] = defaultdict(dict)   # bucket -> key -> aggregate
    for r in rows:
        bucket = _FAM_ROLE.get(r["role"])
        if not bucket:
            continue
        raw = (r["related_name"] or "").strip()
        named = bool(raw)
        if named and _norm(raw).lower() == self_name:
            continue
        # "to Hugh le Despenser the elder and to Hugh his son": a kinsman the
        # clause names by forename alone takes the surname at the top of the
        # page (kin_display_name's three guards say when) and is marked
        # inferred for it, so he is not a second line for a man already listed
        # under his full name.
        supplied = ""
        if named:
            raw, supplied = kin_display_name(raw, r["related_person_id"],
                                             r["role"], self_surname)
        name = _norm(raw) if named else r["role"]
        key = _foldkey(raw) if named else "role:" + r["role"]
        g = groups[bucket].setdefault(key, dict(
            name=name, role=r["role"], named=named, pid=r["related_person_id"],
            entries={}, inf=False, unc=False, y0=None, y1=None, death=False,
            spellings=[]))
        if named and name not in g["spellings"]:
            g["spellings"].append(name)
        if r["inf"] or supplied:
            g["inf"] = True
        if (r["event_type"] or "") == "death":
            g["death"] = True
        if r["unc"]:
            g["unc"] = True
        if r["year"] is not None:
            g["y0"] = r["year"] if g["y0"] is None else min(g["y0"], r["year"])
            g["y1"] = r["year"] if g["y1"] is None else max(g["y1"], r["year"])
        if r["entry_id"] and r["entry_id"] not in g["entries"]:
            g["entries"][r["entry_id"]] = dict(slug=r["slug"], entry_date=r["entry_date"])

    out = []
    for b in _FAM_ORDER:
        people = []
        for g in groups[b].values():
            ents = sorted(g["entries"].values(),
                          key=lambda e: (e["entry_date"] is None, e["entry_date"] or ""))
            pid = g["pid"]
            resolved = pid in names
            # a resolved relative is named as HER OWN record names her; the
            # clause spelling is kept as a spelling, not minted a second person.
            name = g["name"]
            if resolved:
                slug, disp = names[pid]
                href = f"/person/{slug}"
                name = disp or g["name"]
            else:
                href = _search(g["name"]) if g["named"] else None
            # every clause spelling the fold gathered, kept as a spelling
            others = [s for s in g["spellings"] if s != name]
            also_spelled = ", ".join(others) or None
            people.append(dict(
                name=name, role=g["role"], named=g["named"], href=href,
                resolved=resolved, also_spelled=also_spelled,
                n=len(ents), n_entries=len(ents),
                entries=ents, y0=g["y0"], y1=g["y1"],
                inferred=g["inf"], uncertain=g["unc"], death_event=g["death"]))
        if people:
            people.sort(key=lambda p: -p["n"])
            out.append(dict(key=b, label=_FAM_LABEL[b], people=people))
    return out


# The kin as the profile assembles them, for a page that is not the profile:
# the connections page draws the life chart from 2026-09-17 and needs exactly
# this, not the whole `profile()` and its dozen other queries.
relations = _family


def _families(conn, person_id: int) -> list:
    """The surname grouping(s) this person belongs to, linked to the family page
    -- reachability the old page carried and the first spine cut dropped."""
    try:
        r = conn.execute("SELECT surname_key FROM persons WHERE id=?",
                         (person_id,)).fetchone()
    except sqlite3.OperationalError:
        return []                        # a corpus without the surname grouping
    key = r["surname_key"] if r else None
    if not key:
        return []
    label = None
    if _has(conn, "family_labels"):
        lr = conn.execute("SELECT label FROM family_labels WHERE surname_key=?"
                          " ORDER BY votes DESC LIMIT 1", (key,)).fetchone()
        label = lr["label"] if lr else None
    return [dict(key=key, label=label or key)]


def _variants(conn, person_id: int, canonical: str) -> list:
    """The spellings this one name is written as, with counts -- so a searcher
    can see why a spelling resolved here. From person_variants, canonical elided."""
    if not _has(conn, "person_variants"):
        return []
    out = []
    for r in conn.execute(
            "SELECT variant_name v, frequency f FROM person_variants"
            " WHERE person_id=? ORDER BY frequency DESC LIMIT 20", (person_id,)):
        if r["v"] and r["v"] != canonical:
            out.append(dict(name=r["v"], n=r["f"]))
    return out


def _places(conn, person_id: int) -> list:
    """Where the person's entries are placed, most-attested first, each linking
    its place page."""
    if not _has(conn, "locations"):
        return []
    return [dict(slug=r["slug"], name=r["canonical_name"], county=r["county"], n=r["n"])
            for r in conn.execute(
        "SELECT l.slug, l.canonical_name, l.county, count(*) n"
        " FROM entry_persons ep JOIN entries e ON e.id=ep.entry_id"
        "  JOIN locations l ON l.id=e.location_id"
        " WHERE ep.person_id=? GROUP BY l.id ORDER BY n DESC LIMIT 12", (person_id,))]


def _associates(conn, person_id: int) -> list:
    """The people who appear in the same entries -- the amateur's main way to
    keep navigating. Co-occurrence over entry_persons, most-shared first, each
    with the count and the years, linked to the person and the shared entries."""
    rows = conn.execute(
        "SELECT ep2.person_id pid, count(*) n, MIN(e.year) y0, MAX(e.year) y1"
        " FROM entry_persons ep1"
        "  JOIN entry_persons ep2 ON ep2.entry_id=ep1.entry_id AND ep2.person_id<>ep1.person_id"
        "  LEFT JOIN entries e ON e.id=ep1.entry_id"
        " WHERE ep1.person_id=? GROUP BY ep2.person_id ORDER BY n DESC LIMIT 12",
        (person_id,)).fetchall()
    names = {r["id"]: (r["slug"], r["canonical_name"]) for r in conn.execute(
        "SELECT id, slug, canonical_name FROM persons WHERE id IN (%s)"
        % ",".join(str(r["pid"]) for r in rows), ()) } if rows else {}
    out = []
    for r in rows:
        nm = names.get(r["pid"])
        if nm:
            out.append(dict(slug=nm[0], name=nm[1], n=r["n"], y0=r["y0"], y1=r["y1"]))
    return out


def _aliases(conn, person_id: int) -> list:
    """Records that hold the same woman under a second husband's name."""
    if not _has(conn, "person_married_alias"):
        return []
    rows = conn.execute(
        "SELECT alias_person_id aid, why FROM person_married_alias WHERE person_id=?",
        (person_id,)).fetchall()
    slugs = _slugs(conn, [r["aid"] for r in rows])
    names = {r["id"]: r["canonical_name"] for r in conn.execute(
        "SELECT id, canonical_name FROM persons WHERE id IN (%s)"
        % ",".join(str(r["aid"]) for r in rows if r["aid"]), ())} if any(r["aid"] for r in rows) else {}
    return [dict(slug=slugs.get(r["aid"]), name=names.get(r["aid"]), why=r["why"])
            for r in rows if r["aid"] in slugs]


def _successions(conn, person_id: int) -> list:
    """The dated handovers this person is party to: who succeeded whom, when,
    by what act -- each citing the entry."""
    if not _has(conn, "person_succession"):
        return []
    return [dict(year=r["year"], slug=r["slug"], son=r["son_name"],
                 father=r["father_name"], act=r["act"], same_name=bool(r["same_name"]))
            for r in conn.execute(
        "SELECT s.year, s.son_name, s.father_name, s.act, s.same_name, e.slug"
        " FROM person_succession s LEFT JOIN entries e ON e.id=s.entry_id"
        " WHERE s.person_id=? ORDER BY s.year LIMIT 20", (person_id,))]


def _offices(conn, person_id: int) -> list:
    """Offices the person held, each linking to its place in that office's own
    succession. Read from office_holders -- the dated fasti table whose holder
    anchors (`#h-<slug>`) the row link aims at -- where the corpus carries it;
    a corpus recording offices only in the reconstructed-life band falls back
    to that. Grouped by office identity so OCR spellings collapse."""
    if _has(conn, "office_holders") and _has(conn, "offices"):
        agg: dict = {}
        for r in conn.execute(
                # COUNTED, NOT REMEMBERED. oh.entry_count is a build-time
                # snapshot and it has drifted: it says Hugh le Despenser holds
                # Earl of Winchester in 338 entries, the Offices held chip said
                # 338, and the page that chip opens can only ever show 238,
                # which is the number of rows office_holder_entries actually
                # has for the pair. Corpus-wide the column sums to 199,265
                # against 160,699 real rows. web/places.py stopped reading
                # locations.entry_count for this exact reason and says so.
                # NO COUNT HERE. analytics.fold_offices recounts every row
                # it returns, over the whole office family and through
                # etl.canonical, so a count asked for here was a second
                # answer to the same question -- and the uncanonical one.
                # Names and ids only; the number comes from the fold.
                "SELECT o.id AS office_id, o.slug, o.canonical_name AS name"
                " FROM office_holders oh JOIN offices o ON o.id=oh.office_id"
                " WHERE oh.person_id=?", (person_id,)):
            if r["slug"] not in agg:
                agg[r["slug"]] = dict(office_id=r["office_id"], name=r["name"],
                                      slug=r["slug"])
        if agg:
            # THROUGH THE SAME FOLD AS THE ENTRIES PAGE. This grouped by
            # `o.slug` and its docstring claimed "Grouped by office identity
            # so OCR spellings collapse", which grouping by slug cannot do:
            # every spelling HAS its own slug. So "Offices held" listed Earl
            # of Winchester (236), Earl of Wyncestre (1) and Earl of Win (2)
            # as three earldoms, while the Ways-in chips on the entries page,
            # built from analytics.fold_offices and the same
            # data/aalt/title_merges.csv, showed one. Two implementations of
            # "which offices did this person hold", and the folding one was
            # not the one on the profile.
            from . import analytics as _an
            from .offices import office_merges
            rows = [{"office_id": v["office_id"], "slug": v["slug"],
                     "canonical_name": v["name"], "first_date": None,
                     "last_date": None} for v in agg.values()]
            folded = _an.fold_offices(conn, rows, office_merges(), person_id)
            return sorted(
                (dict(name=f["canonical_name"], slug=f["slug"],
                      n=f["entry_count"]) for f in folded),
                key=lambda x: -x["n"])[:8]
    if not _has(conn, "person_lives"):
        return []
    agg2: dict = {}
    for r in conn.execute("SELECT band FROM person_lives WHERE person_id=?",
                          (person_id,)):
        for o in (json.loads(r["band"] or "{}").get("offices") or []):
            slug = o.get("office_slug")
            key = slug or o.get("name", "").lower()
            cur = agg2.get(key)
            if not cur:
                agg2[key] = dict(name=o.get("name", ""), slug=slug, n=o.get("n", 1))
            else:
                cur["n"] += o.get("n", 1)
    return sorted(agg2.values(), key=lambda x: -x["n"])[:8]


_HOLD_LABEL = {"lands-in-ward": "lands in ward", "attorney-for": "attorney for",
               "king's-kin": "king’s kin", "kin-of": "kin recorded",
               "owes": "debts", "goes-abroad": "went abroad",
               "dower": "dower", "escheat": "escheat"}


def _holdings(conn, person_id: int) -> list:
    """Counted facts from the parsed layer -- wardships, debts, attorneys."""
    if not _has(conn, "person_fact"):
        return []
    out = []
    for r in conn.execute(
            "SELECT predicate, count(*) n FROM person_fact WHERE person_id=?"
            " GROUP BY predicate ORDER BY n DESC", (person_id,)):
        lab = _HOLD_LABEL.get(r["predicate"])
        if lab:
            out.append(dict(label=lab, predicate=r["predicate"], n=r["n"]))
    return out


def _conflation(conn, person_id: int, y0, y1) -> dict | None:
    """The warning that a record may hold several same-named men -- shown only
    where a curator flagged it, and every number in it MEASURED off the entries
    the page is showing, never read from the stored candidacy row (which ages:
    it once claimed 3,733 entries above a bar reading 3,032). Kept because the
    project's honesty rests on surfacing conflation, not narrating it: this is
    apparatus, not biography."""
    flag = None
    if _has(conn, "person_conflation"):
        r = conn.execute("SELECT headline, detail, evidence FROM person_conflation"
                         " WHERE person_id=?", (person_id,)).fetchone()
        if r:
            flag = dict(headline=r["headline"], detail=r["detail"], evidence=r["evidence"])
    if not flag and _has(conn, "person_split_candidates"):
        r = conn.execute("SELECT evidence FROM person_split_candidates"
                         " WHERE person_id=?", (person_id,)).fetchone()
        if r:
            flag = dict(headline=None, detail=None, evidence=r["evidence"])
    if not flag:
        return None
    try:
        ev = json.loads(flag["evidence"] or "{}")
    except (ValueError, TypeError):
        ev = {}
    # silence: the widest gap between OCCUPIED decades (a measure of the empty
    # stretch no single life spans), off the entries' own years
    decs = sorted({(yr // 10 * 10) for (yr,) in conn.execute(
        "SELECT DISTINCT e.year FROM entry_persons ep JOIN entries e"
        "  ON e.id=ep.entry_id WHERE ep.person_id=? AND e.year IS NOT NULL",
        (person_id,))})
    silence = max((b - a for a, b in zip(decs, decs[1:])), default=0)
    bound = ev.get("death_bound")
    after = None
    if bound:
        # "yet 391 entries carry later dates" is a claim about THIS record,
        # so it counts the way the record counts: through etl.canonical, or
        # the sentence is about a bigger list than the page shows.
        after = conn.execute(
            "SELECT COUNT(DISTINCT e.id) FROM entry_persons ep JOIN entries e"
            "  ON e.id=ep.entry_id WHERE ep.person_id=? AND e.entry_date > ?"
            f"   AND {canonical_sql(conn, 'e')}",
            (person_id, bound)).fetchone()[0]
    span = (y1 - y0) if (y0 and y1 and y1 > y0) else None
    return dict(headline=flag["headline"] or "May combine several people",
                detail=flag["detail"], span=span, silence=silence,
                death_bound=bound, after_death=after)


def _appellations(conn, person_id: int) -> dict:
    """What entries CALL this person, with counts (the sorting facet), plus a
    per-year record so each reconstructed life can be labelled by the
    appellation that dominated its span."""
    counts, by_year = [], defaultdict(list)
    if _has(conn, "entry_appellation"):
        counts = [dict(a=r["appellation"], kind=r["kind"], n=r["n"])
                  for r in conn.execute(
                "SELECT appellation, kind, count(*) n FROM entry_appellation"
                " WHERE person_id=? GROUP BY appellation, kind"
                " ORDER BY n DESC LIMIT 12", (person_id,))]
        if _has(conn, "entries"):
            for r in conn.execute(
                    "SELECT ea.appellation, ea.kind, e.year FROM entry_appellation ea"
                    "  JOIN entries e ON e.id=ea.entry_id"
                    " WHERE ea.person_id=? AND e.year IS NOT NULL", (person_id,)):
                by_year[r["year"]].append((r["appellation"], r["kind"]))
    return dict(counts=counts, by_year=by_year)


def _lives(conn, person_id: int, appel_by_year: dict) -> list:
    """The reconstructed lives for the membrane: span, death, widow, heir, the
    offices of each, and the appellation that dominated its years."""
    if not _has(conn, "person_lives"):
        return []
    out = []
    for r in conn.execute(
            "SELECT seq, y0, y1, death_date, death_slug, widow, n_entries, band"
            " FROM person_lives WHERE person_id=? ORDER BY y0", (person_id,)):
        band = json.loads(r["band"] or "{}")
        # offices of this life, collapsed by office identity
        offs: dict = {}
        for o in (band.get("offices") or []):
            key = o.get("office_slug") or o.get("name", "").lower()
            offs.setdefault(key, dict(name=o.get("name", ""),
                                      slug=o.get("office_slug"), n=0))["n"] += o.get("n", 1)
        offices = sorted(offs.values(), key=lambda x: -x["n"])
        # appellation that dominated this life's span
        tally: dict = defaultdict(int)
        for y in range(r["y0"] or 0, (r["y1"] or 0) + 1):
            for a, kind in appel_by_year.get(y, ()):
                if kind in ("generation", "office", "status"):
                    tally[a] += 1
        appel = max(tally, key=tally.get) if tally else None
        sub = offices[0]["name"] if offices else None
        out.append(dict(
            y0=r["y0"], y1=r["y1"], death=(r["death_date"] or "")[:10] or None,
            death_slug=r["death_slug"], widow=band.get("widow") or r["widow"],
            heir=band.get("heir_who") or band.get("heir"),
            heir_slug=band.get("heir_slug"), n=r["n_entries"],
            offices=offices, appel=appel, sub=sub,
            label=appel or sub or f"{r['y0']} to {r['y1']}"))
    return out


# ── the entries: one filterable, sortable page ────────────────────────────

# WHAT A ROW CAN BE SORTED BY, and the URL says which. Every column the row
# prints, because "i like the sortable list (by every column)" -- and a sort
# that lives in the query string works with scripting off and can be shared,
# which a click-handler cannot. `year-desc` and `length` are kept as they are:
# they are in links already published and in readers' bookmarks.
_ENT_SORT = {
    "year": "e.year IS NULL, e.year, e.entry_date, e.id",
    "year-desc": "e.year IS NULL, e.year DESC, e.entry_date DESC, e.id",
    "length": "length(e.entry_text) DESC",
    "type": "e.primary_type = 'other', e.primary_type, e.year, e.id",
    "type-desc": "e.primary_type = 'other', e.primary_type DESC, e.year, e.id",
    "place": "l.canonical_name IS NULL, l.canonical_name, e.year, e.id",
    "place-desc": "l.canonical_name IS NULL, l.canonical_name DESC, e.year, e.id",
}
# The columns a header offers, in the order they are printed. `dir` is the
# direction a first click asks for: a year list opens earliest-first and a
# count opens largest-first, because that is what a reader wants to see first.
ENT_COLUMNS = (("year", "Year", "asc"), ("type", "Type", "asc"),
               ("place", "Place", "asc"))


def sort_key(sort: str, dir_: str = "") -> str:
    """One `sort=` value out of a column and a direction, either spelling.

    `?sort=year&dir=desc` is the form the redesign settled on; `?sort=year-desc`
    is the form already in published links. Both mean the same thing and both
    arrive here.
    """
    sort = (sort or "year").strip()
    if (dir_ or "").lower().startswith("d") and not sort.endswith("-desc"):
        sort += "-desc"
    return sort if sort in _ENT_SORT else "year"


def sort_state(sort: str) -> tuple:
    """(column, 'asc'|'desc') of a sort value, for marking the active header."""
    sort = sort if sort in _ENT_SORT else "year"
    if sort.endswith("-desc"):
        return sort[:-5], "desc"
    return sort, "asc"


# ── the first clause of an entry ──────────────────────────────────────────
#
# `entries` HAS NO TITLE FIELD, and the link text was therefore the word
# "Entry" -- a database printing itself. What the printed calendars do have is
# a formulaic opening: the act, then who it is to, then what of. So the row is
# composed of the date, the act type, the place of enrolment and the FIRST
# CLAUSE of the text, which is the nearest thing to a title the source
# contains.
_CLAUSE_END = re.compile(r"(?<=[a-z0-9\)\']),\s+(?=(?:to|of|for|and|in|at|by|on|touching|late|with|the|that|granting|appointing|from|until|during|saving|whereas|because|reciting)\b)|(?<=[a-z0-9\)\'])[.;]\s+")


_DANGLING = {"the", "a", "an", "of", "to", "for", "and", "in", "at", "by",
             "on", "with", "from", "his", "her", "their", "said"}


def first_clause(text: str, floor: int = 40, ceiling: int = 180) -> str:
    """The opening clause of an entry, or as much of it as reads as one.

    Cut at the first sentence end or list comma past `floor` characters, so
    "Commission of oyer and terminer to Geoffrey le Scrop, Robert de
    Malberthorp and ..." becomes one readable line rather than a paragraph cut
    mid-word. Never longer than `ceiling`, and a cut is marked so a reader
    knows there is more.
    """
    t = " ".join((text or "").split())
    if not t:
        return ""
    if len(t) <= floor:
        return t
    best = None
    for m in _CLAUSE_END.finditer(t):
        if m.end() >= floor:
            best = m.start() if t[m.start()] in ",.;" else m.end()
            break
    if best is None or best > ceiling:
        cut = t.rfind(" ", floor, ceiling)
        return (t[:cut] if cut > 0 else t[:ceiling]).rstrip(" ,;.") + "\u2026"
    clause = t[:best].rstrip(" ,;.")
    # A clause cut after "by the" reads as a typo, so a dangling connective
    # goes with the cut rather than hanging off the end of the line.
    words = clause.split()
    while len(words) > 6 and words[-1].lower() in _DANGLING:
        words.pop()
    clause = " ".join(words)
    return clause + ("\u2026" if best < len(t) else "")


def clamped_offset(total: int, limit: int, offset: int) -> int:
    """The offset of a page that EXISTS.

    Three result builders below (`entries_where`, `person_entries`,
    `entries_by_tag`) derive the page number FROM the offset they are handed
    (`offset // limit + 1`), and that offset arrives off a query string. So
    /tag/murage?page=99999 asked for row 5,999,880 of 1,733 and the page
    printed "1,733 entries, page 99999 of 29" above an empty list, said
    index,follow, and carried a canonical naming itself: an unbounded set of
    blank addresses, each claiming to be the original of one real page.

    Clamp the offset and the page number, the pager and the canonical all
    come right together, because all three are read off it.
    """
    pages = max(1, (total + limit - 1) // limit)
    return min(max(0, offset), (pages - 1) * limit)


def person_entries(conn, person_id: int, year_from=None, year_to=None,
                   app=None, sort="year", limit=60, offset=0,
                   act_type=None) -> dict:
    """Entries naming the person, narrowable by year-range and appellation and
    sortable. Returns a page plus the total, so the whole set stays reachable.
    A filter narrows; it never hides -- an empty result names its own reason."""
    # the predicate the search applies: second readings and paratext are
    # not listed here either, so this total is the total the deck states
    where = ["ep.person_id = ?", canonical_sql(conn, "e")]
    args: list = [person_id]
    if year_from:
        where.append("e.year >= ?"); args.append(int(year_from))
    if year_to:
        where.append("e.year <= ?"); args.append(int(year_to))
    if app:
        where.append("e.id IN (SELECT entry_id FROM entry_appellation"
                     " WHERE person_id=? AND appellation=?)")
        args += [person_id, app]
    if act_type:
        where.append("e.primary_type = ?"); args.append(act_type)
    w = " AND ".join(where)
    total = conn.execute(
        f"SELECT count(*) FROM entry_persons ep JOIN entries e ON e.id=ep.entry_id"
        f" LEFT JOIN locations l ON l.id = e.location_id"
        f" WHERE {w}", args).fetchone()[0]
    offset = clamped_offset(total, limit, offset)
    # THE ROW SAYS WHAT HAPPENED. Date, act, place of enrolment, opening
    # clause -- the four things the printed calendar puts at the head of an
    # entry. The link text used to be the word "Entry".
    # A corpus built before source_ref was added must still answer, not 500:
    # the reference is a nicety on the row and the entries are the point.
    _ref = ("e.source_ref" if _has_col(conn, "entries", "source_ref")
            else "NULL AS source_ref")
    rows = conn.execute(
        f"SELECT e.id, e.slug, e.year, e.entry_date, e.primary_type,"
        f" l.canonical_name AS place, l.slug AS place_slug,"
        f" substr(e.entry_text,1,400) AS opening, {_ref}"
        f" FROM entry_persons ep JOIN entries e ON e.id=ep.entry_id"
        f" LEFT JOIN locations l ON l.id = e.location_id WHERE {w}"
        f" ORDER BY {_ENT_SORT.get(sort, _ENT_SORT['year'])} LIMIT ? OFFSET ?",
        args + [limit, offset]).fetchall()
    apps = _entry_apps(conn, person_id, [r["id"] for r in rows])
    out = [dict(id=r["id"], slug=r["slug"], year=r["year"],
                date=r["entry_date"], type=r["primary_type"],
                place=r["place"], place_slug=r["place_slug"],
                text=first_clause(r["opening"]), opening=r["opening"],
                # WHICH SCAN THIS READING IS. The fold used to print the
                # slug -- "close-ia_calendarofclo02grea-03138" -- which tells a
                # reader nothing about why there are two. source_ref is the
                # citation the project already computes and distinguishes them
                # exactly: "calendarofclo02grea m.2 p.440" against
                # "calendarofcloser02grea_0 m.21d". Same page, different scan,
                # different membrane reading.
                ref=r["source_ref"],
                apps=apps.get(r["id"], []), readings=[])
           for r in rows]
    out = collapse_readings(out)
    return dict(
        total=total, sort=sort, limit=limit, offset=offset,
        page=offset // limit + 1, pages=max(1, (total + limit - 1) // limit),
        collapsed=sum(len(e["readings"]) for e in out), entries=out)


# ── two readings of one writ, printed once ────────────────────────────────
#
# `1319-11-03` printed twice, indistinguishably, because the corpus holds two
# scans of the same printed inquisition and `entry_identity` gave each its own
# stable id. Discogs's "2 versions" is the answer: ONE row carrying a count
# that opens.
#
# NEVER DELETED. The project's standing rule is that fidelity to the rolls
# governs, and a twice-enrolled writ or a twice-scanned page is marked and
# collapsed AT VIEW TIME, never dropped -- so both readings keep their slugs,
# their citations and their permalinks, and the row links to each.
#
# The test is deliberately narrow: same date, same act type, and openings that
# are 90% identical once case and punctuation are folded away. That last part
# is what the exact-text tests upstream cannot do, because the pair that
# started this reads "220. JouN DE BoyviLt" against "220. John de Boyvill" --
# one OCR pass and one better one. A missed collapse prints a row twice, which
# is what happens today; a wrong collapse hides a real writ. So the threshold
# errs toward printing twice.
_FOLD = re.compile(r"[^a-z0-9]+")


def _fingerprint(text: str) -> str:
    return _FOLD.sub("", (text or "").lower())[:200]


def collapse_readings(rows, ratio: float = 0.90) -> list:
    """Fold second readings of one writ into the first row's `readings` list."""
    from difflib import SequenceMatcher
    groups: dict = defaultdict(list)
    order: list = []
    for r in rows:
        k = (r.get("date") or r.get("year"), r.get("type"))
        if k not in groups:
            order.append(k)
        groups[k].append(r)
    out: list = []
    for k in order:
        bucket = groups[k]
        if len(bucket) == 1:
            out.append(bucket[0])
            continue
        prints: list = []
        for r in bucket:
            fp = _fingerprint(r.get("opening") or r.get("snippet"))
            for kept, kept_fp in prints:
                if SequenceMatcher(None, kept_fp, fp).ratio() >= ratio:
                    kept["readings"].append(r)
                    break
            else:
                prints.append((r, fp))
                out.append(r)
    return out


def _entry_apps(conn, person_id: int, entry_ids) -> dict:
    """{entry_id: [appellation, ...]} for a page of entries, in one query."""
    ids = [i for i in entry_ids if i]
    if not ids or not _has(conn, "entry_appellation"):
        return {}
    q = ",".join("?" * len(ids))
    out: dict = defaultdict(list)
    for r in conn.execute(
            f"SELECT entry_id, appellation FROM entry_appellation"
            f" WHERE person_id=? AND entry_id IN ({q})"
            f" ORDER BY appellation", [person_id, *ids]):
        out[r["entry_id"]].append(r["appellation"])
    return out


def only_in_non_records(conn, person_id: int) -> str | None:
    """The text class of this person's mentions when EVERY one of them sits
    in an entry the edition has already ruled is not a record, else None.

    WHY. `/person/norman-conquest` answers 200 with 71 mentions, and
    Norman Conquest is not a person: it is a line in a printed volume's
    bibliography, and so are `Annales de Burton`, `Monasterii de Waverleia`
    and `Prioratus de Dunstaplia`. Measured 2026-10-10 on the served
    corpus, **1,184 people and 4,051 links** are of this shape.

    THIS DECIDES NOTHING NEW. `entry_text_class` already holds the ruling
    and `entry_profile.html` already prints it in red on the entry. The
    person page simply never inherited it, so the same editorial judgment
    was visible on one page and invisible on the other. Nobody is hidden,
    dropped from an index or deleted: what the edition believes is said on
    both pages instead of one.

    Returns `paratext`, `damaged`, or `mixed`. None when the person has any
    mention in a record, or when the classifier has not reached them --
    which is almost everyone, since `entry_text_class` holds 2,483 rows of
    584,660 (`TODO.md`, the text classifier item).
    """
    if not table_exists(conn, "entry_text_class"):
        return None
    row = conn.execute(
        """SELECT count(*) AS total,
                  sum(CASE WHEN c.text_class IS NOT NULL
                            AND c.text_class <> 'record' THEN 1 ELSE 0 END) AS bad,
                  count(DISTINCT CASE WHEN c.text_class IS NOT NULL
                            AND c.text_class <> 'record' THEN c.text_class END) AS kinds,
                  min(CASE WHEN c.text_class IS NOT NULL
                            AND c.text_class <> 'record' THEN c.text_class END) AS one
             FROM entry_persons ep
             LEFT JOIN entry_text_class c ON c.entry_id = ep.entry_id
            WHERE ep.person_id = ?""", (person_id,)).fetchone()
    if not row:
        return None
    total, bad, kinds, one = row[0], row[1] or 0, row[2] or 0, row[3]
    if not total or bad != total:
        return None
    return one if kinds == 1 else "mixed"


def person_context(conn, person_id: int, slug: str, date_from="", date_to="",
                   app=None, sort="year", page=1, act_type=None,
                   dir_="") -> dict:
    """The whole template context for the person page, as plain data -- one
    place, so the route renders one view. The year filter is the shared
    `entry_filter` timebar (a range you DRAG, one line per year, working without
    JavaScript); the entries below are its server-side result. No request object.
    """
    pr = profile(conn, person_id)
    ident = pr.get("identity", {})
    slug = ident.get("slug", slug)
    sort = sort_key(sort, dir_)
    yf = date_from[:4] if (date_from or "")[:4].isdigit() else ""
    yt = date_to[:4] if (date_to or "")[:4].isdigit() else ""
    if yf and yt and int(yf) > int(yt):     # a window dragged backwards is the
        yf, yt = yt, yf                     # same window, not an empty record
    limit = 60
    offset = max(0, (max(1, page) - 1) * limit)
    entries = person_entries(conn, person_id, yf or None, yt or None,
                             app or None, sort, limit, offset,
                             act_type=act_type or None)
    # ONE measurement, three uses: the rail's ink, the rail's clusters, and
    # the subject filter row under it. Scoped exactly as the list is (second
    # readings and paratext out), so the numbers on the rail and the number in
    # the list head are counting the same entries.
    ytseries = year_type_series(
        conn, f"e.id IN (SELECT entry_id FROM entry_persons WHERE person_id=?)"
              f" AND {canonical_sql(conn, 'e')}", [person_id])
    series = [{"key": r["year"], "n": r["n"]} for r in ytseries]
    from . import analytics as _an
    clusters = _an.year_clusters(ytseries)
    return {
        "id": ident, "conflation": pr.get("conflation"),
        # The edition's existing ruling, carried to the page that never
        # showed it. See only_in_non_records() for why and for the 1,184.
        "not_a_record": only_in_non_records(conn, person_id),
        "authority": pr.get("authority"), "lives": pr.get("lives", []),
        "family": pr.get("family", []),
        "offices": pr.get("offices", []), "holdings": pr.get("holdings", []),
        "appellations": pr.get("appellations", []),
        "variants": pr.get("variants", []), "places": pr.get("places", []),
        "families": pr.get("families", []),
        "associates": pr.get("associates", []), "aliases": pr.get("aliases", []),
        "successions": pr.get("successions", []), "entries": entries,
        "series": series, "clusters": clusters,
        "subjects": subject_counts(ytseries),
        "summary": summary_sentence(
            ident, pr.get("families", []), pr.get("places", []),
            pr.get("family", []),
            span=((ytseries[0]["year"], ytseries[-1]["year"])
                  if ytseries else None)),
        "sort_state": sort_state(sort), "columns": ENT_COLUMNS,
        "here": f"/person/{slug}",
        "search_href": f"/search?person={slug}",
        "years": (ident.get("y0"), ident.get("y1")),
        "windowed": bool(yf or yt),
        # THE SERVED PAGE, NOT THE ASKED-FOR ONE: the pager reads `q.page`
        # and the canonical reads `page` (web/context.py), and person_entries
        # has clamped by here.
        "q": {"date_from": yf, "date_to": yt, "type": act_type or "",
              "app": app or "", "sort": sort, "page": entries["page"]},
        "page": entries["page"],
        # the title carries WHEN (a person record is a conflation envelope, so a
        # bare span would read as a lifespan): "<name>, named <y0>-<y1>"
        "page_title": (
            f'{ident.get("name","Person")}, named {ident["y0"]}'
            + (f' to {ident["y1"]}' if ident.get("y1") and ident["y1"] != ident["y0"] else "")
            if ident.get("y0") else ident.get("name", "Person")),
        "meta_description": _meta(ident, pr.get("offices", []),
                                  pr.get("family", [])),
    }


def _meta(ident, offices, family) -> str:
    """A per-person description (not one template with the name swapped in), so
    two people's pages do not read the same to a search engine: their years,
    their chief office, and their closest kin vary the sentence."""
    name = ident.get("name", "")
    bits = [name]
    if ident.get("y0"):
        span = f'{ident["y0"]}' + (f' to {ident["y1"]}' if ident.get("y1") and ident["y1"] != ident["y0"] else "")
        bits.append(f"named {span}")
    if ident.get("n_entries"):
        bits.append(count_of(ident["n_entries"], "entry", "entries"))
    if offices:
        bits.append("styled " + offices[0]["name"])
    kin = next((g["people"][0]["name"] for g in family if g["people"]), None)
    tail = f" Kin include {kin}." if kin else ""
    return ", ".join(bits) + "." + tail + \
        " Their family, offices, holdings and the entries of the rolls that name them."


def year_histogram(conn, person_id: int) -> list:
    """Every dated entry counted by year: the shape of a life in the record,
    at full resolution (no fixed bins -- the reader sets the range). The hero
    of the page and the surface the brush filters over."""
    return [dict(y=r["year"], n=r["n"]) for r in conn.execute(
        "SELECT e.year, count(*) n FROM entry_persons ep"
        "  JOIN entries e ON e.id=ep.entry_id"
        " WHERE ep.person_id=? AND e.year IS NOT NULL"
        " GROUP BY e.year ORDER BY e.year", (person_id,))]


def year_type_series(conn, scope_sql: str, args) -> list:
    """Per-year counts WITH the act types in them, for the cluster rail.

    One query where the page used to ask two (a year histogram, then an act
    breakdown), because the rail needs both measurements of the same set and
    the clusters are cut on the second one. `scope_sql` is a predicate over
    `e` and its joins, so a person and a family share this.
    """
    rows: dict = {}
    for r in conn.execute(
            f"SELECT e.year AS y, e.primary_type AS t, count(*) AS n"
            f" FROM entries e WHERE e.year IS NOT NULL AND ({scope_sql})"
            f" GROUP BY e.year, e.primary_type ORDER BY e.year", args):
        d = rows.setdefault(r["y"], {"year": r["y"], "n": 0, "types": {}})
        d["n"] += r["n"]
        d["types"][r["t"] or "other"] = r["n"]
    return list(rows.values())


def subject_counts(series) -> list:
    """[(code, n)] over a year/type series, biggest first, `other` last.

    The secondary filter row under the rail. Subject is never a second axis:
    "time is the rail, subject is a filter row beneath it".
    """
    counts: dict = {}
    for r in series:
        for t, n in (r.get("types") or {}).items():
            counts[t] = counts.get(t, 0) + n
    return sorted(counts.items(), key=lambda kv: (kv[0] == "other", -kv[1]))


# ── the generated summary sentence ────────────────────────────────────────
#
# One sentence under the h1, assembled from data, on the Reasonator pattern --
# which puts "English politician (1287-1326); child of Hugh le Despenser, 1st
# Earl of Winchester; spouse of Eleanor de Clare" where this site put a
# four-tab bar and a warning. It replaces the deck, the "Held by several" box
# and the kin list at the top of the page, and it is the answer to "who is
# this" that the ten-second test asks for.
#
# NOTHING IN IT IS INFERRED. The title is one the rolls style him with, the
# count is the canonical count the list below can reach, the county is the
# county most of his entries were enrolled in (which is where the CHANCERY
# was, so it is worded "mostly enrolled in"), and the kin are clauses the
# entries state. Where a piece is missing the sentence is shorter; it is never
# padded.
_KIN_PHRASE = {"spouses": "Married to", "parents": "Child of",
               "children": "Parent of", "siblings": "Sibling of",
               "kin": "Kin of"}
# A RANK, NOT AN OFFICE. `persons.titles` holds both in the order they were
# read, so John de Rithre's read "Constable; Esquire; Knight" and the sentence
# opened on the office rather than the standing -- while his offices are
# already a section of their own further down. A rank is what a reader wants
# in the first six words, so one is preferred where the record gives one.
# Westminster and the City: the chancery's ordinary seat, and therefore not a
# fact about anybody named in a writ enrolled there.
_CHANCERY_HOME = {"Middlesex", "London", "City of London"}
_RANKS = ("earl", "baron", "knight", "esquire", "archbishop", "bishop",
          "abbot", "abbess", "prior", "prioress", "dean", "canon", "parson",
          "chaplain", "clerk", "citizen", "burgess", "merchant")


def _rank_first(titles) -> dict | None:
    """The title to open a sentence with: a rank if the record states one."""
    if not titles:
        return None
    for rank in _RANKS:
        for t in titles:
            if rank in (t.get("label") or "").lower():
                return t
    return titles[0]


def summary_sentence(ident, families, places, family_groups, titles=None,
                     span=None) -> dict:
    """The parts of the sentence, as data, so the template does no arithmetic."""
    title = _rank_first(titles or ident.get("titles"))
    fam = (families or [None])[0]
    # WHERE, WITH THE ONE HONEST CAVEAT ON IT. These counties are where the
    # CHANCERY sat when the entry was enrolled, not where the person was, so
    # the clause is worded "mostly enrolled in" -- and the chancery's own home
    # counties are excluded, because "mostly enrolled in Middlesex" is true of
    # most of the corpus and would be the same sentence on thousands of pages.
    county = None
    if places:
        by_county: dict = {}
        for pl in places:
            if pl.get("county"):
                by_county[pl["county"]] = by_county.get(pl["county"], 0) + pl["n"]
        if by_county:
            top, n = max(by_county.items(), key=lambda kv: kv[1])
            total = sum(by_county.values())
            if total and n >= 0.4 * total and top not in _CHANCERY_HOME:
                county = top
    kin = []
    for g in (family_groups or []):
        phrase = _KIN_PHRASE.get(g.get("key"))
        if not phrase or not g.get("people"):
            continue
        named = [p for p in g["people"] if p.get("named")][:2]
        if named:
            kin.append({"phrase": phrase, "people": named})
        if len(kin) >= 2:
            break
    # The span the rail draws, where there is one, so the sentence and the
    # picture beside it do not name different years: John de Rithre's stored
    # date_min is 1308, on an entry that is a second reading and therefore not
    # in the list, the rail or the count.
    y0, y1 = (span or (None, None))
    return {"title": title, "family": fam, "county": county, "kin": kin,
            "y0": y0 or ident.get("y0"), "y1": y1 or ident.get("y1"),
            "n_entries": ident.get("n_entries") or 0}




# ── the place ─────────────────────────────────────────────────────────────
# A place read as plain data, the person page's structural twin: identity and
# span from the precomputed place_summary, the entries issued here over time for
# the timebar, and one filterable page of those entries. The richer sections a
# place carries (people named here, spellings, offices, religious houses, the
# court's itinerary, the map) are merged in by the route from the modules that
# already compute them; this layer owns only what the manuscript page adds.

_PLACE_SORT = {
    "year": "e.year IS NULL, e.year, e.id",
    "year-desc": "e.year IS NULL, e.year DESC, e.id",
    "length": "length(e.entry_text) DESC",
}


def entries_where(conn, scope_sql: str, scope_args, year_from=None,
                  year_to=None, sort="year", limit=60, offset=0) -> dict:
    """One page of the entries some scope selects, with the total beside it.

    `scope_sql` is the predicate that says which entries belong to the page
    ("e.location_id = ?" for a place, "e.location_id IN (...)" for a county),
    and everything after it is the same for every caller: the year window,
    the sort, the page, and a total counted over the whole scope so the pager
    can reach all of it.

    Written out of place_entries when the county page finally got its list.
    Both wanted the same seven lines around a different first predicate, and
    a second copy is how two pages that list the same entries start ordering
    them differently, or paging one and capping the other.

    A filter narrows and never hides: undated entries stay in the unfiltered
    list, and the total is the total, not the page.
    """
    # A SECOND SCAN OF A PAGE IS NOT A SECOND ENTRY, and every other list on
    # this site already knows it: `person_entries` has carried
    # `canonical_sql` since it was written, and this one never did. So
    # /place/westminster said "182,931 entries issued here" over its list
    # while its own deck said "Named 1216 to 1489 in 147,869 entries issued
    # here" -- the same words, 35,000 apart, because one collapsed the
    # duplicate readings and the other counted the rows. The place, county
    # and family lists all read through here and all three were counting
    # scans rather than acts.
    where = [scope_sql, canonical_sql(conn, "e")]
    args: list = list(scope_args)
    if year_from:
        where.append("e.year >= ?"); args.append(int(year_from))
    if year_to:
        where.append("e.year <= ?"); args.append(int(year_to))
    w = " AND ".join(where)
    total = conn.execute(
        f"SELECT count(*) FROM entries e WHERE {w}", args).fetchone()[0]
    # every scope that reads through here: place, county, family entry lists
    offset = clamped_offset(total, limit, offset)
    # The same four things `person_entries` composes a row from -- date, act,
    # place of enrolment, opening clause -- so an entry row is one shape
    # wherever it is printed.
    #
    # TWO LENGTHS, AND THE SHORT ONE IS NOT DECORATION. `text` is the first
    # clause, cut from 400 characters because a clause boundary can sit past
    # 220. `snippet` is the raw opening at 220, which is what the place and
    # county lists still print through `ms_entry_list` -- and widening the
    # shared query to 400 put nine phone screens onto the Westminster page
    # before this was split back out.
    rows = conn.execute(
        f"SELECT e.id, e.slug, e.year, e.entry_date, e.primary_type,"
        f" l.canonical_name AS place, l.slug AS place_slug,"
        f" substr(e.entry_text,1,220) AS snippet,"
        f" substr(e.entry_text,1,400) AS opening"
        f" FROM entries e LEFT JOIN locations l ON l.id = e.location_id"
        f" WHERE {w}"
        f" ORDER BY {_PLACE_SORT.get(sort, _PLACE_SORT['year'])} LIMIT ? OFFSET ?",
        args + [limit, offset]).fetchall()
    return dict(
        total=total, sort=sort, limit=limit, offset=offset,
        page=offset // limit + 1, pages=max(1, (total + limit - 1) // limit),
        entries=[dict(id=r["id"], slug=r["slug"], year=r["year"],
                      date=r["entry_date"], type=r["primary_type"],
                      place=r["place"], place_slug=r["place_slug"],
                      snippet=r["snippet"], opening=r["opening"],
                      text=first_clause(r["opening"]), readings=[],
                      apps=[]) for r in rows])


def place_entries(conn, location_id: int, year_from=None, year_to=None,
                  sort="year", limit=60, offset=0) -> dict:
    """Entries issued at this place (entries.location_id). Fast on the largest
    place: idx_entries_loc_year serves both the year window and the year
    order.

    THE FOLD GROUP, not the row. A place that has scanner misreadings folded
    into it answers for their entries too -- Westminster's list is 183,075
    entries, not 182,931 with 144 of them on four pages nobody can find. A
    place with no folds gets the same single-id list it always had, and a
    FOLDED place answers for its own reading only (etl.canonical.fold_group
    says why).
    """
    ids = fold_group(conn, location_id)
    marks = ",".join("?" * len(ids))
    return entries_where(conn, f"e.location_id IN ({marks})", list(ids),
                         year_from, year_to, sort, limit, offset)


def county_entries(conn, county: str, year_from=None, year_to=None,
                   sort="year", limit=60, offset=0) -> dict:
    """Entries issued anywhere in this county.

    The county is a string on `locations`, not a table of its own, so the
    scope is every place filed under it.

    It carries the canonical predicate because the total this page already
    prints carries it, and a list whose count disagreed with the number
    printed above it is worse than no list. That is not hypothetical: three
    pages once stated three different entry counts for one person, which is
    why DESIGN-RULES section 19 now says every figure a page states is the
    canonical predicate.
    """
    return entries_where(conn,
                         "e.location_id IN (SELECT l.id FROM locations l"
                         f" WHERE {place_county_sql(conn)} = ?) AND "
                         + canonical_sql(conn, "e"),
                         [county],
                         year_from, year_to, sort, limit, offset)


def place_year_histogram(conn, location_id: int) -> list:
    """Every dated entry issued here counted by year -- the timebar's surface, at
    full resolution (no fixed bins). A covering streaming scan of
    idx_entries_loc_year, so it stays cheap where a place holds a hundred
    thousand entries."""
    ids = fold_group(conn, location_id)
    marks = ",".join("?" * len(ids))
    return [dict(y=r["year"], n=r["n"]) for r in conn.execute(
        f"SELECT year, count(*) n FROM entries"
        f" WHERE location_id IN ({marks}) AND year IS NOT NULL"
        " GROUP BY year ORDER BY year", ids)]


def _fold_members(conn, location_id: int) -> list:
    """The spellings folded into this place, busiest first - what the head
    page prints so a reader can see which readings it is answering for."""
    if not table_exists(conn, "location_identity"):
        return []
    return [{"slug": r["slug"], "name": r["canonical_name"],
             "n": r["n"], "verdict": r["verdict"]}
            for r in conn.execute(
                "SELECT v.slug, v.canonical_name, li.verdict,"
                " (SELECT COUNT(*) FROM entries e WHERE e.location_id=v.id) AS n"
                " FROM location_identity li JOIN locations v"
                "   ON v.id = li.location_id"
                " WHERE li.folded_into = ? ORDER BY n DESC, v.canonical_name",
                (location_id,))]


def place_context(conn, slug: str, date_from="", date_to="",
                  sort="year", page=1) -> dict | None:
    """The manuscript place page's core context: identity (name, county, span,
    counts, coordinates), the entries-over-time timebar series, and one
    filterable/sortable page of the entries issued here. Returns None for an
    unknown slug; the route merges in the richer sections and renders."""
    loc = conn.execute("SELECT * FROM locations WHERE slug=?", (slug,)).fetchone()
    if not loc:
        return None
    lid = loc["id"]
    # span + counts come off the precomputed place_summary, never a live
    # MIN/MAX/COUNT: on the biggest place each of those fetches ~150k rows.
    ps = None
    if _has(conn, "place_summary"):
        ps = conn.execute(
            "SELECT n_entries, date_min, date_max, n_people"
            " FROM place_summary WHERE location_id=?", (lid,)).fetchone()
    name = _rg(loc, "display_name") or loc["canonical_name"]
    # A FOLDED READING SAYS WHERE ITS HEAD IS. West Minster is Westminster
    # read with a space; its own row holds a gazetteer's match of that
    # misreading (Kent, 61 km off), which its page printed under a line
    # saying it is Westminster. The reading's name stays its own.
    head = fold_head(conn, slug)
    where = (conn.execute("SELECT * FROM locations WHERE id=?",
                          (head["id"],)).fetchone() if head else None) or loc
    county = _rg(where, "county")
    sort = sort if sort in _PLACE_SORT else "year"
    yf = date_from[:4] if (date_from or "")[:4].isdigit() else ""
    yt = date_to[:4] if (date_to or "")[:4].isdigit() else ""
    if yf and yt and int(yf) > int(yt):     # a window dragged backwards is the
        yf, yt = yt, yf                     # same window, not an empty place
    limit = 60
    offset = max(0, (max(1, page) - 1) * limit)
    # Every id this place answers for, asked once: the count, the list and
    # the timebar must all be drawn over the same scope or the deck and the
    # list under it say two different things about one place.
    _group = fold_group(conn, lid)
    entries = place_entries(conn, lid, yf or None, yt or None, sort, limit, offset)
    series = [{"key": h["y"], "n": h["n"]} for h in place_year_histogram(conn, lid)]
    y0 = _year(ps["date_min"]) if ps else None
    y1 = _year(ps["date_max"]) if ps else None
    if len(_group) > 1 and series:
        # place_summary is per LOCATION ROW and knows nothing of the fold, so
        # a folded reading dated outside the head's own span would fall off
        # the end of the timebar's axis while its bar was still drawn.
        y0 = min([y for y in (y0, series[0]["key"]) if y is not None])
        y1 = max([y for y in (y1, series[-1]["key"]) if y is not None])
    conf = _rg(where, "geocoding_confidence")
    ident = dict(
        name=name, slug=slug, county=county,
        y0=y0, y1=y1,
        # ONE SOURCE FOR ONE NUMBER. This used to read the place_stats
        # snapshot, which has drifted from the corpus the way
        # persons.entry_count did: the deck said 147,869 and the list under
        # it said 147,622 of the same thing. Counted live, with the same
        # canonical predicate the list uses, so the two cannot disagree.
        n_entries=conn.execute(
            "SELECT count(*) FROM entries e WHERE e.location_id IN"
            f" ({','.join('?' * len(_group))}) AND " + canonical_sql(conn, "e"),
            _group).fetchone()[0],
        n_people=(ps["n_people"] if ps else None),
        lat=_rg(where, "latitude"), lon=_rg(where, "longitude"),
        religious=bool(_rg(loc, "is_religious_house")),
        geo_source=_rg(where, "geocoding_source"),
        geo_uncertain=(conf is not None and conf < 0.8),
    )
    return {
        "id": ident, "loc": loc, "series": series, "entries": entries,
        # WHAT MAKES THIS A FOLD AND NOT A MERGE. A folded place keeps its
        # URL, its name and its own entries, and says what it is a reading
        # of; the head names the spellings it answers for. Neither row was
        # deleted and either sentence can be read the other way round.
        "fold_head": head, "where": where,
        "fold_members": _fold_members(conn, lid),
        "here": f"/place/{slug}", "search_href": f"/search?location={slug}",
        "years": (y0, y1), "windowed": bool(yf or yt),
        # THE SERVED PAGE, NOT THE ASKED-FOR ONE, in both places that read it:
        # the pager builds its links off `q.page` and the canonical off `page`
        # (web/context.py), and entries_where has already clamped.
        "q": {"date_from": yf, "date_to": yt, "sort": sort,
              "page": entries["page"]},
        "page": entries["page"],
        "page_title": name + (f", {county}" if county else ""),
    }


# ── the family ────────────────────────────────────────────────────────────

def family_titles(conn, surname_key: str, min_members: int = 2, limit: int = 12) -> list:
    """Offices and titles held by two or more people of this surname -- the
    family's shared standing, read off office_holders. A grandfather, a father
    and a son all styled 'lord of Glamorgan' is exactly what a reader of a family
    page comes to see, and it is nowhere on the per-person rows. Capped: a family
    of any size holds only so many distinct offices."""
    if not _has(conn, "office_holders") or not _has(conn, "offices"):
        return []
    rows = conn.execute(
        "SELECT o.slug, o.canonical_name AS title,"
        "  COUNT(DISTINCT oh.person_id) AS n_members,"
        "  SUM(oh.entry_count) AS n_entries"
        " FROM office_holders oh JOIN offices o ON o.id=oh.office_id"
        "  JOIN persons p ON p.id=oh.person_id"
        " WHERE p.surname_key=? GROUP BY o.id"
        " HAVING n_members >= ? ORDER BY n_members DESC, n_entries DESC LIMIT ?",
        (surname_key, min_members, limit)).fetchall()
    return [dict(slug=r["slug"], title=r["title"], n_members=r["n_members"],
                 n_entries=r["n_entries"] or 0) for r in rows]


def family_series(series_by_member) -> list:
    """The family's entries-over-time, summed from the per-member year series the
    family page already computes for each member's timeline row -- so the summary
    graph at the top costs no new query, on a family of four or of four hundred.
    Takes an iterable of per-member series ([{key, n}, ...]); returns one merged
    [{key, n}] in year order."""
    agg: dict = defaultdict(int)
    for s in series_by_member:
        for pt in (s or []):
            y = pt.get("key") if isinstance(pt, dict) else pt["key"]
            n = pt.get("n") if isinstance(pt, dict) else pt["n"]
            if y is not None:
                agg[int(y)] += int(n or 0)
    return [{"key": y, "n": agg[y]} for y in sorted(agg)]


# ── thematic search: a tag and everything under it ────────────────────────
# (unchanged; serves /theme where a taxonomy exists in the corpus)

def subjects_of_entry(conn, entry_id: int) -> list:
    """The taxonomy subjects filed against ONE entry, strongest first.

    865,410 rows in `entry_tag` cover 432,315 of the 584,660 entries, 74% of
    the corpus, over 6,121 taxonomy nodes, and until 2026-09-24 not one of
    them appeared anywhere a reader goes. Measured that day: /entry, /search,
    /person, /place, /browse and the front page each held exactly zero links
    to a subject, and `tag.html` was the only template in the site that could
    render one. A reader could reach a subject page only by already knowing
    its address.

    WHAT IS SHOWN AND WHAT IS NOT. `superseded` rows (102,746) were replaced
    by a better reading and are dropped. `page-only` rows (129,045) are the
    weakest kind: the printed index filed a PAGE under a heading and a page
    carries about six entries, so the heading reached this one by proximity
    rather than by saying anything about it. They are kept but marked, never
    mixed in silently with a heading the entry earned. The order is the
    strength of the evidence: what the record states, then what its own words
    say, then a heading that could only be about it because its page held
    nothing else, then proximity.
    """
    if not _has(conn, "entry_tag") or not _has(conn, "taxonomy"):
        return []
    rank = ("CASE et.confidence WHEN 'stated' THEN 0 WHEN 'sole-on-page'"
            " THEN 1 WHEN 'textual' THEN 2 ELSE 3 END")
    rows = conn.execute(
        "SELECT DISTINCT et.tag_id, t.label, t.facet, et.confidence, et.basis"
        "  FROM entry_tag et JOIN taxonomy t ON t.tag_id = et.tag_id"
        " WHERE et.entry_id = ? AND et.confidence <> 'superseded'"
        f" ORDER BY {rank}, t.label", (entry_id,)).fetchall()
    seen, out = set(), []
    for r in rows:
        if r["tag_id"] in seen:
            continue
        seen.add(r["tag_id"])
        out.append(dict(tag_id=r["tag_id"], label=r["label"], facet=r["facet"],
                        confidence=r["confidence"],
                        weak=(r["confidence"] == "page-only")))
    # A subject filed only against second readings has no counted entry and
    # no page (it answers 404): 2,383 chips on 2,290 second readings led
    # there (14 December 2026).
    # Where nothing can be counted (no closure) nothing is dropped.
    counts = tag_entry_counts(conn)
    return [s for s in out if counts.get(s["tag_id"])] if counts else out


def tag_node(conn, tag_id: str) -> dict | None:
    if not _has(conn, "taxonomy"):
        return None
    n = conn.execute("SELECT tag_id, parent_id, facet, label, depth, definition,"
                     " wikidata_qid FROM taxonomy WHERE tag_id=?", (tag_id,)).fetchone()
    if not n:
        return None
    anc = conn.execute(
        "SELECT t.tag_id, t.label FROM taxonomy_closure cl JOIN taxonomy t"
        "  ON t.tag_id=cl.ancestor WHERE cl.descendant=? AND cl.depth>0"
        " ORDER BY cl.depth DESC", (tag_id,)).fetchall()
    counts = tag_entry_counts(conn)
    kids = sorted(
        (dict(tag_id=k["tag_id"], label=k["label"], n=counts.get(k["tag_id"], 0))
         for k in conn.execute("SELECT tag_id, label FROM taxonomy"
                               " WHERE parent_id=?", (tag_id,))),
        key=lambda k: -k["n"])
    # A DEFINITION ONLY WHERE THIS PROJECT WROTE ONE. The corpus also holds
    # the Wikidata description of each machine-matched concept, never
    # reviewed: 91 of its 118 definitions, mercer "Private university in
    # Macon, Georgia", outlawry "1933 radio series produced by John
    # Pickard", eyre "country in Northwestern Europe" (SEO audit, 10
    # December 2026). One a person has checked goes into NODE_DEF.
    return dict(tag_id=n["tag_id"], facet=n["facet"], label=n["label"],
                definition=NODE_DEF.get(n["tag_id"]),
                ancestry=[dict(tag_id=a["tag_id"], label=a["label"]) for a in anc],
                children=kids)


_TAG_SORT = {
    "year": "e.year IS NULL, e.year",
    "year-desc": "e.year IS NULL, e.year DESC",
    "length": "length(e.entry_text) DESC",
}


def _tag_facts(conn) -> dict:
    """{"n": {tag: entries}, "span": {tag: [first year, last year]},
    "tiers": {tag: [[confidence, entries], ...]} or None}, once per corpus.

    Read from the table etl.precompute writes (`subject_facts`), else counted
    here in one pass over every subject: 1.85 s on the laptop and 13.6 s on
    the VPS, on each worker's first subject page (a cold /tag/murage took
    84.6 s there on 12 December). Counted here, "tiers" is None and each
    page asks its own subject's. The years leave out dates marked uncertain
    (decision 3)."""
    def compute():
        stored = read_subject_facts(conn)
        if stored is None:
            return dict(subject_facts_live(conn, tiers=False), tiers=None)
        # pairs, not a dict: the memo keeps JSON, which turns a None key
        # (a tag never judged) into "null" from the second request on
        stored["tiers"] = {tag: list(t.items()) for tag, t in stored["tiers"].items()}
        return stored
    return memo_whole_corpus(conn, ("tag_facts",), compute)


def tag_entry_counts(conn) -> dict:
    """Every subject's entries, counted as its page counts them
    (`entries_by_tag`): the readings the edition holds, rolled up the
    subtree. Read by the subjects sitemap, /subjects and each subject page's
    narrower subjects, which counted every scan: /tag/admin offered
    "chancery instrument 47,402" onto a page of 39,452."""
    return _tag_facts(conn)["n"]


def tag_year_span(conn, tag_id: str) -> tuple:
    """The first and last year of a subject's counted, dated entries."""
    y0, y1 = _tag_facts(conn)["span"].get(tag_id) or (None, None)
    return y0, y1


def subjects_that_index(conn, floor: int) -> list[dict]:
    """Every subject whose page counts `floor` entries or more. The subjects
    sitemap and /subjects both read this, so neither offers a page that
    answers noindex (the sitemap's own count offered 575 such pages, SEO
    audit of 10 December 2026)."""
    counts = tag_entry_counts(conn)
    cur = conn.execute("SELECT tag_id, label, facet, kind, parent_id FROM taxonomy")
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r), n=counts[r[0]]) for r in cur.fetchall()
            if counts.get(r[0], 0) >= floor]
    return sorted(rows, key=lambda r: (-r["n"], r["tag_id"]))


def entries_by_tag(conn, tag_id: str, year_from=None, year_to=None,
                   sort="year", limit=60, offset=0) -> dict:
    # A SECOND SCAN OF A PAGE IS NOT A SECOND ENTRY, here as everywhere else.
    # /tag/admin, the largest subject at 83,740 entries, printed "Letters
    # patent of the king resigning his kingdom to the pope" SIX times in its
    # first screen and the same Francia writ five times after it -- one act
    # each, read from several scans of the same printed page. `person_entries`
    # has collapsed those since it was written and `entries_where` was given
    # the same collapse today; this was the last list still counting scans.
    # Every query below composes from `w`. Without a year range the count and
    # the confidence breakdown are read from etl.precompute's subject_facts
    # instead, counted by the same joins and predicate; a test holds the two
    # equal (test_a_subject_page_reads_its_counts_from_a_table).
    where = ["cl.ancestor = ?", canonical_sql(conn, "e")]
    args: list = [tag_id]
    if year_from:
        where.append("e.year >= ?"); args.append(int(year_from))
    if year_to:
        where.append("e.year <= ?"); args.append(int(year_to))
    w = " AND ".join(where)
    # The whole subject's count and tiers are the corpus's, written at build
    # time (_tag_facts): /tag/admin counted its 68,158 entries on every
    # request, 2.1 s on the laptop for the total and 0.66 s for the tiers.
    # A year range is the reader's own, so it is counted here.
    facts = None if (year_from or year_to) else _tag_facts(conn)
    if facts is not None:
        total = facts["n"].get(tag_id, 0)
    else:
        total = conn.execute(
            f"SELECT count(DISTINCT e.id) FROM entry_tag et"
            f"  JOIN taxonomy_closure cl ON cl.descendant=et.tag_id"
            f"  JOIN entries e ON e.id=et.entry_id WHERE {w}", args).fetchone()[0]
    offset = clamped_offset(total, limit, offset)
    # RANK ON THE EVIDENCE THE CORPUS RECORDS, NOT ON A TEST DONE HERE.
    #
    # An index line reading "Murage, 281" cites a PAGE, and a page carries
    # about seven entries, so the head lands on all seven. /tag/murage listed
    # 1,733 entries of which 142 say the word, and the first ten were
    # protections, writs and a pardon.
    #
    # This used to run `instr(entry_text, tag_id)` inline. etl.tagconfidence
    # now writes the verdict onto every row, which is better in three ways:
    # it matches the head singular or plural and through the taxonomy label
    # (the inline test scored the head `pardons` zero against "Pardon to
    # John"), it is the same answer everywhere on the site, and it can say
    # SUPERSEDED, which an inline test cannot: a different entry on the same
    # page states the head and this one does not, so this one is wrong by
    # positive evidence rather than by silence. For murage that is 1,316 of
    # the 1,733.
    #
    # Nothing is dropped. Page proximity is real evidence about the page, and
    # a reading is never thrown away; it is ranked last and counted honestly.
    # A PAGE THAT IS NOT A RECORD GOES LAST.
    #
    # etl.textclass marks 220 entries `paratext` -- a title page, a
    # publisher's advertisement, an index column read as if it were an
    # enrolment -- and 2,259 `damaged`. The entry page has always said so
    # ("Not a record: a page of the publisher's own matter"); the listings
    # did not. Measured over the forty biggest tags, seven carry one or two
    # of them on their first page -- /tag/exchequer, /tag/wool,
    # /tag/custom-subsidy, /tag/mortmain, /tag/advowson, /tag/dower,
    # /tag/extortion -- and all seven go to none.
    #
    # WHAT THIS DOES NOT FIX, since it was the thing that prompted it:
    # /tag/admin still opens on "VH ULL VM 00110210 ... Digitized with
    # financial assistance from...", because that entry is not classified.
    # The classifier holds 2,479 rows against 584,660 entries and catches
    # "Price ... net" 61 times of 97 and the scanning-sponsor notice 0 of 3.
    # Its recall is the real gap and it is ETL's, not this function's.
    #
    # Ranked, not removed, on the same rule as the evidence tiers below: a
    # reading is never thrown away, and a scanned page of front matter is
    # still a page of the book.
    notrec = ("(SELECT CASE WHEN count(*) THEN 1 ELSE 0 END"
              "   FROM entry_text_class tc WHERE tc.entry_id = e.id)"
              if _has_col(conn, "entry_text_class", "text_class") else "0")
    has_conf = _has_col(conn, "entry_tag", "confidence")
    term = tag_id.replace("-", " ").lower()
    if has_conf:
        rank = ("CASE MIN(CASE et.confidence"
                " WHEN 'stated' THEN 0 WHEN 'textual' THEN 0"
                " WHEN 'sole-on-page' THEN 1"
                " WHEN 'page-only' THEN 2"
                " WHEN 'superseded' THEN 3 ELSE 2 END)"
                " WHEN 0 THEN 0 WHEN 1 THEN 1 WHEN 2 THEN 2 ELSE 3 END")
        stored = facts["tiers"] if facts is not None else None
        tiers = {c: k for c, k in stored.get(tag_id, [])} if stored is not None else {
            r[0]: r[1] for r in conn.execute(
                f"SELECT et.confidence, count(DISTINCT e.id) FROM entry_tag et"
                f"  JOIN taxonomy_closure cl ON cl.descendant=et.tag_id"
                f"  JOIN entries e ON e.id=et.entry_id WHERE {w}"
                f" GROUP BY 1", args)}
        confirmed = tiers.get("stated", 0) + tiers.get("textual", 0) \
            + tiers.get("sole-on-page", 0)
        rows = conn.execute(
            f"SELECT e.id, e.slug, e.year, substr(e.entry_text,1,240) AS snippet,"
            f"   {rank} AS unsaid, {notrec} AS notrec"
            f"  FROM entry_tag et JOIN taxonomy_closure cl ON cl.descendant=et.tag_id"
            f"  JOIN entries e ON e.id=et.entry_id WHERE {w}"
            f" GROUP BY e.id"
            f" ORDER BY notrec, unsaid, {_TAG_SORT.get(sort, _TAG_SORT['year'])}"
            f" LIMIT ? OFFSET ?", args + [limit, offset]).fetchall()
    else:
        # A corpus built before etl.tagconfidence still answers, with the
        # older inline test, rather than erroring on a column it lacks.
        tiers = {}
        confirmed = conn.execute(
            f"SELECT count(DISTINCT e.id) FROM entry_tag et"
            f"  JOIN taxonomy_closure cl ON cl.descendant=et.tag_id"
            f"  JOIN entries e ON e.id=et.entry_id"
            f" WHERE {w} AND instr(lower(e.entry_text), ?) > 0",
            args + [term]).fetchone()[0]
        rows = conn.execute(
            f"SELECT DISTINCT e.id, e.slug, e.year,"
            f"   substr(e.entry_text,1,240) AS snippet,"
            f"   CASE WHEN instr(lower(e.entry_text), ?) > 0 THEN 0 ELSE 1 END AS unsaid,"
            f"   {notrec} AS notrec"
            f"  FROM entry_tag et JOIN taxonomy_closure cl ON cl.descendant=et.tag_id"
            f"  JOIN entries e ON e.id=et.entry_id WHERE {w}"
            f" ORDER BY notrec, unsaid, {_TAG_SORT.get(sort, _TAG_SORT['year'])}"
            f" LIMIT ? OFFSET ?", [term] + args + [limit, offset]).fetchall()
    return dict(total=total, confirmed=confirmed, term=term, tiers=tiers,
                sort=sort, limit=limit, offset=offset,
                page=offset // limit + 1, pages=(total + limit - 1) // limit,
                entries=[dict(id=r["id"], slug=r["slug"], year=r["year"],
                              snippet=r["snippet"], says=not r["unsaid"]) for r in rows])
