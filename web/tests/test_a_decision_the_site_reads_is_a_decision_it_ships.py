"""Every curated file web/ reads at request time must be in the deploy.

`scripts/deploy.sh` excludes `data/` -- it has to, the corpora beside these
files are gigabytes -- and three files the running site consults live
under it:

    web/offices.py   etl.offices.TITLE_MERGES_CSV      folds "Earl of Win"
    web/people.py    etl.personsplit.PERSON_SPLITS_CSV splits pooled people
    web/places.py    etl.placeaudit.DECISIONS_CSV      settles place merges

On 2026-09-26 that cost a whole fix. `/person/hugh-le-despenser` listed
"Earl of Win" and "Earl of Winchester" as two separate offices; the fold
was written, tested, committed and deployed, and readers went on seeing
both, because the origin's title_merges.csv was 44,440 bytes where the
repo's was 52,169 and that pair was in the difference. Code shipped, the
decision it consults did not, and nothing anywhere said so: a merge that
never arrived looks exactly like a merge nobody has made.

So the rule is structural rather than remembered. Anything web/ imports
from etl that names a file must be a file deploy.sh carries.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent.parent
DEPLOY = REPO / "scripts" / "deploy.sh"


def _runtime_csv_constants() -> dict[str, Path]:
    """Every *_CSV the web package imports from etl, resolved to a path."""
    import importlib
    found: dict[str, Path] = {}
    for py in sorted((REPO / "web").rglob("*.py")):
        if "tests" in py.parts:
            continue
        # Indented too: web/places.py imports DECISIONS_CSV inside the
        # function that uses it, and an anchored ^from would miss it.
        for mod, names in re.findall(
                r"^\s*from (etl[\w.]*) import ([^\n(]+)$", py.read_text(), re.M):
            for name in (n.strip() for n in names.split(",")):
                if not name.endswith("_CSV"):
                    continue
                value = getattr(importlib.import_module(mod), name, None)
                if value:
                    found[f"{mod}.{name}"] = Path(str(value))
    return found


def test_the_latin_heads_ship_with_the_code():
    """The scan above finds files named by a *_CSV constant. The Latin heads
    reach web/ as a set (etl.nameparts.LATIN_SURNAME_HEADS), read from
    etl.latinheads.OUT when the code loads, so the scan cannot see them; and
    since 2026-11-07 the whole-name table is read only where those heads are
    the ones it was written from. A stale copy on the origin costs every
    worker the 3.7 to 5.5 s the table exists to save."""
    from etl import latinheads
    rel = Path(latinheads.OUT).resolve().relative_to(REPO.resolve())
    text = DEPLOY.read_text()
    assert str(rel) in text.split("CURATED=(", 1)[1].split(")", 1)[0], (
        f"{rel} is not in deploy.sh's CURATED list")


def test_the_web_package_reads_at_least_the_three_known_files():
    """If this drops to nothing the scan has broken and the real test
    below would pass by finding no work to do."""
    got = _runtime_csv_constants()
    assert len(got) >= 3, f"expected the curated decision files, found {got}"


@pytest.mark.parametrize("const", sorted(_runtime_csv_constants()))
def test_a_file_the_site_reads_is_a_file_the_deploy_ships(const):
    path = _runtime_csv_constants()[const]
    # Three constants, three conventions: an absolute os.path.join(ROOT,..),
    # a bare relative string, and a join on a module OUT_DIR. Normalise
    # rather than skip -- a skip here is how a file goes unshipped.
    if not path.is_absolute():
        path = REPO / path
    try:
        rel = path.resolve().relative_to(REPO.resolve())
    except ValueError:
        pytest.fail(f"{const} resolves outside the repo: {path}")
    text = DEPLOY.read_text()
    if not str(rel).startswith("data/"):
        return                      # outside data/, the main rsync carries it
    assert str(rel) in text, (
        f"{const} resolves to {rel}, which web/ reads on every request, and"
        " scripts/deploy.sh neither ships it nor mentions it. It excludes"
        " data/, so this file stops at the laptop and the site runs on"
        " whatever stale copy the last corpus ship happened to leave.")


def _web_defined_data_files() -> dict[str, str]:
    """Every *_CSV a web module defines itself, a bare name under data/aalt/.
    The scan above sees only names imported from etl, and on 2026-11-09 three
    files web/ reads went past it unshipped: web/hands.py's volume_hands.csv
    (absent on the origin) and web/houses.py's two house files (current there
    only because an August copy left them)."""
    found = {}
    for py in sorted((REPO / "web").rglob("*.py")):
        if "tests" in py.parts:
            continue
        for name, value in re.findall(
                r'^([A-Z][A-Z_]*_CSV)\s*=\s*"([^"/]+\.csv)"', py.read_text(), re.M):
            found[f"{py.relative_to(REPO)}:{name}"] = value
    return found


def test_the_web_package_names_its_own_files_too():
    """If this drops below the three of 2026-11-09 the scan has broken."""
    assert len(_web_defined_data_files()) >= 3


@pytest.mark.parametrize("const", sorted(_web_defined_data_files()))
def test_a_file_web_names_itself_is_a_file_the_deploy_ships(const):
    rel = f"data/aalt/{_web_defined_data_files()[const]}"
    curated = DEPLOY.read_text().split("CURATED=(", 1)[1].split(")", 1)[0]
    assert rel in curated, (
        f"{const} names {rel}, which web/ reads; scripts/deploy.sh's CURATED"
        " list does not ship it, so the origin keeps whatever copy it has.")
