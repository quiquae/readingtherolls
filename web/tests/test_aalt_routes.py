"""The /aalt reader's routes (web/routes/aalt.py): private by construction, a
citation opens its membrane, and nothing reaches AALT in a test.

The fake AALT below holds KB27/477's dorses as IMG_0190-0310 and CP40/466 as a
flat folder; the shipped anchors file places m. 58d at IMG_0299, the frame the
Chaumpaigne quitclaim begins on."""
import io
import json
import re

import pytest
from PIL import Image

from web.tests.conftest import TEST_SECRET

KB = "http://aalt.law.uh.edu/AALT2/R2/KB27no477"
CP = "http://aalt.law.uh.edu/AALT4/E3/CP40no466"


def jpeg(fill=(205, 190, 160)):
    buf = io.BytesIO()
    Image.new("RGB", (37, 50), fill).save(buf, "JPEG")
    return buf.getvalue()


def cells(names):
    return "".join(f'<td><a href="{n}.htm"><img  src="thumbnail_{n}.JPG"alt="a"></a></td>'
                   for n in names)


class FakeAALT:
    PAGES = {
        KB + "/": '<p><a href="aKB27no477fronts/index.htm">f</a></p>'
                  '<p><a href="bKB27no477dorses/index.htm">d</a></p>',
        KB + "/aKB27no477fronts/index.htm": cells(f"IMG_{n:04d}" for n in range(1, 41)),
        KB + "/bKB27no477dorses/index.htm": cells(f"IMG_{n:04d}" for n in range(190, 311)),
        CP + "/": cells(f"466_{n:04d}" for n in range(1, 9)),
    }

    def __init__(self):
        self.pages = dict(self.PAGES)     # a test may break its own AALT, not the next one's
        self.asked = []

    def text(self, url):
        self.asked.append(url)
        return self.pages.get(url)

    def bytes(self, url, small=False):
        self.asked.append(url)
        return jpeg()


@pytest.fixture()
def aalt(db_path, tmp_path, monkeypatch):
    from starlette.testclient import TestClient
    monkeypatch.setenv("ROLLS_DB", str(db_path))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    monkeypatch.setenv("AALT_PASSWORD", "pw")
    monkeypatch.setenv("AALT_DATA_DIR", str(tmp_path / "aalt"))
    from web.app import create_app
    app = create_app()
    fake = FakeAALT()
    app.state.aalt.use_fetcher(fake)
    with TestClient(app, raise_server_exceptions=False) as c:
        c.fake = fake
        yield c


def login(c):
    r = c.post("/aalt/login", data={"password": "pw"}, follow_redirects=False)
    assert r.status_code == 303
    return c


def private(r):
    return (r.headers.get("cache-control") == "private, no-store"
            and r.headers.get("vary") == "*"
            and "noindex" in r.headers.get("x-robots-tag", ""))


def test_logged_out_home_is_the_login(aalt):
    r = aalt.get("/aalt")
    assert r.status_code == 200 and "Password" in r.text and private(r)


def test_home_answers_at_three_addresses_and_login_lands_on_the_uncached_one(aalt):
    """The edge stored /aalt (a 404) and /aalt/ (the login) on 2026-11-09."""
    for path in ("/aalt", "/aalt/", "/aalt/home"):
        r = aalt.get(path)
        assert r.status_code == 200 and "Password" in r.text and private(r), path
    r = aalt.post("/aalt/login", data={"password": "pw"}, follow_redirects=False)
    assert r.headers["location"] == "/aalt/home"
    assert 'for="aalt-c"' in aalt.get("/aalt/home").text


def test_wrong_password(aalt):
    r = aalt.post("/aalt/login", data={"password": "no"}, follow_redirects=False)
    assert r.status_code == 403 and private(r)
    assert "aalt_auth" not in r.headers.get("set-cookie", "")


def test_the_cookie_is_scoped_and_private(aalt):
    r = aalt.post("/aalt/login", data={"password": "pw"}, follow_redirects=False)
    cookie = r.headers["set-cookie"]
    assert "Path=/aalt" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie


def test_a_forged_cookie_is_logged_out(aalt):
    aalt.cookies.set("aalt_auth", "99999999999.deadbeef", path="/aalt")
    assert "Password" in aalt.get("/aalt").text


@pytest.mark.parametrize("path", ["/aalt/img/KB27/477/d/IMG_0299",
                                  "/aalt/thumb/KB27/477/d/IMG_0299",
                                  "/aalt/api/roll/KB27/477",
                                  "/aalt/export.csv"])
def test_logged_out_gets_nothing(aalt, path):
    r = aalt.get(path)
    assert r.status_code == 401 and not r.content.startswith(b"\xff\xd8") and private(r)


def test_a_citation_opens_its_membrane(aalt):
    r = login(aalt).get("/aalt/go", params={"c": "KB 27/477, rot. 58d"}, follow_redirects=False)
    assert r.status_code == 303 and private(r)
    loc = r.headers["location"]
    assert loc.startswith("/aalt/r/KB27/477?") and "side=d" in loc and "frame=IMG_0299" in loc


def test_the_reader_page_says_where_it_is(aalt):
    login(aalt).get("/aalt/go", params={"c": "KB 27/477, rot. 58d"})
    r = aalt.get("/aalt/r/KB27/477", params={"side": "d", "frame": "IMG_0299"})
    assert r.status_code == 200 and private(r)
    tag = re.search(r'<script type="application/json" id="aalt-data" nonce="[^"]+">(.*?)</script>',
                    r.text, re.S)
    data = json.loads(tag.group(1))
    assert data["here"] == {"section": None, "membrane": 58, "how": "proposed",
                            "certainty": "proposed"}
    assert data["sides"]["d"]["frames"][0] == "IMG_0190"


def test_every_inline_script_carries_its_nonce(aalt):
    login(aalt).get("/aalt/go", params={"c": "KB 27/477, rot. 58d"})
    html = aalt.get("/aalt/r/KB27/477", params={"side": "d", "frame": "IMG_0299"}).text
    for attrs in re.findall(r"<script\b([^>]*)>", html):
        assert "src=" in attrs or "nonce=" in attrs, attrs


def test_the_proxy_serves_only_frames_of_a_walked_roll(aalt):
    login(aalt).get("/aalt/go", params={"c": "KB 27/477, rot. 58d"})
    ok = aalt.get("/aalt/img/KB27/477/d/IMG_0299")
    assert ok.status_code == 200 and ok.headers["content-type"] == "image/jpeg" and private(ok)
    assert aalt.get("/aalt/img/KB27/477/d/IMG_9999").status_code == 404
    assert aalt.get("/aalt/img/KB27/999999/d/IMG_0001").status_code == 404
    assert aalt.get("/aalt/img/KB27/477/x/IMG_0299").status_code == 404


def test_a_membrane_beyond_the_roll_is_a_plain_message(aalt):
    r = login(aalt).get("/aalt/go", params={"c": "KB27/477 m. 900d"})
    assert r.status_code == 404 and "m. 900d" in r.text


def test_a_section_the_roll_lacks_is_a_plain_message(aalt):
    r = login(aalt).get("/aalt/go", params={"c": "KB27/477 Rex m. 5d"})
    assert r.status_code == 404 and "Rex" in r.text


def test_an_unreadable_citation_is_a_plain_message(aalt):
    r = login(aalt).get("/aalt/go", params={"c": "the Chaucer one"})
    assert r.status_code == 400 and "Could not read" in r.text


def test_a_roll_not_in_the_tables(aalt):
    r = login(aalt).get("/aalt/go", params={"c": "KB27/99999 m. 1"})
    assert r.status_code == 404 and "reign tables" in r.text


def test_a_flat_roll_still_opens(aalt):
    r = login(aalt).get("/aalt/go", params={"c": "CP40/466 m. 3"}, follow_redirects=False)
    assert r.status_code == 303 and "side=x" in r.headers["location"]
    page = aalt.get(r.headers["location"])
    assert page.status_code == 200


def test_aalt_down_is_a_plain_message_and_nothing_is_kept(aalt):
    aalt.fake.pages.pop(KB + "/bKB27no477dorses/index.htm")
    r = login(aalt).get("/aalt/go", params={"c": "KB27/477 m. 58d"})
    assert r.status_code == 502 and "AALT did not answer" in r.text
    assert aalt.app.state.aalt.store.load_index("KB27", "477") is None


def test_a_confirmation_needs_the_header_and_is_kept(aalt):
    login(aalt).get("/aalt/go", params={"c": "KB 27/477, rot. 58d"})
    body = {"series": "KB27", "piece": "477", "side": "d", "section": "",
            "membrane": 58, "frame": "IMG_0298"}
    assert aalt.post("/aalt/api/confirm", json=body).status_code == 403
    r = aalt.post("/aalt/api/confirm", json=body, headers={"X-AALT": "1"})
    assert r.status_code == 200 and private(r)
    after = aalt.get("/aalt/go", params={"c": "KB 27/477, rot. 58d"}, follow_redirects=False)
    assert "frame=IMG_0298" in after.headers["location"]
    assert "IMG_0298" in aalt.get("/aalt/export.csv").text


def test_a_confirmation_of_a_frame_not_in_the_roll_is_refused(aalt):
    login(aalt).get("/aalt/go", params={"c": "KB 27/477, rot. 58d"})
    r = aalt.post("/aalt/api/confirm", headers={"X-AALT": "1"},
                  json={"series": "KB27", "piece": "477", "side": "d", "membrane": 58,
                        "frame": "IMG_9999"})
    assert r.status_code == 400


def test_robots_refuses_aalt(aalt):
    assert "Disallow: /aalt" in aalt.get("/robots.txt").text


def test_nothing_was_asked_of_aalt_twice(aalt):
    login(aalt).get("/aalt/go", params={"c": "KB 27/477, rot. 58d"})
    aalt.get("/aalt/go", params={"c": "KB 27/477, rot. 50d"})
    pages = [u for u in aalt.fake.asked if u.endswith((".htm", "/"))]
    assert len(pages) == len(set(pages))
