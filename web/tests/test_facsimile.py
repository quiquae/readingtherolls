"""The OCR facsimile image helper: it downscales the scanned leaf for the web,
serves it same-origin (so the strict img-src 'self' CSP is unaffected), caches
the result, and refuses anything but a clean Internet-Archive id (no SSRF)."""
from __future__ import annotations

import io

from PIL import Image

from web.facsimile import _FACS_MAX_W, _facsimile_bytes, _ia_identifier


def test_ia_identifier_parses_and_bounds():
    assert _ia_identifier(
        "https://archive.org/details/calendarpatentr16offigoog"
    ) == "calendarpatentr16offigoog"
    assert _ia_identifier("https://archive.org/details/foo_bar-1/") == "foo_bar-1"
    assert _ia_identifier(None) is None
    assert _ia_identifier("") is None


def _write_leaf(data_dir, ident, leaf, size):
    src = data_dir / "aalt" / "tess_cache"
    src.mkdir(parents=True, exist_ok=True)
    Image.new("L", size, color=210).save(src / f"{ident}_leaf{leaf}.jpg", "JPEG")


def test_facsimile_downscales_and_caches(tmp_path):
    ident, leaf = "calendarpatentr16offigoog", 14
    _write_leaf(tmp_path, ident, leaf, (3000, 4000))     # wider than the web cap
    data = _facsimile_bytes(tmp_path, ident, leaf)
    assert data and data[:2] == b"\xff\xd8"              # a JPEG
    assert Image.open(io.BytesIO(data)).width == _FACS_MAX_W
    cached = tmp_path / "facsimile_cache" / f"{ident}_leaf{leaf}_w{_FACS_MAX_W}.jpg"
    assert cached.exists() and cached.stat().st_size == len(data)
    # second call is served from the resized cache, not re-generated
    assert _facsimile_bytes(tmp_path, ident, leaf) == data


def test_facsimile_rejects_bad_identifier_and_leaf(tmp_path):
    # a slash / traversal in the id fails the regex -> None before any outbound
    # request (guards SSRF); an out-of-range leaf is likewise refused up front.
    assert _facsimile_bytes(tmp_path, "bad/../id", 1) is None
    assert _facsimile_bytes(tmp_path, "ok", -1) is None
