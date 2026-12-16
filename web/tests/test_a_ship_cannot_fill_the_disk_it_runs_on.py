"""The tool that ships the corpus is also the thing that fills the disk.

Every run of `scripts/ship_corpus.sh` leaves a 5.5 GB `.bak.<stamp>` behind
and removes nothing, and the transfer needs another 5.5 GB for `.new` before
the swap. On 25 September one ship took /srv from 73% to 79% with four
backups standing. A full disk is not a failed ship: it is SQLite unable to
write, on the machine serving readers.

Two properties, and the SECOND is the one that rots quietly:

- the script refuses before transferring unless free space clears a multiple
  of the corpus; and
- that check runs FIRST. It costs one ssh and decides whether the next
  twenty minutes of integrity checking are worth spending. A correct gate
  placed after the expensive ones still wastes the twenty minutes, and
  nothing about the output would tell anyone.
"""
from __future__ import annotations

import os
import re

import pytest

SCRIPT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "scripts", "ship_corpus.sh")


@pytest.fixture(scope="module")
def script():
    with open(SCRIPT, encoding="utf-8") as f:
        return f.read()


def test_there_is_a_free_space_gate(script):
    assert "df -kP" in script, "nothing reads free space on the far end"
    assert re.search(r'\bFREE\b.*-lt.*\bNEED\b', script), (
        "free space is read but never compared")


def test_the_gate_asks_for_more_than_one_copy(script):
    """One copy exactly would pass at the byte that leaves nothing over for
    the running site's journal."""
    m = re.search(r"FREE_FACTOR:-(\d+)", script)
    assert m, "the multiple is not written down anywhere a reader can find"
    assert int(m.group(1)) >= 2, (
        f"the gate asks for {m.group(1)}x the corpus; one copy is for `.new`"
        " and the rest is the headroom that keeps the site writable")


def test_the_gate_runs_before_anything_expensive(script):
    """The ordering guard. `say "N. ..."` is how this script announces each
    step, so the numbered banners are the order."""
    steps = re.findall(r'^say "(\d+[a-z]?)\. ([^"]+)"', script, re.M)
    assert steps, "the script no longer announces its steps"
    labels = [s[1] for s in steps]
    room = next((i for i, l in enumerate(labels) if "room on" in l), None)
    assert room is not None, "the free-space step is not announced at all"
    assert room == 0, (
        "the free-space check is step "
        f"{room + 1} of {len(labels)}, behind {labels[:room]}."
        " It costs one ssh and decides whether the rest is worth doing.")


def test_the_gate_names_the_backups_rather_than_removing_one(script):
    """Each `.bak` is the only copy of that build. The script must report,
    never delete: `rm` inside the gate would be this tool quietly destroying
    the thing it exists to protect."""
    start = script.index("0. room on")
    end = script.index('say "1.')
    gate = script[start:end]
    assert "bak" in gate, "the gate does not mention the backups at all"
    # the suggestion printed to the operator is not a deletion; strip the
    # message this gate dies with before looking for one it performs
    advice = re.sub(r'die "(?:[^"\\]|\\.)*"', "", gate, flags=re.S)
    assert not re.search(r"\brm\b", advice), (
        "the gate deletes a backup; removing one is the owner's call")


def test_the_refusal_says_what_to_do_about_it(script):
    start = script.index("0. room on")
    end = script.index('say "1.')
    gate = script[start:end]
    assert "your call" in gate or "rm -f" in gate, (
        "the gate stops without telling anyone how to get past it")
