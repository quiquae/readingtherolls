"""Every state etl.iiif.page_evidence can return is rendered by the template.

THE FAULT THIS GENERALISES

`page_evidence` has returned three states since it was written -- "page",
"volume", "none" -- and its docstring says what each means. entry_profile.html
handled two of them. So 210,336 entries, a third of the corpus, rendered no
route back to their scan at all, with the archive URL sitting unused in the
template's own context, while the front page promised "Each entry links to the
scanned page it was read from, so any word can be checked".

The owner had already named the fix in the complaint: "yeah worst come to
worse just comimt to a scan (eg. see the volume?)".

A function that returns a closed set of states and a template that switches on
them are a contract, and nothing checked that the two halves agreed. This is
that check: the states come out of the module, not a list typed here, so a
fourth state added tomorrow fails until the page knows about it.
"""
import re
from pathlib import Path

import pytest

from etl.iiif import page_evidence

ROOT = Path(__file__).resolve().parent.parent.parent
TEMPLATE = ROOT / "web" / "templates" / "entry_profile.html"

IA_URL = "https://archive.org/details/calendarofcharte01grea"


def _states_the_module_can_return() -> set[str]:
    """Read them off the docstring, which is where they are declared."""
    doc = page_evidence.__doc__ or ""
    found = set(re.findall(r'state "([a-z]+)"', doc))
    assert found, "page_evidence no longer declares its states in its docstring"
    return found


def test_the_module_still_returns_the_states_it_documents():
    """The docstring is the source for the test above it, so it must be true."""
    assert page_evidence("ia", IA_URL, 638)["state"] == "page"
    assert page_evidence("ia", IA_URL, None)["state"] == "volume"
    assert page_evidence("ref", None, None)["state"] == "none"
    assert _states_the_module_can_return() == {"page", "volume", "none"}


@pytest.mark.parametrize("state", sorted(_states_the_module_can_return()))
def test_the_template_renders_this_state(state):
    body = TEMPLATE.read_text()
    assert f"facsimile.state == '{state}'" in body, (
        f"entry_profile.html has no branch for page_evidence state"
        f" {state!r}. A state nothing renders is a page with nothing on it:"
        f" 'volume' was missing and took a third of the corpus's route back"
        f" to its scan with it.")


def test_the_volume_branch_links_the_volume_it_names():
    """A branch that renders no href is the same fault wearing a heading."""
    body = TEMPLATE.read_text()
    block = re.search(r"(?s)facsimile\.state == 'volume' %\}(.*?)\{% endif %\}",
                      body)
    assert block, "no volume branch to check"
    assert "facsimile.volume_url" in block.group(1), (
        "the volume branch does not use facsimile.volume_url, which is the"
        " only address page_evidence gives it")
