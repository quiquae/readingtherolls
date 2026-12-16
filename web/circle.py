"""One person's circle: who the rolls put around them, drawn.

THE TABLE STORES ONE ROW PER ENTRY, NOT ONE PER RELATIONSHIP, and everything
here exists because of that. Joan de Sakeville has 20 rows toward Andrew de
Sackville and they are ONE marriage: 12 read out of "late the wife of", 3 out
of a marriage clause, 3 with no event named, and 2 more that read her as his
father. 44,676 of the corpus's 44,969 pairs carry more than one row like that,
and 26,532 of them rest on a single entry, 12,122 on two, with a tail past
forty. A drawing that put an edge on the page per row would draw twelve lines
between Joan and Andrew, which is exactly what the owner was looking at when
they said half of it looked like the same person being named.

So: ONE EDGE PER PERSON PAIR. The rows behind it become the edge's evidence,
counted, with the entry each reading came from still reachable.

WHOSE DEATH IT IS. 17,597 `wife` rows carry `event_type='death'` and 17,851
`husband` rows carry it too: one clause, "late the wife of X", recorded from
both ends, and it is X who died, not her. Nothing here labels an edge with an
event, for that reason. An edge is labelled with the RELATIONSHIP, in the
corpus's own word, and the word is read off the counterpart's own row: 99.6% of
the 89,550 directed pairs carry a row in both directions, so "what Andrew is to
Joan" is a thing the corpus says, not a thing this module reverses.

THREE KINDS, because that is what the owner asked to be able to tell apart:
a MARRIAGE, a FAMILY tie, and being NAMED TOGETHER. The first two are stated by
the editors and come from `person_relationships`; which word is which comes
from `etl.kinwords`, derived from the corpus and disposed of by a curator in
``data/aalt/kin_roles.csv``. The third is measured, and it is `etl.network`'s
edge set read through `web.network`, which already divides popularity out and
already grades an edge exact / inferred / uncertain. It is not measured again
here.

NO NUMBER REACHES THE READER AS CONFIDENCE. `person_relationships.confidence`
is a float (0.7, 0.65) and never leaves this module. A stated relationship is
`exact`, or `uncertain` where the reading was flagged; a measured one carries
whatever word `etl.network` gave it. Three words, the project's three.

EVERY EDGE CARRIES ITS YEARS. "wife of, 18" tells a reader how much evidence
there is and nothing about the relationship; "wife of, 1316 to 1349" is the
marriage. The year is the year of the ENTRY that attests the tie, so it is a
date the tie was true BY and never the date it began, and where a pair is
attested across years the SPAN is the fact: Joan de Sakeville and Andrew run
1316 to 1349, which is a marriage of thirty years, and it is the same span that
tells two men of one name apart.

AND A RECORD IS CUT WHERE THE ROLLS BURY A MAN. Hugh le Despenser's record
carries eight wives, which is not a man, it is seven of them pooled under one
name. `etl.life_events.lifetimes` already cuts that record where "the rolls
bury a man and then name one alive with a different wife", and `spans()` below
CALLS it rather than measuring it again: the bands become a strip under the
drawing, and taking one narrows the ring to the man who lived in it. Nothing is
deleted by that. The whole record is one click away, every band links to its
own entries, and a death that never cut anything (Laurence de Hastynges, dead
by 1348 with 418 entries after) is drawn as a mark on the strip rather than a
cut, because a death date is an UPPER bound and only a crossing is evidence.
"""
from __future__ import annotations

import math
import os
import sqlite3
from typing import NamedTuple

from etl import life_events
from etl.db import named_person_sql
from etl.kinwords import FAMILY, MARRIAGE, OTHER, load as load_roles
from .people import entry_count

# ---------------------------------------------------------------- the drawing
#
# The ring is an ellipse and a name needs room to be read beside it, so what
# fits is arithmetic rather than taste. A name and its word are two lines of
# type wanting 30px of VERTICAL room, and vertical room is what the ring is
# short of: labels lie to the left and right of it, so the whole of one side
# has 2*ry of it to give away. Both sides together hold 24.
#
# It was 35 first, off the ring's PERIMETER, and the drawing proved it wrong:
# labels are horizontal and arc is not what they consume. Isabella de Vescy's
# 35 came out as a wall of overlapping type at the top and bottom of the ring,
# which is the hairball this page exists not to be.
#
# What it costs is measured, not assumed: of the 61,938 people the rolls give a
# stated relative, 99.96% have 24 or fewer, so the family half of almost every
# ring is drawn whole. The measured company is what runs to hundreds, and it
# takes the room the family leaves and counts the rest out to a link.
CX, CY = 450.0, 240.0
# RY is the ring's height, which is the room there is for names; RX is how far
# out the two columns of names stand from the centre.
RX, RY = 250.0, 180.0
LABEL_PITCH = 30.0
# How far out along its own spoke each dot sits. Just short of the name, so the
# spoke reads as a line from the person to the person, with the weight of the
# evidence marked on it.
_DOT_ALONG = 0.86


def ring_capacity(ry: float = RY, pitch: float = LABEL_PITCH) -> int:
    """How many labelled nodes fit: the two sides' vertical room, over pitch."""
    return int(2 * (2 * ry) // pitch)


CAPACITY = ring_capacity()


class Ring(NamedTuple):
    """The ellipse a drawing is laid on. One object so the layout, the spacing
    and the box cannot be given three different rings."""
    cx: float = CX
    cy: float = CY
    rx: float = RX
    ry: float = RY
    pitch: float = LABEL_PITCH

    @property
    def capacity(self) -> int:
        return ring_capacity(self.ry, self.pitch)


RING = Ring()

# A NAME CANNOT SHRINK, SO THE RING IS WHAT GIVES.
#
# The drawing is two columns of type with an ellipse between them, and at the
# default ring it comes out about 900px wide. A phone is 390. The browser then
# scales the whole thing, TYPE INCLUDED, by 0.43, and 13px labels render at
# five and a half: the page is unreadable on the device most people will open
# it on, and no CSS can fix it, because a font-size inside a viewBox is in user
# units and is scaled with everything else.
#
# What can be given up is the ring's WIDTH. The names still need their room,
# so the two columns are held and `rx` falls until the drawing fits, which on a
# phone leaves a narrow spine with names either side and type at nearly full
# size. The height is not touched: a ring that held 24 people on a desktop
# holds the same 24 on a phone, so the two readers are never shown different
# people, and vertical room costs nothing but a scroll.
_NAME_ROOM = 150.0            # a column of names, at the 13px label size
_LABEL_GAP = 14.0             # the gap between the ring and its labels
_MIN_RX = 46.0                # below this the spokes stop reading as spokes
WIDE = 2 * (RX + _LABEL_GAP + _NAME_ROOM)


def ring_for(width: float = 0) -> Ring:
    """The ring to draw at this many CSS pixels of reader's screen.

    `width` is what the browser measured and told us (see `circle.js`); zero
    means nobody said, which is every first paint and every reader without
    JavaScript, and the answer then is the ring this page was designed at.
    """
    if not width or width >= WIDE:
        return RING
    rx = (width - 2 * _NAME_ROOM) / 2.0 - _LABEL_GAP
    return RING._replace(rx=round(max(_MIN_RX, min(RX, rx)), 1))

# Where each kind sits on the ring, clockwise from the top, and how the groups
# follow one another. Parents above, marriage to the right, children below,
# everyone else to the left: the order a reader already expects from a family
# diagram, so nothing has to be captioned.
_GROUPS = (("up", -90.0), ("marriage", 0.0), ("down", 90.0),
           ("level", 180.0), ("out", 200.0), ("together", 235.0))
_ORDER = {g: i for i, (g, _) in enumerate(_GROUPS)}
_CENTRE = dict(_GROUPS)

# Reading a role the other way up. A row saying "Q is the son of P" puts P
# above Q, so on Q's page it puts P above; on P's page it puts Q below.
_FLIP = {"up": "down", "down": "up"}


def _roles() -> dict:
    return load_roles()


def _place(role: str, reverse: bool) -> tuple[str, str]:
    """(kind, group) for a stated relationship read from one end.

    `reverse` means the row was written under the OTHER person, so its side has
    to be turned about before it says where they stand relative to this one.
    """
    spec = _roles().get((role or "").lower()) or {"kind": OTHER, "side": "out"}
    side = spec["side"]
    if reverse:
        side = _FLIP.get(side, side)
    if spec["kind"] == MARRIAGE and side == "level":
        return MARRIAGE, "marriage"
    if side in ("up", "down", "level"):
        return spec["kind"], side
    return spec["kind"], "out"


def stated(conn: sqlite3.Connection, person_id: int) -> list[dict]:
    """Every relationship the editors state for this person, one per person.

    ONE DIRECTION, on the index. `person_relationships` is indexed on
    `person_id` and not on `related_person_id`, so asking the second direction
    scans all 252,581 rows, which is a second of every page view. It buys
    almost nothing: `etl.people` mirrors every clause under the other party, so
    89,162 of the 89,550 directed pairs are already written both ways round.
    The 388 that are not are missing from one of the two people's rings, and a
    scan per page view is the wrong price for them.
    """
    # MIN(uncertain), not MAX: a pair read plainly in thirteen entries and
    # doubtfully in three is a plain reading. Joan's marriage carries both, and
    # MAX called the whole thing uncertain.
    #
    # THE YEARS ARE PER READING, not per pair. Joan is Andrew's wife in
    # eighteen entries running 1316 to 1349 and his "father" in two, in 1381:
    # one span belongs to the marriage and the other to the misreading, and
    # pooling them would print a marriage lasting sixty-five years.
    _COLS = ("SELECT %s AS other, pr.role, MIN(pr.uncertain) AS unc,"
             " COUNT(DISTINCT pr.entry_id) AS n, MIN(e.slug) AS src,"
             " MIN(e.year) AS y0, MAX(e.year) AS y1"
             " FROM person_relationships pr"
             " LEFT JOIN entries e ON e.id = pr.entry_id")
    rows = conn.execute(
        (_COLS % "pr.related_person_id") +
        " WHERE pr.person_id = ? AND pr.related_person_id IS NOT NULL"
        "   AND pr.related_person_id <> pr.person_id"
        " GROUP BY pr.related_person_id, pr.role", (person_id,)).fetchall()
    ids = sorted({r["other"] for r in rows})
    if not ids:
        return []
    people = {r["id"]: r for r in conn.execute(
        "SELECT id, slug, display_name, canonical_name FROM persons"
        f" WHERE id IN ({','.join('?' * len(ids))})", ids)}

    by_other: dict[int, dict] = {}
    for r in rows:
        who = people.get(r["other"])
        if not who or not who["slug"]:
            continue                      # a counterpart this build dropped
        kind, group = _place(r["role"], reverse=False)
        mine = by_other.setdefault(r["other"], {
            "id": r["other"], "slug": who["slug"],
            "name": who["display_name"] or who["canonical_name"],
            "readings": []})
        mine["readings"].append({
            "kind": kind, "group": group, "n": r["n"], "src": r["src"],
            "y0": r["y0"], "y1": r["y1"],
            "certainty": "uncertain" if r["unc"] else "exact",
            "word": _word(r["role"], False, group)})
    out = []
    for rec in by_other.values():
        rec["readings"].sort(key=lambda d: (-d["n"], d["group"], d["word"]))
        first = rec["readings"][0]
        rec.update({k: first[k] for k in
                    ("kind", "group", "word", "certainty", "src", "y0", "y1")})
        rec["entries"] = first["n"]
        # A pair the rolls read two ways keeps both. Joan is Andrew's wife in
        # 18 entries and, on two more, his father: the second reading is an
        # extraction error, and deleting it would hide it from the only people
        # who can correct it.
        rec["also"] = [d for d in rec["readings"][1:] if d["word"] != first["word"]]
        out.append(rec)
    out.sort(key=lambda d: (_ORDER.get(d["group"], 9), -d["entries"], d["name"]))
    return out


# What the ring says when the phrase cannot be taken from the corpus: the group
# the measurement put the person in, said plainly. Never "father" for a woman.
_SIDE_WORD = {"up": "parent", "down": "child", "marriage": "married",
              "level": "family", "out": "family"}


def _word(role: str, reverse: bool, group: str) -> str:
    """The relationship, phrased FROM the person whose page this is.

    "son of", "father of", "wife of": the rolls' own word, in the direction
    they wrote it, so the centre of the ring completes the phrase and nothing
    has to be turned about. Turning it about is exactly what goes wrong.
    `etl.people` mirrors every clause with `_RECIP.get(role, role)`, and that
    map sends both `son` and `daughter` to `father`, so three of the four
    people the rolls make Hugh le Despenser's parent are women whose mirrored
    row calls them his father.

    A row written under the OTHER person has no phrase this page can use, so it
    falls back to the counterpart word the corpus measured, and to the group
    where even that was never recorded. That is 388 of 89,550 directed pairs.
    """
    if not reverse:
        return f"{role} of"
    spec = _roles().get((role or "").lower()) or {}
    other = spec.get("other_is") or ""
    # `son` and `daughter` both measure back to `father`, which is the mirror
    # writer's default rather than the rolls' word, so the group answers here.
    return f"{other} of" if other and other != "father" else _SIDE_WORD.get(group, "family")


def together(conn, net, person_id: int, kin: set, limit: int,
             window=None) -> tuple:
    """(the strongest, how many there are). Named in the same entries.

    `web.network.associates` is that ranking, and it is the same one the person
    page and the entries page use, so this drawing cannot disagree with them
    about who somebody's company is. Anyone the editors already name as kin is
    dropped: they are on the ring already, with a better word than "together".

    The whole list is asked for and then cut, rather than asked for by the
    handful, because the number on the way out has to be the number of people
    there are: Hugh le Despenser stands with 387 and the ring can label eleven.
    Subtracting the kin count from a degree would not do it, since not every
    stated relative is in the measured edge set.
    """
    from web import network as peoplenet
    if net is None:
        return [], 0
    rows = [{"slug": r["slug"], "name": r["name"], "entries": r["n"],
             "kind": "together", "group": "together", "word": "",
             "certainty": r["confidence"], "y0": r["y0"], "y1": r["y1"],
             "src": None, "also": []}
            for r in peoplenet.associates(conn, net, person_id, limit=10 ** 6)
            if r["slug"] not in kin]
    rows = [r for r in rows if in_window(r, window)]
    return rows[:limit], len(rows)


def layout(nodes: list[dict], ring: Ring = RING) -> list[dict]:
    """Order the nodes round the ring, clockwise, groups kept together.

    Each group takes an arc in proportion to how many it holds, and the first
    group is anchored so it lands where a reader expects it: parents on top,
    marriage to the right, children below. With one relationship the whole ring
    is that group's, and a lone husband sits beside his wife rather than over
    her head.

    INSIDE A GROUP THE ORDER IS THE YEARS. Hugh le Despenser's record names
    eight wives, and ordered by how much each rests on they came down the right
    of the ring in no order at all, which is a picture of one man with eight
    wives. Ordered by when the rolls attest them, the same eight read down the
    page as Isabella, Margaret, Eleanor, Joan, Elizabeth, Alice, Sibyl: a
    succession, which is what they are. It is only the ORDER; who is drawn at
    all is still settled by weight, in `circle`, so a crowded ring drops the
    least attested rather than the latest.

    What the ring settles is ORDER and HEIGHT. The dot itself is put back on
    the line from the centre to its own name once the names have been spaced
    (`page`), because a name has to be readable and a dot only has to be found.
    """
    if not nodes:
        return []
    nodes = sorted(nodes, key=lambda d: (_ORDER.get(d["group"], 9),
                                         d.get("y0") or 9999,
                                         -(d.get("entries") or 0)))
    # A VISIBLE GAP BETWEEN GROUPS, and a caption on each.
    #
    # "coloring isn't good enough fyi for that -- should be in a different part
    # or something? for the family stuff!!! just feels weird still".
    #
    # The groups were already contiguous arcs in the order a family diagram
    # uses -- parents up, marriage right, children down -- but they ran into
    # one another with no gap and no label, so the ring read as one circle of
    # names and the arrangement carried nothing a reader could see. The angle
    # each group would otherwise have used for one more node is spent on empty
    # ring instead, which is what makes the division visible; `arcs` below
    # carries each group's midpoint so the drawing can caption it.
    n = len(nodes)
    seen: list[str] = []
    for d in nodes:
        if d["group"] not in seen:
            seen.append(d["group"])
    # No gap worth the name on a ring holding two or three people, and never so
    # much that the names crowd: bounded by how much ring there is to give.
    gap = 0.0 if len(seen) < 2 else min(14.0, 120.0 / len(seen), 240.0 / n)
    step = (360.0 - gap * len(seen)) / n
    start = _CENTRE.get(nodes[0]["group"], 0.0) - step * (
        sum(1 for d in nodes if d["group"] == nodes[0]["group"]) / 2.0)
    arcs: dict[str, list[float]] = {}
    at, last = start, None
    for i, d in enumerate(nodes):
        if last is not None and d["group"] != last:
            at += gap
        last = d["group"]
        mid = at + step * 0.5
        arcs.setdefault(d["group"], [mid, mid])[1] = mid
        at += step
        a = math.radians(mid)
        d["x"] = ring.cx + ring.rx * math.cos(a)
        d["y"] = ring.cy + ring.ry * math.sin(a)
        # EVERY label leans left or right, including the ones at the very top
        # and bottom of the ring. A centred label eats width instead of height,
        # and width is what two names at the top of the ring collide over:
        # Isabella de Vescy's came out as "David deRogeralgiMalberthorp". Once
        # they all lean, one rule spaces all of them.
        d["lean"] = 1 if math.cos(a) >= 0 else -1
        d["anchor"] = "start" if d["lean"] > 0 else "end"
        d["ly"] = d["y"] + 4
    # Where each group's caption hangs: the middle of its own arc, pushed
    # outside the ring so it never lands on a name. Marked on the FIRST node of
    # each group, so the template draws one caption per group while iterating
    # the nodes it is already drawing -- no second structure to keep in step.
    for i, d in enumerate(nodes):
        lo, hi = arcs[d["group"]]
        a = math.radians((lo + hi) / 2.0)
        d["group_head"] = i == 0 or nodes[i - 1]["group"] != d["group"]
        d["gx"] = ring.cx + (ring.rx + 14) * math.cos(a)
        d["gy"] = ring.cy + (ring.ry + 14) * math.sin(a)
        d["ganchor"] = "start" if math.cos(a) >= 0 else "end"
    return _unstack(nodes, ring)


def _unstack(nodes: list[dict], ring: Ring = RING) -> list[dict]:
    """Slide labels apart down each side until none sits on another.

    Equal angles are not equal spacing on an ellipse: the arcs nearest the
    sides bunch up, and two names 12 degrees apart there land 9px apart. Order
    is what the ring settled and order is preserved, so a name moves as little
    as it can and the side ends up centred where it began.
    """
    for lean in (-1, 1):
        side = sorted((d for d in nodes if d["lean"] == lean),
                      key=lambda d: d["ly"])
        if len(side) < 2:
            continue
        was = (side[0]["ly"] + side[-1]["ly"]) / 2
        for a, b in zip(side, side[1:]):
            b["ly"] = max(b["ly"], a["ly"] + ring.pitch)
        drift = (side[0]["ly"] + side[-1]["ly"]) / 2 - was
        for d in side:
            d["ly"] -= drift
    return nodes


# The stated ties, cut by GENERATION as well as by kind. `etl.kinwords` already
# decides which side of a person a role sits on (up / level / down), curated in
# data/aalt/kin_roles.csv; these are the page's names for those sides. FAMILY
# stays importable and answerable -- old links carry ?kind=family -- but it is
# no longer a chip, because a heap holding a man's father, his sons and his
# brother-in-law answers no question anybody asks.
PARENTS, CHILDREN, KIN = "parents", "children", "kin"
KINDS = (MARRIAGE, PARENTS, CHILDREN, KIN, FAMILY, "together")


def _is_kin(d: dict) -> bool:
    """A tie the editors STATE, as against one measured from co-occurrence.

    OTHER counts: the rolls state it, the curator's file simply has no
    generation for the word. Dropping it would lose readings from the page,
    which is the fault this project has already paid for once.
    """
    return d["kind"] in (FAMILY, OTHER)
# Roughly how wide a character of the 13px label is, for reserving room in the
# viewBox. Only the box depends on it: getting it wrong pads or crops the
# margin, never the drawing.
_CHAR_W = 6.6
_NOTE_CHAR_W = 5.6                     # the 11px line under it


def years(y0, y1) -> str:
    """A span, in the site's one wording for one. "1316 to 1349"; "1330" where
    the rolls attest a pair in a single year; nothing where they carry no
    readable date at all."""
    a = _year_int(y0)
    b = _year_int(y1)
    if a and b and a != b:
        return f"{a} to {b}"
    return str(a or b or "")


def _year_int(v):
    try:
        return int(str(v)[:4])
    except (TypeError, ValueError):
        return None


def _view_box(nodes: list[dict], ring: Ring = RING) -> tuple[str, int, int]:
    """A box drawn around what is actually on the page.

    A fixed box would leave a person with one husband sitting in the middle of
    an empty field the size of Hugh le Despenser's, since 79.8% of the 61,938
    people with a stated relative have exactly one.
    """
    xs, ys = [ring.cx - 40, ring.cx + 40], [ring.cy - 46, ring.cy + 46]
    for n in nodes:
        # The years made the note the widest thing on some rings: "uncertain ·
        # 1330 to 1349 · 16" is longer than most names. Measuring the name
        # alone cropped it off the edge of the box.
        w = max((len(n["name"]) + 4) * _CHAR_W,
                (len(n.get("note") or "") + 2) * _NOTE_CHAR_W)
        xs += [n["lx"] - (w if n["anchor"] != "start" else 0),
               n["lx"] + (w if n["anchor"] != "end" else 0)]
        ys += [n["y"] - 26, n["ly"] + 22]
    x0, y0 = min(xs) - 8, min(ys) - 8
    w, h = round(max(xs) - x0 + 16), round(max(ys) - y0 + 16)
    # The box's own numbers go on the element as well, so a drawing of one
    # husband renders at its own size instead of being blown up to the width of
    # the page: 79.8% of these have exactly one person on them.
    return f"{x0:.0f} {y0:.0f} {w} {h}", w, h


def in_window(node: dict, window) -> bool:
    """Is this pair attested inside the chosen years?

    OVERLAP, and the edge still prints its own whole span. A window on this
    page asks WHICH MAN this is, not how much of a marriage fell inside a
    band: Eleanor le Despenser is attested against this record from 1314 to
    1354, which straddles the death of 1326, and a band that recounted her to
    its own edges would print a number that the entries behind the link do not
    add up to. So the years choose who is drawn and every edge keeps its own
    count and its own span, which is what the link beside it opens.
    """
    if not window:
        return True
    # The window arrives as the site's own date strings ("1326-12-06", or a
    # bare "1326"); an edge carries the YEARS of the entries behind it, which
    # is the finest thing `entries.year` holds. Both ends are read to a year.
    lo, hi = _year_int(window[0]), _year_int(window[1])
    y0, y1 = _year_int(node.get("y0")), _year_int(node.get("y1"))
    if y0 is None and y1 is None:
        return False                  # nothing to place: it belongs to no band
    y0 = y0 if y0 is not None else y1
    y1 = y1 if y1 is not None else y0
    return (hi is None or y0 <= hi) and (lo is None or y1 >= lo)


def circle(conn, net, person_id: int, kind: str = "", ring: Ring = RING,
           window=None) -> dict:
    """Everything the page draws and the counts it offers, in one pass.

    `held` is how many people there ARE of the chosen kind and `shown` how many
    the ring could label. They differ only for the measured company, which is
    the only one that runs to hundreds, and the page prints both rather than
    letting a capped ring read as a complete answer.
    """
    capacity = ring.capacity
    kin = [d for d in stated(conn, person_id) if in_window(d, window)]
    kin_slugs = {d["slug"] for d in kin}
    room = capacity if kind == "together" else max(capacity - len(kin), 0)
    mates, mates_total = together(conn, net, person_id, kin_slugs, room, window)
    # PARENTS, CHILDREN AND THE REST ARE NOT ONE THING. "different kinds of
    # connections at the very least should be organized differently eg. parent
    # of/child of/wisfe --> different categories of relationship!!!!"
    #
    # Nothing new is measured for this. Every node already carries the `group`
    # `_place` read off the curator's `side` column in kin_roles.csv -- up,
    # level, down -- and the page threw it away, offering one "Family" chip
    # that put a man's father, his sons and his brother-in-law in one heap.
    #
    # `kin` keeps its old meaning of "a stated tie that is neither a marriage
    # nor a generation": the sideways and unplaced ones. So the four stated
    # chips still partition the stated ties exactly, and nothing can fall
    # between them.
    counts = {
        MARRIAGE: sum(1 for d in kin if d["kind"] == MARRIAGE),
        PARENTS: sum(1 for d in kin if _is_kin(d) and d["group"] == "up"),
        CHILDREN: sum(1 for d in kin if _is_kin(d) and d["group"] == "down"),
        KIN: sum(1 for d in kin
                 if _is_kin(d) and d["group"] not in ("up", "down")),
        "together": mates_total,
    }
    if kind == MARRIAGE:
        shown, held = [d for d in kin if d["kind"] == MARRIAGE], counts[MARRIAGE]
    elif kind in (PARENTS, CHILDREN):
        want = "up" if kind == PARENTS else "down"
        shown = [d for d in kin if _is_kin(d) and d["group"] == want]
        held = counts[kind]
    elif kind == KIN:
        shown = [d for d in kin
                 if _is_kin(d) and d["group"] not in ("up", "down")]
        held = counts[KIN]
    elif kind == FAMILY:
        # The old one-heap chip. Kept as a redirect rather than deleted so a
        # bookmarked or linked ?kind=family still answers with the family
        # rather than with everybody.
        shown = [d for d in kin if _is_kin(d)]
        held = len(shown)
    elif kind == "together":
        shown, held = mates, mates_total
    else:
        shown, held = kin + mates, len(kin) + mates_total
    return {"nodes": layout(shown[:capacity], ring), "counts": counts,
            "shown": min(len(shown), capacity), "held": held,
            "stated": len(kin), "capacity": capacity,
            "total": len(kin) + mates_total}


# What each chip is called. A generation up, a generation down, a marriage,
# the rest of the stated kin, and turning up in the same entries. The four
# stated chips partition the stated ties exactly, so the counts add up to the
# stated total and nothing hides between two chips.
CHIPS = ((PARENTS, "Parents"), (MARRIAGE, "Married"), (CHILDREN, "Children"),
         (KIN, "Other kin"), ("together", "Named together"))


def spans(conn, person_id: int, root: str, window=None) -> dict | None:
    """The lives this record can hold, as a strip under the drawing.

    THE SPLIT IS NOT MEASURED HERE. `etl.life_events.lifetimes` cuts a pooled
    record where the rolls bury a man and then name one alive with a DIFFERENT
    wife, and it is the site's one answer to that question: the person page
    draws the same bands from the same call. This lays them on a strip and
    hangs a year window off each, because on a map of people the split is the
    thing a reader most needs to act on. Hugh le Despenser's record names eight
    wives, and the eight are seven men: taking a band takes the man.

    A DEATH IS AN UPPER BOUND, so a band that nothing contradicted is not cut.
    Laurence de Hastynges is dead by 1348 and the rolls go on naming him in 418
    entries, which is his estate or the next Laurence, and the corpus does not
    say which. That death is drawn as a MARK on the strip, not a cut, and the
    mark opens the years after it so a reader can look at them and judge.

    None where there is nothing to choose between: one band, no death, which is
    most people and wants no control at all.
    """
    lv = life_events.lifetimes(conn, person_id)
    bands = [b for b in lv["bands"] if b["y0"]]
    if not bands:
        return None
    # A single band with no death is one undivided life and the strip would be
    # one segment covering the whole of itself: a control whose only setting is
    # the one already showing. Joan de Sakeville has exactly that.
    if len(bands) < 2 and not any(b["death"] for b in bands):
        return None
    c0 = _year_int(bands[0]["y0"]) or 0
    c1 = max(_year_int(b["y1"] or b["y0"]) or 0 for b in bands)
    width = (c1 - c0) or 1
    out, marks = [], []
    for i, b in enumerate(bands):
        y0 = _year_int(b["y0"]) or c0
        y1 = _year_int(b["y1"] or b["y0"]) or y0
        span = years(y0, y1)
        out.append({
            "y0": y0, "y1": y1, "n": b["n"], "span": span,
            "left": round(100.0 * (y0 - c0) / width, 2),
            "width": round(max(100.0 * (y1 - y0) / width, 0.8), 2),
            "href": f"{root}?date_from={b['date_from']}&date_to={b['date_to']}",
            "on": bool(window) and window == (b["date_from"], b["date_to"]),
            "death": _year_int(b["death"]),
            "after": b["after"],
            "certainty": b["certainty"],
            # One sentence, on the hover, so the strip itself carries no prose.
            "title": _band_title(b, span),
        })
        # The cut, drawn through the strip where the rolls buried him. On the
        # last band there is no cut, only a bound, and it opens the years the
        # rolls went on enrolling after it.
        if b["death"]:
            dy = _year_int(b["death"]) or y1
            marks.append({
                "y": dy, "left": round(100.0 * (dy - c0) / width, 2),
                "cut": i < len(bands) - 1, "after": b["after"],
                "slug": b["death_slug"],
                "href": f"{root}?date_from={b['death']}",
                "title": (f"Dead by {dy}. An upper bound: a death reaches the"
                          f" rolls only after it happened."
                          + (f" {b['after']:,} entries are enrolled after it."
                             if b["after"] else "")),
            })
    return {"bands": out, "marks": marks, "y0": c0, "y1": c1,
            "cuts": lv["cuts"], "undated": lv["undated"],
            "whole": root, "on_whole": not window}


def _band_title(b: dict, span: str) -> str:
    """What one band of a record is, in one line, for the hover."""
    bits = [span, f"{b['n']:,} entr{'y' if b['n'] == 1 else 'ies'}"]
    if b["death"]:
        bits.append(f"dead by {_year_int(b['death'])}")
    elif b["widowed"]:
        bits.append(f"widowed by {_year_int(b['widowed'])}")
    who = [s["name"] for s in b["spouses"][:2]]
    if who:
        bits.append(", ".join(who))
    return ", ".join(bits)

# Counted once per pair of files, exactly as web.network counts its edges: the
# scan is over 195,818 linked rows and the answer only changes when the corpus
# is replaced, which is how this site deploys.
_BIGGEST: dict[tuple, list] = {}


def _true_counts(conn, rows: list[dict]) -> list[dict]:
    """Replace the stored entry_count with the number the person's own page
    prints.

    `persons.entry_count` is a build-time denormalisation that counts second
    readings and paratext too: 3,187 against the 2,325 /person/hugh-le-despenser
    heads its list with. One count, one number (DESIGN-RULES R-58), so the
    column a reader sees is measured the way every other page measures it.

    AFTER the LIMIT, and only for the rows that survived it. Putting this
    subquery in the SELECT list would run it for every person in the corpus
    who has a relative named, which is tens of thousands, before the fifty
    are chosen. The stored column still does the ORDERING, where being a few
    per cent high cannot change who is in the top fifty.
    """
    for r in rows:
        pid = r.pop("person_id", None)
        if pid is not None:
            # web.people.entry_count, which this module already imports: the
            # one implementation of "how many entries may this person's pages
            # claim", not a second copy of its SQL.
            r["entry_count"] = entry_count(conn, pid)
    return rows


def biggest(conn: sqlite3.Connection, db_path, q: str = "",
            limit: int = 50) -> list[dict]:
    """Whose circle is worth opening: the people with the most relatives named.

    The corpus's own answer to "which of these maps has anything in it", and
    the way into them. It doubles as a reading of the corpus: the longest lists
    are pooled records, five generations of Despensers under one name, which is
    a thing worth being able to see rather than hide.

    Records with no surname are left out, the rule `/people` already applies
    for the same reason: a woman named only "Joan" in a marriage clause is
    filed with every other one, and that record came top of this list with 152
    relatives, none of whom are the same woman's.
    """
    # HOW WELL EACH CIRCLE IS ATTESTED, in the project's three words rather
    # than a score. A relationship row carries the two flags the reading made:
    # `uncertain` where the clause could not be read with confidence,
    # `inferred` where it was worked out rather than stated, and neither where
    # the entry says it plainly.
    #
    # EACH RELATIVE IS COUNTED ONCE. The same person is often named across
    # several rows with different flags, so counting the flags directly gave
    # 13 + 12 + 24 = 49 under a circle of 38, and a count that does not add up
    # is the fault this project keeps finding. The inner query settles one
    # verdict per relative first, worst flag winning, and the three then sum
    # to `kin` exactly.
    #
    # No number like "0.5" or "2x" is printed anywhere: the words carry it.
    # AND THE YEARS. "the connections thing is looking better but needs to be
    # way more interactive (+ we need **years** not just # entries)". Every
    # row of person_relationships carries the entry_id it was read from -- all
    # 255,540 of them -- so the years are not an inference: they are the dates
    # of the entries the connections were read out of. Without them a reader
    # cannot tell a circle made in 1220 from one made in 1470, which is the
    # same sentence's other half ("it's unlikely that a marriage is with the
    # dead guy").
    sql = ("SELECT p.slug, COALESCE(p.display_name, p.canonical_name) AS name,"
           " p.id AS person_id,"
           " COUNT(*) AS kin, p.entry_count,"
           " MIN(k.y0) AS y0, MAX(k.y1) AS y1,"
           " SUM(k.u) AS n_uncertain,"
           " SUM(CASE WHEN k.u = 0 AND k.i = 1 THEN 1 ELSE 0 END) AS n_inferred,"
           " SUM(CASE WHEN k.u = 0 AND k.i = 0 THEN 1 ELSE 0 END) AS n_exact"
           " FROM (SELECT pr.person_id AS pid, pr.related_person_id AS rid,"
           "         MAX(COALESCE(pr.uncertain,0)) AS u,"
           "         MAX(COALESCE(pr.inferred,0)) AS i,"
           "         MIN(e.year) AS y0, MAX(e.year) AS y1"
           "       FROM person_relationships pr"
           "       LEFT JOIN entries e ON e.id = pr.entry_id"
           "       WHERE pr.related_person_id IS NOT NULL"
           "         AND pr.related_person_id <> pr.person_id"
           "       GROUP BY pr.person_id, pr.related_person_id) k"
           " JOIN persons p ON p.id = k.pid"
           f" WHERE {named_person_sql(conn, 'p')}")
    args: list = []
    if q:
        sql += " AND LOWER(p.canonical_name) LIKE ?"
        args.append(f"%{q.lower()}%")
    sql += " GROUP BY k.pid ORDER BY kin DESC, p.entry_count DESC LIMIT ?"
    args.append(int(limit))
    if q:
        return _true_counts(conn, [dict(r) for r in conn.execute(sql, args)])
    try:
        key = (str(db_path), os.path.getmtime(db_path), limit)
    except OSError:
        key = None
    if key is None or key not in _BIGGEST:
        rows = _true_counts(conn, [dict(r) for r in conn.execute(sql, args)])
        if key is None:
            return rows
        _BIGGEST.clear()                   # only ever one live corpus
        _BIGGEST[key] = rows
    return _BIGGEST[key]


def page(conn, net, per, kind: str = "", window=None, width: float = 0) -> dict:
    """The template's whole context: the ring, the chips, the strip, the way out.

    ONE PASS FOR BOTH DRAWINGS. What comes back here is rendered twice: as the
    SVG the server sends, which is what a reader without JavaScript gets and
    what every link on the page is made of, and as the Cytoscape graph
    `circle.js` puts in its place, which is the same nodes at the same
    positions with the same words. They are one list, so the two cannot come to
    disagree about who is around somebody.
    """
    kind = kind if kind in KINDS else ""
    ring = ring_for(width)
    d = circle(conn, net, per["id"], kind, ring, window)
    name = per["display_name"] or per["canonical_name"]
    root = f"/person/{per['slug']}/connections"
    biggest = max([n["entries"] for n in d["nodes"]] or [1])
    for n in d["nodes"]:
        # Size says how much the pair rests on, on a square-root scale so a
        # record naming two people 87 times does not swallow one naming them
        # once. No key: bigger is more, and the number is written beside it.
        n["r"] = round(5 + 7 * math.sqrt(n["entries"] / biggest), 1)
        # Every label on a side starts at the same x, clear of the ring, and
        # its dot is then put back on the line from the centre to it, so the
        # centre, the dot and the name are one straight line a reader can
        # follow. Labels measured out from their own dot ran straight across
        # other people's: Eleanor le Despenser's name had somebody else's dot
        # printed inside it, because the ring places a dot and the spacing pass
        # then slides the label along.
        n["lx"] = round(ring.cx + n["lean"] * (ring.rx + _LABEL_GAP), 1)
        dx, dy = n["lx"] - n["lean"] * 8 - ring.cx, n["ly"] - 4 - ring.cy
        n["x"] = round(ring.cx + dx * _DOT_ALONG, 1)
        n["y"] = round(ring.cy + dy * _DOT_ALONG, 1)
        n["href"] = f"/person/{per['slug']}/entries?with={n['slug']}"
        # A CLICK MOVES THE MAP, which is the gesture the place network already
        # taught this site: click a place to centre the web on it, click the
        # centre again to open its page. So a name here leads to that person's
        # own circle, not to their profile; the profile is what the CENTRE
        # links to. It is also the owner's ask, working without JavaScript:
        # "i want that feature where i can extend the person by clicking and
        # eg. seeing Their family".
        n["map"] = f"/person/{n['slug']}/connections"
        n["span"] = years(n.get("y0"), n.get("y1"))
        # The hedge is written only where there is one. A stated relationship
        # read plainly says so by carrying no word at all; a measured one
        # always carries its word, because measured is all it ever is.
        n["note"] = ", ".join(
            [p for p in (n["word"] or n["certainty"],
                         n["certainty"] if n["word"] and
                         n["certainty"] != "exact" else "", n["span"]) if p]
            + [str(n["entries"])])
        n["reads"] = (f"{n['entries']} entr{'y' if n['entries'] == 1 else 'ies'}"
                      f" naming both {name} and {n['name']}"
                      + (f", {n['span']}" if n["span"] else ""))
    first = (name or "?").split()[0]
    box, box_w, box_h = _view_box(d["nodes"], ring)
    return {
        "view": box, "view_w": box_w, "view_h": box_h,
        "per": per, "shown_name": name, "kind": kind, "root": root,
        "window": window,
        # A chip leading to an empty ring is a dead end, and one chip beside
        # "Everyone" offers the same view under two names, so the row appears
        # only where there is genuinely something to choose between.
        "chips": [(k, w) for k, w in CHIPS if d["counts"][k]],
        "counts": d["counts"], "total": d["total"],
        "nodes": d["nodes"], "shown": d["shown"], "held": d["held"],
        "cx": ring.cx, "cy": ring.cy,
        "initials": first if len(first) <= 9 else
                    "".join(w[0] for w in name.split()[:3]).upper(),
        # THE LIVES THIS RECORD CAN HOLD, and the way into each. None where the
        # rolls neither bury this person nor cut the record, which is most of
        # them: a control that does nothing is worse than no control.
        "spans": spans(conn, per["id"], root, window),
        # The head line, in the same three parts the place network's carries:
        # who is in the middle, how much there is of them, and the way to their
        # own page.
        "focus": {"slug": per["slug"], "name": name,
                  "entries": entry_count(conn, per["id"]),
                  "href": f"/person/{per['slug']}"},
        # A pair the rolls read two ways. Second readings are nearly always an
        # extraction error, and the entry each was read from is the only thing
        # that lets anybody settle it, so each links to that entry.
        "conflicts": [{"name": n["name"], "word": a["word"], "src": a["src"],
                       "span": years(a.get("y0"), a.get("y1"))}
                      for n in d["nodes"] for a in n["also"] if a["src"]],
    }


def graph(ctx: dict) -> dict:
    """The same drawing as JSON, for `circle.js` to put on a canvas.

    Built off the context the template renders, never off a second query, so
    the interactive graph and the SVG behind it hold the same people, in the
    same places, with the same words. The shape follows
    `/api/place-network/<slug>`: a focus, its neighbours, and nothing else.
    """
    return {
        "focus": dict(ctx["focus"], initials=ctx["initials"],
                      cx=ctx["cx"], cy=ctx["cy"]),
        "neighbours": [{
            "slug": n["slug"], "name": n["name"], "kind": n["kind"],
            "group": n["group"], "note": n["note"], "reads": n["reads"],
            "n": n["entries"], "span": n["span"], "r": n["r"],
            "x": n["x"], "y": n["y"], "lean": n["lean"],
            "map": n["map"], "entries": n["href"],
        } for n in ctx["nodes"]],
        "counts": ctx["counts"], "total": ctx["total"],
        "shown": ctx["shown"], "held": ctx["held"], "kind": ctx["kind"],
        # The apparatus travels with the drawing. Centring on somebody else
        # changes whose bands the strip is showing, whose second readings are
        # listed and how many are left over, and a page that redrew the ring
        # and left the strip belonging to the last person would be stating
        # somebody else's life under this one's name.
        "spans": ctx["spans"], "conflicts": ctx["conflicts"],
    }


# One graph per (corpus, person, kind, years, width). Every gesture on the page
# is a fetch -- centre on somebody, take a band, change the kind -- and moving
# back and forth between two people asks for the same two answers over and
# over. Hugh le Despenser's costs 580ms, nearly all of it `web.network`
# counting the entries his 397 associates share with him, so the second visit
# to a graph is the one that decides whether the page feels alive.
#
# Keyed on the corpus file's own mtime, exactly as `biggest` is: the answers
# change when the corpus is replaced, which is how this site deploys.
_GRAPHS: dict[tuple, dict] = {}
_GRAPH_LIMIT = 240


def graph_for(conn, net, per, db_path, kind: str = "", window=None,
              width: float = 0) -> dict:
    """`graph()` for one request, remembered."""
    try:
        key = (str(db_path), os.path.getmtime(db_path), per["slug"], kind,
               window, round(width or 0))
    except OSError:
        key = None
    if key is not None and key in _GRAPHS:
        return _GRAPHS[key]
    out = graph(page(conn, net, per, kind, window, width))
    if key is not None:
        if len(_GRAPHS) >= _GRAPH_LIMIT:
            _GRAPHS.clear()
        _GRAPHS[key] = out
    return out
