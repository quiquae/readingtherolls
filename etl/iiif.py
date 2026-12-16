"""IIIF for the scanned calendars: which page an entry can honestly be pointed
at, and how to ask the Internet Archive for it.

Two things live here, and nothing else.

1. THE EVIDENCE RULE (page_evidence). Every entry in this corpus was machine-read
   from one scanned leaf, and the OCR pipeline records which: etl/aalt writes the
   leaf number it fed to Tesseract, which is the same index the Archive's image
   service uses (leaf N is <identifier>_000N.jp2, addressed as "<identifier>$N").
   So a leaf is not an estimate, it is the source. Where the leaf is missing the
   volume is still known, and the honest answer is the volume, never a guessed
   page. page_evidence returns which of those two states an entry is in, and the
   web layer renders them differently on purpose.

2. THE IMAGE API (the path validators, and where a leaf's own image is). The
   site serves tiles same-origin rather than letting a reader's browser talk to
   the Archive, which keeps the strict CSP intact and keeps the reader's
   browsing to itself. Every path segment is matched against the IIIF Image API
   3.0 grammar here, and anything outside the subset OpenSeadragon actually asks
   for is refused before anything else happens.

   The tiles are CUT HERE, from the leaf's own jp2, and the Archive's image
   service is asked for none of them. On 21 November 2026 that service answered
   `info.json` at the `<identifier>$<leaf>` address and 404 for every image
   there; at the id its `info.json` names, a leaf not asked for lately answered
   504 after 60 to 70 seconds, and on 23 November leaf 12 of
   `cu31924091767933` answered so three times running. The same leaf's jp2,
   taken from the item's zip (`jp2_member`), came back in 2.0 seconds,
   1788 by 2767 pixels, the size the `info.json` gives.
"""
from __future__ import annotations

import re

from etl.urls import ia_details

# The Archive's IIIF Image API 3.0 endpoint. Asked for "<identifier>$<leaf>"
# it answers the leaf's info.json, whose `id` names the service at the jp2
# inside the item's zip (IA_IMAGE_SERVICE); that address asks for no image.
IA_IIIF_BASE = "https://iiif.archive.org/iiif/3"
IA_IMAGE_SERVICE = "https://iiif.archive.org/image/iiif/3/"

# An item id, as it appears in an archive.org /details/ URL. Same bound as the
# facsimile proxy uses: no slashes, no dots-dots, so no path can be escaped.
IA_ID_RE = re.compile(r"[A-Za-z0-9._-]{3,80}\Z")

# A scan has leaves, not thousands of them; the widest volume here is under 1200.
MAX_LEAF = 100000

# --- IIIF Image API 3.0 path grammar ---------------------------------------
# Deliberately a subset: what OpenSeadragon asks for, plus whole-image requests.
# Widening this is a decision to forward more kinds of request to the Archive.
REGION_RE = re.compile(r"(full|square|\d{1,6},\d{1,6},\d{1,6},\d{1,6})\Z")
SIZE_RE = re.compile(r"(max|\^max|\d{1,6},|,\d{1,6}|!?\d{1,6},\d{1,6})\Z")
ROTATION_RE = re.compile(r"0\Z")                     # the viewer never rotates
QUALITY_RE = re.compile(r"(default|color|gray|bitonal)\.(jpg|png)\Z")

_FORMAT_TYPES = {"jpg": "image/jpeg", "png": "image/png"}


def ia_iiif_id(identifier: str, leaf: int) -> str:
    """The Archive's IIIF identifier for one leaf of one scanned volume."""
    return f"{identifier}${int(leaf)}"


def ia_iiif_info_url(identifier: str, leaf: int) -> str:
    """Where the Archive describes that leaf: its true pixel size and tile grid."""
    return f"{IA_IIIF_BASE}/{ia_iiif_id(identifier, leaf)}/info.json"


def valid_image_request(region: str, size: str, rotation: str,
                        quality: str) -> bool:
    """Whether one IIIF image request is inside the subset above. Callers must
    treat False as "refuse": it is the check that stops a crafted path from
    reaching the decoder or the network."""
    return bool(REGION_RE.match(region or "") and SIZE_RE.match(size or "")
                and ROTATION_RE.match(rotation or "")
                and QUALITY_RE.match(quality or ""))


def jp2_member(stem: str, leaf: int) -> str:
    """A leaf's own image inside its item's jp2 zip, as the Archive serves one
    member of a zip: `<stem>_jp2.zip/<stem>_jp2/<stem>_NNNN.jp2`. The stem is
    the one the uploader gave the scans, often not the identifier (Close
    1307-13's is `Calendar_of_the_Close_Rolls_Preserved_in`)."""
    return f"{stem}_jp2.zip/{stem}_jp2/{stem}_{int(leaf):04d}.jp2"


# One member of a jp2 zip: the stem three times over, the leaf's number last.
# The stem may hold spaces and punctuation (uploaders' names), never a slash.
_MEMBER_RE = re.compile(r"(?P<stem>[^/\\\x00-\x1f%]{1,200})_jp2\.zip/"
                        r"(?P=stem)_jp2/(?P=stem)_(?P<n>\d{4,6})\.jp2\Z")


def member_of_service_id(service_id: str, identifier: str, leaf) -> str | None:
    """The zip member a leaf's info.json names, or None unless the id is the
    Archive's image service, inside THIS item, at a jp2 numbered THIS leaf.
    The id is the Archive's word, but a proxy that follows a URL it has not
    read is a proxy that can be pointed anywhere."""
    from urllib.parse import unquote
    if not valid_target(identifier, leaf) or not isinstance(service_id, str):
        return None
    if not service_id.startswith(IA_IMAGE_SERVICE):
        return None
    path = unquote(service_id[len(IA_IMAGE_SERVICE):])
    head, sep, member = path.partition("/")
    if not sep or head != identifier:       # no stem holds a slash: the
        return None                         # pattern refuses any traversal
    m = _MEMBER_RE.match(member)
    if not m or int(m.group("n")) != int(leaf):
        return None
    return member


def stem_of_files(files) -> str | None:
    """The stem of an item's one jp2 zip, read off its file list (the
    Archive's `/metadata/<id>/files`), or None where it has none or several."""
    zips = {str(f.get("name") or "")[:-len("_jp2.zip")]
            for f in (files or []) if isinstance(f, dict)
            and str(f.get("name") or "").endswith("_jp2.zip")}
    zips.discard("")
    return zips.pop() if len(zips) == 1 and "/" not in next(iter(zips)) else None


def valid_target(identifier: str, leaf) -> bool:
    """A well-formed (item, leaf) pair. Says nothing about whether it is ours:
    the web layer checks the corpus for that."""
    try:
        n = int(leaf)
    except (TypeError, ValueError):
        return False
    return bool(IA_ID_RE.match(identifier or "")) and 0 <= n <= MAX_LEAF


def media_type(quality: str) -> str:
    """The Content-Type for a validated quality.format segment."""
    return _FORMAT_TYPES.get((quality or "").rsplit(".", 1)[-1], "image/jpeg")


# No single request may ask for more than this many output pixels. The grammar
# above would happily accept "999999,999999"; a server that then allocated it
# would be handing anyone a way to exhaust its memory one URL at a time.
MAX_OUT_PIXELS = 4096 * 4096


def parse_region(region: str, w: int, h: int) -> tuple[int, int, int, int] | None:
    """A validated region as (left, top, right, bottom) against a w by h image,
    clipped to it. None when it falls outside the image entirely."""
    if region == "full":
        return (0, 0, w, h)
    if region == "square":
        s = min(w, h)
        return ((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s)
    try:
        x, y, rw, rh = (int(v) for v in region.split(","))
    except (ValueError, AttributeError):
        return None
    left, top = max(0, x), max(0, y)
    right, bottom = min(w, x + rw), min(h, y + rh)
    if right <= left or bottom <= top:
        return None
    return (left, top, right, bottom)


def parse_size(size: str, rw: int, rh: int) -> tuple[int, int] | None:
    """The output pixel size a validated size segment asks for, given a region
    of rw by rh. None when it is degenerate or larger than MAX_OUT_PIXELS."""
    s = (size or "").lstrip("^")
    if s == "max":
        out = (rw, rh)
    elif s.endswith(",") and s[:-1].isdigit():           # w,
        w = int(s[:-1])
        out = (w, max(1, round(rh * w / rw))) if rw else None
    elif s.startswith(",") and s[1:].isdigit():          # ,h
        h = int(s[1:])
        out = (max(1, round(rw * h / rh)), h) if rh else None
    else:                                               # w,h  or  !w,h
        best_fit = s.startswith("!")
        try:
            w, h = (int(v) for v in s.lstrip("!").split(","))
        except ValueError:
            return None
        if best_fit and rw and rh:                      # fit inside the box
            k = min(w / rw, h / rh)
            out = (max(1, round(rw * k)), max(1, round(rh * k)))
        else:
            out = (w, h)
    if not out or out[0] < 1 or out[1] < 1:
        return None
    if out[0] * out[1] > MAX_OUT_PIXELS:
        return None
    return out


def local_info_document(width: int, height: int, self_id: str,
                        tile: int = 512) -> dict:
    """The info document for an image we hold ourselves, so a viewer can be told
    the true size of the scan without anyone being asked over the network."""
    scales, s = [], 1
    while max(width, height) / s > tile:
        scales.append(s)
        s *= 2
    scales.append(s)
    return info_document(
        {"width": width, "height": height,
         "tiles": [{"width": tile, "height": tile, "scaleFactors": scales}],
         "sizes": [{"width": max(1, width // f), "height": max(1, height // f)}
                   for f in reversed(scales)]},
        self_id)


def info_document(upstream: dict, self_id: str) -> dict | None:
    """Our own IIIF Image API 3.0 info document for a leaf, built from the size
    and tile grid the Archive reports but pointing at this site.

    Rebuilt field by field rather than passed through, because a proxy that
    forwards a document it has not read is a proxy that will one day forward the
    upstream's URL back to the browser and quietly undo the same-origin promise.
    """
    try:
        w, h = int(upstream["width"]), int(upstream["height"])
    except (KeyError, TypeError, ValueError):
        return None
    if w < 1 or h < 1:
        return None
    tiles = upstream.get("tiles") or []
    tile = tiles[0] if isinstance(tiles, list) and tiles else {}
    tw = int(tile.get("width") or 512)
    scales = [int(s) for s in (tile.get("scaleFactors") or [1, 2, 4, 8, 16, 32])
              if isinstance(s, (int, float)) and int(s) >= 1]
    doc = {
        "@context": "http://iiif.io/api/image/3/context.json",
        "id": self_id,
        "type": "ImageService3",
        "protocol": "http://iiif.io/api/image",
        "profile": "level2",
        "width": w,
        "height": h,
        "tiles": [{"width": tw, "height": int(tile.get("height") or tw),
                   "scaleFactors": scales or [1, 2, 4, 8, 16, 32]}],
        "sizes": [{"width": int(s["width"]), "height": int(s["height"])}
                  for s in (upstream.get("sizes") or [])
                  if isinstance(s, dict) and s.get("width") and s.get("height")],
        "extraFormats": ["jpg"],
        "extraQualities": ["default"],
    }
    if not doc["sizes"]:
        doc["sizes"] = [{"width": w, "height": h}]
    return doc


# --- what a reader may honestly be shown ------------------------------------

# `entries.source` for the volumes read from the (dead) University of
# Iowa Libraries site; see etl/migrate_multisource.py for the vocabulary.
UIOWA = "uiowa"
# Volumes a HathiTrust member downloaded and this site read (etl.aalt.hathitrust).
HATHITRUST = "hathitrust"
# The sources whose text this site READ OFF A SCAN, as against transcribed it
# from another site's edition ('ref'). Anything true of a machine-read volume
# -- how many of its entries carry a date, a place, a flagged reading -- is
# true of every member; anything true of an Archive ITEM is not.
SCAN_READ = ("ia", UIOWA, HATHITRUST)


def ia_identifier(source_url: str | None) -> str | None:
    """The Archive item id inside an entry's source_url (.../details/<id>).

    THE HOST IS CHECKED, and that is the whole point. This took the last path
    segment of ANY url and called it an identifier if it looked like one, so
    asked about

        https://web.archive.org/web/2016/http://sdrc.lib.uiowa.edu/patentrolls/
            h5v1/body/Henry5vol1page0001.pdf

    it answered "Henry5vol1page0001.pdf", out of which a caller then built
    https://archive.org/details/Henry5vol1page0001.pdf -- a second fabricated
    Archive item, by exactly the mistake etl/provenance.py exists to undo.
    A filename is not an identifier unless archive.org said so."""
    if not source_url:
        return None
    u = source_url.strip()
    if not re.match(r"https?://(?:[a-z0-9-]+\.)*archive\.org/", u, re.I):
        return None
    if re.match(r"https?://web\.archive\.org/", u, re.I):
        return None                      # a capture OF somewhere else
    ident = u.rstrip("/").rsplit("/", 1)[-1]
    return ident if IA_ID_RE.match(ident) else None


def page_evidence(source: str | None, source_url: str | None, leaf,
                  page_number=None) -> dict:
    """What this entry's text can be checked against, and how firmly.

    state "page":   the leaf is recorded, so the exact image the words were read
                    from can be shown. Not an inference; the OCR read that file.
    state "volume": the scanned volume is known but not which leaf, so the reader
                    is sent to the book and told that the page is not recorded.
    state "none":   no scan to point at.

    Nothing here ever guesses a leaf from a membrane or a printed page number.
    A membrane is a manuscript division that the printed calendar prints across
    several pages, and the printed page number is only recorded for leaves that
    already have a leaf number, so neither can recover a missing one.

    Two providers, one rule. An Archive volume reaches state "page" when the
    OCR recorded which leaf it read. The University of Iowa Libraries' Patent
    Rolls project, which fifteen of these volumes were read from, had no leaf
    numbering to record: it served one PDF per printed page and the corpus
    kept the membrane, not the page. So those volumes are state "volume" by
    construction -- the book is known, the page never was -- and they reach it
    here rather than by failing an Archive-shaped check. Their source_url is
    already the address of the book (etl.provenance), so it is used as given
    and no identifier is invented for a site that had none.
    """
    if source in (UIOWA, HATHITRUST):    # the book is known, the page is not
        return ({"state": "volume", "volume_url": source_url}
                if source_url else {"state": "none"})
    ident = ia_identifier(source_url) if source == "ia" else None
    if not ident:
        return {"state": "none"}
    if not valid_target(ident, leaf):
        return {"state": "volume", "identifier": ident,
                "volume_url": ia_details(ident)}
    n = int(leaf)
    try:
        printed = int(page_number) if page_number is not None else None
    except (TypeError, ValueError):
        printed = None
    return {
        "state": "page",
        "identifier": ident,
        "leaf": n,
        "page_number": printed,
        "volume_url": ia_details(ident),
        "reader_url": f"{ia_details(ident)}/page/leaf{n}/mode/1up",
    }
