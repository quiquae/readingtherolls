"""Prosopographical enrichment of the persons tables.

Idempotent post-build pass (like etl/enrich.py). Run on any built corpus:

    python3 -m etl.people data/rolls.db

What it derives
---------------
* **Family keys** — every person gets a ``surname_key`` (phonetic skeleton of
  the surname, etl/phonetic.py) so spelling variants of one family cluster.
  Powers the ``/family/<key>`` view.
* **Dates & volume** — per-person ``date_min``/``date_max`` and entry/act counts,
  for the temporal range shown on the profile and for date-window
  disambiguation of same-named father/son.
* **Relationships & inferred women** — calendar entries routinely name a woman
  only through her husband ("Joan, late the wife of Geoffrey de Lysinaco").
  We extract these into ``person_relationships`` and, where the husband's
  surname matches a known family, create the woman as an *inferred* person
  ("Joan de Lysinaco", flagged, conservative) so she joins her family.
* **External authority links** — deterministic ODNB and Wikidata *search* URLs
  for every person (the ODNB text itself is paywalled; a curated overrides file,
  ``data/person_overrides.json``, lets you attach confirmed IDs, descriptions,
  and merges — e.g. a remarried woman's two names as one identity).

Nothing here needs the network; the overrides file is the hook for anything
that does (a future authenticated ODNB fetch can write into it).
"""
from __future__ import annotations

import argparse
import collections
import csv
import functools
import json
import os
import re
import sqlite3

from etl.db import connect as db_connect
import sys
from urllib.parse import quote_plus

from .phonetic import skeleton
from .persons import regnal_numeral
from .nameparts import LATIN_SURNAME_HEADS, PARTICLES
from .relations import (relations_in, roles_in, ACT_WORDS,
                        TITLE_WORDS)
from .textnorm import misreading_of, fold_name, slugify
# Safe to import at module level: surnamepairs reaches back for
# MIN_XREF_VOLUMES and parse_name, but only from inside its own functions.
from . import surnamepairs

_PARTICLE_SET = set(PARTICLES)

# Per-role base confidence for an extracted relationship (halved when uncertain).
_ROLE_CONF = {"wife": 0.7, "husband": 0.6, "son": 0.65, "daughter": 0.65,
              "child": 0.55, "spouse": 0.55, "parent": 0.6}
# Reciprocal role to attach under the *other* party when both are known.
# "son"/"daughter" are handled separately (_reciprocal_role, below): the
# rolls' own clause states the CHILD's sex and never the parent's, so a
# static "father" here is a guess dressed as a fact, and it is wrong on the
# served corpus in exactly the shape you would expect -- every entry keyed
# by role='father' whose own forename is unambiguously a woman's.
_RECIP = {"wife": "husband", "husband": "wife", "son": "father",
          "daughter": "father", "child": "parent", "spouse": "spouse",
          "parent": "child"}

# Latin/vernacular forenames ending in -a that are men's, not women's, so the
# ending alone must not decide it. Shared with `merge_fragments`, which needs
# the identical judgement for the identical reason (a same-surnamed record
# must not be folded, or labelled, across a sex it got wrong).
_MASC_A = {"andrea", "luca", "garsia", "garcia", "barnaba", "papa",
          "wiscarda", "cola"}


def mint_slug(conn, canon: str) -> str:
    """A slug never held by a living person AND never retired by a merge.

    A retired slug (person_name_merges.merged_slug) 301s to the person it
    merged into, but only while it 404s: reissuing it to a NEW person would
    send every old citation silently to the wrong man. The ledger check is
    what keeps a citation meaning one person forever.
    """
    base = slugify(canon) or "person"
    try:
        retired = {r[0] for r in conn.execute(
            "SELECT merged_slug FROM person_name_merges")}
    except sqlite3.OperationalError:
        retired = set()
    slug, n = base, 2
    while slug in retired or conn.execute(
            "SELECT 1 FROM persons WHERE slug=?", (slug,)).fetchone():
        slug = f"{base}-{n}"
        n += 1
    return slug


def _looks_female(raw: str | None) -> bool:
    """Sex of a forename at the SURFACE, before `forename_key` folds a Latin
    feminine ending onto a masculine key. Conservative on purpose: a false
    'female' only ever blocks a merge or withholds a "mother" label (a safe
    under-claim); it must never be asked to produce a false 'male', which is
    the mistake this function exists to stop `_reciprocal_role` from making."""
    from .forenames import is_female_forename
    import re as _re
    rl = (raw or "").strip().lower().rstrip("'’")
    if is_female_forename(raw):
        return True
    if rl in _MASC_A or rl.endswith(("ona", "ana")):
        return False
    return bool(_re.search(r"(a|ia|ina|illa|etta|cia|sia)$", rl))


# role -> (word if the RELATED party's forename reads female, neutral word
# otherwise). Both directions of the one relationship `_RECIP` could not
# carry: a "son"/"daughter" clause states the CHILD's sex and nothing about
# the parent it names, and a "father"/"mother" clause states the PARENT's
# sex and nothing about the child. `_RECIP` mapped both by a fixed word
# regardless -- "father" as the child's reciprocal always, and, since
# neither "father" nor "mother" was a `_RECIP` key at all, each of THOSE
# self-mirrored onto the other party too ("mother" meeting "mother" 584
# times, "father" meeting "father" 10,579 times on the served corpus, a
# child called their own parent's parent). "parent" and "child" are this
# project's own established neutral words already (`_RECIP["parent"] ==
# "child"`), so neither is invented for this.
#
# The owner (2026-08, "um IDK there? i think 'sibling' is fine + we should
# still have them linked in familial relationships to nephews, uncles atc")
# accepted "sibling" as the same kind of neutral word, and asked for the same
# treatment on the generational pairs that have no gendered/neutral split of
# their own in English. Measured self-mirroring on the served (pre-fix)
# corpus, the same shape as father/mother: brother meeting brother 6,426 of
# 8,166 rows (78.7%), sister/sister 1,114 of 1,521 (73.2%), kinsman/kinsman
# 72 of 209, kinswoman/kinswoman 10 of 13, nephew/nephew 96 of 200,
# niece/niece 18 of 31, uncle/uncle 28 of 76, aunt/aunt 18 of 25 -- an aunt's
# own profile calling her "aunt" of the nephew she is aunt to, exactly the
# "a child called their own parent's parent" mistake one generation over.
#
# Two of these have no invented middle ground, and none was made up:
#   * nephew/niece <-> uncle/aunt has no single ordinary English word for
#     "uncle-or-aunt", so the neutral reciprocal is that plain phrase --
#     "uncle or aunt" / "nephew or niece" -- rather than a coinage.
#   * kinsman/kinswoman already has one: "kin" is ordinary English and is
#     what the rolls mean, so it is the neutral word here exactly as
#     "parent"/"child"/"sibling" are elsewhere.
# "cousin" needed no entry: the rolls' own word is already the same in both
# directions (a cousin's cousin is a cousin), so the untouched `_RECIP`
# fallback -- returns the role unchanged when it isn't a `_GENDERED_RECIP`
# key -- was already correct. Confirmed by measurement, not assumed:
# cousin/cousin self-mirrors only 4 times, and that is the relationship
# being read correctly, not the bug. Grandparent/grandchild words
# (grandson, granddaughter, grandfather, grandmother) have the same
# self-mirroring risk in the code but zero rows of any of them exist in the
# served corpus today, so there is nothing to fix yet; left for whoever next
# touches this if a volume that uses them is added.
_GENDERED_RECIP = {
    "son": ("mother", "parent"), "daughter": ("mother", "parent"),
    "father": ("daughter", "child"), "mother": ("daughter", "child"),
    "brother": ("sister", "sibling"), "sister": ("sister", "sibling"),
    "nephew": ("aunt", "uncle or aunt"), "niece": ("aunt", "uncle or aunt"),
    "uncle": ("niece", "nephew or niece"),
    "aunt": ("niece", "nephew or niece"),
    "kinsman": ("kinswoman", "kin"), "kinswoman": ("kinswoman", "kin"),
}


def _reciprocal_role(role: str, related_name: str | None) -> str:
    """The word for how the RELATED party stands to the subject, mirroring a
    stated clause onto that party's own record.

    `_RECIP` is right for every role except the parent/child, sibling,
    nephew-niece/uncle-aunt and kinsman-kinswoman words: "Andrew, son and
    heir of Joan Sakevylle" states Andrew's sex, not Joan's, and
    `_RECIP["son"] == "father"` used to write that word onto Joan's own
    profile regardless. On the served corpus this produced 57,117 rows of
    role='father', of which at least 2,463 name a person whose own forename
    is unambiguously a woman's (Eleanor, Alice, Agnes, Matilda, Margaret,
    Joan among them) -- a floor, not a ceiling, since `_looks_female` is
    conservative and a forename outside its lists still answers "no". The
    same self-mirroring, same shape, was measured on every other role
    `_GENDERED_RECIP` now covers (see the comment above it for the counts).

    So each of these clauses mirrors to the gendered word only where the
    related party's OWN forename is recognisably a woman's, and to the
    neutral word -- never a guessed "father", "brother" or "uncle" --
    everywhere else: an unrecognised forename is exactly the case where the
    rolls have not told us, and the neutral word is the honest one for that.
    A clause that states "father of", "brother of", "uncle of" or any other
    role outright about the party THIS row is being written for
    (etl.relations._KIN_RE, _ANAPHOR_RE, _CHILD_RE's own subject-side row)
    is the rolls' own word already and never passes through here -- this
    only ever writes the party this project inferred, not stated.

    Whatever word comes back, the relationship ROW is written regardless
    (see extract_relationships, both INSERT INTO person_relationships call
    sites below): a role this function cannot gender is a reason to describe
    the link honestly, never a reason to drop it. The two people stay linked
    even when the word is "sibling" or "kin"."""
    gendered = _GENDERED_RECIP.get(role)
    if gendered is None:
        return _RECIP.get(role, role)
    female_word, neutral_word = gendered
    forename = parse_name(related_name or "").get("forename")
    return female_word if _looks_female(forename) else neutral_word


def parse_name(canonical: str) -> dict:
    """Split a canonical name into forename / particle / surname / surname_key."""
    name = re.sub(r"\s*\(family\)\s*$", "", canonical or "").strip()
    tokens = name.split()
    if not tokens:
        return {"forename": None, "particle": None, "surname": None, "surname_key": ""}
    # A single token that is NOT a known forename is a bare surname used alone
    # ("Stuteville", "Despenser") — record it as a surname so the person joins
    # their family instead of becoming a hidden forename-only singleton.
    if len(tokens) == 1:
        from .forenames import is_forename as _isf
        if not _isf(tokens[0]):
            return {"forename": None, "particle": None, "surname": tokens[0],
                    "surname_key": skeleton(tokens[0])}
    forename = tokens[0]
    # find a particle
    rest = tokens[1:]
    particle = None
    surname_tokens = rest
    for i, tok in enumerate(rest):
        two = " ".join(rest[i:i + 2]).lower()
        if two in _PARTICLE_SET:
            particle = two
            surname_tokens = rest[i + 2:]
            break
        if tok.lower() in _PARTICLE_SET:
            particle = tok.lower()
            surname_tokens = rest[i + 1:]
            break
    if particle is None and len(rest) >= 1:
        surname_tokens = rest  # plain "Forename Surname"
    surname = " ".join(surname_tokens) if surname_tokens else None
    # Key on the whole surname (joined) so spelling variants of one family
    # cluster (Sackville/Sakeville/Saukevill) without collapsing genuinely
    # different families that merely share a first token (Bello Campo vs Balliol).
    key_src = "".join(surname_tokens) if surname_tokens else (
        "" if rest else forename or "")
    return {"forename": forename, "particle": particle, "surname": surname,
            "surname_key": skeleton(key_src)}


# The owner (2026-08, "also this is an old problem but we can't show 1 name
# people !! 'joan' is not enough for a person"): a person record whose whole
# name is a bare forename is a BUCKET, not an individual -- every unnamed
# "Joan" in the rolls, pooled onto one record. Measured on the served
# corpus: canonical_name='Joan' is ONE row with 861 person_relationships
# rows naming 153 distinct other people, none of whom are the same woman's
# -- exactly the shape `web.circle.biggest()` and `/people` already guard
# against, in their own words ("that record came top of this list with 152
# relatives, none of whom are the same woman's"), each with its own ad hoc
# `surname IS NOT NULL AND surname <> ''` check.
#
# Both of those checks miss the SHEARED case: a name ending in a bare
# connective with nothing after it -- "John Fitz" (273 entries), "Henry le
# Fiz" (98) -- is the identical bucket by the identical test, 61 more
# records on the served corpus that a plain `surname <> ''` check waves
# through, because `surname` there is empty (or, for a handful, literally
# just the connective, "de"/"fitz") in exactly the way a bare "Joan" is.
# `_PARTICLE_SET` (etl.nameparts, via parse_name above) is the same
# connective lexicon the name parser itself uses, so "is this surname
# actually just a dangling particle" is asked the one way this project
# already asks it, not a second list invented here to drift from the first.
#
# A fourth, DIFFERENT bug produces a fourth bucket shape: a title word
# sitting in the forename slot ("Cardinal de Pel", "Serjeant Thomas" --
# surname="Thomas", a forename filed as a surname behind it) -- 30 records,
# 41 entries, on the served corpus. Included here because the downstream
# treatment is identical -- not a real individual, must not be presented as
# one -- even though the cause is a mis-parse this function does not fix;
# that belongs to whichever extraction pattern is misreading a title phrase
# as a person's name, a separate piece of work.
#
# Checked the printed indexes first, as this project's own principle asks
# (`python3 -m etl.aalt.index_parser` and `printed_index`): for the highest-
# volume bare names the EDITORS also could not surname them ("Joan" prints
# under a ditto mark with no headword of its own in several volumes,
# description "wife of Richard", "daughter of", "capmaker" -- real
# qualifiers, but not an identity to merge on). 27 of the 82 bare-forename/
# sheared names have an exact fold match in the printed index at all, and 23
# of those carry a description; none supplies the surname our own
# extraction is missing. So this is not a rescue this function should do
# instead of flagging -- the index confirms the bucket, it does not resolve
# it -- though the description text itself is worth surfacing on a bucket
# record's own page, a display decision for whoever renders one.
def is_unidentified_name(forename: str | None, surname: str | None) -> bool:
    """True when nothing in the rolls (or this project's own extraction)
    narrows this record past a bare forename, a bare surname, or a title
    word standing where a personal name should. NEVER DELETE A READING: this
    says whether a record should be PRESENTED as an individual, not whether
    it, or the relationships/entries naming it, should exist -- those stay,
    exactly as read."""
    fore = (forename or "").strip()
    sur = (surname or "").strip()
    if fore.lower() in TITLE_WORDS:
        return True                          # a title, not a forename
    if fore.lower() in ACT_WORDS:
        return True                          # a clause fragment, not a name
    if sur and sur.lower() in _PARTICLE_SET:
        return True                          # sheared: a connective, not a surname
    return not fore or not sur               # bare forename, or bare surname


def _office_rescue(titles: str | None) -> str | None:
    """The single office or title that identifies an otherwise-bare-named
    record, or None.

    Exactly one distinct title, never more. `tag_titles` unions every title
    the corpus ever reads under this canonical name, and on a bare forename
    that union is itself a pooling symptom, not a rescue: on the served
    corpus "Joan" carries six different abbesses' titles ("Abbess of
    Elnestowe", "of Romeseye", "of Shaftesbury"...) and "Constance" carries
    an abbess, a countess of two counties and a duchess -- five or six
    different women sharing a forename, the exact fault this column exists
    to flag, not evidence against it. A single-title test is what tells
    "Constance" (still a bucket) apart from a genuinely single "John Fitz,
    Goldsmith of London" (one office, one plausible man, 272 entries)."""
    titles_list = [t for t in (titles or "").split("; ") if t.strip()]
    return titles_list[0] if len(titles_list) == 1 else None


def _named_for_office(display_name: str | None, canonical_name: str,
                      title: str) -> str:
    """The rescued display name: the record's own best name, plus the office.

    Built from `display_name` and not `canonical_name`, because by the time
    this runs display_name may already carry a repair canonical_name does
    not. On the served corpus one record reads canonical "William del Le"
    (a sheared particle) against display "William del Lee", and rebuilding
    from canonical put the shear back -- a rescue that damaged the one
    field a reader sees.

    Idempotent: re-running must not stack ", Knight, Knight". The suffix
    test is what makes a second pass a no-op rather than a corruption, and
    this function IS re-run on every rebuild.
    """
    base = (display_name or "").strip() or canonical_name
    suffix = f", {title}"
    return base if base.endswith(suffix) else base + suffix


def flag_unidentified_names(conn: sqlite3.Connection, quiet: bool = False) -> int:
    """Write `persons.unidentified` from `is_unidentified_name`, run LAST in
    `enrich_people` -- after every merge/split/rename pass (including
    `tag_titles`, which this reads) has settled each record's final name and
    titles, so this reads the corpus the way it actually ships.

    The owner (2026-08, on "Constance"): "just 'constance' is not a person
    (maaaybe you could do Constant, abbess of XX but constance itself is not
    a useful identity name) -- same as the 'joan problem'". A bare forename
    plus an office IS an identity: "Constance, Abbess of Barking" identifies
    a person, "Constance" alone does not. So a record `is_unidentified_name`
    would otherwise flag is spared where `persons.titles` (already folding a
    religious house's title in -- "Abbess", "Prioress" are ordinary
    TITLE_WORDS, so no separate religious-house check is needed) gives it
    exactly one office (`_office_rescue`, above). The rescued display_name
    carries that qualifier, so a reader is shown "John Fitz, Goldsmith of
    London", never the bare bucket-shaped name.

    A title word sitting in the forename slot ("Cardinal de Pel") is never
    rescued this way: that is a mis-parse, not a missing distinguisher, and
    no amount of title evidence turns a corrupted name into a real one.

    Checked, and deliberately NOT built yet: a printed-index description
    ("capmaker of Buchan") can identify a record the same way an office
    does, and is worth its own rule -- but most descriptions on these
    records are fragments a naive "has non-trivial text" test cannot tell
    from a real qualifier ("and denise", "inquisition taken at", "buried in
    maiden" all passed a first attempt at that test and are not identities).
    Left for a pass that reads the description text properly instead of
    shipping a rule that would rescue records exactly as bucket-shaped as
    the one this fixes.

    This never touches `person_relationships` or `entry_persons`: a relation
    a clause states, and the entry it came from, are real regardless of
    whether the person it names can be told apart from every other person
    who shares that one word (NEVER DELETE A READING). What `unidentified`
    governs is PRESENTATION -- people listings, families, circles -- and
    that is display's job, not this column's; this column exists so every
    view asks the one already-correct question instead of re-typing an ad
    hoc `surname <> ''` and missing the sheared case the way `/people` and
    `web.circle.biggest()` independently did."""
    rows = conn.execute(
        "SELECT id, forename, surname, canonical_name, display_name,"
        " titles FROM persons").fetchall()
    flags, rescues, spared = [], [], 0
    for r in rows:
        fore = (r["forename"] or "").strip()
        bucket = is_unidentified_name(r["forename"], r["surname"])
        # NEITHER KIND OF NON-NAME IS RESCUABLE. A title word in the
        # forename slot is a mis-parse and an act word is a clause
        # fragment; an office attached to either names nothing, and
        # without ACT_WORDS here the corpus would have grown a
        # "Writing of John, Knight".
        rescuable = (bucket and fore.lower() not in TITLE_WORDS
                     and fore.lower() not in ACT_WORDS)
        title = _office_rescue(r["titles"]) if rescuable else None
        flags.append((0 if title else int(bucket), r["id"]))
        if title:
            spared += 1
            named = _named_for_office(r["display_name"],
                                      r["canonical_name"], title)
            if named != (r["display_name"] or ""):
                rescues.append((named, r["id"]))
    conn.executemany("UPDATE persons SET unidentified=? WHERE id=?", flags)
    if rescues:
        conn.executemany("UPDATE persons SET display_name=? WHERE id=?", rescues)
    n = sum(f for f, _ in flags)
    if not quiet:
        print(f"  {n} of {len(rows)} person records carry no name past a bare"
              " forename/surname, a dangling particle, or a title word;"
              " flagged for display, not merged or deleted"
              f" ({spared} spared by a single office/title, of which"
              f" {len(rescues)} had to be renamed for it; the rest already"
              " carried the office, because this runs on every rebuild)",
              file=sys.stderr)
    return n


def odnb_search_url(name: str) -> str:
    return "https://www.oxforddnb.com/search?q=" + quote_plus(name)


def wikidata_search_url(name: str) -> str:
    return "https://www.wikidata.org/w/index.php?search=" + quote_plus(name)


# ----------------------------------------------------------------------------

def ensure_schema(conn: sqlite3.Connection) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(persons)")}
    add = {
        "forename": "TEXT", "surname": "TEXT", "surname_key": "TEXT",
        "date_min": "TEXT", "date_max": "TEXT",
        "n_entries": "INTEGER", "n_acts": "INTEGER",
        "odnb_url": "TEXT", "wikidata_url": "TEXT",
        "description": "TEXT", "description_source": "TEXT",
        "name_inferred": "INTEGER DEFAULT 0",
        "titles": "TEXT", "is_religious": "INTEGER DEFAULT 0",
        "auto_created": "INTEGER DEFAULT 0",
        "unidentified": "INTEGER DEFAULT 0",
    }
    for name, decl in add.items():
        if name not in cols:
            conn.execute(f"ALTER TABLE persons ADD COLUMN {name} {decl}")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS person_relationships ("
        " id INTEGER PRIMARY KEY,"
        " person_id INTEGER NOT NULL REFERENCES persons(id) ON DELETE CASCADE,"
        " role TEXT NOT NULL, related_name TEXT,"
        " related_person_id INTEGER REFERENCES persons(id),"
        " entry_id INTEGER REFERENCES entries(id),"
        " event_type TEXT, confidence REAL, uncertain INTEGER DEFAULT 0,"
        " inferred INTEGER DEFAULT 1)")
    # add new columns if upgrading an older relationships table
    rcols = {r[1] for r in conn.execute("PRAGMA table_info(person_relationships)")}
    for name, decl in (("event_type", "TEXT"), ("confidence", "REAL"),
                       ("uncertain", "INTEGER DEFAULT 0")):
        if name not in rcols:
            conn.execute(f"ALTER TABLE person_relationships ADD COLUMN {name} {decl}")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_persrel_person"
                 " ON person_relationships(person_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_persrel_event"
                 " ON person_relationships(event_type)")
    # THE OTHER DIRECTION, for the same reason idx_entry_persons_person
    # exists a few lines below: an index on person_id serves "who is related
    # to this person" and nothing serves "who is this person related FROM".
    #
    # The family page asks the second question -- which women married into
    # this family, found by walking from the spouse's surname back through
    # the relationship -- and without this it was `SCAN pr` over 255,540
    # rows plus two temp B-trees, on a page about a family with two members:
    # 161 ms of a 310 ms median family page, and there are 100,204 of them.
    # With it the planner drives from the spouse's surname_key instead:
    # 0.1 ms. Role is the second column so `role IN ('wife','husband',
    # 'spouse')` is read off the index too.
    conn.execute("CREATE INDEX IF NOT EXISTS idx_persrel_related"
                 " ON person_relationships(related_person_id, role)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_persons_surname_key"
                 " ON persons(surname_key)")
    # "THE MOST-ATTESTED X" IS AN ACCESS PATTERN, NOT A PAGE.
    #
    # `ORDER BY entry_count DESC, canonical_name LIMIT n` is how this site
    # asks its commonest question - the people the rolls name most, the
    # places the seal was most often - and it is asked by /browse, /people
    # and every "where should I start" list. Unindexed it is `SCAN persons`
    # plus a temp B-tree: 285,423 rows read and sorted to hand back twelve,
    # measured at 947 ms of the 1,065 ms /browse spent.
    #
    # Sorted on the index instead, SQLite walks it in order and stops at the
    # LIMIT: `SCAN persons USING INDEX idx_persons_attested`, no temp
    # B-tree. canonical_name is the second column because it is the
    # tie-break, so the whole ORDER BY comes off one index and nothing is
    # left to sort. 4.0 s to build.
    conn.execute("CREATE INDEX IF NOT EXISTS idx_persons_attested"
                 " ON persons(entry_count DESC, canonical_name)")
    # critical at scale: person->entries direction (the UNIQUE on
    # entry_persons only serves entry_id-first lookups)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_entry_persons_person"
                 " ON entry_persons(person_id)")
    conn.commit()


def derive_core(conn: sqlite3.Connection) -> int:
    """Fill name parts, family key, date range, counts, external links.

    Set-based: two GROUP BY scans build the per-person aggregates in one pass
    each (instead of 2 queries × N persons), then a single batched executemany
    writes everything. This keeps the pass near-instant even at tens of
    thousands of people — the per-person loop here used to dominate build time.
    """
    dates: dict[int, tuple] = {}
    for r in conn.execute(
            # A date we have marked uncertain is not evidence of when someone
            # lived: one misread numeral was giving people a span of 1061 to
            # 1481. Trusted dates decide the span; a person attested only in
            # uncertain ones keeps what little they have.
            "SELECT ep.person_id AS pid,"
            " MIN(CASE WHEN COALESCE(e.date_confidence,'') <> 'uncertain'"
            "  THEN e.entry_date END)"
            "   AS dmin_ok,"
            " MAX(CASE WHEN COALESCE(e.date_confidence,'') <> 'uncertain'"
            "  THEN e.entry_date END)"
            "   AS dmax_ok,"
            " MIN(e.entry_date) AS dmin, MAX(e.entry_date) AS dmax,"
            " COUNT(DISTINCT e.id) AS ne"
            " FROM entry_persons ep JOIN entries e ON e.id = ep.entry_id"
            " WHERE e.entry_date IS NOT NULL GROUP BY ep.person_id"):
        dates[r["pid"]] = (r["dmin_ok"] or r["dmin"],
                           r["dmax_ok"] or r["dmax"], r["ne"])
    acts: dict[int, int] = {}
    for r in conn.execute(
            "SELECT ep.person_id AS pid, COUNT(*) AS n FROM entry_persons ep"
            " JOIN entry_items ei ON ei.entry_id = ep.entry_id"
            " GROUP BY ep.person_id"):
        acts[r["pid"]] = r["n"]

    rows = conn.execute("SELECT id, canonical_name FROM persons").fetchall()
    updates = []
    for r in rows:
        p = parse_name(r["canonical_name"])
        dmin, dmax, ne = dates.get(r["id"], (None, None, 0))
        updates.append((p["forename"], p["surname"], p["surname_key"],
                        dmin, dmax, ne or 0, acts.get(r["id"], 0),
                        odnb_search_url(r["canonical_name"]),
                        wikidata_search_url(r["canonical_name"]), r["id"]))
    conn.executemany(
        "UPDATE persons SET forename=?, surname=?, surname_key=?, date_min=?,"
        " date_max=?, n_entries=?, n_acts=?,"
        " odnb_url=COALESCE(odnb_url, ?), wikidata_url=COALESCE(wikidata_url, ?)"
        " WHERE id=?", updates)
    conn.commit()
    return len(rows)


def person_index(conn) -> dict:
    """folded canonical/variant name -> person id, for resolving names to people.

    The shared lookup: the offices and life-event layers use this one too, so
    every layer resolves a name to the same person. Reads by column position so
    it works with or without a Row factory, and tolerates a missing
    person_variants table."""
    idx: dict[str, int] = {}
    canon: dict[int, str] = {}
    for r in conn.execute("SELECT id, canonical_name FROM persons"):
        idx.setdefault(fold_name(r[1]), r[0])
        canon[r[0]] = r[1]
    # A variant is identity evidence only if it is the same NAME. This index
    # is what re-extraction resolves against, so a variant that is really a
    # different man is self-perpetuating: "William de Bereford" sitting on the
    # William de Sutton record sends every Bereford entry back to Sutton on
    # every rebuild, which is why re-extracting never cleared the pooling.
    xrefs = _xref_pairs(conn)
    try:
        rows = conn.execute("SELECT person_id, variant_name FROM person_variants")
    except sqlite3.OperationalError:
        return idx
    for pid, variant in rows:
        if not _is_the_same_name(canon.get(pid, ""), variant, xrefs):
            continue
        idx.setdefault(fold_name(variant), pid)
    return idx


# The General Indexes are the authority, but they are OCR'd too, so a
# cross-reference printed in ONE volume is as likely to be scanner damage as
# an editorial judgement: "Giyfford. See Clifford." is the scan's reading of
# "Clyfford. See Clifford.", and taking it at face value moved the whole
# Giffard family (2,427 entries) under Clifford's key. name_xrefs.n_seen
# counts the index volumes that print the pair, so "more than one volume" is
# the standing test for whether the editors really said it.
MIN_XREF_VOLUMES = 2

# The curator's file for the index pairings that test refuses. A row marked
# status=confirmed is re-admitted; status=rejected takes a pair back out.
INDEX_PAIRS_CSV = "data/aalt/index_name_pairs.csv"


def _xref_pairs(conn, min_volumes: int = MIN_XREF_VOLUMES) -> set:
    """The surname-sound pairs the printed indexes themselves identify, and
    that more than one volume prints (MIN_XREF_VOLUMES)."""
    try:
        return {(a, b) for a, b in conn.execute(
            "SELECT source_key, target_key FROM name_xrefs WHERE n_seen >= ?",
            (min_volumes,))}
    except sqlite3.OperationalError:
        return set()


def _is_the_same_name(canonical: str, variant: str, xrefs: set) -> bool:
    """Is this variant a spelling of that person's name, or another man's?"""
    if not canonical or not variant:
        return False
    a = (parse_name(canonical)["surname"] or "").lower()
    b = (parse_name(variant)["surname"] or "").lower()
    if not a or not b:
        return True            # nothing to compare on; the old behaviour
    from etl.personsplit import _one_man_after_all
    return bool(_one_man_after_all(a, b, xrefs))


def _make_person(conn, canon: str, inferred: bool, note: str, idx: dict) -> int | None:
    """Create (or find) a person for an extracted name; keep idx in sync.
    Returns None for stop-listed shapes (misparse guard for relation-derived
    people — 'Tower de London' must never become a person via a clause)."""
    from .persons import FORENAME_STOP, SURNAME_STOP, numeral_garble
    p0 = parse_name(canon)
    if not p0["forename"] or p0["forename"] in FORENAME_STOP:
        return None
    if p0["surname"] and (p0["surname"] in SURNAME_STOP
                          or numeral_garble(p0["surname"])):
        return None
    fkey = fold_name(canon)
    if fkey in idx:
        return idx[fkey]
    slug = mint_slug(conn, canon)
    p = parse_name(canon)
    cur = conn.execute(
        "INSERT INTO persons (slug, canonical_name, display_name, status, notes,"
        " forename, surname, surname_key, name_inferred, entry_count,"
        " odnb_url, wikidata_url, auto_created) VALUES (?,?,?,?,?,?,?,?,?,0,?,?,1)",
        (slug, canon, canon, "candidate", note, p["forename"], p["surname"],
         skeleton(p["surname"] or p["forename"] or ""), 1 if inferred else 0,
         odnb_search_url(canon), wikidata_search_url(canon)))
    idx[fkey] = cur.lastrowid
    return cur.lastrowid


def _mint_extracted(conn, canon: str) -> int:
    """A new record for a name the extractor found and no record holds."""
    slug = mint_slug(conn, canon)
    parsed = parse_name(canon)
    cur = conn.execute(
        "INSERT INTO persons (slug, canonical_name, display_name, status,"
        " notes, forename, surname, surname_key, name_inferred,"
        " entry_count, odnb_url, wikidata_url, auto_created)"
        " VALUES (?,?,?,?,?,?,?,?,0,0,?,?,0)",
        (slug, canon, canon, "candidate",
         "Auto-extracted by pattern match; not human-verified.",
         parsed["forename"], parsed["surname"], parsed["surname_key"],
         odnb_search_url(canon), wikidata_search_url(canon)))
    return cur.lastrowid


def link_by_fold(conn: sqlite3.Connection, entry_ids,
                 quiet: bool = False) -> dict:
    """Link only these entries to people, minting a person only where no
    record the corpus holds has the name.

    On 2026-11-10, rehearsing the ingest of three Iowa patent volumes (10,831
    entries) on a clone of the served corpus, `--reextract` ran the whole
    people layer again over all 595,491 entries: +12,597 persons, 11,188
    auto-merges and 887 persons purged, corpus-wide, still running at 59
    minutes (docs/review/2026-11-10-the-iowa-companions-rest.md). A companion
    of an ingest cannot re-judge 285,423 people.

    This feeds the extractor `reextract_persons` runs (PersonAggregator) only
    these entries, and looks each name up as that pass does: `person_index`,
    a record's canonical name or a variant that is the same name, compared
    by `fold_name`. A match gets these entries' links and nothing else: its
    id, slug, names, variants and links stay as they are, and its
    `entry_count` rises by the links added here (a stale count stays as
    stale as it was). No match mints a person, with the spellings these
    entries give, except where the whole layer would delete that person at
    once: a surname that is a mangled numeral (`purge_numeral_persons`:
    "Edward IIL", King Edward III cited in the text, was the first name this
    minted on the Iowa rehearsal) or a damaged shape no printed index
    attests (`purge_fragment_persons`). Such a name gets no person and no
    link, as after those purges. None of the other corpus-wide passes runs
    (merges, family keys, display names), so a person minted here is judged
    by them at the next whole rebuild. Inserting persons withdraws the
    `person_folds` stamp (its triggers): run `etl.precompute --only folds`
    after.
    """
    from .persons import (PersonAggregator, LINK_CONFIDENCE, numeral_garble,
                          suspicious_surname)

    ids = sorted({int(i) for i in entry_ids})
    agg = PersonAggregator()
    n_read = 0
    for chunk in _in_batches(ids):
        for eid, text in conn.execute(
                "SELECT id, entry_text FROM entries WHERE id IN"
                f" ({','.join('?' * len(chunk))}) ORDER BY id", chunk):
            agg.feed(eid, text or "")
            n_read += 1
    existing = person_index(conn)
    minted: set[int] = set()
    added: collections.Counter = collections.Counter()
    names_held = refused = 0
    attested = None
    for p in agg.finalize():
        canon = p["canonical_name"]
        key = fold_name(canon)
        pid = existing.get(key)
        if pid is None:
            surname = parse_name(canon)["surname"]
            if surname and numeral_garble(surname):
                refused += 1
                continue
            if surname and suspicious_surname(surname):
                if attested is None:
                    attested = _index_attested_heads(conn)
                if surname.lower() not in attested:
                    refused += 1
                    continue
            pid = _mint_extracted(conn, canon)
            existing[key] = pid
            minted.add(pid)
            for variant, freq in p["variants"].items():
                conn.execute(
                    "INSERT INTO person_variants (person_id, variant_name,"
                    " frequency) VALUES (?,?,?) ON CONFLICT(person_id,"
                    " variant_name) DO UPDATE SET"
                    " frequency = MAX(frequency, excluded.frequency)",
                    (pid, variant, freq))
        elif pid not in minted:
            names_held += 1
        for eid in p["entry_ids"]:
            cur = conn.execute(
                "INSERT OR IGNORE INTO entry_persons (entry_id, person_id,"
                " confidence, method) VALUES (?,?,?,'exact_string')",
                (eid, pid, LINK_CONFIDENCE))
            added[pid] += cur.rowcount
    conn.executemany(
        "UPDATE persons SET entry_count = COALESCE(entry_count, 0) + ?"
        " WHERE id = ?", [(n, pid) for pid, n in added.items() if n])
    conn.commit()
    stats = {
        "entries": n_read,
        "names_held": names_held,
        "minted": len(minted),
        "refused": refused,
        "links_to_held": sum(n for pid, n in added.items()
                             if pid not in minted),
        "links_to_minted": sum(n for pid, n in added.items()
                               if pid in minted),
    }
    if not quiet:
        print(f"link_by_fold: {stats['entries']} entries read;"
              f" {stats['names_held']} names linked to records the corpus"
              f" held ({stats['links_to_held']} links), {stats['minted']}"
              f" persons minted ({stats['links_to_minted']} links),"
              f" {stats['refused']} names refused as the whole layer's purges"
              " would", file=sys.stderr)
    return stats


def reextract_persons(conn: sqlite3.Connection, quiet: bool = False) -> int:
    """Backfill persons from the base name-extraction patterns WITHOUT a full
    rebuild. The build-time pass once kept only the top-800 most-attested
    people; this re-runs the same extractor over the stored entries and creates
    everyone above the (now much lower) thresholds — so 'Richard le Palmere'
    gets a profile even before the next rescrape/rebuild."""
    from .persons import PersonAggregator, LINK_CONFIDENCE

    agg = PersonAggregator()
    for e in conn.execute("SELECT id, entry_text FROM entries"):
        agg.feed(e["id"], e["entry_text"] or "")
    existing = person_index(conn)
    made = linked = 0
    for p in agg.finalize():
        canon = p["canonical_name"]
        pid = existing.get(fold_name(canon))
        if pid is None:
            pid = _mint_extracted(conn, canon)
            existing[fold_name(canon)] = pid
            made += 1
        for variant, freq in p["variants"].items():
            conn.execute(
                "INSERT INTO person_variants (person_id, variant_name, frequency)"
                " VALUES (?,?,?) ON CONFLICT(person_id, variant_name)"
                " DO UPDATE SET frequency = MAX(frequency, excluded.frequency)",
                (pid, variant, freq))
        for eid in p["entry_ids"]:
            cur = conn.execute(
                "INSERT OR IGNORE INTO entry_persons (entry_id, person_id,"
                " confidence, method) VALUES (?,?,?,'exact_string')",
                (eid, pid, LINK_CONFIDENCE))
            linked += cur.rowcount
    conn.commit()
    if not quiet:
        print(f"reextract: +{made} persons, +{linked} entry links",
              file=sys.stderr)
    return made


def retire_other_mens_names(conn: sqlite3.Connection,
                            quiet: bool = False) -> dict:
    """Take another man's name, and his duplicated entries, off a record.

    person_index used to map EVERY recorded spelling to its person, so a
    variant that was really a different man sent his entries back to the
    envelope on every rebuild. The index is fixed (_is_the_same_name), but the
    rows it wrote outlive the fix: "William de Bereford" still sits on the
    William de Sutton record with 1,211 attestations, and the entries are now
    attributed to BOTH men. Re-extraction cannot clear that, because it only
    ever inserts.

    Nothing here decides an attribution. The name MOVES to the record it
    belongs to, so no spelling is ever lost, and a link is dropped only when
    it is provably a duplicate of one that already exists:

      * the spelling on this record is not a spelling of this record's name;
      * a person record already exists under that spelling, and the entry is
        already linked to it, so the entry keeps its attribution;
      * the entry text carries no spelling of THIS record's name, so the link
        cannot have come from a mention of him.

    An entry that names both men keeps both links. A foreign name with no
    record of its own is left exactly where it is, and
    personsplit.propose_from_variant_surnames puts it in front of a human
    instead. A curator-confirmed record is never touched. Idempotent.
    """
    from .persons import _person_key
    canon: dict[int, str] = {}
    confirmed: set[int] = set()
    owner_of: dict[str, set] = {}
    # "John Weston" and "John de Weston" are one man to the extractor that
    # produced both spellings (etl.persons._person_key drops the particle and
    # aggregates them into one group), so a name whose only difference from
    # its owner's is a 'de' must find him. Asking the extractor's own key
    # settles it without inventing a second rule about particles.
    owner_of_man: dict[str, set] = {}
    for pid, name, status in conn.execute(
            "SELECT id, canonical_name, COALESCE(status,'') FROM persons"):
        canon[pid] = name
        if status == "confirmed":
            confirmed.add(pid)
        owner_of.setdefault(fold_name(name), set()).add(pid)
        owner_of_man.setdefault(_person_key(name), set()).add(pid)
    xrefs = _xref_pairs(conn)
    own: dict[int, set] = {p: {n} for p, n in canon.items()}
    foreign: dict[int, list] = {}
    try:
        rows = conn.execute("SELECT person_id, variant_name FROM person_variants")
    except sqlite3.OperationalError:
        return {"names": 0, "links": 0, "records": 0}
    for pid, variant in rows.fetchall():
        if pid not in canon:
            continue
        if _is_the_same_name(canon[pid], variant, xrefs):
            own.setdefault(pid, set()).add(variant)
        else:
            foreign.setdefault(pid, []).append(variant)
    dropped_links = dropped_names = 0
    touched: set[int] = set()
    for pid, variants in sorted(foreign.items()):
        if pid in confirmed:
            continue
        # every (owner, spelling) pair, not one per owner: two spellings of
        # the same man on one envelope must both go, or the pass is not done
        owners: list[tuple] = []
        for v in variants:
            ids = {i for i in (owner_of.get(fold_name(v)) or set()) if i != pid}
            if not ids:
                ids = {i for i in (owner_of_man.get(_person_key(v)) or set())
                       if i != pid}
            if len(ids) == 1:            # an ambiguous owner decides nothing
                owners.append((next(iter(ids)), v))
        if not owners:
            continue
        oids = sorted({o for o, _v in owners})
        marks = ",".join("?" * len(oids))
        theirs = {r[0] for r in conn.execute(
            f"SELECT entry_id FROM entry_persons WHERE person_id IN ({marks})",
            oids)}
        mine = sorted(own.get(pid, set()), key=len, reverse=True)
        doomed = []
        try:
            linked = conn.execute(
                "SELECT e.id, e.entry_text FROM entry_persons ep"
                " JOIN entries e ON e.id = ep.entry_id"
                " WHERE ep.person_id = ?", (pid,)).fetchall()
        except sqlite3.OperationalError:
            linked = []              # a fixture with links but no entry text
        for eid, text in linked:
            if eid in theirs and not any(s in (text or "") for s in mine):
                doomed.append((eid, pid))
        if doomed:
            conn.executemany(
                "DELETE FROM entry_persons WHERE entry_id = ? AND person_id = ?",
                doomed)
            dropped_links += len(doomed)
            touched.add(pid)
        for oid, v in owners:
            # the spelling MOVES to the man whose name it is, keeping whichever
            # count is higher, so the corpus never loses an attestation and the
            # next re-extraction resolves the name to him
            conn.execute(
                "INSERT INTO person_variants (person_id, variant_name, frequency)"
                " SELECT ?, variant_name, frequency FROM person_variants"
                " WHERE person_id = ? AND variant_name = ?"
                " ON CONFLICT(person_id, variant_name)"
                " DO UPDATE SET frequency = MAX(frequency, excluded.frequency)",
                (oid, pid, v))
            conn.execute("DELETE FROM person_variants WHERE person_id = ?"
                         " AND variant_name = ?", (pid, v))
            dropped_names += 1
            touched.add(pid)
    if dropped_links:
        recount(conn)
    conn.commit()
    if not quiet:
        print(f"  moved {dropped_names} names back to the man whose they were,"
              f" and dropped {dropped_links} entry links already attributed to"
              f" him, across {len(touched)} records", file=sys.stderr)
    return {"names": dropped_names, "links": dropped_links,
            "records": len(touched)}


# SQLite counts every `?` in one statement against SQLITE_MAX_VARIABLE_NUMBER,
# which is 999 on older builds and 32,766 on newer ones. 500 is comfortably
# under both and the batching costs nothing measurable.
_IN_BATCH = 500


def _in_batches(items, size: int = _IN_BATCH):
    """Slice a list of ids into runs short enough for one IN (...) clause."""
    items = list(items)
    for i in range(0, len(items), size):
        yield items[i:i + size]



# The same lesson as MAX_PERSONS in etl.persons: this gate stopped being a
# backstop and started being a limit. The last run reported creating exactly
# 40000 people, which is a cap being struck, not a corpus being read, and the
# people it refuses are the ones only a relationship names: "Fina, late the
# wife of William de Twamhull" has no surname of her own anywhere, so if the
# relationship pass does not make her she does not exist. Raised to a number
# that is again absurd rather than merely large.
def extract_relationships(conn: sqlite3.Connection, max_new: int = 400000) -> dict:
    """Extract kinship/biographical relations (etl/relations.py) and store them
    with precise anchoring, events, confidence and uncertainty. Creates a person
    for an inferred wife (forename-only) when her husband's family is known, and
    for a stated relative when the clause is biographically significant."""
    conn.execute("DELETE FROM person_relationships")
    # Purge persons auto-created by a previous pass (idempotent re-runs; also
    # clears stale/buggy inferences, incl. legacy ones from before auto_created)
    # — but never anything the user confirmed.
    stale = [r[0] for r in conn.execute(
        "SELECT id FROM persons WHERE status!='confirmed' AND (auto_created=1"
        " OR name_inferred=1 OR notes LIKE '%clause%'"
        " OR canonical_name LIKE '% (family)')")]
    # In batches, because SQLite counts every `?` against one statement's
    # variable limit and this list is now long enough to pass it. Raising
    # MAX_PERSONS from 150,000 to a million is what exposed it: the pass had
    # never had this many auto-created people to purge, so a single
    # "IN (?, ?, ...)" had always fitted, and the run died here with
    # "too many SQL variables" the first time it did not.
    for lot in _in_batches(stale):
        ph = ",".join("?" for _ in lot)
        conn.execute(f"DELETE FROM entry_persons WHERE person_id IN ({ph})", lot)
        conn.execute(f"DELETE FROM person_variants WHERE person_id IN ({ph})", lot)
        conn.execute(f"DELETE FROM persons WHERE id IN ({ph})", lot)
    fam = {r["surname_key"] for r in conn.execute(
        "SELECT DISTINCT surname_key FROM persons"
        " WHERE surname_key IS NOT NULL AND surname_key <> ''")}
    idx = person_index(conn)
    rels = made = 0

    rows = conn.execute("SELECT id, entry_text FROM entries").fetchall()
    for e in rows:
        eid = e["id"]
        for r in relations_in(e["entry_text"] or ""):
            rel_name = r["related_name"]
            rel_pid = idx.get(fold_name(rel_name)) if rel_name else None
            subj_name = r["subject_name"]
            subj_pid = idx.get(fold_name(subj_name)) if subj_name else None

            # The RELATED party (the parent in "Walter, son of John de Grey",
            # the husband in a wife clause) must also exist — a child clause
            # that names the parent in full is solid evidence for both people.
            if (rel_pid is None and rel_name and not r["related_anaphoric"]
                    and not r["uncertain"] and made < max_new
                    and parse_name(rel_name)["surname"]):
                rel_pid = _make_person(
                    conn, rel_name, False,
                    "Created from a relationship clause (named as relative).",
                    idx)
                if rel_pid is not None:
                    made += 1
                    conn.execute(
                        "INSERT OR IGNORE INTO entry_persons (entry_id,"
                        " person_id, confidence, method) VALUES"
                        " (?,?,0.5,'relation')", (eid, rel_pid))
                    # the new relative's family is now "known", so a child
                    # whose surname we inferred from them connects too
                    fam.add(skeleton(parse_name(rel_name)["surname"] or ""))

            # Track the subject as a person, creating it on first sight — but
            # ALWAYS link the current entry when eligible. The old code only
            # inserted the entry_persons link inside the create branch, so an
            # inferred person who recurs in a later entry (e.g. "Emma, late the
            # wife of Walter de Somerton" appearing in two appeals) was never
            # linked to the second entry. The create cap (max_new) gates
            # creation only, not linking existing people.
            if subj_name:
                connects = (r["subject_inferred"]
                            and skeleton(parse_name(rel_name)["surname"] or "") in fam) \
                    if rel_name else False
                biographical = bool(r["event"]) and not r["uncertain"]
                link_method = link_conf = None
                if r["subject_inferred"] and connects:
                    link_method, link_conf = "inferred_wife", 0.4
                elif (not r["subject_inferred"]) and (biographical or rel_pid) \
                        and parse_name(subj_name)["surname"]:
                    # a forename-only subject we couldn't give a surname is NOT
                    # made into a person — that is exactly what produced the giant
                    # merged "John"/"Joan" buckets (every anaphoric "John his son"
                    # piled into one record). The relationship is still recorded
                    # on the named antecedent below.
                    link_method, link_conf = "relation", 0.5
                if link_method:
                    if subj_pid is None and made < max_new:
                        subj_pid = _make_person(
                            conn, subj_name, bool(r["subject_inferred"]),
                            ("Name inferred from a relationship clause; surname "
                             "taken from the spouse.") if r["subject_inferred"]
                            else "Created from a relationship clause.", idx)
                        if subj_pid is not None:
                            made += 1
                    if subj_pid is not None:
                        conn.execute(
                            "INSERT OR IGNORE INTO entry_persons (entry_id,"
                            " person_id, confidence, method) VALUES (?,?,?,?)",
                            (eid, subj_pid, link_conf, link_method))

            # alt identity (married surname when she is stated under her own)
            if subj_pid and r.get("alt_name"):
                conn.execute(
                    "INSERT OR IGNORE INTO person_variants (person_id,"
                    " variant_name, frequency) VALUES (?,?,1)",
                    (subj_pid, r["alt_name"]))

            conf = _ROLE_CONF.get(r["role"], 0.5) * (0.5 if r["uncertain"] else 1.0)
            anchor = subj_pid if subj_pid else rel_pid
            if anchor is None:
                continue
            if anchor == subj_pid:
                conn.execute(
                    "INSERT INTO person_relationships (person_id, role,"
                    " related_name, related_person_id, entry_id, event_type,"
                    " confidence, uncertain, inferred) VALUES (?,?,?,?,?,?,?,?,?)",
                    (subj_pid, r["role"], rel_name, rel_pid, eid, r["event"],
                     round(conf, 2), int(r["uncertain"]),
                     int(r["subject_inferred"])))
                if rel_pid is not None:
                    # reciprocal row so the RELATIVE's profile shows it too
                    # ("mother of Andrew" on Joan de Sakeville's page, not the
                    # guessed "father" a static _RECIP lookup used to write)
                    conn.execute(
                        "INSERT INTO person_relationships (person_id, role,"
                        " related_name, related_person_id, entry_id, event_type,"
                        " confidence, uncertain, inferred)"
                        " VALUES (?,?,?,?,?,?,?,?,?)",
                        (rel_pid, _reciprocal_role(r["role"], rel_name),
                         subj_name, subj_pid, eid, r["event"],
                         round(conf, 2), int(r["uncertain"]), 0))
                    rels += 1
            else:
                conn.execute(
                    "INSERT INTO person_relationships (person_id, role,"
                    " related_name, related_person_id, entry_id, event_type,"
                    " confidence, uncertain, inferred) VALUES (?,?,?,?,?,?,?,?,?)",
                    (rel_pid, _reciprocal_role(r["role"], rel_name),
                     subj_name or "(unnamed)", subj_pid, eid, r["event"],
                     round(conf, 2), int(r["uncertain"]), 0))
            rels += 1

        # transactional roles (low confidence): only for people we already track
        for rr in roles_in(e["entry_text"] or ""):
            pid2 = idx.get(fold_name(rr["name"]))
            if pid2 is None:
                continue
            master = idx.get(fold_name(rr["related_name"])) if rr["related_name"] else None
            conn.execute(
                "INSERT INTO person_relationships (person_id, role, related_name,"
                " related_person_id, entry_id, event_type, confidence, uncertain,"
                " inferred) VALUES (?,?,?,?,?,NULL,?,1,0)",
                (pid2, rr["role"], rr.get("related_name"), master, eid, 0.35))
            rels += 1
    conn.commit()
    return {"relationships": rels, "inferred_persons": made}


def generations_apart(a, b) -> bool:
    """Do these two records sit a working lifetime apart?

    The one test, so every pass that folds two people together refuses in the
    same place: a same-named father and son are two men, and no amount of
    spelling evidence makes them one. Below three entries a date range is not
    a life, so it decides nothing."""
    if (a["entry_count"] or 0) < 3 or (b["entry_count"] or 0) < 3:
        return False
    if not (a["date_max"] and b["date_min"] and a["date_min"] and b["date_max"]):
        return False
    lo, hi = sorted([a, b], key=lambda r: r["date_min"])
    try:
        gap = int(hi["date_min"][:4]) - int(lo["date_max"][:4])
    except ValueError:
        return False
    return gap > 40


def merge_fragments(conn: sqlite3.Connection, ratio: float = 0.85,
                    quiet: bool = False) -> int:
    """Auto-merge near-duplicate candidate persons — the anti-fragment pass.

    Two candidates merge when they share a forename-EQUIVALENCE key and family
    key AND their normalized surnames are near-identical (Warrewyk/Warewik,
    Sakevilla/Sackville). Grouping on `forename_key` (not the raw forename) folds
    Latin/vernacular forename variants over an identical surname — Humfrido/
    Humphrey de Bohun, Reynold/Reginald de Grey, Nicholaum/Nicholas de Molis.

    Guards: never touches user-confirmed records; never merges two people whose
    date ranges are generations apart (father/son left split); and — critically —
    never merges across a sex boundary. `forename_key` collapses a Latin feminine
    -a/-ia ending onto the masculine key (Thomasia->thomas, Nicholaa->nicholas,
    Philippa->philip), so without a sex gate the grouping would silently fold a
    woman into a same-surnamed man. `_looks_female` re-separates them. We do NOT
    relax the surname-similarity bar below `ratio` here: a looser bar over-merges
    distinct families that share only a phonetic skeleton (de Valence/de Valoignes,
    Bacon/Bakeney) — those stay split (see person_overrides for curated folds)."""
    import difflib
    from .phonetic import normalize_token
    from .forenames import forename_key

    rows = conn.execute(
        "SELECT id, forename, surname, surname_key, entry_count,"
        " date_min, date_max FROM persons WHERE status='candidate'"
        " AND forename IS NOT NULL AND surname IS NOT NULL"
        " AND surname_key IS NOT NULL AND surname_key <> ''").fetchall()
    groups: dict[tuple, list] = {}
    for r in rows:
        groups.setdefault((forename_key(r["forename"]), r["surname_key"]), []
                          ).append(r)

    merged = 0
    for members in groups.values():
        if len(members) < 2:
            continue
        members = sorted(members, key=lambda r: -(r["entry_count"] or 0))
        kept = [members[0]]
        for cand in members[1:]:
            target = None
            for k in kept:
                a = normalize_token(k["surname"])
                b = normalize_token(cand["surname"])
                close = a == b or difflib.SequenceMatcher(None, a, b).ratio() >= ratio
                same_sex = _looks_female(k["forename"]) == _looks_female(cand["forename"])
                if close and same_sex and not generations_apart(k, cand):
                    target = k
                    break
            if target is not None:
                _merge_person(conn, cand["id"], target["id"])
                merged += 1
            else:
                kept.append(cand)
    conn.commit()
    if not quiet and merged:
        print(f"fragments: auto-merged {merged} near-duplicate candidates",
              file=sys.stderr)
    return merged


def spot_check_path(conn: sqlite3.Connection) -> str | None:
    """Beside the database this connection is reading, or nowhere.

    A fixed relative path meant every pytest run rewrote the repository's
    curated audit file with a sample of the five-entry test fixture, so the
    file in git was whatever the last test run happened to produce. A
    connection with no file behind it (a test's in-memory database) writes
    nothing at all."""
    for _seq, name, filename in conn.execute("PRAGMA database_list"):
        if name == "main" and filename:
            return os.path.join(os.path.dirname(os.path.abspath(filename)),
                                "person_spot_check.md")
    return None


def write_spot_check(conn: sqlite3.Connection, path: str | None = None,
                     n: int = 40) -> None:
    """Deterministic sample of extracted people (skewed to singletons — the
    risky class) with their source snippet, for a 10-minute human precision
    audit after every big run."""
    path = path or spot_check_path(conn)
    if not path:
        return
    rows = conn.execute(
        "SELECT id, slug, canonical_name, entry_count FROM persons"
        " WHERE status='candidate' ORDER BY id").fetchall()
    if not rows:
        return
    singles = [r for r in rows if (r["entry_count"] or 0) <= 1]
    multi = [r for r in rows if (r["entry_count"] or 0) > 1]
    take = []
    for pool, want in ((singles, (n * 3) // 4), (multi, n - (n * 3) // 4)):
        step = max(1, len(pool) // max(1, want))
        take.extend(pool[::step][:want])
    lines = ["# Person extraction spot check",
             "", f"{len(take)} sampled profiles (¾ single-mention). For each:"
             " is this a real person, correctly named? Junk goes in"
             ' `person_overrides.json` under `"_blocklist"`.', ""]
    for r in take:
        ent = conn.execute(
            "SELECT e.slug, substr(e.entry_text, 1, 200) AS snip FROM entries e"
            " JOIN entry_persons ep ON ep.entry_id = e.id"
            " WHERE ep.person_id = ? LIMIT 1", (r["id"],)).fetchone()
        snip = (ent["snip"].replace("\n", " ") if ent else "(no linked entry)")
        lines.append(f"- [ ] **{r['canonical_name']}** (/person/{r['slug']},"
                     f" {r['entry_count']} entries) — “{snip}…”")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def tag_titles(conn: sqlite3.Connection) -> int:
    """Attach office/title tags to existing persons from title phrases.

    Stored the way a heading is written, first word capitalised (etl.indexnames
    .heading_case): "Earl of Gloucester". The page used to capitalise on the
    way out, so anything that did not go through that one filter -- a search
    result, an export, a meta description -- printed the lower-case form."""
    from .indexnames import heading_case
    from .relations import titles_in
    from .locations import normalize_location
    idx = person_index(conn)
    # Re-tagging is authoritative: clear first so a title that the extractor no
    # longer produces (e.g. a corrected "king of France's" mis-tag) doesn't
    # linger on a person who gets no replacement title this run.
    conn.execute("UPDATE persons SET titles = NULL, is_religious = 0"
                 " WHERE titles IS NOT NULL OR is_religious <> 0")
    by_person: dict[int, set] = {}
    religious: set[int] = set()
    for e in conn.execute("SELECT id, entry_text FROM entries"):
        for t in titles_in(e["entry_text"] or ""):
            if not t["name"]:
                continue
            pid = idx.get(fold_name(t["name"]))
            if pid is None:
                continue
            # normalise the place inside the title through the same place map, so
            # "lord of Glammorgan/Glaumorgan" all collapse to "lord of Glamorgan"
            of = normalize_location(t["of"]) if t["of"] else None
            label = heading_case(t["title"] + (f" of {of}" if of else ""))
            by_person.setdefault(pid, set()).add(label)
            if t["religious"]:
                religious.add(pid)
    for pid, labels in by_person.items():
        conn.execute("UPDATE persons SET titles=?, is_religious=? WHERE id=?",
                     ("; ".join(sorted(labels)[:6]), int(pid in religious), pid))
    conn.commit()
    return len(by_person)


def apply_overrides(conn: sqlite3.Connection, path: str) -> dict:
    """Apply curated person overrides (descriptions, IDs, merges, splits).

    Schema of data/person_overrides.json:
      { "<slug>": {
          "odnb": "1180" | "https://…",      # ODNB article id or URL
          "wikidata": "Q123456" | "https://…",
          "description": "…", "status": "confirmed",
          "merge_into": "<other-slug>",      # fold this person into another identity
          "split": {                          # disaggregate a conflated name…
              "into_name": "Matilda Smith (the elder)",
              "from": null, "to": "1240"      # move entries in [from,to] to a new person
          }
        },
        "_families": [ ["sklul", "sakvl"] ]   # declare these surname-keys one family
      }
    """
    if not os.path.exists(path):
        return {"applied": 0, "merged": 0, "split": 0, "families": 0}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    applied = merged = split = fams = 0
    idx = person_index(conn)
    for slug, ov in data.items():
        if slug.startswith("_"):
            continue
        row = conn.execute("SELECT id FROM persons WHERE slug=?", (slug,)).fetchone()
        if not row:
            continue
        pid = row["id"]
        if ov.get("description"):
            conn.execute("UPDATE persons SET description=?, description_source=?"
                         " WHERE id=?",
                         (ov["description"], ov.get("description_source", "curated"),
                          pid))
        if ov.get("odnb"):
            url = ov["odnb"] if ov["odnb"].startswith("http") \
                else f"https://www.oxforddnb.com/view/10.1093/ref:odnb/{ov['odnb']}"
            conn.execute("UPDATE persons SET odnb_url=? WHERE id=?", (url, pid))
        if ov.get("wikidata"):
            wd = ov["wikidata"]
            url = wd if wd.startswith("http") else f"https://www.wikidata.org/wiki/{wd}"
            conn.execute("UPDATE persons SET wikidata_url=? WHERE id=?", (url, pid))
        if ov.get("status") in ("confirmed", "candidate"):
            conn.execute("UPDATE persons SET status=? WHERE id=?",
                         (ov["status"], pid))
        applied += 1
        tgt = ov.get("merge_into")
        if tgt:
            trow = conn.execute("SELECT id FROM persons WHERE slug=?",
                                (tgt,)).fetchone()
            if trow and trow["id"] != pid:
                _merge_person(conn, pid, trow["id"])
                merged += 1
                continue  # this person no longer exists
        sp = ov.get("split")
        if sp and sp.get("into_name"):
            if _split_person(conn, pid, sp, idx):
                split += 1
    # family unification: force a set of surname-keys to share the first one
    for group in data.get("_families", []):
        if len(group) >= 2:
            ph = ",".join("?" for _ in group[1:])
            conn.execute(f"UPDATE persons SET surname_key=? WHERE surname_key IN ({ph})",
                         [group[0]] + list(group[1:]))
            fams += 1
    # blocklist: names/slugs confirmed as junk (misparses) — deleted on every
    # pass, so they stay dead across rebuilds. The curation loop for whatever
    # slips through the extraction guards.
    blocked = 0
    for name in data.get("_blocklist", []):
        rows = conn.execute(
            "SELECT id FROM persons WHERE slug = ? OR _fold_eq(canonical_name, ?)"
            if False else
            "SELECT id FROM persons WHERE slug = ? OR LOWER(canonical_name) = LOWER(?)",
            (name, name)).fetchall()
        for r in rows:
            conn.execute("DELETE FROM entry_persons WHERE person_id=?", (r["id"],))
            conn.execute("DELETE FROM person_variants WHERE person_id=?", (r["id"],))
            conn.execute("DELETE FROM person_relationships WHERE person_id=?"
                         " OR related_person_id=?", (r["id"], r["id"]))
            conn.execute("DELETE FROM persons WHERE id=?", (r["id"],))
            blocked += 1
    conn.commit()
    return {"applied": applied, "merged": merged, "split": split,
            "families": fams, "blocked": blocked}


def _split_person(conn, pid: int, sp: dict, idx: dict) -> bool:
    """Move this person's entries dated within [from,to] onto a new identity —
    the way to disaggregate a same-named father/son the corpus conflated."""
    new_id = _make_person(conn, sp["into_name"], False,
                          "Manually split from a conflated record.", idx)
    if new_id is None:
        return False
    conn.execute("UPDATE persons SET status='confirmed', auto_created=0"
                 " WHERE id=?", (new_id,))   # keep it across re-runs
    lo, hi = sp.get("from"), sp.get("to")
    moved = conn.execute(
        "UPDATE entry_persons SET person_id=? WHERE person_id=? AND entry_id IN ("
        " SELECT id FROM entries WHERE entry_date IS NOT NULL"
        "   AND (? IS NULL OR entry_date >= ?) AND (? IS NULL OR entry_date <= ?))",
        (new_id, pid, lo, lo, hi, hi)).rowcount
    return moved > 0


def merge_fold_duplicates(conn: sqlite3.Connection, quiet: bool = False) -> int:
    """The GENERAL duplicate rule for persons — no lists, no review: rows
    whose canonical names share one fold (case, spacing, punctuation and
    accents stripped) are the same written name, which for persons means the
    same conflation envelope twice ('William de  Say' / 'William de Say').
    The envelope IS the name, so fold-identical rows merge unconditionally;
    a user-confirmed row always survives as the target. Distinct same-named
    PEOPLE are the opposite problem, handled by person_splits — never here."""
    from etl.textnorm import fold_name
    groups: dict[str, list] = {}
    for r in conn.execute("SELECT id, canonical_name, status, entry_count"
                          " FROM persons").fetchall():
        f = fold_name(r["canonical_name"])
        if f:
            groups.setdefault(f, []).append(r)
    merged = 0
    for rows in groups.values():
        if len(rows) < 2:
            continue
        rows.sort(key=lambda r: (r["status"] == "confirmed",
                                 r["entry_count"] or 0), reverse=True)
        keep = rows[0]
        for r in rows[1:]:
            _merge_person(conn, r["id"], keep["id"])
            merged += 1
    if merged:
        recount(conn)
    conn.commit()
    if not quiet and merged:
        print(f"people: fold-duplicates merged {merged} rows", file=sys.stderr)
    return merged


def merge_from_index_variants(conn: sqlite3.Connection,
                              quiet: bool = False) -> int:
    """Fold person rows the EDITORS' spellings prove are one envelope.

    Robert de Burghers / Burghersch / Burghersh sat as four person rows: each
    spelling hashed to a different surname_key, so the fragment merger — which
    only compares within a key group — never even looked at them. But the
    printed index lists those spellings as variants of ONE headword, and the
    fold-matched person row carries them (person_variants, source =
    'printed-index'). Any OTHER person row whose full name folds onto such an
    attested variant is the same envelope under a stray spelling: envelopes
    are name-keyed by design, so same-attested-name rows are definitionally
    one. Gates: the variant fold resolves to exactly one owner; the owner is
    distinct from the row; a user-confirmed row is never folded away; and the
    two SURNAMES have to be a man's and not a manor's: the editors print
    "Marshall, Charleton, co. Dorset" for Charlton Marshall, and reading that
    as one man's two spellings folded the whole Charleton family into Thomas
    Marshall (see place_names_read_as_people)."""
    from etl.textnorm import fold_name
    admitted, refused_pairs = index_surname_pairs(conn)
    manor = {(_sound(c), _sound(v)) for c, v, _ in refused_pairs}
    manor.discard(("", ""))

    refused_places = surnamepairs.load()

    def one_name(sur_a: str, sur_b: str) -> bool:
        """Is B's surname the same name as A's, or a place that wears it?"""
        fa, fb = fold_name(sur_a or ""), fold_name(sur_b or "")
        if not fa or not fb or fa == fb:
            return True                 # nothing to compare, or the same word
        sa, sb = _sound(sur_a), _sound(sur_b)
        if (sa, sb) in manor or (sb, sa) in manor:
            return False
        # The editors' PLACE index outranks every test below it. Most of these
        # surnames are villages, and where the indexes seat two of them apart
        # under different counties, volume after volume, they are two villages
        # and the men named from them are two families. This is what stops
        # "Thomas Marshall" pooling 379 entries that spell the surname
        # Charleton: `_same_name_spelt_differently` is a difflib ratio at 0.62,
        # and on these names the ratio runs the wrong way (Melton/Milton score
        # 0.833 and are two families; Butiller/Boteler score 0.667 and are one).
        if surnamepairs.are_two_names(sur_a, sur_b, refused_places):
            return False
        return (fa in admitted.get(fb, ()) or fb in admitted.get(fa, ())
                or _same_name_spelt_differently(sur_a, sur_b))

    # attested spelling fold -> owning person (unique only)
    owners: dict[str, set] = {}
    try:
        rows = conn.execute(
            "SELECT person_id, variant_name FROM person_variants"
            " WHERE source='printed-index'").fetchall()
    except sqlite3.OperationalError:
        rows = []                 # pre-index schema (fixtures): nothing attested
    canon_fold = {r[0]: fold_name(r[1]) for r in conn.execute(
        "SELECT id, canonical_name FROM persons")}
    for pid, vname in rows:
        f = fold_name(vname)
        # a row "owning" its OWN canonical spelling as a variant is
        # self-attestation, not a competing claim — without this, the row a
        # stray spelling names blocks its own fold into the attested envelope
        if f and canon_fold.get(pid) != f:
            owners.setdefault(f, set()).add(pid)
    # No attached spellings only silences the pass BELOW: the surname pairs the
    # second pass reads are printed in the index whether or not anything has
    # been attached to a person yet, and returning here skipped them entirely.
    unique = {f: next(iter(s)) for f, s in owners.items() if len(s) == 1}
    if not unique and not quiet:
        print("people: no printed-index spellings attached to merge by",
              file=sys.stderr)
    by_id = {r["id"]: r for r in conn.execute(
        "SELECT id, canonical_name, status, entry_count FROM persons")}
    merged = refused_here = 0
    for r in list(by_id.values()):
        target = unique.get(fold_name(r["canonical_name"]))
        if target is None or target == r["id"] or target not in by_id:
            continue
        t = by_id[target]
        if r["status"] == "confirmed" and t["status"] != "confirmed":
            continue                      # never fold confirmed into candidate
        if not one_name(parse_name(t["canonical_name"])["surname"],
                        parse_name(r["canonical_name"])["surname"]):
            refused_here += 1             # another family's name, not a spelling
            continue
        _merge_person(conn, r["id"], target)
        del by_id[r["id"]]
        merged += 1
    # Second pass — break the attach/merge deadlock: while duplicate rows
    # exist, enrichment refuses to attach the shared spelling (ambiguous
    # fold), and the pass above needs the attachment. So read the editors'
    # SURNAME pairs directly: same forename + an attested surname pair
    # ("Burghersh" listing "Burghers") is one envelope. The richer or
    # confirmed row survives.
    # ...and read them through the same gate: a pairing one volume prints,
    # between two words that are not one name, is the scan and not the editors.
    pair_canon = admitted
    if pair_canon:
        by_fs: dict[tuple, list] = {}
        for r in conn.execute("SELECT id, forename, surname, status,"
                              " entry_count FROM persons"
                              " WHERE forename IS NOT NULL AND surname IS NOT NULL"):
            by_fs.setdefault((fold_name(r["forename"]), fold_name(r["surname"])),
                             []).append(r)
        for (ff, fs), rows_b in list(by_fs.items()):
            canon_surs = pair_canon.get(fs)
            if not canon_surs:
                continue
            targets = [a for cs in canon_surs for a in by_fs.get((ff, cs), [])]
            if len(targets) != 1 or len(rows_b) != 1:
                continue                     # ambiguity: leave for a curator
            a, b = targets[0], rows_b[0]
            if a["id"] == b["id"]:
                continue
            if b["status"] == "confirmed" and a["status"] != "confirmed":
                a, b = b, a
            _merge_person(conn, b["id"], a["id"])
            merged += 1
    if merged:
        recount(conn)
    conn.commit()
    if not quiet:
        print(f"people: index-variant spellings folded {merged} person rows"
              + (f", and left {refused_here} alone whose name the index only"
                 f" pairs with another family's" if refused_here else ""),
              file=sys.stderr)
    return merged


def drop_place_names_from_people(conn: sqlite3.Connection,
                                 quiet: bool = False) -> int:
    """Take a manor's name off the man whose name the manor carries.

    "Marshall, Charleton, co. Dorset" is Charlton Marshall and "Marshal,
    Storministre" is Sturminster Marshall, and both were attached to Thomas
    Marshall as spellings of his name, which is why his page listed Charleton,
    Churleton and Storministre among his families. The editors' own typing of
    the line decides it (place_names_read_as_people); a spelling they ever
    print on a person's line is left alone.

    Only index-derived rows are touched, and the index ingest rewrites those
    from the scans on every run, so nothing is lost."""
    # keyed on the SOUND of each side, not the spelling: the pair is printed
    # under the editors' headword ("Marshal, Storministre") and the record is
    # under the roll's spelling ("Marshall"), and those must meet
    manor = {(_sound(c), _sound(v)) for c, v in place_names_read_as_people(conn)}
    manor.discard(("", ""))
    if not manor:
        return 0
    settled = _index_pair_decisions()
    try:
        rows = conn.execute(
            "SELECT v.person_id, v.variant_name, p.surname FROM person_variants v"
            " JOIN persons p ON p.id = v.person_id"
            " WHERE v.source = 'printed-index' AND p.surname IS NOT NULL"
            " AND p.surname <> ''").fetchall()
    except sqlite3.OperationalError:
        return 0                          # a fixture without the source column
    doomed = []
    for pid, vname, surname in rows:
        other = parse_name(vname)["surname"] or ""
        fa, fb = _sound(surname), _sound(other)
        if not fb or not fa or fa == fb:
            continue
        if (fa, fb) not in manor and (fb, fa) not in manor:
            continue
        if (settled.get((surname.lower(), other.lower()))
                or settled.get((other.lower(), surname.lower()))) == "confirmed":
            continue                      # a curator says it is his name
        doomed.append((pid, vname))
    conn.executemany("DELETE FROM person_variants WHERE person_id = ?"
                     " AND variant_name = ? AND source = 'printed-index'", doomed)
    conn.commit()
    if not quiet:
        print(f"  {len(doomed)} index spellings taken off the people whose name"
              f" a manor carries", file=sys.stderr)
    return len(doomed)


def propose_index_name_pairs(conn: sqlite3.Connection,
                             csv_path: str = INDEX_PAIRS_CSV,
                             quiet: bool = False) -> int:
    """Put every refused pairing in front of a curator, with its evidence.

    A place name and a surname are the same word here (Charlton Marshall is
    named for the Marshals), so some of these pairs will be a man's name after
    all. Nothing is lost: a row marked status=confirmed is acted on at the
    next run, and status=rejected takes a pair back out."""
    from etl.io import upsert_decision_csv
    _admitted, refused = index_surname_pairs(conn, decisions=None)
    if not refused:
        return 0
    rows = [{"canonical": c, "variant": v, "volumes": len(vols),
             "printed_in": "; ".join(vols[:3]),
             "status": "proposed", "decided_by": "",
             "note": "the editors only ever print this spelling on a line they"
                     " file as a place, so it is a manor and not a man"}
            for c, v, vols in refused]
    added = upsert_decision_csv(
        csv_path,
        ["canonical", "variant", "volumes", "printed_in", "status",
         "decided_by", "note"],
        rows, key=("canonical", "variant"))
    if not quiet:
        print(f"  {added} refused index pairings proposed in {csv_path}",
              file=sys.stderr)
    return added


# Columns that reference a person row, in ANY table. Discovered dynamically at
# merge time so a new table can never be forgotten (office_holders was, once —
# 13k orphaned links and wrong holder counts on every title page).
def purge_numeral_persons(conn: sqlite3.Connection, quiet: bool = False) -> int:
    """Delete phantom persons whose 'surname' is a mangled roman numeral —
    "Edward ITI" is Edward III cited in the entry text, not a man. Their
    entry links go with them and recount() trues the counts back up. Valid
    numerals survive: new I–X are stopped by SURNAME_STOP, and a longer valid
    one is a real name ("John XXII" is the pope). Idempotent."""
    from .persons import numeral_garble
    bad = [r[0] for r in conn.execute(
        "SELECT id, surname FROM persons WHERE surname IS NOT NULL")
        if numeral_garble(r[1])]
    ids = [(b,) for b in bad]
    for t, c in _person_refs(conn):
        conn.executemany(f"DELETE FROM {t} WHERE {c} = ?", ids)
    conn.executemany("DELETE FROM persons WHERE id = ?", ids)
    recount(conn)
    if not quiet:
        print(f"purge_numeral_persons: {len(bad)} numeral phantoms removed",
              file=sys.stderr)
    return len(bad)


def _index_surname(head: str, forenames) -> str | None:
    """The surname a person headword files under, or None for the junk the
    index OCR leaves behind (district heads, bare forenames, glyph noise)."""
    h = (head or "").split(",")[0].strip().rstrip(" (.'")
    if (len(h) < 3 or " " in h or not h.replace("-", "").isalpha()
            or h.lower() in forenames):
        return None
    return h


def build_family_labels(conn: sqlite3.Connection, quiet: bool = False) -> int:
    """The editors' own name for each family, computed once per corpus.

    A family is presented under the surname the printed General Indexes most
    often file it under — the user's rule, and the project's standing one: the
    indexes are the authority. Votes are person headwords, with "See"
    cross-reference counts folded into their targets ("Sandewych. See
    Sandwyco." is a vote for the target). A cross-reference counts only when
    both ends fall in the same family: the editors also refer readers across
    to places and to other families ("Sandwich. See Downs."), and folding
    those in would hand a family a stranger's name.

    Counting filed records is not the whole of what the editors said, though,
    and on its own it says the wrong thing. A headword line that reads
    "Middleton, Middelton, Midelton" is the editors choosing between the
    spellings, and the ones after the first are the name written the old way;
    counting each filed record equally hands the family to Middelton (241
    records against 72), which is the spelling the editors were correcting.
    So a spelling the indexes file under another headword of the same family
    gives its votes to that headword (etl.indexnames, and the two-volume bar
    that goes with it).

    Measured on the Sandwich family this flips the display from the corpus's
    dominant "Sandwyco" (2,145 entries) to the indexes' "Sandwico"; where the
    indexes are silent the corpus-frequency label stays in charge."""
    from etl.forenames import ALL_FORENAMES_LC
    from etl.phonetic import skeleton
    conn.execute("CREATE TABLE IF NOT EXISTS family_labels ("
                 " surname_key TEXT PRIMARY KEY, label TEXT NOT NULL,"
                 " votes INTEGER NOT NULL, source TEXT NOT NULL)")
    conn.execute("DELETE FROM family_labels")
    votes: dict[str, dict[str, int]] = {}      # key -> {surname: votes}
    try:
        for head, n in conn.execute(
                "SELECT headword, COUNT(*) FROM printed_index"
                " WHERE entry_type = 'person' GROUP BY headword"):
            h = _index_surname(head, ALL_FORENAMES_LC)
            if h:
                k = skeleton(h)
                votes.setdefault(k, {})[h] = votes.get(k, {}).get(h, 0) + n
        for src, dst, n in conn.execute(
                "SELECT source_name, target_name, n_seen FROM name_xrefs"):
            s = _index_surname(src, ALL_FORENAMES_LC)
            d = _index_surname(dst, ALL_FORENAMES_LC)
            if s and d and skeleton(s) == (k := skeleton(d)):
                votes.setdefault(k, {})[d] = votes.get(k, {}).get(d, 0) + (n or 1)
    except sqlite3.OperationalError:
        pass                        # corpus without the index tables
    # The editors' own choice between two spellings, which OVERRIDES the count
    # rather than being added to it. Counting is only how a family is named
    # where the editors never printed the two spellings together; where they
    # did, they have already answered, and the answer is the headword. Adding
    # the choice to the count instead pushes families the other way (Berwick
    # became Berewik, because consolidating votes onto a headword the editors
    # do not pair with it just sharpened the count). Gated on the same family,
    # for the reason the cross-references above are.
    from etl.indexnames import standard_spellings
    settled = standard_spellings(conn, "person")
    rows = []
    for key, spellings in votes.items():
        if not spellings:
            continue
        best = max(spellings, key=lambda h: (spellings[h], h))
        hit = settled.get(fold_name(best))
        if hit and hit[1] != best and skeleton(hit[1]) == key:
            best = hit[1]
        rows.append((key, best, max(spellings.values())))
    conn.executemany(
        "INSERT INTO family_labels (surname_key, label, votes, source)"
        " VALUES (?, ?, ?, 'printed-index')", rows)
    if not quiet:
        print(f"family_labels: {len(votes)} families named by their indexes",
              file=sys.stderr)
    return len(votes)


def preferred_family_label(conn, members, keys) -> str:
    """How a family (or a combined view of several) is presented: the printed
    indexes' choice where they speak — the strongest-voted label across the
    keys — and the corpus's most common spelling where they are silent."""
    try:
        ph = ",".join("?" for _ in keys)
        row = conn.execute(
            f"SELECT label FROM family_labels WHERE surname_key IN ({ph})"
            " ORDER BY votes DESC, label LIMIT 1", list(keys)).fetchone()
        if row:
            return row[0]
    except sqlite3.OperationalError:
        pass                        # corpus built before family_labels
    return family_label(members)


def family_label(members) -> str:
    """Most common, readable surname spelling for a family — weighted by
    entries, preferring forms without a trailing abbreviation apostrophe
    ("Nevill'") and stripping it for display, so the label is legible."""
    tot: dict[str, int] = {}
    for m in members:
        s = (m["surname"] or "").strip()
        if s:
            tot[s] = tot.get(s, 0) + ((m["entry_count"] or 0) or 1)
    if not tot:
        return (members[0]["canonical_name"] if members else "") or ""
    best = max(tot, key=lambda s: (tot[s], not s.rstrip().endswith("'"), len(s)))
    return best.rstrip(" '.,") or best


def show_the_whole_surname(conn: sqlite3.Connection,
                           quiet: bool = False) -> int:
    """A man shown under the head of his surname, whose surname is the whole.

    `restore_compound_surnames` repairs a truncated SURNAME by finding a
    better-attested whole form. It cannot repair this, because here the
    surname is already whole and only the shown name is short:

        display_name 'Roger de Mortuo'   surname 'Mortuo Mari'   key mortmr

    Both of its tests compare the whole form against the current surname, and
    with the surname already 'Mortuo Mari' they ask whether 'mortuo mari'
    ends with or starts with ' mortuo mari', which is false both ways. That
    state is one this pass creates: it moves the surname and the family key,
    and standardize_display_names then writes display_name from the family
    label, leaving the two disagreeing.

    So this closes the loop with the invariant rather than another special
    case: a display name ends with the person's surname. Where it instead
    ends with the HEAD of a compound surname, the rest of that surname is put
    back. canonical_name and the slug never move, so no URL breaks.
    """
    n = 0
    for r in conn.execute(
            "SELECT id, display_name, surname FROM persons"
            " WHERE surname LIKE '% %' AND display_name IS NOT NULL"
            " AND display_name NOT LIKE '%' || surname").fetchall():
        shown, sur = r["display_name"], r["surname"]
        head = sur.split()[0]
        # Only where the name stops exactly at the head of its own compound.
        # "Roger de Mortuo" + "Mortuo Mari" -> "Roger de Mortuo Mari", while
        # a name ending in anything else is left alone: this puts back the
        # tail the OCR dropped, it does not rename anybody.
        if not shown.endswith(" " + head):
            continue
        want = shown[: len(shown) - len(head)] + sur
        conn.execute("UPDATE persons SET display_name = ? WHERE id = ?",
                     (want, r["id"]))
        n += 1
    conn.commit()
    if not quiet:
        print(f"  {n} names shown under the whole of a compound surname"
              f" instead of its head", file=sys.stderr)
    return n


@functools.lru_cache(maxsize=1)
def _compound_heads() -> frozenset:
    """Lower-case Latin heads that begin a compound surname.

    Measured, not listed. `etl.latinheads` counts how often each head is
    written with a following noun ("de Mortuo Mari") against how often it
    stands alone ("de Mortuo"), and calls a head compound when the corpus is
    lopsided: Mortuo 6,055 of 6,204, Sancto 98.7%, Burgo 0.7% (Burgo really is
    a surname, and is correctly left out). More volumes make it better on
    their own, which a typed list cannot do.

    Falls back to the ten in etl.persons where the derivation has not been
    run, so a fresh checkout still restores the common names."""
    from . import latinheads
    derived = {h.lower() for h in latinheads.load()}
    return frozenset(derived | {h.lower() for h in LATIN_SURNAME_HEADS})


def restore_compound_surnames(conn: sqlite3.Connection,
                              quiet: bool = False) -> int:
    """Show a man under the whole of his name, not the tail of it.

    "de Mortuo Mari" is Mortimer and "de Monte Acuto" is Montagu, and where an
    entry dropped the head of the compound the person record was created from
    the tail: Roger de Mortimer, the most-recorded man of his generation,
    displaying as "Roger de Mari". The whole form is already recorded as a
    variant, and where it is the better attested one it becomes the name shown.
    canonical_name, the slug and the attested spellings never move, so no
    URL breaks; the surname and its family key DO move, because a man
    shown as a Mortimer and filed as a Mortuo is in the wrong family.
    """
    n = 0
    best: dict[int, tuple] = {}
    for r in conn.execute(
            "SELECT p.id, p.canonical_name, p.display_name, p.surname,"
            " p.surname_key,"
            " v.variant_name, v.frequency FROM persons p"
            " JOIN person_variants v ON v.person_id = p.id"
            " WHERE p.surname IS NOT NULL AND p.surname != ''"
            " AND v.frequency > 1"
            " ORDER BY v.frequency DESC").fetchall():
        if r["id"] in best:
            continue                     # the best-attested whole form wins
        sur = r["surname"]
        longer = parse_name(r["variant_name"])["surname"] or ""
        # A compound can lose either end, so look for this surname at either
        # end of a better-attested whole form. Roger de Mortuo Mari lost the
        # TAIL and was filed under "Mortuo", which is not a name: the Latin is
        # "of the Dead Sea", and "of the dead" alone says nothing. He is the
        # most-recorded man of his generation, 2,386 entries, and the whole
        # form stands 3,506 times against 102 for the head and 64 for the tail.
        low, surlow = longer.lower(), sur.lower()
        if low.endswith(" " + surlow):            # "Mari" -> "Mortuo Mari"
            other = longer[: len(longer) - len(sur) - 1].strip().lower()
        elif low.startswith(surlow + " "):        # "Mortuo" -> "Mortuo Mari"
            other = surlow
        else:
            continue
        # The known Latin head is what makes this a compound rather than two
        # different names, so "Sutton" never becomes "Bereford" either way.
        #
        # Matched in lower case against a vocabulary the corpus supplies.
        # `other` is lowercased a few lines up and LATIN_SURNAME_HEADS is
        # Titlecased, so the old test asked whether "mortuo" was in
        # {"Mortuo", ...}: always false, and this whole pass had been a no-op
        # since the day it was written. It reported restoring names because
        # the two ends of a compound are checked separately and the other
        # branch reaches this line with a different value.
        if other.lower() not in _compound_heads():
            continue
        want = r["canonical_name"]
        if want.endswith(sur):
            want = want[: len(want) - len(sur)] + longer
        best[r["id"]] = (want,)
        if want != (r["display_name"] or r["canonical_name"]) \
                or (r["surname"] or "") != longer:
            # The surname and its family key move with the display name. While
            # this wrote display_name alone, Roger read "Roger de Mortuo Mari"
            # and was still filed under surname "Mortuo", so his family chip
            # said Mortuo and family `mort` sat apart from `mortmr` Mortimer.
            # Half a Latin compound is not a family: `etl.latinheads` measures
            # that "Mortuo" is compounded in 6,055 of its 6,204 attestations.
            conn.execute(
                "UPDATE persons SET display_name = ?, surname = ?,"
                " surname_key = ? WHERE id = ?",
                (want, longer, skeleton(longer), r["id"]))
            n += 1
    conn.commit()
    if not quiet:
        print(f"  restored {n} compound surnames to their whole form",
              file=sys.stderr)
    return n


def _same_spelling_of(surname: str, standard: str) -> bool:
    """Is `standard` a spelling of `surname`, or a different name entirely?

    A family key is a sound, and a sound gathers more than one family:
    Burton, Barton, Bourton and Bradeston share one. Grouping them is a
    defensible guess; renaming a man on the strength of it is not, and
    Bartholomew de Burgherssh was being displayed as Bartholomew de Barton.
    A member is only renamed to a label that is recognisably his own name."""
    a, b = (surname or "").lower(), (standard or "").lower()
    if not a or not b:
        return False
    if a == b or skeleton(a) == skeleton(b):
        return True
    if misreading_of(a, b, 2 if len(a) >= 8 else 1):
        return True
    import difflib
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.8


def shown_as(canonical: str, surname: str, standard: str) -> str:
    """The name to print for a man whose family is known by `standard`.

    One construction, so every pass that restates a surname restates it the
    same way: the tail of the enrolled name is replaced, and only when the
    label is recognisably his own name (_same_spelling_of), never when a
    family key has merely gathered two families that sound alike.

    A NUMBER IS NEVER RESPELLED. "Edward Iii" is King Edward III read from
    a regnal date ("19 Edward III."), and skeleton("iii") is skeleton("joy"),
    so the king was printed as "Edward Joy", Benedict XIII as "Benedict
    Xie" (docs/review/2026-11-09-the-king-is-no-joy.md). A name of two
    words whose second is a king's or a pope's number is printed as read,
    the number in capitals as the calendars print it. A particle before it
    ("Ric de Vii", "Matheus de Cli") is a reading of a surname, not a
    number, and keeps the rule above."""
    words = canonical.split()
    if (len(words) == 2 and surname and words[1] == surname
            and regnal_numeral(surname)):
        return f"{words[0]} {surname.upper()}"
    if not (standard and surname) or surname == standard:
        return canonical
    if not canonical.endswith(surname) or not _same_spelling_of(surname, standard):
        return canonical
    return canonical[: len(canonical) - len(surname)] + standard


def standardize_display_names(conn: sqlite3.Connection,
                              quiet: bool = False) -> int:
    """Refer to every family member by the family's standard surname: the man
    enrolled as "John de Nevill'" displays as John de Nevill when Nevill is
    the spelling his family is known by. Display only — canonical_name, slugs
    and the attested spellings in person_variants never change, so merges and
    links are untouched and re-running simply re-derives.

    The spelling that is being stood down is recorded as one of the man's
    attested spellings (source='corpus') where it is not already there. A
    standard name that quietly loses the form the rolls actually wrote is a
    name with no working behind it, and the profile is meant to read the way a
    family page does: the standard form, and every form it stands for."""
    fams: dict[str, list] = {}
    for r in conn.execute(
            "SELECT id, canonical_name, display_name, surname, entry_count,"
            " surname_key FROM persons WHERE surname_key IS NOT NULL"
            " AND surname IS NOT NULL AND surname != ''"):
        fams.setdefault(r["surname_key"], []).append(r)
    try:                       # the editors' choice of name, where they made one
        index_labels = {k: l for k, l in conn.execute(
            "SELECT surname_key, label FROM family_labels")}
    except sqlite3.OperationalError:
        index_labels = {}
    n = 0
    for key, members in fams.items():
        std = index_labels.get(key) or family_label(members)
        for m in members:
            canon, sur = m["canonical_name"], m["surname"]
            want = shown_as(canon, sur, std)
            if want != (m["display_name"] or canon):
                conn.execute("UPDATE persons SET display_name = ? WHERE id = ?",
                             (want, m["id"]))
                n += 1
            if want != canon:
                try:
                    conn.execute(
                        "INSERT INTO person_variants (person_id, variant_name,"
                        " frequency, source) VALUES (?,?,?,'corpus')"
                        " ON CONFLICT(person_id, variant_name) DO NOTHING",
                        (m["id"], canon, max(1, m["entry_count"] or 1)))
                except sqlite3.OperationalError:
                    pass          # a fixture without the variants table
    if not quiet:
        print(f"standardize_display_names: {n} members shown under their"
              f" family's standard surname", file=sys.stderr)
    return n


# A name printed once is a reading, printed twice it is a name. The standing
# test for the scanned indexes, and the same test the corpus deserves: one
# attestation of a second surname on a record is a line of type, not a man.
MIN_ATTESTED = 2


def _attested_surnames(conn) -> dict:
    """person -> {surname sound: (attestations, best spelling, that surname)},
    counted over what the ROLLS wrote (source IS NULL) and nothing else."""
    out: dict[int, dict] = {}
    try:
        rows = conn.execute(
            "SELECT person_id, variant_name, frequency FROM person_variants"
            " WHERE source IS NULL")
    except sqlite3.OperationalError:
        return out
    for pid, vname, freq in rows:
        sur = parse_name(vname)["surname"] or ""
        s = skeleton("".join(sur.split()))
        if not s:
            continue
        g = out.setdefault(pid, {}).setdefault(s, [0, 0, "", ""])
        g[0] += freq or 0
        if (freq or 0) >= g[1]:
            g[1], g[2], g[3] = freq or 0, vname, sur
    return out


def show_the_name_the_rolls_use(conn: sqlite3.Connection,
                                quiet: bool = False) -> int:
    """Show a man under the name his own entries call him by.

    A conflation envelope wears whichever name the merge happened to keep, and
    that is routinely the rarer one: "John Market" is printed on ONE attestation
    and the record holds 1,237 of "John de Weston". Nothing about the page said
    so, which is why the merge stayed invisible for as long as it did.

    The rolls decide, the editors adjudicate. A record moves to the surname its
    own attestations use most, and only when the editors back it:

      * the two names are genuinely different words, not one name spelt twice
        (the innocent explanations, etl.personsplit._one_man_after_all);
      * more than one index volume heads the man under the other name, so the
        name being moved to is one the editors themselves print;
      * the indexes do not cross-reference the two names anywhere. They print
        "Vallibus. See Vaux" and "Ebor. See York", and a man the editors say is
        one man keeps the name they file him under, however the clerks spelt
        it. This is the rule that stops the site renaming half the gentry into
        Latin.

    Display only: canonical_name, slug, surname_key and the attested spellings
    never move, so every merge, link and family key is untouched and a rerun
    simply re-derives. Runs after standardize_display_names, which settles the
    SPELLING of whichever surname this pass settles on."""
    from .personsplit import _one_man_after_all
    xrefs = _xref_pairs(conn)
    try:
        # every printed cross-reference, at any strength: for a DISPLAY choice
        # the editors linking two names even once is them saying they are one
        # name. Merging on one volume would be reading a scan; renaming on it
        # is only declining to.
        linked = set()
        for a, b in conn.execute("SELECT source_key, target_key FROM name_xrefs"):
            if a and b:
                linked.add((a, b))
                linked.add((b, a))
        heads = dict(conn.execute(
            "SELECT name_fold, COUNT(DISTINCT volume_ia_id) FROM printed_index"
            " WHERE entry_type='person' AND name_fold IS NOT NULL"
            " GROUP BY name_fold"))
    except sqlite3.OperationalError:
        return 0                     # a corpus without the printed indexes
    try:                             # the editors' chosen spelling, if built yet
        labels = dict(conn.execute("SELECT surname_key, label FROM family_labels"))
    except sqlite3.OperationalError:
        labels = {}
    attested = _attested_surnames(conn)
    n = 0
    for pid, canon, disp, sur in conn.execute(
            "SELECT id, canonical_name, COALESCE(display_name, canonical_name),"
            " surname FROM persons").fetchall():
        own = sur or (parse_name(canon)["surname"] or "")
        so = skeleton("".join(own.split()))
        groups = attested.get(pid)
        if not so or not groups:
            continue
        ours = rivals = 0
        best = None
        for key, (freq, _f, spelling, rsur) in groups.items():
            if key == so or _one_man_after_all(own, rsur, xrefs):
                ours += freq
                continue
            if freq > rivals:
                rivals, best = freq, (key, spelling, rsur)
        if best is None or rivals <= ours or rivals < MIN_ATTESTED:
            continue
        key, spelling, rsur = best
        if (skeleton(own), skeleton(rsur)) in linked:
            continue                 # the editors say the two names are one
        if heads.get(fold_name(spelling), 0) < MIN_ATTESTED:
            continue                 # no two volumes head him under that name
        want = shown_as(spelling, rsur, labels.get(key) or "")
        if want and want != disp:
            conn.execute("UPDATE persons SET display_name = ? WHERE id = ?",
                         (want, pid))
            n += 1
    conn.commit()
    if not quiet:
        print(f"show_the_name_the_rolls_use: {n} records shown under the name"
              f" their own entries use most", file=sys.stderr)
    return n


_PERSON_REF_COLS = ("person_id", "related_person_id", "subject_person_id")


def _person_refs(conn) -> list[tuple[str, str]]:
    """Every (table, column) that references persons.id, schema-discovered."""
    out = []
    for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table'"
                             " AND name != 'persons'"):
        for r in conn.execute(f"PRAGMA table_info({t})"):
            if r[1] in _PERSON_REF_COLS:
                out.append((t, r[1]))
    return out


# Keyed by the connection's id AND holding the connection itself: CPython
# reuses an id once the object it named is collected, so a cache keyed on id
# alone can hand one database's schema map to another. Keeping a reference
# makes the id stable for as long as the entry lives, and the entry is dropped
# as soon as a different connection claims that id.
_person_refs_cache: dict = {}


def _refs_for(conn) -> list:
    hit = _person_refs_cache.get(id(conn))
    if hit is not None and hit[0] is conn:
        return hit[1]
    refs = _person_refs(conn)
    _person_refs_cache[id(conn)] = (conn, refs)
    return refs


def _merge_person(conn, src_id: int, dst_id: int) -> None:
    """Fold src person into dst: repoint EVERY person-referencing column
    (schema-discovered once per connection — thousands of merges must not
    re-walk sqlite_master), then drop src. UNIQUE collisions (the destination
    already holds the link) are resolved by dropping the source row."""
    refs = _refs_for(conn)
    for table, col in refs:
        try:
            conn.execute(f"UPDATE OR IGNORE {table} SET {col}=? WHERE {col}=?",
                         (dst_id, src_id))
            conn.execute(f"DELETE FROM {table} WHERE {col}=?", (src_id,))
        except sqlite3.OperationalError as exc:
            # Only a truly absent table (minimal test schemas) may be skipped.
            # Anything else — above all "database is locked" — must abort the
            # merge BEFORE the persons DELETE below, or the source row dies
            # with its references still pointing at it (25k orphans, once).
            if "no such table" not in str(exc):
                raise
    conn.execute("DELETE FROM persons WHERE id=?", (src_id,))


def recount(conn: sqlite3.Connection) -> None:
    """Set-based: one GROUP BY + batched updates. The correlated-subquery
    version did a full entry_persons scan per person — quadratic; at 163k
    persons × 476k links it pinned a build for the better part of an hour."""
    # Only links to entries that still exist. A reparse replaces entries
    # wholesale, and counting the dead ones had John de Sandale's page
    # claiming 12,519 entries when he has 463.
    try:
        rows = conn.execute(
            "SELECT ep.person_id AS pid, COUNT(DISTINCT ep.entry_id) AS n"
            " FROM entry_persons ep JOIN entries e ON e.id = ep.entry_id"
            " GROUP BY ep.person_id")
    except sqlite3.OperationalError:     # a fixture with links but no entries
        rows = conn.execute(
            "SELECT person_id AS pid, COUNT(DISTINCT entry_id) AS n"
            " FROM entry_persons GROUP BY person_id")
    counts = {r["pid"]: r["n"] for r in rows}
    rows = conn.execute("SELECT id FROM persons").fetchall()
    conn.executemany("UPDATE persons SET entry_count = ? WHERE id = ?",
                     [(counts.get(r["id"], 0), r["id"]) for r in rows])
    conn.commit()


def purge_unattested_persons(conn: sqlite3.Connection,
                             quiet: bool = False) -> int:
    """Drop people who are no longer named by any entry.

    A reparse replaces entries, and the people extracted from the old ones
    survive as pages with nothing on them. Anyone a curator confirmed, an
    authority matched, a register identified or an office records as a holder
    is kept: they are attested by something other than the links that went
    away.
    """
    keep = ("SELECT person_id FROM person_same_as"
            " UNION SELECT person_id FROM person_biography"
            " UNION SELECT person_id FROM office_holders")
    doomed = [r[0] for r in conn.execute(
        f"SELECT id FROM persons WHERE entry_count = 0"
        f" AND COALESCE(status,'') <> 'confirmed'"
        f" AND id NOT IN ({keep})")]
    if doomed:
        refs = _refs_for(conn)
        marks = ",".join("?" * len(doomed))
        for table, col in refs:
            if table == "persons":
                continue
            try:
                conn.execute(f"DELETE FROM {table} WHERE {col} IN ({marks})",
                             doomed)
            except sqlite3.OperationalError:
                pass
        conn.execute(f"DELETE FROM persons WHERE id IN ({marks})", doomed)
        conn.commit()
    if not quiet:
        print(f"  purged {len(doomed):,} people no entry names any more",
              file=sys.stderr)
    return len(doomed)


def enrich_people(conn: sqlite3.Connection, overrides: str | None = None,
                  quiet: bool = False, reextract: bool = False) -> dict:
    ensure_schema(conn)
    if reextract:
        reextract_persons(conn, quiet)
    # after re-extraction, because it is what gives each man his own record
    retire_other_mens_names(conn, quiet=quiet)
    n = derive_core(conn)
    rel = extract_relationships(conn)
    recount(conn)
    derive_core(conn)  # refresh counts/dates for newly-created persons
    frags = merge_fragments(conn, quiet=quiet)
    merge_fold_duplicates(conn, quiet=quiet)   # formatting twins, general rule
    # before the merges read them: a manor's name attached to the man the
    # manor is named after must not drive a merge of the two families
    drop_place_names_from_people(conn, quiet=quiet)
    merge_from_index_variants(conn, quiet=quiet)   # editor-attested spellings
    # again, because a merge carries the merged record's spellings across and
    # the pass above runs before them: a name welded onto the wrong man goes
    # back to the man whose it is (idempotent, and small the second time)
    retire_other_mens_names(conn, quiet=quiet)
    purge_numeral_persons(conn, quiet=quiet)       # "Edward ITI" phantoms
    purge_fragment_persons(conn, quiet=quiet)      # "Wvght", "Scct" page damage
    titled = tag_titles(conn)
    ov = {"applied": 0, "merged": 0}
    if overrides:
        ov = apply_overrides(conn, overrides)
    recount(conn)
    unify_families_by_index(conn, quiet=quiet)
    # Splitting runs right after welding, on the same key column, before
    # anything reads it for a label: a key `unify_families_by_index` just
    # built out of real evidence must be judged as it now stands, and a
    # family named before this ran would carry Jussel's spelling in its
    # vote count for a family it no longer belongs to.
    try:
        propose_family_key_splits(conn, quiet=quiet)
    except (OSError, ImportError):
        pass                       # read-only data dir; nothing to split from
    apply_family_key_splits(conn, quiet=quiet)
    # Twice, and both times are needed. BEFORE the family is named, because
    # this moves people between families and a label built first would name
    # the family after the half-word they are leaving. AFTER the display names
    # are standardised, because that pass writes display_name from the family
    # label and would otherwise put the half-word straight back: the corpus
    # shipped "Roger de Mortuo" with surname "Mortuo Mari" and key mortmr,
    # family right and name wrong, when this ran only in the first position.
    restore_compound_surnames(conn, quiet=quiet)
    build_family_labels(conn, quiet=quiet)
    standardize_display_names(conn, quiet=quiet)
    restore_compound_surnames(conn, quiet=quiet)
    show_the_whole_surname(conn, quiet=quiet)
    # after the family has settled the SPELLING, the rolls settle the NAME: a
    # record shown under a name one entry uses while a thousand use another is
    # a conflation nobody can see
    show_the_name_the_rolls_use(conn, quiet=quiet)
    # last, and after the names are standard: two records the editors call one
    # man are one record, on the same rule that just named them both
    from .indexnames import merge_one_man_twice_named
    merge_one_man_twice_named(conn, quiet=quiet)
    try:
        propose_index_name_pairs(conn, quiet=quiet)
    except (OSError, ImportError):
        pass                       # read-only data dir; the merges still hold
    # Again, and this time genuinely last. Every pass above can leave a man
    # under the head of his own compound surname: standardize_display_names
    # writes the name from the family label, and merge_one_man_twice_named
    # folds two records into one and keeps ONE of the two names, which may be
    # the short one. Called once in the middle, this fix was undone by the
    # merge and "Roger de Mortuo" came back with surname "Mortuo Mari" for the
    # third time, on a corpus where his own entries write Mortuo Mari 3,774
    # times against 102.
    #
    # It is cheap and idempotent, so running it after everything that can
    # touch a display name is better than reasoning about which of them will.
    show_the_whole_surname(conn, quiet=quiet)
    # Genuinely last: every merge/split/rename pass above can still change a
    # record's forename or surname, and a bucket flagged before one of them
    # ran could be stale by the time a reader sees it (merged into a real
    # family, say, and still marked as if it were not).
    unidentified = flag_unidentified_names(conn, quiet=quiet)
    # If you want `etl.personsplit.propose_from_parentage` evidence off a
    # corpus, run it (read-only) before this rebuild lands: it tells a
    # self-relation apart from a genuinely distinct claim by
    # related_person_id == person_id, which this erases.
    self_relations = clear_self_relations(conn, quiet=quiet)
    try:
        write_spot_check(conn)
    except (OSError, sqlite3.OperationalError):
        pass  # read-only data dir / minimal test schema — non-fatal
    conn.commit()
    stats = {"persons": n, **rel, "fragments_merged": frags,
             "titled": titled, "overrides": ov, "unidentified": unidentified,
             "self_relations_cleared": self_relations}
    if not quiet:
        print(f"people: {n} base persons, +{rel['inferred_persons']} created, "
              f"{rel['relationships']} relationships, {frags} fragments merged, "
              f"{titled} titled, overrides {ov}, {unidentified} unidentified "
              f"(bare name, flagged not merged), {self_relations} self-relations"
              f" cleared", file=sys.stderr)
    return stats



def _index_attested_heads(conn) -> set:
    """Every name the printed indexes print as a headword or in a
    cross-reference, lower-cased: the editors' word on whether a surname of
    a damaged shape is real."""
    attested = set()
    for table, cols in (("printed_index", ("headword",)),
                        ("name_xrefs", ("source_name", "target_name"))):
        try:
            for row in conn.execute(
                    f"SELECT {', '.join(cols)} FROM {table}"):
                for v in row:
                    head = (v or "").split(",")[0].strip().rstrip(" (.'")
                    if head:
                        attested.add(head.lower())
        except sqlite3.OperationalError:
            pass                    # corpus without the index tables
    return attested


def purge_fragment_persons(conn: sqlite3.Connection, quiet: bool = False) -> int:
    """Remove people whose surname is an OCR fragment, unless the printed
    indexes attest it.

    The same class as the 'Edward ITI' numerals: 'Wvght', 'Scct', 'THR', and
    'St' stranded from 'St. Albans' are page damage wearing a person's shape.
    Shape alone cannot decide it — 'Eu' is a real Norman county — so a
    suspicious surname is only removed when NO printed index headword or
    cross-reference records it. The editors remain the authority, exactly as
    they are for family names and spellings. Idempotent."""
    from .persons import suspicious_surname
    attested = _index_attested_heads(conn)
    doomed = [r[0] for r in conn.execute(
        "SELECT id, surname FROM persons WHERE surname IS NOT NULL")
        if suspicious_surname(r[1]) and r[1].lower() not in attested]
    ids = [(d,) for d in doomed]
    for tbl, col in _person_refs(conn):
        conn.executemany(f"DELETE FROM {tbl} WHERE {col} = ?", ids)
    conn.executemany("DELETE FROM persons WHERE id = ?", ids)
    recount(conn)
    if not quiet:
        print(f"purge_fragment_persons: {len(doomed)} OCR-fragment people"
              f" removed (index-attested shapes kept)", file=sys.stderr)
    return len(doomed)



# How alike two names must be for an index cross-reference to count as "the
# same family spelt differently" rather than "see this other family instead".
_XREF_SIMILARITY = 0.62


# How much of one group has to look like the other before they are one family.
# Measured on the served corpus, over the pairs whose answer is already known:
#
#   must merge   Especer/Spicer 0.56 · Lespicer/Spicer 0.56 · Mortimer 0.87
#   must split   Burgh/Brugge 0.40 · Burgh/Brigge 0.29 · Eure/Heir 0.24
#                Eure/Henry 0.10
#
# Every-member agreement (complete linkage) refuses Especer/Spicer, because
# one real family stretches from Especer to Spysour and the ends do not
# resemble each other. Any-member agreement (single linkage) is what let a
# chain walk from Burgh to Brigge. The average is the standard answer to that
# pair of failures, and here it separates them with room to spare.
_GROUP_AGREEMENT = 0.5
_GROUP_SAMPLE = 20          # the largest group is 48 spellings; 20 is plenty


def _group_agreement(a: set, b: set) -> float:
    """The share of cross-group name pairs that read as one name."""
    xs, ys = sorted(a)[:_GROUP_SAMPLE], sorted(b)[:_GROUP_SAMPLE]
    if not xs or not ys:
        return 0.0
    hits = sum(1 for x in xs for y in ys if _same_name_spelt_differently(x, y))
    return hits / (len(xs) * len(ys))


@functools.lru_cache(maxsize=1 << 17)
def _same_name_spelt_differently(a: str, b: str) -> bool:
    """Whether two index headwords look like one name under scribal variation.

    Fused articles are the common case (le Especer / l'Espicer / Spicer), and
    they shift the phonetic key enough to split one family into three. Simple
    prefix-stripping cannot span Especer/Spicer, so this compares the whole
    names and asks how alike they are, which handles fused articles, prosthetic
    vowels and interior vowel drift together."""
    import difflib
    x, y = a.lower().strip("'’"), b.lower().strip("'’")
    if len(x) < 4 or len(y) < 4:
        return False
    if difflib.SequenceMatcher(None, x, y).ratio() >= _XREF_SIMILARITY:
        return True
    # a fused article can cost enough characters to sink the ratio on short
    # names, so also accept a clean containment of one stem in the other
    return len(x) >= 5 and len(y) >= 5 and (x.endswith(y[1:]) or y.endswith(x[1:]))


# One slot, holding the connection it answered for: the answer reads the whole
# printed index and three passes in one run ask for it, and keying on id() alone
# would hand a recycled address the previous connection's answer.
_place_pairs_cache: list = []


def _place_pairs_cached(conn):
    if _place_pairs_cache and _place_pairs_cache[0] is conn:
        return _place_pairs_cache[1]
    return None


def _place_pairs_remember(conn, value):
    _place_pairs_cache[:] = [conn, value]
    return value


def _sound(surname: str) -> str:
    """The family sound of a surname, spaces and all ("Monte Acuto")."""
    return skeleton("".join((surname or "").split()))


def _index_pair_volumes(conn) -> dict:
    """(canonical, variant) -> the index VOLUMES that print that pairing."""
    vols: dict[tuple, set] = {}
    try:
        rows = conn.execute(
            "SELECT canonical, variant, volume_ia_id FROM printed_index_variants"
            " WHERE kind = 'person'")
    except sqlite3.OperationalError:
        return {}
    for canon, var, vol in rows:
        # a headword with no letters in it is page damage, not a name
        if canon and var and fold_name(canon) and fold_name(var):
            vols.setdefault((canon, var), set()).add(vol)
    return vols


# A printed index line is a list of comma-separated fields, and that is how the
# variant parser reads it (etl.aalt.index_parser._split_name_phrase): field 0
# is the headword and the proper-looking fields after it are the spellings.
# Stripping the same trailing punctuation is what lets a stored variant be
# recognised in the line that printed it.
_FIELD_STRIP = " .;:’'"


def _index_line_fields(raw: str) -> list:
    return [f.strip(_FIELD_STRIP) for f in (raw or "").split(",")
            if f.strip(_FIELD_STRIP)]


def _describes_a_man(fields) -> bool:
    """Whether a line names or titles a PERSON, whatever the parser typed it.

    A place line whose county wraps onto the runover ends in a bare "co.", and
    the parser types a line that way from the "co." alone. So two person lines
    come through as places:

        Power, Arnald, the king's steward of co.
        Tawke, Thomas, Chichester, 440; co.

    A forename and a role word are both already measured vocabularies inside
    the index parser, so this asks it rather than keeping a second list."""
    try:
        from etl.aalt.index_parser import _has_role, _is_forename
    except ImportError:
        return False              # no parser available: type the line as filed
    return any(_has_role(f) or _is_forename(f.split()[0] if f.split() else f)
               for f in fields)


def place_name_lines(conn) -> dict:
    """``(canonical, variant)`` -> the printed lines that could have made it.

    -> ``{pair: [(volume, entry_type, raw), ...]}``, and only for pairs whose
    lines are place lines and never person lines. The verdict and the evidence
    come out of one reading of the index, so a proposal can quote the line the
    refusal rests on."""
    cached = _place_pairs_cached(conn)
    if cached is not None:
        return cached
    pairs = _index_pair_volumes(conn)
    if not pairs:
        return _place_pairs_remember(conn, {})
    heads = {c.lower() for c, _v in pairs}
    try:
        rows = conn.execute("SELECT volume_ia_id, entry_type, raw"
                            " FROM printed_index WHERE raw IS NOT NULL")
    except sqlite3.OperationalError:
        return _place_pairs_remember(conn, {})
    # (volume, headword field) -> the lines filed under it, by their own fields
    lines: dict[tuple, list] = {}
    for vol, etype, raw in rows:
        fields = _index_line_fields(raw)
        if len(fields) < 2:
            continue                  # a line with no second field prints no pair
        head = fields[0].lower()
        if head in heads:
            lines.setdefault((vol, head), []).append(
                (etype or "", {f.lower() for f in fields[1:]}, raw))
    refused: dict = {}
    for (canon, var), vols in pairs.items():
        low, person, printed = var.lower(), False, []
        for vol in vols:
            for etype, fields, raw in lines.get((vol, canon.lower()), ()):
                if low not in fields:
                    continue          # this line does not print the pairing
                if etype == "place" and not _describes_a_man(fields):
                    printed.append((vol, etype, raw))
                elif etype == "person":
                    person = True
        # silence is not evidence: a spelling the parser reconstructed and no
        # line prints verbatim is left alone rather than guessed at
        if printed and not person:
            refused[(canon, var)] = printed
    return _place_pairs_remember(conn, refused)


def place_names_read_as_people(conn) -> set:
    """The index pairings that are a manor's name, not a man's.

    A printed index files a manor in exactly the shape it files a person:

        Marshall, Charleton, co. Dorset, lands of St. Giles hospital
        Market, Weston, co. Suffolk, 572.

    Those are Charlton Marshall and Market Weston, a Dorset manor and a Suffolk
    village, and the variant parser reads each line as one man with two
    spellings. Thomas Marshall's page then shows Charleton as a family he
    belongs to, and the merge pass folds the real Thomas de Charleton into him.

    Nothing about the WORDS says which is which. The editors do: they type
    every line themselves (``printed_index.entry_type``), and a spelling they
    only ever print on a line they call a place is a place. Where they print
    it on a person's line even once, it stays a person's name, so Tracy/Trase
    and York/Ebor are untouched though those headwords also head places.

    The pairing has to be READ OFF the line, not merely found in it. Testing
    for the word anywhere in the raw text let one garbled continuation line
    under the Market headword ("sub Edge, Weston undre Egge, co", a fragment of
    Weston sub Edge) count as the editors printing Weston as a man's name, and
    the pairing that produced 1,030 attestations of John de Weston on a record
    displayed as John Market escaped the rule that was written for it. A line
    prints the pairing when its FIRST field is the headword and the variant is
    one of the fields after it, which is exactly how the parser read the
    spellings off in the first place.

    Returns the set of ``(canonical, variant)`` pairs to refuse."""
    return set(place_name_lines(conn))


def _index_pair_decisions(path: str = INDEX_PAIRS_CSV) -> dict:
    """(canonical.lower, variant.lower) -> status, as the curator left it."""
    import csv
    out: dict[tuple, str] = {}
    if not path or not os.path.exists(path):
        return out
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                c = (row.get("canonical") or "").strip().lower()
                v = (row.get("variant") or "").strip().lower()
                if c and v:
                    out[(c, v)] = (row.get("status") or "").strip().lower()
    except OSError:
        return {}
    return out


def index_surname_pairs(conn, decisions: str | None = INDEX_PAIRS_CSV) -> tuple:
    """The editors' surname pairings, split into the ones that name a man and
    the ones that name a manor.

    Returns ``(admitted, refused)``: ``admitted`` maps a folded variant
    surname to the folded canonical surnames it may merge into, ``refused`` is
    the list of ``(canonical, variant, volumes)`` for the curator's file. A
    human decision in that file outranks the rule in both directions."""
    vols = _index_pair_volumes(conn)
    settled = _index_pair_decisions(decisions) if decisions else {}
    place = place_names_read_as_people(conn)
    admitted: dict[str, set] = {}
    refused: list[tuple] = []
    for (canon, var), seen in sorted(vols.items()):
        said = settled.get((canon.lower(), var.lower()), "")
        if said == "confirmed":
            ok = True
        elif said == "rejected":
            ok = False
        else:
            ok = (canon, var) not in place
        if ok:
            admitted.setdefault(fold_name(var), set()).add(fold_name(canon))
        else:
            refused.append((canon, var, sorted(seen)))
    return admitted, refused


def unify_families_by_index(conn: sqlite3.Connection,
                            quiet: bool = False) -> int:
    """Merge family keys the printed indexes themselves identify.

    'Peter le Especer' showed three families (Especer, Spicer, Lespicer)
    because a fused article changes the phonetic key. The editors already
    settled it: their cross-references say 'Especer. See Spicer.' So a pair is
    unified when BOTH the index links it AND the two names agree once a fused
    article is removed. The shape check is what keeps an unrelated
    cross-reference ('Sandwich. See Downs.') from welding two families
    together, and a second check on the two GROUPS keeps the merge from
    chaining: A and B may be one name, and B and C another, without A and C
    being anything to each other. A reference only one volume prints is not
    read as the editors speaking at all (MIN_XREF_VOLUMES): the indexes are
    scanned, and 'Giyfford. See Clifford.' is a scan of 'Clyfford'. Keys move
    to the most-attested member; nothing is deleted."""
    from etl.phonetic import skeleton
    try:
        pairs = conn.execute(
            "SELECT source_name, target_name FROM name_xrefs"
            " WHERE n_seen >= ?", (MIN_XREF_VOLUMES,)).fetchall()
    except sqlite3.OperationalError:
        return 0
    weight = {r[0]: r[1] for r in conn.execute(
        "SELECT surname_key, SUM(entry_count) FROM persons"
        " WHERE surname_key IS NOT NULL GROUP BY surname_key")}
    # The sound key also SPLITS one family, and no cross-reference will mend
    # it: `skeleton` normalises the scribe's spelling but not the scanner's
    # mistakes, so Twamhull and Twamhulle land on one key and Twambull, where
    # an h was read as a b, lands on another. What mends it is the rolls
    # saying so in words, which 7,006 entries do. An alias between two
    # spellings of one name is `etl.surnamepairs` ONE_NAME, and it is admitted
    # here on the same footing as a printed cross-reference because it is the
    # same kind of statement made by a closer witness. An alias between two
    # UNLIKE names is a man with two surnames and is deliberately not here.
    #
    # Both keys have to be IN THIS CORPUS. The assertions are a file, and a
    # file outlives the build it was derived from: a smaller corpus, or a
    # fixture, would otherwise be told to merge 1,711 families it has never
    # heard of and would report having done it.
    pairs = list(pairs) + [(a, b) for a, b in surnamepairs.joined_names()
                           if skeleton(a) in weight and skeleton(b) in weight]
    parent: dict[str, str] = {}

    def find(k):
        while parent.get(k, k) != k:
            k = parent[k] = parent.get(parent[k], parent[k])
        return k

    # a name for each key, so a merge can be judged on the names and not only
    # on the pair that proposed it. One representative is enough for this:
    # it only feeds the cheap string-similarity pre-filter below, never the
    # refusal itself.
    name_of: dict[str, str] = {}
    for src, dst in pairs:
        for raw in (src, dst):
            nm = (raw or "").split(",")[0].strip()
            if nm and " " not in nm:
                name_of.setdefault(skeleton(nm), nm)
    # Every name a family has gathered, so the group check below can be put
    # to the whole group instead of one delegate standing in for it -- and
    # "every name" has to mean it. Building this the same way as name_of
    # (setdefault, first word wins) was the bug that let Whetstan ride into
    # Weston: the xref table's first 'westn'-skeleton row happened to be
    # "Wheston. See Whetstone.", so name_of['westn'] became "Wheston" and
    # members['westn'] was seeded with only that one word. The group check
    # a few lines down then asked whether "Wheston" and "Whetstone" were
    # refused -- which is the same question the pairwise check just asked
    # and answered no to -- and never once asked about "Weston" and
    # "Whetstone", which is the pair the printed index actually seats apart
    # in four volumes and the only pair surnamepairs was ever given evidence
    # about. "Weston" was sitting right there in the SAME xref rows (as the
    # target of "Woldweston. See Weston.", six times over) and never made it
    # into the set that could have been asked.
    #
    # So this accumulates EVERY word, not the first: every xref word sharing
    # a skeleton, and -- because a refusal has to be askable about the words
    # this corpus actually carries, not only the ones an index cross-
    # reference happened to name -- every surname currently on this skeleton
    # in the persons table itself. derive_core has already reset every
    # person to their own freshly-parsed surname_key by the time this runs,
    # so this reads the pre-merge truth, not a previous run's mistake.
    members: dict[str, set] = collections.defaultdict(set)
    for src, dst in pairs:
        for raw in (src, dst):
            nm = (raw or "").split(",")[0].strip()
            if nm and " " not in nm:
                members[skeleton(nm)].add(nm)
    for surname, key in conn.execute(
            "SELECT DISTINCT surname, surname_key FROM persons"
            " WHERE surname_key IS NOT NULL AND surname_key <> ''"
            " AND surname IS NOT NULL AND TRIM(surname) <> ''"):
        members[key].add(surname)

    refused_places = surnamepairs.load()
    for src, dst in pairs:
        a, b = (src or "").split(",")[0].strip(), (dst or "").split(",")[0].strip()
        if not a or not b or " " in a or " " in b:
            continue
        ka, kb = skeleton(a), skeleton(b)
        if not ka or not kb or ka == kb:
            continue
        if not _same_name_spelt_differently(a, b):
            continue                     # the index meant another family
        # ... and a resemblance is not evidence when both names are villages.
        # Nine of the fourteen keys this pass welded into `multn` came in on
        # one of these pairs (Melton=Milton, Middleton=Milton, Multon=Milton),
        # and the editors' place index seats every one of them apart under
        # different counties in a dozen volumes each. `etl.surnamepairs`.
        if surnamepairs.are_two_names(a, b, refused_places):
            continue
        ra, rb = find(ka), find(kb)
        if ra == rb:
            continue
        # Union-find is transitive and the corpus is not: chaining Market to
        # Langton through some intermediate put 41,857 people under a key that
        # was not the sound of their own surname, and pooled unrelated men
        # into single records. So the two GROUPS have to look alike too, not
        # merely the pair that proposed the merge.
        na, nb = name_of.get(ra, a), name_of.get(rb, b)
        if not _same_name_spelt_differently(na, nb):
            continue
        # ... and the delegate is not the group. The check above asks one
        # representative each; a chain walks through exactly the members it
        # does not ask about. Burgh joins Brugge, Brugge reads like Brigge,
        # and atte Brigge -- "by the bridge" -- ends up in the de Burgh
        # lineage without any single step looking wrong. The refusal beside
        # this one was already widened from a delegate to every member for
        # the same reason; this closes the same hole in the assent.
        #
        # Complete linkage on the resemblance, and it costs nothing that
        # matters: the Especer/Lespicer/Spicer star survives because all
        # three genuinely resemble each other, and Mortuo Mari still reaches
        # Mortimer, which is the join the person page cannot do without.
        if _group_agreement(members[ra], members[rb]) < _GROUP_AGREEMENT:
            continue
        # ... and "the group" means every name in it, not one delegate. Judging
        # a merge on one representative each is what let a chain walk: A joins
        # B, B's delegate still reads like C, and by the eighth step Middleton
        # is filed with Multon. So a key may only join a family no member of
        # which the editors have seated apart from it. This is the step that
        # broke the 19-key `burtn` and 14-key `multn` pile-ups.
        if any(surnamepairs.are_two_names(x, y, refused_places)
               for x in members[ra] for y in members[rb]):
            continue                     # two villages, however alike they read
        lo, hi = sorted((ra, rb), key=lambda k: weight.get(k, 0))
        parent[lo] = hi
        members[hi] |= members[lo]
        members.pop(lo, None)
    moves = [(find(k), k) for k in list(parent) if find(k) != k]
    conn.executemany("UPDATE persons SET surname_key = ? WHERE surname_key = ?",
                     moves)
    conn.commit()
    if not quiet:
        print(f"unify_families_by_index: {len(moves)} family keys merged on the"
              f" editors' own cross-references", file=sys.stderr)
    return len(moves)


# ---------------------------------------------------------------------------
# Splitting a family a skeleton invented
# ---------------------------------------------------------------------------
#
# unify_families_by_index only ever WELDS: it can be too eager (Whetstan, an
# earlier fix) but it never tears a key apart. Nothing upstream of it asks
# the opposite question of a key's own membership -- does anything besides
# the sound of the surname hold THESE people together at all? -- and a
# family page answered that question for a reader before this project did:
# "de Insula" (Lisle) showing 25 forms, "grouped by sound alone" in its own
# words, Jussel and Ijaunceliui among them. `etl.surnamepairs` measures
# exactly this (`family_evidence_edges`, `connected_components`); this is
# what acts on it.
FAMILY_KEY_SPLITS_CSV = "data/aalt/family_key_splits.csv"

_FAMILY_SPLIT_COLS = ["old_key", "new_key", "forms", "n_forms", "entries",
                     "core_label", "core_entries", "evidence",
                     "status", "decided_by", "note"]


def _split_key(dominant: str, taken: set) -> str:
    """A stable key for a component split off its family's surname_key.

    Not `skeleton()`: skeleton is exactly what welded this component to a
    family it has no evidence for, so hashing it again would just recompute
    the same collision. `fold_name` keeps every letter, so it is always at
    least as long as the skeleton that caused the trouble and essentially
    never lands on an existing one (skeleton drops interior vowels and is
    always shorter); the numeric suffix is the guarantee, not the hope."""
    base = fold_name(dominant) or "x"
    key, n = base, 2
    while key in taken:
        key = f"{base}{n}"
        n += 1
    return key


def family_key_split_candidates(conn: sqlite3.Connection,
                                min_forms: int = 3) -> list[dict]:
    """Every family key currently held together, in part, by sound alone.

    A surname_key with at least `min_forms` distinct attested spellings is
    asked the question this file already asks when it WELDS two keys
    together, turned around: does anything besides the skeleton tie this
    key's own members to one another (`surnamepairs.family_evidence_edges` /
    `connected_components`)? The heaviest evidence-component is the CORE and
    keeps the key; every other component -- a spelling, or a small cluster
    of them, with no cross-reference, no printed index variant, no alias and
    no shared person record tying it to the core -- is a family the
    skeleton invented and nothing else ever asserted.

    'Insula' held 25 forms on the served corpus this way. Isle, Lisle and
    Lyle are the editors' own repeated word (24, 18 and 22 volumes) and stay
    in the core; Jussel, Jocell' and Ijaunceliui are tied to nothing at all
    and come out."""
    edges = surnamepairs.family_evidence_edges(conn)
    fam: dict[str, list] = collections.defaultdict(list)
    for surname, key, n in conn.execute(
            "SELECT surname, surname_key, SUM(entry_count) FROM persons"
            " WHERE surname_key IS NOT NULL AND surname_key <> ''"
            " AND surname IS NOT NULL AND TRIM(surname) <> ''"
            " GROUP BY surname, surname_key"):
        fam[key].append((surname, n or 0))
    taken = set(fam)              # new keys must not collide with a live one
    out: list = []
    for key, forms in fam.items():
        if len(forms) < min_forms:
            continue
        comps = surnamepairs.connected_components(forms, edges)
        if len(comps) < 2:
            continue                  # the whole key is one evidence-group
        core = comps[0]
        core_label = max(core, key=lambda sw: sw[1])[0] if core else key
        core_entries = sum(w for _, w in core)
        fcore = fold_name(core_label)
        bound = 2 if len(fcore) >= 8 else 1        # etl.people's own scaling
        for comp in comps[1:]:
            comp = sorted(comp, key=lambda sw: -sw[1])
            # No edge ties this component to the core, but it may still BE
            # the core's own spelling under OCR damage rather than a
            # stranger: "Insala"/"Insola"/"Insulu" are each one letter from
            # "Insula" and have no cross-reference either, because nobody
            # cross-references a typo. The evidence graph cannot see this --
            # none of its four witnesses speaks to spelling noise -- so this
            # asks the same bounded, length-scaled question the family-page
            # complaint check already asks (`etl.textnorm.misreading_of`),
            # and a match means "leave it in the core", not "split it out".
            if misreading_of(fold_name(comp[0][0]), fcore, bound):
                continue
            new_key = _split_key(comp[0][0], taken)
            taken.add(new_key)
            names = "; ".join(s for s, _ in comp)
            out.append({
                "old_key": key, "new_key": new_key, "forms": names,
                "n_forms": len(comp), "entries": sum(w for _, w in comp),
                "core_label": core_label, "core_entries": core_entries,
                "evidence": f"no cross-reference, printed index variant,"
                           f" alias or shared person record ties {names} to"
                           f" {core_label}; the skeleton alone did",
                "status": "proposed", "decided_by": "etl.people", "note": "",
            })
    return out


def propose_family_key_splits(conn: sqlite3.Connection,
                              csv_path: str = FAMILY_KEY_SPLITS_CSV,
                              quiet: bool = False) -> tuple:
    """Write every split candidate to the decisions file, then promote the
    clearest tier from `proposed` to `acted` (`etl.io.ACTED`): a component
    that is a SINGLE spelling, attested ten times or fewer, with nothing
    tying it to its family's core. That is the Jussel/Ijaunceliui shape
    exactly -- not merely below some bar, but with no second witness of any
    kind -- and moving it off a family it was never shown to belong to
    loses nothing a reader could otherwise find, because there was nothing
    there to find. A bigger orphan, or one with company (a real sub-cluster
    the skeleton also welded on, like the served corpus's own nine-member
    "Eure/Evere" riding under key `er`), stays `proposed`: undoing an
    established identity, however wrongly attached, is a human's call.
    `act_on_proposals` never touches a row a person has already ruled on,
    confirmed or rejected, so a rerun is always safe."""
    from etl.io import ACTED, act_on_proposals, upsert_decision_csv
    rows = family_key_split_candidates(conn)
    added = upsert_decision_csv(csv_path, _FAMILY_SPLIT_COLS, rows,
                                ("old_key", "new_key"))
    thin = {(r["old_key"].lower(), r["new_key"].lower()):
           f"a single spelling ({r['entries']} entries) with nothing else"
           f" tying it to {r['core_label']}"
           for r in rows if r["n_forms"] == 1 and r["entries"] <= 10}
    promoted = act_on_proposals(csv_path, ("old_key", "new_key"), thin,
                                status=ACTED, by="etl.people")
    if not quiet:
        print(f"  {len(rows)} family-key splits found ({added} new),"
              f" {promoted} promoted to acted -> {csv_path}", file=sys.stderr)
    return added, promoted


def apply_family_key_splits(conn: sqlite3.Connection,
                            csv_path: str = FAMILY_KEY_SPLITS_CSV,
                            quiet: bool = False) -> int:
    """Act on every split at `acted` or `confirmed` (`etl.io.ACTIONABLE`):
    move every person whose surname is one of the split-off forms, and whose
    surname_key is still the group's original key, onto the new key. A
    `proposed` row is a queue entry and changes nothing here; a `rejected`
    one is a human keeping the group merged and is left alone. Idempotent:
    a person already on new_key is simply not matched a second time."""
    if not os.path.exists(csv_path):
        return 0
    from etl.io import ACTIONABLE, status_of
    moved = 0
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        if status_of(row) not in ACTIONABLE:
            continue
        old_key = (row.get("old_key") or "").strip()
        new_key = (row.get("new_key") or "").strip()
        forms = [s.strip() for s in (row.get("forms") or "").split(";") if s.strip()]
        if not old_key or not new_key or not forms:
            continue
        marks = ",".join("?" for _ in forms)
        cur = conn.execute(
            f"UPDATE persons SET surname_key = ? WHERE surname_key = ?"
            f" AND surname IN ({marks})", [new_key, old_key] + forms)
        moved += cur.rowcount
    conn.commit()
    if not quiet:
        print(f"  {moved} persons moved off a family key nothing but sound"
              f" tied them to", file=sys.stderr)
    return moved


# ----------------------------------------------------------------------------
# Person-level over-merge: the arithmetic signal
# ----------------------------------------------------------------------------
# The owner, reading /person/john-de-mowbray, on a band listing eight
# parents: "but also fyi parent events are also different? like you can't
# have 10 parents haha". `family_key_split_candidates` above finds a family
# (one surname_key) held together by sound alone; a person has at most two
# parents, ever, and three or more distinct ones on a single record is a
# different thing entirely -- not a judgement about sound or spelling, but
# the corpus proving the record holds more than one man ("Henry de Percy",
# "John de Sutton", "John de Mowbray" are each ONE correctly-spelled name
# shared, across generations, by several real men). That evidence
# (`_dedup_related_claims`, below) feeds a PROPOSER in etl.personsplit --
# `propose_from_parentage` -- alongside its existing ones (the editors'
# "elder"/"younger", death bands, variant surnames): the review queue for a
# person split already exists (`data/aalt/person_splits.csv`, live-applied
# by web/app.py the moment a row is confirmed, no rebuild), so this is a new
# SIGNAL for it, not a second mechanism.

def _bare_forename(name: str | None) -> bool:
    """True if `name` is a single bare word: no surname, only a forename."""
    return len((name or "").strip().split()) == 1


def _dedup_related_claims(claims: list) -> list[dict]:
    """Collapse a person's raw relationship claims -- each a
    (related_person_id, related_name) pair naming one parent or spouse --
    onto the distinct PEOPLE they actually name, not the distinct strings or
    ids the resolver happened to produce for them. Used by
    `etl.personsplit.propose_from_parentage` to turn an impossible parent or
    spouse count into split-candidate evidence.

    Two things collapse two raw claims into one group: an OCR misreading of
    an already-grouped name ("Boger de Moubray" / "Roger de Moubray" -- the
    same bounded, length-scaled test `family_key_split_candidates` already
    applies to a surname spelling, `etl.textnorm.misreading_of`), or two
    BARE forenames -- no surname on either side -- that read the same word.
    A bare forename never merges into a fuller name that happens to share
    it (that would be presuming which of possibly several same-forename kin
    is meant, exactly the guess this project does not make elsewhere); it
    only merges with another equally bare mention of the identical word. So
    this under-collapses rather than over-collapses, and a count built on it
    is a safe floor, never an inflated one."""
    raw: dict = collections.OrderedDict()
    for rpid, rname in claims:
        key = ("id", rpid) if rpid is not None else ("name", fold_name(rname or ""))
        raw.setdefault(key, []).append((rpid, rname))
    groups = [{"claims": v} for v in raw.values()]
    for g in groups:
        g["rep"] = max((c[1] or "" for c in g["claims"]), key=len)
    merged = True
    while merged:
        merged = False
        for i in range(len(groups)):
            for j in range(i + 1, len(groups)):
                a, b = groups[i], groups[j]
                fa, fb = fold_name(a["rep"]), fold_name(b["rep"])
                if _bare_forename(a["rep"]) and _bare_forename(b["rep"]):
                    same = fa == fb
                else:
                    bound = 2 if max(len(fa), len(fb)) >= 8 else 1
                    same = misreading_of(fa, fb, bound) or misreading_of(fb, fa, bound)
                if same:
                    a["claims"] += b["claims"]
                    if len(b["rep"]) > len(a["rep"]):
                        a["rep"] = b["rep"]
                    groups.pop(j)
                    merged = True
                    break
            if merged:
                break
    return groups


def clear_self_relations(conn: sqlite3.Connection, quiet: bool = False) -> int:
    """Null `related_person_id` on every person_relationships row where it
    equals `person_id`.

    A self-relation is not a softer case of the over-merge signal above; it
    is an outright impossibility with nothing to weigh. "Henry de Percy,
    son of Henry de Percy" is two people the CLAUSE ITSELF distinguishes,
    merged onto one record because identical-name resolution found no other
    signal to tell them apart -- the owner's own diagnosis, "the same fault
    in its purest form". Measured on the served corpus: 17,484 rows across
    3,357 people, and the busiest records are the worst-hit (Henry de Percy
    126, William le Latymer 118, John de Hastynges 116, Hugh le Despenser
    108), which makes sense: a name conflated across the most generations
    gets the most chances to be recorded as its own parent.

    NEVER DELETE A READING: the row itself, its role, related_name,
    entry_id and event_type all stay -- "son of Henry de Percy" remains a
    true reading of that entry's words. The only thing wrong, and the only
    thing this touches, is the claim that the party named IS this same
    database record; clearing it moves the row into the same "read, not yet
    resolved to a specific person" state most of this record's OTHER
    unmatched related_names already sit in.

    Run LATE in `enrich_people`, after every merge pass: a merge can create
    a fresh self-relation by uniting two records that used to be distinct,
    one of which already pointed at the other, so running this only once,
    early, would miss everything a later merge introduces.

    Run `etl.personsplit.propose_from_parentage` BEFORE a rebuild that
    calls this: that proposer tells a self-relation apart from a genuinely
    distinct claim by `related_person_id == person_id`, which is exactly
    what this clears, so it needs to see them still marked."""
    cur = conn.execute(
        "UPDATE person_relationships SET related_person_id = NULL"
        " WHERE related_person_id = person_id")
    n = cur.rowcount
    conn.commit()
    if not quiet:
        print(f"  {n} self-relations cleared (a person is never their own"
              f" parent, spouse or kin; the reading stays, the false"
              f" identity does not)", file=sys.stderr)
    return n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.people", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("db")
    ap.add_argument("--overrides", default="data/person_overrides.json")
    ap.add_argument("--reextract", action="store_true",
                    help="re-run base name extraction over stored entries"
                         " (backfills people without a full rebuild)")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument(
        "--link-volumes", nargs="+", metavar="VOLUME_CODE",
        help="link only these volumes' entries, by fold_name, minting a"
             " person only where no record matches; nothing else is run")
    ap.add_argument(
        "--link-entries", metavar="CSV", default=None,
        help="as --link-volumes, but only the entries a ledger names by"
             " slug (its `acted` rows where it has a status column): an"
             " insert into a served volume, whose other entries the whole"
             " layer has judged, names its rows here")
    args = ap.parse_args(argv)
    if args.link_volumes and args.reextract:
        ap.error("--link-volumes runs alone: it is not a rebuild")
    if args.link_entries is not None and (args.reextract or args.link_volumes):
        ap.error("--link-entries runs alone: it is neither a rebuild nor"
                 " --link-volumes")
    if args.link_entries is not None:
        # `is not None`: an empty path is a path that names no file, refused
        # below, where a truth test let it fall through to the whole pass
        from .cli import entry_ids_for, slugs_from
        try:
            slugs = slugs_from(args.link_entries)
        except (OSError, ValueError) as e:
            print(f"{e}; nothing written", file=sys.stderr)
            return 2
        conn = db_connect(args.db)
        conn.row_factory = sqlite3.Row
        try:
            ids = entry_ids_for(conn, slugs)
        except ValueError as e:
            print(f"{e}; nothing written", file=sys.stderr)
            conn.close()
            return 2
        link_by_fold(conn, ids, quiet=args.quiet)
        conn.close()
        return 0
    conn = db_connect(args.db)
    conn.row_factory = sqlite3.Row
    if args.link_volumes:
        codes = list(dict.fromkeys(args.link_volumes))
        found = {r[0]: r[1] for r in conn.execute(
            "SELECT volume_code, id FROM volumes WHERE volume_code IN"
            f" ({','.join('?' * len(codes))})", codes)}
        missing = [c for c in codes if c not in found]
        if missing:
            print(f"no such volume: {', '.join(missing)}; nothing written",
                  file=sys.stderr)
            conn.close()
            return 2
        ids = [r[0] for r in conn.execute(
            "SELECT id FROM entries WHERE volume_id IN"
            f" ({','.join('?' * len(found))})", list(found.values()))]
        link_by_fold(conn, ids, quiet=args.quiet)
        conn.close()
        return 0
    enrich_people(conn, overrides=args.overrides, quiet=args.quiet,
                  reextract=args.reextract)
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
