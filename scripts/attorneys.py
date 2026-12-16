"""Who people trusted with their affairs while they were away: attorney nominations.

On 9 November 2026 the owner asked for both papers in
`docs/NETWORK_PAPER_2026-11-09.md`. The second needs ties of trust, and the
most regular formula the calendars hold for one is the attorney nomination:
"X, going beyond the seas, has letters nominating A and B his attorneys for
one year" (Patent Rolls, about 6,400 canonical entries). Each names the one
who left and the people trusted to act for them, often with a place ("Richard
Brun of Bereford"), an office ("vicar of Swerdes") or a relation ("his fellow
canon"). This reads every nomination, read-only, and counts:

1. the ties, principal to attorney;
2. why the principal was away, and where the attorneys act;
3. who the attorneys were to the principal, where the calendar says;
4. attorneys acting for three or more principals in one decade, by decade
   (the professional attorney, if there was one);
5. places: principal and attorney each resolved to one gazetteer place, the
   share in the same county, and the distance between them.

A name is matched as written, within a decade, so two men of one name in one
decade count as one. Read-only. `--csv OUT` writes the ties; `--examples N`
prints N random ties with their sentence to stderr, for checking by eye.

Usage:
    python3 -m scripts.attorneys <served.db> [--json OUT] [--csv OUT] [--examples N]
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import re
import statistics
import sys
from collections import Counter, defaultdict

from etl.canonical import canonical_sql
from etl.db import connect
from etl.geofill import km_between
from etl.locations import location_match_key

_NOMINATE = re.compile(
    r"nominating\s+(?P<attys>.{3,300}?)\s+(?:as\s+)?(?P<pron>his|her|their|its)"
    r"\s+(?:general\s+|special\s+)?attorneys?\b(?P<rest>[^.;]{0,120})",
    re.I | re.S)
# Not after "St." (St. Thomas), "co." (co. Kent) or an initial ("R. bishop").
_SENTENCE_START = re.compile(r"(?:^|(?<!St)(?<!co)(?<! [A-Z])[.;]\s+)(?=[A-Z])")
_LEAD = re.compile(
    r"^(?:Protection[^,]*?\bfor|Letters\s+for|The\s+like\s+for|Like\s+letters\s+for"
    r"|Simple\s+protection[^,]*?\bfor)\s+", re.I)
_PRONOUN_START = re.compile(r"^(?:He|She|They|The\s+same)\b", re.I)
# The warrant note of the act before ("By K.", "By p.s.") is not a name.
_WARRANT = re.compile(r"^(?:By\s+(?:K|C|p\.\s?s|the\s+king|bill|writ)[^.]{0,40}\.\s*)+")
# "Walter, bishop of Coventry" is the bishop: keep a title that follows the name.
_TITLE = re.compile(
    r"^(bishop|archbishop|earl|countess|duke|duchess|abbot|abbess|prior|prioress"
    r"|dean|keeper|parson|vicar|rector|knight|clerk|canon|prebendary|lord|lady"
    r"|master|precentor|treasurer|archdeacon|chaplain)\b", re.I)
_FOR_NAME = re.compile(r"\bfor\s+([A-Z][^,;.]{2,80}?),")

REASONS = [
    ("stays in England", re.compile(r"staying\s+in\s+England", re.I)),
    ("Ireland", re.compile(r"\bIreland\b", re.I)),
    ("pilgrimage", re.compile(r"pilgrimage", re.I)),
    ("the king's service", re.compile(
        r"with\s+the\s+king|king'?\s?s\s+(service|business)|in\s+the\s+company\s+of"
        r"|on\s+the\s+business\s+of", re.I)),
    ("Gascony", re.compile(r"\bGascony\b", re.I)),
    ("Scotland", re.compile(r"\bScotland\b", re.I)),
    ("beyond the seas", re.compile(r"beyond\s+(the\s+)?seas?", re.I)),
    ("infirmity or age", re.compile(r"debility|infirmity|old\s+age|sickness|blind",
                                     re.I)),
]
WHERE = [("in Ireland", "Ireland"), ("in England", "England"),
         ("in Gascony", "Gascony"), ("in Wales", "Wales"),
         ("in Scotland", "Scotland")]
RELATIONS = [
    ("kin", re.compile(
        r"\b(his|her|their)\s+(brother|son|kinsman|kinswoman|nephew|uncle|cousin"
        r"|wife|husband|father|mother|sister|daughter|heir|son-in-law"
        r"|brother-in-law)\b", re.I)),
    ("a fellow of the same house", re.compile(
        r"\b(his|her|their)\s+(fellow|co-?brother|fellow\s+canon|fellow\s+monk"
        r"|brother\s+of\s+the\s+house)", re.I)),
    ("household", re.compile(
        r"\b(his|her|their)\s+(servant|esquire|yeoman|valet|steward|bailiff|clerk"
        r"|chaplain|receiver|squire)\b", re.I)),
    ("clergy, no relation stated", re.compile(
        r"\b(vicar|parson|rector|prior|abbot|canon|monk|chaplain|clerk|dean"
        r"|archdeacon|friar)\b", re.I)),
]


def split_names(attys: str) -> list[tuple[str, str]]:
    """'A, vicar of X, and B of Y' -> [('A', 'vicar of X'), ('B of Y', '')]."""
    out: list[list[str]] = []
    for seg in re.split(r",\s+and\s+|,\s+|\s+and\s+", " ".join(attys.split())):
        seg = seg.strip(" ,")
        if not seg:
            continue
        if out and (seg[0].islower() or re.match(r"(his|her|their)\b", seg)):
            out[-1][1] = (out[-1][1] + ", " + seg).strip(", ")
        elif re.match(r"(Master|Sir|brother|dom|[A-Z])", seg) and len(seg) <= 80:
            out.append([seg, ""])
    return [(n, d) for n, d in out]


def place_of(text: str) -> str:
    """'Richard Brun of Bereford' -> 'Bereford'; the LAST 'of', '' if none."""
    m = re.search(r".*\bof\s+([A-Z][\w'\-]+(?:\s[A-Z][\w'\-]+)?)\s*$", text.strip())
    return m.group(1).strip() if m else ""


def principal_of(text: str, start: int) -> str:
    sents = [m.end() for m in _SENTENCE_START.finditer(text[:start])]
    s0 = sents[-1] if sents else 0
    sent = text[s0:start]
    if _PRONOUN_START.match(sent):
        prev = text[max(0, s0 - 400):s0]
        found = _FOR_NAME.findall(prev)
        return found[-1].strip() if found else ""
    sent = _LEAD.sub("", _WARRANT.sub("", sent.strip()))
    parts = [p.strip() for p in sent.split(",")]
    name = parts[0]
    if len(parts) > 1 and _TITLE.match(parts[1]):
        name = f"{name}, {parts[1]}"
    return name[:120]


def measure(db: str, csv_path: str | None = None, examples: int = 0) -> dict:
    conn = connect(db, readonly=True)
    canon = canonical_sql(conn, "e")
    places: dict[str, set] = defaultdict(set)
    for name, county, lat, lon in conn.execute(
            "SELECT canonical_name, county, latitude, longitude FROM locations"
            " WHERE canonical_name IS NOT NULL"):
        places[location_match_key(name)].add((county or "", lat, lon))
    rolls = dict(conn.execute("SELECT id, code FROM roll_types"))
    ids = [r[0] for r in conn.execute(
        "SELECT rowid FROM entries_fts WHERE entries_fts MATCH 'nominating AND attorney*'")]
    rows = []
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        rows += conn.execute(
            f"SELECT e.id, e.slug, e.year, e.roll_type_id, e.entry_text, ({canon})"
            f" FROM entries e WHERE e.id IN ({','.join('?' * len(chunk))})",
            chunk).fetchall()
    conn.close()

    def resolve(place: str):
        hits = places.get(location_match_key(place)) if place else None
        if not hits or len({h[0] for h in hits}) != 1:
            return None
        return next(iter(hits))

    ties = []
    for eid, slug, year, rid, text, is_c in rows:
        if not is_c or not text:
            continue
        for m in _NOMINATE.finditer(text):
            principal = principal_of(text, m.start())
            between = text[max(0, m.start() - 300):m.start()]
            reason = next((lab for lab, rx in REASONS if rx.search(between)), "unstated")
            rest = m.group("rest") or ""
            acts_in = next((w for k, w in WHERE if k in rest), "unstated")
            for name, desc in split_names(m.group("attys")):
                rel = next((lab for lab, rx in RELATIONS if rx.search(desc)), "not stated")
                ties.append({
                    "entry_id": eid, "slug": slug, "year": year,
                    "roll": rolls.get(rid, "?"), "principal": principal,
                    "reason": reason, "acts_in": acts_in,
                    "attorney": name, "descriptor": desc, "relation": rel,
                    # from the name only: a title's "of" is the office's place
                    "principal_place": place_of(principal.split(",")[0]),
                    "attorney_place": place_of(name) or place_of(desc),
                    "_ctx": " ".join(text[max(0, m.start() - 160):m.end()].split()),
                })

    # repeat attorneys: a name acting for 3+ principals within one decade
    serving = defaultdict(set)
    for t in ties:
        if t["year"]:
            key = (" ".join(t["attorney"].lower().split()), t["year"] // 10 * 10)
            serving[key].add(t["principal"].lower())
    by_decade = defaultdict(Counter)
    for t in ties:
        if t["year"]:
            d = t["year"] // 10 * 10
            key = (" ".join(t["attorney"].lower().split()), d)
            by_decade[d]["ties"] += 1
            by_decade[d]["repeat"] += len(serving[key]) >= 3
    busiest = sorted(((len(p), a, d) for (a, d), p in serving.items()),
                     reverse=True)[:20]

    # places
    both = same = 0
    kms = []
    for t in ties:
        a, b = resolve(t["principal_place"]), resolve(t["attorney_place"])
        if a and b:
            both += 1
            same += a[0] == b[0] and a[0] != ""
            if None not in (a[1], a[2], b[1], b[2]):
                kms.append(km_between(a[1], a[2], b[1], b[2]))

    surname = sum(1 for t in ties
                  if t["principal"].split() and t["attorney"].split()
                  and t["principal"].split()[-1].lower() == t["attorney"].split()[-1].lower())

    if examples:
        rng = random.Random(20261109)
        for t in rng.sample(ties, min(examples, len(ties))):
            print(f"\n[{t['entry_id']}] principal={t['principal']!r} reason={t['reason']}"
                  f" | attorney={t['attorney']!r} desc={t['descriptor']!r}"
                  f" rel={t['relation']} acts_in={t['acts_in']}"
                  f"\n   ...{t['_ctx']}", file=sys.stderr)

    if csv_path:
        fields = [k for k in ties[0] if not k.startswith("_")] if ties else []
        with open(csv_path, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
            w.writeheader()
            w.writerows(ties)

    principals = {t["principal"].lower() for t in ties if t["principal"]}
    return {
        "entries_matched": len(rows),
        "canonical_with_a_nomination": len({t["entry_id"] for t in ties}),
        "ties": len(ties),
        "ties_without_a_principal": sum(1 for t in ties if not t["principal"]),
        "principals": len(principals),
        "attorneys": len({t["attorney"].lower() for t in ties}),
        "by_roll": dict(Counter(t["roll"] for t in ties).most_common()),
        "reasons": dict(Counter(t["reason"] for t in ties).most_common()),
        "acts_in": dict(Counter(t["acts_in"] for t in ties).most_common()),
        "relation": dict(Counter(t["relation"] for t in ties).most_common()),
        "attorney_shares_principal_surname": surname,
        "repeat_attorneys_by_decade": {
            str(d): {"ties": c["ties"], "by_a_3plus_attorney": c["repeat"]}
            for d, c in sorted(by_decade.items())},
        "busiest_attorneys": [{"attorney": a, "decade": d, "principals": n}
                              for n, a, d in busiest],
        "places": {"attorney_place_written": sum(1 for t in ties if t["attorney_place"]),
                   "principal_place_written": sum(1 for t in ties if t["principal_place"]),
                   "both_resolved": both, "same_county": same,
                   "median_km": round(statistics.median(kms), 1) if kms else None,
                   "km_measured": len(kms)},
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("db", help="the served corpus (read-only)")
    ap.add_argument("--json", help="write the measurements here")
    ap.add_argument("--csv", help="write the ties here")
    ap.add_argument("--examples", type=int, default=0,
                    help="print N random ties to stderr")
    args = ap.parse_args(argv)
    out = measure(args.db, csv_path=args.csv, examples=args.examples)
    text = json.dumps(out, indent=1, ensure_ascii=False)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
