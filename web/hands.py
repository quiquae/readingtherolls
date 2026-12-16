"""Who made each printed volume, for the volume page.

`scripts/volume_hands.py` writes data/aalt/volume_hands.csv: the copy that was
scanned and its date, the library that scanned it, the people the Internet
Archive's record credits, and who prepared the text and the index as the
volume's preface says. The page shows those facts; the fingerprint columns
stay in the file for research.

Asked for on 9 November 2026, after a fingerprint of the calendars found that
the loudest difference between neighbouring volumes was the scan (warrant
notes on 7.9% of one reading of Henry VI's first years and 53.8% of another),
and nothing on the site said which scan, which copy or which editor a volume
came from.
"""
from __future__ import annotations

import csv
import functools
from pathlib import Path

HANDS_CSV = "volume_hands.csv"
SHOWN = ("copy_date", "scanned_by", "credited_to", "text_by", "index_by")


def hands_path(db_path) -> str:
    """Beside the database first, then beside the code, as /coverage finds its
    inventory: a deployment may ship the app without the working data
    directory."""
    for d in (Path(db_path).resolve().parent,
              Path(__file__).resolve().parent.parent / "data"):
        p = d / "aalt" / HANDS_CSV
        if p.exists():
            return str(p)
    return ""


@functools.lru_cache(maxsize=4)
def _rows(path: str) -> dict:
    if not path:
        return {}
    try:
        with open(path, newline="", encoding="utf-8") as fh:
            return {r["volume_code"]: r for r in csv.DictReader(fh)}
    except (OSError, KeyError, csv.Error):
        return {}


def volume_hands(db_path, code: str) -> dict | None:
    """The shown facts for one volume, or None when the file knows nothing
    about it."""
    row = _rows(hands_path(db_path)).get(code)
    if not row:
        return None
    facts = {k: (row.get(k) or "").strip() for k in SHOWN}
    return facts if any(facts.values()) else None
