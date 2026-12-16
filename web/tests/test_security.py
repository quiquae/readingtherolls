"""Security headers, error pages, request size limit, proxy-URL leakage."""


def test_security_headers_present(client):
    r = client.get("/")
    csp = r.headers.get("content-security-policy", "")
    assert "default-src 'self'" in csp
    assert "tile.openstreetmap.org" in csp
    assert "frame-ancestors 'none'" in csp
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"
    assert "referrer-policy" in r.headers


def test_custom_404_leaks_nothing(client):
    r = client.get("/no/such/page")
    assert r.status_code == 404
    assert "Traceback" not in r.text
    assert "Page not found" in r.text


def test_api_404_is_json(client):
    r = client.get("/api/entry/nope")
    assert r.status_code == 404
    assert r.json() == {"error": "Entry not found."}


def test_request_size_limit(client):
    r = client.post("/entry/patent-edw1-vol1-1/flag",
                    content=b"x" * (70 * 1024),
                    headers={"content-type": "application/x-www-form-urlencoded"})
    assert r.status_code == 413


def test_no_proxy_url_anywhere(client):
    for path in ("/", "/search?q=Sackville", "/entry/patent-edw1-vol1-1",
                 "/entry/close-edw3-vol10-1", "/volumes", "/about"):
        r = client.get(path)
        assert "example.proxy.example.org" not in r.text, path


def test_fixture_banner_shown(client):
    r = client.get("/")
    assert "Development sample" in r.text


def test_docs_disabled(client):
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


# --- CSP nonce: inline scripts must be allowed to run ----------------------
# Our CSP is `script-src 'self'` with NO 'unsafe-inline'. Every inline <script>
# therefore needs the per-request nonce, or the browser silently drops it and
# charts/maps/filters render nothing. curl never caught this (it doesn't run JS);
# these tests are the guard for that whole class of "nothing renders" bug.
import re

_SCRIPT_OPEN = re.compile(r"<script\b([^>]*)>", re.I)
_EXECUTABLE_TYPES = {"text/javascript", "application/javascript", "module"}


def _csp_nonce(resp):
    m = re.search(r"nonce-([A-Za-z0-9_-]+)",
                  resp.headers.get("content-security-policy", ""))
    return m.group(1) if m else None


def _inline_executable_scripts(html):
    """Attribute strings of inline <script> tags the browser will execute.
    Excludes external (src=) scripts, governed by 'self', and non-executable
    data blocks (application/json, importmap) which CSP does not gate."""
    out = []
    for attrs in _SCRIPT_OPEN.findall(html):
        low = attrs.lower()
        if "src=" in low:
            continue
        m = re.search(r"""type\s*=\s*["']([^"']+)["']""", low)
        if m and m.group(1) not in _EXECUTABLE_TYPES:
            continue
        out.append(attrs)
    return out


def test_csp_declares_a_nonce(client):
    assert _csp_nonce(client.get("/")), \
        "CSP script-src must declare a per-request nonce"


def test_nonce_is_unique_per_request(client):
    a, b = _csp_nonce(client.get("/")), _csp_nonce(client.get("/"))
    assert a and b and a != b, "the nonce must be regenerated for each request"


def test_every_inline_script_carries_the_csp_nonce(client):
    # base.html emits an inline PRV_COVERAGE script on every page; several pages
    # add their own inline chart/map/filter scripts. Any one missing the nonce
    # is dead in the browser.
    paths = ["/", "/people", "/kings", "/king/edw1", "/king/edw3",
             "/county/middlesex", "/county/kent", "/person/joan-sackville",
             "/network"]
    for path in paths:
        r = client.get(path)
        if r.status_code != 200:
            continue
        nonce = _csp_nonce(r)
        assert nonce, f"{path}: no nonce in CSP header"
        scripts = _inline_executable_scripts(r.text)
        assert scripts, f"{path}: expected at least the base inline script"
        for attrs in scripts:
            assert (f'nonce="{nonce}"' in attrs or f"nonce='{nonce}'" in attrs), \
                f"{path}: inline <script{attrs}> lacks the CSP nonce; browser will block it"


# --- inline JS must actually parse --------------------------------------------
# A nonce only matters if the script parses. A real bug shipped where a chart's
# new Chart({...}) was missing one closing brace: the browser raised
# "Uncaught SyntaxError" and the whole block (both charts) silently died, while
# the server HTML and tests looked fine. A JS engine isn't available in CI, but
# a bracket-balance check over the rendered inline scripts catches exactly this
# copy-paste class of error without a dependency.

_SCRIPT_BLOCK = re.compile(r"<script\b([^>]*)>(.*?)</script>", re.I | re.S)
_PAIRS = {")": "(", "]": "[", "}": "{"}
_OPENERS = set(_PAIRS.values())


def _strip_js_noise(src):
    """Remove comments and string literals so bracket counting is reliable.
    (These inline scripts use no regex literals, so we don't model them.)"""
    out, i, n, state = [], 0, len(src), None
    while i < n:
        c = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if state is None:
            if c == "/" and nxt == "/":
                state = "line"; i += 2; continue
            if c == "/" and nxt == "*":
                state = "block"; i += 2; continue
            if c in "'\"`":
                state = c; i += 1; continue
            out.append(c); i += 1
        elif state == "line":
            if c == "\n":
                state = None; out.append(c)
            i += 1
        elif state == "block":
            if c == "*" and nxt == "/":
                state = None; i += 2; continue
            i += 1
        else:  # inside a string opened by `state`
            if c == "\\":
                i += 2; continue
            if c == state:
                state = None
            i += 1
    return "".join(out)


def _bracket_balance_ok(code):
    stack = []
    for ch in code:
        if ch in _OPENERS:
            stack.append(ch)
        elif ch in _PAIRS:
            if not stack or stack.pop() != _PAIRS[ch]:
                return False
    return not stack


def test_inline_scripts_have_balanced_brackets(client):
    paths = ["/", "/people", "/kings", "/king/edw1", "/king/edw3",
             "/county/middlesex", "/county/kent", "/person/joan-sackville",
             "/itinerary", "/place/westminster", "/network"]
    for path in paths:
        r = client.get(path)
        if r.status_code != 200:
            continue
        for attrs, body in _SCRIPT_BLOCK.findall(r.text):
            low = attrs.lower()
            if "src=" in low:
                continue
            m = re.search(r"""type\s*=\s*["']([^"']+)["']""", low)
            if m and m.group(1) not in _EXECUTABLE_TYPES:
                continue  # JSON/data block, not executable JS
            assert _bracket_balance_ok(_strip_js_noise(body)), \
                f"{path}: an inline <script> has unbalanced ()/[]/{{}}, it will " \
                "raise SyntaxError and not run"


def test_csp_allows_basemap_tiles(client):
    # the label-free Esri base and its relief layer are fetched
    # directly by the browser; if a host isn't whitelisted the map silently
    # shows nothing (the class of bug we hit with the old terrain toggle)
    csp = client.get("/").headers.get("content-security-policy", "")
    assert "basemaps.cartocdn.com" not in csp    # CARTO's free tiles now carry a key demand
    assert "server.arcgisonline.com" in csp      # the label-free base and the relief
    # and they must be allowed for both image and connect (raster fetch)
    img = next((p for p in csp.split(";") if p.strip().startswith("img-src")), "")
    assert "server.arcgisonline.com" in img
