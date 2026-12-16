"""Membranes from frames: where each membrane face starts, and how that is known.

Between two of AALT's markers ten membranes apart the frames are divided
evenly. That is right on CP40/647's fronts (two frames a membrane, head and
foot) and wrong by a frame or two on KB27/477's dorses, where m. 50d-59d take
16 frames: divided evenly, the Chaumpaigne quitclaim's frame IMG_0299 comes out
as m. 59d, although the Chaucer Review cites m. 58d. So every membrane says how
it is known, at one of three levels the screen always shows: exact (a card, a
square, a folder name, the owner's confirmation), proposed (a reading not yet
confirmed), estimated (divided or extended). Only a Rex card restarts the
numbering at m. 1 (KB27/477's Rex run has its own "20"); any other section card
("Fines", "Atts.", "RCP") marks a band and numbers nothing inside it.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field

EXACT = frozenset({"card+square", "card", "square", "folder-range", "confirmed"})
PROPOSED = frozenset({"proposed"})
# Which witness wins when two disagree.
_RANK = {"confirmed": 6, "proposed": 5, "folder-range": 4, "card+square": 4,
         "card": 3, "square": 2, "square-after-gap": 1}
GAP = 1.7          # a gap this many times the usual marker spacing hides a marker
RESTARTS = frozenset({"Rex"})


def certainty(how: str) -> str:
    if how in EXACT:
        return "exact"
    if how in PROPOSED:
        return "proposed"
    return "estimated"


@dataclass(frozen=True)
class Anchor:
    section: str | None
    membrane: int
    frame: str
    how: str                     # "confirmed" (the owner) or "proposed"
    status: str = "proposed"


@dataclass
class Run:
    section: str | None
    numbered: bool
    frames: list[str] = field(default_factory=list)
    starts: dict[int, tuple[int, str]] = field(default_factory=dict)   # m -> (index, how)

    def face(self, m: int) -> list[str]:
        if m not in self.starts:
            return []
        i = self.starts[m][0]
        later = [s for s, _ in self.starts.values() if s > i]
        return self.frames[i:min(later) if later else len(self.frames)]


@dataclass
class FaceMap:
    side: str
    runs: list[Run]
    flags: list[str]

    def run(self, section: str | None) -> Run | None:
        return next((r for r in self.runs if r.section == section and r.numbered), None)

    def to_dict(self) -> dict:
        out = []
        for r in self.runs:
            ms = [{"n": m, "start": r.frames[i], "frames": r.face(m), "how": how,
                   "certainty": certainty(how)}
                  for m, (i, how) in sorted(r.starts.items())]
            out.append({"section": r.section, "numbered": r.numbered,
                        "frames": r.frames, "membranes": ms})
        return {"side": self.side, "runs": out, "flags": self.flags}


@dataclass(frozen=True)
class Location:
    section: str | None
    membrane: int
    frames: tuple[str, ...]
    how: str

    @property
    def certainty(self) -> str:
        return certainty(self.how)


def _runs(side, cards, squares, flags):
    """Split a side into runs at section cards; collect each run's marks as
    [index, kind, number, square colour]."""
    runs = [Run(None, side.key != "x")]
    marks: list[list] = [[]]
    if side.key == "x":
        flags.append("fronts and dorses are mixed in one folder on AALT")
    pending = None
    for fr in side.frames:
        if fr.kind == "card":
            lab = cards.get(fr.name)
            if lab is None:
                flags.append(f"unread card {fr.name}")
                pending = None
            elif lab.section:
                runs.append(Run(lab.section, lab.section in RESTARTS and side.key != "x"))
                marks.append([])
                pending = None
            else:
                pending = lab
            continue
        run, mk = runs[-1], marks[-1]
        idx = len(run.frames)
        run.frames.append(fr.name)
        sq = squares.get(fr.name)
        if pending is not None:
            mk.append([idx, "card", pending.number, sq])
            pending = None
        elif sq:
            last = mk[-1] if mk else None
            if last and last[1] == "card" and last[3] is None and last[0] == idx - 1:
                last[0], last[3] = idx, sq        # the square one frame on is the card's
            else:
                mk.append([idx, "square", None, sq])
    return runs, marks


def _machine_anchors(run, mk, flags):
    """(membrane, index, how) from cards and squares, counting tens."""
    out, last_n, prev, after_gap = [], 0, None, False
    gaps = [b[0] - a[0] for a, b in zip(mk, mk[1:])]
    usual = statistics.median(gaps) if gaps else None
    for idx, kind, number, sq in mk:
        if kind == "card":
            if number <= last_n:
                flags.append(f"card {number} at {run.frames[idx]} comes after m. {last_n}")
                continue
            n, how, after_gap = number, ("card+square" if sq else "card"), False
        else:
            n = (last_n // 10 + 1) * 10
            if usual and prev is not None and idx - prev > GAP * usual:
                missing = round((idx - prev) / usual) - 1
                if missing > 0:
                    n += 10 * missing
                    after_gap = True
                    flags.append(f"marker gap before {run.frames[idx]}: "
                                 f"assumed {missing} missing")
            if sq == "red" and n % 50:
                flags.append(f"red square at {run.frames[idx]} falls on m. {n}")
            how = "square-after-gap" if after_gap else "square"
        out.append((n, idx, how))
        last_n, prev = n, idx
    return out


def _accept(cands, run, flags):
    """Keep the strongest anchors that agree with each other in order."""
    kept: list[tuple[int, int, str]] = []
    for n, i, how in sorted(cands, key=lambda c: -_RANK.get(c[2], 0)):
        if any(k[0] == n and k[1] == i for k in kept):
            continue
        clash = next((k for k in kept if k[0] == n or k[1] == i
                      or (k[0] < n) != (k[1] < i)), None)
        if clash:
            flags.append(f"{how} m. {n} at {run.frames[i]} disagrees with "
                         f"{clash[2]} m. {clash[0]} at {run.frames[clash[1]]}")
            continue
        kept.append((n, i, how))
    return sorted(kept)


def _fill(run, pts, flags):
    if not run.frames:
        return
    if not pts or (pts[0][0] > 1 and pts[0][1] > 0):
        pts = [(1, 0, "run-start")] + pts
    for (ma, ia, ha), (mb, ib, _) in zip(pts, pts[1:]):
        run.starts[ma] = (ia, ha)
        n, f = mb - ma, ib - ia
        if f < n:
            flags.append(f"m. {ma}-{mb}: {f} frames for {n} membranes")
        for k in range(1, n):
            idx = min(ia + int(k * f / n + 0.5), ib - 1)
            run.starts[ma + k] = (idx, "even-split" if f % n == 0 and f >= n else "estimate")
    # The usual frames per membrane, leaving out the stretch before the first
    # marker, which holds the roll's cover and label shots.
    ratios = [(ib - ia) / (mb - ma) for (ma, ia, ha), (mb, ib, _) in zip(pts, pts[1:])
              if mb > ma and ib > ia and ha != "run-start"]
    usual = statistics.median(ratios) if ratios else 2.0
    ml, il, hl = pts[-1]
    run.starts[ml] = (il, hl)
    k = 1
    while True:
        idx = il + int(k * usual + 0.5)
        if idx >= len(run.frames):
            break
        run.starts[ml + k] = (idx, "estimate")
        k += 1


def build_face_map(side, cards: dict, squares: dict, anchors: list[Anchor]) -> FaceMap:
    """The membranes of one side. `cards` maps card frames to a CardLabel (None
    for a card not yet read); `squares` maps photo frames to "blue", "red" or
    None; `anchors` are the owner's confirmations and recorded readings."""
    flags: list[str] = []
    runs, marks = _runs(side, cards, squares, flags)
    for r, mk in zip(runs, marks):
        if not r.numbered:
            continue
        where = {name: i for i, name in enumerate(r.frames)}
        cands = _machine_anchors(r, mk, flags)
        if r.section is None:
            cands += [(m, where[f], "folder-range") for f, m in side.ranges if f in where]
        for a in anchors:
            if a.section == r.section and a.frame in where and a.status != "rejected":
                cands.append((a.membrane, where[a.frame], a.how))
        _fill(r, _accept(cands, r, flags), flags)
    return FaceMap(side.key, runs, flags)


def locate(fm: FaceMap, section: str | None, membrane: int) -> Location | None:
    r = fm.run(section)
    if r is None or membrane not in r.starts:
        return None
    return Location(section, membrane, tuple(r.face(membrane)), r.starts[membrane][1])


def membrane_of(fm: FaceMap, frame: str) -> tuple[str | None, int | None, str] | None:
    """(section, membrane, how) of the membrane a frame belongs to; membrane is
    None inside an unnumbered band."""
    for r in fm.runs:
        if frame in r.frames:
            if not r.numbered or not r.starts:
                return r.section, None, "band"
            i = r.frames.index(frame)
            m = max((m for m, (s, _) in r.starts.items() if s <= i), default=None)
            return r.section, m, (r.starts[m][1] if m is not None else "band")
    return None


def last_membrane(fm: FaceMap, section: str | None) -> int | None:
    r = fm.run(section)
    return max(r.starts) if r and r.starts else None
