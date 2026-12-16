"""The facsimile proxy: the scanned page behind an OCR'd entry, and a same-origin
IIIF Image API in front of the Internet Archive's, both served from this origin
so the strict CSP holds and no reader is announced to a third party. Pure
functions over the data dir's caches; the HTTP layer is web/routes/facsimile.py.
Moved out of web/app.py unchanged.
"""
from __future__ import annotations

import collections
import functools
import hashlib
import io
import os
import subprocess
import threading
import time
from pathlib import Path

from etl import iiif, net
from etl.urls import ia_download, ia_metadata

# --- Facsimile (scanned page image) for OCR'd entries -----------------------
# The OCR pipeline already downloads each page image into the tess cache, so we
# can serve a web-sized copy SAME-ORIGIN (keeping the strict img-src 'self' CSP)
# and fall back to fetching the Internet Archive's image in production. Both the
# source cache and the resized-output cache live under the DB's data dir, so this
# works whether the app runs from a worktree or a deployed tree.
# The id bound and the source_url parser are shared with the deep-zoom proxy and
# with the ETL, so "which item is this" is answered in one place (etl/iiif.py).
_IA_ID_RE = iiif.IA_ID_RE
_FACS_MAX_W = 1000
_ia_identifier = iiif.ia_identifier


def _facsimile_bytes(data_dir: Path, identifier: str, leaf: int) -> bytes | None:
    """A web-sized JPEG of one scanned leaf, disk-cached. Source bytes come from
    the page image the OCR pipeline already fetched, else from the Internet
    Archive; either way they are downscaled to _FACS_MAX_W for the web. identifier
    / leaf come from our own DB (never raw user input) and the id is regex-bounded,
    so the outbound URL is a fixed archive.org template: no SSRF surface."""
    if not _IA_ID_RE.match(identifier or "") or not (0 <= leaf <= 100000):
        return None
    facs_cache = data_dir / "facsimile_cache"
    out = facs_cache / f"{identifier}_leaf{leaf}_w{_FACS_MAX_W}.jpg"
    if out.exists() and out.stat().st_size > 500:
        return out.read_bytes()

    raw = None
    local = data_dir / "aalt" / "tess_cache" / f"{identifier}_leaf{leaf}.jpg"
    if local.exists() and local.stat().st_size > 500:
        raw = local.read_bytes()
    else:
        url = ia_download(identifier, f"page/leaf{leaf}_w{_FACS_MAX_W}.jpg")
        try:
            p = subprocess.run(
                ["curl", "-sL", "--max-time", "30", "--max-filesize", "8000000",
                 "-A", "PatentRolls-facsimile/1.0", url], capture_output=True)
            if p.returncode == 0 and len(p.stdout) > 500 and p.stdout[:2] == b"\xff\xd8":
                raw = p.stdout
        except Exception:
            raw = None
    if not raw:
        return None

    data = raw                                        # downscale for the web
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(raw))
        if im.width > _FACS_MAX_W:
            im = im.resize((_FACS_MAX_W, round(im.height * _FACS_MAX_W / im.width)))
            buf = io.BytesIO()
            im.convert("RGB").save(buf, "JPEG", quality=82)
            data = buf.getvalue()
    except Exception:
        data = raw
    try:
        facs_cache.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
    except OSError:
        pass
    return data


# --- Deep zoom: a same-origin IIIF Image API, cut from the leaf's own image ----
# The w1000 JPEG above is what a reader gets with no JavaScript, and it is enough
# to check most words. Reading a doubtful one needs the full scan, and the master
# is 2400 pixels wide at the median volume and 5550 at the widest, too much to
# send whole. That is what IIIF tiles are for.
#
# Every tile is CUT BY THIS SERVER from the leaf's own image and served from
# this origin. Two reasons, both load-bearing: the site's CSP is "default-src
# 'self'" and a viewer pointed at iiif.archive.org simply would not render; and
# a reader looking up a charter should not thereby be announced to a third
# party. The image is the OCR's local copy where this machine has one, else the
# leaf's jp2 taken once from the item's zip at the Archive and kept as a JPEG.
#
# THE ARCHIVE'S IMAGE SERVICE IS ASKED FOR NO TILE. It used to be, at the
# `<identifier>$<leaf>` address etl.iiif built, and on 21 November 2026 that
# address answered every image 404 while its info.json still answered 200, so
# the live site answered 404 for every tile of every leaf it holds no copy of.
# The id that info.json names answered 504 after 60 seconds for leaf 12 of
# cu31924091767933, three times running on 23 November; the same leaf's jp2
# from the zip came back in 2.0 seconds (etl/iiif.py says more).
_IIIF_TILE_BUDGET_BYTES = int(os.environ.get("IIIF_TILE_CACHE_BYTES")
                              or 4 * 1024 ** 3)
_iiif_cache_bytes: dict[str, float] = {}
# Measuring the cache walks every file in it, so a full cache is measured again
# at most once in this many seconds, not on every refusal.
_REMEASURE_SECONDS = 600


class ScanUnavailable(Exception):
    """The leaf is ours and the request is sound, but neither this machine nor
    the Archive has sent its image yet. Not a 404: the page exists, and asking
    again in a minute usually finds it."""


def _iiif_cache_dir(data_dir: Path) -> Path:
    return data_dir / "iiif_cache"


def _iiif_room_to_cache(root: Path, add: int) -> bool:
    """Whether another `add` bytes may be kept. Tiles and leaves multiply far
    faster than pages do, so unlike facsimile_cache this one is capped. Over the
    cap the proxy keeps working and simply stops writing: a slow reader, never a
    broken one, and never a disk filled up overnight."""
    now = time.monotonic()
    if "n" not in _iiif_cache_bytes or (
            _iiif_cache_bytes.get("full")
            and now - _iiif_cache_bytes.get("t", 0) > _REMEASURE_SECONDS):
        total = 0
        try:
            for p in root.rglob("*"):
                try:
                    total += p.stat().st_size
                except OSError:
                    pass
        except OSError:
            pass
        _iiif_cache_bytes.update(n=total, t=now, full=0)
    if _iiif_cache_bytes["n"] + add > _IIIF_TILE_BUDGET_BYTES:
        _iiif_cache_bytes["full"] = 1       # measured again after a while
        return False
    _iiif_cache_bytes["n"] += add
    return True


def _kept_leaf(data_dir: Path, identifier: str, leaf: int) -> Path:
    """Where a leaf taken from the Archive's zip is kept, as a JPEG."""
    return (_iiif_cache_dir(data_dir) / "leaves"
            / f"{identifier}_leaf{int(leaf)}.jpg")


def _iiif_master(data_dir: Path, identifier: str, leaf: int) -> Path | None:
    """The full-resolution page image on this machine: the OCR pipeline's copy
    if it still has it, else one taken from the Archive's zip and kept. Every
    page behind an entry has the first here, so on this host the deep zoom
    needs the Archive for nothing at all; a deploy without the OCR working set
    takes each leaf from the Archive once (_leaf_from_the_archive)."""
    for p in (data_dir / "aalt" / "tess_cache" / f"{identifier}_leaf{int(leaf)}.jpg",
              _kept_leaf(data_dir, identifier, leaf)):
        try:
            st = p.stat()
            if st.st_size > 500 and _whole(str(p), st.st_mtime_ns, st.st_size):
                return p
        except OSError:
            pass
    return None


@functools.lru_cache(maxsize=4096)
def _whole(path: str, mtime_ns: int, size: int) -> bool:
    """Whether an image decodes to its end, asked once per file and version.
    Some of the OCR's local copies were cut short in the download: 99 of 30,000
    sampled read a sound header and stop part way
    (`calendarofcloser14grea_leaf517.jpg`), and one reads no header at all
    (`calendarofentrie0000unse_leaf753.jpg`). A copy that does not decode must
    not stand in front of the Archive's."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            im.load()
        return True
    except Exception:
        return False


def _member(data_dir: Path, identifier: str, leaf: int) -> str | None:
    """The leaf's jp2 inside its item's zip. The item's file list names its one
    jp2 zip, and leaf N is its member numbered N; where the list names none or
    several, the leaf's info.json says it in its `id`. The list comes first
    because it is one request per item, and an info.json is one per leaf and
    is slow exactly where it is needed: for 2 of 6 leaves drawn at random on 23
    November it did not answer in 20 seconds, and for the 4 it answered it
    named the member the list gives. Both are kept on disk: neither changes."""
    cache = _iiif_cache_dir(data_dir) / "info"
    ua = net.user_agent("facsimile")
    files = net.curl_json(ia_metadata(identifier) + "/files",
                          cache_path=str(cache / f"files_{identifier}.json"),
                          timeout=15, ua=ua)
    stem = iiif.stem_of_files(files.get("result"))
    if stem:
        return iiif.jp2_member(stem, leaf)
    up = net.curl_json(iiif.ia_iiif_info_url(identifier, int(leaf)),
                       cache_path=str(cache / f"{identifier}_leaf{int(leaf)}.json"),
                       timeout=15, ua=ua)
    return iiif.member_of_service_id(up.get("id", ""), identifier, leaf)


# One lock per leaf would be one per leaf ever asked, kept for the life of the
# process. A fixed set, chosen by the leaf, keeps two requests for one leaf to
# one download and costs two different leaves an occasional wait.
_LEAF_LOCKS = tuple(threading.Lock() for _ in range(64))


def _leaf_lock(identifier: str, leaf: int) -> threading.Lock:
    return _LEAF_LOCKS[hash((identifier, int(leaf))) % len(_LEAF_LOCKS)]


# A leaf the Archive did not send is not asked for again for a minute: the
# requests queued behind the first one, and a reader pressing reload, are told
# at once instead of each waiting out the same timeouts. The worst single ask
# is the file list (15 s), the info.json (15 s) and the jp2 (45 s): 75 s, under
# the 100 s Cloudflare gives the origin, so the reader sees the 503 that says
# when to come back, not the edge's 524.
_FAILED_FOR_SECONDS = 60
_failed: "collections.OrderedDict[tuple[str, int], float]" = collections.OrderedDict()
_failed_guard = threading.Lock()

# One leaf is turned from jp2 into JPEG at a time in each process: the widest
# scan here is 5550 pixels, and a colour leaf that size takes about 40 seconds
# and 600 MB to decode, which two or eight at once would not have.
_CONVERTING = threading.Lock()

# Where the cache is full a leaf cannot be kept on disk, and without this every
# tile of it would fetch it again. The last few leaves are held in memory.
_RECENT_LEAVES = 4
_recent: "collections.OrderedDict[tuple[str, str, int], bytes]" = collections.OrderedDict()
_recent_guard = threading.Lock()


def _recently_failed(identifier: str, leaf: int) -> bool:
    with _failed_guard:
        t = _failed.get((identifier, int(leaf)))
        return t is not None and time.monotonic() - t < _FAILED_FOR_SECONDS


def _remember_failed(identifier: str, leaf: int) -> None:
    with _failed_guard:
        _failed[(identifier, int(leaf))] = time.monotonic()
        _failed.move_to_end((identifier, int(leaf)))
        while len(_failed) > 1024:
            _failed.popitem(last=False)


def _recent_leaf(data_dir: Path, identifier: str, leaf: int) -> bytes | None:
    with _recent_guard:
        return _recent.get((str(data_dir), identifier, int(leaf)))


def _hold_recent(data_dir: Path, identifier: str, leaf: int, data: bytes) -> None:
    with _recent_guard:
        _recent[(str(data_dir), identifier, int(leaf))] = data
        while len(_recent) > _RECENT_LEAVES:
            _recent.popitem(last=False)


def _as_jpeg(path: Path) -> bytes:
    """A jp2 leaf as JPEG bytes, its tones kept: a 16-bit grey leaf is scaled
    to 8 bits, where a plain conversion would clip it white."""
    from PIL import Image
    with _CONVERTING, Image.open(path) as im:
        if im.mode in ("I", "I;16", "I;16B", "I;16L", "I;16N"):
            im = im.convert("I").point(lambda v: v * (1 / 256)).convert("L")
        else:
            im = im.convert("L" if im.mode in ("L", "1") else "RGB")
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=90)
        return buf.getvalue()


def _leaf_from_the_archive(data_dir: Path, identifier: str,
                           leaf: int) -> Path | bytes:
    """The leaf's own image, taken from the Archive's zip, as a path once kept
    or as JPEG bytes where the cache is full. A viewer asks for many tiles of
    one leaf at once, so one request per process fetches and the rest wait for
    it. Raises ScanUnavailable where the Archive sends nothing usable."""
    if not iiif.valid_target(identifier, leaf):
        raise ScanUnavailable(identifier)
    with _leaf_lock(identifier, leaf):
        kept = (_iiif_master(data_dir, identifier, leaf)
                or _recent_leaf(data_dir, identifier, leaf))
        if kept:
            return kept
        if _recently_failed(identifier, leaf):
            raise ScanUnavailable(identifier)
        try:
            return _fetch_leaf(data_dir, identifier, leaf)
        except ScanUnavailable:
            _remember_failed(identifier, leaf)
            raise


def _fetch_leaf(data_dir: Path, identifier: str, leaf: int) -> Path | bytes:
    """One fetch of a leaf's jp2 from its item's zip, turned into a JPEG and
    kept where the budget allows, else held in memory."""
    member = _member(data_dir, identifier, leaf)
    if not member:
        raise ScanUnavailable(identifier)
    out = _kept_leaf(data_dir, identifier, leaf)
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        raise ScanUnavailable(identifier)
    part = out.parent / f".{out.name}.{os.getpid()}.jp2"
    try:
        if not net.curl_to_file(ia_download(identifier, member), str(part),
                                timeout=45, retries=1, min_bytes=10000,
                                ua=net.user_agent("facsimile")):
            raise ScanUnavailable(identifier)
        try:
            data = _as_jpeg(part)
        except Exception:
            raise ScanUnavailable(identifier)
    finally:
        try:
            part.unlink()
        except OSError:
            pass
    try:
        if _iiif_room_to_cache(_iiif_cache_dir(data_dir), len(data)):
            tmp = out.parent / f".{out.name}.{os.getpid()}.part"
            tmp.write_bytes(data)
            os.replace(tmp, out)            # another process may race us
            return out
    except OSError:
        pass
    _hold_recent(data_dir, identifier, leaf, data)
    return data


def _the_leaf(data_dir: Path, identifier: str, leaf: int) -> Path | bytes:
    return (_iiif_master(data_dir, identifier, leaf)
            or _recent_leaf(data_dir, identifier, leaf)
            or _leaf_from_the_archive(data_dir, identifier, leaf))


def _iiif_info(data_dir: Path, identifier: str, leaf: int,
               self_id: str) -> dict | None:
    """Our IIIF description of one leaf: its true pixel size and a tile grid,
    naming this site as the service, measured from the image the tiles are cut
    from, so the description and the tiles cannot disagree. A viewer asks for
    this first, so this is where a leaf with no copy here is fetched. None for
    a malformed target; ScanUnavailable where the image cannot be had."""
    if not iiif.valid_target(identifier, leaf):
        return None
    src = _the_leaf(data_dir, identifier, leaf)
    try:
        from PIL import Image
        with Image.open(src if isinstance(src, Path) else io.BytesIO(src)) as im:
            return iiif.local_info_document(im.width, im.height, self_id)
    except Exception:
        raise ScanUnavailable(identifier)


def _iiif_cut(master: Path | bytes, region: str, size: str,
              quality: str) -> bytes | None:
    """Cut one region out of a page image and scale it. The IIIF request
    has already passed the grammar check; here it is turned into numbers and
    bounded again against the image's real size, so no arithmetic on a hostile
    string reaches the decoder."""
    fmt = "PNG" if quality.endswith(".png") else "JPEG"
    try:
        from PIL import Image
        with Image.open(master if isinstance(master, Path)
                        else io.BytesIO(master)) as im:
            full_w, full_h = im.width, im.height
            box = iiif.parse_region(region, full_w, full_h)
            if not box:
                return None
            rw, rh = box[2] - box[0], box[3] - box[1]
            out = iiif.parse_size(size, rw, rh)
            if not out:
                return None
            # Let libjpeg decode at a reduced scale when the answer is small: a
            # thumbnail of a 3000 pixel scan should not cost a full decode. draft
            # resizes the whole image, so the crop box moves with it.
            im.draft("RGB", (max(1, round(full_w * out[0] / rw)),
                             max(1, round(full_h * out[1] / rh))))
            fx, fy = im.width / full_w, im.height / full_h
            scaled = (max(0, int(box[0] * fx)), max(0, int(box[1] * fy)),
                      min(im.width, max(1, round(box[2] * fx))),
                      min(im.height, max(1, round(box[3] * fy))))
            tile = im.crop(scaled)
            if tile.size != tuple(out):
                tile = tile.resize(out, Image.LANCZOS)
            if fmt == "JPEG":
                tile = tile.convert("L" if quality.startswith("gray") else "RGB")
            buf = io.BytesIO()
            tile.save(buf, fmt, **({"quality": 85, "optimize": True}
                                   if fmt == "JPEG" else {}))
            return buf.getvalue()
    except Exception:
        return None


def _iiif_tile(data_dir: Path, identifier: str, leaf: int, region: str,
               size: str, rotation: str, quality: str) -> bytes | None:
    """One IIIF tile of one scanned leaf, disk-cached, cut here from the leaf's
    own image. None when the request falls outside the subset in etl.iiif or
    outside the image, before anything is fetched; ScanUnavailable when the
    leaf is sound but its image cannot be had."""
    if not (iiif.valid_target(identifier, leaf)
            and iiif.valid_image_request(region, size, rotation, quality)):
        return None                   # the grammar check; also bounds the ids
    root = _iiif_cache_dir(data_dir) / "tiles"
    key = hashlib.sha256(
        f"{identifier}|{int(leaf)}|{region}|{size}|{rotation}|{quality}"
        .encode()).hexdigest()
    out = root / key[:2] / f"{key}.bin"
    try:
        if out.exists() and out.stat().st_size > 100:
            return out.read_bytes()
    except OSError:
        pass
    data = _iiif_cut(_the_leaf(data_dir, identifier, leaf), region, size, quality)
    if data is None:
        return None
    try:
        if _iiif_room_to_cache(_iiif_cache_dir(data_dir), len(data)):
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
    except OSError:
        pass
    return data
