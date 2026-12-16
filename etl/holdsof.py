"""Who a piece of land was held of -- a fact about the LAND, not the tenant.

"held of the king in chief" is the commonest tenurial phrase in the rolls and
the person layer threw it away, because it names the lord and the tenant is a
small-caps decedent nobody OCR'd. But the LAND is named -- "the manor of Wath,
held of the king" -- and the mention layer has already placed "Wath" at its
offset. So the fact binds to the place: (manor of Wath) held-of (the king).

Read backward off `object_ref`, this is the map of who held England of whom:
every honour and its tenants-in-chief, 10,000 entries of "of the king" alone.

THE BINDING. The tenement is the nearest place mention BEFORE "held of", inside
the same act. That is a rule over offsets, not a parse of the relative clause
("the manor which the said John held of the king"), so it does not have to
understand the clause to get the manor right. The lord after "of" is the crown
where it says king, or a person the entry names; where it is neither -- "of the
said abbot", an office -- the fact is still a place fact, its lord recorded as
text.

Measured precision governs the basis: see docs/FINDINGS.md.
"""
from __future__ import annotations

import re
from collections import defaultdict

from .mentions import whose

# "held of", "holds of", "to hold of", "held ... in chief of". The lord phrase
# is captured so the object can be classified: the crown, a named person, or an
# office named only as text.
_HOLD_RE = re.compile(
    r"\b(?:held|holds|holden|to hold|holding)\b"
    r"(?:\s+\w+){0,4}?\s+of\s+"
    r"(the king|the lord king|our lord the king"
    r"|the said\s+[a-z]+|[A-Z][a-z]+(?:\s+(?:de|le|la)\s+[A-Z][a-z]+)?)",
    re.I)

_CROWN_RE = re.compile(r"\bking\b", re.I)


def _place_before(mentions: list[tuple], pos: int, floor: int) -> tuple | None:
    """The nearest place mention starting before `pos` and after `floor`.

    `floor` is the start of the act, so a tenement never binds across an act
    boundary. Mentions are (char_start, resolved_id, surface), sorted.
    """
    best = None
    for start, ref, surface in mentions:
        if floor <= start < pos:
            best = (start, ref, surface)
        elif start >= pos:
            break
    return best


def holds_of_facts(conn) -> list[tuple]:
    """Every (place) held-of (lord) the rolls state, bound through mentions."""
    # place mentions per entry, and the act spans, from the parsed layer
    places: dict[int, list[tuple]] = defaultdict(list)
    for r in conn.execute(
            "SELECT entry_id, char_start, resolved_id, surface FROM entry_mention"
            " WHERE kind='place' ORDER BY entry_id, char_start"):
        places[r["entry_id"]].append((r["char_start"], r["resolved_id"], r["surface"]))

    acts: dict[int, list[tuple]] = defaultdict(list)
    dead = {r["item_id"] for r in conn.execute("SELECT item_id FROM act_quarantine")}
    for r in conn.execute("SELECT id, entry_id, char_start, char_end FROM entry_items"):
        if r["id"] not in dead:
            acts[r["entry_id"]].append((r["char_start"], r["char_end"], r["id"]))

    linked = None   # lazily built only for entries that need person-lord resolution
    from .mentions import by_entry
    linked = by_entry(conn)

    out: list[tuple] = []
    for r in conn.execute("SELECT id, year, entry_text FROM entries"
                          " WHERE entry_text LIKE '%held%of%'"
                          "    OR entry_text LIKE '%holds%of%'"
                          "    OR entry_text LIKE '%to hold%of%'"):
        pms = places.get(r["id"])
        if not pms:
            continue
        text = r["entry_text"] or ""
        spans = acts.get(r["id"], [])
        here = linked.get(r["id"], {})
        for m in _HOLD_RE.finditer(text):
            act_floor = next((lo for lo, hi, _ in spans if lo <= m.start() < hi), None)
            if act_floor is None:      # phrase in a quarantined act
                continue
            item = next((i for lo, hi, i in spans if lo <= m.start() < hi), None)
            subj = _place_before(pms, m.start(), act_floor)
            if subj is None:
                continue
            _, place_ref, place_surface = subj
            lord = m.group(1)
            if _CROWN_RE.search(lord):
                obj_kind, obj_ref, obj_text = "crown", None, "the king"
            else:
                pid = whose(re.sub(r"^the said\s+", "", lord, flags=re.I), here)
                if pid is not None:
                    obj_kind, obj_ref, obj_text = "person", pid, lord
                else:
                    obj_kind, obj_ref, obj_text = "text", None, lord.strip()
            out.append((r["id"], item, "place", place_ref, place_surface,
                        "held-of", "", obj_kind, obj_ref, obj_text,
                        r["year"], "text"))
    return out
