"""External-URL construction, in one place: REF de-proxying and the builders for
Internet Archive, Wikidata and ODNB links (14 modules used to assemble these
f-strings by hand)."""

from __future__ import annotations

import re
from urllib.parse import quote

from .config import CANONICAL_HOST, PROXY_HOST

_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)


def is_ref_url(line: str) -> bool:
    return "reference.example" in line.lower() and "http" in line.lower()


def extract_url(line: str) -> str | None:
    m = _URL_RE.search(line.strip())
    return m.group(0).rstrip(".,;") if m else None


def deproxy(url: str) -> str:
    """Convert a REF URL to the canonical public form.

    https://proxy.example.org/x ->
    https://reference.example.org/x
    """
    u = url.strip()
    u = re.sub(r"^http://", "https://", u, flags=re.IGNORECASE)
    u = u.replace(PROXY_HOST, CANONICAL_HOST)
    # Generic safety net for any other proxy host of the same shape.
    u = re.sub(
        r"https://reference-example-org\.[^/]*proxy\.example\.org",
        f"https://{CANONICAL_HOST}",
        u,
        flags=re.IGNORECASE,
    )
    if not u.startswith(f"https://{CANONICAL_HOST}/"):
        # Last resort: rewrite host if path clearly belongs to REF.
        m = re.match(r"https?://[^/]+(/.*)$", u)
        if m and "reference.example" in u.lower():
            u = f"https://{CANONICAL_HOST}{m.group(1)}"
    return u


# ---------------------------------------------------------------------------
# Internet Archive
IA_BASE = "https://archive.org"


def ia_details(identifier: str) -> str:
    """Human-facing page for a scanned volume."""
    return f"{IA_BASE}/details/{identifier}"


def ia_download(identifier: str, filename: str = "") -> str:
    """Direct download URL, optionally for a specific file inside the item.

    The filename is percent-encoded because the Archive keeps whatever name the
    uploader gave the file, and uploaders use spaces: the text layer of Fine
    Rolls vol 6 is called "Calendar of Fine Rolls, Vol 6 - Edward III
    (1347-1356)_djvu.txt", which only fetches once it is escaped."""
    base = f"{IA_BASE}/download/{identifier}"
    return f"{base}/{quote(filename)}" if filename else base


def ia_metadata(identifier: str) -> str:
    """Machine-readable item metadata (JSON)."""
    return f"{IA_BASE}/metadata/{identifier}"


def ia_djvu_text(identifier: str) -> str:
    """The volume's flattened OCR text file."""
    return ia_download(identifier, f"{identifier}_djvu.txt")


# ---------------------------------------------------------------------------
# The Wayback Machine, as a source rather than a citation
#
# The University of Iowa Libraries' Patent Rolls project (G. R. Boynton, 2003)
# put the Calendar of Patent Rolls online a printed page at a time as PDFs
# carrying the publisher's own OCR. sdrc.lib.uiowa.edu answers 403 now; the
# Internet Archive crawled the whole tree in April 2016 and still serves those
# page PDFs, which is where fifteen of this corpus's volumes were read from.
#
# NO TIMESTAMP. The dated form (/web/20160427235333/...) pins one capture and
# dies with it; /web/<year>/... asks for the nearest capture to that year and
# keeps working while ANY capture survives. The year is not decoration -- bare
# /web/ resolves to the newest capture, and for a site that later started
# answering 403 the newest capture is the error page.
WAYBACK_BASE = "https://web.archive.org/web"
IOWA_HOST = "sdrc.lib.uiowa.edu"
IOWA_CRAWL_YEAR = "2016"


def wayback(url: str, when: str = IOWA_CRAWL_YEAR) -> str:
    """The Wayback Machine's nearest capture of `url` to `when`."""
    return f"{WAYBACK_BASE}/{when}/{url}"


def is_wayback_url(url: str) -> bool:
    return (url or "").startswith(WAYBACK_BASE + "/")


def wayback_original(url: str) -> str:
    """The original URL inside a Wayback address, or the address unchanged.

    https://web.archive.org/web/2016/http://host/x -> http://host/x
    """
    if not is_wayback_url(url):
        return url
    rest = url[len(WAYBACK_BASE) + 1:]
    m = re.match(r"[0-9]{1,14}(?:id_|if_|im_)?/(.*)$", rest)
    return m.group(1) if m else rest


# ---------------------------------------------------------------------------
# Authority files
WIKIDATA_SPARQL = "https://query.wikidata.org/sparql"


