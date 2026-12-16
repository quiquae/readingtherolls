"""Tiny shared I/O utilities for the pipeline.

log()   — progress messages go to stderr, uniformly, so stdout stays reserved for
          machine-readable output (audit reports, parse dumps).
atomic_write() — the tmp-file + os.replace idiom, written once.
upsert_decision_csv() writes the machine-proposes/human-disposes file format,
          once: a curator's row is never overwritten by a rerun.
act_on_proposals() is the other half of that contract: a pass that has
          MEASURED a proposal to be settled may mark it acted, and only ever a
          proposal.
"""
from __future__ import annotations

import csv
import io
import os
import sys


def log(msg: str, quiet: bool = False) -> None:
    if not quiet:
        print(msg, file=sys.stderr, flush=True)


def atomic_write(path: str, data: str | bytes) -> None:
    """Write a file so readers never see a half-written state."""
    tmp = f"{path}.tmp"
    mode = "wb" if isinstance(data, bytes) else "w"
    with open(tmp, mode) as f:
        f.write(data)
    os.replace(tmp, path)


def upsert_decision_csv(path: str, fields: list, rows: list, key) -> int:
    """Merge machine proposals into a curated decisions file; -> rows added.

    THE contract these files carry (data/aalt/*.csv): a machine writes
    proposals, a human disposes of them, and a rerun must never undo the
    human. So a row whose key is already in the file is left exactly as the
    curator left it (every column, not just `status`), and only genuinely
    new keys are appended. Older, narrower files are widened to `fields`
    without losing a value.

    `key` is the tuple of column names that identify a row. Written once
    here because three passes were each about to write their own copy."""
    existing: list[dict] = []
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig", newline="") as f:
            existing = list(csv.DictReader(f))
    keycols = (key,) if isinstance(key, str) else tuple(key)

    def keyof(row: dict) -> tuple:
        return tuple((row.get(k) or "").strip().lower() for k in keycols)

    seen = {keyof(r) for r in existing}
    fresh = [r for r in rows if keyof(r) not in seen]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(fields))
    w.writeheader()
    for r in existing + fresh:
        w.writerow({k: r.get(k, "") for k in fields})
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    atomic_write(path, buf.getvalue())
    return len(fresh)


# The four things a row in a decisions file can be. Written here, beside the
# writer, because `web.curate` and every ETL pass had its own copy of three of
# them and the fourth had nowhere to live.
#
# PROPOSED   a pass suggested it and nothing acts on it. The queue.
# ACTED      a pass MEASURED it settled and took it, recording why. Acts.
# CONFIRMED  a human agreed. Acts.
# REJECTED   a human refused. Never acts, and no rerun may revive it.
#
# ACTED exists because the queue had grown to 40,361 rows on a contract that
# read every proposal as a job for a person, including the ones where the
# corpus answers on its own. Keeping it distinct from CONFIRMED is the point:
# a reader of the file can still see which rows a person has been through, and
# a pass may only ever promote its own PROPOSED rows, never a human's verdict.
PROPOSED = "proposed"
ACTED = "acted"
CONFIRMED = "confirmed"
REJECTED = "rejected"
# What a reader of a decisions file should act on. REJECTED is a human taking
# a row back out and outranks everything.
ACTIONABLE = frozenset({ACTED, CONFIRMED})


def status_of(row: dict) -> str:
    """A row's status, defaulting to PROPOSED, however the file spells it."""
    return (row.get("status") or "").strip().lower() or PROPOSED


def retract_own_proposals(path: str, proposer: str) -> int:
    """Drop the rows `proposer` wrote that NOBODY HAS RULED ON; -> how many.

    The third side of this contract. `upsert_decision_csv` refuses to
    overwrite a human and `act_on_proposals` refuses to overwrite any
    verdict, and between them a pass cannot correct its own un-disposed
    work: a row it wrote yesterday as `one-name, proposed` stays that way
    for ever even after the pass learns to call it `two-names`.

    That mattered on 21 September. Two passes wrote 766 proposals and were
    then taught to SETTLE most of them -- a forename headword, a dignity, a
    bare particle, a compound place name, too few volumes -- and the file
    still held the questions.

    WHAT IT WILL NOT TOUCH, which is the whole point:

      * any row whose status is not PROPOSED. A human's confirm, reject or
        an earlier ACTED verdict stands.
      * any row with a `decided_by` that is not this proposer. If somebody
        has put their name to it, it is theirs.
      * any row this proposer did not write (`proposed_by`).

    So the only rows that go are the ones this pass put there and which it
    is still the only author of. Re-running is then convergent instead of
    append-only.
    """
    if not os.path.exists(path) or not proposer:
        return 0
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fields = list(reader.fieldnames or [])
        rows = list(reader)
    if "proposed_by" not in fields:
        return 0

    def mine(r: dict) -> bool:
        return ((r.get("proposed_by") or "").strip() == proposer
                and status_of(r) == PROPOSED
                and (r.get("decided_by") or "").strip() in ("", proposer))

    keep = [r for r in rows if not mine(r)]
    dropped = len(rows) - len(keep)
    if dropped:
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=fields)
        w.writeheader()
        for r in keep:
            w.writerow({k: r.get(k, "") for k in fields})
        atomic_write(path, buf.getvalue())
    return dropped


def act_on_proposals(path: str, key, decisions: dict, status: str = ACTED,
                     by: str = "", note_col: str = "note") -> int:
    """Mark measured-settled rows acted; -> how many moved.

    The mirror of `upsert_decision_csv`, and it carries the same contract from
    the other side. That one refuses to overwrite a human; this one refuses to
    overwrite ANY verdict, so it moves a row only from PROPOSED. A row a
    curator has confirmed, rejected, or that an earlier run already acted on is
    left exactly as it stands, which is what makes rerunning safe.

    `decisions` maps the row key (the same tuple `upsert_decision_csv` keys on,
    lower-cased) to the reason the pass is acting. The reason is written into
    the file, because a decision without its grounds is not reviewable and this
    file is the only place a curator can overrule one."""
    if not os.path.exists(path) or not decisions:
        return 0
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fields = list(reader.fieldnames or [])
        rows = list(reader)
    keycols = (key,) if isinstance(key, str) else tuple(key)
    moved = 0
    for r in rows:
        k = tuple((r.get(c) or "").strip().lower() for c in keycols)
        if k not in decisions or status_of(r) != PROPOSED:
            continue
        r["status"] = status
        if by and "decided_by" in fields:
            r["decided_by"] = by
        if note_col in fields:
            was = (r.get(note_col) or "").strip()
            why = decisions[k]
            r[note_col] = f"{was}; {why}" if was and why not in was else (was or why)
        moved += 1
    if moved:
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})
        atomic_write(path, buf.getvalue())
    return moved
