"""The limits that ask about the server, not the caller.

On 28 October 2026 readingtherolls.com was unreachable. Measured on the
origin: 733 requests in 240 s from 730 distinct IPs, and over a longer
window **5,908 distinct addresses in 25 minutes, each making exactly two
requests** -- a residential-proxy botnet, scattered across a dozen
countries, walking /person and /entry. Load 7.63 on 2 cores with memory
almost untouched. Asked over 127.0.0.1, /healthz timed out at 25 s.

Three faults, and the third one this file exists for.

ONE. Every rate limit keys on the client IP, so each asks "has this
address been here too often" of a caller that never reuses an address.
Blind by construction, not a number set too generously.

TWO. /healthz was a sync `def` that opened the corpus, so it queued in the
threadpool behind every page build ahead of it. Nothing could tell a busy
origin from a dead one, which is why every outage here is found by the
owner before it is found by a check.

THREE, AND IT REACHED PRODUCTION. The first fix refused anything arriving
while the in-flight count was at its ceiling. Every test passed, because
an idle test box never reaches the ceiling. Under the botnet the count sat
there continuously, the rule refused 100% of arrivals, deploy.sh's own
verification returned 47 pages NOT-200, and it was rolled back. A cap
tested only against a burst is not tested: a burst drains, sustained
demand does not, and that is exactly the case where a limiter either sheds
the excess or sheds everyone.
"""
import inspect
import threading
import time

import pytest
from starlette.testclient import TestClient

from web.app import create_app


def _app(monkeypatch, db_path, **env):
    monkeypatch.setenv("ROLLS_DB", str(db_path))
    monkeypatch.setenv("APP_SECRET", "test-secret-value-for-the-suite")
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return create_app()


def _under_sustained_load(client, path="/__slow", workers=12, settle=1.0):
    """Hold the site over its ceiling and keep it there, as a botnet does.

    Returns a stop callable. The distinction from a storm matters: a storm
    drains and the box recovers, so a limiter that refuses everyone looks
    fine once the dust settles. This never lets it settle.
    """
    stop = threading.Event()

    def flood():
        while not stop.is_set():
            try:
                client.get(path)
            except Exception:                      # noqa: BLE001
                pass

    threads = [threading.Thread(target=flood, daemon=True) for _ in range(workers)]
    for t in threads:
        t.start()
    time.sleep(settle)

    def done():
        stop.set()
        for t in threads:
            t.join(timeout=10)
    return done


@pytest.fixture
def overloaded(db_path, monkeypatch):
    """A site held permanently past its capacity, with a slow route to do it."""
    app = _app(monkeypatch, db_path, ROLLS_MAX_CONCURRENCY="2")   # 4 slots

    @app.get("/__slow")
    def slow():                                    # sync, like every real route
        time.sleep(0.05)
        return {"ok": True}

    with TestClient(app, raise_server_exceptions=False) as client:
        stop = _under_sustained_load(client)
        try:
            yield client
        finally:
            stop()


def test_a_reader_is_still_served_while_the_site_is_overloaded(overloaded):
    """The regression that reached production.

    Some refusals are correct here -- capacity is finite. A refusal rate of
    100% is the bug.
    """
    got = [overloaded.get("/about").status_code for _ in range(12)]
    assert got.count(200) > 0, (
        f"a reader got nothing but refusals while the site was overloaded "
        f"({got}); the limiter is shedding everyone, not the excess")


def test_the_liveness_check_answers_while_the_site_is_overloaded(overloaded):
    """The route whose whole job is to say the site is up must not be
    subject to the limit it reports on."""
    r = overloaded.get("/healthz")
    assert r.status_code == 200, "a saturated site could not say it was alive"
    assert r.json()["status"] == "ok"


def test_static_files_are_not_rationed(overloaded):
    """Refusing them only breaks the pages that did get through."""
    assert overloaded.get("/static/app.css").status_code in (200, 304, 404)


def test_the_liveness_check_never_waits_for_a_threadpool_slot():
    """Structural, because the behavioural tests above can only prove the
    exemption and not the threadpool the real outage queued on. A sync
    `def` route runs in the threadpool, behind whatever is ahead of it; an
    `async def` runs on the event loop and load cannot make it wait."""
    route = next(r for r in create_app().routes
                 if getattr(r, "path", "") == "/healthz")
    assert inspect.iscoroutinefunction(route.endpoint), (
        "/healthz is a sync def again, so it queues behind the page builds "
        "it exists to report on")


def test_nothing_is_refused_when_the_site_is_quiet(db_path, monkeypatch):
    """The promise that makes shedding acceptable at all, and the one the
    production regression broke: a reader arriving at a quiet moment is
    never turned away."""
    with TestClient(_app(monkeypatch, db_path), raise_server_exceptions=False) as c:
        got = [c.get("/about").status_code for _ in range(30)]
    assert got.count(200) == 30, f"refused on an idle box: {got}"


def test_a_refusal_says_when_to_come_back_and_is_never_cached(db_path, monkeypatch):
    """HTML here carries s-maxage=604800. A 503 cached for a week would
    turn a two-minute load spike into a seven-day outage that looks like a
    working site -- the same shape of error as a cache serving a dead
    origin, which is what hid the outage this file is about."""
    app = _app(monkeypatch, db_path,
               ROLLS_MAX_CONCURRENCY="1", ROLLS_MAX_WAIT_SECONDS="0.01")

    @app.get("/__slow")
    def slow():
        time.sleep(0.05)
        return {"ok": True}

    refusals = []
    with TestClient(app, raise_server_exceptions=False) as client:
        stop = _under_sustained_load(client, workers=8, settle=0.3)
        try:
            for _ in range(40):
                r = client.get("/about")
                if r.status_code == 503:
                    refusals.append(r)
                    break
        finally:
            stop()

    assert refusals, "a 0.01s wait under load refused nothing"
    r = refusals[0]
    assert int(r.headers["retry-after"]) >= 1, (
        "a 503 with no Retry-After reads as a fault, and a crawler meeting "
        "a run of them drops the address instead of slowing down")
    assert "no-store" in r.headers.get("cache-control", "")
