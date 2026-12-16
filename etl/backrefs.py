"""What the calendar's shorthand points at: "the said", "the same", "the aforesaid".

The editors wrote for a reader with the previous entry in front of him. "The
same Joan acknowledges that she owes to Isabella, 100 marks; to be levied as
aforesaid" names nobody: Joan's surname and the terms of her bond are both in
an entry printed above it. Split into records and served one at a time, that
sentence strands the reader exactly as the corpus found it.

`etl.likelinks` already answers the strongest form of this at ENTRY level: a
whole entry that opens "The like of X" repeats a whole earlier grant, and the
entry page links both ways. This pass works one level finer, at the MENTION
level, so the phrase can be glossed where it stands.

Only references that STRAND the reader get a row. "The said John de Grey"
names its man and needs no help; "the said John" does not, and that is the one
worth resolving. Likewise "the said earl of Gloucester" states its dignity
while "the said earl" leaves it in the entry above.

What is deliberately NOT resolved: "the same manor", "the same county", "the
same day", "the same sum". These are the commonest back-references in the
corpus by a wide margin, and each points at a thing the SAME entry has already
described, so the reader has it. Naming what "the same" is would mean guessing
which noun phrase the clerk meant, and a guess is not a resolution.

Nor is anything resolved out of reach. A reference is answered from its own
entry wherever it can be, and from an earlier one only when it stands at the
opening of its own, which is what makes an entry a continuation rather than a
record that introduces its own people. Reading twelve resolutions before that
rule and twelve after is what settled it: seven of the first twelve were
wrong, and every wrong one had reached out of a long entry that had named its
man already, in some shape the name scan could not see.

Derived and idempotent: the table is rebuilt from the entry text each run, and
entry text, slugs and printed order never change.

Usage: python3 -m etl.backrefs DB
"""
from __future__ import annotations

import argparse
import re
import sqlite3
import sys
from collections import Counter, deque

from etl.db import connect as db_connect
from etl.forenames import forename_key, is_forename
from etl.relations import NAME, TITLE_WORDS, title_mentions

# How the calendars write a back-reference. "foresaid" is the scanned form of
# "aforesaid" often enough to be worth its own alternative. The determiner and
# the pointing word are read case-insensitively (they are capitalised when the
# entry opens with them) while the head keeps its case, because that is what
# tells a forename from a common noun.
# `next` is captured only across plain whitespace, so a full stop or a comma
# after the head ends the phrase: "the said John. Grant to …" names one man and
# then starts a new sentence, and reading the sentence's first word as his
# surname would silently hide the reference we came for.
_ANAPHOR_RE = re.compile(
    r"\b(?:(?i:the)\s+)?(?P<word>(?i:said|same|aforesaid|foresaid))\s+"
    r"(?P<head>[A-Za-z][A-Za-z'’-]*)(?:\s+(?P<next>[A-Za-z'’-]+))?")

# A full personal name, shared with the relation extractor so the two passes
# cannot disagree about where a name begins and ends.
_FULL_NAME_RE = re.compile(NAME)

# Two shapes the shared pattern does not reach, both common enough that missing
# them was sending references past their own entry to answer with a stranger:
#
#   "William la Zouche"  — the shared particle list carries "de la" and "le"
#       but not a bare "la". That looks like a gap in etl.nameparts rather than
#       a decision, but that list is read by the person builder and the index
#       parser too, so it is widened HERE and raised there.
#   "Thomas son of Ralph de Normanvill" — a patronymic, where the shared
#       pattern stops at the forename. The lookahead is what lets the scan find
#       the inner man as well as the outer one in "Nicholas son of Robert son
#       of Nicholas de Orston".
#
# Both keep the same rule as the shared scan: the name must identify someone,
# so a parent named by forename alone cannot make a usable label.
_PATRONYMIC_RE = re.compile(
    rf"\b([A-Z][a-z]+)\s+(?P<rel>son|daughter)\s+of\s+(?=(?P<parent>{NAME}))")

# Words that may follow a bare forename and still leave it bare: a particle
# starts a surname ("the said John de Grey" is self-naming), so anything the
# particle list contains means the reference names its man.
_SURNAME_NEXT_RE = re.compile(
    r"^(?:de|del|le|la|atte|fitz|du|of|son|the)$", re.I)

_TITLE_WORDS = frozenset(TITLE_WORDS)

# "John Wadham son and heir of Elizabeth Wadham sister of the said Elizabeth":
# the words between a candidate and the phrase say the candidate is a DIFFERENT
# person of the same name, so she cannot be the answer. Without this guard the
# nearest-preceding rule makes people their own sisters, confidently. (The
# kinship extractor guards the mirror image of this, "X son of X".)
_KIN_BRIDGE_RE = re.compile(
    r"^[\s,]*(?:(?:is|was|are|were|being)\s+)?(?:the\s+)?"
    r"(?:son|daughter|sister|brother|wife|husband|widow|heir"
    r"|mother|father|kinsman|kinswoman|nephew|niece|cousin)s?"
    r"(?:\s+and\s+heir(?:ess)?)?\s+of\s*$", re.I)

# How far back a reference may reach. The calendars' shorthand is local: it
# assumes the entry above, or the short run of entries the clerk was copying
# through. Reaching further would let any forename in the volume answer for
# any other, which is how a resolution stops being evidence and becomes a
# guess. Five is the length of the longest recognisance runs sampled.
LOOKBACK_ENTRIES = 5

# A reference reaches into an EARLIER entry only when it stands at the opening
# of its own. An entry that begins "The same Joan acknowledges" is a
# continuation of the entry above and cannot be read without it; an entry that
# says "the said Joan" four hundred characters into an inquisition has
# introduced her itself, in a shape the name scan may or may not have caught,
# and reading past that introduction to answer from a neighbour is how a
# resolution becomes a stranger's name.
#
# This is measured, not assumed. Of twelve cross-entry readings sampled at
# random before the rule, seven were wrong, and every wrong one sat deep inside
# a long entry while every right one sat near the top.
CROSS_ENTRY_HEAD = 120

# The three words the corpus already uses for how far a claim can be trusted
# (entries.date_confidence, web/searchlib.CONF_CODES). Here:
#   exact     the SAME entry names exactly one person the reference can mean
#   inferred  an earlier entry names exactly one, and the reader was expected
#             to have it in front of him
#   uncertain more than one candidate answers to the words; the nearest is
#             named and the others are kept beside it
CONFIDENCE = ("exact", "inferred", "uncertain")


def _clause(text: str, start: int, end: int, pad: int = 60) -> str:
    """The antecedent's own words, so the resolution can be read and checked
    rather than merely asserted (the same courtesy relations_in pays)."""
    lo = max(0, start - pad // 2)
    hi = min(len(text), end + pad)
    return re.sub(r"\s+", " ", text[lo:hi]).strip()


def names_in(text: str) -> list[tuple[int, str, str, int]]:
    """(start, forename key, full name, end) for every fully named person.

    A forename alone cannot answer a back-reference — "the said John" resolved
    to "John" tells the reader nothing he did not have — so only names carrying
    a surname are collected.
    """
    out = []
    pos = 0
    while pos < len(text):
        m = _FULL_NAME_RE.search(text, pos)
        if not m:
            break
        whole = m.group(0)
        fore = whole.split(None, 1)[0]
        if " " in whole and is_forename(fore):
            out.append((m.start(), forename_key(fore),
                        re.sub(r"\s+", " ", whole).strip(), m.end()))
            pos = m.end()
        else:
            # A capitalised word that is not a forename otherwise swallows the
            # name standing behind it: the shared pattern reads "Presentation
            # of Robert" as one name (because "of" is a particle), throws it
            # away as noise, and Robert de Rissheton is never seen at all. So
            # the scan resumes just past the offending word rather than past
            # the whole match.
            pos = m.start() + len(fore)
    for m in _PATRONYMIC_RE.finditer(text):
        parent = re.sub(r"\s+", " ", m.group("parent")).strip()
        if " " not in parent or not is_forename(m.group(1)):
            continue          # "Nicholas son of Robert" identifies nobody
        out.append((m.start(), forename_key(m.group(1)),
                    f"{m.group(1)} {m.group('rel')} of {parent}",
                    m.start() + len(m.group(1))))
    out.sort(key=lambda n: n[0])
    return out


def titles_at(text: str) -> list[tuple[int, str, str, int]]:
    """(start, title word, full dignity, end) for every dignity said in full.

    Shaped like `names_in` on purpose: a back-reference is resolved the same
    way whether the words point at a man or at his dignity, so one resolver
    serves both. The man behind the dignity is not carried here; the quoted
    evidence names him where the entry does, and putting a holder to a title
    on a date is `entry_title_holders`' job, with its own evidence.

    Only dignities that state a place are collected: "the said earl" is
    answered by "Gilbert de Clare, earl of Gloucester" and not by a second
    bare "earl", which would leave the reader where he started.

    Two of the extractor's rules read "Gilbert de Clare, earl of Gloucester"
    at once, the second inside the first. That is one dignity said once, so
    the enclosed reading is dropped and the one that also caught the man's
    name survives.
    """
    out = []
    spans: list[tuple[int, int]] = []
    for t in sorted(title_mentions(text), key=lambda t: (t["start"], -t["end"])):
        if not t.get("of"):
            continue
        if any(s <= t["start"] and t["end"] <= e for s, e in spans):
            continue
        spans.append((t["start"], t["end"]))
        out.append((t["start"], t["title"], f"{t['title']} of {t['of']}",
                    t["end"]))
    return out


def anaphors_in(text: str) -> list[dict]:
    """Every back-reference in one entry that leaves the reader stranded.

    Returns {start, end, surface, kind, head} dicts, kind being "person" or
    "title". Pure and deterministic, so the shapes can be pinned in tests
    against real calendar phrasings.
    """
    out: list[dict] = []
    for m in _ANAPHOR_RE.finditer(text):
        head = m.group("head")
        low = head.lower()
        nxt = m.group("next") or ""
        if low in _TITLE_WORDS:
            # "the said earl of Gloucester" states its own dignity
            if nxt.lower() == "of":
                continue
            kind = "title"
        elif head[:1].isupper() and is_forename(head):
            # "the said John de Grey" / "the said John Poucyn" names its man
            if nxt and (nxt[:1].isupper() or _SURNAME_NEXT_RE.match(nxt)):
                continue
            kind = "person"
        else:
            continue          # "the same manor", "the said sum": a thing, not a person
        end = m.end("head")
        out.append({"start": m.start(), "end": end, "kind": kind, "head": head,
                    "surface": re.sub(r"\s+", " ", text[m.start():end]).strip()})
    return out


def _pick(cands: list[tuple[int, str, str, int]]) -> tuple[str, list[str], int]:
    """(nearest name, the other names it could equally be, its position).

    Nearest-preceding is the reading a clerk expected, but when two men of the
    name stand before the phrase it is a reading and not a fact, so the losers
    travel with the answer instead of being dropped.
    """
    cands = sorted(cands, key=lambda c: c[0])
    nearest = cands[-1]
    others = [c[2] for c in cands[:-1] if c[2] != nearest[2]]
    return nearest[2], sorted(set(others)), nearest[0]


def _candidates(cands: list, text: str, at: int) -> list:
    """Candidates before `at` that the sentence has not already ruled out."""
    out = []
    for c in cands:
        if c[0] >= at:
            continue
        # only a short bridge can be a kin phrase; a long one is ordinary prose
        if at - c[3] <= 40 and _KIN_BRIDGE_RE.match(text[c[3]:at]):
            continue
        out.append(c)
    return out


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        "CREATE TABLE IF NOT EXISTS entry_backrefs ("
        " id INTEGER PRIMARY KEY,"
        " entry_id INTEGER NOT NULL,"
        " char_start INTEGER NOT NULL, char_end INTEGER NOT NULL,"
        " surface TEXT NOT NULL,"          # "the said John"
        " kind TEXT NOT NULL,"             # person | title
        " head TEXT NOT NULL,"             # John | earl
        " resolved_name TEXT,"             # John de Grey | earl of Gloucester
        " source_entry_id INTEGER,"        # the entry it was read FROM
        " source_start INTEGER,"
        " evidence TEXT,"                  # the antecedent's own words
        " alternatives TEXT,"              # the others it could equally be
        f" confidence TEXT NOT NULL CHECK (confidence IN {CONFIDENCE!r}),"
        " UNIQUE (entry_id, char_start));"
        "CREATE INDEX IF NOT EXISTS ix_backrefs_entry ON entry_backrefs(entry_id);"
        "CREATE INDEX IF NOT EXISTS ix_backrefs_source"
        " ON entry_backrefs(source_entry_id);")
    conn.commit()


def resolve_backrefs(conn: sqlite3.Connection, quiet: bool = False,
                     lookback: int = LOOKBACK_ENTRIES) -> dict:
    """Resolve every stranding back-reference against the entries around it."""
    ensure_schema(conn)
    conn.execute("DELETE FROM entry_backrefs")
    conn.commit()
    stats: Counter = Counter()
    rows: list[tuple] = []
    # the entries a clerk assumed at the reader's elbow, newest last
    recent: deque = deque(maxlen=lookback)
    last_vol = None
    for eid, vol, text in conn.execute(
            "SELECT id, volume_id, entry_text FROM entries"
            " ORDER BY volume_id, entry_order, id"):
        text = text or ""
        if vol != last_vol:
            recent.clear()          # a reference never reaches across a volume
            last_vol = vol
        # every entry is a candidate antecedent for the ones after it, so the
        # names and dignities are read whether or not this entry asks a question
        here_names = names_in(text)
        here_titles = titles_at(text)
        for a in anaphors_in(text):
            stats[a["kind"]] += 1
            # a person answers to a forename, a dignity to its title word; the
            # search is otherwise identical, so one key does for both
            want = (forename_key(a["head"]) if a["kind"] == "person"
                    else a["head"].lower())
            pool = here_names if a["kind"] == "person" else here_titles
            mine = _candidates([c for c in pool if c[1] == want], text, a["start"])
            if mine:
                name, others, pos = _pick(mine)
                conf = "exact" if not others else "uncertain"
                rows.append((eid, a["start"], a["end"], a["surface"], a["kind"],
                             a["head"], name, eid, pos,
                             _clause(text, pos, pos + len(name)),
                             "; ".join(others) or None, conf))
                stats[f"{a['kind']}:{conf}:same entry"] += 1
                continue
            # nothing here: the reader was expected to have the entries above,
            # but only an entry that OPENS with the reference is asking him to
            if a["start"] > CROSS_ENTRY_HEAD:
                stats[f"{a['kind']}:unresolved (deep in its own entry)"] += 1
                continue
            hit = None
            for back, (peid, ptext, pnames, ptitles) in enumerate(
                    reversed(recent), start=1):
                prev = pnames if a["kind"] == "person" else ptitles
                # the kin guard is a reading of ONE sentence, so it has nothing
                # to say about a name standing in an earlier entry
                cands = [c for c in prev if c[1] == want]
                if cands:
                    hit = (back, peid, ptext, cands)
                    break
            if hit is None:
                stats[f"{a['kind']}:unresolved"] += 1
                continue
            back, peid, ptext, cands = hit
            name, others, pos = _pick(cands)
            conf = "inferred" if not others else "uncertain"
            rows.append((eid, a["start"], a["end"], a["surface"], a["kind"],
                         a["head"], name, peid, pos,
                         _clause(ptext, pos, pos + len(name)),
                         "; ".join(others) or None, conf))
            stats[f"{a['kind']}:{conf}:{back} back"] += 1
        recent.append((eid, text, here_names, here_titles))
        if len(rows) >= 20000:
            _flush(conn, rows)
    _flush(conn, rows)
    conn.commit()
    resolved = conn.execute("SELECT COUNT(*) FROM entry_backrefs").fetchone()[0]
    if not quiet:
        print(f"resolve_backrefs: {resolved:,} stranding back-references"
              f" resolved", file=sys.stderr)
        for k, v in sorted(stats.items()):
            print(f"    {k:38s} {v:9,}", file=sys.stderr)
    return {"resolved": resolved, **stats}


def _flush(conn: sqlite3.Connection, rows: list) -> None:
    if not rows:
        return
    conn.executemany(
        "INSERT OR REPLACE INTO entry_backrefs (entry_id, char_start, char_end,"
        " surface, kind, head, resolved_name, source_entry_id, source_start,"
        " evidence, alternatives, confidence)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    rows.clear()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.backrefs", description=__doc__)
    ap.add_argument("db")
    ap.add_argument("--lookback", type=int, default=LOOKBACK_ENTRIES)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    conn = db_connect(args.db)
    resolve_backrefs(conn, quiet=args.quiet, lookback=args.lookback)
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
