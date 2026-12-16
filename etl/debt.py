"""Who owed whom, and how much -- the recognisance, bound through mentions.

"John de Reynham acknowledges that he owes to John de Ryngwode 80 marks" is the
commonest money statement in the rolls: 17,581 entries say "owes to", and a
recognisance is a debt registered so it can be levied on default. It is money,
named parties, and an amount -- exactly what a reader asking "what was recorded
here, and for how much" wants, and nothing read it.

BOUND THROUGH MENTIONS, NOT A NAME REGEX. Capturing the debtor's name with a
pattern is fragile -- the debtor is written "X of Y, knight" and a regex grabs
"Alto" off "de Alto Bosco". The mention layer already placed and resolved every
person, so the debtor is simply the last person mention before "owes" and the
creditor the first after "to", both inside the one act. The amount is the sum
mention that follows the creditor before the clause closes.

A self-loan (debtor resolves to the creditor) is dropped: it means the debtor
was not itself a placed mention and the nearest name before "owes" was the
creditor of a previous clause. Better no fact than a wrong one.

Measured precision governs what ships; see docs/FINDINGS.md.
"""
from __future__ import annotations

import re
from collections import defaultdict

# "owes to", "acknowledges that he owes to", "is bound to ... in". The debtor is
# whoever the clause is about; the creditor follows "to".
_OWE_RE = re.compile(r"\b(?:owes?|owe)\s+to\b|\bbound\s+to\b", re.I)

# One act can register many debts -- "A owes to B 10 marks; C owes to D 40s.;
# ..." -- and binding across them is the failure this rule was measured into:
# the creditor of one paired with the amount of the next. So the parties bind
# inside ONE recognisance, and its walls are the NEIGHBOURING debt verbs, not
# punctuation: a full stop is no boundary here because "122l. 18s. 4d." is one
# amount with three of them, and breaking on the stop cuts the sum in half.
# The verb that opens each debt is the honest divider.
_VERB_RE = re.compile(r"\b(?:acknowledges?|owes?|owe|bound)\b", re.I)


def _walls(verbs: list[int], pos: int, floor: int, ceil: int) -> tuple[int, int]:
    """The recognisance around `pos`: from the previous debt verb to the next."""
    lo = floor
    hi = ceil
    for v in verbs:
        if v < pos:
            lo = max(lo, v)
        elif v > pos + 4:          # +4 so "owes" itself is not read as the next
            hi = min(hi, v)
            break
    return lo, hi


def _last_in(ms: list[tuple], lo: int, hi: int):
    best = None
    for start, end, ref, surface in ms:
        if lo <= start and end <= hi:
            best = (start, end, ref, surface)
        elif start >= hi:
            break
    return best


def _first_in(ms: list[tuple], lo: int, hi: int):
    for start, end, ref, surface in ms:
        if start >= lo and end <= hi:
            return (start, end, ref, surface)
        if start >= hi:
            break
    return None


def debt_facts(conn) -> list[tuple]:
    persons: dict[int, list[tuple]] = defaultdict(list)
    sums: dict[int, list[tuple]] = defaultdict(list)
    for r in conn.execute(
            "SELECT entry_id, char_start, char_end, kind, resolved_id, surface"
            " FROM entry_mention WHERE kind IN ('person','sum')"
            " ORDER BY entry_id, char_start"):
        row = (r["char_start"], r["char_end"], r["resolved_id"], r["surface"])
        (persons if r["kind"] == "person" else sums)[r["entry_id"]].append(row)

    dead = {r["item_id"] for r in conn.execute("SELECT item_id FROM act_quarantine")}
    acts: dict[int, list[tuple]] = defaultdict(list)
    for r in conn.execute("SELECT id, entry_id, char_start, char_end FROM entry_items"):
        if r["id"] not in dead:
            acts[r["entry_id"]].append((r["char_start"], r["char_end"], r["id"]))

    out: list[tuple] = []
    for r in conn.execute("SELECT id, year, entry_text FROM entries"
                          " WHERE entry_text LIKE '%owe%to%'"
                          "    OR entry_text LIKE '%bound to%'"):
        ppl = persons.get(r["id"])
        if not ppl:
            continue
        text = r["entry_text"] or ""
        smn = sums.get(r["id"], [])
        spans = acts.get(r["id"], [])
        verbs = [v.start() for v in _VERB_RE.finditer(text)]
        for m in _OWE_RE.finditer(text):
            act = next(((lo, hi, i) for lo, hi, i in spans if lo <= m.start() < hi), None)
            if act is None:
                continue
            a_lo, a_hi, item = act
            _, wall = _walls(verbs, m.start(), a_lo, a_hi)
            # debtor: the nearest person before "owes" -- in a list the previous
            # recognisance's clerk sits further back, so nearest is right.
            # creditor and amount: forward from "owes", but stopped at the next
            # debt verb so they cannot borrow the following recognisance's party
            # or its sum.
            debtor = _last_in(ppl, a_lo, m.start())
            creditor = _first_in(ppl, m.end(), wall)
            if not debtor or not creditor:
                continue
            dref, cref = debtor[2], creditor[2]
            if dref is None:                 # subject must resolve to a person
                continue
            if dref == cref:                 # self-loan: a mis-bind, dropped
                continue
            amt_text = _amount(text, smn, creditor[1], wall)
            out.append((r["id"], item, "person", dref, "",
                        "owes", amt_text, "person", cref, creditor[3],
                        r["year"], "text"))
    return out


def _amount(text: str, sums: list[tuple], lo: int, hi: int) -> str:
    """The debt sum, as written -- a compound "122l. 18s. 4d." kept whole.

    A recognisance states pounds, shillings and pence as three sum mentions in a
    row. Binding only the first loses two thirds of the money, so consecutive
    sums with nothing but spacing between them are joined back into the one
    amount the clerk wrote.
    """
    run = [s for s in sums if lo <= s[0] and s[1] <= hi]
    if not run:
        return ""
    first = run[0]
    last_end = first[1]
    parts = [first]
    for s in run[1:]:
        if s[0] - last_end <= 3 and not text[last_end:s[0]].strip(" .,"):
            parts.append(s)
            last_end = s[1]
        else:
            break
    return text[parts[0][0]:parts[-1][1]].strip()
