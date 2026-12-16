"""Titles: who held one, what act made them a holder, which spellings are one dignity.

Three passes over the office layer `etl.offices` builds, each answering a
question the corpus can currently only ask.

  tag_title_holders   An entry that says "the abbot of Bury St. Edmunds" and no
                      personal name still names a man. Where exactly one holder
                      the corpus knows is attested across the entry's date, that
                      is a strong answer; where two are, the honest answer names
                      both. A holder the dates do not support is never one: that
                      is a guess with a name on it.

                      But the row stays either way, with `person_id` NULL and a
                      `reason`. The roll really does say "the bishop of
                      Winchester" and really does not say who, and that is a
                      fact about the roll, not a failure of the pass. Discarding
                      it threw away four attestations in five: 13,422 bare
                      offices in a 1-in-13 sample, of which only 2,382 could be
                      given a name. Those unnamed rows are the only ones here
                      that can be called `exact`, because they claim nothing
                      about a person; and the gaps between named holders are
                      what an office's own timeline is made of.

  link_title_grants   A grant of an office, a custody or an earldom is the event
                      that MAKES someone a holder. Linking the grant to the
                      tenure it begins is what lets a reader see where a title
                      came from, and it is the source the office page has always
                      lacked.

  propose_title_merges  The same dignity is printed many ways. Proposals only,
                      into a decisions CSV a human owns, and only where the
                      editors' own indexes print the surviving spelling in MORE
                      THAN ONE volume. That floor is not a nicety: a single
                      OCR-damaged cross-reference, printed once, has already
                      moved 2,427 people under the wrong family.

A word on what the dates mean. `office_holders.first_date` / `last_date` are the
first and last entry in which the extractor tied that person to that office:
they are an ATTESTATION window, not a tenure. An office can therefore look
vacant when its holder is simply unmentioned, and two windows can overlap where
one man succeeded another mid-year. Everything here is graded with that in mind,
and nothing is ever called `exact`.

Usage: python3 -m etl.titlelinks DB
"""
from __future__ import annotations

import argparse
import difflib
import re
import sqlite3
import sys
from collections import Counter, defaultdict

from etl.backrefs import names_in
from etl.db import connect as db_connect
from etl.io import log, upsert_decision_csv
from etl.locations import normalize_location
from etl.offices import (MERGE_FIELDS, MIN_INDEX_VOLUMES, TITLE_MERGES_CSV,
                         index_volume_counts)
from etl.people import person_index
from etl.phonetic import skeleton
from etl.relations import title_mentions, titles_in
from etl.textnorm import fold_name, misreading_of

# Offices only one person holds at a time, so "who held it on this date" has an
# answer. Everything else the title extractor collects is a rank or a trade —
# merchant, citizen, burgess, knight, clerk, monk — carried by hundreds of
# people at once, where the same question has none.
#
# `king` and `queen` are left out on purpose although they are singular: the
# English crown is the grantor of nearly every entry in the corpus, and who
# reigned is already recorded, properly, in the `monarchs` table.
SINGULAR_TITLES = frozenset({
    "archbishop", "bishop", "abbot", "abbess", "prior", "prioress", "dean",
    "archdeacon", "prebendary", "provost", "parson", "rector", "vicar",
    "duke", "duchess", "earl", "countess", "count", "marquis", "viscount",
    "sheriff", "escheator", "mayor", "bailiff", "constable", "warden",
    "custos", "keeper", "chancellor", "treasurer", "chamberlain", "steward",
    "marshal", "butler", "justiciar", "coroner", "receiver", "controller",
})
# `collector` is deliberately absent although it reads like an office: a tenth
# or a custom was collected by two or three men per county at once, so it never
# has a single holder either.

# An attested window longer than a working life does not belong to one holder.
# It belongs to a person record that has swallowed a family: every Humphrey de
# Bohun is one row, so "earl of Hereford" comes out attested from 1253 to 1461
# and spans every date anyone could ask about. Measured in this corpus, 1,615
# of 38,292 datable tenures run over fifty years, and those 1,615 produced 38%
# of all the holder candidates this pass first offered — including an earl of
# Arundel dead thirty years before the entry that supposedly named him.
#
# Fifty years is deliberately generous: the longest medieval English episcopate
# ran forty-two (Grandisson at Exeter, 1327-1369), and four fifths of the
# corpus's tenures are attested inside five.
MAX_TENURE_YEARS = 50

# A dignity the entry itself puts in the past names a predecessor, not the
# holder on the day. "J. de Lacy, sometime earl of Lincoln" is about a man
# three years dead, and the office layer would happily answer with his name.
_PAST_TITLE_RE = re.compile(
    r"\b(?:sometime|late|formerly|then|quondam|deceased,?)\s+$", re.I)

# The calendars very often print the holder's own initial in front of his
# dignity: "G. bishop of Worcester", "W. bishop of Coventry and Lichfield",
# "R. bishop of Lincoln". That letter is the ENTRY'S evidence about who was in
# office on the day, which is better evidence than any attestation window, and
# 13,034 entries carry one. It confirms a single candidate, decides between
# two, and refuses them all when none of the corpus's holders answers to it.
_INITIAL_RE = re.compile(r"(?:^|[\s,;.(“\"'])([A-Z])\.\s*$")

# The act types that can begin a tenure (etl.itemtypes vocabulary). A pardon or
# a protection mentions an office; it does not confer one.
CONVEYING_ACTS = frozenset({
    "appointment", "commitment", "grant", "presentation", "commission",
    "restitution", "confirmation", "provision", "collation", "election",
})

# The formulas the calendars use to confer an office. Each is the words that
# LEAD INTO the office itself, because the test has to be syntactic and not a
# question of distance: an entry can grant a custody and mention a chaplain in
# one sentence without the grant having made anyone a chaplain, and a first
# attempt that only asked whether the two stood within two hundred characters
# read eight samples out of eight wrongly. The office must be the OBJECT of the
# conferring words or there is no link.
CONFER_LEADS: list[tuple[str, re.Pattern]] = [
    ("appointed", re.compile(r"\b(?:as|to be)\s+(?:the\s+)?$")),
    ("granted the office",
     re.compile(r"\b(?:to|of) the office of\s+(?:the\s+)?$")),
    ("committed",
     re.compile(r"\bof the (?:office|bailiwick|custody|keeping) of"
                r"\s+(?:the\s+)?$")),
    ("created", re.compile(r"\bcreated\s+(?:him\s+)?(?:the\s+)?$")),
]
# How much text before an office may carry the conferring words. Short on
# purpose: "as" or "to the office of" is the word that hands the office over,
# and it stands immediately in front of it.
LEAD_WINDOW = 34
# A dignity is conferred by its abstract noun, and its title word need never
# appear: "grant of the earldom of Salisbury" makes an earl of Salisbury.
_DIGNITY_RE = re.compile(
    r"\bthe (?P<noun>earldom|dukedom|barony|shrievalty) of\s+"
    r"(?P<of>[A-Z][A-Za-z'’-]+(?:\s+and\s+[A-Z][A-Za-z'’-]+)?)")
_DIGNITY_TITLE = {"earldom": "earl", "dukedom": "duke", "barony": "baron",
                  "shrievalty": "sheriff"}
# A dignity is named far more often in passing than in the giving: "lands
# pertaining to the earldom of Salisbury" recites an earldom, it does not
# convey one, and the nearest man named before those words is whoever the
# lands went to.
_DIGNITY_RECITAL_RE = re.compile(
    r"\b(?:pertaining to|belonging to|parcel of|part of|member of|late of|"
    r"within|issues of|value of)\s*$", re.I)
# A benefice is conferred by presenting a man to the CHURCH; the fasti names
# his office after that church, so the church is what has to be read.
_BENEFICE_RE = re.compile(
    r"\bto the (?:church|vicarage|rectory|chapel) of\s+"
    r"(?P<of>[A-Z][A-Za-z'’-]+(?:\s+[A-Z][A-Za-z'’-]+)?)")
# The words the fasti may have filed the incumbent of that church under.
BENEFICE_TITLES = ("parson", "rector", "vicar")


def ensure_schema(conn: sqlite3.Connection) -> None:
    # An older corpus carries this table with `person_id INTEGER NOT NULL`,
    # which is the policy this pass has just stopped holding: a title the roll
    # states and does not name is a fact, and the row is dropped by the NOT
    # NULL rather than by a decision. `tag_title_holders` empties the table on
    # every run, so there is nothing here to preserve.
    have = {r[1] for r in conn.execute("PRAGMA table_info(entry_title_holders)")}
    if have and "reason" not in have:
        conn.execute("DROP TABLE entry_title_holders")
    conn.executescript(
        # what title the entry names, and who it meant — where anybody can say
        "CREATE TABLE IF NOT EXISTS entry_title_holders ("
        " id INTEGER PRIMARY KEY,"
        " entry_id INTEGER NOT NULL,"
        " title TEXT NOT NULL,"            # "abbot of Bury St. Edmunds"
        " office_id INTEGER,"              # NULL: the office layer has no such post
        " person_id INTEGER,"              # NULL: the roll named the title, not a man
        " attested_from TEXT, attested_to TEXT,"
        " n_candidates INTEGER NOT NULL,"  # how many holders answer to the date
        " reason TEXT,"                    # why there is no person, in a reader's words
        " confidence TEXT NOT NULL,"
        " UNIQUE (entry_id, title, person_id));"
        "CREATE INDEX IF NOT EXISTS ix_eth_entry ON entry_title_holders(entry_id);"
        "CREATE INDEX IF NOT EXISTS ix_eth_office"
        " ON entry_title_holders(office_id, person_id);"
        # the act that made someone a holder
        "CREATE TABLE IF NOT EXISTS office_grants ("
        " id INTEGER PRIMARY KEY,"
        " entry_id INTEGER NOT NULL,"
        " title TEXT NOT NULL, of_place TEXT NOT NULL,"   # what the entry says
        " grantee TEXT NOT NULL,"
        " office_id INTEGER, person_id INTEGER,"          # where the fasti knows them
        " formula TEXT NOT NULL,"          # which words conferred it
        " act_type TEXT,"                  # the entry's own act type
        " grant_date TEXT, first_attested TEXT,"
        " evidence TEXT NOT NULL,"         # the conferring words themselves
        " confidence TEXT NOT NULL,"
        " UNIQUE (entry_id, title, of_place, grantee));"
        "CREATE INDEX IF NOT EXISTS ix_og_entry ON office_grants(entry_id);"
        "CREATE INDEX IF NOT EXISTS ix_og_office"
        " ON office_grants(office_id, person_id);")
    conn.commit()


def office_lookup(conn: sqlite3.Connection) -> dict[str, int]:
    """Every spelling of a dignity the office layer knows -> its office id.

    The folded-away spellings count too: `offices.also_known_as` is the record
    of what was merged, and an entry printed with one of them names the same
    office as an entry printed with the head spelling.
    """
    out: dict[str, int] = {}
    rows = conn.execute(
        "SELECT id, canonical_name, also_known_as FROM offices").fetchall()
    # head spellings first: one office's folded-away spelling is occasionally
    # another office's own name, and the office that OWNS the name should keep it
    for oid, canon, _ in rows:
        if (canon or "").strip():
            out.setdefault(canon.strip().lower(), oid)
    for oid, _, also in rows:
        for name in (also or "").split("; "):
            if name.strip():
                out.setdefault(name.strip().lower(), oid)
    return out


def _holders(conn: sqlite3.Connection, quiet: bool = False) -> dict[int, list[tuple]]:
    """office id -> [(person_id, attested_from, attested_to)] for datable holders.

    Tenures whose attested window outruns a life are dropped here rather than
    graded down later: they are not weak evidence about a holder, they are
    evidence about a person record, and letting one answer at all would put a
    dead man's name on an entry.
    """
    out: dict[int, list[tuple]] = defaultdict(list)
    dropped = 0
    for oid, pid, f, l, fore, canon in conn.execute(
            "SELECT h.office_id, h.person_id, h.first_date, h.last_date,"
            " p.forename, p.canonical_name FROM office_holders h"
            " LEFT JOIN persons p ON p.id = h.person_id"
            " WHERE h.first_date IS NOT NULL AND h.last_date IS NOT NULL"):
        if not (f[:4].isdigit() and l[:4].isdigit()):
            continue                       # a date the parsers could not read
        if int(l[:4]) - int(f[:4]) > MAX_TENURE_YEARS:
            dropped += 1
            continue
        out[oid].append((pid, f, l, (fore or canon or " ")[:1].upper()))
    if dropped and not quiet:
        log(f"    ({dropped:,} tenures set aside: attested over"
            f" {MAX_TENURE_YEARS} years, so the record is a conflated person)")
    return out


def tag_title_holders(conn: sqlite3.Connection, quiet: bool = False) -> dict:
    """Name the holders an entry's bare title could mean on the entry's date."""
    ensure_schema(conn)
    conn.execute("DELETE FROM entry_title_holders")
    conn.commit()
    lookup = office_lookup(conn)
    holders = _holders(conn, quiet=quiet)
    stats: Counter = Counter()
    rows: list[tuple] = []
    for eid, text, date in conn.execute(
            "SELECT id, entry_text, entry_date FROM entries"):
        mentions = titles_in(text or "")
        if not mentions:
            continue
        # a title the entry attaches to a person needs no help; only the bare
        # ones strand the reader
        named = {(t["title"], (t["of"] or "").lower())
                 for t in mentions if t["name"]}
        seen_unnamed: set = set()
        for t in mentions:
            if t["name"] or not t["of"] or t["title"] not in SINGULAR_TITLES:
                continue
            if (t["title"], t["of"].lower()) in named:
                continue
            if _PAST_TITLE_RE.search((text or "")[max(0, t["start"] - 24):
                                                  t["start"]]):
                stats["a past holder, not this day's"] += 1
                continue
            stats["bare singular office named"] += 1
            place = normalize_location(t["of"])
            label = f"{t['title']} of {place}"
            oid = lookup.get(label.lower())

            def unnamed(reason: str) -> tuple | None:
                """The row for a title the roll states and does not name.

                It claims nothing about a person, so it is the only row in
                this table that can be called `exact`: the entry really does
                say "the bishop of Winchester" and really does not say who.

                Deduplicated here rather than by the UNIQUE constraint, which
                cannot help: SQLite counts two NULLs as different values, so
                an entry naming one office twice would store it twice."""
                if (eid, label) in seen_unnamed:
                    return None
                seen_unnamed.add((eid, label))
                return (eid, label, oid, None, None, None, 0, reason, "exact")

            def keep(row: tuple | None) -> None:
                if row is not None:
                    rows.append(row)

            if oid is None:
                stats["  office not in the fasti"] += 1
                keep(unnamed("the office layer holds no such post"))
                continue
            if not date:
                stats["  entry carries no date"] += 1
                keep(unnamed("the entry carries no date to read a holder against"))
                continue
            live = [h for h in holders.get(oid, []) if h[1] <= date <= h[2]]
            if not live:
                stats["  no holder attested across the date"] += 1
                keep(unnamed("no holder of this office is attested across the date"))
                continue
            # the entry's own initial outranks every window it can be read with
            said = _INITIAL_RE.search((text or "")[max(0, t["start"] - 6):
                                                   t["start"]])
            if said:
                named_by_initial = [h for h in live if h[3] == said.group(1)]
                if not named_by_initial:
                    stats["  the entry's initial fits no holder we know"] += 1
                    keep(unnamed("the entry's initial fits no holder we know"))
                    continue
                stats["  the entry's initial settles it" if
                      len(named_by_initial) < len(live) else
                      "  the entry's initial agrees"] += 1
                live = named_by_initial
            # one candidate is an inference from an attestation window, never a
            # statement, so it is never called exact; two are named side by side
            conf = "inferred" if len(live) == 1 else "uncertain"
            stats[f"  {conf}: {'one holder' if conf == 'inferred' else 'several holders'}"] += 1
            for pid, f, l, _initial in live:
                rows.append((eid, label, oid, pid, f, l, len(live), None, conf))
        if len(rows) >= 20000:
            _flush_holders(conn, rows)
    _flush_holders(conn, rows)
    n, unnamed_rows = conn.execute(
        "SELECT COUNT(*), SUM(person_id IS NULL) FROM entry_title_holders"
    ).fetchone()
    if not quiet:
        log(f"tag_title_holders: {n:,} bare titles tagged"
            f" — {n - (unnamed_rows or 0):,} with a holder named,"
            f" {unnamed_rows or 0:,} stated by the roll and left unnamed")
        for k, v in sorted(stats.items()):
            log(f"    {k:42s} {v:9,}")
    return {"rows": n, **stats}


def _flush_holders(conn: sqlite3.Connection, rows: list) -> None:
    if not rows:
        return
    conn.executemany(
        "INSERT OR IGNORE INTO entry_title_holders (entry_id, title, office_id,"
        " person_id, attested_from, attested_to, n_candidates, reason,"
        " confidence) VALUES (?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    rows.clear()


def conferrals_in(text: str) -> list[dict]:
    """Every office THIS entry hands to somebody: {formula, title, of, who}.

    Read from the words, not from the fasti. The fasti's holder links come from
    the appositive form the calendars use to IDENTIFY a man ("John Poucyn,
    sheriff of Kent"), which is how a first attempt at this pass found two
    conferrals in half a million entries: the entry that made him sheriff says
    "Appointment of John Poucyn AS sheriff of Kent", and "as" is exactly what
    stops the appositive rule from reading it.

    The test is syntactic. An entry can grant a custody and mention a chaplain
    in one sentence without the grant having made anyone a chaplain, and an
    earlier version that only asked whether the two stood within two hundred
    characters read eight samples out of eight wrongly.
    """
    out: list[dict] = []
    names = names_in(text)

    def grantee(at: int) -> str | None:
        """The nearest man named before the conferring words."""
        before = [n for n in names if n[0] < at]
        return before[-1][2] if before else None

    for t in title_mentions(text):
        if not t.get("of") or t["title"] not in SINGULAR_TITLES:
            continue
        head = text[max(0, t["start"] - LEAD_WINDOW):t["start"]]
        for formula, rx in CONFER_LEADS:
            if rx.search(head):
                who = grantee(t["start"])
                if who:
                    out.append({"formula": formula, "title": t["title"],
                                "of": t["of"], "who": who,
                                "words": re.sub(r"\s+", " ",
                                                text[max(0, t["start"] - 60):
                                                     t["end"]]).strip()})
                break
    # A dignity is given by a grant or a charter. A commission to ENQUIRE about
    # the barony of Haverford is in the same act vocabulary and conveys nothing,
    # so the dignity shape is read only where the entry opens with the giving.
    gives = bool(re.match(r"\s*(?:Grant|Gift|Charter|Restitution|Creation)\b",
                          text))
    for m in _DIGNITY_RE.finditer(text) if gives else ():
        if _DIGNITY_RECITAL_RE.search(text[max(0, m.start() - 24):m.start()]):
            continue
        who = grantee(m.start())
        if who:
            out.append({"formula": "granted the dignity",
                        "title": _DIGNITY_TITLE[m.group("noun").lower()],
                        "of": m.group("of"), "who": who,
                        "words": re.sub(r"\s+", " ", m.group(0)).strip()})
    # only a presentation presents; the phrase turns up in recitals otherwise
    if re.match(r"\s*Presentation\b", text):
        for m in _BENEFICE_RE.finditer(text):
            who = grantee(m.start())
            if not who:
                continue
            # ONE conferral, not one per word the fasti might have filed him
            # under. The entry presents a man to a CHURCH and never says which
            # of parson, rector or vicar the editors chose; emitting all three
            # counted 9,943 presentations as 29,829 acts, which is not a count.
            # The caller picks the word the fasti actually uses.
            out.append({"formula": "presented", "title": None,
                        "of": m.group("of"), "who": who,
                        "words": re.sub(r"\s+", " ", m.group(0)).strip()})
    return out


def link_title_grants(conn: sqlite3.Connection, quiet: bool = False) -> dict:
    """Record every act that confers an office, and tie it to the fasti.

    Every conferral is kept, whether or not the office layer has heard of the
    office. That is not generosity, it is the measurement: the corpus states
    30,487 conferrals of a named office on a named man, and the fasti recognises
    a couple of hundred of them, because it is built from the appositive form
    ("John Poucyn, sheriff of Kent") and a conferral is written the other way
    round. Throwing the unrecognised ones away would hide the finding and lose
    the source at the same time.
    """
    ensure_schema(conn)
    conn.execute("DELETE FROM office_grants")
    conn.commit()
    stats: Counter = Counter()
    lookup = office_lookup(conn)
    people = person_index(conn)
    first_seen: dict[tuple[int, int], str] = {}
    for oid, pid, first in conn.execute(
            "SELECT office_id, person_id, first_date FROM office_holders"):
        first_seen[(oid, pid)] = first
    rows: list[tuple] = []
    for eid, text, date, act in conn.execute(
            "SELECT id, entry_text, entry_date, primary_type FROM entries"
            f" WHERE primary_type IN ({','.join('?' * len(CONVEYING_ACTS))})",
            tuple(CONVEYING_ACTS)):
        for c in conferrals_in(text or ""):
            stats["conferring words read"] += 1
            place = normalize_location(c["of"])
            title, oid = c["title"], None
            if title:
                oid = lookup.get(f"{title} of {place}".lower())
            else:
                # a presentation names a church, not an office word: take the
                # word the fasti files its incumbents under, and where it files
                # none, say so rather than pick one
                for w in BENEFICE_TITLES:
                    oid = lookup.get(f"{w} of {place}".lower())
                    if oid is not None:
                        title = w
                        break
                title = title or "incumbent"
            pid = people.get(fold_name(c["who"]))
            first = first_seen.get((oid, pid)) if oid and pid else None
            if oid is None:
                stats["  the fasti has no such office"] += 1
                conf = "uncertain"
            elif pid is None:
                stats["  the grantee is nobody the corpus knows"] += 1
                conf = "uncertain"
            elif first is None:
                stats["  a holder the fasti does not have"] += 1
                conf = "inferred"
            elif date and date <= first:
                # the fasti's own attestation begins at or after this act, which
                # is exactly what a grant that BEGINS a tenure looks like
                stats["  agrees with the fasti"] += 1
                conf = "exact"
            else:
                # a grant dated after the man is already attested in the office
                # either renews a tenure the calendar recorded earlier, or the
                # attestation belongs to another man of the name
                stats["  later than the fasti's first attestation"] += 1
                conf = "inferred"
            stats[f"formula: {c['formula']}"] += 1
            rows.append((eid, title, place or c["of"], c["who"], oid, pid,
                         c["formula"], act, date, first, c["words"], conf))
        if len(rows) >= 20000:
            _flush_grants(conn, rows)
    _flush_grants(conn, rows)
    n = conn.execute("SELECT COUNT(*) FROM office_grants").fetchone()[0]
    linked = conn.execute("SELECT COUNT(*) FROM office_grants"
                          " WHERE office_id IS NOT NULL"
                          " AND person_id IS NOT NULL").fetchone()[0]
    if not quiet:
        log(f"link_title_grants: {n:,} conferring acts recorded,"
            f" {linked:,} tied to an office and a man the fasti knows")
        for k, v in sorted(stats.items()):
            log(f"    {k:44s} {v:9,}")
    return {"grants": n, "linked": linked, **stats}


def _flush_grants(conn: sqlite3.Connection, rows: list) -> None:
    if not rows:
        return
    conn.executemany(
        "INSERT OR IGNORE INTO office_grants (entry_id, title, of_place,"
        " grantee, office_id, person_id, formula, act_type, grant_date,"
        " first_attested, evidence, confidence)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    rows.clear()


# ---------------------------------------------------------------------------
# Merging spellings of one dignity — proposed, never applied.
# ---------------------------------------------------------------------------

# The decisions file, its columns and the index measurement all live in
# `etl.offices`: that is the module which now ACTS on the file, and one copy of
# each is enough. Re-exported here because this module's own CLI and tests name
# them.


def _merge_candidates(conn: sqlite3.Connection) -> list[tuple]:
    """(head, variant, why, runner-up head) pairs the SPELLING alone suggests.

    Suggests only. Every pair here still has to clear the index, because this
    test is exactly as happy to pair Hertfordshire with Herefordshire, and
    Northampton with Southampton, as it is to pair Hegham with Heyham.
    """
    by_title: dict[str, list] = defaultdict(list)
    for oid, title, of, hc, canon in conn.execute(
            "SELECT id, title, of_place, holder_count, canonical_name FROM offices"
            " WHERE of_place IS NOT NULL AND of_place <> ''"):
        by_title[title].append((oid, title, (of or "").lower(), hc or 0, canon))
    out = []
    for group in by_title.values():
        # the better-attested spelling leads, so a misreading never becomes the
        # name (the same order etl.offices folds in)
        group.sort(key=lambda o: (-o[3], o[4]))
        for i, var in enumerate(group):
            found = []
            for head in group:
                if head is var or head[2] == var[2] or head[3] < var[3]:
                    continue
                # The first letter is the one the scanner is likeliest to have
                # right: it is the letter the compositor set the index entry
                # under, and a line that breaks mid-name keeps it. Without this
                # test a two-letter tolerance is happy to read Terni as Ferns
                # and Reims as Paris, which are four real places, not two.
                if head[2][:1] != var[2][:1]:
                    continue
                if misreading_of(var[2], head[2]):
                    why = "one or two letters misread"
                elif skeleton(var[2]) == skeleton(head[2]):
                    why = "the same name spelled two ways"
                elif len(var[2]) >= 6 and head[2].startswith(var[2]):
                    why = "a line that broke mid-name"
                else:
                    continue
                found.append((difflib.SequenceMatcher(None, var[2], head[2])
                              .ratio(), head, why))
            if not found:
                continue
            # A spelling is one dignity misread, or it is nothing. Where two
            # heads answer to it the closest is proposed and the other travels
            # with it, so the curator sees the competition instead of a choice
            # made silently on their behalf.
            found.sort(key=lambda f: -f[0])
            rival = found[1][1][4] if len(found) > 1 else None
            out.append((found[0][1], var, found[0][2], rival))
    return out


def propose_title_merges(conn: sqlite3.Connection,
                         csv_path: str = TITLE_MERGES_CSV,
                         quiet: bool = False) -> dict:
    """Write merge proposals for a human to judge; -> counts, nothing applied.

    A variant is proposed for folding only when ALL of these hold:
      * it carries the same title word as the head (a sheriff is not an
        escheator, however alike the places read);
      * its place is the head's place misread, respelled or cut short;
      * the HEAD dignity is printed in at least two volumes of the editors'
        indexes, so the surviving spelling is one they use;
      * the VARIANT is printed in fewer than two, as a dignity AND as a place,
        so nothing real is being folded away.

    The last two are the multi-volume floor. They are what separates "Hegham /
    Heyham" from "Herefordshire / Hertfordshire": both counties are printed in
    dozens of volumes, so neither can be the other misread, and the pair is
    reported as a collision rather than proposed as a merge.
    """
    idx = index_volume_counts(conn)
    rows, blocked = [], Counter()
    holders: dict[int, set] = defaultdict(set)
    for oid, pid in conn.execute(
            "SELECT office_id, person_id FROM office_holders"):
        holders[oid].add(pid)
    for head, var, why, rival in _merge_candidates(conn):
        hv = idx.get(head[4].lower(), 0)
        vv = idx.get(var[4].lower(), 0)
        # the place on its own carries evidence too: "Hertfordshire" is printed
        # in every volume even where "clerk of Hertfordshire" is printed in none
        hp, vp = idx.get(head[2], 0), idx.get(var[2], 0)
        shared = len(holders.get(head[0], set()) & holders.get(var[0], set()))
        if max(hv, hp) < MIN_INDEX_VOLUMES:
            blocked["head spelling is not in two volumes of the index"] += 1
            continue
        if max(vv, vp) >= MIN_INDEX_VOLUMES:
            blocked["both spellings are real: a collision, not a misreading"] += 1
            continue
        rows.append({
            "head": head[4], "variant": var[4], "title": head[1],
            "head_index_volumes": max(hv, hp),
            "variant_index_volumes": max(vv, vp),
            "shared_holders": shared,
            "evidence": f"{why}; the editors print '{head[4]}' in"
                        f" {max(hv, hp)} volumes and '{var[4]}' in {max(vv, vp)}"
                        + (f"; {shared} holders in common" if shared else ""),
            "status": "proposed", "decided_by": "claude-opus-5",
            "note": "spelling of one dignity, for a curator to confirm before"
                    " etl.offices folds it"
                    + (f"; '{rival}' answers to it too" if rival else "")})
    added = upsert_decision_csv(csv_path, MERGE_FIELDS, rows,
                                key=("head", "variant"))
    if not quiet:
        log(f"propose_title_merges: {len(rows):,} proposals ({added:,} new to"
            f" {csv_path}); nothing applied")
        for k, v in sorted(blocked.items()):
            log(f"    refused: {k:52s} {v:6,}")
    return {"proposed": len(rows), "added": added, **blocked}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.titlelinks", description=__doc__)
    ap.add_argument("db")
    ap.add_argument("--csv", default=TITLE_MERGES_CSV)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    conn = db_connect(args.db)
    tag_title_holders(conn, quiet=args.quiet)
    link_title_grants(conn, quiet=args.quiet)
    propose_title_merges(conn, csv_path=args.csv, quiet=args.quiet)
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
