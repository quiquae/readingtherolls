"""One shared curl wrapper + User-Agent for the pipeline. This Mac's Python SSL verify
fails, so every fetch goes through curl; keeping the download/fetch/cache pattern here
means it is written once, not re-implemented per module.

Every helper takes `retries` (with linear backoff) and `timeout`; curl's exit code is
always checked, and downloads run with --fail so an HTTP error page never counts as a
successful download.

`curl_response` is the primitive the others are built on, and it is here because eight
callers had each grown their own. One wanted the status of a HEAD, one the body and
the headers, three the status and the elapsed time with the body thrown away, one the
`cf-cache-status` header dug back out of `%{header_json}` with a regex. Those are the
same request with different parts kept, so this makes the request once and returns all
the parts.
"""
import json
import os
import subprocess
import time
from typing import NamedTuple

CONTACT_EMAIL = os.environ.get("CONTACT_EMAIL", "help@readingtherolls.com")


def user_agent(component: str | None = None) -> str:
    """The project User-Agent, optionally tagged with the fetching component
    ("tesseract", "reconcile") so server logs can tell the crawlers apart while
    rate-limiters still see one product token."""
    tag = f" {component}" if component else ""
    return (f"PatentRolls/1.0{tag} "
            f"(https://github.com/quiquae/readingtherolls; {CONTACT_EMAIL})")


USER_AGENT = user_agent()

# curl appends its -w report to stdout after everything else, so it is split off
# the tail. The marker is improbable rather than impossible: a body whose last
# line is exactly this would confuse it, and no body is.
_REPORT = "\n__curl_report__ "


class Response(NamedTuple):
    """One HTTP round trip.

    `status` is 0 when curl could not ask AT ALL -- no route, no DNS, timed
    out before a reply. That is not a 4xx and must never be reported as one:
    `scripts/source_urls_resolve.py` exists to tell a dead citation from an
    unreachable network, and collapsing the two would make it lie."""
    status: int
    headers: dict
    body: str
    seconds: float
    # Time to the FIRST BYTE, kept beside the total because a cache warmer
    # measures the edge with it: how long the reader waits before anything
    # appears is the question, and the total also counts the download of a
    # body the warmer discards.
    ttfb: float
    # Where the request ENDED UP, after any redirects. A link checker reports
    # this rather than what it asked for, because "/tag/murage redirects to
    # /tag/murage/" and "/tag/murage redirects to /" are not the same answer.
    url: str = ""

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 400

    @property
    def asked(self) -> bool:
        return self.status > 0


def _split_head_body(out: str) -> tuple[str, str]:
    """The LAST header block and whatever follows it.

    -L prints one header block per hop, so a redirect chain puts two or three
    ahead of the body; taking the first would report the 301's headers as the
    page's, and its status line as the answer."""
    rest, head = out, ""
    while rest.startswith("HTTP/"):
        sep = "\r\n\r\n" if "\r\n\r\n" in rest else "\n\n"
        h, found, b = rest.partition(sep)
        if not found:
            return rest, ""
        head, rest = h, b
    return head, rest


def _parse_headers(block: str) -> dict:
    """Lower-cased header names to values. A header sent twice keeps the last;
    nothing here reads set-cookie, which is the only one that minds."""
    out = {}
    for line in block.splitlines():
        k, sep, v = line.partition(":")
        if sep and not k.startswith("HTTP/"):
            out[k.strip().lower()] = v.strip()
    return out


def curl_response(url: str, *, method: str = "GET", timeout: int = 45,
                  retries: int = 1, ua: str = USER_AGENT,
                  headers: tuple[str, ...] = (), follow: bool = True,
                  want_body: bool = True,
                  compressed: bool = False) -> Response:
    """One request: status, headers, body, and how long it took.

    method="HEAD" asks with -I. want_body=False reports the status and headers
    and discards the body to /dev/null, which is what a cache warmer wants: it
    fetches ~982,000 pages and reads none of them.

    RETRIES ARE FOR A TRANSPORT FAILURE ONLY. A 404 is an answer and comes back
    as one. Retrying it would turn a dead link into a slow dead link and change
    nothing else."""
    args = ["curl", "-sS", "-m", str(timeout), "-A", ua]
    if follow:
        args.append("-L")
    if compressed:
        args.append("--compressed")
    if method.upper() == "HEAD":
        args.append("-I")
    else:
        args += ["-D", "-"]
        if not want_body:
            args += ["-o", "/dev/null"]
    args += [a for h in headers for a in ("-H", h)]
    # url_effective goes LAST: it is the only field that could contain
    # something surprising, so nothing has to be parsed around it.
    args += ["-w", _REPORT + "%{http_code} %{time_total} %{time_starttransfer}"
                            " %{url_effective}", url]

    last = Response(0, {}, "", 0.0, 0.0, url)
    for attempt in range(max(1, retries)):
        if attempt:
            time.sleep(2 * attempt)
        try:
            po = subprocess.run(args, capture_output=True, text=True,
                                timeout=timeout * 2 + 10)
        except Exception:
            continue
        out = po.stdout or ""
        status, seconds, ttfb, final = 0, 0.0, 0.0, url
        i = out.rfind(_REPORT)
        if i >= 0:
            bits = out[i + len(_REPORT):].split(None, 3)
            out = out[:i]
            try:
                status = int(bits[0])
                seconds = float(bits[1])
                ttfb = float(bits[2])
                final = bits[3].strip() or url
            except (IndexError, ValueError):
                pass
        head, body = _split_head_body(out)
        last = Response(status, _parse_headers(head), body, seconds, ttfb,
                        final)
        if po.returncode == 0 or status:
            return last
    return last


def curl_to_file(url: str, dest: str, timeout: int = 90, retries: int = 1,
                 min_bytes: int = 500, ua: str = USER_AGENT,
                 range_bytes: int | None = None) -> bool:
    """Download `url` to `dest` (follows redirects). True only when curl exits 0
    AND a plausibly-sized file lands; a failed transfer's partial file is removed
    so it can never be mistaken for a cached success.

    --fail is what makes that promise true. Without it curl exits 0 on a 404, 401
    or 403 and writes the SERVER'S ERROR PAGE to dest: nine Archive volumes sat in
    the corpus as a 146-byte nginx "404 Not Found", recorded in the manifest with a
    byte count, so every later run skipped them as complete.

    Streams to disk, so this is the one helper NOT built on curl_response: the
    files are volume scans and holding one in a string is the difference between
    a download and an out-of-memory.

    `range_bytes` asks for the first N bytes only. That is how a volume is
    sniffed without fetching it: `scripts/ia_volumes.py` reads 120 KB of a
    djvu.txt to decide whether the book is in English, and the whole file can
    be 40 MB."""
    args = ["curl", "-sLf", "-m", str(timeout), "-A", ua]
    if range_bytes:
        args += ["-r", f"0-{range_bytes}"]
    args += [url, "-o", dest]
    for attempt in range(max(1, retries)):
        if attempt:
            time.sleep(2 * attempt)
        try:
            po = subprocess.run(args, capture_output=True)
            if po.returncode == 0 and os.path.exists(dest) and os.path.getsize(dest) >= min_bytes:
                return True
        except Exception:
            pass
        try:
            if os.path.exists(dest) and os.path.getsize(dest) < min_bytes:
                os.unlink(dest)
        except OSError:
            pass
    return False


def curl_text(url: str, timeout: int = 40, retries: int = 1,
              ua: str = USER_AGENT, headers: tuple[str, ...] = ()) -> str | None:
    """Fetch `url` as text; None on failure or empty body. `headers` are extra
    HTTP headers ("Accept: application/sparql-results+json")."""
    r = curl_response(url, timeout=timeout, retries=retries, ua=ua,
                      headers=headers)
    return r.body or None


def curl_json(url: str, cache_path: str | None = None, timeout: int = 40,
              retries: int = 1, ua: str = USER_AGENT,
              headers: tuple[str, ...] = ()) -> dict:
    """Fetch (and optionally file-cache) a JSON document. {} on failure. A cached
    file must parse as JSON to count — an HTML error page poisons nothing."""
    if cache_path and os.path.exists(cache_path) and os.path.getsize(cache_path) > 40:
        try:
            return json.load(open(cache_path, encoding="utf-8"))
        except Exception:
            pass
    txt = curl_text(url, timeout, retries=retries, ua=ua, headers=headers)
    if not txt:
        return {}
    try:
        d = json.loads(txt)
    except Exception:
        return {}
    if cache_path:
        try:
            os.makedirs(os.path.dirname(cache_path) or ".", exist_ok=True)
            open(cache_path, "w", encoding="utf-8").write(txt)
        except OSError:
            pass
    return d


def curl_batch_to_files(jobs: list, timeout: int = 900,
                        ua: str = USER_AGENT) -> int:
    """Fetch many URLs down ONE connection. `jobs` is [(url, dest)]. Returns
    how many files landed with something in them; the caller decides whether
    what landed is the right KIND of thing.

    WHY THIS IS A SEPARATE HELPER and not a loop over curl_to_file. Measured
    against web.archive.org on 8 August 2026, on the same pages:

        a new connection per page      3 pages, then refused for a minute
        one connection, 30 pages       30/30 in 57s
        three connections, 75 pages    75/75 in 59s

    What that server rate-limits is CONNECTIONS, not requests, so the fast
    way is also the polite one -- three connections is fewer than a browser
    opens to read one page. A loop cannot express that; handing curl every
    URL in one invocation can.

    --fail, so a refusal leaves no file to be mistaken for a fetch."""
    if not jobs:
        return 0
    args = ["curl", "-sSLf", "-m", str(timeout), "--compressed", "-A", ua]
    for url, dest in jobs:
        os.makedirs(os.path.dirname(str(dest)) or ".", exist_ok=True)
        args += ["-o", str(dest), url]
    try:
        subprocess.run(args, capture_output=True, timeout=timeout + 60)
    except (OSError, subprocess.TimeoutExpired):
        pass          # the caller's per-file check is the real test
    landed = 0
    for _url, dest in jobs:
        try:
            if os.path.getsize(str(dest)) > 0:
                landed += 1
        except OSError:
            pass
    return landed
