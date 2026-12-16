#!/usr/bin/env python3
"""The petitions behind the grants: SC 8 read and tied to the calendars' pages.

WHY THIS EXISTS

The owner, 18 November 2026, of the old grants: "any other data? big
/superpowers:brainstorming", then "yes". The National Archives' catalogue
describes the Ancient Petitions (SC 8) one by one in English, 17,931 single
petitions among 18,279 records, and its API answers scripts where its
website does not. Its notes cite the printed calendars by years and page,
6,525 times: 3,792 a Calendar of Patent Rolls page, 2,076 a Close Rolls
page, 490 a Fine Rolls page, 167 a Charter Rolls page ("CPR 1374-7 p.358 is
dated 16 October 1376, and is clearly in response to this petition"). So a
petition can be read beside the enrolment that answered it.

This reads every petition, classes those about an earlier grant (asked to be
confirmed, renewed, revoked, resumed, lost or burnt, infringed, exemplified)
and resolves each printed citation to the corpus's entries on that page.

A citation "CPR 1301-07, p.208" names a book by its years and a printed page.
The corpus's edition spans are drawn from entry dates and are noisy (CChR
1257-1300 is held as 1218-1300), so the book is found by its page instead:
the scan of that series whose canonical entries printed on page 208 are dated
within 1301-1307. 5,338 of the 6,358 Patent, Close and Fine citations resolve
so (measured 20 November 2026). The Charter Rolls cannot: 0 of the corpus's
11,643 charter entries carry a page number, so a CChR citation is looked for
by the petitioners' names among the entries of its years.

On the page, the entry taken is the one whose words shared with the
petition's names weigh most, and it is kept only where the rarest name they
share clears a bar (MIN_RAREST). The lost-document test and the bar are
chosen on half of a hand reading and scored on the other half (--tune).

    python3 scripts/petitions.py --db data/rolls_current.db [--harvest]

Read-only on the corpus. Writes data/aalt/petitions.csv (the petitions about
an earlier grant), data/aalt/petition_links.csv (every resolved citation) and
data/aalt/petition_decades.csv (every petition counted by decade).
The harvest is cached in data/aalt/petitions_cache.nosync/ (not tracked);
--harvest fetches it again, nineteen requests three seconds apart.
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import itertools
import json
import math
import os
import re
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from etl.db import connect  # noqa: E402
from etl.net import curl_json, user_agent  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "data", "aalt", "petitions_cache.nosync", "sc8.json")
OUT = os.path.join(ROOT, "data", "aalt", "petitions.csv")
LINKS_OUT = os.path.join(ROOT, "data", "aalt", "petition_links.csv")
DECADES_OUT = os.path.join(ROOT, "data", "aalt", "petition_decades.csv")
READ = os.path.join(ROOT, "data", "aalt", "petition_lost_read.csv")
LINKS_READ = os.path.join(ROOT, "data", "aalt", "petition_links_read.csv")
# The least weight of the rarest name a petition and its best entry share at which the entry is taken as the one
# that answered it. Chosen by --tune on the tuning half of the read links (20 November 2026: 15 kept, 13 right); on
# the held-out half it keeps 15, all right, of the 18 right links read there.
MIN_RAREST = 5.07
API = "https://discovery.nationalarchives.gov.uk/API/search/records?"
DETAILS = "https://discovery.nationalarchives.gov.uk/details/r/"
KEEP = ("id", "reference", "coveringDates", "numStartDate", "numEndDate", "catalogueLevel", "description", "note")


def harvest(path: str = CACHE, pause: float = 3.0) -> list:
    """Every SC 8 record, 1,000 a request, by the API's cursor (`nextBatchMark`)."""
    out, seen, mark = [], set(), "*"
    while True:
        url = API + urllib.parse.urlencode({"sps.searchQuery": "*", "sps.recordSeries": "SC 8",
                                            "sps.resultsPageSize": 1000, "sps.batchStartMark": mark,
                                            "sps.sortByOption": "REFERENCE_ASCENDING"})
        d = curl_json(url, timeout=90, retries=2, ua=user_agent("petitions"), headers=("Accept: application/json",))
        if not d:
            raise SystemExit(f"the catalogue gave no answer at mark {mark!r}; nothing written")
        new = [{k: r.get(k) for k in KEEP} for r in d.get("records") or [] if r.get("id") not in seen]
        seen.update(r["id"] for r in new)
        out.extend(new)
        print(f"  {len(out):,} of {d.get('count'):,}", file=sys.stderr)
        if not new or not d.get("nextBatchMark") or d["nextBatchMark"] == mark:
            break
        mark = d["nextBatchMark"]
        time.sleep(pause)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".part", "w", encoding="utf-8") as fh:
        json.dump(out, fh)
    os.replace(path + ".part", path)
    return out


# The catalogue writes each petition as labelled parts: "Petitioners: ... Nature of request: ..."
FIELD = re.compile(r"(Petitioners|Name\(s\)|Addressees|Occupation|Nature of request|Nature of endorsement|"
                   r"Places mentioned|People mentioned):\s*")


def fields(desc: str) -> dict:
    parts = FIELD.split(desc or "")
    return {k: v.strip() for k, v in zip(parts[1::2], parts[2::2])}


DOC = r"(?:charters?|letters? patent|letters|muniments|deeds|evidences|writings|grants?|patents?|confirmations?)"
NOT = r"(?:revok|repeal|annul)"

# A lost document. Of the 77 requests a first rule took (a document word and a loss word in one clause), 41 said a
# document was lost; the rest lost lands, goods, an office or a castle, or asked a pardon for a robbery. So the loss
# must fall on the document. The three word lists are hand lists, to be replaced by a classifier trained on the
# hand reading (data/aalt/petition_lost_read.csv); the windows are chosen on half of it (WINDOWS, below).
PAPER = (r"(?:charters?|letters?|patents?|muniments|deeds|evidences?|writings|writs|records|acquittances|bulls?|"
         r"exemplifications?|indentures?)")
GONE = r"(?:lost|burnt|burned|stolen|stole|destroyed|carried (?:off|away)|taken away|perished|consumed|embezzled)"
THINGS = (r"(?:lands?|goods|chattels|office|rents?|possessions?|horses|castles?|towns?|houses?|church|franchises|"
          r"liberties|tithes|wine|ships?|money|sense|name|reason|ditches|forest|cargo|walls?|grange|mills?|manors?|"
          r"barns?|bridges?|corn)")
THING = re.compile(rf"\b{THINGS}\b", re.I)
# "they carried away the tithes": the loss falls on what follows it
THING_AFTER = re.compile(rf"\s+(?:all\s+)?(?:the|their|his|her|its|our|these|those)?\s*(?:[\w'’]+\s+){{0,2}}?"
                         rf"{THINGS}\b", re.I)
# "letters of the privy seal", "muniments of liberties": a qualifier of the document, not a thing lost
QUALIFIER = re.compile(rf"(?:^|\b{PAPER}\b)\s*\bof\s+(?:the\s+)?(?:[\w'’]+\s+)?[\w'’]+", re.I)
# Chosen on the tuning half of the hand reading (--tune, 20 November 2026: 28 of 29 right, 0 wrong); on the
# held-out half they find 17 of 21 lost documents and take 1 that is not.
WINDOWS = {"after": 11, "before": 0, "it": 80, "list": 30}


def lost_rules(after: int, before: int, it: int, list_: int) -> tuple:
    """The four ways a petition says a document was lost, each with its window."""
    rules = (
        # the document, then its loss: "the charters were burnt", "letters ... had since been lost"
        ("after", re.compile(rf"\b{PAPER}\b,?(?P<gap>(?:\s+[^\s.;]+){{0,{after}}}?)\s+{GONE}\b", re.I)),
        # the loss, then the document: "stolen the charters", "their burnt charter"
        ("before", re.compile(rf"\b{GONE}\s+(?P<gap>(?:all\s+)?(?:the|their|his|her|its|our|these|those|various|"
                              rf"certain)?\s*(?:[\w'’]+\s+){{0,{before}}}?){PAPER}\b", re.I)),
        # the document, then "lost it": "his charter of pardon ... renewed as he lost it"
        ("it", re.compile(rf"\b{PAPER}\b(?P<gap>[^.;]{{0,{it}}}?)\b{GONE}\s+(?:it|them)\b", re.I)),
        # in a list of things lost: "carried off their goods and chattels, and their muniments"
        ("list", re.compile(rf"\b{GONE}\b(?P<gap>)[^.;]{{0,{list_}}}?\band\s+(?:all\s+)?(?:the|their|his|her|its|"
                            rf"our)?\s*{PAPER}\b", re.I)),
    )
    return tuple(r for r in rules if not (r[0] == "list" and list_ == 0))


LOST_DOC = lost_rules(WINDOWS["after"], WINDOWS["before"], WINDOWS["it"], WINDOWS["list"])


def lost_document(request: str, rules: tuple = LOST_DOC):
    """The span where a document is said lost, burnt or stolen, or None."""
    for name, rx in rules:
        for m in rx.finditer(request or ""):
            if THING.search(QUALIFIER.sub(" ", m.group("gap"))):
                continue
            if name == "after" and THING_AFTER.match(request, m.end()):
                continue
            return m.span()
    return None


# Each kind is asked of the request alone, in this order; a petition may hold several.
KINDS = (
    ("lost", lost_document),
    ("resumption", re.compile(r"\bresum(?:ption|ed)\b", re.I).search),
    ("exemplify", re.compile(r"\bexemplif", re.I).search),
    ("renew", re.compile(rf"\brenew\w*\b[^.;]{{0,60}}\b{DOC}|\b{DOC}\b[^.;]{{0,60}}\brenew", re.I).search),
    ("confirm", re.compile(rf"\bconfirm\w*\b[^.;]{{0,60}}\b{DOC}|\b{DOC}\b[^.;]{{0,60}}\bconfirm", re.I).search),
    ("revoked", re.compile(rf"\b{NOT}\w*\b[^.;]{{0,60}}\b{DOC}|\b{DOC}\b[^.;]{{0,60}}\b{NOT}", re.I).search),
    ("infringed", re.compile(rf"\b{DOC}\b[^.;]{{0,80}}\b(?:infring|contrary to|in breach|disregard|"
                             r"not (?:allowed|observed|kept))", re.I).search),
)
LABELS = {"lost": "Lost or burnt", "resumption": "Resumption", "exemplify": "Exemplified",
          "renew": "Renewed", "confirm": "Confirmed", "revoked": "Revoked", "infringed": "Infringed",
          "searched": "The rolls searched"}
# The rolls asked as witness, in the request or the answer: "let the rolls of Chancery be examined".
SEARCHED = re.compile(r"\b(?:rolls?|records?|enrolments?)\b[^.;]{0,40}\b(?:examined|searched|scrutini[sz]ed|inspected)"
                      r"\b|\bsearch\w*\b[^.;]{0,30}\b(?:rolls?|records?|enrolments?)\b", re.I)


def kinds(request: str) -> list:
    return [k for k, test in KINDS if test(request or "")]


def searched(*texts: str) -> bool:
    return any(SEARCHED.search(t or "") for t in texts)


CITE = re.compile(r"\b(CPR|CCR|CFR|CChR)\s*(\d{4})\s*[-–]\s*(\d{1,4})\s*,?\s*(?:pp?\.?\s*(\d{1,4}))?")
SERIES = {"CPR": 1, "CCR": 2, "CFR": 3, "CChR": 8}


def citations(note: str) -> list:
    """(series, first year, last year, page or None, as printed) for each calendar the note cites by years."""
    out = []
    for m in CITE.finditer(note or ""):
        y1, tail = int(m.group(2)), m.group(3)
        y2 = int(tail) if len(tail) == 4 else int(str(y1)[:4 - len(tail)] + tail)
        if y2 < y1:  # "1399-1401" written "1399-01"
            y2 += 100
        out.append((m.group(1), y1, y2, int(m.group(4)) if m.group(4) else None, m.group(0).strip(" ,")))
    return out


def names(f: dict) -> set:
    """The words of the petitioners', people's and places' names, as the catalogue gives them and modernised."""
    return {w.lower() for k in ("Petitioners", "Name(s)", "People mentioned", "Places mentioned")
            for w in re.findall(r"[A-Za-z]{2,}", f.get(k) or "")}


def tokens(text: str) -> set:
    return set(re.findall(r"[a-z]+", (text or "").lower()))


def corpus_index(conn, records: list) -> tuple:
    """What resolving needs, in one pass over the four series: the entries on every page a petition cites, the
    charter entries of every year one cites, and each petition word's weight, log(entries / entries holding it),
    so that "Badelesmere" says more than "Lincoln" and "king" says nothing."""
    cites = [c for r in records for c in citations(r.get("note"))]
    wanted = {(SERIES[s], p) for s, _, _, p, _ in cites if p is not None and s != "CChR"}
    years = {y for s, y1, y2, _, _ in cites if s == "CChR" for y in range(y1, y2 + 1)}
    vocab = set().union(*(names(fields(r.get("description"))) for r in records))
    held, n = collections.Counter(), 0
    pages, charters = collections.defaultdict(list), collections.defaultdict(list)
    for slug, vol, rt, page, year, text in conn.execute(
            "SELECT slug, volume_id, roll_type_id, page_number, year, entry_text FROM entries"
            " WHERE is_canonical = 1 AND roll_type_id IN (1, 2, 3, 8)"):
        toks = tokens(text)
        n += 1
        held.update(toks & vocab)
        if page is not None and (rt, int(page)) in wanted:
            pages[(rt, int(page))].append((vol, year, slug, toks))
        elif rt == 8 and page is None and year in years:
            charters[year].append((vol, year, slug, toks))
    return pages, charters, {w: math.log(n / k) for w, k in held.items()}


def best(entries: list, words: set, weight: dict) -> tuple:
    """The entry whose words shared with the petition weigh most, that weight, and the weight of the rarest word
    they share; (None, 0, 0) for a tie or none. Of 40 links read, the rarest shared word told the right entry from
    the wrong where the sum did not: a wrong entry shares "Lincoln" and "Adam", a right one "Skeldergate"."""
    scored = sorted(((sum(ws), max(ws, default=0.0), slug) for _, _, slug, toks in entries
                     for ws in [[weight.get(w, 0.0) for w in words & toks]]), reverse=True)
    if not scored or scored[0][0] == 0 or (len(scored) > 1 and scored[1][0] == scored[0][0]):
        return None, 0.0, 0.0
    return scored[0][2], scored[0][0], scored[0][1]


def resolve(index: tuple, cite: tuple, words: set) -> dict | None:
    """The corpus page a citation names, and the entry on it that best shares the petition's names; for the
    Charter Rolls, which carry no page numbers here, the best such entry of the cited years."""
    pages, charters, weight = index
    series, y1, y2, page, _ = cite
    if series == "CChR":
        slug, score, rarest = best([e for y in range(y1, y2 + 1) for e in charters.get(y, [])], words, weight)
        return {"how": "by name", "best": slug, "score": score, "rarest": rarest, "page_slugs": []} if slug else None
    if page is None:
        return None
    cands = [e for e in pages.get((SERIES[series], page), []) if e[1] and y1 - 1 <= e[1] <= y2 + 1]
    if not cands:
        return None
    vol = collections.Counter(e[0] for e in cands).most_common(1)[0][0]
    on_page = [e for e in cands if e[0] == vol]
    slug, score, rarest = best(on_page, words, weight)
    return {"how": "on the page", "best": slug, "score": score, "rarest": rarest, "page_slugs": [e[2] for e in on_page]}


def confident(got: dict) -> str:
    """The best entry where the rarest name it shares with the petition clears MIN_RAREST, else ''."""
    return got["best"] if got["best"] and got["rarest"] >= MIN_RAREST else ""


def read(records: list, index: tuple) -> tuple:
    """(petitions about an earlier grant, every resolved citation)."""
    grants, links = [], []
    for r in records:
        if r.get("catalogueLevel") != 7:
            continue
        f = fields(r.get("description"))
        req, endo = f.get("Nature of request", ""), f.get("Nature of endorsement", "")
        ks = kinds(req)
        srch = searched(req, endo)
        words = names(f)
        found = []
        for c in citations(r.get("note")):
            got = resolve(index, c, words)
            if got:
                found.append((c, got))
                links.append({"reference": r["reference"], "id": r["id"], "from": str(r.get("numStartDate") or "")[:4],
                              "citation": c[4], "how": got["how"], "best": got["best"] or "",
                              "weight": f"{got['score']:.2f}", "rarest": f"{got['rarest']:.2f}", "slug": confident(got),
                              "page_slugs": ";".join(got["page_slugs"])})
        if ks or srch:
            grants.append({"reference": r["reference"], "id": r["id"], "dates": r.get("coveringDates") or "",
                           "from": str(r.get("numStartDate") or "")[:4], "kinds": ";".join(ks + (["searched"] if srch else [])),
                           "petitioners": f.get("Petitioners", ""), "request": req, "endorsement": endo,
                           "citations": "; ".join(c[4] for c in citations(r.get("note"))),
                           "slug": next((s for _, g in found if (s := confident(g))), ""),
                           "page_slugs": ";".join(dict.fromkeys(s for _, g in found for s in g["page_slugs"]))})
    return grants, links


def half(reference: str) -> str:
    """A fixed split of the hand reading, by the reference's digest: 'tune' or 'test'."""
    return "tune" if hashlib.sha1(reference.encode()).digest()[0] % 2 == 0 else "test"


def score(rows: list, rules: tuple) -> tuple:
    """(right, wrong, missed) over (request, truth) rows."""
    right = wrong = missed = 0
    for request, truth in rows:
        hit = lost_document(request, rules) is not None
        right += hit and truth
        wrong += hit and not truth
        missed += truth and not hit
    return right, wrong, missed


def tune(records: list, links: list) -> None:
    """Choose the lost-document windows and the entry bars on half the hand reading; score both on the other half."""
    requests = {r["reference"]: fields(r.get("description")).get("Nature of request", "") for r in records}
    with open(READ, encoding="utf-8") as fh:
        read = [(r["reference"], r["lost_document"] == "1") for r in csv.DictReader(fh)]
    split = {h: [(requests[ref], t) for ref, t in read if half(ref) == h] for h in ("tune", "test")}
    grid = itertools.product(range(3, 15), range(4), (0, 40, 60, 80, 100, 120), (0, 30, 50, 70))
    # fewest errors on the tuning half; of equals, the narrowest windows
    best = min(grid, key=lambda w: (sum(score(split["tune"], lost_rules(*w))[1:]), w))
    for name, w in (("chosen", best), ("in use", tuple(WINDOWS.values()))):
        print(f"{name}: after {w[0]} words, before {w[1]}, it {w[2]} characters, list {w[3]}")
        for h, rows in split.items():
            r, wr, m = score(rows, lost_rules(*w))
            print(f"  {h}: {len(rows)} read, {sum(t for _, t in rows)} lost; right {r}, wrong {wr}, missed {m}")
    # the entry a citation reaches: read links whose entry the resolver still chooses
    with open(LINKS_READ, encoding="utf-8") as fh:
        said = {(r["reference"], r["citation"], r["slug"]): r["right"] == "1" for r in csv.DictReader(fh)}
    judged = [(x["how"], float(x["rarest"]), said[k], half(x["reference"])) for x in links
              if (k := (x["reference"], x["citation"], x["best"])) in said]
    print(f"entries: {len(said)} links read, {len(judged)} still chosen")
    tuning = [j for j in judged if j[3] == "tune"]

    def errors(bar: float, rs: list) -> int:
        return sum((w >= bar) != right for _, w, right, _ in rs)

    # one bar for both ways of finding an entry, the Charter Rolls having too few readings for their own;
    # fewest errors on the tuning half, and of equals the higher bar
    bar = min(sorted({0.0} | {j[1] for j in tuning}), key=lambda b: (errors(b, tuning), -b))
    print(f"  chosen bar {bar:.2f} (in use {MIN_RAREST:.2f})")
    for how in sorted({j[0] for j in judged}):
        for h in ("tune", "test"):
            rs = [j for j in judged if j[0] == how and j[3] == h]
            kept = [j for j in rs if j[1] >= bar]
            print(f"    {how}, {h}: {len(rs)} read, {sum(j[2] for j in rs)} right; kept {len(kept)}, of them right "
                  f"{sum(j[2] for j in kept)}")


def write(path: str, rows: list) -> None:
    with open(path + ".part", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    os.replace(path + ".part", path)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True)
    ap.add_argument("--harvest", action="store_true", help="fetch the catalogue again (19 requests)")
    ap.add_argument("--tune", action="store_true", help="choose the lost-document windows on the hand reading")
    args = ap.parse_args()
    if args.harvest or not os.path.exists(CACHE):
        records = harvest()
    else:
        with open(CACHE, encoding="utf-8") as fh:
            records = json.load(fh)
    conn = connect(args.db, readonly=True)
    grants, links = read(records, corpus_index(conn, records))
    if args.tune:
        return tune(records, links)
    write(OUT, grants)
    write(LINKS_OUT, links)
    decades = collections.Counter(int(str(r["numStartDate"])[:4]) // 10 * 10 for r in records
                                  if r.get("catalogueLevel") == 7 and r.get("numStartDate"))
    write(DECADES_OUT, [{"decade": d, "petitions": n} for d, n in sorted(decades.items())])
    n = collections.Counter(k for g in grants for k in g["kinds"].split(";"))
    print(f"{sum(1 for r in records if r.get('catalogueLevel') == 7):,} petitions; {len(grants):,} about an earlier grant: "
          + ", ".join(f"{LABELS[k].lower()} {v:,}" for k, v in n.most_common()))
    print(f"{len(links):,} citations resolved ({sum(1 for x in links if x['slug']):,} to an entry); "
          f"{sum(1 for g in grants if g['page_slugs'] or g['slug']):,} of the grant petitions reach the corpus")


if __name__ == "__main__":
    main()
