"""Person and family naming: the split and whole-name caches, women's surnames,
dual family names, family labels, kin display names and the life-axis scale.
Moved out of web/app.py unchanged.
"""
from __future__ import annotations

import logging
import os
import sqlite3
from functools import lru_cache

from etl import latinheads as _latinheads, precompute as _precompute
from etl.canonical import canonical_sql
from etl.db import table_exists as _table_exists
from etl.kinwords import FAMILY as KIN_FAMILY, load as _kin_roles
from etl.nameparts import LATIN_SURNAME_HEADS
from etl.personsplit import load_person_splits, PERSON_SPLITS_CSV
from etl.phonetic import skeleton as _skeleton

import re

from .textfmt import sentence_case


def kin_display_name(name: str, related_person_id, role: str,
                     surname: str | None) -> tuple[str, str]:
    """How a kinsman the clause named by forename alone should read.

    "to Hugh le Despenser the elder and to Hugh his son": the clerk wrote
    the father in full a few words earlier and then used the possessive, so
    the son's surname is the name at the top of the page being read.
    Printing him as a bare "Hugh" loses what the sentence says and puts a
    second line on the page for a man already listed under his full name.

    Three guards, each one a way this goes wrong:
    * FAMILY roles only, off the curator's own `kin_roles.csv`, where
      servant is filed as `other`. A servant of Hugh le Despenser is not a
      Despenser.
    * never where the clause resolved to a person: that person's own record
      names them.
    * never onto a token the surname already contains, or "Despenser his
      son" prints as "Despenser le Despenser".

    Returns (name to print, surname supplied) and mints nobody: a
    forename-only PERSON is what once merged every "John his son" in the
    corpus into one record, which is why `etl.people` refuses to make them.
    """
    sn = (surname or "").strip()
    if (related_person_id or not name or not sn or len(name.split()) != 1
            or _kin_roles().get((role or "").lower(), {}).get("kind")
            != KIN_FAMILY
            or _skeleton(name) in {_skeleton(w) for w in sn.split()}):
        return name, ""
    return f"{name} {sn}", sn


@lru_cache(maxsize=8)
def _person_splits_at(mtime: float, path: str) -> dict:
    return load_person_splits(path)


def person_splits() -> dict:
    """The curated splits file, reloaded whenever it changes on disk,
    edit the CSV, refresh the page, no restart."""
    try:
        mt = os.path.getmtime(PERSON_SPLITS_CSV)
    except OSError:
        mt = 0.0
    return _person_splits_at(mt, PERSON_SPLITS_CSV)


def woman_surnames(conn, pid, forename, surname, surname_key):
    """Ordered surnames a married woman is known by (own + spouse families of a
    different name), or None if she isn't a recognisable woman with ≥2 names."""
    from etl.forenames import is_female_forename
    if not forename or not surname or not is_female_forename(forename):
        return None
    others = conn.execute(
        "SELECT p2.surname AS s, COUNT(*) AS n FROM person_relationships pr"
        " JOIN persons p2 ON p2.id = pr.related_person_id"
        " WHERE pr.person_id = ? AND pr.role IN ('wife','husband','spouse')"
        " AND p2.surname IS NOT NULL AND TRIM(p2.surname) <> ''"
        " AND p2.surname_key <> ? GROUP BY p2.surname_key ORDER BY n DESC",
        (pid, surname_key or "")).fetchall()
    fams = [surname]
    for o in others:
        if o["s"] and o["s"] not in fams:
            fams.append(o["s"])
    return fams[:3] if len(fams) >= 2 else None


def dual_family_name(conn, pid, forename, surname, surname_key):
    """For a married woman, "Forename Natal / Married": her own surname plus
    any spouse families of a different surname, so both names are visible at a
    glance (e.g. "Elizabeth Burgo / Damory / Verdon"). Returns None when the
    person isn't a recognisable woman or carries only one family."""
    fams = woman_surnames(conn, pid, forename, surname, surname_key)
    return f"{forename} {' / '.join(fams)}" if fams else None


def resolve_surname_key(conn, text: str):
    """Resolve a typed surname ('Warenne', 'de la Mare') to an existing
    family's surname_key, so the family editor can add a family by name. Tries
    an exact surname match, then the phonetic skeleton of the whole name, then
    of its last word, accepting only keys that already exist in the corpus."""
    from etl.phonetic import skeleton as _sk
    t = (text or "").strip()
    if not t:
        return None
    row = conn.execute(
        "SELECT surname_key FROM persons WHERE surname_key IS NOT NULL"
        " AND lower(surname) = lower(?) ORDER BY entry_count DESC LIMIT 1",
        (t,)).fetchone()
    if row and row["surname_key"]:
        return row["surname_key"]
    for cand in (t, t.split()[-1]):
        k = _sk("".join(cand.split()))
        if k and conn.execute(
                "SELECT 1 FROM persons WHERE surname_key = ? LIMIT 1",
                (k,)).fetchone():
            return k
    return None


def family_labels_for(conn, keys) -> dict:
    """One display name per family key: the printed indexes' choice where they
    have made one, else the corpus's best-attested spelling.

    A key is a phonetic bucket, not a surname, so a page that named the link
    from whichever member happened to be on the row listed one family twice,
    once as Burgherssh and once as Burton.
    """
    keys = sorted({k for k in keys if k})
    if not keys:
        return {}
    out: dict[str, str] = {}
    ph = ",".join("?" for _ in keys)
    try:
        for r in conn.execute(
                f"SELECT surname_key, label FROM family_labels"
                f" WHERE surname_key IN ({ph})", keys):
            out[r["surname_key"]] = r["label"]
    except sqlite3.OperationalError:
        pass                             # corpus built before family_labels
    rest = [k for k in keys if k not in out]
    if rest:
        ph = ",".join("?" for _ in rest)
        for r in conn.execute(
                f"SELECT surname_key, RTRIM((SELECT surname FROM persons p2"
                f" WHERE p2.surname_key = p.surname_key AND surname IS NOT NULL"
                f" AND surname <> '' GROUP BY surname"
                f" ORDER BY (CASE WHEN surname LIKE '%''' THEN 1 ELSE 0 END),"
                f" SUM(entry_count) DESC LIMIT 1), ' ''.,') AS label"
                f" FROM persons p WHERE surname_key IN ({ph})"
                f" GROUP BY surname_key", rest):
            if r["label"]:
                out[r["surname_key"]] = r["label"]
    # A family cannot be called by half a Latin compound (see whole_names).
    heads = {k: lbl for k, lbl in out.items()
             if (lbl or "").split()[-1:] and lbl.split()[-1].lower() in LATIN_SURNAME_HEADS}
    if heads:
        whole = whole_names(conn)
        for k, lbl in heads.items():
            better = whole["families"].get(k)
            if better and better != lbl:
                out[k] = better
    return out


_whole_cache: dict = {}


# The live substitution table, refreshed from the corpus on every render (the
# lookup behind it is cached, so this costs a dict read). A filter rather than
# a per-row query, because the same name is printed by a dozen templates and
# most of the lists that print it never carry the person's id.
_WHOLE_NAME_MAP: dict[str, str] = {}


def whole_name(shown):
    """A name the site is about to print, with a half-Latin surname put right."""
    return _WHOLE_NAME_MAP.get(shown, shown) if shown else shown


def whole_names(conn) -> dict:
    """Every person and family the site files under half a Latin compound.

    "de Mortuo Mari" is Mortimer and "de Bello Campo" is Beauchamp. Where an
    entry dropped the second word, the person record was built from the first,
    and the site filed the most-recorded man of his generation under "Mortuo",
    which is not a name: the Latin is "of the Dead Sea", and "of the dead"
    alone says nothing. etl.latinheads settles which words behave this way by
    asking the corpus rather than by listing, and etl.nameparts holds the
    answer: mortuo is written with a noun after it in 6,055 of 6,204
    attestations.

    The whole form is already in the man's own attested spellings, so it is
    read from there and never invented: Roger's rolls write "Roger de Mortuo
    Mari" 3,506 times against 102 for the head alone. The whole compound keys
    to the family the vernacular keys to, skeleton("Mortuo Mari") being
    skeleton("Mortimer"), so the family's own printed-index name can then be
    used, and Roger reads as the editors write him.

    A man whose spellings never write the compound is left alone and shown as
    the rolls enrolled him: "Geoffrey Mouryate" had been restyled "Geoffrey
    Mortuo" by a family label he has no part in.

    Returns {"people": {person_id: name}, "families": {key: label},
    "names": {shown: better}}, cached against the database file's
    modification time, the way _corpus_facts is.

    READ FROM A TABLE where the corpus holds one, because the computation is
    a scan of every person with twenty LIKEs a row: 3.7 to 5.5 s on the VPS
    and 2.7 s on the laptop, paid by the first request every worker served
    after every deploy or restart (docs/review/2026-11-07-what-holds-a-search-
    on-the-vps.md §3), for an answer no request can change. etl.precompute
    writes it at build time (`--only names`), and etl.verify fails a table
    the corpus has moved past. Where the corpus has none, or one written from
    other Latin heads than this code loaded, it is computed here as before
    (etl.latinheads.whole_names), so an older build or a fixture still reads
    right. Never warmed at start-up: create_app records why.
    """
    # Keyed on the corpus FILE and its modification time, the way _corpus_facts
    # is: this site deploys by replacing the database, so the file itself is
    # what says the answer has changed.
    path, stamp = "", 0
    try:
        row = conn.execute("PRAGMA database_list").fetchone()
        path = (row[2] if row else "") or ""
        st = os.stat(path)
        stamp = (st.st_mtime_ns, st.st_size)
    except (sqlite3.Error, OSError, IndexError):
        pass
    key = (path, stamp)
    if _whole_cache.get("k") == key and "v" in _whole_cache:
        return _whole_cache["v"]
    out = None
    try:
        out = _precompute.read_whole_names(conn, LATIN_SURNAME_HEADS)
    except sqlite3.Error:
        out = None                       # an unreadable table is no answer
    if out is None:
        if _table_exists(conn, _precompute.WHOLE_NAMES):
            # There, and not read: written from other Latin heads than this
            # code loaded, or in a form it cannot read. Right, and slow, so
            # it is said where somebody watching a slow first page will look.
            logging.getLogger("uvicorn.error").warning(
                "whole_names: the corpus's %s table was written from other"
                " Latin heads than data/aalt/latin_heads.csv holds here, or"
                " cannot be read; computing it live",
                _precompute.WHOLE_NAMES)
        out = _latinheads.whole_names(conn, LATIN_SURNAME_HEADS)
    _whole_cache.clear()
    _whole_cache["k"], _whole_cache["v"] = key, out
    return out


def _refresh_whole_names(conn) -> None:
    """Reload the half-Latin surname table the whole_name filter prints from.

    Called once per render. The global lives here because the filter beside
    it reads it; context.render calls this so that stays true.
    """
    global _WHOLE_NAME_MAP
    try:
        _WHOLE_NAME_MAP = whole_names(conn)["names"]
    except sqlite3.Error:
        pass                     # a minimal corpus: leave it as it was


def _sum_years(per_member: dict, members) -> list:
    """One year series for an identity cluster, summed over its records.

    A cluster is one person the corpus happens to hold under several ids
    (Miles de Hastinges and Miles de Hasting\' are one man and one row), so
    the row's strip has to draw all of them or it would show a fraction of the
    life it is labelled with.

    Ordered by year, because the strip is drawn left to right and an unordered
    series would still render correctly but could not be read or tested as a
    sequence.
    """
    out: dict = {}
    for m in members:
        for r in per_member.get(m["id"], ()):
            out[r["key"]] = out.get(r["key"], 0) + r["n"]
    return [{"key": k, "n": out[k]} for k in sorted(out)]


def life_marks(lives, relationships, offices, cap: int = 400) -> dict:
    """Everything the rolls date about one person, ready to plot on ONE bar.

    "maybe bring the timeline appearance thing!!! not just listing years", and
    "i would love to emphasize eg. the year for 'husband of X' ... to separate
    them", and "having a husband and son with the same name is OK". Those are
    one request. A medieval family reuses forenames, so a woman's husband
    Andrew and her son Andrew are two rows that look like a duplicate in a
    list and are OBVIOUSLY two men forty years apart on a line. The picture
    does the disambiguating that no wording can.

    EXTENT, NEVER A POINT. Every date here is an attestation or an upper
    bound: "husband of X, 1316" means a writ of 1316 called him her husband,
    and "Dead by 1326" means a writ of 1326 spoke of him as dead. So a
    relationship attested across years is a SPAN (which is also the
    interesting fact: a marriage standing for thirty years, or two men of one
    name in different decades), a single attestation is a mark that carries
    "by" in its wording, and nothing is drawn as a moment.

    DENSITY, measured rather than guessed: 79.8% of the 61,938 people with a
    stated relative have exactly one, p95 is 3 and p99 is 7, so the common
    record is a calm line. The tail is Hugh le Despenser at 152.

    `cap` IS A BACKSTOP, NOT A VIEW. It was 12, which was right while these
    were anonymous ticks packed into four lanes of one strip: past a dozen
    they overprinted. They are rows now, and the chart replaced the kin list
    that used to show all 152 behind a fold, so a cap of 12 would have deleted
    140 readings off the page -- a cap that drops rather than bounds, which is
    the fault this project has already paid for once. It is set high enough to
    bound nothing real, the template folds past ten, and the remainder is
    still RETURNED as a number so nothing can go missing quietly.
    """
    marks: list[dict] = []

    def add(y0, y1, label, href, kind, rel=None):
        try:
            a = int(str(y0)[:4])
            b = int(str(y1 or y0)[:4])
        except (TypeError, ValueError):
            return None
        # `rel` rides along so the chart row can carry the evidence the kin
        # list used to: which entries attest it, and whether the reading of
        # who it means was uncertain. The chart replaced that list rather than
        # sitting beside it, and evidence is the half that must not be lost.
        m = {"y0": min(a, b), "y1": max(a, b), "label": label,
             "href": href, "kind": kind, "rel": rel}
        marks.append(m)
        return m

    # The bounds that cut the record into lives. One per band at most, and
    # each already carries the entry it was read from.
    from_bands = False
    for b in (lives or {}).get("bands", []):
        for date, word, ent in ((b.get("death"), "Dead by", b.get("death_entry")),
                                (b.get("widowed"), "Widowed by", b.get("widowed_entry")),
                                (b.get("heir"), "Heir named", b.get("heir_entry"))):
            if date:
                add(date, date, f"{word} {str(date)[:4]}",
                    f"/entry/{ent['slug']}" if ent else None, "bound")
                from_bands = True
                break
    # A BOUND ON A RECORD THE ROLLS NEVER CUT.
    #
    # Every bound above is read off a lifetime BAND, so a record with nothing
    # to cut it -- which is most of them -- produced no bound at all, and the
    # Death section had nothing to show. That is how the fact came to be
    # missing from /person/thomas-de-ippegrave entirely.
    #
    # WHOSE DEATH IT IS decides what can honestly be said. 17,597 `wife` rows
    # carry event_type='death' and 17,851 `husband` rows carry it too: one
    # clause, "late the wife of X", recorded from both ends, and it is X who
    # died. So a spouse row dated by a death clause says this person was
    # WIDOWED by that year -- they are alive in it and their husband is not --
    # and nothing here turns it into a death of theirs.
    #
    # Only the spouse case is derived. The other roles carry the same
    # event_type with no such settled reading, and a bound this page cannot
    # word correctly is one it does not print.
    # Keyed on whether a bound EXISTS, not on whether bands do: a record can
    # carry bands that yield no bound, and then the guard skipped derivation
    # and the fact stayed missing. "no bound yet" is the condition that
    # actually means "nothing else is saying this".
    if not any(m["kind"] == "bound" for m in marks):
        widowed = [r for r in (relationships or [])
                   if (r.get("event_type") or "") == "death"
                   and (r.get("role") or "").lower() in ("wife", "husband")
                   and [e for e in (r.get("entries") or []) if e.get("entry_date")]]
        if widowed:
            first = min(
                (e for r in widowed for e in r["entries"] if e.get("entry_date")),
                key=lambda e: e["entry_date"])
            y = str(first["entry_date"])[:4]
            add(first["entry_date"], first["entry_date"], f"Widowed by {y}",
                f"/entry/{first['slug']}" if first.get("slug") else None,
                "bound")
    # An office is a thing that happens in time to a person, so it belongs on
    # the same line rather than in a bar of its own per row -- "i kind of
    # dislike that whole bar thing anyway: they should all have a simpler
    # thing". Three truncations of one office name plotted on one line cannot
    # look like three careers, which is the fault the owner pasted.
    for o in offices or []:
        if o.get("first_date"):
            m = add(o["first_date"], o.get("last_date"),
                    sentence_case(o["canonical_name"]),
                    f"/office/{o['slug']}", "office")
            # How many entries stand behind the office, so the section can lead
            # with the ones the rolls actually name him in. "start with most
            # popular, lol" -- and on a record holding eleven offices, the one
            # attested twice should not open the list.
            if m is not None:
                m["n"] = o.get("n") or 0
    # A relationship's extent is the entries attesting it, which app already
    # resolved for the kin list, so this asks nothing new of the database and
    # cannot disagree with the count printed beside it.
    # WHAT KIND OF EVENT, because "i want to be able to ... see the different
    # birth/death etc events". A marriage clause and a parentage clause are
    # different things about a life and were drawn identically; the mark now
    # carries which, so the chart can tell them apart without a legend to
    # memorise. The three words for doubt are untouched: this says what the
    # clause IS, never how sure we are of it.
    #
    # A PERSON HAS TWO PARENTS. Eight "child of" rows in one band is not a
    # fact about a man, it is the proof that the record holds several, so the
    # parents past the second are not drawn as more of the same: the count is
    # handed to the display as evidence and shown as that. Measured on
    # /person/john-de-mowbray: eight fathers in one band, of which "Boger" is
    # OCR for Roger and "John" appears twice, once bare.
    parents: set = set()
    undated: list = []
    for r in relationships or []:
        ents = [e for e in (r.get("entries") or []) if e.get("entry_date")]
        if not r.get("related_name"):
            continue
        if not ents:
            # A relationship the rolls never date cannot be drawn, and is not
            # therefore less true. It is handed back to be listed, so the chart
            # replacing the kin list does not quietly lose it.
            undated.append(r)
            continue
        role = (r.get("role") or "").lower()
        if role in ("wife", "husband", "widow"):
            kind = "marriage"
        elif role in ("son", "daughter", "child"):
            kind = "parent"      # the OTHER party is this person's parent
        elif role in ("father", "mother", "parent"):
            kind = "child"
        else:
            kind = "kin"
        if kind == "parent":
            # DISTINCT people, because the duplicates are the whole point: of
            # John de Mowbray's eight, "Boger" is OCR damage for Roger and
            # "John" appears twice, once bare. A count that called those eight
            # different men would be making the same mistake the record makes.
            parents.add(re.sub(r"\W+", "", (r["related_name"] or "").lower()))
            if len(parents) > 2:
                continue
        add(ents[0]["entry_date"], ents[-1]["entry_date"],
            f"{r['role']} of {r['related_name']}",
            f"/person/{r['slug']}" if r.get("slug") else r.get("search"),
            kind, rel=r)
    # A BOUND IS NEVER CUT. It is the structure of the record -- the thing
    # that says this name holds seven men -- so the cap falls only on the kin
    # and the offices. Sorted by cap, the first version dropped six of Hugh le
    # Despenser's seven death bounds to make room for his relatives, which is
    # the one mark the picture exists to show.
    bounds = [m for m in marks if m["kind"] == "bound"]
    rest = [m for m in marks if m["kind"] != "bound"]
    rest.sort(key=lambda m: (-(m["y1"] - m["y0"]), m["y0"]))
    keep = bounds + rest[:cap]
    keep.sort(key=lambda m: (m["y0"], m["y1"]))
    # LANES, so no two marks print over each other and read as one. Greedy:
    # a mark takes the first lane whose last mark ended before it starts, with
    # a gap of `pad` years so two marks cannot touch.
    #
    # FOUR LANES AND NO MORE. Unbounded packing wanted seventeen on Hugh le
    # Despenser, which is a chart with a scale rather than a line, and it
    # overflowed the strip. Past the fourth a mark shares the last lane: the
    # bar exists to show that a husband and a son of one name sit forty years
    # apart, and it does that at four.
    span_years = (max((m["y1"] for m in keep), default=0)
                  - min((m["y0"] for m in keep), default=0)) or 1
    pad = max(2, span_years // 40)
    ends: list[int] = []
    for m in keep:
        if m["kind"] == "bound":       # drawn through the whole strip
            m["lane"] = 0
            continue
        for i, end in enumerate(ends):
            if end < m["y0"]:
                m["lane"] = i
                ends[i] = m["y1"] + pad
                break
        else:
            m["lane"] = min(len(ends), 3)
            if len(ends) < 4:
                ends.append(m["y1"] + pad)
            else:
                ends[3] = m["y1"] + pad
    return {"marks": keep, "more": max(0, len(rest) - cap),
            # More parents than a person can have. Returned as a number so the
            # page can say what it MEANS -- this record holds several men --
            # instead of listing eight fathers as though they were eight facts.
            "parents": len(parents), "undated": undated,
            # A record the rolls cut into bands has its bounds stated on the
            # bands, with sources; one without bands has nowhere else for them.
            # A bound READ OFF A BAND is already stated on that band, with its
            # source; the section would say it a second time. A bound DERIVED
            # here has nowhere else to appear. So the section shows the second
            # kind only -- said once, always said.
            "groups": _mark_sections(keep, with_bounds=not from_bands),
            "lanes": max((m.get("lane", 0) for m in keep), default=0) + 1}


def life_scale(marks, date_min, date_max, corpus_span):
    """The axis ONE life is drawn on: its own years, with room around them.

    "and for an individual their timeline can just be to the years important
    for their entry! doesn't need to be the whole period."

    This used to be the corpus scale -- every reign the collection holds --
    on the argument that a record drawn against its own span fills the strip
    end to end and says nothing. That argument is right about the BAND and
    wrong about the page: 62% of the people here are named in three entries or
    fewer, so the common record was a 2px sliver somewhere in three centuries,
    and its marriage and its death bound landed on the same pixel.

    THE PADDING IS WHAT MAKES BOTH TRUE. Room is left either side, so the
    record still does not fill the strip and a reader can see that the years
    stop -- but the room is proportional to the record, not to the collection.
    A man named across five years gets an axis of decades; Hugh le Despenser,
    whose pooled record runs 258 years, gets back most of the corpus, which is
    the honest scale for a record that long.

    CLAMPED TO THE CORPUS, so no axis claims years the collection does not
    cover. BOUNDED BY THE MARKS, because an office attested past the last
    entry would otherwise be drawn outside its own axis and clipped to the end
    -- which would silently move a date, the one thing this project never does.
    """
    if not corpus_span:
        return corpus_span
    c0, c1 = corpus_span
    years = [m["y0"] for m in (marks or [])] + [m["y1"] for m in (marks or [])]
    for d in (date_min, date_max):
        try:
            years.append(int(str(d)[:4]))
        except (TypeError, ValueError):
            pass
    years = [y for y in years if c0 <= y <= c1]
    if not years:
        return corpus_span
    lo, hi = min(years), max(years)
    pad = max(5, round((hi - lo) * 0.12))
    return (max(c0, lo - pad), min(c1, hi + pad))


# THE SECTIONS A LIFE IS ASKED FOR, in the order a reader asks them.
#
# "you organise these by: marriages, kids, relations, death etc -- each is a
# section, laid out through time with a little timeline."
#
# Every mark already carried the `kind` that says which of these it is; the
# page simply printed them as one list sorted by year, so a marriage, a
# justiciarship, a death bound and four fatherhoods interleaved into the run
# the owner pasted -- true in every particular and unreadable as a life.
#
# Deaths lead because a bound is the only fixed point most of these records
# have. Offices come last because they are the longest list and the one a
# genealogist scrolls past.
#
# WHAT THE CHART SECTIONS ARE. "we don't need a filter for the offices too btw!
# and we repeat the offices and death stuff for no particular reason" -- and
# that is exactly right: this page already carries an "Offices held" section
# of its own, and the lifetime bands above already state every death bound
# with the entry it was read from. Sections for those two said the same things
# a second time, in a second wording, which is the fault this project keeps
# catching. They stay in `marks` (the timeline still draws them, and the
# counts still measure them); they simply get no section of their own.
MARK_SECTIONS = (
    ("bound", "Death", "An upper bound: a death reaches the rolls after it "
                       "happened, never before."),
    ("marriage", "Marriages", "Years a writ calls them husband, wife or widow "
                              "-- not the year they married."),
    ("parent", "Parents", "Read from clauses naming them somebody's son or "
                          "daughter."),
    ("child", "Children", "Read from clauses naming them somebody's father or "
                          "mother."),
    ("kin", "Other relatives", "Brothers, kinsmen and the rest, as the entries "
                               "word them."),
)


# How many rows of a section stand open. The rest are the thinnest-attested,
# marked `weak`, and stay in their chronological place when opened.
OPEN_PER_SECTION = 6


def _evidence(m: dict) -> int:
    """How many entries stand behind one mark, for ranking what to fold.

    A relationship carries the entries that attest it; an office carries its
    own count. Nothing else is a measure of strength here, and guessing one
    (span length, say) would fold by something the reader cannot see.
    """
    rel = m.get("rel") or {}
    return len(rel.get("entries") or ()) or (m.get("n") or 0)


def _mark_sections(marks: list[dict], with_bounds: bool = True) -> list[dict]:
    """The same marks, cut into the sections above. No mark is added or lost.

    ORDER IS ALWAYS CHRONOLOGICAL, and what a fold hides is the THIN EVIDENCE
    rather than the tail of the list.

    "if we're collapsing stuff it can't just be chronological (either we need
    to collapse the less-attested info + have it show up in its correct
    position (chronological) when you click expand more, or we always need it
    expanded ...)".

    Taking the first six by year and folding the rest cuts a life in half at an
    arbitrary date: on a record running 1273 to 1347 it shows the 1270s and
    hides everything after, which is not a summary of anything. So every row is
    ranked by how many entries attest it, the thinnest are marked `weak`, and
    the list still goes by year -- so opening them puts each back where it
    belongs in the sequence instead of appending a block at the end.
    """
    out = []
    for kind, title, note in MARK_SECTIONS:
        if kind == "bound" and not with_bounds:
            continue          # the lifetime bands are already stating it
        rows = sorted((m for m in marks if m["kind"] == kind),
                      key=lambda m: (m["y0"], m["y1"]))
        if not rows:
            continue
        strong = sorted(rows, key=_evidence, reverse=True)[:OPEN_PER_SECTION]
        for m in rows:
            m["weak"] = m not in strong
        out.append({"kind": kind, "title": title, "note": note, "marks": rows,
                    "weak": sum(1 for m in rows if m["weak"]),
                    # How much of the corpus stands behind the whole section.
                    # "and with eg. death we wnat # entries too!" -- a count of
                    # rows says how many people are named, not how much
                    # evidence there is, and those are different numbers.
                    "entries": sum(_evidence(m) for m in rows),
                    "n": len(rows),
                    "y0": min(m["y0"] for m in rows),
                    "y1": max(m["y1"] for m in rows)})
    return out


# ---- the life chart's inputs -------------------------------------------------
# life_marks() draws everything the rolls date about one person on one bar. It
# was written against three shapes the old page built by hand; these give it
# the same three from the spine's reading and the served tables.

def life_relationships(family) -> list[dict]:
    """spine._family's buckets as the relationship rows life_marks reads: one
    row per relative, with the entries that attest it."""
    rows = []
    for bucket in family or []:
        for p in bucket.get("people", []):
            if not p.get("named"):
                continue
            href = p.get("href") or ""
            rows.append({
                "role": p["role"], "related_name": p["name"],
                "entries": p.get("entries") or [], "n_entries": len(p.get("entries") or []),
                "slug": href.split("/person/", 1)[1] if p.get("resolved") and "/person/" in href else None,
                "search": None if p.get("resolved") else (href or None),
                "uncertain": p.get("uncertain"),
                "alt_spellings": p["also_spelled"].split(", ") if p.get("also_spelled") else [],
                "event_type": "death" if p.get("death_event") else None})
    return rows


def office_spans(conn, person_id: int) -> list[dict]:
    """The offices a person held with the years each is attested, spellings
    of one office folded together, most held first."""
    from etl.db import table_exists
    from . import analytics
    from .offices import office_merges
    if not table_exists(conn, "office_holders"):
        return []
    offices = [dict(r) for r in conn.execute(
        "SELECT o.id AS office_id, o.slug, o.canonical_name,"
        " oh.first_date, oh.last_date, "
        " (SELECT COUNT(*) FROM office_holder_entries ohe WHERE ohe.person_id = oh.person_id AND ohe.office_id = oh.office_id) AS n"
        " FROM office_holders oh"
        " JOIN offices o ON o.id = oh.office_id WHERE oh.person_id = ?"
        " ORDER BY oh.first_date IS NULL, oh.first_date, o.canonical_name",
        (person_id,)).fetchall()]
    try:
        offices = analytics.fold_offices(conn, offices, office_merges(), person_id)
    except Exception:          # a corpus without the merge tables keeps the raw list
        pass
    return sorted(offices, key=lambda o: -(o.get("n") or 0))


def life_inputs(conn, person_id: int, family) -> tuple:
    """(lives, relationships, offices) for life_marks: the lives the record
    can hold with every kinsman resolved to a record and every bound to the
    entry that states it."""
    from urllib.parse import quote_plus
    from etl import life_events
    lives = lives_from_table(conn, person_id) or life_events.lifetimes(conn, person_id)
    if lives:
        kin_ids = {p["person_id"] for b in lives["bands"] for k in ("spouses", "parents", "children")
                   for p in b[k] if p.get("person_id")}
        kin = {}
        if kin_ids:
            qm = ",".join("?" * len(kin_ids))
            kin = {r["id"]: r for r in conn.execute(
                f"SELECT id, slug, display_name, canonical_name FROM persons WHERE id IN ({qm})",
                sorted(kin_ids))}
        for b in lives["bands"]:
            for k in ("spouses", "parents", "children"):
                for p in b[k]:
                    rec = kin.get(p.get("person_id"))
                    if rec:
                        p["name"] = rec["display_name"] or rec["canonical_name"]
                        p["href"] = f"/person/{rec['slug']}"
                    else:
                        p["href"] = "/people?q=" + quote_plus(p["name"])
                seen: set = set()
                b[k] = [p for p in b[k] if not (p["href"] in seen or seen.add(p["href"]))]
        anchor = {s: None for b in lives["bands"]
                  for s in (b.get("death_slug"), b.get("heir_slug"), b.get("widowed_slug")) if s}
        if anchor:
            qm = ",".join("?" * len(anchor))
            anchor = {r["slug"]: dict(r) for r in conn.execute(
                f"SELECT e.slug, e.entry_date, e.primary_type, l.canonical_name AS location_name"
                f" FROM entries e LEFT JOIN locations l ON l.id = e.location_id WHERE e.slug IN ({qm})",
                sorted(anchor))}
        for b in lives["bands"]:
            b["death_entry"] = anchor.get(b.get("death_slug"))
            b["heir_entry"] = anchor.get(b.get("heir_slug"))
            b["widowed_entry"] = anchor.get(b.get("widowed_slug"))
    # Shown where it says something: a record cut in two, or one the rolls
    # anchor at all. One band with nothing in it is the caveat already printed.
    if lives and not (lives.get("cuts") or any(b.get("death") or b.get("heir") or b.get("widowed")
                                               for b in lives.get("bands", []))):
        lives = None
    return lives, life_relationships(family), office_spans(conn, person_id)


def lives_from_table(conn, person_id: int) -> dict | None:
    """The lives the build cut this record into (person_lives), in the shape
    etl.life_events.lifetimes returns: each band's JSON carries the full band
    where the build wrote it, and the row's own columns fill anything a leaner
    build left out. None where the table has no rows, so the caller can fall
    back to cutting the record live."""
    import json
    from etl.db import table_exists
    if not table_exists(conn, "person_lives"):
        return None
    rows = conn.execute(
        "SELECT seq, date_from, date_to, y0, y1, n_entries, death_date, death_slug, widow, band"
        " FROM person_lives WHERE person_id = ? ORDER BY seq", (person_id,)).fetchall()
    if not rows:
        return None
    bands = []
    for r in rows:
        b = dict(json.loads(r["band"] or "{}"))
        def _int(v):
            try: return int(str(v)[:4])
            except (TypeError, ValueError): return None
        b.setdefault("y0", _int(r["y0"])); b.setdefault("y1", _int(r["y1"]))
        b["y0"] = _int(b.get("y0")); b["y1"] = _int(b.get("y1")) or b["y0"]
        b.setdefault("date_from", r["date_from"]); b.setdefault("date_to", r["date_to"])
        b.setdefault("n", r["n_entries"] or 0)
        b.setdefault("death", r["death_date"]); b.setdefault("death_slug", r["death_slug"])
        b.setdefault("widow", r["widow"])
        for k in ("heir", "heir_slug", "heir_who", "widowed", "widowed_slug", "widowed_by"):
            b.setdefault(k, None)
        for k in ("spouses", "parents", "children", "offices"):
            b.setdefault(k, [])
        b.setdefault("after", 0)
        b.setdefault("certainty", "exact" if (b["death"] or b["widowed"]) else ("inferred" if b["heir"] else "uncertain"))
        bands.append(b)
    # COUNTED THE WAY THE RECORD IS COUNTED, which this did not.
    #
    # etl.life_events was fixed to count the bands with DISTINCT and the
    # canonical filter, and the bands went from holding 3,187 entries over a
    # record of 2,325 to holding 2,253. This query was left behind, so the
    # remainder under them still counted every entry_persons row and every
    # duplicate reading: 82 undated where the build had written 72, and a
    # reader adding the page up got 2,335 against a record of 2,325. Ten
    # entries is a small wrong number, which is worse than a large one.
    #
    # Same shape as entry_count() below, which is the number the profile
    # heads its list with.
    dates = [d for (_id, d) in conn.execute(
        "SELECT DISTINCT ep.entry_id, e.entry_date FROM entry_persons ep"
        "  JOIN entries e ON e.id = ep.entry_id"
        f" WHERE ep.person_id = ? AND {canonical_sql(conn, 'e')}",
        (person_id,))]
    undated = sum(1 for d in dates if not d)
    return {"bands": bands, "cuts": max(0, len(bands) - 1), "dated": len(dates) - undated,
            "undated": undated, "total": len(dates)}


def entry_count(conn, person_id: int) -> int:
    """The entries a person's pages may claim: the canonical ones, counted the
    way the search and the entries page count them (etl.canonical), so the
    profile, the connections page and the list under them agree. Not
    persons.entry_count, a build-time denormalisation that counts second
    readings and paratext too (3,187 against 2,325 for Hugh le Despenser)."""
    return conn.execute(
        "SELECT count(DISTINCT ep.entry_id) FROM entry_persons ep"
        " JOIN entries e ON e.id = ep.entry_id"
        f" WHERE ep.person_id = ? AND {canonical_sql(conn, 'e')}",
        (person_id,)).fetchone()[0]


# ---------------------------------------------------------------------------
# no two people in one list may read alike

def name_without_collision(rows, out_key: str = "name") -> list:
    """Name every person in a list so that no two of them read the same.

    `persons.display_name` is the standard spelling of a name group, and
    115,727 of 285,423 people carry one that differs from their own
    `canonical_name`. That is deliberate and right on its own: it is what
    stops Despenser, Dispenser and Despenser' reading as three men.

    It is wrong when two of them land in the SAME list. /office/mayor-of-london
    printed "Gregory de Rokesle" twice, at 1273 to 1285 with 17 entries and
    again at 1280 with one, and they are not one man listed twice: the second
    is `gregory-de-rokeley`, whose own record is named Gregory de **Rokeley**
    and whose surname key happens to fold to the same `roksl`. A reader sees
    one name, two rows, and no way to tell which link is which. Worst case
    found is "Henry de Wengham" four times on /office/escheator.

    So where a list would print one name twice, each of those rows is named
    the way its own record names itself instead -- which is the rule
    `web.spine` already states for a clause that resolves to a record. It
    resolves every case: measured over all 52,901 office-holder rows, 583 of
    them collide on the displayed name and NONE collide on `canonical_name`.

    Rows that do not collide are untouched, so 98.9% of lists are unchanged.
    """
    rows = list(rows or [])
    seen: dict = {}
    for r in rows:
        shown = r.get("display_name") or r.get("canonical_name") or ""
        seen[shown] = seen.get(shown, 0) + 1
    for r in rows:
        shown = r.get("display_name") or r.get("canonical_name") or ""
        if seen.get(shown, 0) > 1 and r.get("canonical_name"):
            shown = r["canonical_name"]
        r[out_key] = shown
    return rows
