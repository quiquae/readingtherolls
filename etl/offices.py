"""The fasti / office layer: turn the loose per-person title strings into first-class
OFFICE objects with a holder succession, so every office (e.g. "dean of Lincoln")
gets its own page listing everyone who held it, in date order.

`persons.titles` today is a "; "-joined string built by etl.people.tag_titles; here
we re-run the SAME structured extractor (etl.relations.titles_in) but keep the
(person, office, entry-date) granularity it discards, and materialise:

    offices(id, slug, canonical_name, title, of_place, is_religious, holder_count)
    office_holders(office_id, person_id, first_date, last_date, entry_count)

Deterministic, idempotent (rebuilds both tables), no text generated. Holder counts
are still name-match at this stage — person-separation (the "which William Byham"
problem) will refine them later; the office page notes that openly.
"""
from __future__ import annotations

import csv
import difflib
import os
import sqlite3

from etl.db import columns, connect as db_connect
import sys

from etl.io import (ACTED, ACTIONABLE, act_on_proposals, status_of,
                    upsert_decision_csv)
from etl.relations import titles_in
from etl.indexnames import heading_case
from etl.locations import normalize_location
from etl.people import person_index
from etl.phonetic import skeleton
from etl.textnorm import fold_name, misreading_of, slugify

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The curator's file for "these two spellings are one dignity". `etl.titlelinks`
# writes the proposals into it; this module is the one that acts on them, which
# is the wiring `web.curate` reported missing ("the rows promise that
# etl.offices will fold a confirmed variant, but that module has no reference
# to this file"). The path lives here, beside the reader, and titlelinks imports
# it, because that is the direction the imports already run.
TITLE_MERGES_CSV = os.path.join(ROOT, "data", "aalt", "title_merges.csv")
MERGE_FIELDS = ["head", "variant", "title", "head_index_volumes",
                "variant_index_volumes", "shared_holders", "evidence",
                "status", "decided_by", "note"]
DECIDED_BY = "etl.offices"




def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        "CREATE TABLE IF NOT EXISTS offices (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " canonical_name TEXT, title TEXT, of_place TEXT, is_religious INT DEFAULT 0,"
        " holder_count INTEGER DEFAULT 0, also_known_as TEXT);"
        "CREATE TABLE IF NOT EXISTS office_holders (office_id INTEGER, person_id INTEGER,"
        " first_date TEXT, last_date TEXT, entry_count INTEGER DEFAULT 0,"
        " PRIMARY KEY (office_id, person_id));"
        "CREATE INDEX IF NOT EXISTS ix_office_holders_person ON office_holders(person_id);"
        # the place page looks offices up by of_place (COLLATE NOCASE); without
        # this the lookup full-scans offices and picks a bad join plan --
        # Westminster's "offices of this place" took >10s, 0.8s with the index.
        "CREATE INDEX IF NOT EXISTS ix_offices_ofplace ON offices(of_place COLLATE NOCASE);"
        # the exact entries where the extractor tied this person to this office, so the
        # office page can show the roll text behind each holder (auditable, not asserted).
        "CREATE TABLE IF NOT EXISTS office_holder_entries (office_id INTEGER,"
        " person_id INTEGER, entry_id INTEGER,"
        " PRIMARY KEY (office_id, person_id, entry_id));"
        "CREATE INDEX IF NOT EXISTS ix_ohe_office_person"
        " ON office_holder_entries(office_id, person_id);")
    # a merge must show its working: the spellings folded in are kept
    if "also_known_as" not in columns(conn, "offices"):
        conn.execute("ALTER TABLE offices ADD COLUMN also_known_as TEXT")


# A printed headword counts as a real name once this many volumes print it.
MIN_INDEX_VOLUMES = 2

# How alike two spellings must read before a shared holder is allowed to settle
# that they are one office. Not a new number: it is the bar this fold has always
# used, named so it can be cited rather than re-typed.
NEAR_ENOUGH = 0.6


def index_volume_counts(conn: sqlite3.Connection) -> dict:
    """How many distinct printed volumes attest each index string.

    The editors' indexes are the only evidence in the corpus that a dignity or
    a place is real rather than scan damage, and repetition across volumes is
    the cheapest honest test of it: "earl of Gloucester and Hertford" is
    printed in seven volumes, "GlouHertford" in none.

    Both the dignity descriptions ("earl of Cornwall", filed under the family
    name) and the headwords (the place itself) are counted, because a merge
    can be wrong in either direction: folding away a real dignity, or letting
    a real place be read as a misspelling of another real place. Counting the
    headword alone read "Cork" as unattested and let it fold into York.
    """
    out: dict = {}
    for col in ("description", "headword"):
        try:
            for s, v in conn.execute(
                    f"SELECT LOWER(TRIM({col})), COUNT(DISTINCT volume_ia_id)"
                    f" FROM printed_index WHERE {col} IS NOT NULL AND {col} <> ''"
                    f" GROUP BY 1"):
                if s and v > out.get(s, 0):
                    out[s] = v
        except sqlite3.OperationalError:
            pass                      # a corpus without the printed index
    return out


def load_merges(path: str = TITLE_MERGES_CSV) -> dict:
    """office name (lower) -> the office name a curator says it is a spelling of.

    Only rows a human confirmed or a pass measured settled (`etl.io.ACTIONABLE`);
    a proposal is a question and a rejection is a refusal, and neither folds
    anything. Resolved to a fixed point, so a chain (Pem -> Penbroke ->
    Pembroke) lands on the surviving name in one lookup rather than leaving a
    fold half done.

    A missing file yields an empty map, which is the safe failure: nothing is
    folded rather than something guessed.
    """
    if not os.path.exists(path):
        return {}
    direct: dict[str, str] = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            head = (r.get("head") or "").strip().lower()
            var = (r.get("variant") or "").strip().lower()
            if head and var and head != var and status_of(r) in ACTIONABLE:
                direct.setdefault(var, head)
    out: dict[str, str] = {}
    for var in direct:
        seen, head = {var}, direct[var]
        while head in direct and head not in seen:
            seen.add(head)
            head = direct[head]
        out[var] = head
    return out


def _vols(printed: dict, name: str | None) -> int:
    """How many volumes of the printed indexes carry this name.

    Asked of the FOLDED name (`etl.textnorm.fold_name`), the project's own
    comparison key, because the indexes are OCR'd too: "St. Peter's" and
    "St. Peter’s" are one headword printed in nineteen volumes and two
    different strings, and matching the raw string read the second as a name
    nobody prints.
    """
    return printed.get(fold_name(name or ""), 0)


def _matchable(ho: dict, printed: dict) -> set:
    """The spellings of one head another spelling may be COMPARED to.

    Its own surviving name, plus every absorbed spelling THE EDITORS
    THEMSELVES PRINT. A fold that walks the absorbed set unfiltered walks
    through the last fold's mistakes: "Rochester Castle" sits inside Constable
    of Dover Castle, printed in no volume at all, and one letter away from
    "Rouchestre Castle", so an unguarded chain quietly moves a third castle
    into the second under the first one's name. The index is the authority
    here, as it is everywhere else in this project: a spelling it prints in
    two volumes is a name, and a chain may stand on it.
    """
    own = (ho["of"] or "").lower()
    return {x for x in ho["spellings"]
            if x and (x == own or _vols(printed, x) >= MIN_INDEX_VOLUMES)}


def _fold_target(o: dict, heads: list, known_places: frozenset,
                 curated: dict, printed: frozenset) -> tuple:
    """(the head office this one is a spelling of, why) or (None, "").

    Asked in the project's own order of evidence, index-first, the same order
    `etl.placesuspensions` asks it of a suspended place-name:

    1. **A curator's verdict.** `title_merges.csv` is the file a human owns,
       and a row they confirmed outranks every measurement here.
    2. **The corpus's own co-occurrence.** The same title, one of the same men
       holding both, and a spelling this head already answers to that reads
       nearly the same. Two spellings a man holds at once are one office
       however the scanner mangled them, which is why this outranks the
       protection a real place name otherwise gets.
    3. **The string, and only where nothing real is being folded away.** One
       or two letters misread, or the same name spelled two ways.
    4. **A prefix, last, and never alone.** A line that broke mid-name leaves
       a PREFIX of the name, which is a truncation and not a different post.
       It proposes a candidate; it does not choose between two, so it is
       returned for the caller to take only when exactly one head answers.

    The TIGHT tests -- one or two letters misread, the same name spelled two
    ways, a prefix -- are asked of every spelling the head ALREADY ANSWERS TO,
    not of its surviving name alone. That is what makes the fold transitive:
    "Penbruch" is four letters from "Pembroke" and one from "Penbroch", and
    "Penbroch" is already inside Earl of Pembroke. Comparing to the head name
    alone breaks the chain the moment the bridging spelling is absorbed, and
    left the earldom of Pembroke standing in three pieces.

    Test 2 is deliberately NOT asked that way. Reading "nearly the same" is a
    loose measure that a shared holder is licensing rather than proving, and a
    head's absorbed spellings are mangled by definition: asked of the whole
    set it reads Norfolk as Northampton, which are two earldoms one man really
    did hold. It stays on the surviving name, where it has always been.
    """
    place = (o["of"] or "").lower()
    if not place:
        return None, ""
    want = curated.get(o["canonical"].lower())
    if want:
        for ho in heads:
            if ho["canonical"].lower() == want:
                return ho, "a curator's own verdict"
    printed_here = _vols(printed, place) >= MIN_INDEX_VOLUMES
    for ho in heads:
        other = (ho["of"] or "").lower()
        if not other or other == place or other[:1] != place[:1]:
            # The first letter is the one the scanner is likeliest to have
            # right: it is the letter the compositor set the index entry
            # under, and a line that breaks mid-name keeps it.
            # `etl.titlelinks._merge_candidates` already refuses a pair
            # without it, and refusing it here too is what keeps the mayor of
            # Cork out of York once a fold upstream has widened either side.
            continue
        if printed_here and _vols(printed, other) >= MIN_INDEX_VOLUMES:
            # BOTH SPELLINGS ARE REAL: a collision, not a misreading, and a
            # shared holder does not make one of them the other. Lincoln and
            # London are each printed in a hundred volumes, read 0.62 alike,
            # and one man was canon of both; without this the earlier of them
            # swallowed 770 entries of the other. The bar is the one
            # `etl.titlelinks.propose_title_merges` was calibrated on.
            continue
        if not (set(o["holders"]) & set(ho["holders"])):
            continue
        if difflib.SequenceMatcher(None, place, other).ratio() >= NEAR_ENOUGH:
            return ho, "one of the same men holds both"
    # The surviving spelling must be one the editors print AT LEAST AS OFTEN
    # as the one folded away. The module has always meant "the most-attested
    # spelling wins", and counted it in holders alone, which let Foston (37
    # volumes) disappear under "Foeaeton" (none) because more men happened to
    # be tied to the damaged form.
    # And where the editors' indexes are in the corpus at all, the surviving
    # spelling must be one they PRINT. Without that floor the fold is happy to
    # merge two spellings neither of which anybody printed -- "Bernowy" into
    # "Berewik" -- which settles nothing and buries both.
    floor = MIN_INDEX_VOLUMES if printed else 0

    def outranks(ho):
        hv = _vols(printed, ho["of"])
        return hv >= max(floor, _vols(printed, place))

    if place in known_places:
        # a place the editors themselves print is nobody's misreading, but the
        # editors print more than one spelling of it: Gloucester and
        # Gloucestre are one place said two ways. Asked of the head's OWN
        # name: for a real place this is a claim about the two office names,
        # and reading it off the absorbed spellings instead let St. Peter's
        # ride into St. Mary's on a lookalike the latter had swallowed.
        for ho in heads:
            other = (ho["of"] or "").lower()
            if other[:1] != place[:1] or other == place or not outranks(ho):
                continue
            if skeleton(other) == skeleton(place):
                return ho, "the same name spelled two ways"
        return None, ""
    prefix_of: list = []
    for ho in heads:
        if (ho["of"] or "")[:1].lower() != place[:1] or not outranks(ho):
            continue
        others = {x for x in _matchable(ho, printed)
                  if x != place and x[:1] == place[:1]}
        if any(misreading_of(place, x) for x in others):
            return ho, "one or two letters misread"
        # A truncation only folds onto a name the editors themselves print,
        # and only with something besides the string agreeing: "Pem" is the
        # earl of Pembroke said half way, and the man who holds it holds
        # Pembroke too. Without that corroboration a prefix is a guess, and
        # "North" prefixes two real counties.
        if (ho["of"] or "").lower() in known_places \
                and set(o["holders"]) & set(ho["holders"]) \
                and any(x.startswith(place) for x in others):
            prefix_of.append(ho)
    if len(prefix_of) == 1:
        return prefix_of[0], "a line that broke mid-name"
    return None, ""


def _fold_misreadings(offices: dict, known_places=frozenset(),
                      quiet: bool = False, curated: dict | None = None,
                      printed: dict | None = None) -> dict:
    """One office, however the scanner spelled its place.

    "sheriff of Norfolk and Suffolk" also reaches us as "Norffolk And
    Suffolk", "Norfolk And Suttolk", "Norfolk And Sutlolk": one misread letter
    each, and each one otherwise a separate office with its own page and its
    own fragment of the succession.

    The title is never folded, however similar the words: a sheriff is not an
    escheator. What may fold, and on what evidence, is `_fold_target`.
    """
    # Never read off disk from in here: a fold must be a function of what it
    # is handed, so a test and a rebuild cannot get different answers from the
    # same offices. `build_offices` loads the curator's file and passes it.
    curated = curated or {}
    printed = printed or {}
    by_title: dict[str, list] = {}
    for key, o in offices.items():
        by_title.setdefault(o["title"], []).append((key, o))
    merged: dict[str, dict] = {}
    folded = 0
    for group in by_title.values():
        # The most-attested spelling wins, so a misreading never becomes the
        # name. Which spelling leads is a question of evidence, not of length:
        # every other spelling is kept and shown, the way a family page shows
        # all the spellings it collects.
        #
        # THE EDITORS FIRST, then the corpus. Ordering by holders alone put
        # "Foeaeton", printed in no volume, in front of Foston, printed in 37,
        # because more men happened to be tied to the damaged form; the fold
        # then had to refuse the merge rather than make a misreading the name.
        # A spelling a curator has already called a variant never leads at all.
        group.sort(key=lambda kv: (kv[1]["canonical"].lower() in curated,
                                   -_vols(printed, kv[1]["of"]),
                                   -len(kv[1]["holders"]), kv[0]))
        heads: list[dict] = []
        for key, o in group:
            o.setdefault("spellings", set()).add((o["of"] or "").lower())
            o["spellings"].discard("")
            target, why = _fold_target(o, heads, known_places, curated,
                                       printed)
            if target is None:
                heads.append(o)
                merged[key] = o
                continue
            folded += 1
            target["spellings"] |= o["spellings"]
            for pid, h in o["holders"].items():
                th = target["holders"].setdefault(pid, [None, None, 0])
                if h[0] is not None:
                    th[0] = h[0] if th[0] is None else min(th[0], h[0])
                if h[1] is not None:
                    th[1] = h[1] if th[1] is None else max(th[1], h[1])
                th[2] += h[2]
            for pid, eids in o["entries"].items():
                target["entries"].setdefault(pid, []).extend(eids)
            target.setdefault("also", []).append(o["canonical"])
            target["also"].extend(o.get("also", []))
            # what the fold did and why, so a rebuild can show its working and
            # a curator can overrule one merge without unpicking the pass
            target.setdefault("why", []).append(
                {"variant": o["canonical"], "why": why, "of": o["of"] or "",
                 "shared": len(set(o["holders"]) & set(target["holders"]))})
            target["why"].extend(o.get("why", []))
    if not quiet and folded:
        print(f"  folded {folded} misread spellings into the office they name",
              file=sys.stderr)
    return merged


def _evidence(conn: sqlite3.Connection) -> tuple:
    """(known place names, printed name -> volumes). Asked once, used by both
    the build and the recording pass, so they cannot come to disagree about
    what the editors print."""
    counts = index_volume_counts(conn)
    printed: dict = {}
    for name, v in counts.items():
        f = fold_name(name)
        if f and v > printed.get(f, 0):
            printed[f] = v
    known = {n for n, v in counts.items() if v >= MIN_INDEX_VOLUMES}
    try:
        known |= {(r[0] or "").strip().lower() for r in
                  conn.execute("SELECT canonical_name FROM locations")}
    except sqlite3.OperationalError:
        pass
    known.discard("")
    return known, printed


def _offices_from_tables(conn: sqlite3.Connection) -> dict:
    """The fold's own input shape, rebuilt from the offices tables.

    The build reads it off half a million entries; this reads it off the
    62,000 rows the last build left, which is the same question asked of a
    corpus that already exists. That is what lets the fold be re-measured, and
    its verdicts recorded for the reader, without re-running the corpus.
    """
    holders: dict = {}
    for oid, pid, first, last, n in conn.execute(
            "SELECT office_id, person_id, first_date, last_date, entry_count"
            " FROM office_holders"):
        holders.setdefault(oid, {})[pid] = [first, last, n or 0]
    out: dict = {}
    for oid, canon, title, of, also in conn.execute(
            "SELECT id, canonical_name, title, of_place, also_known_as"
            " FROM offices"):
        spellings = {(of or "").lower()}
        lead = f"{(title or '').lower()} of "
        for a in (also or "").split("; "):
            a = a.strip().lower()
            if a.startswith(lead):
                spellings.add(a[len(lead):])
        spellings.discard("")
        out[(canon or "").lower()] = {
            "canonical": canon, "title": title, "of": of, "religious": 0,
            "holders": holders.get(oid, {}), "entries": {},
            "spellings": spellings, "office_id": oid}
    return out


def record_folds(conn: sqlite3.Connection, path: str = TITLE_MERGES_CSV,
                 quiet: bool = False) -> dict:
    """Re-measure the fold over the offices already built, and record what it
    settles in the curator's file as ACTED; -> counts.

    The same shape `etl.placesuspensions.record_settled` uses, and for the same
    reason: a pass that measured a fold settled and took it says so in the file
    a human owns, with its grounds, so the decision is reviewable and one row
    can be overruled without unpicking the pass. It is also what makes the
    verdict reach a reader before the next corpus rebuild: `web.app` folds the
    office rows it shows through this same file.

    Read-only on the database. Only the CSV is written.
    """
    known, printed = _evidence(conn)
    offices = _offices_from_tables(conn)
    kept = _fold_misreadings(offices, known_places=known, quiet=True,
                             curated=load_merges(path), printed=printed)
    rows, decisions = [], {}
    for o in kept.values():
        for f in o.get("why", []):
            if f["why"] == "a curator's own verdict":
                continue                      # already in the file, as theirs
            hv, vv = _vols(printed, o["of"]), _vols(printed, f["of"])
            note = (f"{f['why']}; the editors print '{o['of']}' in {hv}"
                    f" volumes and '{f['of']}' in {vv}"
                    + (f"; {f['shared']} holders in common" if f["shared"] else ""))
            rows.append({
                "head": o["canonical"], "variant": f["variant"],
                "title": o["title"], "head_index_volumes": hv,
                "variant_index_volumes": vv, "shared_holders": f["shared"],
                "evidence": note, "status": ACTED, "decided_by": DECIDED_BY,
                "note": "one office, folded by etl.offices; a curator who"
                        " disagrees sets status=rejected"})
            decisions[(o["canonical"].lower(), f["variant"].lower())] = note
    added = upsert_decision_csv(path, MERGE_FIELDS, rows, ("head", "variant"))
    moved = act_on_proposals(path, ("head", "variant"), decisions,
                             status=ACTED, by=DECIDED_BY)
    if not quiet:
        print(f"record_folds: {len(rows)} folds settled ({added} new rows,"
              f" {moved} proposals promoted) -> {os.path.basename(path)}",
              file=sys.stderr)
    return {"settled": len(rows), "added": added, "promoted": moved}


def build_offices(conn: sqlite3.Connection, quiet: bool = False) -> dict:
    """(Re)derive the offices + office_holders tables from the entry text."""
    ensure_schema(conn)
    conn.execute("DELETE FROM office_holder_entries")
    conn.execute("DELETE FROM office_holders")
    conn.execute("DELETE FROM offices")
    idx = person_index(conn)

    # office key -> {canonical, title, of, religious, holders{pid: [first,last,count]}}
    offices: dict[str, dict] = {}
    for e in conn.execute("SELECT id, entry_text, entry_date FROM entries"):
        for t in titles_in(e[1] or ""):
            if not t.get("name") or not t.get("title"):
                continue
            pid = idx.get(fold_name(t["name"]))
            if pid is None:
                continue
            of = normalize_location(t["of"]) if t.get("of") else None
            canonical = t["title"] + (f" of {of}" if of else "")
            key = canonical.lower()
            o = offices.setdefault(key, {
                "canonical": canonical, "title": t["title"], "of": of,
                "religious": 0, "holders": {}, "entries": {}})
            if t.get("religious"):
                o["religious"] = 1
            h = o["holders"].setdefault(pid, [None, None, 0])
            d = e[2]
            if d:
                h[0] = d if h[0] is None or d < h[0] else h[0]
                h[1] = d if h[1] is None or d > h[1] else h[1]
            h[2] += 1
            o["entries"].setdefault(pid, []).append(e[0])   # the source entry id

    # the gazetteer decides what is a real place and therefore cannot be a
    # misreading of another one
    # The editors' own headwords are the authority, and they are four times
    # better at this than the gazetteer: they know "Gloucester and Hertford"
    # is one earldom, and they print the medieval spellings the OS list has
    # never heard of. 3,999 of 5,622 office places are index-attested against
    # 998 the gazetteer recognises.
    # The indexes are OCR'd too, so a printed name only counts once more than
    # one volume prints it: "Gloucester and Hertford" appears in eight, while
    # "GlouHertford" and "Hertthat" appear in none. Repetition is the cheapest
    # honest test of whether a name is a name or damage.
    known, printed = _evidence(conn)
    offices = _fold_misreadings(offices, known_places=known, quiet=quiet,
                                curated=load_merges(), printed=printed)

    used, n_off, n_hold = set(), 0, 0
    for key, o in offices.items():
        base = slugify(o["canonical"]) or "office"
        slug, k = base, 2
        while slug in used:
            slug = f"{base}-{k}"; k += 1
        used.add(slug)
        # An office is a heading, and the editors write a heading with its
        # first word capitalised: "Earl of Gloucester", never "earl of
        # Gloucester" and never "Earl Of Gloucester" (etl.indexnames). Stored
        # that way rather than fixed on the page, so search, the exports, the
        # sitemap and the browser tab all agree, and so the next rebuild
        # re-derives it instead of losing it.
        also = "; ".join(sorted({heading_case(a) for a in o.get("also", [])}))
        cur = conn.execute(
            "INSERT INTO offices (slug, canonical_name, title, of_place,"
            " is_religious, holder_count, also_known_as) VALUES (?,?,?,?,?,?,?)",
            (slug, heading_case(o["canonical"]), heading_case(o["title"]),
             o["of"], o["religious"], len(o["holders"]), also or None))
        oid = cur.lastrowid
        n_off += 1
        for pid, (first, last, cnt) in o["holders"].items():
            conn.execute(
                "INSERT OR IGNORE INTO office_holders (office_id, person_id, first_date,"
                " last_date, entry_count) VALUES (?,?,?,?,?)", (oid, pid, first, last, cnt))
            n_hold += 1
            for eid in o["entries"].get(pid, []):
                conn.execute("INSERT OR IGNORE INTO office_holder_entries"
                             " (office_id, person_id, entry_id) VALUES (?,?,?)", (oid, pid, eid))
    conn.commit()
    if not quiet:
        print(f"build_offices: {n_off} offices, {n_hold} holder links", file=sys.stderr)
    return {"offices": n_off, "holders": n_hold}


# --- what KIND of thing a title is, measured -------------------------------
#
# "Knight" sits in this table as an office running 1317 to 1392 with a
# succession of 6,673 holders, which is not one man's knighthood and is not a
# succession at all. The owner's ruling is that ranks and trades are worth
# keeping — "merchant of Durham" is a real thing the rolls say and worth
# searching on — but must be SEPARATED, because only an office has a timeline.
#
# The distinction is derivable and needs no vocabulary. An office is held BY
# ONE PERSON AT A TIME; a rank or a trade is held by thousands at once. So the
# question is how many distinct people are attested in the SAME OFFICE in the
# same year, averaged over every office that shares the title word. Measured
# over the served corpus, the rolls answer clearly:
#
#     abbot        1.09    archbishop  1.56    sheriff     1.69
#     bishop       1.34    mayor       1.40    earl        1.69
#     ------------------------------------------------- offices end
#     justice      2.05    merchant    2.52    master      3.52
#     citizen      4.78    clerk       5.93    knight      9.95
#     chaplain    10.41    priest     29.33    esquire    49.78
#
# `collector` comes out at 47.0, which independently confirms the note above
# on why it was left out of `titlelinks.SINGULAR_TITLES` by hand; `controller`
# comes out at 10.0 and is still IN that list, which is a fault this
# measurement finds.
TITLE_KINDS_CSV = os.path.join(ROOT, "data", "aalt", "title_kinds.csv")
KIND_FIELDS = ["title", "kind", "mean_concurrent", "max_concurrent", "offices",
               "observable", "handovers", "share_with_succession", "holders",
               "examples", "status", "decided_by", "note"]
# One holder at a time is what an office MEANS. Two is what one looks like
# when measured: at a handover the outgoing and incoming attestation windows
# overlap, and `office_holders` records windows, not tenures (see the note on
# MAX_TENURE_YEARS in etl.titlelinks). So a mean below 2 is a succession.
ONE_AT_A_TIME = 2.0
# Above this nothing is arguable: three or more people carrying the same title
# in the same place in the same year is a description of what they are, not a
# post any of them was appointed to.
MANY_AT_ONCE = 3.0
# An attested window longer than this is a conflated person record, not a
# tenure, and would put one man in the office for a century. Same reasoning
# and same figure as etl.titlelinks.MAX_TENURE_YEARS, read here so the two
# passes cannot drift apart on what a life is.
MAX_WINDOW_YEARS = 80
# Below this many offices the proportion is one or two accidents, the same
# reasoning as etl.latinheads.MIN_ATTESTATIONS.
MIN_OFFICES = 3
# Concurrency is unobservable until an office has recorded a SECOND holder:
# an office with one holder scores 1.0 whatever the title really is, and that
# is the absence of evidence, not evidence of a succession. So a verdict needs
# this many offices where a second holder was actually recorded. "Friar" has
# one office with one holder and would otherwise be published as a post with a
# succession; "vicar" has 565 offices and plenty of them hold two.
MIN_OBSERVABLE = 3


def observe_concurrency(conn: sqlite3.Connection) -> dict:
    """title -> how many people hold one office of it at once, and how often
    it changes hands.

    Read per OFFICE and then averaged, never per title word: "bishop" has
    nineteen sees running at once and that is nineteen offices doing their
    job, not nineteen bishops of Winchester."""
    import collections
    per_office: dict = collections.defaultdict(lambda: collections.defaultdict(set))
    title_of: dict = {}
    for oid, title, pid, first, last in conn.execute(
            "SELECT o.id, o.title, h.person_id, h.first_date, h.last_date"
            " FROM office_holders h JOIN offices o ON o.id = h.office_id"
            " WHERE h.first_date IS NOT NULL AND h.last_date IS NOT NULL"):
        if not (first[:4].isdigit() and last[:4].isdigit()):
            continue
        a, b = int(first[:4]), int(last[:4])
        if b < a or b - a > MAX_WINDOW_YEARS:
            continue
        title_of[oid] = title
        for year in range(a, b + 1):
            per_office[oid][year].add(pid)

    out: dict = collections.defaultdict(
        lambda: {"peaks": [], "handovers": 0, "with_succession": 0,
                 "observable": 0, "holders": set(), "examples": []})
    for oid, years in per_office.items():
        rec = out[title_of[oid]]
        rec["peaks"].append(max(len(p) for p in years.values()))
        here = {p for ps in years.values() for p in ps}
        rec["holders"].update(here)
        if len(here) > 1:
            rec["observable"] += 1      # an office where a second man is recorded
        # a handover: one holder's window ends before another's begins
        spans = sorted((min(y for y in years if p in years[y]),
                        max(y for y in years if p in years[y]))
                       for p in {p for ps in years.values() for p in ps})
        n = sum(1 for i in range(1, len(spans)) if spans[i][0] > spans[i - 1][1])
        rec["handovers"] += n
        rec["with_succession"] += 1 if n else 0
        if len(rec["examples"]) < 3:
            rec["examples"].append(oid)
    return out


def classify_kind(mean_peak: float, offices: int, observable: int) -> str:
    """`office`, `rank-or-trade`, `contested`, or `too-rare-to-say`.

    Four answers, not two, and the last one is the important one. Three of
    them are the same shape `etl.latinheads` reports, because the boundary
    cases are real: `justice` (2.05) and `escheator` (2.00) are posts the
    crown appointed several men to at once, and `goldsmith` (2.00) is a trade
    with few enough members to look like a succession. Calling any of them
    either way would be a guess dressed as a measurement.

    `too-rare-to-say` is the guard this measure cannot do without. Two people
    have to be RECORDED in one office before concurrency is observable at
    all, so a title whose offices each hold one man comes out at 1.0 whatever
    it really is — which is how "friar" (one office, one holder) and
    "baroness" would otherwise be published as posts with a succession. The
    measure detects concurrency AS RECORDED; where the corpus recorded no
    second holder anywhere it has nothing to measure and should say so."""
    if mean_peak >= MANY_AT_ONCE:
        # Asked before the thin-evidence guard, because seeing forty-seven
        # collectors of one subsidy in one year IS the observation. The guard
        # exists to stop a score of 1.0 being read as a succession when it is
        # really an absence; it has no business overruling a crowd.
        return "rank-or-trade"
    if offices < MIN_OFFICES or observable < MIN_OBSERVABLE:
        return "too-rare-to-say"
    if mean_peak < ONE_AT_A_TIME:
        return "office"
    return "contested"


def derive_title_kinds(conn: sqlite3.Connection) -> list:
    """Every title the office layer holds, with what the corpus says it is."""
    import statistics
    observed = observe_concurrency(conn)
    names = {oid: canon for oid, canon in conn.execute(
        "SELECT id, canonical_name FROM offices")}
    rows = []
    for title, rec in observed.items():
        peaks = rec["peaks"]
        mean_peak = statistics.mean(peaks)
        n_offices = len(peaks)
        rows.append({
            "title": title,
            "kind": classify_kind(mean_peak, n_offices, rec["observable"]),
            "mean_concurrent": round(mean_peak, 2),
            "max_concurrent": max(peaks),
            "offices": n_offices,
            "observable": rec["observable"],
            "handovers": rec["handovers"],
            "share_with_succession": round(rec["with_succession"] / n_offices, 2),
            "holders": len(rec["holders"]),
            "examples": " | ".join(names.get(o, "") for o in rec["examples"]),
            "status": "proposed",
            "decided_by": DECIDED_BY,
            "note": "",
        })
    rows.sort(key=lambda r: (r["kind"], -r["offices"]))
    return rows


def load_title_kinds(path: str = TITLE_KINDS_CSV,
                     kinds=("office",)) -> set:
    """The title words a previous derivation put in these classes.

    Ask for what you are entitled to. `office` alone is the set that may be
    drawn as a succession or given a timeline. Adding `contested` gives
    everything the corpus did not rule OUT, which is the right set for a
    search facet, where showing a reader "merchant of Durham" costs nothing
    and hiding it loses a real thing the rolls say.

    An empty set when the file is missing, and the caller must cope: that
    makes a consumer treat nothing as an office, which is the safe failure."""
    if not os.path.exists(path):
        return set()
    with open(path, newline="", encoding="utf-8-sig") as f:
        return {(r.get("title") or "").strip().lower()
                for r in csv.DictReader(f)
                if r.get("kind") in kinds and r.get("status") != "rejected"
                and (r.get("title") or "").strip()}


def record_title_kinds(conn: sqlite3.Connection,
                       path: str = TITLE_KINDS_CSV) -> dict:
    """Measure what each title is and propose it to a curator. Writes the CSV
    only; the database is read."""
    rows = derive_title_kinds(conn)
    added = upsert_decision_csv(path, KIND_FIELDS, rows, "title")
    tally: dict = {}
    for r in rows:
        tally[r["kind"]] = tally.get(r["kind"], 0) + 1
    return {"titles": len(rows), "new": added, **tally}


# --- which offices are real enough to advertise as institutions -------------
#
# "Abbot of Ci" is not an institution. "Ci" is a place name cut short by a
# scan, and one garbled reading is not a succession. The owner's test, and it
# is a good one: an office of the form "X of Y" earns a place in the office
# LISTS only if
#
#     (a) Y is a place we recognise, or
#     (b) the whole title is held by MORE THAN ONE PERSON.
#
# Both clauses are load-bearing and neither would do alone. Measured over the
# 8,531 offices the layer holds:
#
#     1,211  (14.2%)  a real place AND several holders
#     1,208  (14.2%)  a real place, one holder    — "Earl of York"
#     1,363  (16.0%)  several holders, no place   — "Earl of Pembroke" (37)
#     4,749  (55.7%)  neither
#
# Clause (b) is what saves the earldoms. Pembroke, Ulster, Ormond, Desmond,
# Kildare and Buchan are not in the gazetteer at all — `locations` holds 2,902
# records for the whole corpus — so a place test on its own would withhold the
# great Irish and Marcher earldoms as though they were scanner noise. Clause
# (a) is what saves the one-off but perfectly real "Earl of York".
#
# WHY NOTHING IS REPAIRED HERE, which was tried and measured before it was
# rejected. Two rescues suggest themselves for the 4,749 and both are unsafe:
#
#   * Resolving the jurisdiction as an OCR misreading rescues 347 — and reads
#     "Earl of Deyon" as DEENE. Deyon is Devon, which is not in the gazetteer,
#     so the nearest neighbour it could find was a different place entirely.
#   * Stripping a trailing dateline that bled into the title rescues 278 — and
#     turns "Earl of Surrey and Sussex", a real double earldom, into "Surrey
#     and", because Sussex is also somewhere writs were dated from.
#
# A wrong jurisdiction is worse than a withheld one: it invents an institution
# and looks authoritative doing it. So this pass judges and never edits, and
# where a name cannot be resolved that is exactly the signal not to display it.
#
# WITHHELD IS NOT DELETED. This project marks a reading, it does not erase one.
# "Abbot of Ci" stays in `offices`, stays reachable from the entry that says
# it, and stays honestly labelled as a title the rolls give that we cannot
# place. What stops is its appearing in office lists, holder counts and
# successions as though it were an institution.
OFFICE_DISPLAY_CSV = os.path.join(ROOT, "data", "aalt", "office_display.csv")
DISPLAY_FIELDS = ["slug", "canonical_name", "title", "of_place", "holders",
                  "jurisdiction_resolves", "held_by_several", "verdict", "why",
                  "status", "decided_by", "note"]
# More than one person is what makes a title an office rather than an
# incident. One holder may be a rare post or a garbled reading and the count
# alone cannot tell them apart, which is why clause (a) is asked as well.
SEVERAL_HOLDERS = 2


def place_lookup(conn: sqlite3.Connection) -> set:
    """Every folded spelling of a place the corpus recognises.

    Variants as well as canonical names: `location_variants` holds 14,582
    spellings against 2,902 places, and a jurisdiction printed in a medieval
    spelling is still a jurisdiction. Folded through the same `fold_name` the
    rest of the place layer uses, so this asks the same question the mention
    scan and the dateline linker ask, rather than a private one."""
    out = set()
    for table, col in (("locations", "canonical_name"),
                       ("location_variants", "variant_name")):
        for (name,) in conn.execute(
                f"SELECT {col} FROM {table} WHERE {col} IS NOT NULL"):
            if (name or "").strip():
                out.add(fold_name(name))
    return out


def judge_office(of_place: str | None, holders: int, places: set) -> tuple:
    """(verdict, why) for one office: `show` or `withhold`, and the reason in
    a reader's words."""
    of = (of_place or "").strip()
    resolves = bool(of) and fold_name(of) in places
    several = holders >= SEVERAL_HOLDERS
    if resolves and several:
        return "show", "a place we recognise, and several holders"
    if resolves:
        return "show", "a place we recognise"
    if several:
        return "show", f"held by {holders} people, so the title is attested"
    if not of:
        return "withhold", "no jurisdiction, and only one holder"
    return "withhold", f"'{of}' is not a place we can recognise, and one holder"


def derive_office_display(conn: sqlite3.Connection) -> list:
    """Every office, with whether it has earned a place in the office lists."""
    places = place_lookup(conn)
    rows = []
    for slug, canon, title, of, holders in conn.execute(
            "SELECT o.slug, o.canonical_name, o.title, o.of_place,"
            " (SELECT COUNT(DISTINCT h.person_id) FROM office_holders h"
            "  WHERE h.office_id = o.id) FROM offices o"):
        verdict, why = judge_office(of, holders or 0, places)
        rows.append({
            "slug": slug, "canonical_name": canon, "title": title,
            "of_place": of or "", "holders": holders or 0,
            "jurisdiction_resolves": int(bool((of or "").strip())
                                         and fold_name(of) in places),
            "held_by_several": int((holders or 0) >= SEVERAL_HOLDERS),
            "verdict": verdict, "why": why,
            "status": "proposed", "decided_by": DECIDED_BY, "note": "",
        })
    rows.sort(key=lambda r: (r["verdict"], -r["holders"]))
    return rows


def load_withheld(path: str = OFFICE_DISPLAY_CSV) -> set:
    """The office slugs a previous derivation judged too doubtful to advertise.

    A caller filters office LISTS with this and nothing else: the office and
    its holders stay in the database and stay reachable from the entries that
    name them. An empty set when the file is missing, so a fresh checkout
    shows everything, which is the behaviour the site has today."""
    if not os.path.exists(path):
        return set()
    with open(path, newline="", encoding="utf-8-sig") as f:
        return {(r.get("slug") or "").strip() for r in csv.DictReader(f)
                if r.get("verdict") == "withhold"
                and r.get("status") != "rejected" and (r.get("slug") or "").strip()}


def record_office_display(conn: sqlite3.Connection,
                          path: str = OFFICE_DISPLAY_CSV) -> dict:
    """Judge every office and propose the verdicts to a curator. Writes the
    CSV only; the database is read."""
    rows = derive_office_display(conn)
    added = upsert_decision_csv(path, DISPLAY_FIELDS, rows, "slug")
    show = sum(1 for r in rows if r["verdict"] == "show")
    return {"offices": len(rows), "show": show,
            "withhold": len(rows) - show, "new": added}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="etl.offices", description=__doc__)
    ap.add_argument("--db", default="data/rolls_ocr_demo.db")
    ap.add_argument("--record-folds", action="store_true",
                    help="re-measure the fold over the offices already built"
                         " and record what it settles in title_merges.csv;"
                         " reads the database, writes only the CSV")
    ap.add_argument("--record-kinds", action="store_true",
                    help="measure how many people hold each title at once and"
                         " propose which titles are offices, which are ranks"
                         " or trades, and which the corpus cannot settle;"
                         " reads the database, writes only the CSV")
    ap.add_argument("--record-display", action="store_true",
                    help="judge which offices are real enough to advertise as"
                         " institutions (a recognised jurisdiction, or more"
                         " than one holder) and propose the verdicts in"
                         " office_display.csv; withheld is never deleted")
    args = ap.parse_args(argv)
    if args.record_folds:
        conn = db_connect(args.db, readonly=True)
        print(record_folds(conn))
        conn.close()
        return 0
    if args.record_kinds:
        conn = db_connect(args.db, readonly=True)
        print(record_title_kinds(conn))
        conn.close()
        return 0
    if args.record_display:
        conn = db_connect(args.db, readonly=True)
        print(record_office_display(conn))
        conn.close()
        return 0
    conn = db_connect(args.db)
    print(build_offices(conn))
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
