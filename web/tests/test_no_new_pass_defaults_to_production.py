"""A pass that writes should not choose the live corpus for you.

WHAT HAPPENED. On 21 September `python3 -m etl.taxonomy` was run with no
arguments, to read its help. It has no `--help`: it takes the first argument
that does not begin with "--" as the database, so `--help` was skipped, the
default was used, and the default was `data/rolls_current.db`, which is a
symlink to the SERVED corpus. It rebuilt the live taxonomy from 6,115 nodes to
131 and the closure from 6,304 rows to 320. /tag/murage and /tag/ireland
returned 404 within the second. It printed a summary and exited 0.

Recovering was possible only because those 6,115 nodes are the printed-index
heads rather than a curated artefact, so `etl.indexheads --apply` rebuilds
them.

WHAT THIS TEST IS. Nineteen modules resolve their database default to the
served corpus. Most are MEANT to run against it: that is what the nightly
pipeline does, and requiring an explicit path everywhere would be noise. The
hazard is the bare invocation, and it is a hazard in proportion to how easily
a module can be run by accident.

So this is a RATCHET over the known nineteen, not a demand that they change.
It fails when a twentieth appears, which is the moment to ask whether that one
needs a default at all. `etl/taxonomy.py` was taken off the list by making its
database required, because it is the one that actually went off.
"""
from __future__ import annotations

import os
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent

# Resolve-their-default-to-the-served-corpus, as of 2026-09-21. etl/taxonomy.py
# is deliberately absent: its database is required now.
KNOWN = {
    "etl/appellations.py", "etl/buildinfo.py", "etl/diversesample.py",
    "etl/editions.py", "etl/entryfact.py", "etl/entrytags.py", "etl/facts.py",
    "etl/frames.py", "etl/identity.py", "etl/indexheads.py", "etl/mentions.py",
    "etl/personconflation.py", "etl/pipeline.py", "etl/succession.py",
    "etl/textclass.py", "etl/urlmap.py", "etl/vocab.py",
    "scripts/ocr_frequent_errors.py", "scripts/tag_corpus.py",
}

_DEFAULT = re.compile(r'default\s*=\s*(?:str\()?["\']?(data/rolls[a-z0-9_./]*\.db)')
_POSITIONAL = re.compile(r'not a\.startswith\("--"\)\),\s*"(data/rolls[a-z0-9_.]*\.db)"')


def _served_paths() -> set:
    out = set()
    for name in ("rolls_current.db", "rolls_public_demo.db"):
        p = ROOT / "data" / name
        if p.exists():
            out.add(os.path.realpath(p))
    return out


def test_no_new_pass_chooses_the_live_corpus_for_you():
    served = _served_paths()
    if not served:
        pytest.skip("no served corpus beside the checker")
    found = set()
    for f in list((ROOT / "etl").rglob("*.py")) + list((ROOT / "scripts").glob("*.py")):
        text = f.read_text(errors="ignore")
        # PROSE IS NOT CODE. etl/cli.py exists to PREVENT this fault and
        # quotes the idiom in its docstring to explain what it replaced; the
        # test beside it quotes the same lines for the same reason. Reading a
        # docstring as a default made the guard accuse the guard, which is
        # how a ratchet acquires an exception list it does not need.
        for _q in (chr(34) * 3, chr(39) * 3):
            text = re.sub("(?s)" + _q + ".*?" + _q, "", text)
        for rx in (_DEFAULT, _POSITIONAL):
            for m in rx.finditer(text):
                if os.path.realpath(ROOT / m.group(1)) in served:
                    found.add(str(f.relative_to(ROOT)))
    surprises = sorted(found - KNOWN)
    assert not surprises, (
        "these passes default their database to the SERVED corpus, so running "
        "one with no arguments rewrites the live site. Give it a required "
        "path, or add it to KNOWN with a reason: " + str(surprises))


def test_the_list_does_not_name_a_pass_that_was_fixed():
    served = _served_paths()
    if not served:
        pytest.skip("no served corpus beside the checker")
    still = set()
    for name in KNOWN:
        f = ROOT / name
        if not f.exists():
            continue
        text = f.read_text(errors="ignore")
        for rx in (_DEFAULT, _POSITIONAL):
            for m in rx.finditer(text):
                if os.path.realpath(ROOT / m.group(1)) in served:
                    still.add(name)
    fixed = sorted(KNOWN - still)
    assert not fixed, (
        "these no longer default to the served corpus; take them off KNOWN so "
        "the list keeps meaning what it says: " + str(fixed))
