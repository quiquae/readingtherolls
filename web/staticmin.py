"""Comments belong in the source, not in every reader's download.

WHY. web/static/css/site.css is commented the way this project comments
everything -- what a rule is for, what it replaced, what was measured -- and
that is worth keeping. Measured 2026-09-22 it is also 160,449 bytes of which
68,966 are comments: 43% of the file, and because prose compresses worse than
CSS, 65% of what a reader actually downloads.

    with comments      44,704 gzipped bytes
    without            15,693
    every page view    29,011 bytes of commentary

That is paid on every page of a site whose measured problem is what a crawl
costs: 982,009 URLs discovered, 6,711 indexed, and a seven-day edge TTL
written specifically to stop each of those fetches reaching a laptop.

WHAT THIS IS NOT. It is not a build step and it does not produce an artefact.
The file on disk is the source and stays the source; this is the asset layer
deciding what to put on the wire, which is its job. The stylesheet was
deliberately un-built on 13 September 2026 -- three sources in a gitignored
scratchpad meant the dead-code scan silently found nothing on every machine
but one -- and nothing here brings that back.

CSS ONLY. Stripping comments from JavaScript with a regular expression is a
way to corrupt a regex literal or a template string; the CSS case is checked
first (site.css holds no comment delimiter inside any string or url(), and no
/*! license comment) and is safe.

KEYED ON mtime AND SIZE, because this server edits its own CSS live and a
cache that needed a restart would take that away.
"""
from __future__ import annotations

import re
from pathlib import Path

_CACHE: dict = {}
_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_BLANK_RUN = re.compile(r"\n{3,}")
_TRAILING = re.compile(r"[ \t]+$", re.M)


def strip_css_comments(text: str) -> str:
    """Every /* ... */ gone, and the holes they leave closed up."""
    out = _COMMENT.sub("", text)
    out = _TRAILING.sub("", out)
    out = _BLANK_RUN.sub("\n\n", out)
    return out.strip() + "\n"


def served(path: Path) -> bytes:
    """The bytes a reader is sent for this file.

    The one place that answers that question, so the cache-busting hash in
    asset() and the body the static route returns cannot disagree -- which
    would pin a stale copy under a version that says it is fresh."""
    try:
        st = path.stat()
    except OSError:
        return b""
    key = (str(path), st.st_mtime_ns, st.st_size)
    hit = _CACHE.get(str(path))
    if hit and hit[0] == key:
        return hit[1]
    raw = path.read_bytes()
    if path.suffix == ".css":
        try:
            raw = strip_css_comments(raw.decode("utf-8")).encode("utf-8")
        except UnicodeDecodeError:
            pass
    _CACHE[str(path)] = (key, raw)
    return raw
