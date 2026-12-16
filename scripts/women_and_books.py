#!/usr/bin/env python3
"""Women and books in the rolls: who owned, gave, lost, made or read a book, where the owner is a woman.

WHY THIS EXISTS

The owner, 17 November 2026: "a full investigation on female scribes, women & books ... love stuff on
women owning romances, female printmakers/scribes/etc, women reading - how else can we catch these
cases?" A book reaches these calendars only where the crown had a reason to write it down: a felon's or
a rebel's goods forfeited and listed, a dead tenant's chattels delivered, goods stolen and the thief
pardoned, a chapel's books in an inventory, a will or a deed enrolled for safe keeping, a licence for a
chantry's furnishings. So the reader looks for a book word and then for a woman in the same sentence, and
says how the two are tied:

  owner      her book, the books of the said Joan, which belonged to her
  bequest    a will, a legacy, executors
  stolen     stolen, robbed, carried away, taken
  delivered  delivered, restored, handed over, forfeited and kept
  house      a nunnery's books (a prioress, an abbess, the nuns)
  chapel     a chapel's books with its vestments and ornaments
  trade      a woman in a book trade (stationer, scrivener, limner, textwriter, parchmener, bookbinder,
             printer), or the widow carrying on her husband's
  reading    she reads, learns, is taught, or keeps a school
  named      a woman in the sentence and no tie the words settle

The book words: book, liber, livre, breviary (portifory, portous), psalter, primer, missal, antiphoner,
grail (gradual), legend, bible, matins book, romance, chronicle, and the named romances. A woman: a
female forename (etl.forenames), or queen, lady, countess, duchess, wife, widow, daughter, prioress,
abbess, nun, sister, anchoress, recluse, woman, mother, damsel.

    python3 scripts/women_and_books.py --db data/rolls_current.db

Writes data/aalt/women_and_books.csv, one row per entry naming a book and a woman. Read-only on the corpus.
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from etl.canonical import canonical_sql  # noqa: E402
from etl.db import connect  # noqa: E402
from etl.forenames import is_female_forename  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "aalt", "women_and_books.csv")

BOOK = re.compile(
    r"\b(?:books?|bokes?|boke|livres?|libr(?:um|os|orum)|liber(?=\s+(?:qui|vocatur|scriptus))|"
    r"breviar\w*|portifor\w*|portos\w*|portous\w*|porthos\w*|portuos\w*|portehors|psalters?|psalterium|"
    r"psalteri[ao]|sauters?|"
    r"primers?|prymers?|missals?|missale|antiphonar\w*|antiphoner\w*|grails?|graduals?|graduale|legenda|"
    r"bibles?|biblia\w*|matins?\s+books?|romance?s?|romaunc\w*|romanz|chronicles?|cronicles?|"
    r"sermon-?books?|hours\s+of\s+our\s+lady|book\s+of\s+hours)\b", re.I)
# a book word that names no book: "the book of the exchequer" is a record, "Domesday book" a survey
NOT_A_BOOK = re.compile(r"\b(?:domesday|doomsday)\s+books?|\bbooks?\s+of\s+(?:the\s+)?(?:exchequer|account|"
                        r"remembrance|the\s+household|the\s+wardrobe|statutes|fees|knights)|\bred\s+book|"
                        r"\bblack\s+book|\bswore\s+on\s+the\s+book|\bon\s+the\s+book|\bbook\s+oath|"
                        r"\bsworn\s+upon\s+the\s+book|\blegend\s+of\s+the\s+seal|\blibr(?:um|i)\s+(?:de\s+)?"
                        r"(?:feodorum|scaccarii)|\[chronicles|\bbooksellers?|\bstationery\s+office|"
                        r"\bprinted\s+(?:by|for)\b|\bchronicles?\s+of\s+[A-Z]|\bprinters\s+to\s+the|"
                        r"\bcatalogue\b|\bbook\s+and\s+candle|\bbell,?\s+book|\bservice\s+books\s+&c|"
                        r"\bbook\s+of\s+domesday|\bcustumal\s+books?|\bcommonwealth\s+books|\bBiblia\b", re.I)
TRADE = re.compile(r"\b(?!stationery\b)(?:scriven\w*|scriveyn\w*|scriptor\w*|scriptrix|stacion\w*|stationer\w*|limner\w*|"
                   r"lymner\w*|lumyner\w*|luminer\w*|enlumin\w*|illuminator\w*|textwriter\w*|text-writer\w*|"
                   r"tixtwriter\w*|parchemin\w*|parchmen\w*|parchemyn\w*|bookbind\w*|bokebynd\w*|printers?|"
                   r"emprinter\w*|imprinter\w*|writer\s+of\s+the\s+court\s+letter)\b", re.I)
WOMAN = re.compile(r"\b(?:queens?|lady|ladies|countess\w*|duchess\w*|wife|wives|widow\w*|daughters?|prioress\w*|"
                   r"abbess\w*|nuns?|sisters?|anchoress\w*|anchoret\w*|recluse\w*|woman|women|mother|damsel\w*|"
                   r"domina|regina|comitissa|priorissa|abbatissa|monial\w*|vidua\w*|uxor\w*|filia\w*|mulier\w*|"
                   r"soror\w*)\b", re.I)
CAPWORD = re.compile(r"\b[A-Z][a-z]+\b")
TIES = (
    ("trade", None),
    ("record", re.compile(r"\b(?:written|entered|enrolled|wrote|write|inscribed)\s+(?:\w+\s+){0,4}?in\s+"
                          r"(?:a|the|his|her|their)\s+(?:\w+\s+)?(?:missal|psalter|book|primer|portifor\w*|"
                          r"breviary|calendar|mass-book|matins)", re.I)),
    ("owner", re.compile(r"\bher\s+(?:own\s+)?(?:\w+\s+){0,2}?(?:books?|psalter|primer|breviary|portifor\w*|"
                         r"portos\w*|missal|bible|romance|matins)|\b(?:belonged|belonging|pertaining)\s+to\s+"
                         r"(?:the\s+said\s+)?(?:her|[A-Z]\w+)|\bwhich\s+were\s+(?:the\s+said\s+)?[A-Z]\w+'?s?\b|"
                         r"\bof\s+the\s+said\s+(?:queen|lady|countess|duchess|[A-Z]\w+)\b", re.I)),
    ("bequest", re.compile(r"\bbequea\w*|\blegac\w*|\bexecut(?:or|rix|ors|rices)\b|\btestament\w*|\blast\s+will|"
                           r"\blegavit|\bdevised\b", re.I)),
    ("stolen", re.compile(r"\bstole\w*|\brobb\w*|\bcarried\s+away|\btook\s+(?:and\s+carried\s+)?away|\btheft|"
                          r"\bfelon\w*\s+took|\bfurat\w*|\basportav\w*|\bbroke\s+(?:her|his|the)", re.I)),
    ("delivered", re.compile(r"\bdeliver\w*|\brestor\w*|\bhand(?:ed)?\s+over|\bforfeit\w*|\bescheat\w*|"
                             r"\bappraised|\bvalued\s+at|\bpriced|\binventor\w*|\bliberar\w*", re.I)),
    ("house", re.compile(r"\bprioress\w*|\babbess\w*|\bnuns?\b|\bnunnery|\bmonial\w*|\bpriorissa|\babbatissa", re.I)),
    ("chapel", re.compile(r"\bvestments?|\bornaments?|\bchalices?|\bchapel\b", re.I)),
    ("reading", re.compile(r"\b(?:to\s+read|reading|learn\w*|taught|teach\w*|school\w*|instruct\w*|litterat\w*)\b",
                           re.I)),
)


SAINT = re.compile(r"\b(?:St|Saint|Sancte|Sancti|Beate|blessed|our\s+Lady|Virgin)\.?\s*$", re.I)


def women_in(text: str) -> list[str]:
    """The words in `text` that name a woman: a female forename, or a woman's estate. A saint is no woman
    here ("St. Mary Graces", "St. Margaret's church"), nor a church dedicated to her."""
    found = [m.group(0) for m in WOMAN.finditer(text)
             if not SAINT.search(text[max(0, m.start() - 12):m.start()])]
    for m in CAPWORD.finditer(text):
        before = text[max(0, m.start() - 14):m.start()]
        if m.group(0) in ("Constance", "Florence") and PLACE_NAMES.search(before):
            continue
        if re.search(r"\bde\s+$", before):
            continue                      # "Galfrido de Lucy": a surname
        if is_female_forename(m.group(0)) and not SAINT.search(text[max(0, m.start() - 12):m.start()]) \
                and not re.match(r"\s*(?:'s|s)?\s*(?:church|chapel|abbey|priory|day|eve|feast|altar|hospital|"
                                 r"Graces|Magdalen|Overy|Spital)", text[m.end():m.end() + 14], re.I):
            found.append(m.group(0))
    return found


# a full stop that ends a sentence, not the one in "St. Mary" or "co. Kent"
STOP = re.compile(r"(?<!\bSt)(?<!\bco)(?<!\bcos)(?<!\b[A-Z])\.\s")


def _sentence(text: str, start: int, end: int, width: int = 260) -> str:
    lo = max(0, start - width)
    pre = text[lo:start]
    cuts = [m.end() for m in STOP.finditer(pre)]
    if cuts and start - (lo + cuts[-1]) > 40:
        pre = pre[cuts[-1]:]
    post = text[end:end + width]
    stop = STOP.search(post)
    if stop and stop.start() > 40:
        post = post[:stop.start() + 1]
    return pre + text[start:end] + post


INDEX_PAGE = re.compile(r",\s*\d{1,4}[.;,]")
# a forename that is also a place or a council: "the council of Constance", "merchants of Florence"
PLACE_NAMES = re.compile(r"\b(?:of|at|council\s+of)\s+$", re.I)


def is_index_page(text: str) -> bool:
    """A printed index page stored as an entry: a page number after every name."""
    n = len(INDEX_PAGE.findall(text))
    return n >= 12 and n * 60 > len(text) * 0.5


def read(text: str) -> dict | None:
    """The book words of one entry tied to a woman, and how; None where no book sits beside a woman."""
    if is_index_page(text):
        return None
    books, trades = [], []
    for m in BOOK.finditer(text):
        around = text[max(0, m.start() - 40):m.end() + 40]
        if NOT_A_BOOK.search(around):
            continue
        if m.group(0)[0].isupper() and re.search(r"\b[A-Z][\w']+\s+$", text[max(0, m.start() - 20):m.start()]):
            continue                      # "Johannes Portehors": a surname
        books.append(m)
    for m in TRADE.finditer(text):
        if not NOT_A_BOOK.search(text[max(0, m.start() - 40):m.end() + 60]):
            trades.append(m)
    if not books and not trades:
        return None
    hits = []
    for m in trades:
        sent = _sentence(text, m.start(), m.end(), 140)
        w = women_in(sent)
        if w:
            hits.append(("trade", m.group(0), w, sent, ["trade"]))
    for m in books:
        sent = _sentence(text, m.start(), m.end())
        w = women_in(sent)
        if not w:
            continue
        found = [name for name, pat in TIES[1:] if pat.search(sent)] or ["named"]
        hits.append((found[0], m.group(0), w, sent, found))
    if not hits:
        return {"tied": False, "books": [m.group(0) for m in books], "trades": [m.group(0) for m in trades]}
    order = [t[0] for t in TIES] + ["named"]
    hits.sort(key=lambda h: order.index(h[0]))
    return {
        "tied": True,
        "tie": hits[0][0],
        "ties": sorted({t for h in hits for t in h[4]}, key=order.index),
        "book_words": sorted({h[1].lower() for h in hits}),
        "women": sorted({x for h in hits for x in h[2]})[:12],
        "romance": any(re.match(r"roman", h[1], re.I) for h in hits),
        "snippet": " ".join(hits[0][3].split()),
        "books": [m.group(0) for m in books],
        "trades": [m.group(0) for m in trades],
    }


FIELDS = ("slug", "canonical", "roll", "king", "year", "date", "volume", "page", "tie", "ties", "book_words",
          "women", "romance", "snippet")


def survey(conn, out: str | None = OUT) -> dict:
    canon = canonical_sql(conn, "e")
    rows, tally = [], collections.Counter()
    q = f"""SELECT e.slug, ({canon}) AS canon, rt.code AS roll, m.short_code AS king, e.year, e.entry_date,
                   v.volume_code, e.page_number, e.entry_text
            FROM entries e JOIN roll_types rt ON rt.id = e.roll_type_id
            LEFT JOIN monarchs m ON m.id = e.monarch_id LEFT JOIN volumes v ON v.id = e.volume_id"""
    for r in conn.execute(q):
        tally["entries"] += 1
        got = read(r["entry_text"] or "")
        if got is None:
            continue
        if got["books"]:
            tally["book"] += 1
            tally["book, canonical"] += bool(r["canon"])
        if got["trades"]:
            tally["trade word"] += 1
        if not got["tied"]:
            continue
        rows.append({
            "slug": r["slug"], "canonical": int(bool(r["canon"])), "roll": r["roll"], "king": r["king"] or "",
            "year": r["year"] or "", "date": r["entry_date"] or "", "volume": r["volume_code"] or "",
            "page": r["page_number"] or "", "tie": got["tie"], "ties": ";".join(got["ties"]),
            "book_words": ";".join(got["book_words"]), "women": ";".join(got["women"]),
            "romance": int(got["romance"]), "snippet": got["snippet"][:700],
        })
    if out:
        with open(out, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=FIELDS)
            w.writeheader()
            w.writerows(sorted(rows, key=lambda d: (str(d["date"]) or "9999", d["slug"])))
    return {"rows": rows, "tally": tally}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True, help="the corpus to read (opened read-only)")
    ap.add_argument("--out", default=OUT, help="the CSV to write (default data/aalt/women_and_books.csv)")
    args = ap.parse_args(argv)
    got = survey(connect(args.db, readonly=True), args.out)
    rows = got["rows"]
    canon = [r for r in rows if r["canonical"]]
    t = got["tally"]
    print(f"entries read: {t['entries']:,}; naming a book: {t['book']:,} ({t['book, canonical']:,} canonical); "
          f"a book trade: {t['trade word']:,}")
    print(f"a book or a trade beside a woman: {len(rows):,} ({len(canon):,} canonical); written to {args.out}")
    print("tie", dict(collections.Counter(r["tie"] for r in canon).most_common()))
    print("roll", dict(collections.Counter(r["roll"] for r in canon).most_common()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
