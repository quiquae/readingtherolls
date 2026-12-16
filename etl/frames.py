"""The role each named person plays in its act -- filling entry_mention.role.

The mention layer placed every person; it left `role` NULL, because a role is a
reading of the act the person sits in, and that is this layer's job. A juror, a
grantee, a mainpernor, a debtor -- the same name means different things in
different acts, and "who serves as a juror" is a question the corpus can only
answer once the part is named.

Roles are read three ways, all safe on RESOLVED mentions (this layer does not
touch relations -- person_relationships owns those, and bare-forename women
break a mention-based relation parser; see docs/FINDINGS.md):

1. from a bound FACT -- a person who owes is the debtor of that recognisance, a
   person made an attorney is the attorney. The fact already tied the person to
   the act; the role is its name.
2. from an explicit ROLE WORD -- "A, B and C, jurors": the word follows the
   list it qualifies, so the persons in the clause before it take the role. This
   is where the jurors, witnesses and mainpernors finally land.
3. from the ACT TYPE and position -- the person a grant is "to" is its grantee,
   a pardon's is the pardoned. The recipient of a recipient-shaped act.

A mention keeps the FIRST role assigned (facts before words before position), so
a debtor named again in a witness list is read as the debtor.

    python3 -m etl.frames data/rolls_current.db
"""
from __future__ import annotations

import re
import sys
from collections import defaultdict

from .db import connect
from .cli import db_from_argv

# fact predicate -> the role its SUBJECT mention plays, and (where it has one)
# the role its OBJECT mention plays.
_FACT_ROLE = {
    "owes": ("debtor", "creditor"),
    "attorney-for": ("attorney", None),
    "goes-abroad": ("traveller", None),
    "lands-in-ward": ("ward-holder", None),
    "king's-kin": ("king's-kin", None),
}

# explicit role words; the word follows the list of persons it qualifies.
_ROLE_WORD = re.compile(
    r"\b(jurors?|witness(?:es)?|mainpernors?|sureties|surety|commissioners?"
    r"|feoffees?|appraisers?|pledges?|manucaptors?)\b", re.I)


def _role_word_norm(w: str) -> str:
    w = w.lower()
    for stem, canon in (("witne", "witness"), ("juror", "juror"),
                        ("mainpernor", "mainpernor"), ("manucaptor", "mainpernor"),
                        ("suret", "surety"), ("pledge", "surety"),
                        ("commissioner", "commissioner"), ("feoffee", "feoffee"),
                        ("appraiser", "appraiser")):
        if w.startswith(stem):
            return canon
    return w.rstrip("s")

# recipient-shaped act types: the leading addressee is the act's beneficiary.
_RECIPIENT_ROLE = {
    "grant": "grantee", "licence": "licensee", "pardon": "pardoned",
    "protection": "protected", "presentation": "presentee",
    "appointment": "appointee", "commission": "commissioner",
    "exemption": "exempted", "grant_for_life": "grantee",
    "safe_conduct": "traveller", "provision": "provisee",
}
_LEAD_TO = re.compile(r"\b(?:to|for)\s+", re.I)


def assign(conn) -> dict:
    """Compute a role for as many person mentions as the three rules reach."""
    role: dict[int, str] = {}          # mention id -> role (first wins)

    def put(mid, r):
        if mid is not None and mid not in role:
            role[mid] = r

    # index person mentions by act, in order, with their offsets
    by_item: dict[int, list[tuple]] = defaultdict(list)
    for r in conn.execute(
            "SELECT id, entry_id, item_id, char_start, char_end, resolved_id"
            " FROM entry_mention WHERE kind='person' ORDER BY entry_id, char_start"):
        by_item[r["item_id"]].append(
            (r["id"], r["char_start"], r["char_end"], r["resolved_id"]))

    # 1. roles from bound facts: match the fact's subject/object person to the
    #    mention of that person in the same act.
    if _has(conn, "entry_fact"):
        for r in conn.execute(
                "SELECT item_id, subject_ref, object_ref, predicate FROM entry_fact"
                " WHERE item_id IS NOT NULL AND predicate IN "
                "('owes','attorney-for','goes-abroad','lands-in-ward','king''s-kin')"):
            srole, orole = _FACT_ROLE.get(r["predicate"], (None, None))
            for mid, _s, _e, ref in by_item.get(r["item_id"], ()):
                if srole and ref == r["subject_ref"]:
                    put(mid, srole)
                if orole and ref == r["object_ref"]:
                    put(mid, orole)

    # 2 & 3 need the act text and its char span
    spans = {r["id"]: (r["char_start"], r["item_text"] or "", r["item_type"])
             for r in conn.execute(
                 "SELECT id, char_start, item_text, item_type FROM entry_items")}
    dead = {r["item_id"] for r in conn.execute("SELECT item_id FROM act_quarantine")} \
        if _has(conn, "act_quarantine") else set()

    for item_id, mentions in by_item.items():
        if item_id in dead or item_id not in spans:
            continue
        base, text, itype = spans[item_id]
        # 2. explicit role words. The clerks write the list either before the
        #    word ("A, B and C, jurors") or after it ("mainpernors A and B"), so
        #    both sides are tried -- but only when a person sits IMMEDIATELY
        #    beside the word, joined by list punctuation. That adjacency is what
        #    rejects "the jurors" and "convict the jurors", where the word names
        #    people who are not in the clause at all.
        mo = [(mid, s - base, e - base) for mid, s, e, _r in mentions]
        for m in _ROLE_WORD.finditer(text):
            rname = _role_word_norm(m.group(1))
            _tag_list(text, mo, m.start(), before=True, put=put, role=rname)
            _tag_list(text, mo, m.end(), before=False, put=put, role=rname)
        # 3. recipient: the first addressee after the leading "to/for".
        rrole = _RECIPIENT_ROLE.get(itype)
        if rrole:
            lead = _LEAD_TO.search(text)
            if lead:
                after = [(mid, s) for mid, s, e, _r in mentions
                         if 0 <= (s - base) - lead.end() < 40]
                if after:
                    put(min(after, key=lambda x: x[1])[0], rrole)

    _write(conn, role)
    return {"roles": len(role),
            "by_role": dict(_count(role))}


_JOINER = re.compile(r"[\s,:]*(?:and\s+)?")     # what may sit between list members


def _tag_list(text, mentions, anchor, before, put, role) -> None:
    """Assign `role` to the contiguous person-list adjacent to `anchor`.

    `mentions` is [(mid, start, end)] in the act's own coordinates. Walking out
    from the anchor, each person must be joined to the last by list punctuation
    only; the first gap that is real prose (a verb, "the", a preposition) ends
    the list. If no person is adjacent to the anchor, nothing is tagged -- the
    guard that rejects "the jurors".
    """
    if before:
        cand = sorted((e, s, mid) for mid, s, e in mentions if e <= anchor)
        cand.reverse()
        prev = anchor
        for e, s, mid in cand:
            if e <= prev and _JOINER.fullmatch(text[e:prev]) and prev - e <= 12:
                put(mid, role)
                prev = s
            else:
                break
    else:
        cand = sorted((s, e, mid) for mid, s, e in mentions if s >= anchor)
        prev = anchor
        for s, e, mid in cand:
            if s >= prev and _JOINER.fullmatch(text[prev:s]) and s - prev <= 12:
                put(mid, role)
                prev = e
            else:
                break


_BREAK = re.compile(r"[.;]")


def _clause_start(text: str, pos: int) -> int:
    lo = 0
    for m in _BREAK.finditer(text, 0, pos):
        lo = m.end()
    return lo


def _has(conn, table: str) -> bool:
    return bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table,)).fetchone())


def _count(role: dict[int, str]):
    c: dict[str, int] = defaultdict(int)
    for r in role.values():
        c[r] += 1
    return sorted(c.items(), key=lambda x: -x[1])


def _write(conn, role: dict[int, str]) -> None:
    conn.execute("UPDATE entry_mention SET role=NULL WHERE role IS NOT NULL")
    conn.executemany("UPDATE entry_mention SET role=? WHERE id=?",
                     [(r, mid) for mid, r in role.items()])
    conn.commit()


def run(db_path: str) -> dict:
    conn = connect(db_path)
    try:
        return assign(conn)
    finally:
        conn.close()


def main(argv: list[str]) -> int:
    db = db_from_argv(argv, "", default="data/rolls_current.db")
    n = run(db)
    print(f"{n['roles']:,} person mentions given a role")
    for r, c in n["by_role"].items():
        print(f"   {r:14} {c:,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
