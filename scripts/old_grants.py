#!/usr/bin/env python3
"""Old grants come back: why a royal act cites an earlier one.

WHY THIS EXISTS

The owner, 17 November 2026, after the lost letters: "are old grants ever
referenced other than lost what else would we have?", "when they confirm
sometihng but its been lost?", "i want mpre data and researcj on this".

An entry cites an earlier act where it gives its date ("letters patent dated 4
May, 19 Edward III"; etl.entrylinks.citations_in). Each such entry is put in
one class, the first that fits:

  lost          the earlier letters were lost, burnt or stolen (scripts/lost_letters.py)
  confirmed     an inspeximus, confirmation or ratification
  copied        an exemplification: the enrolment written out again
  surrendered   given up for a new grant ("in lieu of")
  revoked       revoked, annulled, repealed or cancelled
  failed        the earlier grant "has not taken effect", brought no profit
  overridden    the new grant holds "notwithstanding" the earlier one
  extended      the earlier grant is enlarged: "in addition", "in augmentation"
  evidence      the rolls are searched for it: "as appears by the rolls"
  recited       cited and nothing more is said of it

Each row also says how old the earliest cited act is, and whose: the same king's,
his predecessor's, or an older king's.

Also counted, for "confirm something but it's been lost": every confirmation
(scripts/confirmation_prices.py's search) that says its charters were lost or
destroyed, and what stood in for them.

    python3 scripts/old_grants.py --db data/rolls_current.db

Writes data/aalt/old_grants.csv. Read-only on the corpus.
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import confirmation_prices as cp  # noqa: E402
import lost_letters as ll  # noqa: E402
from etl.db import connect  # noqa: E402
from etl.entrylinks import citations_in  # noqa: E402
from etl.textnorm import dehyphenate  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "aalt", "old_grants.csv")
FATES_OUT = os.path.join(ROOT, "data", "aalt", "grant_fates.csv")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
          "December")
QUERY = f"(Edward OR Edw OR Henry OR Hen OR Richard OR Ric OR John) AND ({' OR '.join(MONTHS)})"
CLASSES = ("lost", "confirmed", "renewed", "copied", "surrendered", "revoked", "failed", "overridden", "extended",
           "evidence", "recited")

# A confirmation, or one item of its list: "The like, in favour of ..., of letters patent", "Letters patent dated ...",
# a Latin "Sciatis ..."; the scan's "Eatification" is a ratification.
CONFIRM_OPEN = re.compile(r"^\W*(?:(?:the\s+)?like\b[^.;]{0,80}?\bof\s+(?:letters|a\s+charter|charters)|[ie]n?sp\w{0,4}imus"
                          r"|confirmation|[rek]atification|(?:letters\s+patent|letters|a\s+charter|charter|chirograph"
                          r"|sciatis|notum\s+sit)\b)", re.I)
RENEW_OPEN = re.compile(r"^\W*(?:[\w']+,?\s+){0,2}(?:renewal|re-?issue|renewed)\b", re.I)
# The earlier grant revoked. "Vacated" in the margin is the fate of this entry's own grant, so it does not count,
# nor a "cancelled" that is not about earlier letters.
REVOKE = re.compile(r"\b(?:revocation|revok\w*|annul\w*|repeal\w*)\b|\b(?:former|previous|earlier|first|said)\s+(?:letters|grant)"
                    r"[^.;]{0,60}?\bcancel\w*", re.I)
SURRENDER = re.compile(r"\bin\s+lieu\s+of\b|\bsurrender\w*", re.I)
FAILED = re.compile(r"\b(?:ha(?:s|ve|d)\s+not\s+(?:yet\s+)?(?:taken|had)\s+(?:its\s+|their\s+)?effect|(?:ha(?:s|ve|d)|took)\s+"
                    r"(?:had\s+)?no\s+(?:effect|profit)|ha(?:s|ve|d)\s+(?:had|received)\s+(?:no|nothing|little)\b|"
                    r"could\s+not\s+(?:have|take)\s+effect|(?:was|were|is|are)\s+(?:of\s+)?no\s+effect|"
                    r"ha(?:s|ve|d)\s+not\s+been\s+(?:paid|able|executed|answered)|nothing\s+has\s+been\s+paid)", re.I)
OVERRIDE = re.compile(r"\bnotwithstanding\b", re.I)
EXTEND = re.compile(r"\bin\s+(?:addition|augmentation)\b|\bfurther\s+(?:grant|granted)|\bhas\s+granted\s+(?:him\s+)?also\b"
                    r"|\bincrease\b", re.I)
EVIDENCE = re.compile(r"\bappears?\s+(?:to\s+the\s+king\s+)?by\s+(?:the\s+)?(?:inspection\s+of\s+the\s+)?(?:rolls?|enrolment)"
                      r"|\binspection\s+of\s+the\s+rolls|\bsearch\s+(?:of|in)\s+the\s+rolls|\bsearch\s+(?:has|having)\s+been\s+made",
                      re.I)
EXEMPLIFY_OPEN = re.compile(r"^\W*(?:[\w']+,?\s+){0,2}\w{0,2}x\w{0,4}pli\w{0,5}tion\b", re.I)


def why(t: str, relations: set) -> str:
    """The class of one citing entry, the first that fits (CLASSES order)."""
    if ll.read(t):
        return "lost"
    if CONFIRM_OPEN.match(t) and not EXEMPLIFY_OPEN.match(t) or "confirmation" in relations:
        return "confirmed"
    if RENEW_OPEN.match(t):
        return "renewed"
    if EXEMPLIFY_OPEN.match(t) or "exemplification" in relations:
        return "copied"
    for name, pat in (("surrendered", SURRENDER), ("revoked", REVOKE), ("failed", FAILED), ("overridden", OVERRIDE),
                      ("extended", EXTEND), ("evidence", EVIDENCE)):
        if pat.search(t):
            return name
    return "recited"


# What stood in for a confirmation's lost charters.
STOOD_IN = [(k, re.compile(p, re.I)) for k, p in (
    ("an inquisition", r"\binquisitions?\b|\bjurors\b|\bwas\s+found\s+by\b"),
    ("the chancery's enrolment", r"\benrolment\b|\brolls\s+of\s+(?:the\s+)?chancery\b|\binspection\s+of\s+the\s+rolls\b"
                                 r"|\bas\s+appears\s+by\s+the\s+rolls\b"),
    ("a copy", r"\bexemplif\w+|\bcopy\b|\btranscript\b"),
    ("witnesses or long use", r"\btestimony\b|\bwitness\w*\b|\btime\s+(?:out\s+of|beyond)\s+(?:mind|memory)\b|\bhave\s+used\b"
                              r"|\bhitherto\s+(?:used|enjoyed)\b|\breasonably\s+used\b"))]
LOST_ARCHIVE = re.compile(rf"\b{ll.DOC}\b[^.;]{{0,120}}?\b(?:lost|burnt|burned|destroyed|carried\s+off|taken\s+away|stolen"
                          r"|consumed|perished|worn|eaten)\b", re.I)


def stood_in(t: str) -> str:
    return next((k for k, p in STOOD_IN if p.search(t)), "nothing said")


# The grant's later fate, as the roll notes it: "Vacated because surrendered", "Cancelled on payment".
# A note opens a sentence or a bracket; "the word 'Sumers' is here cancelled" is the editor's.
NOTE = re.compile(r"(?:^|[.\[({]\s*)(?:vacated|vacatur|cancelled)\b[,.]?\s*(?P<why>[^;]{0,160})", re.I)
FATES = [(k, re.compile(p, re.I)) for k, p in (
    ("surrendered", r"surrender"),
    ("did not go", r"did\s+not\s+go|tarr(?:ies|ied|y)|stay(?:s|ed)\s+in\s+england|remain(?:s|ed)\s+in\s+england|not\s+(?:set\s+out|going)"
                   r"|did\s+not\s+(?:cross|set\s+out|proceed)"),
    ("paid", r"payment|paid|satisf"),
    ("died", r"\b(?:died|dead|death)\b"),
    ("replaced", r"otherwise|elsewhere|another\s+(?:grant|patent|form)|below|above|again|anew|re-?enrolled|other\s+letters"
                 r"|\bon\s+the\s+\w+\s+roll|\broll\s+of\b|\benrolled\b"),
    ("void", r"\bvoid|revok|annul|no\s+effect|not\s+executed|not\s+(?:sued|delivered|issued)|without\s+effect|repeal"))]
# Other records of a document's life, over the whole corpus.
TRACES = {
    "forged": (r'forged OR counterfeit OR counterfeited OR forgery OR "false charter" OR "false letters"',
               rf"\b(?:forged|counterfeit\w*|false)\s+(?:\w+\s+){{0,2}}{ll.DOC}\b|\b{ll.DOC}\b[^.;]{{0,60}}?\b(?:forged|counterfeit\w*)\b"),
    "damaged": ('worn OR eaten OR broken OR defaced OR "torn up" OR rotten OR decayed',
                r"\bseals?\b[^.;]{0,40}?\b(?:broken|worn|defaced)\b|\b(?:broken|worn|defaced)\s+seals?\b"
                rf"|\b{ll.DOC}\b[^.;]{{0,60}}?\b(?:worn\s+(?:by|with|out)|eaten\s+by|(?<!\()defaced(?!\))|rotten|decayed"
                r"|torn\s+up)\b"),
    "searched in the rolls": ('"inspection of the rolls" OR "search of the rolls" OR "search in the rolls" OR "appears by the rolls"'
                              ' OR "search has been made" OR "search having been made"',
                              r"inspection\s+of\s+the\s+rolls|search\s+(?:of|in)\s+the\s+rolls|appears?\s+(?:to\s+the\s+king\s+)?by\s+the\s+rolls"
                              r"|search\s+(?:has|having)\s+been\s+made"),
    "enrolled for safe keeping": ('enrolled AND (chancery OR "rolls")',
                                  r"\b(?:caused|asked|prayed|desired)\s+(?:it|this|the\s+same|them|these\s+presents|the\s+said\s+\w+)?\s*"
                                  r"(?:\w+\s+){0,3}to\s+be\s+enrolled|\benrolled\s+(?:de\s+verbo\s+ad\s+verbum\s+)?(?:in|on)\s+the\s+rolls"
                                  r"\s+of\s+(?:the\s+)?chancery"),
}


def fate_of(t: str) -> str | None:
    """The fate a margin note gives this entry's own grant, or None where there is no note."""
    m = NOTE.search(t)
    if not m or not re.search(r"\b(?:vacated|vacatur|cancelled)\b", m.group(0), re.I):
        return None
    return next((k for k, p in FATES if p.search(m.group("why"))), "not said")


def reigns(conn) -> list:
    return [(code, a[:10], b[:10]) for code, a, b in conn.execute(
        "SELECT short_code, reign_start, reign_end FROM monarchs ORDER BY reign_start")]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True)
    args = ap.parse_args()
    conn = connect(args.db, readonly=True)
    table = reigns(conn)
    order = [k for k, _, _ in table]
    last = {k: order[i - 1] for i, k in enumerate(order) if i}
    of = lambda iso: next((k for k, a, b in table if a <= iso <= b), "")  # noqa: E731
    out = []
    for slug, year, king, roll, text in conn.execute(
            "SELECT e.slug, e.year, m.short_code, rt.code, e.entry_text FROM entries_fts f JOIN entries e ON e.id = f.rowid"
            " JOIN monarchs m ON m.id = e.monarch_id JOIN roll_types rt ON rt.id = e.roll_type_id"
            " WHERE entries_fts MATCH ? AND e.is_canonical = 1 AND rt.code IN ('patent', 'charter', 'close', 'fine')",
            (QUERY,)):
        # the king's rolls of grants: an inquisition's dated citations are mostly private deeds
        t = dehyphenate(" ".join((text or "").split()))
        cs = list(citations_in(t))
        if not cs:
            continue
        dates = sorted(d for _, d, _, _, _ in cs)
        whose = {of(d) for d in dates}
        out.append({"slug": slug, "year": year or "", "king": king or "", "roll": roll,
                    "why": why(t, {r for _, _, _, r, _ in cs}), "cited": len(dates), "earliest": dates[0],
                    "age_years": (year - int(dates[0][:4])) if year else "",
                    "whose": ("own" if whose == {king} else "the last king's" if last.get(king) in whose
                              else "an older king's"),
                    "opening": t[:160]})
    out.sort(key=lambda r: (r["year"] or 0, r["slug"]))
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    canon = dict(conn.execute("SELECT m.short_code, COUNT(*) FROM entries e JOIN monarchs m ON m.id = e.monarch_id"
                              " WHERE e.is_canonical = 1 AND e.roll_type_id <> 5 GROUP BY m.short_code"))
    kings = [k for k in order if canon.get(k, 0) >= 3000]
    print(f"{len(out):,} entries cite a dated earlier act -> {os.path.relpath(OUT, ROOT)}")
    print(f"\n{'per 1,000':12}" + "".join(f"{k:>7}" for k in kings) + f"{'all':>7}{'median age':>11}{'own reign':>10}")
    for c in CLASSES:
        rs = [r for r in out if r["why"] == c]
        by = collections.Counter(r["king"] for r in rs)
        ages = [r["age_years"] for r in rs if r["age_years"] != ""]
        own = sum(r["whose"] == "own" for r in rs)
        print(f"{c:12}" + "".join(f"{1000 * by[k] / canon[k]:7.2f}" for k in kings) + f"{len(rs):7,}"
              f"{(statistics.median(ages) if ages else 0):11.0f}{(100 * own / len(rs) if rs else 0):9.0f}%")
    # A confirmation whose charters were lost: what stood in for them.
    found = []
    for slug, year, king, text in conn.execute(
            "SELECT e.slug, e.year, m.short_code, e.entry_text FROM entries_fts f JOIN entries e ON e.id = f.rowid"
            " JOIN monarchs m ON m.id = e.monarch_id WHERE entries_fts MATCH ? AND e.is_canonical = 1"
            " AND e.roll_type_id IN (1, 2, 3, 8)", (cp.QUERY,)):
        t = dehyphenate(" ".join((text or "").split()))
        if cp.opens_a_confirmation(t) and not EXEMPLIFY_OPEN.match(t) and LOST_ARCHIVE.search(t):
            found.append((slug, year, king, stood_in(t)))
    fates = [{"slug": s, "year": y or "", "king": k or "", "roll": "", "kind": "confirmed though lost", "class": how}
             for s, y, k, how in found]
    print(f"\nconfirmations saying their charters were lost or destroyed: {len(found)}")
    print("  what stood in:", collections.Counter(f[3] for f in found).most_common())
    print("  by reign:", collections.Counter(f[2] for f in found).most_common())
    # The fates the rolls note, and the other records of a document's life.
    for slug, year, king, roll, text in conn.execute(
            "SELECT e.slug, e.year, m.short_code, rt.code, e.entry_text FROM entries_fts f JOIN entries e ON e.id = f.rowid"
            " JOIN monarchs m ON m.id = e.monarch_id JOIN roll_types rt ON rt.id = e.roll_type_id"
            " WHERE entries_fts MATCH 'vacated OR vacatur OR cancelled' AND e.is_canonical = 1 AND rt.code <> 'papal'"):
        f = fate_of(" ".join((text or "").split()))
        if f:
            fates.append({"slug": slug, "year": year or "", "king": king or "", "roll": roll, "kind": "fate", "class": f})
    noted = [f for f in fates if f["kind"] == "fate"]
    print(f"\nfates noted on the roll: {len(noted):,}", collections.Counter(f["class"] for f in noted).most_common())
    print("  by roll:", collections.Counter(f["roll"] for f in noted).most_common())
    for name, (q, rx) in TRACES.items():
        pat = re.compile(rx, re.I)
        n0 = len(fates)
        for slug, year, king, roll, text in conn.execute(
                "SELECT e.slug, e.year, m.short_code, rt.code, e.entry_text FROM entries_fts f JOIN entries e ON e.id = f.rowid"
                " JOIN monarchs m ON m.id = e.monarch_id JOIN roll_types rt ON rt.id = e.roll_type_id"
                " WHERE entries_fts MATCH ? AND e.is_canonical = 1 AND rt.code <> 'papal'", (q,)):
            if pat.search(dehyphenate(" ".join((text or "").split()))):
                fates.append({"slug": slug, "year": year or "", "king": king or "", "roll": roll, "kind": "trace", "class": name})
        print(f"{name}: {len(fates) - n0:,}")
    with open(FATES_OUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["slug", "year", "king", "roll", "kind", "class"], lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(fates, key=lambda r: (r["year"] or 0, r["slug"])))


if __name__ == "__main__":
    main()
