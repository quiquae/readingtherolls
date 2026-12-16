"""Who left the realm, and on whose service -- protection for going abroad.

The rolls grant a man protection or letters of attorney when he leaves England,
and say why: "going beyond seas on the king's service", "in the war of France",
"on pilgrimage". It is where the corpus records who went to war, who went to
Rome, and who simply crossed the Channel on business -- biographical facts about
a person that no list of his lands or debts holds.

BOUND THROUGH MENTIONS. The traveller is the nearest person mention before
"going beyond seas", because the grant is written "protection for X, going
beyond seas". One guard: a name in a genitive -- "son of Richard de Waltham,
going" -- is the father, not the traveller, so a mention the text introduces
with "of" is stepped over.

The qualifier records the errand where the roll states it: war, pilgrimage, the
king's service, or plain passage. Measured precision governs what ships; see
docs/FINDINGS.md.
"""
from __future__ import annotations

import re
from collections import defaultdict

_GO_RE = re.compile(
    r"going\s+(?:beyond\s+(?:the\s+)?seas|to\s+the\s+war|in\s+the\s+war"
    r"|on\s+the\s+king'?s?\s+service\s+beyond|beyond\s+seas\s+in\s+the\s+war)",
    re.I)

# The errand, read from the words around the phrase.
_ERRAND = (
    (re.compile(r"\bwar\b", re.I), "war"),
    (re.compile(r"\bpilgrimage\b", re.I), "pilgrimage"),
    (re.compile(r"king'?s?\s+service", re.I), "king's service"),
)


def _errand(text: str, lo: int, hi: int) -> str:
    window = text[max(0, lo):hi]
    for rx, tag in _ERRAND:
        if rx.search(window):
            return tag
    return "passage"


def travel_facts(conn) -> list[tuple]:
    persons: dict[int, list[tuple]] = defaultdict(list)
    for r in conn.execute(
            "SELECT entry_id, char_start, char_end, resolved_id, surface"
            " FROM entry_mention WHERE kind='person' ORDER BY entry_id, char_start"):
        persons[r["entry_id"]].append(
            (r["char_start"], r["char_end"], r["resolved_id"], r["surface"]))

    dead = {r["item_id"] for r in conn.execute("SELECT item_id FROM act_quarantine")}
    acts: dict[int, list[tuple]] = defaultdict(list)
    for r in conn.execute("SELECT id, entry_id, char_start, char_end FROM entry_items"):
        if r["id"] not in dead:
            acts[r["entry_id"]].append((r["char_start"], r["char_end"], r["id"]))

    out: list[tuple] = []
    for r in conn.execute("SELECT id, year, entry_text FROM entries"
                          " WHERE entry_text LIKE '%going %sea%'"
                          "    OR entry_text LIKE '%going %war%'"):
        ppl = persons.get(r["id"])
        if not ppl:
            continue
        text = r["entry_text"] or ""
        spans = acts.get(r["id"], [])
        for m in _GO_RE.finditer(text):
            item = next((i for lo, hi, i in spans if lo <= m.start() < hi), None)
            if item is None:
                continue
            # nearest person before the phrase, stepping over a genitive father
            traveller = None
            for p in ppl:
                if p[1] <= m.start():
                    pre = text[max(0, p[0] - 4):p[0]].lower()
                    if pre.endswith("of "):     # "son of X" -- X is not travelling
                        continue
                    traveller = p
                elif p[0] > m.start():
                    break
            if traveller is None or traveller[2] is None:
                continue
            out.append((r["id"], item, "person", traveller[2], "",
                        "goes-abroad", _errand(text, m.start(), m.end() + 60),
                        "none", None, "", r["year"], "text"))
    return out
