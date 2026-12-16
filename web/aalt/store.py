"""The reader's own memory: what was read off AALT, and what the owner decided.

One SQLite file beside the corpus and never the corpus
(`settings.db_path.parent / "aalt_reader.db"`). `scripts/deploy.sh` skips
`data/` and deletes nothing, so the owner's confirmations and pins survive
every deploy, as the reports database's rows do; `export_csv` gives them back
as a file. A walk that could not read every page is never stored, so a roll
half-read during an AALT outage is walked again rather than served short.
"""
from __future__ import annotations

import csv
import io
import queue
import sqlite3
import threading
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from etl.db import connect

from .concord import Anchor
from .markers import CardLabel, card_colour, card_fingerprint, read_card, square_colour, square_counts
from .rollindex import RollIndex, Side, walk_roll

SHIPPED_ANCHORS = Path(__file__).with_name("anchors.csv")

SCHEMA = """
CREATE TABLE IF NOT EXISTS roll_index (
    series TEXT, piece TEXT, url TEXT, walked_at TEXT, json TEXT,
    PRIMARY KEY (series, piece));
CREATE TABLE IF NOT EXISTS card_frame (
    series TEXT, piece TEXT, frame TEXT, nbytes INT, sha1 TEXT, label TEXT, colour TEXT,
    PRIMARY KEY (series, piece, frame));
CREATE TABLE IF NOT EXISTS square (
    series TEXT, piece TEXT, frame TEXT, blue INT, red INT,
    PRIMARY KEY (series, piece, frame));
CREATE TABLE IF NOT EXISTS anchor (
    id INTEGER PRIMARY KEY, series TEXT, piece TEXT, side TEXT, section TEXT,
    membrane INT, frame TEXT, how TEXT, decided_by TEXT, status TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS pin (
    id INTEGER PRIMARY KEY, series TEXT, piece TEXT, side TEXT, frame TEXT,
    citation TEXT, note TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS fetch_log (url TEXT, status INT, nbytes INT, at TEXT);
"""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        return connect(str(self.path), timeout_ms=5000)

    # -- what was read off AALT -------------------------------------------
    def save_index(self, idx: RollIndex) -> bool:
        if not idx.complete:
            return False
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO roll_index VALUES (?,?,?,?,?)",
                      (idx.series, idx.piece, idx.url, _now(), idx.to_json()))
        return True

    def load_index(self, series: str, piece: str) -> RollIndex | None:
        with self._conn() as c:
            r = c.execute("SELECT json FROM roll_index WHERE series=? AND piece=?",
                          (series, piece)).fetchone()
        return RollIndex.from_json(r["json"]) if r else None

    def set_card(self, series, piece, frame, nbytes, sha1, label: CardLabel | None,
                 colour: str | None = None) -> None:
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO card_frame VALUES (?,?,?,?,?,?,?)",
                      (series, piece, frame, nbytes, sha1, label.label if label else None,
                       label.colour if label else colour))

    def cards(self, series: str, piece: str) -> dict[str, CardLabel | None]:
        with self._conn() as c:
            rows = c.execute("SELECT frame, label, colour FROM card_frame"
                             " WHERE series=? AND piece=?", (series, piece)).fetchall()
        return {r["frame"]: (CardLabel.of(r["label"], r["colour"] or "") if r["label"] else None)
                for r in rows}

    def set_square(self, series, piece, frame, blue: int, red: int) -> None:
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO square VALUES (?,?,?,?,?)",
                      (series, piece, frame, blue, red))

    def squares(self, series: str, piece: str) -> dict[str, str | None]:
        with self._conn() as c:
            rows = c.execute("SELECT frame, blue, red FROM square WHERE series=? AND piece=?",
                             (series, piece)).fetchall()
        return {r["frame"]: square_colour(r["blue"], r["red"]) for r in rows}

    # -- what the owner decided -------------------------------------------
    def anchors(self, series: str, piece: str, side: str) -> list[Anchor]:
        """Shipped readings, then the owner's rows; a later row for the same
        membrane replaces an earlier one, so her rejection or confirmation wins."""
        found: dict[tuple, Anchor] = {}
        with open(SHIPPED_ANCHORS, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if (r["series"], r["piece"], r["side"]) == (series, piece, side):
                    a = Anchor(r["section"] or None, int(r["membrane"]), r["frame"],
                               r["how"], r["status"])
                    found[(a.section, a.membrane, a.frame)] = a
        with self._conn() as c:
            rows = c.execute("SELECT * FROM anchor WHERE series=? AND piece=? AND side=?"
                             " ORDER BY id", (series, piece, side)).fetchall()
        for r in rows:
            a = Anchor(r["section"] or None, r["membrane"], r["frame"], r["how"], r["status"])
            if a.status == "rejected":
                found[(a.section, a.membrane, a.frame)] = a
            else:
                for k in [k for k in found if k[:2] == (a.section, a.membrane)]:
                    del found[k]
                found[(a.section, a.membrane, a.frame)] = a
        return list(found.values())

    def confirm(self, series, piece, side, section, membrane: int, frame: str,
                by: str, status: str = "confirmed") -> None:
        how = "confirmed" if status == "confirmed" else "proposed"
        with self._conn() as c:
            c.execute("INSERT INTO anchor (series, piece, side, section, membrane, frame,"
                      " how, decided_by, status, at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (series, piece, side, section or "", membrane, frame, how, by,
                       status, _now()))

    def add_pin(self, series, piece, side, frame, citation, note="") -> None:
        with self._conn() as c:
            c.execute("INSERT INTO pin (series, piece, side, frame, citation, note, at)"
                      " VALUES (?,?,?,?,?,?,?)",
                      (series, piece, side, frame, citation, note[:500], _now()))

    def pins(self) -> list[dict]:
        with self._conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM pin ORDER BY id DESC LIMIT 200")]

    def export_csv(self) -> str:
        out = io.StringIO()
        w = csv.writer(out, lineterminator="\n")
        with self._conn() as c:
            w.writerow(["kind", "series", "piece", "side", "section", "membrane", "frame",
                        "how", "decided_by", "status", "note", "at"])
            for r in c.execute("SELECT * FROM anchor ORDER BY id"):
                w.writerow(["anchor", r["series"], r["piece"], r["side"], r["section"],
                            r["membrane"], r["frame"], r["how"], r["decided_by"],
                            r["status"], "", r["at"]])
            for r in c.execute("SELECT * FROM pin ORDER BY id"):
                w.writerow(["pin", r["series"], r["piece"], r["side"], "", "", r["frame"],
                            "", "", "", r["citation"] + (" | " + r["note"] if r["note"] else ""),
                            r["at"]])
        return out.getvalue()

    # -- the fetch record -------------------------------------------------
    def log_fetch(self, url: str, status: int, nbytes: int) -> None:
        with self._conn() as c:
            c.execute("INSERT INTO fetch_log VALUES (?,?,?,?)", (url, status, nbytes, _now()))

    def fetched_twice(self) -> list[str]:
        with self._conn() as c:
            return [r[0] for r in c.execute(
                "SELECT url FROM fetch_log WHERE status = 200 GROUP BY url HAVING COUNT(*) > 1")]


def ensure_roll(store: Store, fetcher, series: str, piece: str, url: str) -> RollIndex | None:
    """The roll's index, walking AALT and reading its cards the first time.
    None when AALT could not be read in full."""
    idx = store.load_index(series, piece)
    if idx:
        return idx
    idx = walk_roll(fetcher, series, piece, url)
    if not idx.complete:
        return None
    sides = []
    for side in idx.sides:
        frames = []
        for fr in side.frames:
            if fr.kind == "card":
                data = fetcher.bytes(fr.folder + fr.thumb, small=True)
                label = read_card(data) if data else None
                colour = card_colour(data) if data and label is None else None
                if data and label is None and colour is None:
                    fr = replace(fr, kind="photo")      # a named frame that is a photograph
                else:
                    n, h = card_fingerprint(data) if data else (0, "")
                    store.set_card(series, piece, fr.name, n, h, label, colour)
            frames.append(fr)
        sides.append(Side(side.key, frames, side.ranges))
    idx = RollIndex(series, piece, url, sides, True)
    store.save_index(idx)
    return idx


class SquareWorker:
    """Reads the squares of a roll's photographs from their thumbnails in the
    background, one roll at a time, so a citation opens before they are done."""

    def __init__(self, store: Store, fetcher):
        self.store, self.fetcher = store, fetcher
        self._q: queue.Queue = queue.Queue()
        self._busy: set[tuple[str, str]] = set()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def enqueue(self, series: str, piece: str) -> None:
        with self._lock:
            if (series, piece) in self._busy:
                return
            self._busy.add((series, piece))
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, daemon=True,
                                                name="aalt-squares")
                self._thread.start()
        self._q.put((series, piece))

    def _run(self) -> None:
        while True:
            series, piece = self._q.get()
            try:
                self._measure(series, piece)
            except Exception:          # one bad roll must not stop the others
                pass
            finally:
                with self._lock:
                    self._busy.discard((series, piece))
                self._q.task_done()

    def _measure(self, series: str, piece: str) -> None:
        idx = self.store.load_index(series, piece)
        if not idx:
            return
        done = self.store.squares(series, piece)
        for side in idx.sides:
            for fr in side.frames:
                if fr.kind != "photo" or fr.name in done:
                    continue
                data = self.fetcher.bytes(fr.folder + fr.thumb, small=True)
                if data:
                    self.store.set_square(series, piece, fr.name, *square_counts(data))

    def busy(self, series: str, piece: str) -> bool:
        with self._lock:
            return (series, piece) in self._busy

    def progress(self, series: str, piece: str) -> tuple[int, int]:
        idx = self.store.load_index(series, piece)
        total = sum(1 for s in (idx.sides if idx else []) for f in s.frames if f.kind == "photo")
        return len(self.store.squares(series, piece)), total

    def join(self) -> None:
        self._q.join()
