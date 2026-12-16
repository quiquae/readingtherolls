"""The one way the AALT reader asks AALT for anything: one request at a time,
spaced, cached on disk, and logged.

AALT is one university server with no HTTPS and no API, and a roll is 3 to 10
index pages, 10 to 30 card files and 400 to 1,000 thumbnails. Every caller
goes through `Fetcher`, so the spacing and the "never twice" promise hold for
all of them: a cached URL is answered from disk, a failure is not cached (so a
404 is retried another day, never served as an empty page), and each network
fetch is reported to `log` so a test can show nothing was fetched twice.
"""
from __future__ import annotations

import hashlib
import os
import threading
import time
from pathlib import Path
from typing import Callable

from etl.net import curl_response, curl_to_file, user_agent

UA = user_agent("aalt-reader")


class Fetcher:
    def __init__(self, cache_dir: Path, log: Callable[[str, int, int], None] | None = None,
                 gap_html: float = 1.0, gap_small: float = 0.25, timeout: int = 45):
        self.cache_dir = Path(cache_dir)
        self.log = log
        self.gap_html = gap_html
        self.gap_small = gap_small
        self.timeout = timeout
        self._lock = threading.Lock()
        self._last = 0.0

    def _path(self, url: str, kind: str) -> Path:
        h = hashlib.sha1(url.encode()).hexdigest()
        return self.cache_dir / kind / h[:2] / h

    def _pace(self, gap: float) -> None:
        wait = gap - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)

    def _note(self, url: str, status: int, nbytes: int) -> None:
        if self.log:
            self.log(url, status, nbytes)

    def cached(self, url: str, kind: str = "pages") -> Path | None:
        p = self._path(url, kind)
        return p if p.exists() else None

    def text(self, url: str) -> str | None:
        """An HTML page, or None if AALT did not answer 200 with a body."""
        p = self._path(url, "pages")
        if p.exists():
            return p.read_text(encoding="utf-8", errors="replace")
        with self._lock:
            if p.exists():
                return p.read_text(encoding="utf-8", errors="replace")
            self._pace(self.gap_html)
            r = curl_response(url, timeout=self.timeout, retries=1, ua=UA)
            self._last = time.monotonic()
            self._note(url, r.status, len(r.body or ""))
            if r.status != 200 or not r.body:
                return None
            _write(p, r.body.encode("utf-8"))
            return r.body

    def bytes(self, url: str, small: bool = False) -> bytes | None:
        """A file: `small` for thumbnails and cards (kept forever), else a
        full image (kept in `images/`, which the owner of the cache prunes)."""
        kind = "pages" if small else "images"
        p = self._path(url, kind)
        if p.exists():
            return p.read_bytes()
        with self._lock:
            if p.exists():
                return p.read_bytes()
            self._pace(self.gap_small if small else self.gap_html)
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".part")
            ok = curl_to_file(url, str(tmp), timeout=self.timeout * 2, retries=1,
                              min_bytes=200, ua=UA)
            self._last = time.monotonic()
            size = tmp.stat().st_size if ok and tmp.exists() else 0
            self._note(url, 200 if ok else 0, size)
            if not ok:
                tmp.unlink(missing_ok=True)
                return None
            os.replace(tmp, p)
            return p.read_bytes()


def _write(p: Path, data: bytes) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".part")
    tmp.write_bytes(data)
    os.replace(tmp, p)


def prune(root: Path, max_bytes: int) -> int:
    """Delete the least recently used files under `root` until it fits.
    Returns the bytes freed."""
    files = [(f.stat().st_atime, f.stat().st_size, f) for f in Path(root).rglob("*")
             if f.is_file()]
    total = sum(s for _, s, _ in files)
    freed = 0
    for _, size, f in sorted(files):
        if total - freed <= max_bytes:
            break
        f.unlink(missing_ok=True)
        freed += size
    return freed
