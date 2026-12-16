"""Rank every entry by how likely its OCR is wrong, so a re-run can be aimed.

WHY THIS EXISTS. `entries.ocr_confidence` cannot aim anything: 62.6% of the
corpus is scored >=0.90, 37.4% is not scored at all, and NOTHING is recorded
below 0.90. A confidence that never expresses doubt is a pass-flag.

Two signals, both computed from data already in the database, no re-OCR:

  glyphs  characters that this typeface cannot produce. `* ^ | _ \\ < > »` are
          scanner noise and `é ü à ó` are mojibake from Latin abbreviation
          marks. 19.3% of a 50k sample carries at least one.

  tokens  the share of an entry's words that are RARE IN THEIR OWN VOLUME and
          one edit away from a word that is FREQUENT in that same volume. This
          is measured per volume on purpose, so each one is judged against its
          own language, typeface and scan.

          A single global vocabulary cannot do this. The first version used
          `word_vocab`, which is English-ish, and duly flagged 99% of the three
          Latin volumes -- `Rotuli Litterarum Clausarum` and `Rotuli Chartarum`
          are Record Commission editions set in abbreviated medieval Latin, so
          `qd` for quod and `cómisim?` for commisimus are correct readings, not
          damage. Excluding them was the wrong fix: they contain real errors
          too. `Rzx "(` is a mangled Rex.

          Judged against its own volume the signal is sharp. In those three
          volumes `de` occurs 80,035 times and `qd` 25,796, while `dbe`, `dye`,
          `qdq`, `qdl`, `tqd`, `jqd`, `qtd`, `qdt`, `iqd` and `qdd` occur once
          or twice each: eight separate corruptions of `qd` alone. 16,011 of
          75,812 rare tokens there are one edit from a frequent one.

Neither is a verdict. The output is a ranked queue and a per-volume summary, so
the expensive passes (`etl.aalt.ocr_tesseract`) are spent
on the volumes that need them. Nothing here edits an entry.

    python scripts/ocr_suspects.py [--db PATH] [--out PATH] [--limit N]
"""
from __future__ import annotations
import argparse, csv, re, sqlite3, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
# Characters the printed calendars actually use. Everything else is damage.
OK = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
         " .,;:'\"()[]-–—/&?!\n’‘“”£")
# `*` and `^` are NOT noise. Tesseract renders the Latin abbreviation sorts
# with them, correctly and consistently: q*m=quam, q*tuor=quatuor, uts*.=ut
# supra, eo^=eorum, successo^=successorum, volum^=volumus. They were 60-77% of
# every "noise glyph" this script counted in four of the five worst volumes,
# which means a large part of the original ranking measured TYPOGRAPHY rather
# than error. Removed.
NOISE = set("|_\\<>»«~{}#@+=\u00a7\u00b6")
WORD = re.compile(r"[A-Za-z][A-Za-z']{2,}")
# Above this an entry is worth a curator's or a re-OCR's time. Tuned so the
# queue is a night's work, not the whole corpus.
THRESHOLD = 0.15


def _neighbourhood(words):
    """Index frequent words by their single-deletion variants.

    Lets a rare word be tested for "one edit from something frequent" by
    dictionary lookup instead of comparing it against every frequent word,
    which is what made the first pass too slow to run per volume.
    """
    idx = {}
    for w in words:
        idx.setdefault(w, set()).add(w)
        for i in range(len(w)):
            idx.setdefault(w[:i] + w[i+1:], set()).add(w)
    return idx


def _suspect_tokens(freq):
    """Words that are rare in this volume and one edit from a frequent one."""
    common = [w for w, k in freq.items() if k >= 40]
    rare = [w for w, k in freq.items() if k <= 2]
    if not common or not rare:
        return set()
    idx = _neighbourhood(common)
    out = set()
    for w in rare:
        if w in idx and w not in freq or (w in idx and freq[w] <= 2):
            out.add(w); continue
        for i in range(len(w)):
            if w[:i] + w[i+1:] in idx:
                out.add(w); break
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(REPO / "data" / "rolls_public_demo.db"))
    ap.add_argument("--out", default=str(REPO / "data" / "ocr_suspects.csv"))
    ap.add_argument("--limit", type=int, default=0, help="0 = whole corpus")
    ap.add_argument("--substitutions", metavar="CSV",
                    help="also emit a ranked substitution table (proposals)")
    a = ap.parse_args()

    import collections
    conn = sqlite3.connect(a.db)
    q = ("select e.slug, coalesce(v.volume_code,''), e.entry_text from entries e "
         "left join volumes v on v.id = e.volume_id where e.entry_text is not null")
    if a.limit:
        q += f" limit {a.limit}"

    # PASS 1: a token frequency table per volume, so every volume is judged
    # against its own language rather than against English.
    print("pass 1: per-volume vocabularies", file=sys.stderr)
    freqs = collections.defaultdict(collections.Counter)
    for _, vol, text in conn.execute(q):
        freqs[vol].update(w.lower() for w in WORD.findall(text))
    sus = {v: _suspect_tokens(f) for v, f in freqs.items()}
    print(f"  {len(freqs)} volumes, "
          f"{sum(len(x) for x in sus.values()):,} suspect token types",
          file=sys.stderr)

    # A ranked substitution table, from the same vocabularies. A token that is
    # rare in its volume and one edit from a frequent one is almost always that
    # frequent word, misread: Rex appears 19,224 times and is read as Rrx in
    # 3,247 entries and Rzx in 4,193. Fixing two strings fixes 7,440 entries.
    #
    # These are PROPOSALS. `decided_by` is this script and `status` is
    # proposed; a human confirms before anything is applied.
    if a.substitutions:
        # THE GUARD THAT MAKES THIS SAFE. Without it the table proposed
        # wessex->essex, orford->oxford, orchard->richard, nearly->yearly,
        # roberto->robert and duo->due: legitimate rare vocabulary that happens
        # to sit one edit from a common word. Applying it would have rewritten
        # a county, a Suffolk town, and the Latin dative of Robert.
        #
        # A token that is FREQUENT ANYWHERE IN THE CORPUS is a real word, not a
        # misreading, however rare it is in the volume at hand. Rrx is rare
        # everywhere; wessex is not.
        corpus = collections.Counter()
        for f in freqs.values():
            corpus.update(f)
        REAL = 12          # occurrences corpus-wide that make a token a word
        subs = collections.Counter(); where = {}
        for vol, f in freqs.items():
            common = {w for w, k in f.items() if k >= 40}
            idx = _neighbourhood(common)
            for w in sus[vol]:
                cand = set(idx.get(w, ()))
                for i in range(len(w)):
                    cand |= set(idx.get(w[:i] + w[i+1:], ()))
                cand.discard(w)
                if corpus[w] >= REAL:       # a real word somewhere, leave it
                    continue
                if len(cand) == 1:          # unambiguous: exactly one candidate
                    good = cand.pop()
                    subs[(w, good)] += f[w]
                    where.setdefault((w, good), vol)
        sp = Path(a.substitutions)
        with sp.open("w", newline="") as fh:
            wr = csv.writer(fh)
            wr.writerow(["misread", "should_be", "occurrences", "first_seen_volume",
                         "decided_by", "status", "note"])
            for (bad, good), k in subs.most_common():
                wr.writerow([bad, good, k, where[(bad, good)],
                             "scripts.ocr_suspects", "proposed", ""])
        print(f"{len(subs):,} unambiguous substitutions proposed -> {sp}")

    # PASS 2: score each entry.
    rows, vols = [], {}
    for slug, vol, text in conn.execute(q):
        n = len(text)
        if not n:
            continue
        odd = sum(1 for ch in text if ch not in OK)
        noise = sum(1 for ch in text if ch in NOISE)
        words = WORD.findall(text)
        bad = sum(1 for w in words if w.lower() in sus[vol])
        brate = bad / len(words) if words else 0.0
        # Each signal is CAPPED, so no single one can carry an entry to 1.0.
        # Before this, `noise / n * 60` meant one stray underscore scored a
        # sound entry at 1.0: "Grant to the bailiffe and good men of the city
        # of Hereford of murage" was among the worst in the corpus on the
        # strength of a leading `_`. A glyph or two is a typo; six is damage.
        score = min(1.0, min(noise, 6) / 6 * 0.35
                         + min(odd / max(n, 1), 0.15) / 0.15 * 0.30
                         + (min(brate, 0.25) / 0.25 * 0.60 if len(words) >= 12 else 0.0))
        if score >= THRESHOLD:
            rows.append((round(score, 4), slug, vol, noise, odd, len(words),
                         bad, round(brate, 3)))
        s = vols.setdefault(vol, [0, 0, 0.0])
        s[0] += 1
        s[1] += 1 if score >= THRESHOLD else 0
        s[2] += score

    rows.sort(reverse=True)
    out = Path(a.out)
    with out.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["score", "entry_slug", "volume", "noise_glyphs",
                    "odd_chars", "words", "suspect_tokens", "suspect_rate"])
        w.writerows(rows)

    vout = out.with_name(out.stem + "_by_volume.csv")
    with vout.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["volume", "entries", "suspect_entries", "suspect_pct", "mean_score"])
        for vol, (tot, s2, ssum) in sorted(
                vols.items(), key=lambda kv: -(kv[1][1] / max(kv[1][0], 1))):
            w.writerow([vol, tot, s2, round(100 * s2 / max(tot, 1), 1),
                        round(ssum / max(tot, 1), 4)])

    tot = sum(v[0] for v in vols.values())
    print(f"{len(rows):,} suspect entries of {tot:,} ({100*len(rows)/max(tot,1):.1f}%)")
    print(f"  {out}")
    print(f"  {vout}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
