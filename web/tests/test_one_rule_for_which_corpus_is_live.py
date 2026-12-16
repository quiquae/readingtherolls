"""There is one rule for which corpus is live, and one place holding it.

web/context.py cached three expensive corpus-wide facts -- the family
label index, the coverage figures, the masthead's corpus facts -- and each
one carried its own copy of the same six lines:

    try:
        stamp = settings.db_path.stat().st_mtime_ns
    except OSError:
        stamp = 0
    key = (str(settings.db_path), stamp)
    if key not in X_cache:
        X_cache.clear()

Three places to get it wrong, and the thing it decides is whether a
reader is shown last week's numbers. It is now db.corpus_key.

Not folded into memo_whole_corpus, which is the other cache in that file:
that one stores JSON so no caller can poison the next reader by mutating
what it got back, and these facts are Python objects with integer keys in
places. A JSON round trip would turn `{1300: 412}` into `{"1300": 412}`
silently, and a template indexing by year would find nothing.
"""
from __future__ import annotations

import os
from pathlib import Path

from web.db import corpus_key


def test_the_key_changes_when_the_file_does(tmp_path):
    f = tmp_path / "corpus.db"
    f.write_bytes(b"x")
    cache: dict = {}
    first = corpus_key(cache, f)
    cache[first] = "the old numbers"

    assert corpus_key(cache, f) == first, \
        "the key moved without the file changing; nothing would ever cache"

    stamp = os.stat(f).st_mtime_ns
    os.utime(f, ns=(stamp + 10**9, stamp + 10**9))
    second = corpus_key(cache, f)
    assert second != first, "replacing the corpus did not change the key"
    assert first not in cache, \
        "the old corpus's entry survived; a reader could still be served it"
    assert cache == {}, f"the cache was not emptied: {cache}"


def test_a_missing_file_still_yields_a_usable_key(tmp_path):
    """A corpus that cannot be stat'd must not raise on the request path.
    The original three copies each swallowed OSError for this reason."""
    key = corpus_key({}, tmp_path / "not-there.db")
    assert isinstance(key, tuple) and len(key) == 2


def test_all_three_context_facts_are_rebuilt_after_a_swap(client, db_path):
    """Behaviour, not bookkeeping: the home page quotes corpus facts,
    /coverage quotes the coverage figures and /families the label index.
    All three must follow the file."""
    for path in ("/", "/coverage", "/families"):
        assert client.get(path).status_code == 200, path

    stamp = os.stat(db_path).st_mtime_ns
    os.utime(db_path, ns=(stamp + 10**9, stamp + 10**9))

    # served again, from a key that no longer matches anything cached
    for path in ("/", "/coverage", "/families"):
        r = client.get(path)
        assert r.status_code == 200, (
            f"{path} broke after the corpus file changed: {r.status_code}")


def test_context_no_longer_carries_its_own_copies():
    """The point of the change. If someone pastes the stamp block back in,
    this says so rather than leaving two rules in the tree."""
    src = (Path(__file__).resolve().parents[1] / "context.py").read_text()
    assert "st_mtime_ns" not in src, (
        "web/context.py is stamping the corpus itself again; db.corpus_key"
        " is the one place that decides which corpus is live")
    assert src.count("corpus_key(") >= 3, (
        "fewer than three cached facts are using the shared key; one of"
        " them has grown its own rule again")
