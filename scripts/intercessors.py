"""Who asked the king, for whom: the intercession formula, counted.

On 9 November 2026 the owner wanted the network project "as a publication",
not as a data science exercise. The paper proposed in
`docs/NETWORK_PAPER_2026-11-09.md` rests on one formula the calendars repeat,
"at the instance of X" (and "at the request of X"): each names a broker of
royal grace and, in the same entry, the person who received it. This counts
that evidence before anything is built on it:

1. how many canonical entries carry each formula;
2. who is named as intercessor, as the calendar writes it, and what kind of
   person that is (queen, royal kin, clergy, nobles, officials, assemblies),
   reign by reign;
3. which formula each VOLUME uses, because "instance" gives way to "request"
   under Edward III and a change at a volume boundary would be the
   translators', not the chancery's.

The first reading cut the name at its first comma and so read "Eleanor,
queen of England" as a bare forename: 1,857 of 2,794 intercessors came out
"named, no title". The class is now read off the whole phrase, title and
all; the name counted is still the part before the first comma.

Read-only. Nothing is written. `--examples N` prints N random readings per
class with their sentence, to stderr, for checking by eye.

Usage:
    python3 -m scripts.intercessors <served.db> [--json OUT] [--examples N]
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections import Counter, defaultdict

from etl.canonical import canonical_sql
from etl.db import connect
from etl.forenames import is_female_forename

# A woman named as intercessor: by her own forename, or by a woman's title or
# relation. The person layer cannot do this (a woman named by forename alone
# does not resolve), but the formula names her in full.
_WOMAN = re.compile(
    r"\bqueen\b(?!['’]?\s?s\b)|\b(countess|duchess|lady|abbess|prioress|nun|wife"
    r"|widow|daughter|sister|mother|kinswoman|niece)\b", re.I)


def is_woman(phrase: str) -> bool:
    first = phrase.split()[0] if phrase.split() else ""
    return bool(_WOMAN.search(phrase)) or is_female_forename(first.strip(",."))

FORMULAS = [("at the instance of", '"at the instance of"'),
            ("at the request of", '"at the request of"')]

# The phrase after the formula, title included, up to where the act resumes.
# A full stop followed by a lower-case word is an initial ("EK. bishop of
# Salisbury"), not the end of the sentence. ", of" opens the beneficiary:
# "at the instance of Geoffrey de Turevill, archdeacon of Dublin, of Agatha
# de Turvill, his mother" made the archdeacon a woman before it stopped here.
_AFTER = {
    label: re.compile(
        label.replace(" ", r"\s+") + r"\s+(.{2,120}?)"
        r"(?=\.(?!\s+[a-z])|[;:()\[\]]|,\s+of\s|\s+and\s|\s+who\b|\s+for\s"
        r"|\s+to\s|\s+that\s|$)",
        re.I | re.S)
    for label, _ in FORMULAS}

# Ordered: the first class that matches wins. Rank before "his": in "at the
# request of his yeoman" the man is the king's, and "his kinswoman, queen
# Isabella" is a queen.
CLASSES = [
    ("named earlier in the entry", re.compile(r"^(the\s+)?(said|same)\b", re.I)),
    # "the queen's clerk" is a clerk: the possessive is refused here too.
    ("queens and the king's mother", re.compile(
        r"\bqueen\b(?!['’]?\s?s\b)|king['’]?\s?s\s+mother|king['’]?\s?s\s+consort", re.I)),
    ("the king's children and siblings", re.compile(
        r"king['’]?\s?s\s+(eldest\s+|first-born\s+|dearest\s+)?(son|daughter|brother"
        r"|sister|uncle|nephew)|\bprince\b", re.I)),
    ("the king's kin", re.compile(
        r"king['’]?\s?s\s+(kinsman|kinswoman|cousin)", re.I)),
    # "the king's clerk" is a clerk: the possessive is refused here.
    ("kings", re.compile(
        r"^(the\s+)?(late\s+|present\s+)?king(?!['’]?\s?s\b)\b|\bking of\b", re.I)),
    ("clergy", re.compile(
        r"\b(archbishop|bishop|abbot|abbess|prior|prioress|cardinal|pope|dean"
        r"|archdeacon|friar|parson|vicar|canon|monk|nun|confessor|elect)s?\b",
        re.I)),
    ("assemblies and communities", re.compile(
        r"\b(commonalty|commonalties|commons|parliament|council|community"
        r"|citizens|burgesses|men of|people|realm|magnates|prelates|lords and"
        r"|fishers|merchants|tenants|inhabitants|good men|mariners|many"
        r"|weavers|lieges)\b",
        re.I)),
    ("nobles", re.compile(
        r"\b(dukes?|duchess|earls?|countess|counts?|barons?|lady|lords?)\b",
        re.I)),
    ("officials and household", re.compile(
        r"\b(chancellor|treasurer|steward|chamberlain|keeper|justice|clerk"
        r"|serjeant|yeoman|esquire|knight|household|marshal|butler|squire"
        r"|mayor|sheriff|bailiff|warden|constable|admiral|seneschal)s?\b",
        re.I)),
    ("the grantee's own kin", re.compile(r"^(his|her|their)\b", re.I)),
    ("named, no title", re.compile(r"^[A-Z]")),
]


def classify(phrase: str) -> str:
    for label, rx in CLASSES:
        if rx.search(phrase):
            return label
    return "unread"


def measure(db: str, examples: int = 0) -> dict:
    conn = connect(db, readonly=True)
    canon = canonical_sql(conn, "e")
    reigns = dict(conn.execute("SELECT id, short_code FROM monarchs"))
    rolls = dict(conn.execute("SELECT id, code FROM roll_types"))
    vols = {vid: (code, (start or "")[:4], title or "")
            for vid, code, start, title in conn.execute(
                "SELECT id, volume_code, date_range_start, title FROM volumes")}
    ids = set()
    for _label, fts in FORMULAS:
        ids.update(r[0] for r in conn.execute(
            "SELECT rowid FROM entries_fts WHERE entries_fts MATCH ?", (fts,)))
    ids = sorted(ids)
    rows = []
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        rows += conn.execute(
            f"SELECT e.id, e.monarch_id, e.volume_id, e.roll_type_id, e.year,"
            f" e.entry_text, ({canon})"
            f" FROM entries e WHERE e.id IN ({','.join('?' * len(chunk))})",
            chunk).fetchall()
    conn.close()

    # The Papal Registers use the same formula for petitions to the POPE, so
    # they are kept apart from the king's rolls throughout.
    keys = [(label, scope) for label, _ in FORMULAS for scope in ("royal", "papal")]
    out = {k: {"canonical": 0, "canonical_with_a_name_read": 0,
               "forms": Counter(), "classes": Counter(), "by_roll": Counter(),
               "women": Counter(),
               "by_reign": defaultdict(Counter)} for k in keys}
    by_volume = defaultdict(Counter)
    by_year = defaultdict(Counter)
    samples = defaultdict(list)
    for eid, mid, vid, rid, year, text, is_c in rows:
        if not is_c:
            continue
        scope = "papal" if rolls.get(rid) == "papal" else "royal"
        for label, _ in FORMULAS:
            found = list(_AFTER[label].finditer(text or ""))
            if not found:
                continue
            o = out[(label, scope)]
            o["canonical"] += 1
            o["by_roll"][rolls.get(rid, "?")] += 1
            by_volume[vid][label] += 1
            if scope == "royal" and year:
                by_year[year][label] += 1
            seen = set()
            for m in found:
                phrase = " ".join(m.group(1).split()).strip(" ,")
                if not phrase or phrase.lower() in seen:
                    continue
                seen.add(phrase.lower())
                cls = classify(phrase)
                o["forms"][phrase.split(",")[0].strip()] += 1
                o["classes"][cls] += 1
                if is_woman(phrase):
                    o["women"][phrase.split(",")[0].strip()] += 1
                o["by_reign"][reigns.get(mid, "unknown")][cls] += 1
                if scope == "royal":
                    lo = max(0, m.start() - 60)
                    samples[cls].append(
                        (eid, " ".join(text[lo:m.end() + 40].split())))
            o["canonical_with_a_name_read"] += bool(seen)

    if examples:
        rng = random.Random(20261109)
        for cls, items in sorted(samples.items()):
            print(f"\n== {cls} ({len(items)})", file=sys.stderr)
            for eid, ctx in rng.sample(items, min(examples, len(items))):
                print(f"  [{eid}] ...{ctx}...", file=sys.stderr)

    result = {}
    for (label, scope), o in out.items():
        total = sum(o["forms"].values())
        ranked = [n for _, n in o["forms"].most_common()]
        result[f"{label} ({scope})"] = {
            "canonical": o["canonical"],
            "canonical_with_a_name_read": o["canonical_with_a_name_read"],
            "intercessions": total,
            "distinct_names": len(o["forms"]),
            "share_covered_by_top": {
                str(k): round(sum(ranked[:k]) / total, 3) if total else 0
                for k in (50, 100, 200, 500)},
            "women": {"intercessions": sum(o["women"].values()),
                      "distinct": len(o["women"]),
                      "top": o["women"].most_common(20)},
            "by_roll": dict(o["by_roll"].most_common()),
            "classes": dict(o["classes"].most_common()),
            "top_names": o["forms"].most_common(30),
            "by_reign": {r: dict(c.most_common()) for r, c in sorted(
                o["by_reign"].items(), key=lambda kv: -sum(kv[1].values()))},
        }
    result["by_volume"] = [
        {"volume": vols.get(v, ("?", "", ""))[0], "from": vols.get(v, ("?", "", ""))[1],
         "title": vols.get(v, ("?", "", ""))[2][:60],
         "instance": c["at the instance of"], "request": c["at the request of"]}
        for v, c in sorted(by_volume.items(),
                           key=lambda kv: (vols.get(kv[0], ("", "9999", ""))[1],
                                           vols.get(kv[0], ("", "", ""))[0]))]
    result["by_year_royal"] = {
        str(y): {"instance": c["at the instance of"], "request": c["at the request of"]}
        for y, c in sorted(by_year.items())}
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("db", help="the served corpus (read-only)")
    ap.add_argument("--json", help="write the measurements here")
    ap.add_argument("--examples", type=int, default=0,
                    help="print N random readings per class to stderr")
    args = ap.parse_args(argv)
    out = measure(args.db, examples=args.examples)
    text = json.dumps(out, indent=1, ensure_ascii=False)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
