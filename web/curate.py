"""The disposing half of "machine proposes, human disposes".

Every pass that makes a judgement writes a CSV under ``data/aalt/`` carrying
``status`` and ``decided_by``. A machine row says ``proposed`` and nothing acts
until a human writes ``confirmed``. The proposing half is well served; until
now the only way to dispose of a proposal was to open the CSV in a spreadsheet,
so several thousand rows sat undecided.

This module is the reading half of a review tool: it knows what each file
means, what a decision on it DOES (and where it does nothing, says so), which
rows may honestly be ruled on together, and how to write a decision back
without breaking the file's contract. The pages live in web/app.py.

Three rules it will not bend:

1. **Evidence, not the row.** Every one of these files carries its evidence in
   a column: the entries a claim came from, the printed index line, the volumes
   that attest it. A spec says which columns those are and what they are
   references TO, so the page can show the evidence and link the entries.

2. **A group is one proposition.** 3,794 houses cannot be ruled one at a time,
   so rows are grouped by the rule that made them alike. A group may be ruled
   in one action only where a SINGLE proposition settles all of it ("a house
   the printed volume indexes name is a house"). Where each row needs its own
   judgement (is this index line really two men?) the group says so and the
   button is not offered. `Bulk.refusal` carries that sentence.

3. **Say what a decision does.** Some of these files have an applier and some
   do not, and two invert the usual gate: `latin_heads.csv` acts on every row
   that is not rejected, so a machine proposal there is ALREADY in force and
   rejection is the only lever. A page that let the owner confirm rows
   expecting an effect that never comes would be worse than no page.

Writing back uses ``etl.io.upsert_decision_csv``, the one writer of this
format. That function is deliberately append-only (its whole purpose is that a
rerun cannot overwrite a curator), so it cannot express "change this existing
row"; what it CAN do is write a whole set of rows to a path that does not exist
yet, with the file's field widening and its atomic write. So a decision is
applied in memory to rows read fresh off disk, written through it to a
neighbouring path, and moved into place. There is still one writer.
"""
from __future__ import annotations

import contextlib
import csv
import fcntl
import functools
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from etl.io import ACTED, CONFIRMED, PROPOSED, REJECTED, upsert_decision_csv
from etl.urls import ia_details

REPO_ROOT = Path(__file__).resolve().parent.parent
# PROPOSED / ACTED / CONFIRMED / REJECTED are `etl.io`'s, so the writer of
# these files and the page that reads them cannot drift apart. ACTED is a
# decision a pass measured and took, and it is deliberately NOT open: this
# queue is for the rows a person has to settle, and it had grown to 40,361 by
# counting every proposal anything had ever made as one of them.
#
# `scan_duplicates.csv` overrides the accept word: the pass that reads it acts
# on `connect` and refuses everything else, including `confirmed`, so writing
# "confirmed" there would look like a decision and do nothing.
_STATUS_VOCAB = (PROPOSED, ACTED, CONFIRMED, REJECTED)


def decisions_dir() -> Path:
    """Where the decision files live. ROLLS_AALT_DIR overrides, for tests."""
    env = os.environ.get("ROLLS_AALT_DIR", "").strip()
    return Path(env) if env else REPO_ROOT / "data" / "aalt"


# ---------------------------------------------------------------- reading ---

@functools.lru_cache(maxsize=64)
def _read_cached(path: str, stamp: tuple) -> tuple:
    with open(path, encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        rows = tuple(dict(x) for x in r)
        return tuple(r.fieldnames or ()), rows


def _stamp(path: str) -> tuple | None:
    """Size and mtime: the cache key, so an agent appending to the file mid
    session is picked up on the next request rather than an hour later."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def read_rows(path: str) -> tuple[list[str], list[dict]]:
    stamp = _stamp(path)
    if stamp is None:
        return [], []
    fields, rows = _read_cached(path, stamp)
    return list(fields), [dict(r) for r in rows]


def read_fresh(path: str) -> tuple[list[str], list[dict]]:
    """Straight off disk, no cache. What a write must start from."""
    if not os.path.exists(path):
        return [], []
    with open(path, encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        rows = [dict(x) for x in r]
        return list(r.fieldnames or []), rows


def keyof(row: dict, key) -> tuple:
    """A row's identity, normalized exactly as upsert_decision_csv does it."""
    cols = (key,) if isinstance(key, str) else tuple(key)
    return tuple((row.get(k) or "").strip().lower() for k in cols)


# spelled as escapes so this file does not trip the house style guard
_EM, _EN = "\u2014", "\u2013"


def plain(value) -> str:
    """A cell as the house style sets it: no en-dash, no em-dash.

    Thirty-odd passes write these files and several of them reach for a dash,
    so 597 cells across four files carry one today. The guard in
    web/tests/test_no_dashes.py cannot see data/, and rewriting a curator's
    evidence to satisfy a style rule would be the wrong repair. Normalising
    once, here, at the moment of display, keeps the rule true of the page
    without touching a byte of the record: a break becomes a comma and a
    range becomes the word.
    """
    s = str(value or "")
    if _EM in s:
        s = s.replace(f" {_EM} ", ", ").replace(_EM, ", ")
    if _EN in s:
        s = s.replace(f" {_EN} ", " to ").replace(_EN, " to ")
    return s.replace("  ", " ")


def _int(value) -> int:
    """A CSV cell as a whole number. Blank or non-numeric reads as zero,
    never an exception: these are machine-written counts, and a parse
    failure is a fact about the file, not a reason to break the page."""
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return 0


def _sum_list(value) -> int:
    """A whitespace-separated list of numbers, summed.
    place_fold_conflicts.csv packs one entry count per claimant into a
    single cell this way (claimants themselves are '|'-separated; their
    counts are not, so this splits on plain whitespace)."""
    return sum(_int(x) for x in (value or "").split())


def status_of(row: dict) -> str:
    return (row.get("status") or "").strip().lower() or PROPOSED


def is_open(row: dict) -> bool:
    """Still waiting on a person.

    ACTED is not open. A pass that measured a row settled and recorded why has
    taken it off the queue on purpose; a curator can still find it, and reject
    it, on the file's own page under its status."""
    return status_of(row) == PROPOSED


# ---------------------------------------------------------------- writing ---

@contextlib.contextmanager
def _locked(path: str):
    """Serialize one decision file's read-modify-write, across threads AND
    across worker processes (uvicorn --workers>1 starts several).

    decide() reads the file, mutates the target rows in memory, and replaces
    the whole file with that snapshot. Nothing made that sequence atomic on
    its own: two decisions landing close together (two browser tabs, a
    double click before the page navigates away, two of uvicorn's workers
    each handling one request) could both start from the same snapshot, and
    whichever finished writing LAST would win whole, silently reverting the
    other's decision back to 'proposed'. That is exactly the curator ruling
    this project cannot afford to lose (etl.io.upsert_decision_csv exists so
    a machine rerun can never do this; nothing was stopping a second human
    action from doing it instead).

    flock() on a neighbour lock file closes the window: it blocks a second
    decide() on the same path until the first has fully read, mutated and
    written, so the second always starts from what the first left rather
    than from a stale copy of it. flock is advisory and scoped to the open
    file description, which is what makes it serialize both threads and
    separate processes on one machine; it never touches the CSV's own bytes,
    so nothing that only reads these files needs to know it exists.
    """
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path + ".lock", "a+") as lockfile:
        fcntl.flock(lockfile, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lockfile, fcntl.LOCK_UN)


def decide(spec, keys, status: str, by: str, note: str = "",
           only_open: bool = True) -> tuple[int, int]:
    """Write a decision back. -> (rows changed, rows left alone).

    Reads the file FRESH, so rows an agent appended since the page was rendered
    are carried through untouched rather than clobbered by a stale snapshot.
    `only_open` protects rows a human already ruled on: a bulk action never
    reverses an existing decision, which is the same protection the file's
    contract gives against a machine rerun. The whole read-modify-write runs
    inside `_locked`, which gives that same protection against a SECOND
    decide() call landing on this file while this one is still in flight.
    """
    path = str(spec.path())
    with _locked(path):
        fields, rows = read_fresh(path)
        if not rows:
            return 0, 0
        for col in ("status", "decided_by", "note"):
            if col not in fields:
                fields.append(col)          # widen an older, narrower file
        want = {tuple(k) for k in keys}
        changed = skipped = 0
        for r in rows:
            if keyof(r, spec.key) not in want:
                continue
            if only_open and not is_open(r):
                skipped += 1
                continue
            r["status"] = status
            r["decided_by"] = by
            if note:
                old = (r.get("note") or "").strip()
                # the machine's note is its evidence; a curator's note is
                # added to it, never over it
                r["note"] = f"{old}; {note}" if old else note
            changed += 1
        if changed:
            tmp = path + ".curate"
            if os.path.exists(tmp):
                os.remove(tmp)           # a crashed earlier write must not merge
            try:
                upsert_decision_csv(tmp, fields, rows, spec.key)
                os.replace(tmp, path)
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)
        return changed, skipped


# ----------------------------------------------------------------- shapes ---

@dataclass(frozen=True)
class Bulk:
    """Whether one action may honestly cover a whole group, and why."""
    accept: str = ""      # the ONE proposition a reviewer agrees to, or ""
    reject: str = ""      # the one proposition for the other direction
    refusal: str = ""     # why bulk is not offered, when it is not

    @property
    def any(self) -> bool:
        return bool(self.accept or self.reject)


NO_BULK = Bulk()


@dataclass(frozen=True)
class Spec:
    name: str                 # url segment
    filename: str
    title: str
    what: str                 # what one row claims, in the reviewer's words
    key: tuple                # the identity columns, as the writer keys them
    subject: Callable         # row -> the headline for this row
    facts: tuple = ()         # ((label, column), ...) shown as a fact list
    quotes: tuple = ()        # ((label, column), ...) shown as quoted evidence
    refs: Callable = lambda r: []          # row -> [{kind, key, label}]
    group_of: Callable = lambda r: ("all", "every row")   # row -> (gid, label)
    judge: Callable = lambda gid, rows: NO_BULK
    accept_status: str = CONFIRMED
    reject_status: str = REJECTED
    applier: str = ""         # what reads a decision, in one sentence
    acts: str = ""            # what a decision DOES, in one sentence
    inert: bool = False       # True when nothing acts on this file at all
    tier_col: str = ""        # the column holding this file's own tier word
    group_head: str = "Grouped by"
    # A row's weight, measured from the corpus, never a machine confidence
    # score: how many entries, mentions or attestations a decision here
    # touches. Used to put the consequential rows first instead of leaving
    # them in whatever order they were written. impact_label == "" means
    # this file carries no honest number to give: nothing is fabricated to
    # fill the column, and its rows keep file order.
    impact: Callable = lambda r: 0        # row -> a real corpus-measured count
    impact_label: str = ""                # what that count counts, e.g. "entries"
    # What the two buttons SAY. "Accept" is right where the row makes a claim
    # and accepting means agreeing with it. Three files here are not like
    # that: on place_geocode_disputes.csv the row says a coordinate is wrong
    # and `confirmed` means the coordinate is RIGHT, so a button reading
    # "Accept" would make a curator write the opposite of what they meant.
    # Where a file inverts, it names its own two buttons.
    accept_label: str = "Accept"
    reject_label: str = "Reject"
    # One sentence the index page and the file page both carry, for a queue
    # worth going to first. Not decoration: it says what confirming buys.
    banner: str = ""
    # Keys this file was keyed by before `key` narrowed. A page drawn before
    # the change posts one of these; `posted_key` reads it by the columns it
    # shares with `key`, so a form left open across the change still lands.
    old_keys: tuple = ()

    def path(self) -> Path:
        return decisions_dir() / self.filename


def posted_key(spec, values) -> tuple | None:
    """The row key a page posted, in the file's current key; None if it is
    no key of this file, current or old (`Spec.old_keys`)."""
    vals = [(v or "").strip().lower() for v in values]
    if len(vals) == len(spec.key):
        return tuple(vals)
    for old in spec.old_keys:
        if len(old) == len(vals) and set(spec.key) <= set(old):
            got = dict(zip(old, vals))
            return tuple(got[c] for c in spec.key)
    return None


# --------------------------------------------------------- evidence: refs ---
# A reference is a thing on this site the row's evidence points at. The page
# links it only when the served corpus really has it: these files were built
# against a corpus build, and the site may be serving another, so a link that
# is not checked is a 404 dressed as evidence.

def entry_refs(row, col="example_entries", label="Example entries"):
    return [{"kind": "entry", "key": s, "label": s}
            for s in (row.get(col) or "").split()]


def _one(kind, key, label=None):
    key = (key or "").strip()
    return [{"kind": kind, "key": key, "label": label or key}] if key else []


# --------------------------------------------------------------- grouping ---

def by_col(col: str, labels: dict | None = None, prefix: str = ""):
    """Group on one column's value, with a sentence for each value."""
    def group(row):
        v = (row.get(col) or "").strip() or "(blank)"
        return v, (labels or {}).get(v, prefix + v)
    return group


def groups_of(spec, rows: list[dict]) -> list[dict]:
    """Every group in the file, with REAL counts, ranked by what deciding it
    is worth: total impact over the group's still-open rows first, open
    count next, so a small group with real stakes is not buried under a
    big group of very little (most files carry no wired impact number, so
    this falls back to the old open-count order for them unchanged)."""
    seen: dict[str, dict] = {}
    for r in rows:
        gid, label = spec.group_of(r)
        g = seen.setdefault(gid, {"gid": gid, "label": label, "rows": [],
                                  "n": 0, "open": 0, "decided": 0,
                                  "impact": 0})
        g["rows"].append(r)
        g["n"] += 1
        if is_open(r):
            g["open"] += 1
            g["impact"] += spec.impact(r)
        else:
            g["decided"] += 1
    out = []
    for g in seen.values():
        g["bulk"] = spec.judge(g["gid"], g["rows"])
        g.pop("rows")
        out.append(g)
    out.sort(key=lambda g: (-g["impact"], -g["open"], -g["n"], g["gid"]))
    return out


def counts(rows: list[dict]) -> dict:
    """Real counts by status, never a sample."""
    out: dict[str, int] = {}
    for r in rows:
        out[status_of(r)] = out.get(status_of(r), 0) + 1
    return out


# ------------------------------------------------------------------ specs ---
# One entry per file. The `applier` and `acts` sentences were checked against
# the code that reads each file, not against its docstring: docs/ARCHITECTURE
# still says county_decisions has no applier, and it has had one since
# etl.countyaudit.apply_decisions landed.

_HOUSE_LABELS = {
    "exact": "the volume indexes name this house",
    "inferred": "not in the indexes, named 10 or more times, place resolved",
    "uncertain": "not in the indexes, and either named fewer than 10 times or"
                 " no place resolved",
}


def _house_judge(gid, rows):
    if gid == "exact":
        return Bulk(
            accept="A house the printed volume indexes name is a religious"
                   " house, and the index is the matching authority this"
                   " project already trusts.",
            reject="None of these index attestations is worth keeping.")
    if gid == "inferred":
        return Bulk(
            reject="Ten mentions and a resolved place are not enough to assert"
                   " a religious house without the indexes.",
            refusal="Accepting these together would be accepting a different"
                    " house each time: the indexes do not name them, so what"
                    " carries each row is its own count and its own place"
                    " match. Open them.")
    return Bulk(
        reject="A name the indexes do not carry, mentioned fewer than 10 times"
               " or with no place resolved, is not enough to assert a house.",
        refusal="Nothing attests these but the machine's own reading of the"
                " entries. There is no one proposition that would accept them"
                " all.")


_GROUP_LABELS = {
    "exact": "named 10 or more times, and its place or county resolved",
    "inferred": "named 10 or more times, no place or county resolved",
    "uncertain": "named fewer than 10 times",
}


def _collective_judge(gid, rows):
    if gid == "exact":
        return Bulk(
            accept="A body the rolls name ten or more times, whose place the"
                   " corpus knows, is a real collective actor.",
            reject="Ten mentions and a known place are not enough.")
    if gid == "inferred":
        return Bulk(
            reject="Ten mentions with no place resolved are not enough to"
                   " assert a collective actor.",
            refusal="These have the mentions but not the place, so what"
                    " decides each one is the wording of its own entries."
                    " Open them.")
    return Bulk(
        reject="Fewer than ten mentions is not enough to assert a body.",
        refusal="Too little stands behind these for one proposition to accept"
                " them all.")


_SPLIT_LABELS = {
    "etl.kinship": "the entries name more than one parent, and the years fall"
                   " too far apart for one lifetime",
    "etl.personsplit": "the printed indexes head these spellings separately",
    "etl.personsplit.deaths": "the rolls bury a man of this name and then name"
                              " one alive, with another wife",
    "claude-fable-5": "the editors' own distinguisher, or an authority lead",
}


def _split_judge(gid, rows):
    if gid == "etl.personsplit":
        return Bulk(
            refusal="Each row quotes a different pair of index headwords, and"
                    " whether they are two men or one man indexed twice is a"
                    " judgement about those names. No single proposition"
                    " settles the group, in either direction.")
    if gid == "etl.kinship":
        return Bulk(
            reject="Two parentages far apart in the dates are not enough on"
                   " their own to split a person record.",
            refusal="Confirming splits a person on the live site, one record"
                    " at a time, and which entries go to which member depends"
                    " on this person's own index page references. Open them.")
    return Bulk(
        reject="An authority record that matches a name and some dates is a"
               " lead to check, not a finding, and these have not been"
               " checked.",
        refusal="Confirming splits a person on the live site. Each of these"
                " rests on its own match. Open them.")


def _county_group(row):
    verdict = (row.get("verdict") or "").strip() or "(blank)"
    basis = (row.get("basis") or "").strip() or "(no basis given)"
    if verdict == "set-county":
        return f"set-county:{basis}", f"set a county, on the basis: {basis}"
    return verdict, {
        "review": "flagged for a human to look at; the applier will not act on"
                  " these even once confirmed",
        "set-region": "set a region or country rather than an English county",
        "drop-coordinates": "drop the coordinates: the place is not where the"
                            " geocoder put it",
    }.get(verdict, verdict)


# The two channels that are one printed statement about one place. Every other
# basis is a machine inference (a boundary test, a plurality, a modern label),
# or a conflict, and those are not one proposition.
_COUNTY_BULK_BASES = {"printed-index", "printed-index+boundary",
                      "printed-form (exact)"}


def _county_judge(gid, rows):
    if gid == "review":
        return Bulk(
            refusal="etl.countyaudit --apply skips every row whose verdict is"
                    " 'review', confirmed or not. There is nothing a decision"
                    " here could carry out. Read them and write the answer as"
                    " a new set-county row instead.")
    if gid.startswith("set-county:"):
        basis = gid.split(":", 1)[1]
        if basis in _COUNTY_BULK_BASES:
            return Bulk(
                accept="The county a volume's own printed index gives a place"
                       " is that place's county.",
                reject="The printed index's county is not to be taken here.")
        return Bulk(
            reject="This basis is not enough to set a county.",
            refusal="This basis is a machine inference about each place, not"
                    " one printed statement, so accepting the group would be"
                    " accepting a different argument every row. Open them.")
    if gid == "drop-coordinates":
        return Bulk(
            reject="Leave the coordinates alone.",
            refusal="Dropping a coordinate is destructive and each row names a"
                    " different place. Open them.")
    return Bulk(refusal="Too few rows, and each names a different polity."
                        " Open them.")


def _bio_judge(gid, rows):
    if gid == "confirmed":
        return Bulk(
            accept="A register match that agrees on the name, the rank, the"
                   " title and an accession inside the attestation window is"
                   " worth recording. Sampled by hand when the pass was"
                   " written: of 44 rows in this tier, 40 were defensible and"
                   " one was outright wrong.",
            reject="This tier is not worth recording.")
    return Bulk(
        reject="A match at this tier is a lead, not a finding.",
        refusal="Below the top tier the match rests on the printed register"
                " line, and the OCR of that line is what has to be read."
                " Open them.")


def _place_judge(gid, rows):
    if gid == "distinct":
        return Bulk(
            refusal="A 'distinct' row is already in force: etl.geofill honours"
                    " it at any status, because refusing a merge is the"
                    " reversible direction. Confirming records agreement and"
                    " changes nothing; rejecting is what would change"
                    " something, and each pair is its own judgement.")
    return Bulk(
        refusal="A confirmed 'same' row folds one place into another and moves"
                " its entries. Two spellings being one place is a judgement"
                " about those two spellings. Open them.")


def _scan_judge(gid, rows):
    return Bulk(
        refusal="Each pair is two scans of one book, or two different books,"
                " and the measures that decide it (the share of writs found in"
                " both, the entries with no counterpart) are per pair. Open"
                " them.")


def _latin_judge(gid, rows):
    if gid == "compound-head":
        return Bulk(
            reject="None of these words opens a Latin compound surname, and"
                   " the compound restorer must stop keeping their pairs"
                   " together.",
            refusal="Confirming changes nothing here: etl.latinheads.load"
                    " already takes every row that is not rejected. The lever"
                    " on this file is rejection.")
    return Bulk(
        refusal="Rejecting one of these takes the word out of the vocabulary"
                " that decides whether a spelling is Latin at all, which is a"
                " different question for every word (de Burgo is Latin AND a"
                " whole name). Confirming changes nothing: load() already"
                " takes every row that is not rejected. One at a time.")


def _term_judge(gid, rows):
    if gid == "exact":
        return Bulk(
            accept="A term the printed indexes carry, whose page references"
                   " single it out in the corpus, is a subject term.",
            reject="Not a subject term.")
    return Bulk(
        reject="The evidence does not single this word out well enough to tag"
               " entries with it.",
        refusal="Below the top tier each term fails a different test (too"
                " common, too few cited pages, a stemmer folding two words"
                " together), and the note says which. Open them.")


def _similar_judge(gid, rows):
    if gid == "the editors cross-reference them":
        return Bulk(
            accept="Two terms the volume editors print a 'see' between are the"
                   " editors' own cross reference, the strongest ground here.",
            reject="The editors' cross reference is not to be followed.")
    return Bulk(
        reject="Sharing entries is not meaning the same thing.",
        refusal="'The same entries' is what a stemmer folding two words"
                " together looks like, and 'one spelling, two readings' is the"
                " opposite claim. Each pair is its own reading. Open them.")


def _source_judge(gid, rows):
    return Bulk(
        refusal="Six rows, each a licence read in full. Read them.")


def _ia_judge(gid, rows):
    return Bulk(
        refusal="Confirming changes nothing: etl.aalt.acquire downloads every"
                " candidate that is not rejected. Rejecting keeps one named"
                " volume out of the corpus, and which volume that is is the"
                " whole question. One at a time.")


# --- the queues that grew after the first pass over this file -----------------
# Every applier sentence below was read out of the module that reads the file,
# not out of a docstring. Four of these came back inert where the file's own
# header implied otherwise, and two invert the gate.

def _vch_link_judge(gid, rows):
    if gid == "confirmed":
        return Bulk(
            accept="A printed county history section and a house in the rolls"
                   " that agree on the name, agree on the county, and agree on"
                   " the kind or the place as well, are the same house.",
            reject="Agreement on name, county and kind is not enough to say"
                   " these are the same house.")
    return Bulk(
        reject="A partial agreement is a lead to follow, not an identity.",
        refusal="Below the top tier what is missing differs row by row (one"
                " has no county, the next has rivals), and every row links the"
                " printed page it was read from. Open them and read the page.")


def _vch_house_judge(gid, rows):
    return Bulk(
        accept="A numbered section of a printed county history, under its own"
               " heading, is a religious house of that kind at that place.",
        reject="These printed sections are not to be taken as houses.")


def _vch_volume_judge(gid, rows):
    if gid == "public-domain":
        return Bulk(
            refusal="Confirming changes nothing: parse_vch reads every"
                    " public-domain volume whose status is proposed or"
                    " confirmed. Rejecting keeps one named volume out, and"
                    " which volume that is is the whole question.")
    return Bulk(
        refusal="A volume outside the public domain is not read whatever this"
                " column says, so no decision here reaches the pipeline. What"
                " a decision records is that its rights were looked at.")


def _placeword_judge(gid, rows):
    if gid == "bleed":
        return Bulk(
            reject="Not one of these words is a stray from the neighbouring"
                   " column, and the place parser must stop taking any of them"
                   " off a name.",
            refusal="THE GATE IS INVERTED. Confirming changes nothing:"
                    " etl.placewords.load takes every 'bleed' row that is not"
                    " rejected, so all of these are already stripping words off"
                    " place names on every rebuild. Rejecting is the lever, and"
                    " it puts one word back into every place name that ends in"
                    " it. One at a time.")
    return Bulk(
        refusal="Only 'bleed' rows act. A word filed under any other kind is"
                " doing nothing to the corpus, so a decision here is a note"
                " about that word and each word is its own note.")


def _forename_judge(gid, rows):
    if gid == "exact":
        return Bulk(
            reject="Not one of these is the editors filing two spellings of"
                   " one forename, and forename_key must stop folding any of"
                   " them together.",
            refusal="THE GATE IS INVERTED, as on the place words:"
                    " etl.forenameforms.load takes every 'exact' row that is"
                    " not rejected, so all of these are already folding on"
                    " every rebuild. Rejecting is the lever, and it separates"
                    " one name again. One at a time.")
    if gid == "uncertain":
        return Bulk(
            refusal="These are the rows nothing can settle from the page: the"
                    " editors printed the two words together and they are not"
                    " two spellings of one name, so each is a translation, a"
                    " correction, or a letter lost in the printing, and which"
                    " one it is has to be read. Open them.")
    return Bulk(
        refusal="A confirmed row folds one spelling into another everywhere the"
                " site groups people by name, and the evidence differs pair by"
                " pair: a shared Latin stem is not the same claim as one family"
                " written two ways. Open them.")


def _index_pair_judge(gid, rows):
    return Bulk(
        reject="The editors print this spelling only on lines they file as a"
               " place, and a place is what it is: leave the pairing refused.",
        refusal="THE ACCEPTING DIRECTION IS THE ONE THAT ACTS, and it acts at"
                " once. Confirming admits the pairing, so every person indexed"
                " under the variant folds into the person indexed under the"
                " head. A surname and a manor are the same word in this corpus"
                " (Charlton Marshall is named for the Marshals), so whether"
                " this one is a man or a manor is a judgement about this name."
                " Open them.")


_WOMEN_LABELS = {
    "stated": "the entry writes a name for her",
    "husband": "her husband's name, from the words naming her his wife",
    "parent": "her parent's name, from the words naming her the daughter",
    "family": "her family's name, from the words naming her the sister",
    "mother": "her mother's husband's name, and the entry does not say whether"
              " he was her father or her stepfather",
}


def _women_group(row):
    b = (row.get("basis") or "").strip().lower()
    if "mother" in b:
        return "mother", _WOMEN_LABELS["mother"]
    for word in ("husband", "parent", "family"):
        if word in b:
            return word, _WOMEN_LABELS[word]
    return "stated", _WOMEN_LABELS["stated"]


def _women_judge(gid, rows):
    if gid == "stated":
        return Bulk(
            refusal="This group is not one proposition, and the column heading"
                    " is why. 1,167 of these rows carry the note 'inherits',"
                    " which is etl.women saying the surname came off a male"
                    " relative rather than off the page: 'Sibyl Shething',"
                    " from 'Sibyl daughter and heiress of John Shething''. The"
                    " basis column calls both of those 'the entry states it'."
                    " Until that column separates them, read the quoted clause"
                    " on each row, which is printed here for that reason.")
    return Bulk(
        reject="A woman named in the rolls only as some man's wife, daughter or"
               " sister is not thereby attested under his surname. The"
               " relationship stands; the name does not follow from it.",
        refusal="Accepting these would be asserting a surname for each of these"
                " women on the strength of a man's, one woman at a time and on"
                " her own clause. The clause is quoted on every row.")


_GHOST_LABELS = {
    "ungeocoded": "no coordinate was found for it",
    "truncated_twin_of_mapped_place": "a mapped place with its last letters"
                                      " missing",
    "county_or_region": "a county or a region, not a settlement",
    "act_formula_read_as_place": "words out of the clerk's formula, read as a"
                                 " place",
    "common_noun_read_as_place": "an ordinary noun, read as a place",
    "regnal_year_read_as_place": "a regnal year, read as a place",
    "wrong_pin": "a real place, pinned somewhere it is not",
}

# The three kinds where the row is one statement about what a word IS, and the
# statement is the same statement every time. "Ungeocoded" is not one of them:
# it reports an absence, and an absence has as many causes as it has rows.
_GHOST_BULK = {
    "act_formula_read_as_place": "Words the clerks wrote in every writ are not"
                                 " the name of a place.",
    "common_noun_read_as_place": "An ordinary noun is not the name of a place.",
    "regnal_year_read_as_place": "A regnal year is a date, not a place.",
}


def _ghost_judge(gid, rows):
    if gid in _GHOST_BULK:
        return Bulk(accept=_GHOST_BULK[gid],
                    reject="These are place names after all.")
    if gid == "ungeocoded":
        return Bulk(
            refusal="A place with no coordinate is not a claim about anything."
                    " Some of these are real places the gazetteer missed and"
                    " some are not places at all, and only the evidence on the"
                    " row tells you which. Open them.")
    return Bulk(
        refusal="Each row names a different place and proposes a different"
                " target for it. Open them.")


def _backmatter_judge(gid, rows):
    if gid == "all-back-matter":
        return Bulk(
            accept="A record that is nothing but index and cross references is"
                   " the book's apparatus, not a writ, and does not belong in"
                   " the corpus as an entry.",
            reject="These are entries after all.")
    return Bulk(
        reject="These records do not run into the apparatus.",
        refusal="An entry that begins as a writ and turns into the index turns"
                " at one point, and where that point falls is measured on that"
                " entry. The opening words and the turn are quoted here. Open"
                " them.")


def _source_hunt_judge(gid, rows):
    return Bulk(
        refusal="Each row is one printed volume's publication date, rights and"
                " best open scan, looked up in a bibliography. Nothing about"
                " one settles another. Read them.")


def _fold_judge(gid, rows):
    return Bulk(
        refusal="A fold that several places claim is a different argument for"
                " each fold: which claimants the printed indexes ground, how"
                " far apart they sit, how many entries each holds. The figures"
                " are on the row. Open them.")


def _identity_judge(gid, rows):
    if gid == "different-place":
        return Bulk(
            reject="The counties do not overlap for a reason: these really are"
                   " two places and must not be folded.",
            refusal="Confirming would fold two spellings the editors put in"
                    " counties that do not overlap. If that is right for one of"
                    " these it is right for its own reason. Open it.")
    return Bulk(
        refusal="'Contested' is the verdict that says the rolls do not settle"
                " it: both spellings are well set in the indexes and the"
                " counties overlap. That is exactly the row a person has to"
                " read. Open them.")


def _network_judge(gid, rows):
    """etl.network is being rewritten while this reads it, and its verdict
    words have already changed once. So the refusal counts its own rows rather
    than quoting a figure that was true when the sentence was typed."""
    n = f"{len(rows):,}"
    if gid == "too quiet to test":
        return Bulk(
            refusal=f"These {n} rows are not asking anything: the measure could"
                    " not run on them, so there is no proposition here to agree"
                    " with or to refuse. That this is usually the largest group"
                    " in the file is the most useful thing the file says.")
    return Bulk(
        refusal=f"Each of these {n} rows is a different surname with its own"
                " count of shared entries, and people who share entries are"
                " not thereby one family: a busy clerk puts two unrelated men"
                " in one writ. The figures are on the row. Open them.")


def _geocode_judge(gid, rows):
    if gid == "one-dot-many-names":
        return Bulk(
            refusal="THE GATE IS INVERTED HERE. etl.locations already withholds"
                    " every 'one-dot-many-names' coordinate, at any status, so"
                    " these places have no pin today. Keeping the dot is what"
                    " would act, and it would put one named place back on the"
                    " map. That is a judgement about that place.")
    return Bulk(
        refusal="Dropping a coordinate takes one named place off the map and"
                " keeping one leaves it there. Both are judgements about the"
                " place on the row, and the row names it. Open them.")


def _suspension_judge(gid, rows):
    if gid == "exact":
        return Bulk(
            refusal="Each of these already acted: etl.placesuspensions wrote a"
                    " matching 'same' row into place_decisions.csv at status"
                    " acted, the status etl.placeaudit.settled_folds"
                    " introduced for a fold a pass measured settled. A"
                    " decision here is a second pair of eyes, not what moves"
                    " the entries -- to undo a wrong one, reject it in"
                    " place_decisions.csv itself. Every row names a"
                    " different place. Open them.")
    if gid == "inferred":
        return Bulk(
            refusal="A unique prefix, or one volume's cross-reference, and"
                    " nothing else backs it: real evidence, proposed and not"
                    " decided on purpose. Confirming here folds nothing; the"
                    " same pair, added to place_decisions.csv as 'same', is"
                    " what would. Each names a different place. Open them.")
    return Bulk(
        refusal="No candidate, or more than one and nothing here sorts them."
                " The candidates this pass found, if any, are on the row, and"
                " each is a different question. Open them.")


_REREADING_SIDES = {
    "canonical": "The reading the site shows gets the word wrong, and the"
                 " second scan has it. Correcting the model fixes the page a"
                 " reader lands on.",
    "second": "The second scan has it wrong and the shown reading is right."
              " Nothing a reader sees is affected; the pair still trains.",
}


_PARENT_VERDICTS = {
    "parent": "Given a parent. The head keeps its own page and its own"
              " entries; it gains a breadcrumb, siblings, and a facet that"
              " gathers it.",
    "no-parent": "Deliberately left flat, with the reason in the note. Most"
                 " are places or families, which /place/ and /person/ already"
                 " draw; the site draws one picture of a thing once.",
    "create": "A new node, not a head: the facet or branch the heads below it"
              " hang from. Rejecting one orphans everything assigned to it.",
}

SPECS: tuple[Spec, ...] = (
    Spec(
        name="uncertain-words", filename="uncertain_word_rereads.csv",
        title="A word the scan was unsure of, read again",
        what="The stored reading gave this word a low confidence. The model"
             " trained on this corpus reads it differently and is sure of"
             " it, and the corpus's own vocabulary agrees: the old word is"
             " seen almost nowhere and the new one is ordinary.",
        key=("entry_slug", "line", "was"),
        subject=lambda r: f"{r.get('was') or ''} \u2192 {r.get('now') or ''}",
        facts=(("As read", "was"), ("Confidence then", "was_conf"),
               ("Read again as", "now"), ("Confidence now", "now_conf"),
               ("Entry", "entry_slug"), ("Volume", "identifier"),
               ("Leaf", "leaf")),
        quotes=(("The line as read", "line_before"),
                ("The line read again", "line_after")),
        refs=lambda r: _one("entry", r.get("entry_slug")),
        group_of=by_col("identifier", prefix="In "),
        judge=lambda gid, rows: NO_BULK,
        group_head="Grouped by the volume the scan belongs to",
        applier="web.reading.corrections_for reads this file on every entry"
                " page: a row that acts is drawn over the scan's word, with"
                " the scan's own reading in the mark. entry_text is never"
                " edited, so one cell here undoes it.",
        acts="A row that acts CHANGES WHAT A READER SEES on that entry's"
             " page, which is a page people cite. It does not change the"
             " corpus: the reading on disk stays the reading that was read,"
             " and rejecting the row puts the scan's word straight back.",
        banner="The only queue here whose decisions reach a reader directly.",
        tier_col="oracle"),
    Spec(
        name="fine-rolls-membranes", filename="fine_rolls_project_membranes.csv",
        title="The same membrane, calendared in full elsewhere",
        what="This entry sits on a membrane the Henry III Fine Rolls Project"
             " calendars in full, in English, from the manuscript. The"
             " printed Excerpta this text was read from prints only extracts,"
             " so the link is to the MEMBRANE, never to the act: nothing here"
             " claims the two describe the same writ.",
        key=("entry_slug", "tna", "membrane"),
        subject=lambda r: f"{r.get('tna') or ''}, m. {r.get('membrane') or ''}",
        facts=(("Entry", "entry_slug"), ("TNA roll", "tna"),
               ("Membrane", "membrane"),
               ("Acts they calendar there", "acts_calendared")),
        quotes=(("Why", "note"),),
        refs=lambda r: _one("entry", r.get("entry_slug")),
        group_of=by_col("tna", prefix="On "),
        judge=lambda gid, rows: NO_BULK,
        impact=lambda r: _int(r.get("acts_calendared")),
        impact_label="acts calendared",
        group_head="Grouped by the roll at the National Archives",
        applier="The entry page links to the project's calendar of that"
                " membrane, CC BY-SA, attributed.",
        acts="Nothing to the corpus. The reading on disk is untouched; the"
             " row offers a reader a scholarly English calendar of the same"
             " membrane, which is the most that can honestly be claimed:"
             " name matching across the two reaches 1.8%."),
    Spec(
        name="rereading-words", filename="rereading_word_corrections.csv",
        title="A word the other reading of this writ gets right",
        what="Two scans read one writ. Where they disagree and one side's"
             " word is seen almost nowhere in the corpus while the other's"
             " is ordinary, the twin is evidence. Rare is not wrong -- a"
             " real name is rare too -- so both counts are here and the"
             " judgement is yours.",
        key=("entry_slug", "wrong", "right"),
        subject=lambda r: f"{r.get('wrong') or ''} → {r.get('right') or ''}",
        facts=(("As read", "wrong"), ("Times read that way", "wrong_seen"),
               ("The twin reads", "right"),
               ("Times the twin's word is read", "right_seen"),
               ("Entry", "entry_slug"), ("Its twin", "twin_slug")),
        quotes=(("Why", "note"),),
        refs=lambda r: (_one("entry", r.get("entry_slug"))
                        + _one("entry", r.get("twin_slug"))),
        group_of=by_col("side", _REREADING_SIDES),
        judge=lambda gid, rows: NO_BULK,
        # No impact number: a row is one word in one entry, and the corpus
        # frequencies beside it count the WORD, not what deciding it touches.
        group_head="Grouped by which reading carries the rare word",
        applier="etl.twinlines reads the CONFIRMED rows, and only those, to"
                " cut OCR training lines: a confirmed row's wrong word is"
                " cropped with its line from its own scan and paired with the"
                " right one. Nothing reads this file to change the corpus.",
        acts="Nothing to the corpus, ever. entry_text is never edited and no"
             " reading is deleted: a confirmed row says which of two scans"
             " read a word right, and that pair trains the model that reads"
             " the next volume.",
        inert=True),
    Spec(
        name="lost-page-tails", filename="lost_page_tails.csv",
        title="The end of a lost page's act, held by the row before it",
        what="Eleven pages were the Archive's outage page when their volumes"
             " were read, so the parser glued the next page's opening to the"
             " last act before the blank leaf. Read again, the lost page's"
             " last act runs on to that opening: this row's last characters"
             " are that act's end. Confirming folds them at view time, as a"
             " spliced margin note is folded; nothing is cut.",
        key=("slug",),
        subject=lambda r: f"{r.get('slug') or ''} [{r.get('start')}:"
                          f"{r.get('end')}]",
        facts=(("Stored row", "slug"), ("Characters", "chars"),
               ("Printed on leaf", "held_by_leaf")),
        quotes=(("The act whose end it is", "held_by_opening"),
                ("Why", "note")),
        refs=lambda r: _one("entry", r.get("slug")),
        judge=lambda gid, rows: NO_BULK,
        impact=lambda r: _int(r.get("chars")),
        impact_label="characters folded",
        applier="Nothing reads this file yet: the view-time fold is built"
                " with etl.lostpages' write, and will read the CONFIRMED rows"
                " only.",
        acts="Nothing to the corpus, ever. A confirmed row hides the span"
             " from the stored reading's page, where the lost page's act"
             " holds it whole; the stored text keeps every character"
             " (decision 1).",
        inert=True),
    Spec(
        name="subject-parents", filename="subject_parent_decisions.csv",
        title="Where a subject head sits in the tree",
        what="This printed-index head belongs under this node of the subject"
             " tree, or deliberately under none.",
        key=("tag_id",),
        subject=lambda r: r.get("label") or r.get("tag_id") or "",
        facts=(("Tag", "tag_id"), ("Goes under", "parent_id"),
               ("Kind of node", "kind"), ("Verdict", "verdict"),
               ("Entries it tags", "entries")),
        quotes=(("Why", "note"),),
        refs=lambda r: (_one("tag", r.get("tag_id"), r.get("label"))
                        + _one("tag", r.get("parent_id"))),
        group_of=by_col("verdict", _PARENT_VERDICTS),
        judge=lambda gid, rows: NO_BULK,
        impact=lambda r: _int(r.get("entries")), impact_label="entries",
        group_head="Grouped by what the row decides",
        applier="etl.subjectparents reads this file and sets"
                " taxonomy.parent_id, then rebuilds taxonomy_closure."
                " etl.indexheads --apply chains it, so a rebuild does not"
                " flatten the tree again.",
        acts="A rejected row puts that head straight back where it was, at"
             " the top of the tree with no parent. Nothing is deleted and no"
             " entry loses a tag either way, which is why rows apply at"
             " `proposed`: the change is additive and one cell undoes it."),
    Spec(
        name="religious-houses", filename="religious_houses.csv",
        title="Religious houses",
        what="This name in the rolls is a religious house: an abbey, priory,"
             " hospital or friary, of this kind, at this place.",
        key=("key",),
        subject=lambda r: r.get("name") or r.get("key") or "",
        facts=(("Kind", "kind"), ("Order", "order"), ("County", "county"),
               ("Place", "place"), ("Place match", "place_confidence"),
               ("Mentions", "mentions"), ("Entries", "entries"),
               ("First year", "first_year"), ("Last year", "last_year"),
               ("Heads and words used", "titles"),
               ("Volumes whose index names it", "index_volumes")),
        quotes=(("What the machine read", "evidence"),),
        refs=lambda r: entry_refs(r) + _one("place", r.get("place_slug"),
                                            r.get("place")),
        group_of=by_col("confidence", _HOUSE_LABELS),
        judge=_house_judge, tier_col="confidence",
        impact=lambda r: _int(r.get("entries")), impact_label="entries",
        group_head="Grouped by how far the evidence goes",
        applier="etl.houses.write_tables holds the right gate (it keeps only"
                " confirmed rows) and would write them into a religious_houses"
                " table, but no command reaches it: the module's main() never"
                " calls it and nothing else does.",
        acts="Nothing, today. A confirmed row is a decision on the record,"
             " waiting for someone to wire that function to a command.",
        inert=True),
    Spec(
        name="collective-actors", filename="collective_actors.csv",
        title="Collective actors",
        what="This is a body the rolls act on as one: the men of a town, a"
             " company of merchants, the tenants of a manor.",
        key=("key",),
        subject=lambda r: r.get("name") or r.get("key") or "",
        facts=(("Kind", "kind"), ("Collective noun", "collective"),
               ("Subject", "subject"), ("County", "county"),
               ("Region", "region"), ("Place", "place"),
               ("Mentions", "mentions"), ("Entries", "entries"),
               ("First year", "first_year"), ("Last year", "last_year")),
        quotes=(("What the machine read", "evidence"),),
        refs=lambda r: entry_refs(r) + _one("place", r.get("place_slug"),
                                            r.get("place")),
        group_of=by_col("confidence", _GROUP_LABELS),
        judge=_collective_judge, tier_col="confidence",
        impact=lambda r: _int(r.get("entries")), impact_label="entries",
        group_head="Grouped by how far the evidence goes",
        applier="etl.groups.write_tables keeps only confirmed rows and would"
                " write them into a collective_actors table, but nothing calls"
                " it: the same unwired applier as the houses file.",
        acts="Nothing, today. A confirmed row is a decision on the record,"
             " waiting for someone to wire that function to a command.",
        inert=True),
    Spec(
        name="person-splits", filename="person_splits.csv",
        title="People wrongly combined",
        what="One person record holds more than one person, and this is one of"
             " the people in it.",
        key=("envelope", "member"),
        subject=lambda r: f"{r.get('envelope', '')}: {r.get('member', '')}",
        facts=(("Name it would carry", "label"), ("From", "from_year"),
               ("To", "to_year"), ("Proposed by", "decided_by")),
        quotes=(("What the machine read", "evidence"),),
        refs=lambda r: _one("person_name", r.get("envelope")),
        group_of=by_col("decided_by", _SPLIT_LABELS),
        judge=_split_judge, group_head="Grouped by the pass that proposed it",
        applier="web/app.py reads this file directly, on every request, and"
                " keeps the confirmed rows.",
        acts="A confirmed row splits that person on the LIVE site at once, with"
             " no rebuild: the person page lists its members and each member"
             " gets its own page, with the entries divided between them by the"
             " printed index's page references."),
    Spec(
        name="counties", filename="county_decisions.csv",
        title="Counties and coordinates",
        what="This place's county is wrong, missing, or its coordinates put it"
             " somewhere it is not.",
        key=("slug", "verdict"),
        subject=lambda r: r.get("place") or r.get("slug") or "",
        facts=(("Verdict", "verdict"), ("County recorded now", "recorded"),
               ("Proposed", "proposed"), ("What the proposal is", "kind"),
               ("Basis", "basis"), ("Entries at this place", "entries")),
        quotes=(("Why", "note"),),
        refs=lambda r: _one("place", r.get("slug"), r.get("place")),
        group_of=_county_group, judge=_county_judge,
        impact=lambda r: _int(r.get("entries")), impact_label="entries",
        group_head="Grouped by what it asks for, and on what basis",
        applier="etl.countyaudit --apply, run by hand against a database"
                " copy. It acts on confirmed rows and skips every 'review'"
                " row, confirmed or not.",
        acts="A confirmed set-county or set-region row writes the county onto"
             " the location and records the basis; drop-coordinates clears the"
             " latitude and longitude. Three refusals guard it: the place must"
             " still exist, the recorded county must still match, and the new"
             " value must pass the county vocabulary."),
    Spec(
        name="biography-registers", filename="biography_register_matches.csv",
        title="Printed biographical registers",
        what="A printed register (the Complete Peerage, Le Neve's Fasti,"
             " Venn's alumni) has an entry that answers to one of our people.",
        key=("person_id", "register", "headword", "register_year"),
        subject=lambda r: f"{r.get('person', '')}, as {r.get('headword', '')}",
        facts=(("Register", "register"), ("Register headword", "headword"),
               ("Register year", "register_year"),
               ("Office in the register", "register_office"),
               ("Office in our corpus", "our_office"),
               ("Office matched on", "office_matched"),
               ("Our attestation window", "floruit"),
               ("Entries", "n_entries"),
               ("Year falls in the window", "date_in_window"),
               ("Window widened to reach it", "wide_window"),
               ("Other headwords that fit", "ambiguous"),
               ("Tier", "confidence"), ("What it would do", "verdict")),
        quotes=(("The register's own line", "register_line"),
                ("What the machine noticed", "note")),
        refs=lambda r: _one("person_id", r.get("person_id"), r.get("person"))
        + _one("url", r.get("source_url"), "the scanned register"),
        group_of=by_col("confidence", {
            "confirmed": "name, rank, title and an accession inside the window",
            "probable": "name and one more signal agree",
            "possible": "the name agrees and little else"}),
        judge=_bio_judge, tier_col="confidence",
        impact=lambda r: _int(r.get("n_entries")), impact_label="entries",
        group_head="Grouped by how much of the match agrees",
        applier="",
        acts="Nothing. No module reads this file. A confirmed row is one"
             " person's note to another, and a good one: it says which of"
             " these leads have been read.",
        inert=True),
    Spec(
        name="title-merges", filename="title_merges.csv",
        title="Offices printed two ways",
        what="Two spellings of one office or dignity, to be folded into one.",
        key=("head", "variant"),
        subject=lambda r: f"{r.get('head', '')}  <  {r.get('variant', '')}",
        facts=(("Title", "title"),
               ("Volumes printing the head", "head_index_volumes"),
               ("Volumes printing the variant", "variant_index_volumes"),
               ("People holding both", "shared_holders")),
        quotes=(("What the machine read", "evidence"), ("Note", "note")),
        refs=lambda r: _one("office", r.get("head"))
        + _one("office", r.get("variant")),
        group_of=by_col("title", prefix="the office of "),
        judge=lambda gid, rows: Bulk(
            refusal="Two spellings being one office is a judgement about those"
                    " two spellings, and about a third of these are wrong in a"
                    " way no rule catches. Every row here is opened."),
        impact=lambda r: _int(r.get("shared_holders")),
        impact_label="people holding both",
        group_head="Grouped by the office",
        applier="",
        acts="Nothing. The rows promise that etl.offices will fold a confirmed"
             " variant, but that module has no reference to this file: the"
             " fold is not written. A confirmed row is a note.",
        inert=True),
    Spec(
        name="scan-duplicates", filename="scan_duplicates.csv",
        title="One book scanned twice",
        what="Two Internet Archive scans are the same printed volume, so their"
             " entries are two readings of one writ.",
        # The identifier, as `etl.aalt.pickscan` keys a row. Not the `volume`
        # label: until 2026-11-11 a restatement renumbered it, and a row
        # decided under one number was looked up under another.
        key=("identifier",),
        old_keys=(("roll", "volume", "identifier"),),
        subject=lambda r: (
            f"{r.get('identifier', '')}, the same book as {r.get('over')}"
            if (r.get("over") or "").strip() else r.get("identifier", "")),
        facts=(("Roll", "roll"), ("Entries read", "entries"),
               ("Entries with a date", "dated"), ("Words", "words"),
               ("First year", "year_first"), ("Last year", "year_last"),
               ("Kept as the fuller reading", "chosen"),
               ("Loses to", "over"), ("Lead, per cent", "margin"),
               ("Writs found in both, per cent", "shared"),
               ("Entries with no counterpart", "unmatched")),
        quotes=(("Note", "note"),),
        refs=lambda r: _one("volume", r.get("identifier"))
        + _one("ia", (r.get("identifier") or "").split("/")[-1]
               .replace("ia_", "")),
        group_of=by_col("roll", prefix="scans of the "),
        judge=_scan_judge, accept_status="connect",
        impact=lambda r: _int(r.get("entries")), impact_label="entries",
        group_head="Grouped by roll",
        applier="etl.aalt.rereadings, in the documented rebuild.",
        acts="A row settled to 'connect' joins the two readings: the fuller"
             " scan keeps the writ and the other becomes its alternate, so the"
             " duplicate stops being counted twice. Nothing is deleted. This"
             " file's accepting word is 'connect', not 'confirmed', because"
             " that is the only word the pass acts on: it refuses everything"
             " else, confirmed included."),
    Spec(
        name="latin-heads", filename="latin_heads.csv",
        title="Latin words that open a compound surname",
        what="This word opens a two-word Latin surname (de Mortuo Mari is"
             " Mortimer), so a parser must keep the pair together.",
        key=("head",),
        subject=lambda r: r.get("head") or "",
        facts=(("Class", "kind"),
               ("Share of uses followed by a noun", "share_compound"),
               ("Times followed by a noun", "with_noun"),
               ("Times standing alone", "alone"),
               ("Different second words", "distinct_tails")),
        quotes=(("Second words seen", "examples"), ("Note", "note")),
        group_of=by_col("kind", {
            "compound-head": "opens a compound, and does not stand alone",
            "standalone-name": "a whole name in itself",
            "both": "does both",
            "too-rare-to-say": "too few uses to say either way"}),
        judge=_latin_judge,
        impact=lambda r: _int(r.get("with_noun")) + _int(r.get("alone")),
        impact_label="uses",
        group_head="Grouped by what the rolls do with the word",
        applier="etl.nameparts, on every rebuild, through"
                " etl.latinheads.load.",
        acts="THE GATE IS INVERTED HERE. load() takes every row that is not"
             " rejected, so these 31 words are already changing how names are"
             " parsed corpus-wide. Confirming records agreement and changes"
             " nothing. Rejecting is the only action: it takes the word out of"
             " the compound vocabulary."),
    Spec(
        name="subject-terms", filename="subject_terms.csv",
        title="Subject terms",
        what="This word from the printed indexes is a subject worth tagging"
             " entries with.",
        key=("term",),
        subject=lambda r: r.get("term") or "",
        facts=(("Volumes whose index carries it", "index_volumes"),
               ("Index records", "index_records"),
               ("Volumes using the word", "corpus_volumes"),
               ("Entries using it", "corpus_entries"),
               ("Volumes with the word but no tag", "gap_volumes"),
               ("Entries in that gap", "gap_entries"),
               ("Pages the index cites", "cited_pages"),
               ("Lift on those pages", "page_lift"),
               ("Share written lower case", "lowercase_share"),
               ("Uses in the corpus", "corpus_uses")),
        quotes=(("What the machine read", "evidence"), ("Note", "note")),
        refs=lambda r: entry_refs(r) + _one("search", r.get("term")),
        group_of=by_col("confidence", {
            "exact": "the indexes carry it and its cited pages single it out",
            "inferred": "the indexes carry it, the page references are weaker",
            "uncertain": "the word is too common, or too little cites it"}),
        judge=_term_judge, tier_col="confidence",
        impact=lambda r: _int(r.get("corpus_entries")), impact_label="entries",
        group_head="Grouped by how far the evidence goes",
        applier="etl.subjectcats.derive reads this file, drops every rejected"
                " term, and classifies the rest into subject_categories.csv,"
                " which is the vocabulary etl.aalt.index_ingest"
                ".link_subject_refs tags entries from.",
        acts="Rejecting a term removes it from the derived vocabulary, so the"
             " next build stops filing entries under it.",
        banner="These are the editors' own words for what an entry is about,"
               " and they are what the site now files entries under. A"
               " rejection here reaches the entries.",
        inert=False),
    Spec(
        name="subject-categories", filename="subject_categories.csv",
        title="Subject terms: what the editors filed under what",
        what="This headword from the printed General Indexes is a subject the"
             " editors tag entries with, and not a person or a place.",
        key=("term",),
        subject=lambda r: r.get("term") or "",
        facts=(("Volumes whose index carries it", "index_volumes"),
               ("Index records", "index_records"),
               ("Pages the editors cite", "citations"),
               ("Entries it reaches", "entries"),
               ("Share of records given a forename", "forename_share"),
               ("Share given a county", "county_share")),
        quotes=(("Filed by the editors under", "filed_under"),
                ("Co-cited with", "partners"),
                ("Spellings folded onto it", "spellings"),
                ("Note", "note")),
        refs=lambda r: _one("search", r.get("term")),
        group_of=by_col("kind", {
            "head": "the editors filed other heads under it",
            "term": "a subject in its own right, sitting flat"}),
        impact=lambda r: _int(r.get("entries")), impact_label="entries",
        group_head="Grouped by what the editors' own filing says",
        applier="etl.aalt.index_ingest.link_subject_refs tags entries from the"
                " terms in this file, and etl.subjectmatch trains one profile"
                " per term on the pages the editors cited for it.",
        acts="Rejecting a term stops the next build filing any entry under it,"
             " and unfolds any spelling folded onto it.",
        banner="These are the only subject tags on the site. A rejection here"
               " reaches the entries."),
    Spec(
        name="subject-similar", filename="subject_similar.csv",
        title="Subject terms that may be one term",
        what="Two subject terms that may be the same subject.",
        key=("term_a", "term_b"),
        subject=lambda r: f"{r.get('term_a', '')}  and  {r.get('term_b', '')}",
        facts=(("Channels", "channels"), ("Entries using A", "entries_a"),
               ("Entries using B", "entries_b"),
               ("Entries using both", "entries_both"),
               ("Overlap", "jaccard")),
        quotes=(("What the machine read", "evidence"), ("Note", "note")),
        refs=lambda r: _one("search", r.get("term_a"))
        + _one("search", r.get("term_b")),
        group_of=by_col("channels"), judge=_similar_judge,
        impact=lambda r: _int(r.get("entries_a")) + _int(r.get("entries_b")),
        impact_label="entries using either term",
        group_head="Grouped by what connects the two terms",
        applier="",
        acts="Nothing. Only the proposing pass reads this file, and only to"
             " keep from overwriting a curator's row.",
        inert=True),
    Spec(
        name="surname-pairs", filename="surname_pairs.csv",
        title="Surnames: one name, or two",
        what="Two surname spellings are one name, are two different names, or"
             " are two names one man answered to.",
        key=("a", "b"),
        subject=lambda r: f"{r.get('a', '')}  and  {r.get('b', '')}",
        facts=(("Volumes seating them apart", "seated_apart"),
               ("Volumes tying them together", "tied_together"),
               ("Entries writing 'alias'", "alias_entries"),
               ("Counties the first is a place in", "counties_a"),
               ("Counties the second is a place in", "counties_b"),
               ("Index cross-references", "xref_volumes"),
               ("String similarity", "similarity"),
               ("How sure", "confidence")),
        quotes=(("What said so", "evidence"), ("Note", "note")),
        refs=lambda r: _one("search", r.get("a")) + _one("search", r.get("b")),
        group_of=by_col("relation", {
            "two-names": "two names a resemblance was merging",
            "one-name": "one name the rolls or the indexes join",
            "also-known-as": "one man with two names, never a family merge",
            "not-said": "the evidence is even and settles nothing",
            "too-rare-to-say": "one volume said it, which is a scan not an"
                               " editor"}),
        impact=lambda r: _int(r.get("seated_apart")) + _int(r.get("tied_together")),
        impact_label="volumes attesting the pair",
        group_head="Grouped by what the evidence says",
        applier="etl.people, at the next rebuild: unify_families_by_index and"
                " merge_from_index_variants both ask etl.surnamepairs before"
                " joining two spellings. The family page asks it on every"
                " request, so a decision here shows on the site at once.",
        acts="Both directions, and neither destroys anything. A 'two-names'"
             " row REFUSES a merge, which is why it acts at any status: it"
             " only ever keeps two families apart, and that is the reversible"
             " direction. A 'one-name' row permits a join across two sound"
             " keys, which is how an OCR misreading (Twamhull / Twambull) is"
             " mended. Marking a row rejected withdraws it entirely.",
        banner="The surname complaint lives here. 832 pairs the printed"
               " indexes seat apart under different counties, which a string"
               " similarity had been merging."),
    Spec(
        name="family-key-splits", filename="family_key_splits.csv",
        title="Family keys the skeleton alone held together",
        what="This spelling sits under a family's key with nothing -- no"
             " cross-reference, no printed index variant, no alias, no"
             " shared person record -- tying it to the family's own name"
             " but the sound of the surname.",
        key=("old_key", "new_key"),
        subject=lambda r: f"{r.get('forms', '')}  (of {r.get('old_key', '')})",
        facts=(("Belongs, on this evidence, with", "core_label"),
               ("That family's entries", "core_entries"),
               ("This spelling's entries", "entries"),
               ("Spellings moving together", "n_forms"),
               ("Proposed by", "decided_by")),
        quotes=(("What the machine read", "evidence"), ("Note", "note")),
        refs=lambda r: _one("search", r.get("core_label")),
        group_of=lambda r: (
            ("acted", "already split: a single spelling, ten or fewer"
                      " entries, tied to nothing")
            if status_of(r) == ACTED else
            ("singleton", "one spelling, well enough attested to ask a"
                          " human before it moves")
            if _int(r.get("n_forms")) == 1 else
            ("cluster", "a small cluster the skeleton also welded on --"
                        " tied to each other, not to the family's core")),
        judge=lambda gid, rows: (
            Bulk(reject="The skeleton was right after all: leave these"
                       " spellings on the family they were split from.",
                refusal="Already acted, on the next rebuild: each of these"
                        " moved because it was a single, lightly-attested"
                        " spelling with nothing else tying it to its family."
                        " Confirming records agreement and changes nothing;"
                        " rejecting is what puts one back.")
            if gid == "acted" else
            Bulk(reject="Leave this spelling on the family it currently"
                       " sits under.",
                refusal="Splitting acts on the next rebuild as soon as this"
                        " is confirmed, and every row names a different pair"
                        " of spellings resting on its own entry counts. Open"
                        " them.")),
        impact=lambda r: _int(r.get("entries")), impact_label="entries",
        group_head="Grouped by how far this has already gone",
        applier="etl.people.apply_family_key_splits, in the same rebuild"
                " pass as unify_families_by_index: it acts on every row at"
                " `acted` or `confirmed` and leaves `proposed` and"
                " `rejected` rows exactly as they stand.",
        acts="A confirmed or acted row moves every person on the old key"
             " whose surname is one of the listed spellings onto a new,"
             " distinct key, at the next rebuild. Nothing is deleted and no"
             " two components are ever merged into each other -- each row"
             " only ever separates a spelling from the family it was found"
             " sitting under with no evidence behind it.",
        banner="'de Insula' (Lisle) held 25 forms, 'grouped by sound alone'"
               " in the page's own words -- Isle, Lisle and Lyle genuinely"
               " among them, but so were Jussel and a piece of OCR damage,"
               " Ijaunceliui, that is not a spelling of anything. This file"
               " is what found the rest of that shape across the corpus."),
    Spec(
        name="places", filename="place_decisions.csv",
        title="Places: the same, or not",
        what="Two place spellings are one place, or are two places that must"
             " never be merged.",
        key=("name_a", "name_b"),
        subject=lambda r: f"{r.get('name_a', '')}  and  {r.get('name_b', '')}",
        facts=(("Verdict", "verdict"),),
        quotes=(("Why", "note"),),
        refs=lambda r: _one("place_name", r.get("name_a"))
        + _one("place_name", r.get("name_b")),
        group_of=by_col("verdict", {
            "same": "one place under two spellings",
            "distinct": "two places that must not be merged"}),
        judge=_place_judge,
        impact=lambda r: _int(r.get("_entries_a")) + _int(r.get("_entries_b")),
        impact_label="entries at either name",
        group_head="Grouped by what the row says",
        applier="etl.geofill, run by hand.",
        acts="Asymmetric, on purpose. A 'same' row folds the first spelling"
             " into the second and moves its entries, so it needs more than"
             " one pass's opinion: a human confirming it, or status=acted,"
             " which etl.placeaudit --settle writes only where the corpus"
             " answers on its own (one grounded place fits the spelling, it"
             " still fits alone when the bar is loosened by a letter, the"
             " editors' index does not seat the two apart, and the spelling is"
             " far rarer). A 'distinct' row only PREVENTS a merge, the"
             " reversible direction, so it acts at any status: the 41 distinct"
             " rows here are in force now.",
        banner="The largest single win in this queue is one row here. Confirm"
               " 'Tower' and 'Tower of London' as one place and 6,385 entries"
               " now sitting unpinned, with no county of their own, join the"
               " page that already has a coordinate. One row, and it needs a"
               " person: folding a place moves its entries, so nothing does"
               " it until someone says so. The count on the row itself is"
               " measured live against the corpus serving this page, so it"
               " holds after the next rebuild; a sentence like this one only"
               " holds until somebody rereads it (this one had drifted to"
               " 3,662 and 10,071, a previous build's numbers, until it was"
               " re-measured)."),
    Spec(
        name="place-folds-named", filename="place_fold_named.csv",
        title="One place named as another by a person",
        what="A location row that is another place's name misread, where no"
             " rule can see it: a name cut short has no coordinate and does"
             " not fold to the other's letters. A confirmed row folds the"
             " first into the second at view time; nothing is deleted.",
        key=("variant_slug", "head_slug"),
        subject=lambda r: (f"{r.get('variant_slug', '')}  is"
                           f"  {r.get('head_slug', '')}"),
        facts=(("Decided by", "decided_by"), ("On", "decided_on")),
        quotes=(("Why", "note"),),
        refs=lambda r: (_one("place", r.get("variant_slug"),
                             r.get("variant_slug"))
                        + _one("place", r.get("head_slug"), r.get("head_slug"))),
        judge=lambda gid, rows: NO_BULK,
        applier="etl.placefold --apply writes location_identity from the"
                " confirmed rows, beside the two finders' folds",
        acts="the first place's entries count under the second, and its page"
             " says it is the second as read there"),
    Spec(
        name="place-folds", filename="place_fold_decisions.csv",
        title="One place listed several times",
        what="Two location rows on one coordinate, or one name once spaces"
             " and punctuation are set aside. Either the second is the"
             " first's name misread -- in which case it is marked and"
             " collapsed at view time -- or they are two places, which is a"
             " different fault.",
        key=("variant_slug", "head_slug"),
        subject=lambda r: (f"{r.get('variant_name', '')}"
                           f"  read as  {r.get('head_name', '')}"),
        facts=(("Verdict", "verdict"), ("One name", "one_name"),
               ("Coordinate", "coordinate"),
               ("Entries on the variant", "variant_entries"),
               ("Index headwords: variant", "index_variant"),
               ("Index headwords: head", "index_head"),
               ("Editors cross-reference them", "editors_see_ref")),
        quotes=(("Why", "note"),),
        refs=lambda r: (_one("place", r.get("variant_slug"),
                             r.get("variant_name"))
                        + _one("place", r.get("head_slug"), r.get("head_name"))),
        group_of=by_col("verdict", {
            "index-silent": "the editors never set the variant as a place",
            "misreading": "the editors use the variant far more rarely",
            "same-word": "the two differ only in punctuation or spacing",
            "contested": "the editors set BOTH as places; the rolls do not say",
            "different-place": "the editors put them in counties that do not"
                               " overlap"}),
        judge=lambda gid, rows: NO_BULK,
        impact=lambda r: _int(r.get("variant_entries")),
        impact_label="entries on the smaller record",
        group_head="Grouped by what the editors' printed index says",
        applier="etl.placefold --apply writes location_identity; the pages"
                " read it through etl.canonical.",
        acts="NOTHING IS MERGED AND NOTHING IS DELETED. An acted row hides one"
             " location row from the lists of places and counts its entries"
             " under the other; both keep their page, their URL and their own"
             " reading, and one UPDATE undoes it. That is why a row the three"
             " tests settle is written `acted` rather than queued: the"
             " reversible direction may act (decision 5). A `contested` or"
             " `different-place` row is a question for a person and nothing"
             " acts on it -- Elham and Eltham are two real villages in Kent"
             " that the geocoder put on one dot, and the names score 0.909.",
        banner="Refusing costs two rows in a list. Accepting costs a place."),
    Spec(
        name="homonym-places", filename="homonym_places.csv",
        title="A place drawn at another place of its name",
        what="This location is drawn at a homonym the geocoder found first:"
             " hundreds of kilometres from every act the king sealed within"
             " three days of its own, or, for a place abroad, in England"
             " while the king was abroad and the regent sealed at home. The"
             " row proposes the county the editors' printed index gives and a"
             " point read from Wikidata, and says whether the king's"
             " itinerary agrees.",
        key=("slug",),
        subject=lambda r: (f"{r.get('name', '')}: {r.get('stored_county') or 'no county'}"
                           f"  to  {r.get('county') or 'unsettled'}"),
        facts=(("Verdict", "verdict"), ("Index", "county_from"),
               ("Proposed county", "county"), ("Latitude", "latitude"),
               ("Longitude", "longitude"), ("Authority", "source"),
               ("The corpus already has it as", "same_as"),
               ("Stored", "stored_point"), ("Stored from", "stored_source"),
               ("Canonical acts", "canonical_acts")),
        quotes=(("What the index says", "index_says"),
                ("What the itinerary says", "itinerary_says"),
                ("Why", "why")),
        refs=lambda r: _one("place", r.get("slug"), r.get("name")),
        group_of=by_col("verdict", {
            "proposed": "a county from the index and a point to draw it at",
            "unsettled": "the index does not say which place of the name",
            "refused: the index says another county":
                "the authority's place is not in the index's county"}),
        judge=lambda gid, rows: NO_BULK,
        impact=lambda r: _int(r.get("canonical_acts")),
        impact_label="canonical acts",
        group_head="Grouped by what the proposal can say",
        applier="",
        acts="Nothing, today. scripts/homonym_places.py wrote these rows and"
             " nothing reads them: the write of locations.county, latitude"
             " and longitude, with a revert, is the next item, and it will"
             " read confirmed rows only.",
        inert=True),
    Spec(
        name="external-sources", filename="external_sources.csv",
        title="Outside sources, and what their licences allow",
        what="An outside source was read, its terms were read, and this is"
             " what may be done with it.",
        key=("source",),
        subject=lambda r: r.get("source") or "",
        facts=(("Verdict", "verdict"), ("Checked on", "checked_on")),
        quotes=(("What it offers", "what_it_offers"),
                ("What was checked", "checked_what"), ("Reasoning", "note")),
        refs=lambda r: _one("url", r.get("url"), r.get("url")),
        group_of=by_col("verdict"), judge=_source_judge,
        group_head="Grouped by the verdict",
        applier="",
        acts="Nothing mechanical. This file is the record that a licence was"
             " read before anything was ingested, and confirming it is the"
             " countersignature.",
        inert=True),
    Spec(
        name="ia-candidates", filename="ia_candidates.csv",
        title="Internet Archive scans found, not yet read",
        what="The Archive holds this scan of a volume the corpus does not have.",
        key=("identifier",),
        subject=lambda r: r.get("title") or r.get("identifier") or "",
        facts=(("Series", "series"), ("Reign", "reign"),
               ("First year", "year_first"), ("Last year", "year_last"),
               ("Archive identifier", "identifier"),
               ("Has a text layer", "has_text")),
        quotes=(("Note", "note"),),
        refs=lambda r: _one("url", r.get("url"), r.get("identifier"))
        + _one("ia", r.get("identifier")),
        group_of=by_col("series", prefix="scans of the "),
        judge=_ia_judge,
        group_head="Grouped by series",
        applier="etl.aalt.acquire, when a download is run.",
        acts="THE GATE IS INVERTED HERE TOO. acquire downloads every candidate"
             " whose status is proposed OR confirmed, so confirming changes"
             " nothing. Rejecting is what acts: it keeps the scan out."),
    Spec(
        name="network-families", filename="network_families.csv",
        title="Families the shared-entry network agrees with",
        what="The people this project has grouped under one surname really do"
             " turn up in each other's entries more than chance would put them"
             " there, so the grouping has something behind it.",
        key=("surname_key",),
        subject=lambda r: r.get("label") or r.get("surname_key") or "",
        facts=(("What the network says", "verdict"),
               ("How far the evidence goes", "confidence"),
               ("People in the family", "members"),
               ("Of those, in the network", "members_in_graph"),
               ("Spellings", "spellings"),
               ("Pairs that could share an entry", "pairs_possible"),
               ("Pairs that do", "pairs_observed"),
               ("Evidence found", "mass_observed"),
               ("Evidence expected by chance", "mass_expected")),
        quotes=(("What the machine measured", "evidence"), ("Note", "note")),
        refs=lambda r: entry_refs(r),
        group_of=by_col("verdict", {
            "too quiet to test": "too few people, or too few shared entries,"
                                 " for the measure to say anything"}),
        judge=_network_judge,
        tier_col="confidence",
        impact=lambda r: _int(r.get("members")), impact_label="people in the family",
        group_head="Grouped by what the network could say",
        applier="",
        acts="Nothing. etl.network writes this file and reads none of it back,"
             " so a decision does not merge or split anybody. It records that"
             " a person has looked at a surname group and what they made of"
             " it. Read the group counts above before spending time here: the"
             " largest group is usually the one the measure could not run on.",
        inert=True),
    Spec(
        name="network-family-splits", filename="network_family_splits.csv",
        title="Spellings tested against the family holding them",
        what="This spelling sits inside a surname family, and this is whether"
             " the people who bear it share entries with the rest of that"
             " family or stand apart from it.",
        key=("surname_key", "spelling"),
        subject=lambda r: f"{r.get('spelling', '')}, inside "
                          f"{r.get('label') or r.get('surname_key', '')}",
        facts=(("What the network says", "verdict"),
               ("How far the evidence goes", "confidence"),
               ("People spelled this way", "bearers"),
               ("Of those, in the network", "bearers_in_graph"),
               ("Evidence found", "mass_observed"),
               ("Evidence expected by chance", "mass_expected")),
        quotes=(("What the machine measured", "evidence"), ("Note", "note")),
        refs=lambda r: entry_refs(r),
        group_of=by_col("verdict", {
            "too quiet to test": "too few bearers, or too few shared entries,"
                                 " for the measure to say anything"}),
        judge=_network_judge,
        tier_col="confidence",
        impact=lambda r: _int(r.get("bearers")),
        impact_label="people spelled this way",
        group_head="Grouped by what the network could say",
        applier="",
        acts="Nothing. Nothing reads this file. Read the group counts above"
             " before spending time here: most of these rows are rows the"
             " measure could not run on, and the few that argue against a"
             " grouping already in place are the ones worth opening.",
        inert=True),
    Spec(
        name="network-edge-review", filename="network_edge_review.csv",
        title="Network links, sampled to be read",
        what="Two people the network joins because they share entries, drawn"
             " as a sample to be read against the entry that joins them.",
        key=("a_slug", "b_slug"),
        subject=lambda r: f"{r.get('a_name', '')}  and  {r.get('b_name', '')}",
        facts=(("How far the evidence goes", "confidence"),
               ("Entries they share", "entries"),
               ("First year", "window_first"), ("Last year", "window_last"),
               ("Verdict, once read", "verdict")),
        quotes=(("The entry that joins them", "quote"), ("Note", "note")),
        refs=lambda r: _one("person_name", r.get("a_slug"), r.get("a_name"))
        + _one("person_name", r.get("b_slug"), r.get("b_name"))
        + _one("entry", r.get("entry_slug"), "the entry, in full"),
        group_of=by_col("confidence", {
            "exact": "the strongest links the network drew",
            "inferred": "links drawn with evidence, unconfirmed",
            "uncertain": "the weakest links the network drew"}),
        judge=lambda gid, rows: Bulk(
            refusal="This file IS the reading. It is a sample drawn so that"
                    " somebody would read the quoted entry and say whether the"
                    " two names in it are really joined; a group action would"
                    " be the one thing it was built to prevent."),
        tier_col="confidence",
        impact=lambda r: _int(r.get("entries")), impact_label="entries",
        group_head="Grouped by how far the link's evidence goes",
        applier="",
        acts="Nothing, and that is the point: this is a measuring stick, not a"
             " queue. Reading it tells you how often the network is right at"
             " each of its three levels, which is the number the other two"
             " network files have to be read against.",
        inert=True),
    Spec(
        name="intercessor-identities", filename="intercessor_identities.csv",
        title="Who the askers were",
        what="A name the calendars write after \"at the instance of\" or \"at"
             " the request of\", and who that is: a queen, from the reign and"
             " the words, or the one person record of that name whose dates"
             " overlap the years it asks in.",
        key=("asker",),
        subject=lambda r: r.get("asker", ""),
        facts=(("Intercessions", "intercessions"), ("Years", "years"),
               ("Reigns", "reigns"), ("Kind of asker", "kind"),
               ("Proposed", "proposal"),
               ("Person records of that name and date", "candidates"),
               ("That record's flag", "candidate_flag")),
        quotes=(("As the calendar writes it most often", "commonest_phrase"),
                ("Note", "note")),
        refs=lambda r: _one("person_name", r.get("candidate"), r.get("asker"))
        + sum((_one("entry", s, "an entry it asks in")
               for s in (r.get("examples") or "").split()), []),
        group_of=lambda r: (
            ("queen", "a queen, from the reign and the words")
            if r.get("proposal") and not r.get("candidate") else
            ("record", "one person record, flagged as more than one man:"
                       " say which man")
            if r.get("candidate") else
            ("none", "no proposal: a title alone, or a name the person layer"
                     " spells another way")),
        judge=lambda gid, rows: Bulk(
            refusal="Each row names one person. A group action would name a"
                    " hundred people at once, which is the identification"
                    " this file exists to have read."),
        impact=lambda r: _int(r.get("intercessions")),
        impact_label="intercessions",
        group_head="Grouped by what the machine could propose",
        applier="",
        acts="Nothing yet. It feeds the paper proposed in"
             " docs/NETWORK_PAPER_2026-11-09.md, which counts an asker as"
             " identified only once the row is confirmed.",
        inert=True),
    Spec(
        name="page-citations", filename="page_citation_decisions.csv",
        title="Cross references the machine could not close",
        what="This entry cites a page of another volume, and where that page"
             " lands could not be settled: the date matched more than one act,"
             " or the corpus holds the book twice.",
        key=("entry_slug", "quoted", "page"),
        subject=lambda r: f"{r.get('quoted', '')}, in {r.get('entry_slug', '')}",
        facts=(("How far it was resolved", "outcome"),
               ("Page cited", "page"), ("Volume it lands in", "volume"),
               ("Entry it lands on", "target_slug")),
        quotes=(("The words in the entry", "quoted"),
                ("What the machine worked out", "note")),
        refs=lambda r: _one("entry", r.get("entry_slug"), "the citing entry")
        + _one("entry", r.get("target_slug"), "the entry it would point at")
        + _one("volume", r.get("volume")),
        group_of=by_col("outcome", {
            "volume": "carried as far as the volume, and no further",
            "page": "carried to a printed page",
            "entry": "carried to one entry"}),
        judge=lambda gid, rows: Bulk(
            refusal={
                "volume": "Each of these names a different volume, chosen by"
                          " matching the citing entry's date against what each"
                          " volume covers. Agreeing to them together would be"
                          " agreeing to a different date match every row.",
                "page": "A printed page number in one book is not the same"
                        " page in another printing of it, and which printing"
                        " this corpus holds is the question on each row.",
            }.get(gid, "Ten rows, each landing on a named entry that is either"
                       " the right one or is not. Open them.")),
        group_head="Grouped by how far the reference was carried",
        applier="",
        acts="Nothing. etl.pagecites writes this file and never reads it back,"
             " so a confirmed row does not make the link on the entry page. It"
             " records which of these were read and how they came out.",
        inert=True),
    Spec(
        name="wayback-volumes", filename="wayback_candidates.csv",
        title="Volumes preserved only in the Wayback Machine",
        what="A printed volume the corpus wants survives on a website that has"
             " gone, and the Internet Archive's copy of that site still has it.",
        key=("site", "volume"),
        subject=lambda r: f"{r.get('series', '')} {r.get('volume', '')},"
                          f" {r.get('year_first', '')} to"
                          f" {r.get('year_last', '')}",
        facts=(("Series", "series"), ("Reign", "reign"),
               ("First year", "year_first"), ("Last year", "year_last"),
               ("Printed pages", "pages"),
               ("First page held", "page_first"),
               ("Last page held", "page_last"),
               ("Site it was published on", "site")),
        quotes=(("The terms the site set", "note"),),
        refs=lambda r: _one("url", r.get("index_url"), r.get("index_url")),
        group_of=by_col("reign", prefix="the reign of "),
        judge=lambda gid, rows: Bulk(
            refusal="THE GATE IS INVERTED. etl.aalt.acquire plans every volume"
                    " whose status is proposed or confirmed, so confirming"
                    " changes nothing. Rejecting keeps one named volume out of"
                    " the corpus, and which volume that is is the whole"
                    " question."),
        impact=lambda r: _int(r.get("pages")), impact_label="printed pages",
        group_head="Grouped by reign",
        applier="etl.aalt.acquire.load_wayback_plan, when a download is run.",
        acts="THE GATE IS INVERTED, as it is for the Archive candidates. The"
             " plan takes every row that is proposed or confirmed, so"
             " confirming records agreement and changes nothing. Rejecting is"
             " what acts: it keeps that volume out of the plan."),
    Spec(
        name="place-identity", filename="place_identity_decisions.csv",
        title="One spelling read as another",
        what="A place spelling was about to be read as a different spelling,"
             " and the printed indexes say whether that is a misreading of one"
             " place or the names of two.",
        key=("spelling", "read_as"),
        subject=lambda r: f"{r.get('spelling', '')}  read as "
                          f"{r.get('read_as', '')}",
        facts=(("Verdict", "verdict"),
               ("Times the indexes set this spelling", "index_spelling"),
               ("Times they set the other", "index_read_as"),
               ("How much rarer this spelling is", "rarity"),
               ("Counties for this spelling", "counties_spelling"),
               ("Counties for the other", "counties_read_as"),
               ("The editors print a see reference", "editors_see_ref"),
               ("Written", "written")),
        quotes=(("Why", "note"),),
        refs=lambda r: _one("place_name", r.get("spelling"))
        + _one("place_name", r.get("read_as")),
        group_of=by_col("verdict", {
            "different-place": "the editors put the two in counties that do"
                               " not overlap: two places",
            "contested": "the counties overlap and both spellings are well"
                         " set: the rolls do not say"}),
        judge=_identity_judge,
        impact=lambda r: _int(r.get("index_spelling")) + _int(r.get("index_read_as")),
        impact_label="index lines",
        group_head="Grouped by what the printed indexes say",
        applier="",
        acts="Nothing. etl.placeaudit works the same verdict out afresh from"
             " the indexes every time it runs, and never reads this file back,"
             " so a decision here is one person's note that the row was read.",
        inert=True),
    Spec(
        name="place-folds", filename="place_fold_conflicts.csv",
        title="One folded name, several places claiming it",
        what="Several places fold to one name, so a merge on that name would"
             " join places that are not the same place.",
        key=("fold",),
        subject=lambda r: r.get("fold") or "",
        facts=(("Places claiming it", "claimants"), ("Verdict", "verdict"),
               ("Of those, grounded in the indexes", "grounded"),
               ("Named by an index", "named_by_index"),
               ("Counties", "counties"),
               ("Furthest apart, km", "max_km"),
               ("Entries each holds", "entry_counts")),
        quotes=(("Why", "note"),),
        refs=lambda r: [{"kind": "place_name", "key": s.strip(), "label": s.strip()}
                        for s in (r.get("claimants") or "").split("|")
                        if s.strip()],
        group_of=by_col("verdict", {
            "scanner-copies": "the claimants are one place the scanner wrote"
                              " several ways",
            "two-places": "the claimants are genuinely different places",
            "unsupported": "no printed index grounds any claimant",
            "half-a-headword": "the fold is half of a printed headword"}),
        judge=_fold_judge,
        impact=lambda r: _sum_list(r.get("entry_counts")),
        impact_label="entries across claimants",
        group_head="Grouped by what the claimants turned out to be",
        applier="",
        acts="Nothing. This file is the audit's report on where a name fold"
             " would go wrong; the folding code asks etl.placeaudit its"
             " question directly and never opens this file.",
        inert=True),
    Spec(
        name="geocode-disputes", filename="place_geocode_disputes.csv",
        title="Coordinates the gazetteer got wrong",
        what="A place was given a coordinate by matching a modern name, and the"
             " match does not hold: 'Rome' was pinned to Frome in Somerset.",
        key=("medieval_name",),
        subject=lambda r: f"{r.get('medieval_name', '')}  pinned to "
                          f"{r.get('matched_name', '')}",
        facts=(("What went wrong", "verdict"),
               ("Sharing the same dot", "shares_dot_with"),
               ("Words the match dropped", "dropped_words"),
               ("County", "county"), ("Country", "country")),
        quotes=(("Why", "note"),),
        refs=lambda r: _one("place_name", r.get("medieval_name")),
        group_of=by_col("verdict", {
            "one-dot-many-names": "one coordinate is serving several different"
                                  " medieval names",
            "dropped-the-qualifier": "the match threw away the words that said"
                                     " which place it was",
            "matched-a-different-word": "the match landed on a different word"
                                        " altogether"}),
        judge=_geocode_judge,
        group_head="Grouped by what went wrong with the match",
        accept_label="Keep the dot", reject_label="Drop the dot",
        applier="etl.locations, through refuted_gazetteer_keys and"
                " disputed_gazetteer_keys, on every rebuild that geocodes.",
        acts="READ THE TWO BUTTONS, NOT THE VERDICT. On this file 'confirmed'"
             " does not mean 'the row is right', it means THE DOT IS RIGHT and"
             " the audit was wrong, so the coordinate is kept. 'rejected' means"
             " the dot is wrong and the place loses its coordinate, whatever"
             " the verdict says. The place keeps its page either way; only the"
             " map pin moves. Undecided, the audit's own rule stands: the 20"
             " 'one-dot-many-names' places have no pin now, the 20"
             " 'matched-a-different-word' places keep a pin marked uncertain,"
             " and the 58 others keep a pin outright."),
    Spec(
        name="place-suspensions", filename="place_suspensions.csv",
        title="A suspended place-name, read out",
        what="A place spelling ends in the clerk's own suspension mark"
             " (\"Glouc'\"), and this is what the mark-stripped stem is a"
             " spelling of, or a prefix of a spelling of, on the evidence.",
        key=("suspended",),
        subject=lambda r: f"{r.get('suspended', '')}  ->  "
                          f"{r.get('target') or '(no candidate)'}",
        facts=(("Verdict", "verdict"), ("How it was reached", "tier"),
               ("Entries", "entries"),
               ("The stem is an attested spelling", "equal_match"),
               ("Index cross-reference volumes", "index_volumes"),
               ("Volumes shared with the target", "shared_volumes"),
               ("The suspended form's own volumes", "total_volumes"),
               ("Every candidate considered", "candidates")),
        quotes=(("Why", "note"),),
        refs=lambda r: _one("place_name", r.get("suspended"))
        + _one("place_name", r.get("target")),
        group_of=by_col("verdict", {
            "exact": "settled, and already acted in place_decisions.csv",
            "inferred": "a real candidate, proposed and not decided",
            "uncertain": "no candidate, or more than one, and nothing here"
                        " sorts them"}),
        judge=_suspension_judge,
        impact=lambda r: _int(r.get("entries")), impact_label="entries",
        group_head="Grouped by what the evidence could settle",
        applier="etl.placesuspensions, at derivation time: an EXACT verdict"
                " is written straight into place_decisions.csv as"
                " status=acted, so that file -- not this one -- is what a"
                " rebuild's etl.geofill reads.",
        acts="Nothing directly. This file is the evidence for a verdict"
             " etl.placesuspensions already acted on (EXACT, in"
             " place_decisions.csv) or proposed (INFERRED, UNCERTAIN,"
             " nowhere else yet). A decision here is a note that the row was"
             " read; to undo a wrong EXACT row, reject it in"
             " place_decisions.csv, where the fold actually happens.",
        inert=True,
        banner="170 places sit under a spelling nobody meant as a name -- the"
               " scribe's own suspension mark, \"Glouc'\" for Gloucestre."
               " 79 are already settled and acted, entries and all; 20 more"
               " are real candidates waiting on a person; 71, 1,345 entries"
               " worth, are genuinely unclear and say so."),
    Spec(
        name="place-column-words", filename="place_column_words.csv",
        title="Words that bleed into a place name",
        what="This word turns up stuck to the front or the back of place names"
             " because the scanner read across a column rule, and is not part"
             " of the name.",
        key=("word", "side"),
        subject=lambda r: f"{r.get('word', '')}, {r.get('side', '')} the name",
        facts=(("What it is", "kind"), ("Which end", "side"),
               ("Share of places written without it", "share_without"),
               ("Places written with it", "written_with"),
               ("Places written without it", "written_without"),
               ("Places it touches", "places"),
               ("Times an index files it as a place", "index_place"),
               ("Times an index files it as a person", "index_person"),
               ("Times it opens a body of people", "opens_bodies"),
               ("Written as a place in its own right", "written_as_a_place")),
        quotes=(("Places it was seen on", "examples"), ("Note", "note")),
        refs=lambda r: _one("search", r.get("word")),
        group_of=by_col("kind", {
            "bleed": "a stray from the neighbouring column, and nothing else",
            "both": "sometimes a stray and sometimes part of the name",
            "part-of-the-name": "part of the name, and never a stray",
            "too-rare-to-say": "too few uses to say either way"}),
        judge=_placeword_judge, tier_col="kind",
        impact=lambda r: _int(r.get("written_with")),
        impact_label="places carrying the word",
        group_head="Grouped by what the corpus says the word is",
        applier="etl.placewords.load, reached from etl.locations, on every"
                " rebuild that reads a place name.",
        acts="THE GATE IS INVERTED, and only for the 'bleed' rows. load() takes"
             " every 'bleed' row that is not rejected, so those words are"
             " already being stripped off the ends of place names corpus wide."
             " Confirming one records agreement and changes nothing. Rejecting"
             " one puts the word back. Rows of any other kind do nothing at"
             " all, in either direction, until somebody edits the kind column"
             " to 'bleed'."),
    Spec(
        name="forename-forms", filename="forename_forms.csv",
        title="Two spellings of one forename",
        what="These two ways of writing a forename are one name, and a person"
             " recorded under either should be found under both.",
        key=("variant", "canonical"),
        subject=lambda r: f"{r.get('variant', '')}  is  "
                          f"{r.get('canonical', '')}",
        facts=(("How sure", "confidence"), ("On what", "basis"),
               ("Times the calendars write the first", "variant_seen"),
               ("Times they write the second", "canonical_seen"),
               ("Share of the first written as a forename",
                "variant_share_forename"),
               ("Share of the second written as a forename",
                "canonical_share_forename"),
               ("What the first word is", "variant_kind"),
               ("Index volumes printing the pair", "index_volumes"),
               ("Writs printing the two in one bracket", "gloss_writs"),
               ("Families carrying both spellings", "same_person"),
               ("One stem, two Latin endings", "latin_ending")),
        quotes=(("The evidence", "evidence"), ("Note", "note")),
        refs=lambda r: entry_refs(r, "example_entries", "Where to read one")
        + _one("search", r.get("variant")),
        group_of=by_col("confidence", {
            "exact": "the editors printed the equation themselves",
            "inferred": "the rolls say it and no editor did",
            "uncertain": "nothing on the page settles it"}),
        judge=_forename_judge, tier_col="confidence",
        impact=lambda r: _int(r.get("variant_seen")) + _int(r.get("canonical_seen")),
        impact_label="attestations",
        group_head="Grouped by what the evidence is worth",
        applier="etl.forenames.forename_key, reached from etl.people,"
                " etl.name_resolution and the site's own name grouping, on"
                " every rebuild.",
        acts="THE GATE IS INVERTED, and only for the 'exact' rows. load() takes"
             " every 'exact' row that is not rejected, so those spellings are"
             " already folding into one name corpus wide. Confirming one"
             " records agreement and changes nothing. Rejecting one separates"
             " the two names again. An 'inferred' or 'uncertain' row does"
             " nothing at all until it is confirmed, and confirming one starts"
             " the fold."),
    Spec(
        name="index-name-pairs", filename="index_name_pairs.csv",
        title="A surname, or a manor with the same name",
        what="The printed indexes head these two spellings as one name, and the"
             " machine reads the second as a place rather than a man, so it"
             " will not merge the people indexed under them.",
        key=("canonical", "variant"),
        subject=lambda r: f"{r.get('canonical', '')}  and  "
                          f"{r.get('variant', '')}",
        facts=(("Volumes printing the pair", "volumes"),
               ("Printed in", "printed_in")),
        quotes=(("Why the machine refused it", "note"),),
        refs=lambda r: _one("person_name", r.get("canonical"))
        + _one("person_name", r.get("variant"))
        + _one("place_name", r.get("variant")),
        group_of=by_col("volumes", prefix="printed in this many volumes: "),
        judge=_index_pair_judge,
        impact=lambda r: _int(r.get("volumes")),
        impact_label="volumes printing the pairing",
        group_head="Grouped by how many volumes print the pairing",
        applier="etl.people.index_surname_pairs, on every rebuild.",
        acts="ACCEPTING IS THE DIRECTION THAT ACTS. A confirmed row admits the"
             " pairing, so the people indexed under the variant spelling merge"
             " into the people indexed under the head. A rejected row records"
             " agreement with the refusal, which is what already happens while"
             " a row sits undecided, so rejecting changes nothing today; it"
             " fixes the answer against a later change of rule."),
    Spec(
        name="women-names", filename="women_names.csv",
        title="Women, and the names the rolls give them",
        what="This is the name a woman in this entry went by, and this is the"
             " clause it was read from.",
        key=("entry_slug", "woman", "name", "basis", "related_name"),
        subject=lambda r: r.get("woman") or r.get("name") or "",
        facts=(("How the name was got", "basis"),
               ("How far the evidence goes", "tier"),
               ("Named as", "relationship"),
               ("Of", "related_name"),
               ("Other readings that stand", "alternatives")),
        quotes=(("The entry's own words", "source_text"),
                ("What the machine noticed", "note")),
        refs=lambda r: _one("entry", r.get("entry_slug"),
                            "the entry this was read from"),
        group_of=_women_group, judge=_women_judge, tier_col="tier",
        group_head="Grouped by where the name came from",
        applier="",
        acts="Nothing. No module reads this file, so no decision here changes a"
             " page. What it records is which of these readings a person has"
             " looked at, and that is worth having: the women in this corpus"
             " are named through the men around them, and this file is the only"
             " place the two are told apart.",
        inert=True),
    Spec(
        name="gazetteer-ghosts", filename="gazetteer_ghosts.csv",
        title="Places on the map that are not places",
        what="This record is being treated as a place and dating entries with"
             " it, and it is a regnal year, a formula, an ordinary noun, or a"
             " real place with its letters missing.",
        key=("slug",),
        subject=lambda r: r.get("name") or r.get("slug") or "",
        facts=(("What it really is", "kind"), ("County", "county"),
               ("Entries it dates", "dating_entries"),
               ("Mentions", "mentions"),
               ("What it should be instead", "suggested_target"),
               ("Already in the places file", "already_in_place_decisions")),
        quotes=(("What the machine read", "evidence"), ("Note", "note")),
        refs=lambda r: _one("place", r.get("slug"), r.get("name"))
        + _one("place_name", r.get("suggested_target")),
        group_of=by_col("kind", _GHOST_LABELS), judge=_ghost_judge,
        impact=lambda r: _int(r.get("dating_entries")), impact_label="entries it dates",
        group_head="Grouped by what the record turned out to be",
        applier="",
        acts="Nothing. No module reads this file. The repairs it proposes are"
             " made in place_decisions.csv and county_decisions.csv, which do"
             " have appliers, so a confirmed row here is the finding and the"
             " repair still has to be written there.",
        inert=True),
    Spec(
        name="entries-not-entries", filename="entries_not_entries.csv",
        title="Records that are the book's index, not a writ",
        what="This record is not a writ: it is the printed volume's own index"
             " or table, read as though it were an entry.",
        key=("slug",),
        subject=lambda r: r.get("slug") or "",
        facts=(("What it is", "verdict"), ("Words", "words"),
               ("Cross references", "see_refs"),
               ("Citations per 100 words", "cites_per_100w"),
               ("Turns into the index at word", "back_matter_from_word")),
        quotes=(("How it opens", "opens_with"),
                ("Where it turns", "turns_at"), ("Note", "note")),
        refs=lambda r: _one("entry", r.get("slug"), "the record itself"),
        group_of=by_col("verdict", {
            "all-back-matter": "the whole record is index and cross references",
            "runs-into-back-matter": "it starts as a writ and runs into the"
                                     " index partway through"}),
        judge=_backmatter_judge,
        impact=lambda r: _int(r.get("words")), impact_label="words in the record",
        group_head="Grouped by how much of the record is apparatus",
        applier="",
        acts="Nothing. etl.backmatter's test is used live by other passes, but"
             " no module opens this file, so a decision here does not take a"
             " record out of the corpus. It records which of these were read.",
        inert=True),
    Spec(
        name="source-hunt", filename="source_hunt.csv",
        title="Years with no entries, and where the book is",
        what="The corpus has no entries for these years, and this is why: the"
             " printed volume is in copyright, or gated, or held and unread, or"
             " the roll was never kept.",
        key=("roll", "years"),
        subject=lambda r: f"{r.get('roll', '')} {r.get('years', '')}",
        facts=(("Printed volume", "printed_volume"),
               ("Published", "published"),
               ("Public domain in the US", "pd_us"),
               ("Where the corpus stands", "corpus"),
               ("Best open source", "best_open_source"),
               ("Checked on", "checked_on")),
        quotes=(("What was checked", "checked_what"), ("Reasoning", "note")),
        refs=lambda r: _one("url", r.get("url"), r.get("url")),
        group_of=by_col("verdict", {
            "a-public-scan": "an open scan exists and the gap is ours to close",
            "b-gated": "a scan exists behind a gate we may not automate",
            "c-in-copyright": "the printed volume is still in copyright",
            "d-never-recorded": "no roll was kept for these years"}),
        judge=_source_hunt_judge,
        group_head="Grouped by why the years are missing",
        applier="",
        acts="Nothing mechanical. This file is the answer to 'why does the site"
             " stop here', and confirming a row is the countersignature on one"
             " year's answer. docs/SOURCE_HUNT.md is written from it.",
        inert=True),
    Spec(
        name="vch-volumes", filename="vch_volumes.csv",
        title="County history volumes, and their rights",
        what="This volume of the Victoria County History was found, its rights"
             " were read, and this is whether it may be opened.",
        key=("identifier",),
        subject=lambda r: r.get("title") or r.get("identifier") or "",
        facts=(("County", "county"), ("Volume", "volume"),
               ("Rights", "rights"), ("Year on the title page", "imprint_year"),
               ("Year in the catalogue", "catalogue_year"),
               ("How the year was got", "year_basis"),
               ("Restricted at the Archive", "ia_restricted"),
               ("Has a text layer", "has_text"),
               ("Has a page index", "has_page_index")),
        quotes=(("Note", "note"),),
        refs=lambda r: _one("url", r.get("url"), r.get("identifier"))
        + _one("ia", r.get("identifier")),
        group_of=by_col("rights", {
            "public-domain": "public domain, and may be read",
            "in-copyright": "in copyright, and is not opened",
            "not-a-county-volume": "not a county history volume at all",
            "unclear": "the rights could not be settled"}),
        judge=_vch_volume_judge, tier_col="rights",
        group_head="Grouped by what the rights allow",
        applier="etl.aalt.parse_vch.public_domain_volumes, whenever the county"
                " histories are read.",
        acts="THE GATE IS INVERTED, and it is fenced by the rights column"
             " first. parse_vch opens every volume that is public domain AND"
             " not rejected, so confirming a public domain volume changes"
             " nothing and rejecting one keeps it shut. A volume of any other"
             " rights is never opened whatever is written here."),
    Spec(
        name="vch-houses", filename="vch_houses.csv",
        title="Religious houses printed in the county histories",
        what="This numbered section of a printed county history is a religious"
             " house, of this kind, at this place, of this order.",
        key=("key",),
        subject=lambda r: r.get("name") or r.get("key") or "",
        facts=(("Kind", "kind"), ("Order", "order"),
               ("How the order was got", "order_basis"),
               ("County", "county"), ("Place", "place"),
               ("Founded", "founded"), ("Dissolved", "dissolved"),
               ("Volume", "vch_volume"), ("Section number", "vch_number")),
        quotes=(("The printed heading", "heading"),
                ("What the page says about the founding", "founded_evidence"),
                ("What it says about the dissolution", "dissolved_evidence"),
                ("Note", "note")),
        refs=lambda r: _one("place_name", r.get("place"))
        + _one("url", r.get("page_url"), "the printed page at the Archive"),
        group_of=by_col("kind", prefix="printed as a "),
        judge=_vch_house_judge,
        group_head="Grouped by the kind of house",
        applier="etl.aalt.vch_link, as the printed side of its matching.",
        acts="Nothing a decision changes. vch_link reads every row of this file"
             " whatever its status, so rejecting one does not keep it out of"
             " the matching. What a decision records is that a person read the"
             " printed heading and agreed with what was made of it.",
        inert=True),
    Spec(
        name="vch-house-links", filename="vch_house_links.csv",
        title="A house in the rolls, and its printed county history",
        what="This religious house in the rolls is the house a printed county"
             " history writes about, so the history's order and dates belong"
             " to it.",
        key=("key",),
        subject=lambda r: f"{r.get('house_name', '')}  is  "
                          f"{r.get('vch_name', '')}",
        facts=(("In the rolls", "house_name"),
               ("Its county", "house_county"), ("Its kind", "house_kind"),
               ("Times the rolls name it", "house_mentions"),
               ("In the county history", "vch_name"),
               ("Its county", "vch_county"), ("Its kind", "vch_kind"),
               ("Order the history gives", "vch_order"),
               ("Order this would set", "proposed_order"),
               ("Founded", "vch_founded"), ("Dissolved", "vch_dissolved"),
               ("Matched on", "matched_on"),
               ("Other sections that also fit", "rivals"),
               ("Volume", "vch_volume"), ("Page", "vch_page")),
        quotes=(("What agrees", "evidence"), ("Note", "note")),
        refs=lambda r: _one("url", r.get("vch_page_url"),
                            "the printed page at the Archive"),
        group_of=by_col("confidence", {
            "confirmed": "name, county, and kind or place, all agree",
            "probable": "name and county agree, and nothing else could be"
                        " checked",
            "possible": "the name agrees and little else"}),
        judge=_vch_link_judge, tier_col="confidence",
        impact=lambda r: _int(r.get("house_mentions")),
        impact_label="mentions in the rolls",
        group_head="Grouped by how much of the match agrees",
        applier="",
        acts="Nothing. No module reads this file, so a confirmed link does not"
             " yet put a founding date or an order on a house. It is a decision"
             " on the record, and the tier column here is the machine's word"
             " for how good the match is, not a decision: every row of it says"
             " status=proposed.",
        inert=True),
    Spec(
        name="kin-roles", filename="kin_roles.csv",
        title="Relationship words",
        what="This word in the rolls is a marriage, a family tie or neither,"
             " and the other party stands above, beside or below.",
        key=("role",),
        subject=lambda r: r.get("role") or "",
        facts=(("Rows in the corpus", "rows"),
               ("Rows naming a person record", "linked"),
               ("People carrying it", "people"),
               ("Kind", "kind"), ("Where the other party stands", "side"),
               ("Word on the other end", "other_is"),
               ("How that word got there", "other_is_basis"),
               ("Rows with a marriage or dower, per cent", "with_marriage"),
               ("Rows with an inheritance, per cent", "with_inheritance"),
               ("Rows with no event, per cent", "no_event"),
               ("Other party's first year, less this one's",
                "years_other_minus_self"),
               ("Pairs where the other is later", "other_later"),
               ("Pairs where the other is earlier", "other_earlier")),
        quotes=(("Why", "note"),),
        group_of=by_col("kind", {
            "marriage": "a marriage: the clause carries a marriage or a dower",
            "family": "a family tie",
            "other": "neither: no kin event and no counterpart recorded"}),
        judge=lambda gid, rows: Bulk(
            refusal="Twenty words, and the six the mirror writer defaults on"
                    " (mother, uncle, aunt, nephew, niece, heir) are exactly"
                    " the ones a rule would get wrong. Every row is opened."),
        impact=lambda r: _int(r.get("linked")),
        impact_label="rows naming a person record",
        group_head="Grouped by what the events on the clause say it is",
        applier="web.circle reads this file on every relationship map, through"
                " etl.kinwords.load.",
        acts="`kind` decides which of the three chips a relationship falls"
             " under, and `side` where the other person is drawn. Rejecting a"
             " row drops the word to the outside of the map, where it still"
             " carries the rolls' own phrase.",
        banner="The generation of `father` and `son` rests on one measurement,"
               " `daughter`, carried across the counterparts the corpus"
               " recorded. The six defaulted words are placed level for want"
               " of evidence, and a curator can say better.",
        inert=False),
    Spec(
        name="head-year-disagreements",
        filename="head_year_disagreements.csv",
        title="A running head that disagrees with itself",
        what="This Calendar running head prints a regnal year and a calendar"
             " year that cannot both be right, and the calendar year is the"
             " one to keep.",
        key=("volume_code", "read_as", "printed_year"),
        subject=lambda r: (f"read {r.get('read_as', '')}, prints"
                           f" {r.get('printed_year', '')}"
                           f"  \u2014 {r.get('volume_code', '')}"),
        facts=(("Volume", "volume_code"),
               ("Regnal year the scan read", "read_as"),
               ("Calendar year the same head prints", "printed_year"),
               ("Regnal year that calendar year is", "implies_regnal"),
               ("Years the book states for this volume", "printed_span"),
               ("Printed year inside them", "printed_year_in_span"),
               ("Regnal year inside them", "read_as_in_span"),
               ("Entries under this head", "entries"),
               ("What the printed span can settle", "verdict")),
        quotes=(("The head, as the scan reads it", "head"),
                ("Why", "note")),
        refs=lambda r: (_one("volume", r.get("volume_code"))
                        + _one("entry", r.get("first_slug"),
                               "the first entry under it")
                        + _one("entry", r.get("last_slug"),
                               "the last entry under it")),
        group_of=by_col("verdict", {
            "printed-year-wins": "the volume's own printed years agree the"
                                 " calendar year is the sound one",
            "open": "nothing independent can weigh in yet"}),
        judge=lambda gid, rows: NO_BULK,
        impact=lambda r: _int(r.get("entries")), impact_label="entries",
        group_head="Grouped by what the volume's printed years can settle",
        applier="",
        acts="Nothing today, and that is the decision being asked for."
             " `etl.aalt.parse_calendar` already REFUSES such a head, so on"
             " the next parse the entries under it inherit the neighbouring"
             " head instead of a misread digit \u2014 measured, that moves 377"
             " entries back inside their volume's printed years and 0"
             " outside. Going further and ADOPTING the year the head prints"
             " would re-date up to 1,837 entries on the strength of one"
             " number, which is why it is a row here and not a pass.",
        banner="The page prints the disproof beside the misreading. Read the"
               " head quoted on each row: \"36 EDWARD HI.\u2014 PARTI. 1361.\""
               " is 35 Edward III, not 36. Where the volume has years read"
               " off the book, 18 of the rows carry that as an independent"
               " verdict; 13 more have BOTH numbers outside their volume,"
               " which is a different shape worth looking at \u2014 it could be"
               " a page bound in from another book"
               " (docs/review/2026-09-29-the-head-that-disagrees-with-"
               "itself.md).",
        inert=True),
)


# The scan choice files are one shape repeated: for each printed volume the
# Archive holds more than once, which scan was read the fuller and which were
# set aside. Nine files, written by one pass, so they are described once here
# rather than nine times by hand. `scan_duplicates.csv` stays hand written
# above because it is the only one of the family with an applier.
_SCAN_CHOICE_TITLES = {
    "calendar_of_close_rolls": "Calendar of Close Rolls",
    "calendar_of_patent_rolls": "Calendar of Patent Rolls",
    "charter": "the charter rolls",
    "close_rolls_henry_iii": "the Close Rolls of Henry III",
    # The Fine Rolls before 1272, which the Calendar of Fine Rolls does not
    # reach: the Record Commission printed them as Rotuli de Oblatis et
    # Finibus and Excerpta e Rotulis Finium, titles sharing no word with ours,
    # which is why they were reported for years as never calendared.
    "fine_rc": "the Record Commission fine rolls",
    "ipm": "the inquisitions post mortem",
    "liberate": "the liberate rolls",
    "patent_rolls_henry_iii": "the Patent Rolls of Henry III",
    "rotuli_chartarum": "the Rotuli Chartarum",
    "rotuli_record_commission": "the Record Commission rotuli",
}


def _scan_choice_spec(suffix: str, book: str) -> Spec:
    return Spec(
        name="scan-choices-" + suffix.replace("_", "-"),
        filename=f"scan_choices_{suffix}.csv",
        title=f"Scans compared: {book}",
        what=f"Of several Archive scans of one volume of {book}, this is the"
             " one read the fuller, or one of the ones set aside for it.",
        key=("roll", "volume", "identifier"),
        subject=lambda r: f"{r.get('volume', '')}: {r.get('identifier', '')}",
        facts=(("Entries read", "entries"), ("Entries with a date", "dated"),
               ("Words", "words"), ("First year", "year_first"),
               ("Last year", "year_last"), ("Kept", "chosen"),
               ("Loses to", "over"), ("Lead, per cent", "margin"),
               ("Writs found in both, per cent", "shared"),
               ("Entries with no counterpart", "unmatched")),
        quotes=(("Note", "note"),),
        refs=lambda r: _one("ia", r.get("identifier")),
        group_of=lambda r: (
            ("kept", "kept as the fuller reading")
            if (r.get("chosen") or "").strip().lower() in ("yes", "true", "1")
            else ("set-aside", "set aside for another scan of the same book")),
        judge=_scan_judge,
        impact=lambda r: _int(r.get("entries")), impact_label="entries",
        group_head="Grouped by whether the scan was kept",
        applier="",
        acts="Nothing. The pass that joins two readings of one writ reads"
             " scan_duplicates.csv and only that file. These are the same"
             " judgement made earlier, before ingest, on the downloaded files,"
             " and nothing opens them again. A decision here is a note that the"
             " comparison was read.",
        inert=True)


SPECS = SPECS + tuple(
    _scan_choice_spec(suffix, book)
    for suffix, book in sorted(_SCAN_CHOICE_TITLES.items()))

BY_NAME = {s.name: s for s in SPECS}

# Files under data/aalt/ that carry no status column, so there is nothing here
# to dispose of. Named so the index page can say why they are absent rather
# than leave the owner wondering.
NOT_DECISIONS = {
    "hathitrust_wanted.csv": "a want-list, not a queue: the 62 volumes"
                             " HathiTrust holds and this corpus lacks, 59 of"
                             " them open outside the United States, which"
                             " etl.aalt.hathitrust refresh rewrites from"
                             " HathiTrust's own ratings. The owner works"
                             " through it by downloading a volume, and"
                             " intake names each PDF by the HathiTrust id"
                             " printed in it, never by this file's status"
                             " column, which nothing reads",
    "entry_text_restored.csv": "the record of a one-off repair, not a queue:"
                               " 12,359 readings that a furniture pass rewrote"
                               " on 2026-09-23 and scripts/restore_entry_text.py"
                               " put back, each one proven. Its status column"
                               " says what happened, not what to decide",
    "catmus_page_placements.csv": "the record of what etl.catmuspages placed,"
                                  " not a queue: one row per entry of the six"
                                  " Latin editions CATMuS read, the page or"
                                  " pages it was placed on and how, or why it"
                                  " was refused. A placement adds a reading"
                                  " beside the stored one and overwrites"
                                  " nothing, so it acts at once; a person who"
                                  " finds a wrong page sets that row's status"
                                  " to rejected, and the next run keeps the row"
                                  " and shows the entry no page",
    "reocr_fold.csv": "the record of the re-OCR fold's precondition, not a"
                      " queue: 855 readings scripts/reocr_align.py measured"
                      " as better under its 98%-length guard, each original"
                      " captured verbatim and proven byte-for-byte recoverable"
                      " against the live corpus before scripts/reocr_fold.py"
                      " may touch it. The fold itself is the owner's standing"
                      " instruction (TODO.md), not 855 separate judgements;"
                      " its status column (proposed/acted) says what has"
                      " happened, the same shape as entry_text_restored.csv"
                      " above and for the same reason",
    "head_refusal_dates.csv": "the record of what etl.headrefusal changed, not"
                              " a queue: 789 entries whose date was derived"
                              " from a running head that contradicts its own"
                              " printed year, re-derived from the nearest"
                              " earlier sound head, with every original date"
                              " captured verbatim first and proven"
                              " recoverable before the write. Refusing such a"
                              " head is what etl.aalt.parse_calendar already"
                              " does, so this is ONE refusal and not 789"
                              " judgements; its status column"
                              " (proposed/acted/withdrawn) says what has"
                              " happened, the same shape as reocr_fold.csv"
                              " above and for the same reason. The judgement"
                              " here -- adopting the year a head PRINTS --"
                              " is head_year_disagreements.csv, which does"
                              " have a page",
    "regnal_turnover_dates.csv": "the record of what etl.regnalturnover"
                                 " changed, not a queue: 17,032 entries dated"
                                 " exactly one year early at their own regnal"
                                 " turnover, because the accession month"
                                 " straddles two calendar years and the"
                                 " month-only rule gave the whole of it to"
                                 " the earlier one. The repair CALLS"
                                 " etl.aalt.reader.settle_regnal_years, the"
                                 " rule the ingest already applies, so this"
                                 " is ONE piece of arithmetic on two printed"
                                 " facts and not 17,032 judgements; every"
                                 " original date is captured verbatim first"
                                 " and proven recoverable before the write."
                                 " Its status column"
                                 " (proposed/acted/withdrawn) says what has"
                                 " happened, the same shape as"
                                 " head_refusal_dates.csv above and for the"
                                 " same reason. The judgements this pass"
                                 " REFUSED to make -- 240 entries whose reign"
                                 " is not their volume's, 49 whose move is"
                                 " not one year, 543 the rule would strip of"
                                 " their regnal claim and 6,704 it would"
                                 " undate -- are reported by"
                                 " etl.verify.check_dates_start_after_their"
                                 "_own_regnal_year's two FAIL lines rather"
                                 " than queued here",
    "regnal_misread_numbers.csv": "the record of what etl.regnalmisread"
                                  " changed, not a queue: 4,833 entries"
                                  " carrying a regnal number no part of their"
                                  " reign ever had -- 82 Henry III -- beside a"
                                  " date read off a different printed number"
                                  " altogether, the AD year in the page"
                                  " margin (etl.aalt.parse_djvu falls back to"
                                  " it precisely when the regnal figure is"
                                  " out of span). Corrected to the number the"
                                  " entry's own date implies, of which there"
                                  " is exactly ONE, and only where the two"
                                  " differ by a single character and the"
                                  " entry's whole run agrees: 3 read as 8"
                                  " in 3,729 of them. So this is ONE piece of"
                                  " arithmetic on two printed facts and not"
                                  " 4,833 judgements; every original number is"
                                  " captured verbatim first and proven"
                                  " recoverable before the write, and no date"
                                  " moves. Its status column"
                                  " (proposed/acted/withdrawn) says what has"
                                  " happened, the same shape as"
                                  " regnal_turnover_dates.csv above and for"
                                  " the same reason. What it REFUSED -- 1,017"
                                  " where two digits differ, 317 where the"
                                  " recorded number has a digit the implied"
                                  " one does not, 415 whose reign is not"
                                  " their volume's, and 123 whose own run"
                                  " says a different number -- stays in"
                                  " etl.verify.check_dates_start_after_their"
                                  "_own_regnal_year's two FAIL lines rather"
                                  " than being queued here. 121 of those 123"
                                  " were re-dated on 2026-09-30, and"
                                  " margin_misread_dates.csv is their record",
    "margin_misread_dates.csv": "the record of what etl.regnalmisread's"
                                " re-dating changed, not a queue: 121 entries"
                                " on 17 pages whose margin year was misread in"
                                " its decade digit -- every one of those pages"
                                " prints 125x. or 135x. where Tesseract read"
                                " 126x. or 136x., each checked against its"
                                " scan -- re-dated to the year their own run's"
                                " head gives their own day, and given the"
                                " regnal number the run settled on. So this is"
                                " ONE piece of arithmetic on two printed facts"
                                " and not 121 judgements; every original date,"
                                " year and number is captured verbatim first"
                                " and proven recoverable before the write. Its"
                                " status column (proposed/acted/withdrawn)"
                                " says what has happened, the same shape as"
                                " regnal_misread_numbers.csv above and for the"
                                " same reason. What it REFUSED -- 2 Edward IV"
                                " entries one year from their run, a new roll"
                                " whose date is right -- stays in"
                                " etl.verify.check_dates_start_after_their"
                                "_own_regnal_year's FAIL line",
    "margin_units_misread_dates.csv": "the record of what etl.regnalmisread's"
                                      " units re-dating changed, not a queue:"
                                      " 124 entries on 12 pages whose margin"
                                      " year was misread in its units digit"
                                      " by the very misreading that made their"
                                      " head figure impossible -- 1253. read"
                                      " 1258. under 37 HENRY III. read 87, a 3"
                                      " taken for an 8 twice -- each page"
                                      " checked against its scan, re-dated to"
                                      " the year their own run's head gives"
                                      " their own day and given the number"
                                      " the run settled on. So this is ONE"
                                      " rule on two printed facts and not 124"
                                      " judgements; every original date, year"
                                      " and number is captured verbatim first"
                                      " and proven recoverable before the"
                                      " write. Its status column"
                                      " (proposed/acted/withdrawn) says what"
                                      " has happened, the same shape as"
                                      " margin_misread_dates.csv above. What"
                                      " it REFUSED -- 115 one year from their"
                                      " run, which a regnal turnover also"
                                      " produces, and 19 whose figure and"
                                      " margin carry different misreadings --"
                                      " is printed by python3 -m"
                                      " etl.regnalmisread rather than queued"
                                      " here",
    "margin_hundreds_misread_dates.csv": "the record of what"
                                         " etl.regnalmisread's hundreds-digit"
                                         " dating changed, not a queue: undated"
                                         " entries whose own page prints the"
                                         " year their run's head gives their"
                                         " own day with the hundreds digit"
                                         " misread -- 1254. read 1954., 1251."
                                         " read 1351. -- on a page printing one"
                                         " year. A hundred years cannot be a"
                                         " turnover or a new roll, the decade"
                                         " repair's argument a place further"
                                         " left, and all 48 leaves of the class"
                                         " were cropped and read before the"
                                         " rule was written (47 print the"
                                         " run's year; one, Close Rolls 1354-60"
                                         " leaf 494, the book's own misprint"
                                         " 1258.). So this is ONE rule on two"
                                         " printed facts, not a judgement per"
                                         " row; every original is captured"
                                         " first and proven recoverable. Its"
                                         " status column (proposed/acted/"
                                         "withdrawn) says what has happened,"
                                         " the same shape as"
                                         " held_back_page_years.csv below",
    "page_years_seen.csv": "which pages' years were read on their scans, one"
                           " row a leaf: where Tesseract read the year at the"
                           " head of a margin as 14438 or 12538. or not at"
                           " all, the crop of the scan was read (confirmed,"
                           " one year, every other token with a year's digits"
                           " checked as body text; rejected, a page printing"
                           " two years). A witness the dating below asks, not"
                           " a queue",
    "page_years_read_dates.csv": "the record of what etl.regnalmisread --only"
                                 " seen dated, not a queue: undated entries"
                                 " whose page year page_years_seen.csv reads"
                                 " on the scan is the year their run's head"
                                 " gives their own day, the undated repair's"
                                 " rule with the second witness read off the"
                                 " scan. Every original on disk first; its"
                                 " status column (proposed/acted/withdrawn)"
                                 " says what has happened, the same shape as"
                                 " held_back_page_years.csv below",
    "iowa_page_years_dates.csv": "the record of what etl.regnalmisread"
                                 " --only iowa dated, not a queue: undated"
                                 " entries of the Iowa volumes whose page"
                                 " prints, in the Iowa text, the one year"
                                 " their run's head gives their own day."
                                 " Every original on disk first; its status"
                                 " column (proposed/acted/withdrawn) says"
                                 " what has happened, the same shape as"
                                 " held_back_page_years.csv below",
    "iowa_page_years_seen.csv": "which Iowa pages' years were read on their"
                                " page PDFs, one row a page: where the Iowa"
                                " text layer holds no margin year (1856. for"
                                " 1356., I860. for 1360.), the head of the"
                                " page's margin was read on a crop of its"
                                " PDF and the whole margin column checked"
                                " (confirmed, one year; rejected, a page"
                                " printing two years). A witness the dating"
                                " below asks, not a queue",
    "iowa_page_years_read_dates.csv": "the record of what etl.regnalmisread"
                                      " --only iowaseen dated, not a queue:"
                                      " undated entries of the Iowa volumes"
                                      " whose page year, which their text"
                                      " does not hold,"
                                      " iowa_page_years_seen.csv reads on the"
                                      " page PDF as the year their run's head"
                                      " gives their own day. Every original"
                                      " on disk first; its status column"
                                      " (proposed/acted/withdrawn) says what"
                                      " has happened, the same shape as"
                                      " held_back_page_years.csv below",
    "iowa_day_held.csv": "which rows etl.regnalmisread --only iowaday holds"
                         " back, one row a slug: the page, read on the"
                         " scan, prints another margin day beside the act"
                         " than the text gave it, which the day test cannot"
                         " see because it reads the same text. A refusal the"
                         " dating reads (any status but rejected or"
                         " withdrawn holds), not a queue",
    "iowa_page_by_day_dates.csv": "the record of what etl.regnalmisread"
                                  " --only iowaday dated, not a queue:"
                                  " undated entries of the Iowa volumes whose"
                                  " opening stands on more than one page,"
                                  " placed on the one page where the line"
                                  " it begins on opens with their own margin"
                                  " day, whose page prints the one year their"
                                  " run's head gives their own day. Every"
                                  " original on disk first; its status column"
                                  " (proposed/acted/withdrawn) says what has"
                                  " happened, the same shape as"
                                  " held_back_page_years.csv below",
    "iowa_page_by_day_seen_dates.csv": "the record of what"
                                       " etl.regnalmisread --only"
                                       " iowadayseen dated, not a queue:"
                                       " undated entries of the Iowa volumes"
                                       " placed by their own margin day, as"
                                       " --only iowaday places them, on a"
                                       " page whose text holds no margin"
                                       " year, where iowa_page_years_seen.csv"
                                       " reads that page on its PDF as the"
                                       " one year their run's head gives"
                                       " their own day. Every original on"
                                       " disk first; its status column"
                                       " (proposed/acted/withdrawn) says"
                                       " what has happened, the same shape"
                                       " as held_back_page_years.csv below",
    "iowa_two_year_rows_dates.csv": "the record of what"
                                    " etl.regnalmisread --only iowatwo"
                                    " dated, not a queue: undated entries"
                                    " of the Iowa volumes on a page"
                                    " printing two years, where"
                                    " iowa_rows_seen.csv reads the year in"
                                    " force at the entry's own first line"
                                    " as the year their run's head gives"
                                    " their own day. Every original on disk"
                                    " first; its status column"
                                    " (proposed/acted/withdrawn) says what"
                                    " has happened, the same shape as"
                                    " held_back_page_years.csv below",
    "iowa_before_first_head_dates.csv": "the record of what"
                                        " etl.regnalmisread --only"
                                        " iowafirst dated, not a queue:"
                                        " undated entries of the Iowa"
                                        " volumes standing before their"
                                        " volume's first row that states a"
                                        " regnal year, where that head's"
                                        " number gives their own margin day"
                                        " the one year their page prints in"
                                        " the Iowa text. Every original on"
                                        " disk first; its status column"
                                        " (proposed/acted/withdrawn) says"
                                        " what has happened, the same shape"
                                        " as held_back_page_years.csv below",
    "iowa_before_first_head_by_day_dates.csv": "the record of what"
                                               " etl.regnalmisread --only"
                                               " iowafirstday dated, not a"
                                               " queue: undated entries of"
                                               " the Iowa volumes standing"
                                               " before their volume's first"
                                               " row that states a regnal"
                                               " year, placed on the one page"
                                               " whose act line opens with"
                                               " their own margin day. Every"
                                               " original on disk first; its"
                                               " status column (proposed/"
                                               "acted/withdrawn) says what"
                                               " has happened, the same shape"
                                               " as"
                                               " iowa_before_first_head_dates.csv",
    "iowa_before_first_head_seen_dates.csv": "the record of what"
                                             " etl.regnalmisread --only"
                                             " iowafirstseen dated, not a"
                                             " queue: undated entries of the"
                                             " Iowa volumes standing before"
                                             " their volume's first row that"
                                             " states a regnal year, on a"
                                             " page whose text holds no"
                                             " margin year, its one year read"
                                             " on the page PDF"
                                             " (iowa_page_years_seen.csv)."
                                             " Every original on disk first;"
                                             " its status column (proposed/"
                                             "acted/withdrawn) says what has"
                                             " happened, the same shape as"
                                             " iowa_before_first_head_dates.csv",
    "iowa_before_first_head_two_year_dates.csv": "the record of what"
                                                 " etl.regnalmisread --only"
                                                 " iowafirsttwo dated, not a"
                                                 " queue: undated entries of"
                                                 " the Iowa volumes standing"
                                                 " before their volume's first"
                                                 " row that states a regnal"
                                                 " year, on a page printing"
                                                 " two years, the year at the"
                                                 " entry's own first line read"
                                                 " on the page PDF"
                                                 " (iowa_rows_seen.csv). Every"
                                                 " original on disk first; its"
                                                 " status column (proposed/"
                                                 "acted/withdrawn) says what"
                                                 " has happened, the same shape"
                                                 " as"
                                                 " iowa_before_first_head_dates.csv",
    "iowa_before_first_head_printed_days.csv": (
        "the record of what etl.regnalmisread --only iowafirstprinted dated,"
        " not a queue: undated entries of the Iowa volumes standing before"
        " their volume's first row that states a regnal year, on a page"
        " printing two years, whose page PDF prints another day beside their"
        " own first line than the text read there (iowa_rows_seen.csv),"
        " dated by the printed day, the margin text with it. Every original"
        " on disk first; its status column (proposed/acted/withdrawn) says"
        " what has happened, the same shape as"
        " iowa_before_first_head_two_year_dates.csv"),
    "page_years_misread_dates.csv": "the record of what etl.regnalmisread"
                                    " --only misread dated, not a queue:"
                                    " undated entries whose page's year the"
                                    " TSV misread and page_years_seen.csv"
                                    " reads on the scan as the year their"
                                    " run's head gives their own day. Every"
                                    " original on disk first; its status"
                                    " column (proposed/acted/withdrawn) says"
                                    " what has happened, the same shape as"
                                    " held_back_page_years.csv below",
    "held_back_page_years.csv": "the record of what etl.regnalmisread's"
                                " undated repair changed, not a queue: 235"
                                " entries that had no date at all, because"
                                " etl.aalt.parse_djvu's year window held back"
                                " the correct year their own page prints"
                                " behind an earlier misread one, and whose"
                                " head figure was impossible too. Dated only"
                                " where that printed year is the year their"
                                " run's head gives their own day -- two"
                                " printed things, the head and the margin,"
                                " naming one year -- and every one of the 31"
                                " pages checked against its scan. So this is"
                                " ONE rule on two printed facts and not 235"
                                " judgements; every original is captured"
                                " first and proven recoverable before the"
                                " write. Its status column"
                                " (proposed/acted/withdrawn) says what has"
                                " happened, the same shape as"
                                " margin_misread_dates.csv above. What it"
                                " REFUSED -- 592 whose page prints another"
                                " year, 382 whose page shows the parser no"
                                " year, 570 in volumes with no page cached --"
                                " is printed by python3 -m etl.regnalmisread"
                                " rather than queued here",
    "wanting_rolls_dates.csv": "the record of what etl.wantingrolls"
                               " changed, not a queue: rows of two Latin"
                               " fine-roll volumes whose year had stopped"
                               " at a gap in the surviving rolls, given the"
                               " date their own text gives with the gap"
                               " bridged, or no date where it gives two;"
                               " each status is read off the corpus. What"
                               " it REFUSED is printed by name by python3 -m"
                               " etl.wantingrolls <db> rather than queued"
                               " here",
    "regnal_years_refused_cleared.csv": "the record of what etl.regnalrefused"
                                        " changed, not a queue: regnal years a"
                                        " row's own page heads refused and the"
                                        " parser kept, cleared, so that the"
                                        " rows either side can give the year"
                                        " (etl.regnalbetween), or replaced by"
                                        " the year (and date) the row's own"
                                        " clause names, read two ways of"
                                        " three; each status is"
                                        " read off the corpus. What it REFUSED"
                                        " is printed by name by python3 -m"
                                        " etl.regnalrefused <db> rather than"
                                        " queued here",
    "roll_heading_years.csv": "the record of what etl.rollheadingyears"
                              " changed, not a queue: rows of the Rotuli"
                              " Chartarum given the year their roll's own"
                              " heading gives (with the day a row's own"
                              " clause gives, where it names that year), or"
                              " marked uncertain where it gives two; each"
                              " status is read off the"
                              " corpus. What it REFUSED is printed by name"
                              " by python3 -m etl.rollheadingyears <db>"
                              " rather than queued here",
    "latin_turnover_dates.csv": "the record of what etl.latinturnover"
                                " changed, not a queue: writs of the"
                                " turnover of 1 to 2 Henry III in the Patent"
                                " Rolls of 1216-1225 given the year the"
                                " editors print over them (1217); each"
                                " status is read off the corpus. What it"
                                " REFUSED is printed by name by python3 -m"
                                " etl.latinturnover <db> --cache <tess_cache>"
                                " rather than queued here",
    "inq_misc_datelines_seen.csv": "readings, not a queue: the dateline and"
                                   " bracket an Inquisitions Miscellaneous"
                                   " record's crop prints, where the second"
                                   " reading finds no record to compare;"
                                   " etl.inqmiscdate --witnesses judges such"
                                   " a row only where its stored dateline is"
                                   " the one read here",
    "inq_misc_datelines_read.csv": "the record of what etl.inqmiscdate"
                                   " wrote, not a queue: Inquisitions"
                                   " Miscellaneous rows with no date and no"
                                   " regnal year, each dated where its own"
                                   " dateline, its numeral misread, gives by"
                                   " one reading the year the editors print"
                                   " beside it, or (--second-reading) its"
                                   " Tesseract reading does, one glyph from"
                                   " the djvu text's; every original is on disk"
                                   " before the write and --revert puts it"
                                   " back; its status column says what has"
                                   " happened, the same shape as"
                                   " writ_dates_read_again.csv",
    "twin_dates.csv": "the record of what etl.twindate wrote, not a"
                      " queue: canonical rows undated while their second"
                      " reading (one entry_identity.stable_id) holds a"
                      " date, each dated where its own margin prints the"
                      " twin's day, its own page the twin's year and its"
                      " regnal number is the twin's (or one its reign never"
                      " had, the twin's with a digit added). Every original"
                      " is on disk before the write and --revert puts it"
                      " back; its status column says what has happened, the"
                      " same shape as writ_dates_read_again.csv",
    "lost_pages.csv": "a provenance record, not a queue: the pages the"
                      " Archive served as its outage page when three"
                      " calendars were read, fetched and read again, kept"
                      " apart from the shared cache, each with its"
                      " SHA-256; etl.lostpages lays a page over the cache"
                      " only where its bytes are the ones recorded, and a"
                      " row's status says whether its scan was read whole",
    "lost_page_rows.csv": "a write's record, not a queue: one row an act"
                          " etl.lostpages added from a lost page, every"
                          " cell as the corpus held it after the insert;"
                          " --revert deletes only a row still held as"
                          " written that no other table points at, and its"
                          " status column says what has happened",
    "lost_page_companions.csv": "a write's record, not a queue: every row"
                                " the lost pages' companions added, removed"
                                " or changed, as etl.rowledger record read"
                                " it; etl.rowledger revert puts back what"
                                " still holds as recorded, and its status"
                                " column says what has happened",
    "lost_page_days_seen.csv": "readings, not a queue: the day a crop of a"
                               " lost page prints beside an act, read where"
                               " its day ends in 3 or 8 (Google's bold 3"
                               " reads as 8) or the parser misread it, which"
                               " etl.lostpages asks before it dates the act;"
                               " a 3 or 8 not read, a day read and not"
                               " settled, or one read as another day, leaves"
                               " the act undated",
    "twin_days_seen.csv": "readings, not a queue: the day a crop prints"
                          " beside an act whose day ends in 3 or 8 and whose"
                          " two readings are both Google's bold-face scans"
                          " (a printed 3 reads as 8 in that face), or in a"
                          " Latin writ's own clause where its misread day is"
                          " one glyph from more than one day or the clause"
                          " two glyphs from its second reading's, which"
                          " etl.twindate holds back until such a reading is"
                          " confirmed",
    "ipm_years_as_above.csv": "the record of what etl.writdate --as-above"
                              " wrote, not a queue: inquisitions of the Henry"
                              " VII calendar dated 'as above', each given the"
                              " regnal year the record it refers to prints in"
                              " its own dating clause, along a run of records"
                              " numbered one apart, each the row before the"
                              " next. The regnal year alone (no date); every"
                              " original (NULL) is on disk before the write"
                              " and --as-above --revert puts it back; its"
                              " status column (proposed/acted/withdrawn) is"
                              " the cell's state, not a decision to make",
    "ipm_years_own_clause.csv": "the record of what etl.writdate"
                                " --own-clause wrote, not a queue:"
                                " inquisitions of the Henry VII calendar"
                                " with no date, each given the one regnal"
                                " year its own dating clause prints where"
                                " the nearest dated row on one side states"
                                " the same year. The regnal year alone (no"
                                " date); every original (NULL) is on disk"
                                " before the write and --own-clause --revert"
                                " puts it back; its status column"
                                " (proposed/acted/withdrawn) is the cell's"
                                " state, not a decision to make",
    "writ_dates_read_again.csv": "the record of what etl.writdate wrote,"
                                 " not a queue: inquisitions with no date"
                                 " and no regnal year, each dated where its"
                                 " stored reading and the Tesseract reading"
                                 " of the same page print the same writ day,"
                                 " month and regnal number and today's IPM"
                                 " parser dates the record by them. The"
                                 " regnal year is stated, read off the writ,"
                                 " so it is written unmarked. Every original"
                                 " (NULL) is on disk before the write and"
                                 " --revert puts all six cells back; its"
                                 " status column (proposed/acted/withdrawn)"
                                 " says what has happened, the same shape as"
                                 " julian_leap_days.csv below",
    "sequence_marks.csv": "the record of what etl.sequence --only marked,"
                          " not a queue: entries the pass finds out of"
                          " sequence with their neighbours, each marked"
                          " date_confidence uncertain BY NAME only where a"
                          " reading of the scan proved its date wrong (the"
                          " why column says what was read). The date itself"
                          " is never changed. Every original is on disk"
                          " before the write and --revert puts it back; its"
                          " status column (proposed/acted/withdrawn) says"
                          " what has happened, the same shape as"
                          " writ_dates_read_again.csv",
    "escheat_years_between_their_neighbours.csv": "the record of what"
                                         " etl.escheatyears --between"
                                         " wrote, not a queue: rows of"
                                         " the Calendarium Inquisitionum"
                                         " under a heading the parser"
                                         " could not read that stands"
                                         " alone between two dated years"
                                         " of one king, each given the"
                                         " year between (its why column"
                                         " says what was read). Every"
                                         " original is on disk before"
                                         " the write and --revert puts"
                                         " it back",
    "escheat_years_read_king_first.csv": "the record of what"
                                         " etl.escheatyears wrote, not a"
                                         " queue: 194 rows of the"
                                         " Calendarium Inquisitionum under a"
                                         " heading that prints the king"
                                         " before the year (\"de anno Henrici"
                                         " Quarti Undecimo\"), each given the"
                                         " year, reign and reference that"
                                         " heading prints, by the parser's"
                                         " own rule. Every original is on"
                                         " disk before the write and --revert"
                                         " puts all 1,106 cells back; its"
                                         " status column says what has"
                                         " happened, the same shape as"
                                         " writ_dates_read_again.csv",
    "regnal_years_between_their_rows.csv": "the record of what"
                                           " etl.regnalbetween wrote, not a"
                                           " queue: close, fine, charter and"
                                           " ipm entries with no date (or one"
                                           " graded uncertain) and no"
                                           " regnal year, each given the year"
                                           " the rows printed either side of"
                                           " it state and are dated in, and"
                                           " marked regnal_year_from_date = 2"
                                           " so no repair pass reads it as a"
                                           " witness. One rule, not a"
                                           " judgement per row; every original"
                                           " (NULL) is on disk before the"
                                           " write and --revert puts both"
                                           " cells back",
    "regnal_years_from_dates.csv": "the record of what etl.regnalfromdate"
                                   " wrote, not a queue: 5,013 crown entries"
                                   " the record gives no regnal year, each"
                                   " given the year of its king's reign its"
                                   " own confident day falls in, and marked"
                                   " regnal_year_from_date so no repair pass"
                                   " reads it as a witness. Arithmetic from"
                                   " the date (etl.aalt.reigns.regnal_of_day),"
                                   " so ONE correction and not 5,013"
                                   " judgements; every original (NULL) is on"
                                   " disk before the write and --revert puts"
                                   " both cells back. Its status column"
                                   " (proposed/acted/withdrawn) says what has"
                                   " happened, the same shape as"
                                   " reign_days.csv below",
    "julian_leap_days.csv": "the record of what etl.julianleap wrote, not a"
                            " queue: 4 entries the scans print beside"
                            " Feb. 29. in 1300 and 1400, left undated because"
                            " the parser tested days by the Gregorian"
                            " calendar, which has no such day in those years"
                            " although the Julian calendar the corpus is in"
                            " held it. Each is dated as the parser now dates"
                            " it (etl.aalt.parse_djvu.real_date), two cells"
                            " an entry, every original on disk first and"
                            " --revert puts them back. Its status column"
                            " (proposed/acted/withdrawn) says what has"
                            " happened, the same shape as reign_days.csv"
                            " below",
    "margin_days_seen.csv": "which acts' pages were read, one row per act:"
                            " a row whose margin day the OCR read as 80 or"
                            " 81 is dated only where its own page (an Iowa"
                            " page PDF, or the Archive's page image) prints"
                            " 30 or 31 beside the act (confirmed, with the"
                            " reader in decided_by). A page that prints"
                            " another day beside the act, or a row that is"
                            " no act, is rejected with no printed day, and"
                            " its row stays undated; a crop that cannot be"
                            " read stays proposed",
    "repaired_margin_days.csv": "the record of what etl.julianleap wrote for"
                                " the rows margin_days_seen.csv confirms, not"
                                " a queue: two cells an entry, every original"
                                " on disk first, --revert puts them back, the"
                                " same shape as julian_leap_days.csv above",
    "own_days_seen.csv": "which acts' pages were read, one row per act: an"
                         " undated act that carried the last margin date its"
                         " page read is dated by etl.ownday only where the"
                         " Archive's text, read by position, and the scan"
                         " give the same day beside it or above it"
                         " (confirmed, the scan's day in printed, the reader"
                         " in decided_by). A page printing another day is"
                         " rejected; a crop not yet read stays proposed. A"
                         " witness the dating asks, not a queue",
    "latin_word_days.csv": "the record of what etl.latinday wrote, not a"
                           " queue: undated Latin writs whose own witness"
                           " clause spells the day as a word (nono die"
                           " Marcii), dated as the parser now reads them"
                           " where a writ either side dated by its own"
                           " clause lies near; since 30 November also those"
                           " printing a numeral day beside a month the scan"
                           " misread (vij. die Aprihs), a form"
                           " parse_latin.MONTH_MISREADINGS names, and a"
                           " 'Teste ut supra' writ given the date of the writ"
                           " directly above it where the Tesseract cache's"
                           " reading of the page holds nothing between them."
                           " Up to five cells an entry"
                           " (raw_date_text, entry_date, year, month,"
                           " date_confidence), every original on disk first,"
                           " --revert puts them back, the same shape as"
                           " own_margin_days.csv below",
    "own_margin_days.csv": "the record of what etl.ownday wrote for the acts"
                           " own_days_seen.csv confirms, not a queue: up to"
                           " four cells an entry (raw_date_text, entry_date,"
                           " month, date_confidence), every original on"
                           " disk first, --revert puts them back, the same"
                           " shape as repaired_margin_days.csv above",
    "reign_days.csv": "the record of what etl.refile --correct-days changed,"
                      " not a queue: the monarchs table gave every reign from"
                      " Richard II to Henry VII the first of its accession"
                      " month and 31 December of its last year (1 June 1377"
                      " to 31 December 1399 for 22 June 1377 to 29 September"
                      " 1399), while every date was counted from the true"
                      " day in etl.aalt.reigns. The table now states the"
                      " days the dates use, and the entries it had filed"
                      " under a king before his accession are refiled by"
                      " them. So this is ONE correction from the code's own"
                      " days and not a row of judgements; every original"
                      " day and filing is on disk before the corpus is"
                      " written. Its status column (proposed/acted/withdrawn)"
                      " is what the corpus it was last run against held, and"
                      " the commands ask the corpus rather than believe it,"
                      " so the same file corrects a second copy. What it"
                      " KEPT -- entries whose own regnal year puts their day"
                      " a year after their date at its turnover, which"
                      " refiling by that date would make worse -- is printed"
                      " by name by python3 -m etl.refile rather than queued"
                      " here",
    "regnal_turnover_reached.csv": "the record of what etl.regnalturnover"
                                   " --reach changed, not a queue: entries a"
                                   " year early at their regnal turnover that"
                                   " the first repair could not stand on --"
                                   " a king's first year filed under his"
                                   " predecessor, and a reign a volume prints"
                                   " beside its majority king's -- re-dated"
                                   " (and the first years refiled) only where"
                                   " the volume prints that reign there AND"
                                   " the entry's own page prints the year its"
                                   " regnal number gives it. Two printed"
                                   " things naming one year, so this is ONE"
                                   " rule and not a row of judgements; every"
                                   " original cell is on disk before the"
                                   " corpus is written, and its status column"
                                   " is what the corpus it was last run"
                                   " against held, read off the corpus by the"
                                   " commands rather than believed. What it"
                                   " REFUSED -- pages printing another year,"
                                   " pages with no year, volumes with no page"
                                   " cached -- is printed by name by python3"
                                   " -m etl.regnalturnover <db> --reach"
                                   " rather than queued here",
    "head_seen_dates.csv": "the record of what etl.regnalmisread"
                           " --heads-seen changed, not a queue: entries"
                           " dated by a running head Tesseract misread more"
                           " than one character from the number its run"
                           " carries (11 RICHARD II. read 7, 3 EDWARD III."
                           " read 38), re-dated only where the head read on"
                           " its scan (heads_seen.csv, confirmed) prints that"
                           " number, the nearest sound entries on both sides"
                           " carry it, and the entry's own page prints ONE"
                           " year, the year that number gives it. Every"
                           " original cell is on disk before the corpus is"
                           " written, and its status is read off the corpus"
                           " by the commands rather than believed. What it"
                           " refused is printed by name by python3 -m"
                           " etl.regnalmisread <db> --heads-seen; the heads"
                           " worth reading next are the ones it names as"
                           " not read on their scan",
    "head_misread_dates.csv": "the record of what etl.regnalmisread --heads"
                              " changed, not a queue: entries dated by a"
                              " running head Tesseract misread as a year its"
                              " reign had (23 EDWARD III. read 28), re-dated"
                              " only where the nearest sound entries on both"
                              " sides carry one number a character from the"
                              " head AND the entry's own page prints the year"
                              " that number gives it. Printed things naming"
                              " one year, so this is ONE rule and not a row of"
                              " judgements; every original cell is on disk"
                              " before the corpus is written, and its status"
                              " is read off the corpus by the commands rather"
                              " than believed. What it REFUSED -- pages"
                              " printing the head's own year or another, no"
                              " year, no page cached -- is counted and named"
                              " by python3 -m etl.regnalmisread <db> --heads"
                              " rather than queued here",
    "regnal_reign_misread.csv": "the record of what etl.regnalturnover"
                                " --reign changed, not a queue: entries filed"
                                " under the predecessor of their volume's"
                                " reign after the volume had printed its own"
                                " -- a running head that misread the reign,"
                                " 12 EDWARD III. read 12 EDWARD II. -- refiled"
                                " under the volume's reign and re-dated by"
                                " its arithmetic with the same regnal number,"
                                " only where the entry's own page prints that"
                                " year. Printed things naming one king and one"
                                " year, so this is ONE rule and not a row of"
                                " judgements; every original cell is on disk"
                                " before the corpus is written, and its status"
                                " is read off the corpus by the commands"
                                " rather than believed. What it REFUSED --"
                                " pages printing another year, no year, no"
                                " page cached, no such day in the volume's"
                                " reign -- is printed by name by python3 -m"
                                " etl.regnalturnover <db> --reign rather than"
                                " queued here",
    "regnal_one_digit_heads.csv": "the record of what etl.regnalturnover"
                                  " --one-digit changed, not a queue: rows"
                                  " stating a two-figure regnal number their"
                                  " reign never had (38 for 3 EDWARD II.),"
                                  " given the one digit their head prints,"
                                  " read on its scan in heads_seen.csv, where"
                                  " their own day falls in it on a page"
                                  " printing the one year they carry. Each"
                                  " cell's state is read off the corpus by"
                                  " the commands rather than believed; what"
                                  " it refused is printed by name by python3"
                                  " -m etl.regnalturnover <db> --one-digit"
                                  " rather than queued here",
    "regnal_threes_read_as_eights.csv": "the record of what"
                                        " etl.regnalturnover --threes changed,"
                                        " not a queue: rows stating a regnal"
                                        " number their reign never had (88"
                                        " for 33 HENRY III.), given the one"
                                        " reading of it with 3s for 8s their"
                                        " own day falls in, on a page printing"
                                        " the one year they carry. The head"
                                        " and the margin, two printed things,"
                                        " naming one year, so this is ONE rule"
                                        " and not a row of judgements; every"
                                        " original cell is on disk before the"
                                        " corpus is written, and its status"
                                        " is read off the corpus by the"
                                        " commands rather than believed",
    "regnal_range_heads.csv": "the record of what etl.regnalturnover"
                              " --range changed, not a queue: acts a running"
                              " head printing a range (26-27 HENRY III.)"
                              " dated by its second number, a year from the"
                              " year their own page prints, re-dated by the"
                              " earlier number that gives their day that"
                              " year. Two printed things naming one year, so"
                              " this is ONE rule and not a row of"
                              " judgements; every original cell is on disk"
                              " before the corpus is written, and its status"
                              " is read off the corpus by the commands"
                              " rather than believed. What it REFUSED --"
                              " pages printing another year, no year, a"
                              " misread first number -- is printed by name"
                              " by python3 -m etl.regnalturnover <db>"
                              " --range rather than queued here",
    "escheat_headings_seen.csv": "which Calendarium section headings were"
                                 " read on their scans, one row a run: where"
                                 " the stored words cannot read the year"
                                 " between two dated years (quadragefimo"
                                 " fapiimo), the page's heading was read on"
                                 " a crop (confirmed, the year and king it"
                                 " prints; rejected, a heading refused). A"
                                 " witness etl.escheatyears --between asks,"
                                 " not a queue",
    "iowa_heads_seen.csv": "which Iowa pages' running heads and margin"
                           " years were read on their page PDFs, one row a"
                           " page: the number or range the head in force"
                           " prints (44 HENRY III., 12-14 EDWARD III.),"
                           " the number the text layer read there (14),"
                           " and every margin year in force on the page in"
                           " order, each read on a crop of the PDF. A"
                           " witness etl.regnalturnover --iowa asks, not a"
                           " queue",
    "iowa_rows_seen.csv": "where an Iowa page prints two years (1339. at"
                          " its head, 1340. over Jan. 20. Ghent.), which"
                          " year is in force at one row's own first line,"
                          " one row an entry: the margin day beside it and"
                          " that line's place on the page PDF, every margin"
                          " year the page prints with its place, and the"
                          " last printed at or above the line, read off the"
                          " PDF's word boxes and looked at on a crop; where"
                          " the page prints another day than the text"
                          " layer read there, text_day holds the text's"
                          " reading. A witness etl.regnalturnover --iowa"
                          " asks, not a queue",
    "iowa_heads_redated.csv": "the record of what etl.regnalturnover --iowa"
                              " changed, not a queue: dated Iowa rows a"
                              " misread running head dated (14 for 44, a"
                              " range by its second number), re-dated where"
                              " the head and the margin year, each read on"
                              " the page PDF (iowa_heads_seen.csv), meet in"
                              " one regnal year for the row's own day."
                              " Every original cell is on disk before the"
                              " corpus is written, and its status is read"
                              " off the corpus by the commands rather than"
                              " believed. What it REFUSED is printed by name"
                              " by python3 -m etl.regnalturnover <db> --iowa"
                              " rather than queued here",
    "iowa_own_days.csv": "the record of what etl.regnalturnover --iowa-day"
                         " changed, not a queue: dated Iowa rows that"
                         " carried the act above's day, given the day"
                         " printed beside their own first line and the year"
                         " their page prints, where a confirmed reading of"
                         " that line (iowa_rows_seen.csv, read on the page"
                         " PDF's word boxes and a crop) records the day they"
                         " carried as printed above it. Every original cell"
                         " is on disk before the corpus is written, and its"
                         " status is read off the corpus by the commands"
                         " rather than believed. What it REFUSED is printed"
                         " by name by python3 -m etl.regnalturnover <db>"
                         " --iowa-day rather than queued here",
    "cut_charter_dates.csv": "the record of what etl.regnalturnover --cut"
                             " changed, not a queue: the undated charters of"
                             " the Rotuli Chartarum and writs of Rotuli"
                             " Litterarum Clausarum I and II the parser cut"
                             " in two at a false day in their body, dated by"
                             " their other half (the row below, which prints"
                             " the act's own date), its stated regnal year"
                             " taken as theirs. Every original cell is on"
                             " disk before the corpus is written, and its"
                             " status is read off the corpus by the commands"
                             " rather than believed. What it LEFT is printed"
                             " by name by python3 -m etl.regnalturnover <db>"
                             " --cut",
    "dorse_face_dates.csv": "the record of what etl.regnalturnover --dorse"
                            " changed, not a queue: the dorse rows of Rotuli"
                            " Litterarum Clausarum I read a year late on"
                            " their scans (sequence_marks.csv), dated by the"
                            " face of their own membrane where that face"
                            " names the year before, the grade lifted and"
                            " the regnal year counted. Every original cell"
                            " is on disk before the corpus is written, and"
                            " its status is read off the corpus by the"
                            " commands rather than believed. What it LEFT"
                            " is printed by name by python3 -m"
                            " etl.regnalturnover <db> --dorse",
    "dorse_membranes_seen.csv": "readings, not decisions: the membrane"
                                " note over each dorse row of Rotuli"
                                " Litterarum Clausarum I the face by the"
                                " corpus's own numbers left, and the first"
                                " and last rows of that membrane's face, as"
                                " their scans print them. etl.regnalturnover"
                                " --dorse reads a confirmed one; the cells it"
                                " writes go to dorse_face_dates.csv",
    "john_ascension_dates.csv": "the record of what etl.regnalturnover"
                                " --ascension changed, not a queue: John's"
                                " acts whose day falls twice in one of his"
                                " regnal years (Ascension to Ascension, 16"
                                " John from 8 May 1214 to 27 May 1215),"
                                " given the year their roll's order gives;"
                                " a fragment the editors give to another"
                                " year's roll, dated by the same writs there;"
                                " and the days read on their scans"
                                " (john_days_seen.csv), undated acts among"
                                " them. Every original cell"
                                " is on disk before the corpus is written,"
                                " and its status is read off the corpus by"
                                " the commands rather than believed. What it"
                                " LEFT is printed by name by python3 -m"
                                " etl.regnalturnover <db> --ascension",
    "john_days_seen.csv": "which of John's acts had their day read on the"
                          " scan, one row an act: the text the corpus was"
                          " read from misreads the day or month (`vxx. die"
                          " Maii` for a printed `xxx.`, `Jut` for `Julii`)"
                          " into a date the act's own regnal year never had,"
                          " or into none. Each row holds the date the act"
                          " carried when read (blank for an undated one), the"
                          " words printed, the Tesseract reading of the same"
                          " line and whether the clause or the roll gives the"
                          " year; a `rejected` row was read and says why no"
                          " date is taken from it. A witness"
                          " etl.regnalturnover --ascension asks, not a queue",
    "range_heads_seen.csv": "which running heads were read on their scans,"
                            " one row a leaf an act sits on: where Tesseract"
                            " misread the first number of a printed range"
                            " (96-27 HENRY IT. for page 313's 26-27 HENRY"
                            " III.), the crop of the scan was read and"
                            " compared with the heads either side of it."
                            " A witness the range dating asks, as it asks"
                            " page_years_seen.csv for a margin year, not a"
                            " queue",
    "heads_seen.csv": "which running heads were read on their scans, one"
                      " row a head: every head in force over a dated row"
                      " stating a regnal number its reign never had (3"
                      " EDWARD II. read 38, 23 EDWARD III. read 98), the"
                      " number it prints and how many digits wide the"
                      " TSV's box for it is. A witness for a dating to"
                      " ask, as page_years_seen.csv is, not a queue",
    "membranes_the_scan_prints.csv": "the cell ledger of etl.membranes, not"
                                     " a queue: the membrane the scan prints"
                                     " beside each Latin Close Roll writ, at"
                                     " proposed until a pass writes it through"
                                     " etl.refile.write_cells, which reconciles"
                                     " each row against the corpus as it does"
                                     " for every other cell ledger; nothing in"
                                     " the corpus changes on a row of it",
    "collapsed_day_dates.csv": "the record of what etl.collapsedday changed,"
                               " not a queue: acts that carried another"
                               " act's day because Tesseract read the margin"
                               " ahead of the body, given the day printed"
                               " beside them only where the position reader,"
                               " the parser in Tesseract's order and the"
                               " parser in printed order agree on it, dated"
                               " by the regnal year the row already held,"
                               " and moved across a calendar year only where"
                               " the page prints that year above the act."
                               " Three readings naming one day, so this is"
                               " ONE rule and not a row of judgements; every"
                               " original cell is on disk before the corpus"
                               " is written, and its status is read off the"
                               " corpus by the commands rather than believed."
                               " What it REFUSED -- words no longer one act,"
                               " another day in position, a year no page"
                               " prints, no page cached -- is printed by name"
                               " by python3 -m etl.collapsedday <db> rather"
                               " than queued here",
    "collapsed_day_places.csv": "the record of what etl.collapsedday --places"
                                " changed, not a queue: acts the day ledger"
                                " holds, given the place printed beside their"
                                " own day where the parser in printed order"
                                " reads it and the corpus links that reading,"
                                " everywhere else, to one place; never a"
                                " spelling of the place carried, never a"
                                " place the acts of its day contradict, and a"
                                " place no gazetteer placed only where its"
                                " day confirms it. ONE rule, every original"
                                " on disk before the corpus is written, its"
                                " status read off the corpus. What it"
                                " REFUSED is printed by name by python3 -m"
                                " etl.collapsedday <db> --places rather than"
                                " queued here",
    "collapsed_day_held.csv": "the record of days the scan refutes, not a"
                              " queue: one row per act etl.collapsedday"
                              " would give the day printed beside it whose"
                              " scan, read, prints another day than the one"
                              " Tesseract read (the bold 3 read as 8). A row"
                              " only holds a write back, so it acts at any"
                              " status (decision 5); 'rejected' or"
                              " 'withdrawn' releases the act to the pass,"
                              " and no row writes a day",
    "regnal_between_held.csv": "the record of regnal years held back by"
                               " name, not a queue: one row per entry"
                               " etl.regnalbetween would give the year the"
                               " rows either side state whose own day, read"
                               " on its scan or in its own text, gives"
                               " another, the row saying which. A row"
                               " only holds a write back, so it acts at any"
                               " status (decision 5); 'rejected' or"
                               " 'withdrawn' releases the entry to the pass,"
                               " and no row writes a year",
    "place_relinks.csv": "the record of what etl.placelink --relink changed,"
                         " not a queue: a written place moved, with its"
                         " variant row and every entry linked through it, off"
                         " a location it does not spell, on the evidence of"
                         " the scans written into every row. Each relink is a"
                         " judgement made on the command line, every original"
                         " on disk before the corpus is written, its status"
                         " read off the corpus, and --revert puts it back",
    "place_left_nowhere.csv": "the record of what etl.placelink --relink"
                              " --only left, not a queue: one row per entry"
                              " reading a spelling a relink from nowhere"
                              " moved and did not name, written at --apply,"
                              " so the link pass leaves it linked nowhere"
                              " while it still reads that spelling. A row"
                              " only prevents a link, so it acts at any"
                              " status (decision 5); 'rejected' or"
                              " 'withdrawn' releases the entry to the link"
                              " pass",
    "written_places.csv": "the record of what etl.placelink --write-place"
                          " wrote, not a queue: one location row per line,"
                          " named as the editors' index prints the place and"
                          " placed from the authority named in the row, so a"
                          " relink has a place to send a reading to. Each is"
                          " a judgement made on the command line, the whole"
                          " row on disk before the corpus is written, its"
                          " status read off the corpus, and --revert-places"
                          " takes it back once nothing links to it",
    "placed_locations.csv": "the record of what etl.placelink --place"
                            " wrote, not a queue: the cells of a location"
                            " already in the corpus, unplaced, given the"
                            " name the editors' index prints and a point"
                            " read from the authority named in the row; its"
                            " id, slug and canonical name never move. Each is"
                            " a judgement made on the command line, every"
                            " original on disk before the corpus is written,"
                            " its status read off the corpus, and"
                            " --revert-placed puts it back",
    "page_furniture_summary.csv": "a tally of the band shapes that pass found,"
                                  " one row per shape, kept so the counts in"
                                  " the design register can be checked",
    "aalt_calendar_inventory.csv": "a bibliography of printed volumes, with no"
                                   " decision columns",
    "ocr_confusions.csv": "a table of misreadings, with no decision columns",
    "gapfill.csv": "a report, rewritten whole on every run: a decision written"
                   " here would be destroyed by the next one",
    # decided by hand in the file itself and applied by the ETL; the console
    # does not review them because their columns are the decision
    "ref_place_pairs.csv": "an OCR spelling to REF form pairing decided in the"
                           " file (its 'applied' column), read by etl.geofill",
    "county_alias_evidence.csv": "county labels and what they map to, decided"
                                 " in the file's 'status' column, read by"
                                 " etl.geofill",
    "county_alignment_review.csv": "a four-row review of county alignment with"
                                   " its 'outcome' written by hand, read by"
                                   " etl.geofill",
    "place_merge_review.csv": "candidate place pairs with the reason each was"
                              " reviewed, read by etl.geofill",
    "folio_markers.csv": "folio markers with kind, status and decided_by set in"
                         " the file, read by etl.aalt.folios",
    "index_head_repairs.csv": "a printed-index headword and the word it is a"
                              " misreading of (Treland to Ireland, 2,726 tagged"
                              " entries), with confidence, decided_by and status"
                              " set in the file and read by etl.indexheads. 248"
                              " rows, all still 'proposed'",
    "place_word_review.csv": "one-word places the corpus writes in lower case"
                             " more often than not (Diocese, Son, Touching),"
                             " with status set in the file for etl.placewords."
                             " Proposals only: near the 0.5 boundary sit real"
                             " places whose names are also words",
    "office_display.csv": "how each office title displays, with a 'verdict' per"
                          " row set in the file, read by etl.offices",
    "title_kinds.csv": "each title's kind (office, dignity, capacity) decided in"
                       " the file, read by etl.offices",
    "vch_coverage.csv": "which Victoria County History volumes cover which"
                        " houses, verdict per volume set in the file, read by"
                        " etl.aalt.parse_vch",
    "tag_authority_map.csv": "the taxonomy's hundred leaves anchored to Wikidata,"
                             " read by etl.taxonomy; the map is the vocabulary,"
                             " not a decision on a row of the corpus",
    # analysis outputs of the August 2026 tagging design, read by nothing
    "subject_ledger.csv": "the disposition of every printed-index subject row"
                          " (person, place, topic, unresolved), an analysis"
                          " output that no module reads yet",
    "collocations.csv": "phrase counts from the tagging design, read by nothing",
    "entry_text_tag_candidates.csv": "candidate tags from entry text with their"
                                     " counts, read by nothing",
    "seeded_tag_candidates.csv": "candidate tags seeded from authority lists,"
                                 " read by nothing",
    "place_merges_applied.csv": "a log of place merges already applied, read by"
                                " nothing; the decisions themselves are in"
                                " place_decisions.csv",
    "price_sums_seen.csv": "which priced entries' sums were read on their"
                           " scans, one row a sum: where the scan prints"
                           " another sum than the text reads (the bold 3 read"
                           " as 8, the pound's l as a digit), the price series"
                           " take the printed one (confirmed, the reader in"
                           " decided_by); a row printing what was read records"
                           " that the scan was looked at. No corpus row"
                           " changes. A witness the price readers ask, not a"
                           " queue",
    "latin_turnover_seen.csv": "which writs of the Patent Rolls of 1216-1225"
                               " were read on their scans beside the turnover"
                               " of 1 to 2 Henry III, one row a row of either"
                               " scan: the page, the year printed over it,"
                               " the clause as printed and the date the"
                               " reading gives, with its grade and the date"
                               " the row held when read. etl.latinturnover"
                               " dates a confirmed row by name (--seen), only"
                               " where the corpus still holds that date; a"
                               " proposed row writes nothing until the owner"
                               " confirms it here by hand. A record of"
                               " readings, not a queue",
    # stray duplicate copies (Finder's ' 2' suffix); nothing reads them and
    # they are safe to delete, which is the owner's call
    "ocr_confusions 2.csv": "a stray duplicate copy of ocr_confusions.csv",
    "page_citation_decisions 2.csv": "a stray duplicate copy of"
                                     " page_citation_decisions.csv",
    "family_key_splits 2.csv": "a stray duplicate copy of family_key_splits.csv",
}


# -------------------------------------------------------- resolving refs ----
# One batched lookup per kind per page, then a link only for what the served
# corpus really holds. Everything else is shown as plain text, and the page
# says how many were not found: these files were built against a corpus build,
# and a reference that does not resolve is a fact about the build, not a fact
# about the house.

def _lookup(conn, sql: str, keys: list[str]) -> dict:
    out: dict[str, str] = {}
    if not keys:
        return out
    for i in range(0, len(keys), 400):
        chunk = keys[i:i + 400]
        marks = ",".join("?" * len(chunk))
        for row in conn.execute(sql.format(marks=marks), chunk):
            out[str(row[0]).strip().lower()] = row[1]
    return out


def enrich_rows(conn, spec, rows: list[dict]) -> list[dict]:
    """Stuff a corpus-measured number onto rows for the one file whose
    weight cannot be read off its own columns. place_decisions.csv carries
    no count at all (name_a, name_b, verdict, status, decided_by, note), so
    the size of confirming 'same' has to come from the corpus itself: how
    many entries currently sit under each spelling. The file's own banner
    used to carry one such number typed in by hand, and by the time anyone
    reread it the corpus had moved and the sentence had not (it named 3,662
    and 10,071; the corpus now serving this page says 50 and 6,435). Every
    row gets its number computed here, live, instead.

    Synthetic keys (a leading underscore, never a real column in any of
    these files) are added to the in-memory row dicts only. decide() always
    re-reads the file fresh from disk before it writes, so nothing
    synthetic here is ever saved back to the CSV.

    Reuses the same table and the same join key (LOWER(canonical_name))
    this file's own place_name refs already query on every render: one more
    column on a lookup the page was already making, not a new query shape.
    """
    if spec.name != "places" or conn is None:
        return rows
    names = sorted({(r.get("name_a") or "").strip().lower() for r in rows}
                   | {(r.get("name_b") or "").strip().lower() for r in rows}
                   - {""})
    try:
        counts = _lookup(
            conn, "SELECT LOWER(canonical_name), entry_count FROM locations"
                  " WHERE LOWER(canonical_name) IN ({marks})", names)
    except Exception:
        return rows                # a corpus without this column: leave plain
    for r in rows:
        r["_entries_a"] = counts.get((r.get("name_a") or "").strip().lower(), 0)
        r["_entries_b"] = counts.get((r.get("name_b") or "").strip().lower(), 0)
    return rows


def resolve_refs(conn, refs: list[dict]) -> list[dict]:
    """Fill each ref's `href`, where the corpus has the thing it names."""
    want: dict[str, list[str]] = {}
    for r in refs:
        want.setdefault(r["kind"], []).append(r["key"])
    found: dict[str, dict] = {}
    if conn is not None:
        try:
            if "entry" in want:
                found["entry"] = {k: "/entry/" + v for k, v in _lookup(
                    conn, "SELECT slug, slug FROM entries WHERE slug IN"
                          " ({marks})", want["entry"]).items()}
            if "place" in want:
                found["place"] = {k: "/place/" + v for k, v in _lookup(
                    conn, "SELECT slug, slug FROM locations WHERE slug IN"
                          " ({marks})", want["place"]).items()}
            if "place_name" in want:
                found["place_name"] = {k: "/place/" + v for k, v in _lookup(
                    conn, "SELECT LOWER(canonical_name), slug FROM locations"
                          " WHERE LOWER(canonical_name) IN ({marks})",
                    [k.lower() for k in want["place_name"]]).items()}
            if "office" in want:
                found["office"] = {k: "/office/" + v for k, v in _lookup(
                    conn, "SELECT LOWER(canonical_name), slug FROM offices"
                          " WHERE LOWER(canonical_name) IN ({marks})",
                    [k.lower() for k in want["office"]]).items()}
            if "tag" in want:
                found["tag"] = {k: "/tag/" + v for k, v in _lookup(
                    conn, "SELECT tag_id, tag_id FROM taxonomy WHERE tag_id IN"
                          " ({marks})", want["tag"]).items()}
            if "volume" in want:
                found["volume"] = {k: "/volume/" + v for k, v in _lookup(
                    conn, "SELECT volume_code, volume_code FROM volumes WHERE"
                          " volume_code IN ({marks})", want["volume"]).items()}
            if "person_id" in want:
                found["person_id"] = {k: "/person/" + v for k, v in _lookup(
                    conn, "SELECT id, slug FROM persons WHERE id IN ({marks})",
                    want["person_id"]).items()}
            if "person_name" in want:
                # the envelope is a name FOLD in some passes and a display name
                # in others, so all three shapes are asked for at once
                keys = want["person_name"]
                hit = _lookup(conn, "SELECT slug, slug FROM persons WHERE slug"
                                    " IN ({marks})", keys)
                hit.update(_lookup(
                    conn, "SELECT REPLACE(slug, '-', ''), slug FROM persons"
                          " WHERE REPLACE(slug, '-', '') IN ({marks})", keys))
                hit.update(_lookup(
                    conn, "SELECT LOWER(canonical_name), slug FROM persons"
                          " WHERE LOWER(canonical_name) IN ({marks})",
                    [k.lower() for k in keys]))
                found["person_name"] = {k: "/person/" + v
                                        for k, v in hit.items()}
        except Exception:                    # a corpus without these tables
            found = {}
    out = []
    for r in refs:
        r = dict(r)
        k = (r["key"] or "").strip().lower()
        if r["kind"] == "url":
            r["href"] = r["key"] if r["key"].startswith("https://") else ""
            r["external"] = True
        elif r["kind"] == "ia":
            # one builder for archive.org URLs, so a change of shape reaches
            # every page at once (etl/tests/test_shared_sources.py enforces it)
            r["href"] = ia_details(r["key"]) if r["key"] else ""
            r["label"] = "this scan at the Internet Archive"
            r["external"] = True
        elif r["kind"] == "search":
            r["href"] = "/search?q=" + r["key"].replace(" ", "+")
            r["label"] = f"entries using '{r['key']}'"
        else:
            r["href"] = found.get(r["kind"], {}).get(k, "")
        out.append(r)
    return out
