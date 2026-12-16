#!/usr/bin/env python3
"""The price of a confirmation: what the chancery charged to confirm an older grant.

WHY THIS EXISTS

The owner, 10 November 2026, after the price of a ward: "could we do this on
other prices", then "contd". Confirmations are the largest priced kind in the
rolls (`scripts/what_the_rolls_price.py`), and they are the other end of the
charter citation network: an inspeximus quotes the charters it confirms.

10,049 canonical entries on the Patent, Charter, Close and Fine Rolls open
"Inspeximus", "Confirmation", "Ratification" or "Exemplification". The fee
sits in the closing note ("By fine of 40s.", "For 20s. paid in the hanaper"),
so the LAST such sum is read: the grants an inspeximus recites carry rents and
annuities that are not its price. Each row says:

  terms         fine (a price), gratis, or no_figure
  grantee_type  religious, town, guild, person
  what          annuity_or_office (a person's grant from an earlier king,
                "so that he be not retained with anyone else") or privileges
  cited         the reigns of the dated charters it quotes, by
                etl.entrylinks.citations_in, earliest first
  first_year    confirmed in the first regnal year of the confirming king

    python3 scripts/confirmation_prices.py --db data/rolls_current.db
    python3 scripts/confirmation_prices.py --db data/rolls_current.db --check

Writes data/aalt/confirmation_prices.csv. Read-only on the corpus.
"""
from __future__ import annotations

import argparse
import collections
import csv
import difflib
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ward_marriage_prices as wmp  # noqa: E402
from etl.db import connect  # noqa: E402
from etl.entrylinks import citations_in  # noqa: E402
from etl.forenames import is_forename  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "aalt", "confirmation_prices.csv")
QUERY = "inspeximus OR confirmation OR ratification OR exemplification"
OPENING = re.compile(r"^\W*(?:inspeximus|inspexirnus|confirmation|ratification|exemplification)", re.I)
OPEN_WORDS = {"inspeximus", "inspexirnus", "confirmation", "ratification", "exemplification"}


def opens_a_confirmation(text: str) -> bool:
    """The act confirms an older one. Of the entries the search found and OPENING
    refused (6,752), 1,036 opened with "Inspeximus" as the OCR read it (insperimus 156,
    inspevimus 80, inspecimus 48, ...), 283 were cut after it ("and confirmation to"),
    355 were letters patent inspecting and confirming, and 271 "The like"."""
    w = re.findall(r"[a-z]+", text[:80].lower())
    if not w:
        return False
    first = w[1] if w[0] == "and" and len(w) > 1 else w[0]
    # "Confirmationto the abbot": the OCR glued the next word on, as OPENING allowed.
    if any(first.startswith(o) for o in OPEN_WORDS) or (first not in ("inspection", "inspecting", "inspector", "inspected")
                               and difflib.SequenceMatcher(None, first, "inspeximus").ratio() >= 0.8):
        return True
    if w[0] == "letters" and re.search(r"\binspecting\s+and\s+confirming\b", text[:300], re.I):
        return True
    return w[:2] == ["the", "like"] and bool(re.search(r"inspect|confirm|exemplif|ratif", text[:300], re.I))

_S = wmp._SUM
# The fee: "By fine of 40s.", "for a fine of 5 marks", "For 20s. paid in the hanaper".
FEE = re.compile(rf"(?:by\s+fine\s+of|for\s+a\s+fine\s+of|(?<!the\s)(?<!whose\s)(?<!his\s)(?<!her\s)(?<!their\s)fine\s+of)"
                 rf"\s+(?P<a>{_S})"
                 rf"|\bfor\s+(?P<b>{_S}),?\s+paid\s+in\s+the\s+hanaper|(?P<c>{_S}),?\s+paid\s+in\s+the\s+hanaper", re.I)
# The scan runs "100s.paid" together and cuts the word at a page's foot ("hanape", "hana"); the calendar writes "For one
# mark paid". Asked only of an entry FEE finds no fee in: where the scan ran two acts into one entry, the cut-short fee
# is the second act's (10 December 2026: 45 fees found, of 104 the reader had missed; one entry kept its own).
FEE_LOOSE = re.compile(rf"(?P<c>{_S}),?\s*paid\s+in\s+the\s+hana\w*|\bfor\s+(?P<d>one\s+mark),?\s*paid\s+in\s+the\s+hana\w*",
                       re.I)
ONE_MARK = re.compile(r"one\s+mark", re.I)
# A fine recited, not paid for these letters: "the fine of 20,000 marks imposed upon him".
NOT_A_FEE_AFTER = re.compile(r"^\W{0,3}(?:imposed|wherein|remitted|pardoned|in\s+which|which\s+(?:he|she|they)\s+(?:made|was|were)"
                             r"|has\s+been\s+remitted)", re.I)
# "For mark paid in the hanaper", "By fine of mark.": the scan dropped the ½, or read it
# "J", "£", "\\", "|" or "^" (144 fees the reader had missed, 2026-11-10).
HALF_MARK = re.compile(r"\b(?:for|fine\s+of)\s+(?:[J£\\|^$&j]\s*)?mark\b,?\s*(?:paid|\.)", re.I)
FOUR_MARK = re.compile(r"4\s+mark", re.I)
GRATIS = re.compile(r"\bgratis\b|without\s+(?:making\s+)?(?:a\s+|any\s+)?fine|without\s+fee|nothing\s+(?:was\s+)?paid"
                    r"|fine\s+(?:was\s+)?(?:remitted|pardoned)|because\s+of\s+(?:their|his|her)\s+poverty", re.I)
RELIGIOUS = re.compile(r"\b(?:abbots?|abbess|priors?|prioress|convent|monks|nuns|canons|brethren|dean\s+and\s+chapter|chapter\s+of"
                       r"|college|chaplains?|hospital|friars|bishop|archbishop|church\s+of|cathedral|chantry|parson|vicar|rector"
                       r"|master\s+and\s+(?:brethren|scholars|fellows)|warden\s+and)\b", re.I)
TOWN = re.compile(r"\b(?:mayor|bailiffs|burgesses|citizens|commonalty|good\s+men|men\s+of|aldermen|portreeve|borough|city\s+of"
                  r"|town\s+of|barons\s+of|men\s+inhabiting|inhabitants|tenants\s+of|community|commons\s+of|tinmen|tinners"
                  r"|miners)\b", re.I)
GUILD = re.compile(r"\b(?:guild|gild|fraternity|brotherhood|mystery)\b", re.I)
ANNUITY = re.compile(r"not\s+retained|for\s+life\s+\d|daily|yearly\s+(?:for\s+life|at\s+the\s+exchequer)|\bannuity\b"
                     r"|office\s+of|granting\s+to\s+(?:him|her)\s+for\s+life", re.I)
_OCR = re.compile(r"(?<=\d)[$^]\.")               # "40$." and "40^." are the scan's "40s."

# The house or town, for the map: the name right after "of" in the phrase naming
# it ("the abbot and convent of Tavistock", "the burgesses of Maclesfeld"). Only
# that name is tried, never one further on: the margin's place of issue is
# spliced into these phrases ("the prior and canons of Wroxtan Westminster,"),
# and 4 of 4 such entries read had no span marked in entry_furniture.
INSTITUTION = re.compile(r"\b(?:abbots?|abbess|priors?|prioress|convent|canons|nuns|monks|brethren|sisters|chapter"
                         r"|(?:dean|master|warden|keepers?|provost|rector)(?=\s+(?:and|of)\b)|chaplains|fellows|scholars"
                         r"|mayor|bailiffs|burgesses|citizens|commonalty|community|aldermen|portreeve|reeves|barons|men"
                         r"|inhabitants|tenants|gild|guild|fraternity)\b", re.I)
OF_NEXT = re.compile(r"^[^;:.]{0,60}?\bof\s+(?!(?:a|an|letters|the\s+following|their|his|her|certain|divers|two|three)\b)",
                     re.I)
LEAD = re.compile(r"^(?:the\s+)?(?:(?:town|city|borough|vill|port|isle|island|parish|priory|abbey|house|church|cathedral"
                  r"\s+church|conventual\s+church|hospital|college|chapel|free\s+chapel|monastery|chantry|nunnery|gild"
                  r"|guild|fraternity|order)\s+of\s+(?:the\s+)?)+", re.I)
DEDICATION = re.compile(r"^(?:the\s+)?(?:Blessed|Holy|St\.?|Ste\.?|Saint|our\s+Lady)\b[^,;:]{0,50},\s*")
PLACE_NAME = re.compile(r"^((?:St\.?\s+|Saint\s+)?[A-Z][a-z'’]+(?:[\s-]+(?:upon|on|in|le|la|by|super|next|under)?[\s-]*"
                        r"[A-Z][a-z'’]+){0,3})")
CO_NEAR = re.compile(r"^[^;:]{0,80}?\bco\.\s*([A-Z][a-z]+)")
# The houses' list uses some modern counties; these are the historic ones the map has.
OUTLINE_NAMES = {"London": "Middlesex", "County Durham": "Durham"}
HOUSES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "web", "static", "geo", "monastic_houses.geojson")


def county_name(s: str) -> str:
    """A historic county the outline map has, or ""."""
    from etl.counties import resolve
    s = OUTLINE_NAMES.get(re.sub(r",\s*(?:North|East|West)\s+Riding$", "", (s or "").strip()), s or "")
    c, how = resolve(s) if s else (None, "")
    return c if how == "exact" else ""


def _key(name: str) -> str:
    return " ".join(re.sub(r"[^a-z ]", " ", name.lower().replace("saint ", "st ")).split())


def gazetteer(conn) -> tuple:
    """Three lookups: the religious houses' list (name -> every county it is in); the
    corpus's own places with every spelling it links to them (name -> county); and
    the modern name each spelling belongs to. A spelling in two counties goes to the
    busier place only where it holds three times the entries; else to neither."""
    import json
    house = collections.defaultdict(set)
    with open(HOUSES, encoding="utf-8") as fh:
        for f in json.load(fh)["features"]:
            c = county_name(f["properties"].get("county"))
            if c:
                house[_key(f["properties"]["name"])].add(c)
    # A place's own name beats another place's spelling: the corpus links "Cork",
    # an OCR misreading in York's margins, to York (17,241 entries), and Cork's
    # own row (11 entries) would lose any vote by size.
    own, spelt = collections.defaultdict(dict), collections.defaultdict(dict)
    for table, name, canonical, county, n in conn.execute(
            "SELECT 'spelt', v.variant_name, l.canonical_name, l.county, l.entry_count FROM location_variants v"
            " JOIN locations l ON l.id = v.location_id"
            " UNION ALL SELECT 'own', canonical_name, canonical_name, county, entry_count FROM locations"
            " UNION ALL SELECT 'own', display_name, canonical_name, county, entry_count FROM locations"
            " WHERE display_name IS NOT NULL"):
        by = own if table == "own" else spelt
        # a place abroad votes too
        c = county_name(county) or (county or "").strip()
        if c and name and (n or 0) >= by[_key(name)].get(c, (-1, ""))[0]:
            by[_key(name)][c] = (n or 0, _key(canonical))
    places, modern = {}, {}
    for k in set(own) | set(spelt):
        cs = own.get(k) or spelt[k]
        (c1, (n1, m1)), *rest = sorted(cs.items(), key=lambda kv: -kv[1][0])
        if (not rest or n1 >= 3 * rest[0][1][0]) and county_name(c1) == c1:
            places[k], modern[k] = c1, m1
    return dict(house), places, modern


def _house(k: str, house: dict) -> str:
    """The county of the house a name is: "?" where the name is in two, "" where in none."""
    if not k:
        return ""
    cs = house.get(k) or {c for h, v in house.items() if h.startswith(k + " ") for c in v}
    return next(iter(cs)) if len(cs) == 1 else ("?" if cs else "")


def place_of(t: str, kind: str, issue: str, look: tuple) -> tuple:
    """(place, county) of the house or town a confirmation names, or ("", "")."""
    house, places, modern = look
    head = t[:600]
    for m in INSTITUTION.finditer(head):
        o = OF_NEXT.match(head[m.end():])
        if not o:
            continue
        rest = LEAD.sub("", head[m.end() + o.end():m.end() + o.end() + 140])
        co = CO_NEAR.match(rest)
        tries = [rest]
        d = DEDICATION.match(rest)
        if d:
            tries.append(rest[d.end():])
        for s in tries:
            n = PLACE_NAME.match(s)
            if not n:
                continue
            # the margin's place of issue spliced in: "the town of Westminster. Radynges";
            # where the entry stores none, the place of issue is Westminster in 30% of entries
            cut = next((x for w in ([issue] if issue else ["Westminster", "Westmonasterium"])
                        for x in [re.match(rf"{re.escape(w)}\b\s*[.,]?\s*(?=[A-Z])", s)] if x), None)
            if cut:
                tries.append(s[cut.end():])
                continue
            # "of Norwich. Bernewelle, of a charter": one of the two is the margin's place
            # of issue; the other is the house. Neither the place of issue: no dot.
            nxt = re.match(r"\.\s*((?:St\.?\s+)?[A-Z][a-z'’]+)", s[n.end():])
            if nxt:
                lead = issue or "Westminster"
                if _key(n.group(1)) == _key(lead):
                    tries.append(s[n.end():].lstrip(" ."))
                    continue
                if _key(nxt.group(1)) != _key(lead):
                    return "", ""
            words = n.group(1).split()          # "Stoke-by-Clare" is one name, never "Stoke"
            for j in range(len(words), 0, -1):
                name = " ".join(words[:j])
                k = _key(name)
                # a saint is no place: "the convent of St. Mary, Lyre" is in Normandy
                if words[0].rstrip(".") in ("St", "Saint") and (j == 1 or j == 2 and is_forename(re.sub(r"['’]s$", "", words[1]))):
                    continue
                c = places.get(k)
                if kind == "religious":
                    # two witnesses: the houses' list puts Peterborough in Huntingdonshire,
                    # the corpus puts Barnwell priory in Northamptonshire; where they
                    # disagree, or a house's name is in two counties, no dot
                    h = _house(k, house) or _house(modern.get(k, ""), house)
                    if h == "?" or h and c and h != c:
                        return "", ""
                    c = c or h
                if c:
                    return name, (county_name(co.group(1)) or c) if co else c
        if co and county_name(co.group(1)):
            return "", county_name(co.group(1))
    return "", ""


def reigns(conn) -> list:
    return [(code, start[:10], end[:10]) for code, start, end in
            conn.execute("SELECT short_code, reign_start, reign_end FROM monarchs")]


def reign_of(iso: str, table: list) -> str:
    return next((code for code, a, b in table if a <= iso <= b), "")


# What the letters confirm, from their opening words; the first that matches. A first sort by rules.
GRANT_KINDS = [(k, re.compile(p, re.I)) for k, p in (
    ("a parson's or prebendary's estate", r"^\W*ratification\s+of\s+the\s+estate"),
    ("a market or fair", r"\bmarkets?\b|\bfairs?\b"),
    ("free warren", r"\bfree\s+warren\b"),
    ("freedom from tolls", r"\bquit\s+of\s+(?:toll|tallage)|\bexempt|\bpontage\b|\bmurage\b|\bpavage\b|\bstallage\b|\blastage\b"),
    ("liberties and franchises", r"\bliberties\b|\bfranchises?\b|return\s+of\s+writs|view\s+of\s+frankpledge|\bgallows\b|infangenethef"),
    ("a foundation: chantry, college, hospital", r"\bchantry\b|\bcollege\b|\bhospital\b|\bfoundation\b|\bto\s+find\s+(?:a|two|three)\s+chaplains?"),
    ("an office", r"\boffice\s+of\b|\bkeeper\s+of\b|\bkeeping\s+of\b|\bconstable\s+of\b|\bsteward\s+of\b|\bparker|\bbailiwick\b|\bforester\b"),
    # "for life 20l. yearly": the stop after a sum is no sentence's end
    ("an annuity or rent for life", r"\bfor\s+life\b(?:[^.;]|(?<=\d[lsd])\.|(?<=\d\s[lsd])\.){0,80}?\b(?:yearly|a\s+year|daily|a\s+day)\b"
                                    r"|\bannuity\b"),
    ("land, rents or churches", r"\bmanors?\b|\blands?\b|\brents?\b|\badvowsons?\b|\bchurch(?:es)?\s+of\b|frank\s*almoi|\bfree\s+alms\b"
                                r"|\bmessuages?\b|\btenements?\b"),
    ("an agreement or award", r"\bagreement\b|\bconcord\b|\bcomposition\b|\baward\b|\bindenture\b"))]
# Who asked, from the words naming them; the first that matches.
ASKERS = [(k, re.compile(p, re.I)) for k, p in (
    ("a cathedral or bishop", r"\bdean\s+and\s+chapter\b|\bcathedral\b|\b(?:arch)?bishop\b"),
    ("an abbey", r"\babbots?\b|\babbess\b|\babbey\b"),
    ("a priory", r"\bpriors?\b|\bprioress\b|\bpriory\b|\bcanons\b"),
    ("a hospital, college or chantry", r"\bhospital\b|\bcollege\b|\bchantry\b|\bmaster\s+and\s+(?:brethren|fellows|scholars)\b|\bwarden\b"),
    ("friars or nuns", r"\bfriars?\b|\bnuns\b|\bsisters\b"),
    ("a parson, vicar or chaplain", r"\bparson\b|\bvicar\b|\brector\b|\bchaplains?\b|\bprebend"),
    ("a gild", r"\bgild\b|\bguild\b|\bfraternity\b|\bmystery\b"),
    ("a city", r"\bcitizens\b|\bcity\b|\bmayor\b"),
    ("a borough or town", r"\bburgesses\b|\bborough\b|\bbailiffs\b|\btown\b|\bcommonalty\b|\bmen\s+of\b|\binhabitants\b|\btenants\s+of\b"
                          r"|\bbarons\s+of\b"),
    ("a knight", r"\bknight\b|\bchivaler\b"),
    ("an esquire", r"\besquire\b"),
    ("a clerk", r"\bclerk\b|\bmaster\b"),
    ("a woman", r"\blate\s+the\s+wife\b|\bwidow\b|\bdaughter\b|\bcountess\b|\blady\b|\bdame\b"))]


def first_kind(table, text, other):
    return next((k for k, p in table if p.search(text)), other)

def read(text: str, table: list) -> dict:
    t = wmp.ocr_money(_OCR.sub("s.", " ".join(text.split())))
    head = t[:260]
    def found(pattern):
        return [m for m in pattern.finditer(t) if (m.start() > len(t) * 0.25 or len(t) < 400)
                and not NOT_A_FEE_AFTER.match(t[m.end():m.end() + 40])]
    fees = found(FEE) or found(FEE_LOOSE)
    out = {"terms": "no_figure", "pence": None, "words": ""}
    half = list(HALF_MARK.finditer(t))
    if fees and not (half and half[-1].start() > fees[-1].start()):
        m = fees[-1]
        groups = m.groupdict()
        s = groups.get("a") or groups.get("b") or groups.get("c") or groups.get("d")
        # "For 4 mark paid": the scan reads ½ as 4. Of the fees, "4 mark" is 363
        # and "4 marks" 64; the calendars write the plural for any other number.
        four = FOUR_MARK.fullmatch(s.strip())
        p = 80 if four else 160 if ONE_MARK.fullmatch(s.strip()) else wmp.pence(s)
        if p and p >= 12:
            out = {"terms": "fine", "pence": p, "words": m.group(0) + (" (the ½ read as 4)" if four else "")}
    elif half:
        out = {"terms": "fine", "pence": 80, "words": half[-1].group(0) + " (the ½ lost)"}
    elif GRATIS.search(t):
        out = {"terms": "gratis", "pence": None, "words": GRATIS.search(t).group(0)}
    # The beneficiary is named first ("to X", "in favour of X") or, where the
    # opening names none ("Inspeximus of letters patent ... granting to the abbot
    # of Thame"), somewhere in the opening.
    lead = re.sub(r"\bin\s+favour\s+of\b", "to", head, flags=re.I)
    who = re.split(r"\s+of\s+(?:a|an|the|letters|two|three|four|five|six|several|certain|following)\b", lead, maxsplit=1)[0]
    if not re.search(r"\b(?:to|for)\s+\S", who):
        who = head
    kind = ("guild" if GUILD.search(who) else "religious" if RELIGIOUS.search(who) else "town" if TOWN.search(who)
            else "person")
    cited = sorted({(d, reign_of(d, table)) for _, d, _, _, _ in citations_in(t)})
    return {**out, "grantee_type": kind, "grantee": " ".join(who.split())[:90],
            "grant": first_kind(GRANT_KINDS, t[:500], "something else, or not said"),
            "asker": first_kind(ASKERS, who, "another person"),
            "what": "annuity_or_office" if kind == "person" and ANNUITY.search(t) else "privileges",
            "cited": ";".join(r for _, r in cited), "cited_dates": ";".join(d for d, _ in cited), "documents": len(cited),
            "earliest_cited": cited[0][0][:4] if cited else ""}


def rows(conn) -> list:
    return conn.execute(
        "SELECT e.year, e.slug, rt.code, m.short_code, e.regnal_year, e.entry_text, e.raw_location_text FROM entries_fts f"
        " JOIN entries e ON e.id = f.rowid JOIN roll_types rt ON rt.id = e.roll_type_id"
        " LEFT JOIN monarchs m ON m.id = e.monarch_id"
        " WHERE entries_fts MATCH ? AND e.is_canonical = 1 AND rt.code IN ('patent', 'charter', 'close', 'fine')",
        (QUERY,)).fetchall()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True)
    args = ap.parse_args()
    conn = connect(args.db, readonly=True)
    table = reigns(conn)
    series = wmp.load_series()
    base = series.get(wmp.BASE_YEAR)
    look = gazetteer(conn)
    out = []
    for y, slug, roll, king, ry, text, issue in rows(conn):
        text = wmp.as_printed(slug, text)
        if not opens_a_confirmation(text):
            continue
        r = read(text, table)
        place, county = (place_of(" ".join(text.split()), r["grantee_type"], (issue or "").strip(" .,"), look)
                         if r["grantee_type"] != "person" else ("", ""))
        r.update(place=place, county=county)
        p = r["pence"]
        s = series.get(y) if y else None
        out.append({**r, "slug": slug, "year": y or "", "roll": roll, "king": king or "", "regnal_year": ry or "",
                    "first_year": int(ry == 1) if ry else "", "marks": round(p / 160, 3) if p else "",
                    "worker_years": round(p / 240 / s[1], 3) if p and s else "",
                    "marks_1300": round(p / 160 * base[0] / s[0], 2) if p and s and base else "",
                    "age_years": (y - int(r["earliest_cited"])) if y and r["earliest_cited"] else ""})
    # One confirmation enrolled twice: the same year, the same dated charters, the
    # same grantee's first words. The reigns alone are not enough: every Henry V
    # confirmation of a Henry IV grant at 40s. in 1413 would be one.
    seen = collections.Counter()
    for r in out:
        key = ((r["year"], r["cited_dates"], r["pence"], r["grantee"][:40].lower()) if r["cited_dates"]
               else ("x", r["slug"]))
        seen[key] += 1
        r["copies"] = seen[key]
        r["counted"] = int(seen[key] == 1)
    out.sort(key=lambda r: (r["year"] or 0, r["slug"]))
    cols = ["slug", "year", "roll", "king", "regnal_year", "first_year", "terms", "marks", "worker_years", "marks_1300",
            "grantee_type", "grantee", "place", "county", "what", "grant", "asker", "documents", "cited", "cited_dates",
            "earliest_cited",
            "age_years", "copies", "counted", "words"]
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(out)
    fines = [r for r in out if r["terms"] == "fine" and r["counted"]]
    print(f"{len(out):,} confirmations -> {os.path.relpath(OUT, ROOT)}; terms {dict(collections.Counter(r['terms'] for r in out))}")
    print(f"  priced once: {len(fines):,}; median {statistics.median(float(r['marks']) for r in fines):.2f} marks")
    inst = [r for r in fines if r["grantee_type"] != "person"]
    print(f"  a house or town placed by county: {sum(1 for r in inst if r['county']):,} of {len(inst):,}")
    for k in ("hen3", "edw1", "edw2", "edw3", "ric2", "hen4", "hen5", "hen6", "edw4", "ric3"):
        v = [float(r["marks"]) for r in fines if r["king"] == k]
        if v:
            print(f"  {k:5s} n={len(v):4d} median {statistics.median(v):6.2f} marks")


if __name__ == "__main__":
    main()
