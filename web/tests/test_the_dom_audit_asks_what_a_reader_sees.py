"""The DOM audit asks what a reader can see, in both states a reader reaches.

On 2026-11-10 the full design review's audit reported 19 small targets on five
page-widths, every one inside a shut <details>: Chrome reports boxes for a
closed fold's contents, laid over what follows it, and checkVisibility() says
false. The audit asked only the box, and counted 219 of 364 controls on a
person page that no reader can see (`docs/review/2026-11-10-a-box-is-not-a-sight.md`).
It is `scripts/dom_audit.py` now. It needs Chrome, so this file reads its
source and calls the parts that do not, and is no substitute for running it.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from scripts import dom_audit  # noqa: E402

SOURCE = (REPO / "scripts" / "dom_audit.py").read_text(encoding="utf-8")


def test_every_element_is_asked_check_visibility_beside_its_box():
    assert re.search(r"const vis = el => boxed\(el\) && el\.checkVisibility\(\);",
                     dom_audit.AUDIT), "the visibility test must ask checkVisibility()"
    # every check filters by `vis`; only the phantom count asks the box alone
    assert ".filter(boxed)" not in dom_audit.AUDIT
    assert dom_audit.AUDIT.count("!el.checkVisibility()") == 1


def test_a_target_is_placed_by_what_its_scroll_boxes_show():
    # checkVisibility() says true for rows scrolled out of an `overflow: auto`
    # box: /itinerary's journey rows at 390, 104 of 109, met the help "?"
    js = dom_audit.AUDIT
    assert "const shown = el =>" in js
    assert "const small = !!s &&" in js, "a target its boxes show none of is not small, but clipped"
    assert "if (!s2 ||" in js, "a clipped target meets nothing"
    assert "const cx = (s.left + s.right) / 2" in js, "a target is placed by its shown part"
    assert "if (pos === 'absolute' && cs.position === 'static') continue;" in js
    assert "if (pos === 'fixed') break;" in js
    # a target its boxes show none of is no rectangle at all
    assert "return rt > l && b > t ? {left: l, top: t, right: rt, bottom: b} : null; };" in js


def test_a_control_no_reader_reaches_is_not_asked():
    # the report form's spam trap: aria-hidden, and out of the Tab order
    js = dom_audit.AUDIT
    assert ("const unreached = el => !!el.closest('[aria-hidden=\"true\"]') && el.tabIndex < 0;"
            in js)
    assert "const ctrls = all.filter(el => vis(el) && !unreached(el));" in js


def test_every_page_is_asked_again_with_every_fold_open():
    assert "d.open = true" in dom_audit.OPEN_FOLDS
    body = SOURCE[SOURCE.index("def main()"):]
    shut = body.index('row["shut"] = d.execute_script(AUDIT)')
    opened = body.index('row["opened"] = d.execute_script(OPEN_FOLDS)')
    open_ = body.index('row["open"] = d.execute_script(AUDIT)')
    assert shut < opened < open_


def test_a_phone_width_is_emulated_not_asked_of_a_window():
    # headless Chrome lays a window under 500px out at 500
    assert "Emulation.setDeviceMetricsOverride" in SOURCE
    assert "set_window_size" not in SOURCE


def test_base_has_no_default(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["dom_audit.py"])
    with pytest.raises(SystemExit) as raised:
        dom_audit.main()
    assert raised.value.code == 2


def _clean(**over):
    state = {"small": [], "lowc": [], "noname": [], "tiny": [], "heads": [],
             "noalt": [], "plainlinks": [], "h1": 1, "sideways": 0, "width": 390,
             "asked": {"text": 40, "controls": 12, "headings": 3, "images": 0, "links": 5}}
    state.update(over)
    return state


def test_a_clean_measurement_holds_no_fault():
    assert dom_audit.judge(_clean()) == []
    assert dom_audit.asked_nothing(_clean(), 390) == []


def test_each_fault_is_named_with_its_examples():
    found = dict(dom_audit.judge(_clean(small=[["p > span", 12.0, "x"]], h1=2, sideways=31)))
    assert found["text under 14px"] == [["p > span", 12.0, "x"]]
    assert found["pages without exactly one h1"] == ["2 h1"]
    assert found["a page wider than its viewport"] == ["31px"]


def test_a_measurement_that_saw_nothing_says_so():
    state = _clean(asked={"text": 40, "controls": 0, "headings": 0, "images": 0, "links": 0})
    assert dom_audit.asked_nothing(state, 390) == ["no controls asked", "no headings asked"]


def test_a_page_laid_out_at_another_width_is_no_measurement_of_this_one():
    assert dom_audit.asked_nothing(_clean(width=500), 390) == ["laid out at 500px, not 390px"]


def _totals(**over):
    base = {"text": 10, "controls": 5, "headings": 2, "images": 0, "links": 3}
    return {"shut": {**base, **over}, "open": {**base, **over}}


def test_a_run_whose_check_saw_nothing_fails():
    assert dom_audit.judged_nothing(_totals(), 25, [{"pass": True}], ["/l"]) == []
    out = dom_audit.judged_nothing(_totals(links=0), 25, [{"pass": True}], ["/l"])
    assert out == ["body links with no underline: no links asked on any page, "
                   "so this judged nothing"]
    assert dom_audit.judged_nothing(_totals(), 0, [], ["/l"]) == [
        "the Tab walk focused nothing on any page", "no way back was followed"]


def test_no_image_on_any_page_is_reported_and_not_failed():
    # on 2026-11-10 one page of 47 showed an <img> as loaded, three with the
    # folds open: a run over a few pages can rightly see none
    assert "images" in dom_audit.MAY_SEE_NONE
    assert dom_audit.judged_nothing(_totals(images=0), 25, [], []) == []


class _Growing:
    """A page that adds elements for a while after load, then stops."""
    def __init__(self, counts):
        self.counts, self.asked = list(counts), 0

    def execute_script(self, js):
        self.asked += 1
        return self.counts[min(self.asked, len(self.counts)) - 1]


def test_a_page_is_read_once_it_has_stopped_growing(monkeypatch):
    # the first full run read /itinerary at 1280 with half its headings
    monkeypatch.setattr(dom_audit.time, "sleep", lambda s: None)
    page = _Growing([100, 180, 260, 296, 296])
    dom_audit.settle(page, 0)
    assert page.asked == 5, "it stops at the first second with no new element"
