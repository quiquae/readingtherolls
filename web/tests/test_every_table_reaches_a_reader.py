"""A table nothing reads is work nobody can see.

THE PATTERN THIS EXISTS TO STOP

Six separate faults found on 20 September 2026 were the same fault:

  * `entry_text_class` held 2,428 correct classifications and search never
    read the column, so all ten top results for `Sackville` were a
    publisher's advertisements, which is the exact case the classifier's own
    docstring was written about.
  * `offices.also_known_as` held 1,682 recorded OCR variants and
    office_resolver never read it, so a person held both "Earl of Winchestef"
    and "Earl of Winchester".
  * `index_head_repairs.csv` held 248 repairs and nothing folded them, so the
    tag was still called `treland` on 2,727 entries.
  * Page images and TSV were cached for 19 volumes and never swapped in, so
    57,793 entries have no page reference.
  * `entry_tag.confidence` would have been silently deleted by the next
    `indexheads --apply`.
  * A repair's `confirmed` status was never read; only `rejected` was.

None of them errored. Each was correct work that reached no reader, and each
was found by accident. That is a structural absence, not six mistakes, and the
absence is that nothing asks "is anything reading this?".

WHAT THIS TEST DOES

It is a RATCHET, not a clean bill of health. Fourteen tables holding 2.2
million rows are read by nothing in web/ today, and they are listed below with
what is known about each. The test fails when a FIFTEENTH appears. Fixing the
backlog is separate work; stopping the bleeding is this.

Removing a name from KNOWN_UNREAD is how you record that it now has a reader.
Adding one is how you record a deliberate decision, and it needs a reason.
"""
from __future__ import annotations

import re
import sqlite3
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
WEB = ROOT / "web"

# Read by nothing in web/ as of 2026-09-20, with what is known about each.
# A reason is not an excuse: several of these are real work sitting unused.
KNOWN_UNREAD = {
    "person_assertions": "1,473,868 rows built by four ETL modules. The single"
                         " largest unread artifact in the corpus.",
    "entry_title_holders": "181,278 rows. Offices per entry; the person page"
                           " builds its own instead.",
    "printed_index_variants": "116,225 rows. Spelling variants of index heads,"
                              " written by 14 modules, shown nowhere.",
    "entry_backrefs": "109,317 rows.",
    "entry_rereadings": "92,327 rows. Which entries are second scans of a page"
                        " already held.",
    "person_epithets": "38,901 rows.",
    "name_suspicion": "33,184 rows.",
    "term_identity": "17,544 rows.",
    "index_names": "11,630 rows.",
    "office_grants": "10,004 rows. Grants of office parsed out of entry text.",
    "person_name_doubt": "1,263 rows.",
    "facet_counts": "231 rows. A build-time cache.",
    "index_editions": "132 rows. Bibliography of the printed indexes.",
    "pipeline_runs": "5 rows. Build telemetry, legitimately internal.",
}

# Shadow tables of FTS5 and the trigram index. Not artifacts of this project.
_SHADOW = re.compile(r"_(fts|trgm)(_(config|data|docsize|idx|content))?$")


def _corpus() -> Path | None:
    for p in (ROOT / "data" / "rolls_public_demo.db", ROOT / "data" / "rolls.db"):
        if p.exists():
            return p
    return None


def _identifiers_web_uses() -> set:
    """Every identifier the SERVED code mentions, templates included.

    web/tests is excluded, and must be: this file names all fourteen tables in
    KNOWN_UNREAD, so counting itself would report every one of them as read
    and the ratchet would hold nothing.
    """
    files = [str(p) for p in WEB.rglob("*")
             if p.suffix in (".py", ".html") and "tests" not in p.parts]
    if not files:
        return set()
    out = subprocess.run(["grep", "-rho", "-E", "[a-z_]{3,}"] + files,
                         capture_output=True, text=True).stdout
    return set(out.split())


def test_no_new_table_goes_unread():
    db = _corpus()
    if db is None:
        pytest.skip("no corpus beside the checker")
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
        " AND name NOT LIKE 'sqlite_%'")]
    conn.close()
    tables = [t for t in tables if not _SHADOW.search(t)]
    assert len(tables) > 20, "that is not the served corpus"

    named = _identifiers_web_uses()

    unread = {t for t in tables if t not in named}
    surprises = sorted(unread - set(KNOWN_UNREAD))
    assert not surprises, (
        "these corpus tables are read by nothing in web/, and are not in "
        "KNOWN_UNREAD. Either give them a reader or record them there with a "
        "reason. A table nothing reads is work nobody can see: "
        f"{surprises}")


def test_the_backlog_list_is_not_stale():
    """A name in KNOWN_UNREAD that now HAS a reader should be removed, so the
    list keeps meaning what it says."""
    db = _corpus()
    if db is None:
        pytest.skip("no corpus beside the checker")
    named = _identifiers_web_uses()
    now_read = sorted(t for t in KNOWN_UNREAD if t in named)
    assert not now_read, (
        "these are listed as unread but web/ now names them. Remove them from "
        f"KNOWN_UNREAD: {now_read}")
