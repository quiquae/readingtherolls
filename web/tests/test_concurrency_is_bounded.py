"""A worker may only run so many requests at once.

WHY

Every route on this site is a sync `def`, so Starlette hands each one to a
threadpool thread, and anyio's default pool is FORTY. Nothing limited it.

That is the shape of the out-of-memory kills, and it took a while to see
because it does not look like anything when you go route by route. Measured
against the served corpus, one at a time:

    /search over a 530,460-row filter        34 MB peak
    /family/<key>, first call in a worker    62 MB, then 0.0 MB per call after
    the corpus walk behind /place            25 MB since it was fixed

Nothing there kills an 8 GB box. Forty at once do: 40 x 35 MB is 1.4 GB
arriving in one worker with nothing in the way.

It also explains why the log blamed the wrong routes. The memory watch caught
`peak 461 -> 881 MB serving /search?person=adam-de-holthale&conf=inferred`.
Replayed on its own that request allocates 0.3 MB -- the person has ONE entry.
The 420 MB was the other requests in flight beside it; the one that finished
wore the blame. Chasing the name would have meant optimising a request that
was already free.

BOUNDS, AND NOW ALSO SHEDS. This file used to end: "nobody is refused:
request nine waits for a thread ... 96% of this traffic is crawlers, which do
not mind waiting, and a reader who waits gets a whole page rather than a dead
one." That was measured against traffic this site no longer gets, and on
28 October 2026 it was the reason the site was down.

733 requests arrived in 240 seconds from 730 DISTINCT IP addresses, 532
distinct URLs, 370 /person and 335 /entry: a corpus walk at about three
requests a second against two cores, each page costing a second or more to
build. Nothing was truncated and nobody was refused, exactly as designed --
and the queue grew without bound, so a reader waited behind it and /healthz,
queued with everything else, timed out at 25 seconds asked over 127.0.0.1.

An unbounded queue IS a dead page; it just takes longer to say so. A crawler
that does not mind waiting also does not mind a 503 with a Retry-After, and
that answer costs the box nothing and frees the thread for a reader. So the
bound below stands unchanged -- it is what keeps 40 x 35 MB out of one worker
-- and past twice that bound requests are now refused rather than queued.
Nothing is truncated still: a refusal is a whole answer saying come back,
which is the distinction etl/tests/test_caps_are_backstops.py is about.

See web/app.py's shed_rather_than_queue and web/ratelimit.py.
"""
from __future__ import annotations

import os
import threading
import time

import pytest
from starlette.testclient import TestClient

from web.app import create_app

# Comfortably more requests than any limit under test, fired at once.
STORM = 24


def _probe_app(limit: str | None):
    """An app with one route that reports how many run at the same time."""
    if limit is None:
        os.environ.pop("ROLLS_MAX_CONCURRENCY", None)
    else:
        os.environ["ROLLS_MAX_CONCURRENCY"] = limit
    app = create_app()
    state = {"now": 0, "peak": 0}
    lock = threading.Lock()

    @app.get("/__probe")
    def probe():                                  # sync def, like every route
        with lock:
            state["now"] += 1
            state["peak"] = max(state["peak"], state["now"])
        time.sleep(0.25)          # long enough that the storm really overlaps
        with lock:
            state["now"] -= 1
        return {"ok": True}

    return app, state


def _storm(client: TestClient, n: int = STORM) -> list:
    """Fire n requests at once and return what each one got.

    A storm bigger than the shed ceiling is EXPECTED to contain refusals now,
    so this reports the statuses instead of asserting they are all 200. What
    must never appear is a 5xx that is not the deliberate 503, or an
    exception: those would mean the worker fell over rather than said no.
    """
    got, refusals, errors = [], [], []

    def hit():
        try:
            r = client.get("/__probe")
            got.append(r.status_code)
            if r.status_code == 503:
                refusals.append(dict(r.headers))
        except Exception as e:                    # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=hit) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=120)
    assert not errors, f"requests failed under load: {errors[:3]}"
    assert set(got) <= {200, 503}, f"unexpected statuses under load: {set(got)}"
    _storm.refusals = refusals        # the headers, which only exist mid-storm
    return got


@pytest.mark.parametrize("limit", ["4", "8"])
def test_a_worker_runs_no_more_than_its_limit_at_once(limit):
    """The measurement, not the setting: fire 24 requests at once and count how
    many are actually inside the worker together."""
    app, state = _probe_app(limit)
    with TestClient(app) as client:
        _storm(client)
    assert state["peak"] <= int(limit), (
        f"{state['peak']} requests ran at once against a limit of {limit}. "
        f"The threadpool bound is not being applied, and forty concurrent "
        f"requests is how this site was being killed.")
    assert state["peak"] > 1, (
        "nothing ran in parallel at all, so this test proved nothing; the "
        "probe route or the storm is broken")


def test_the_storm_would_overwhelm_an_unbounded_worker():
    """The other half of the proof. Without the bound, anyio's default lets 24
    requests run together -- which is the fault this guards against, and if
    this test ever stops seeing it the guard above has become meaningless."""
    app, state = _probe_app("40")
    with TestClient(app) as client:
        _storm(client)
    assert state["peak"] > 8, (
        f"only {state['peak']} ran at once with a limit of 40; the storm is "
        f"not big enough to demonstrate anything")


def test_the_default_is_small_enough_for_the_box():
    """Shipped default, applied with no environment set.

    2.67 req/s at ~0.5s each is 1.3 concurrent requests by Little's Law, so the
    default is several times the measured need and still bounded well below
    what an 8 GB box with two workers can hold."""
    app, state = _probe_app(None)
    with TestClient(app) as client:
        _storm(client)
    assert 1 < state["peak"] <= 8, (
        f"the shipped default let {state['peak']} requests run at once")


def test_every_route_is_sync_so_the_threadpool_is_the_real_limit():
    """The premise the bound rests on.

    If routes were `async def` they would run on the event loop and this limit
    would not apply to them. Every route that builds a page is sync, which is
    why the threadpool IS the concurrency of this site -- and why it had to be
    bounded somewhere.

    /healthz is the one deliberate exception and it is `async` for exactly
    this reason, which is why it lives in web/routes/seo.py and not here: a
    liveness check must not be subject to the limit it reports on. See
    test_a_scrape_cannot_cost_the_site_its_readers.py."""
    import inspect
    import web.app as app_mod
    src = inspect.getsource(app_mod.create_app)
    assert "async def " in src, "expected the middleware to be async"
    # the route decorators are followed by plain `def`, never `async def`
    for decorator in ("@app.get(", "@app.post("):
        idx = 0
        while True:
            idx = src.find(decorator, idx)
            if idx < 0:
                break
            tail = src[idx:idx + 400]
            handler = tail[tail.index("\n") + 1:]
            assert not handler.lstrip().startswith("async def"), (
                "a route became `async def`; it no longer passes through the "
                "threadpool, so ROLLS_MAX_CONCURRENCY does not bound it and "
                "its blocking SQLite calls now stall the whole worker")
            idx += len(decorator)


def test_a_storm_inside_the_ceiling_is_never_refused():
    """The promise that makes shedding acceptable.

    Without this the tests above pass just as well against a middleware that
    refuses everything: they only assert that no MORE than the limit runs at
    once, and nothing runs at once if nothing is admitted. A reader arriving
    while the site is quiet must be served, and that is the whole claim the
    in-flight ceiling rests on -- it fires when the box is full, and never
    when it is not.
    """
    app, _ = _probe_app("8")                 # ceiling is twice this: 16
    with TestClient(app) as client:
        got = _storm(client, n=12)
    assert got.count(503) == 0, (
        f"{got.count(503)} of 12 refused with 16 slots free; the shed is "
        f"firing on an idle box and every reader meets it")
    assert got.count(200) == 12


def test_a_storm_past_the_ceiling_waits_rather_than_being_refused():
    """A burst is not an overload, and conflating them broke production.

    24 requests against 4 slots drains in a moment, so all 24 can be
    served. What is bounded is the WAIT, so a refusal needs demand that
    outlasts it -- tested under sustained load in
    test_a_scrape_cannot_cost_the_site_its_readers.py.
    """
    app, _ = _probe_app("2")                 # 4 slots, storm of 24
    with TestClient(app) as client:
        got = _storm(client)
    assert got.count(200) == STORM, (
        f"a burst that fits inside the wait was refused: {got.count(503)} "
        f"of {STORM} turned away")
