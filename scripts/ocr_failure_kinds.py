#!/usr/bin/env python3
"""WHY a volume reads badly, which decides what would fix it.

`scripts/ocr_suspects.py` says HOW badly each volume reads: 45,082 suspect
entries of 584,660, and half of them in thirteen volumes. It cannot say why,
and the why is the whole decision, because the three causes in this corpus
have three different answers and only one of them is a model.

    ABBREVIATED LATIN.  The original rolls, not a calendar of them.
        'qd liebit eu ad rectu ad sumoniconé nfam', 'comisim?', 'manu ceput'
        Tesseract is reading a scribal shorthand -- macrons, the tilde for
        m/n, q with a bar, the 2-shaped -rum -- that an English model has no
        vocabulary for. This is the case for a Latin/MUFI fine-tune, and the
        ONLY class where a model is the answer.

    A TABLE READ AS PROSE.  The Inquisitions Post Mortem.
        'MaRoARETA FILIA Cecinin DE SEAME. Northgetedale m^ ext de Ebor'
        A name, then columns for place and county. etl.aalt.ocr_tesseract
        looks for an English calendar's marginal date/place column, finds a
        different table, and reads across it. A better model would produce
        better characters in the wrong order. This needs a layout, not a
        model.

    ORDINARY NOISE.  A legible English calendar, read imperfectly.
        'archdeaconiy', 'coDsecration', 'Csithnesa', 'canom'
        Every word recognisable, a few characters wrong. This is what
        re-reading with a better crop or a newer engine actually improves,
        and it is the class the nightly job should be spending its time on.

WHY THIS FILE EXISTS RATHER THAN A PARAGRAPH IN THE LEDGER. On 21 September
I wrote that the worst volumes were "a bad scan read literally, which no
amount of Latin training fixes", having looked at ONE example -- an IPM table
-- and generalised it across all thirteen. That is wrong for the Rotuli
Litterarum Clausarum, where a Latin model is precisely the answer. A sample
of one, eyeballed, is how that happens; this measures all 183.

THE MEASURES, and each is a proportion of the volume's own text:

  latin_marks   tokens carrying a contraction mark or a Latin-only letter
                (macron, tilde-over-vowel, the 2/3-shaped abbreviations,
                thorn, long s) -- shorthand, not language
  latin_words   tokens that are common medieval Latin function words
                (qd, quod, etiam, nisi, sicut, praedictus ...)
  english       tokens in the volume's own English vocabulary, which is what
                ocr_suspects already builds per volume
  short_caps    entries that are mostly capitals and under 120 characters --
                the shape a table row leaves when read as prose
  per_entry     characters per entry, because a table read as prose gives
                short fragments and a calendar gives paragraphs

    python3 scripts/ocr_failure_kinds.py --db data/rolls_public_demo.db
    python3 scripts/ocr_failure_kinds.py --db data/rolls_public_demo.db --csv out.csv
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from etl.db import connect                                        # noqa: E402

# Marks a Latin scribal shorthand leaves and English does not. Not "is this
# Latin" -- `de`, `et` and `Rex` are all over the English calendars -- but
# "is this ABBREVIATED", which is what the model cannot read.
LATIN_MARKS = re.compile(
    r"[āēīōū"      # macron vowels
    r"ãõñ"                   # tilde over a/o/n
    r"þðſı"             # thorn, eth, long s, dotless i
    r"ʒʔƿ]"                  # yogh-ish, glottal, wynn
    r"|\bq[dl]\b|\bn\?|\?\B|\b[a-z]{1,3}̃")

# Function words a medieval Latin document cannot avoid. Deliberately short:
# a long list starts matching English place names.
LATIN_WORDS = {
    "quod", "qd", "etiam", "nisi", "sicut", "praedictus", "predictus",
    "eidem", "eodem", "ipsum", "ipse", "ipso", "cum", "sunt", "esse",
    "habeat", "habere", "mandatum", "mandamus", "teste", "coram", "salutem",
    "scias", "sciatis", "rex", "regis", "regi", "regem", "dominus", "domini",
    "terram", "terre", "manerium", "manerio", "feodi", "feodo",
}

WORD = re.compile(r"[A-Za-zÀ-ɏ']+")
SAMPLE = 400            # entries per volume; the shapes here are stable

# How little of the English vocabulary a volume may use and still be judged
# Latin. CHOSEN ON A TUNING SPLIT, not by hand: the 186 volumes shuffled with
# seed 20261125, the value picked on 93 by F1 against `volume_language.csv`
# and scored on the other 93 -- 9 Latin caught, 0 English wrongly called
# Latin, 3 missed; 16 of 23 over all 186 with 0 false, which is what the old
# insertion-order-capped vocabulary reached by luck. F1 is FLAT from 0.50 to
# 0.95, so above 0.50 the discrimination comes from `latin_words`, not from
# this: 0.50 is the smallest value on that plateau. It was 0.45, tuned
# against the capped vocabulary, which caught 14 of 23 with the English one.
LATIN_ENGLISH_MAX = 0.50


def english_vocab(conn, limit: int = 40000,
                  langs_csv: str = "data/aalt/volume_language.csv") -> set:
    """The ENGLISH volumes' commonest words, lower-cased, so that a volume's
    `english` share means what it says.

    Two wrong answers came before this one, in opposite directions.

    The query said `LIMIT 60000` with no ORDER BY, which is the first 60,000
    rows in insertion order -- 42 of 186 volumes -- while the docstring said
    "the whole corpus". Measured 25 November, that vocabulary holds 8,387 words
    and is a strict SUBSET of the corpus-wide one (36,637), so it could only
    withhold a real word and make a volume read more suspect.

    Reading the whole corpus instead was WORSE, because the corpus contains
    Latin: the 21 Latin and 2 mixed volumes put their own words in, so a Latin
    volume scored high on a measure called `english`. "abbreviated latin" fell
    from 16 volumes to 6, and ten Latin editions -- five Close Rolls, two more
    Close, three Patent -- were told to "re-read it with a better crop" instead
    of "a Latin/MUFI model", which is the opposite of the truth for them. All
    ten have `latin_marks` of 0.000, so that clause alone never held them. The
    cap had been protecting the measure by accident, the first 60,000 rows
    being mostly English calendars.

    So the vocabulary is built from the volumes `volume_language.csv` calls
    English (163 of 186, 275,072 matching rows), with no cap: it is neither
    insertion-order-dependent nor Latin-contaminated. 24,683 words. If the
    file is missing the whole corpus is read and a line says so, because a
    silently narrower vocabulary is what caused both faults above.
    """
    base = ("e.entry_text IS NOT NULL"
            " AND length(e.entry_text) BETWEEN 200 AND 4000"
            " AND e.is_canonical = 1")
    english = []
    if os.path.exists(langs_csv):
        with open(langs_csv, encoding="utf-8-sig", newline="") as fh:
            english = [r["volume_code"] for r in csv.DictReader(fh)
                       if (r.get("language") or "").strip() == "english"]
    freq: collections.Counter = collections.Counter()
    if english:
        ph = ",".join("?" * len(english))
        rows = conn.execute(
            f"SELECT e.entry_text FROM entries e"
            f" JOIN volumes v ON v.id = e.volume_id"
            f" WHERE {base} AND v.volume_code IN ({ph})", english)
    else:
        print(f"  no English volume list at {langs_csv}: reading every volume,"
              " so a Latin volume's words count as English", file=sys.stderr)
        rows = conn.execute(f"SELECT e.entry_text FROM entries e WHERE {base}")
    for (t,) in rows:
        freq.update(w.lower() for w in WORD.findall(t or "") if len(w) > 2)
    return {w for w, n in freq.most_common(limit) if n >= 20}


def measure(conn, volume_code: str, vocab: set) -> dict:
    rows = [r[0] or "" for r in conn.execute(
        "SELECT e.entry_text FROM entries e JOIN volumes v ON v.id=e.volume_id"
        " WHERE v.volume_code = ? AND e.entry_text IS NOT NULL"
        " ORDER BY e.id LIMIT ?", (volume_code, SAMPLE))]
    return measure_texts(rows, vocab, volume_code)


def measure_texts(rows: list, vocab: set, label: str = "") -> dict:
    """The same measure over any list of readings.

    Split out so a text file fresh off the Wayback Machine and an ingested
    volume are judged by one instrument: comparing an acquired text with the
    corpus's own reading of the same book is the whole question when deciding
    whether a re-ingest is worth it, and two measures that merely resemble
    each other cannot answer it. `scripts/acquired_text_quality.py` is the
    other caller."""
    if not rows:
        return {}
    marks = words = latin = english = total = 0
    short_caps = 0
    for t in rows:
        toks = WORD.findall(t)
        total += len(toks)
        marks += len(LATIN_MARKS.findall(t))
        for w in toks:
            lw = w.lower()
            if lw in LATIN_WORDS:
                latin += 1
            elif lw in vocab:
                english += 1
        words += len(toks)
        if len(t) < 120 and sum(c.isupper() for c in t) > sum(c.islower() for c in t) * 0.6:
            short_caps += 1
    n = max(total, 1)
    return {
        "volume": label,
        "entries_sampled": len(rows),
        "latin_marks": round(marks / n, 4),
        "latin_words": round(latin / n, 4),
        "english": round(english / n, 4),
        "short_caps": round(short_caps / len(rows), 4),
        "per_entry": round(sum(len(t) for t in rows) / len(rows)),
    }


def classify(m: dict) -> tuple[str, str]:
    """(kind, what would fix it). Thresholds read off the corpus, and the
    boundaries are wide because the three shapes are far apart: the Rotuli
    sit at 5-10x the abbreviation rate of any calendar, and an IPM table at
    a third of any calendar's entry length."""
    if m["latin_marks"] >= 0.02 or (m["latin_words"] >= 0.02
                                    and m["english"] < LATIN_ENGLISH_MAX):
        return ("abbreviated latin",
                "a Latin/MUFI model: the shorthand is not in an English one")
    if m["per_entry"] < 220 or m["short_caps"] >= 0.25:
        return ("a table read as prose",
                "a layout that reads its columns; a model gives better"
                " characters in the wrong order")
    if m["english"] < 0.55:
        return ("poor characters",
                "re-read it: the words are there and coming out wrong")
    return ("ordinary noise",
            "re-read it with a better crop; this is what the nightly helps")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", required=True)
    ap.add_argument("--csv", default="")
    ap.add_argument("--top", type=int, default=25)
    a = ap.parse_args(argv)

    conn = connect(a.db, readonly=True)
    try:
        vocab = english_vocab(conn)
        sus = {}
        if os.path.exists("data/ocr_suspects_by_volume.csv"):
            for r in csv.DictReader(open("data/ocr_suspects_by_volume.csv")):
                sus[r["volume"]] = (int(r["suspect_entries"]),
                                    float(r["suspect_pct"]))
        vols = [v for (v,) in conn.execute(
            "SELECT volume_code FROM volumes ORDER BY volume_code")]
        out = []
        for v in vols:
            m = measure(conn, v, vocab)
            if not m:
                continue
            kind, fix = classify(m)
            m["suspect_entries"], m["suspect_pct"] = sus.get(v, (0, 0.0))
            m["kind"], m["fix"] = kind, fix
            out.append(m)
    finally:
        conn.close()

    out.sort(key=lambda m: -m["suspect_entries"])
    by = collections.defaultdict(lambda: [0, 0])
    for m in out:
        by[m["kind"]][0] += m["suspect_entries"]
        by[m["kind"]][1] += 1
    tot = sum(m["suspect_entries"] for m in out) or 1
    print(f"{len(out)} volumes, {tot:,} suspect entries, by why they read"
          f" badly:\n")
    print(f"  {'kind':<24} {'vols':>5} {'suspect':>9} {'share':>7}")
    for k, (s, n) in sorted(by.items(), key=lambda kv: -kv[1][0]):
        print(f"  {k:<24} {n:>5} {s:>9,} {100*s/tot:>6.1f}%")
    print(f"\nwhat would fix each:")
    seen = set()
    for m in out:
        if m["kind"] not in seen:
            seen.add(m["kind"])
            print(f"  {m['kind']:<24} {m['fix']}")
    print(f"\nthe worst {a.top}:\n")
    print(f"  {'suspect':>8} {'rate':>6} {'lat':>5} {'eng':>5} {'chars':>6}"
          f"  {'kind':<22} volume")
    for m in out[:a.top]:
        print(f"  {m['suspect_entries']:>8,} {m['suspect_pct']:>5.1f}%"
              f" {m['latin_marks']:>5.2f} {m['english']:>5.2f}"
              f" {m['per_entry']:>6}  {m['kind']:<22} {m['volume']}")
    if a.csv:
        cols = ["volume", "kind", "fix", "suspect_entries", "suspect_pct",
                "entries_sampled", "latin_marks", "latin_words", "english",
                "short_caps", "per_entry"]
        with open(a.csv, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            for m in out:
                w.writerow({k: m.get(k, "") for k in cols})
        print(f"\n-> {a.csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
