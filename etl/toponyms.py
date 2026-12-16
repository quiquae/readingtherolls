"""When a writ says "Segrave", does it mean the place or the family?

`etl.aalt.scan_place_mentions` links an entry to a location whenever the
location's name appears capitalised in the body. That is the right instinct —
a reader wanting everything about Walsingham should find the manor granted and
the church presented to, not only the writs the king happened to date from
there — and it already works: Walsingham is linked in 317 of the 335 entries
that print the word.

But a capitalised word in a medieval writ can be three things, and only one of
them is a place:

    "the manor of Walsingham"        the place
    "John de Segrave"                a man, named FROM a place
    "the church of St. Botolph"      a dedication

The middle one is the danger, because the great baronial families ARE their
places: Segrave, Dacre, Clare, Hungerford, Cobham, Felton. Measured over a
1-in-23 sample of the corpus's 781,815 mention links, the shapes come out:

     9.0%  a surname and nothing else       "Thomas de Cobham"
    16.8%  a place and nothing else         "city of Hereford", "at Boston"
     0.8%  both shapes in the one entry
    73.4%  a bare capitalised name, neither shape

and per name the split is not gradual, it is bimodal:

    Segrave    100% surname of  54     Ireland       2% surname of 495
    Ingham     100% surname of  43     Southampton   2% surname of 174
    Hungerford 100% surname of  30     Yarmouth      4% surname of 103
    Dacre      100% surname of  22     Pontefract    4% surname of  25
    Clare       94% surname of 106     Buckingham    2% surname of  42

So the corpus can be asked, and this asks it — the same question `etl.placewords`
asks about the place COLUMN ("what does this word DO?"), asked about the body.
Not "is this word a place name", which is yes for all of them, but "when this
name is printed in a writ, is it doing the work of a place or the work of a
surname".

WHAT THIS DOES NOT DO. It does not settle the 73.4%. A bare "Walsingham" with
no manor in front of it and no forename behind it is genuinely undecided, and
73% is far too much of the evidence to rule on with a rule this shape. The
verdict here is about the NAME, over all its occurrences, and a caller applies
it to decide whether linking that name at all is safe. Deciding each single
occurrence needs the person layer — whether the words before it resolve to a
person record — and that is a different pass with a different cost.

    python3 -m etl.toponyms --db data/rolls.db
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "aalt", "toponym_names.csv")
COLS = ["name", "kind", "share_surname", "as_surname", "as_place", "linked",
        "examples", "status", "decided_by", "note"]
DECIDED_BY = "etl.toponyms"

# Above this share of its decidable occurrences standing after a forename, the
# name is doing a surname's work and linking it to a place files a family
# under a town. The six clearest sit at 1.00 and nothing legitimate falls
# between them and the middle.
MOSTLY_SURNAME = 0.90
# Below this it is a place and the link is safe. `Ireland` sits at 0.02 over
# 495 observations; `Southampton` at 0.02 over 174.
MOSTLY_PLACE = 0.10
# Under this many decidable occurrences the proportion is noise either way,
# the same reasoning as `etl.latinheads.MIN_ATTESTATIONS` and
# `etl.placewords`. Saying so beats ruling on four sightings.
MIN_OBSERVATIONS = 15

# A personal name in front: a capitalised forename, then the particle the
# calendars use to attach a man to the place he came from. This is the shape
# that makes "Segrave" a family and not a village.
_SURNAME_RE = r"[A-Z][A-Za-z']+\s+(?:de|of|le|la|du)\s+"
# A place in front: the words a writ uses to say it is talking about ground.
# Read from the calendars' own formulae rather than from a gazetteer, because
# what is being tested is the SENTENCE, not the name.
_PLACE_LEADS = ("manor", "church", "town", "vill", "county", "port", "castle",
                "priory", "abbey", "hundred", "parish", "honour", "forest",
                "chapel", "hospital", "borough", "city", "lordship",
                "bailiwick", "rectory", "advowson", "bishopric", "shire",
                "at", "in", "to", "from", "near", "of the town of")


def shapes(text: str, name: str) -> tuple[int, int]:
    """(as_surname, as_place) for one name in one entry's text.

    Counted as OCCURRENCES, not as a yes/no for the entry: a writ that names
    "John de Segrave" three times and "the manor of Segrave" once has said
    both things and the proportion should hear both."""
    esc = re.escape(name)
    surname = len(re.findall(_SURNAME_RE + esc + r"\b", text or ""))
    leads = "|".join(_PLACE_LEADS)
    place = len(re.findall(rf"(?:{leads})\s+(?:of\s+)?(?:the\s+)?{esc}\b",
                           text or "", re.I))
    return surname, place


def observed(conn, every: int = 1) -> dict:
    """name -> {as_surname, as_place, linked, examples}, read from the links
    the mention scan has already made.

    Read from `entry_places` rather than from the whole corpus because that is
    the population the verdict is ABOUT: the question is whether the links
    this pass makes are safe, not whether the word exists somewhere."""
    out: dict = collections.defaultdict(
        lambda: {"as_surname": 0, "as_place": 0, "linked": 0, "examples": []})
    sql = ("SELECT l.canonical_name, e.entry_text FROM entry_places ep"
           " JOIN locations l ON l.id = ep.location_id"
           " JOIN entries e ON e.id = ep.entry_id")
    if every > 1:
        sql += f" WHERE ep.entry_id % {int(every)} = 0"
    for name, text in conn.execute(sql):
        if not name:
            continue
        rec = out[name]
        rec["linked"] += 1
        s, p = shapes(text or "", name)
        rec["as_surname"] += s
        rec["as_place"] += p
        if s and not p and len(rec["examples"]) < 3:
            got = re.search(_SURNAME_RE + re.escape(name) + r"\b", text or "")
            if got:
                rec["examples"].append(got.group(0))
    return out


def classify(share: float, decidable: int) -> str:
    """`surname`, `place`, `both`, or `too-rare-to-say`.

    `both` is not a hedge. Preston and Evesham really are a town and a family
    at once, and the rolls print them both ways; a rule that forced them
    either way would be inventing an answer the corpus has not given — the
    same three-verdict shape `etl.latinheads` and `etl.placewords` report,
    for the same reason."""
    if decidable < MIN_OBSERVATIONS:
        return "too-rare-to-say"
    if share >= MOSTLY_SURNAME:
        return "surname"
    if share <= MOSTLY_PLACE:
        return "place"
    return "both"


def derive(conn, every: int = 1) -> list:
    """Every linked location name, with what it does in the writs."""
    rows = []
    for name, rec in observed(conn, every).items():
        decidable = rec["as_surname"] + rec["as_place"]
        share = rec["as_surname"] / decidable if decidable else 0.0
        rows.append({
            "name": name,
            "kind": classify(share, decidable),
            "share_surname": round(share, 3),
            "as_surname": rec["as_surname"],
            "as_place": rec["as_place"],
            "linked": rec["linked"],
            "examples": " | ".join(rec["examples"][:3]),
            "status": "proposed",
            "decided_by": DECIDED_BY,
            "note": "",
        })
    rows.sort(key=lambda r: (r["kind"], -r["as_surname"] - r["as_place"]))
    return rows


def load(path: str = OUT, kinds=("surname",)) -> set:
    """The names a previous derivation put in these classes.

    `surname` alone is what a mention scan should REFUSE to link, and that is
    the safe default: it withholds the links most likely to file a family
    under a town and leaves everything else alone. Asking for
    `("surname", "both")` is the stricter reading, for a caller who would
    rather lose Preston-the-town than gain Preston-the-family.

    An empty set when the file is missing, and the caller must cope: that
    makes the scan behave exactly as it does today, which is the safe
    failure."""
    if not os.path.exists(path):
        return set()
    with open(path, newline="", encoding="utf-8-sig") as f:
        return {(r.get("name") or "").strip() for r in csv.DictReader(f)
                if r.get("kind") in kinds and r.get("status") != "rejected"
                and (r.get("name") or "").strip()}


def write(rows: list, path: str = OUT) -> int:
    """Keep a curator's verdict: a human who ruled on a name has said
    something a rerun must not undo."""
    from etl.io import upsert_decision_csv
    return upsert_decision_csv(path, COLS, rows, "name")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.toponyms", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/rolls.db")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--every", type=int, default=1,
                    help="sample 1 entry in N (default 1: read them all)")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    from etl.db import connect as db_connect
    conn = db_connect(args.db, readonly=True)
    rows = derive(conn, args.every)
    conn.close()
    n = write(rows, args.out)
    if not args.quiet:
        for kind in ("surname", "both", "place", "too-rare-to-say"):
            named = [r for r in rows if r["kind"] == kind]
            print(f"  {kind:16s} {len(named):5d}  "
                  + ", ".join(r["name"] for r in named[:8]), file=sys.stderr)
    print(f"{len(rows)} names classified, {n} new -> {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
