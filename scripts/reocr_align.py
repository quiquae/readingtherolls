"""Can a better re-OCR be folded in WITHOUT changing which entries exist?

`reocr_is_it_better.py` says three volumes read better than the corpus does,
by +0.090 to +0.101 of the share of words in the corpus's own vocabulary.
Adopting a volume wholesale is not a swap, though: the two reads segment
differently (3,774 entries against 3,089 for the same book), so replacing one
with the other changes which entries exist, which slugs they have, and which
published links still resolve.

This asks the question that decides whether that is necessary. Both reads
follow the same book in the same order, so they can be ALIGNED as two
sequences rather than matched pairwise. Where an entry aligns one-to-one, its
text can be improved with no change to its identity at all: same slug, same
permalink, same row. Where it does not, nothing is proposed.

The verdict is per entry, not per volume. A volume that reads better on
average still reads worse for some of its entries, and a swap made on the
average would carry those in unnoticed. Each aligned pair is scored with the
same instrument (`ocr_failure_kinds.measure_texts`) that judged the volume.

    python3 scripts/reocr_align.py --db data/rolls_public_demo.db
    python3 scripts/reocr_align.py --volume calendarentries02offigoog --sample 5
"""
from __future__ import annotations

import argparse
import difflib
import importlib.util
import json
import os
import re
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from etl.db import connect                                        # noqa: E402

PROPOSALS = os.path.join(ROOT, "data", "nightly", "reocr")
BETTER = ["calendarentries00vatigoog", "calendarentries01offigoog",
          "calendarentries02offigoog"]

_spec = importlib.util.spec_from_file_location(
    "ocr_failure_kinds", os.path.join(ROOT, "scripts", "ocr_failure_kinds.py"))
OFK = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(OFK)


def fingerprint(text: str) -> str:
    """A key two reads of the same entry are likely to share.

    Letters only, lower case, the first 24 of them. OCR differs on
    punctuation, spacing and digits far more often than on the opening
    letters of a clause, so this anchors the alignment without pretending
    the two texts are identical.
    """
    return re.sub(r"[^a-z]", "", (text or "").lower())[:24]


def align(corpus: list, proposed: list):
    """Pair the two sequences up, in order. Yields (corpus_i, proposed_j)."""
    a = [fingerprint(t) for t in corpus]
    b = [fingerprint(t) for t in proposed]
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                yield i1 + k, j1 + k
        # A RUN OF THE SAME LENGTH ON BOTH SIDES IS NOT A MATCH. This used to
        # pair "replace" runs when the counts happened to agree, on the
        # reasoning that the books line up even where the opening letters
        # were read differently. The first sample it produced paired
        # papal-...-00001, "Notification to the archbishop of Armagh that
        # women may...", with "Exemplification and confirmation of an
        # exchange made between Walter archbishop of Rouen...", which is a
        # different record, and scored it as an IMPROVEMENT because the other
        # entry's text is cleaner English. A swap made on that would have
        # written one record's reading over another's. Only exact anchors
        # count now.


RUN_ON_PROBE = 60


def _comparable(text: str) -> str:
    """Lowercased, punctuation-stripped, whitespace-collapsed -- so a run-on
    is still recognised when the two reads disagree about a comma or a
    ligature, which between two OCR passes of the same page they always
    do."""
    return re.sub(r"[^a-z0-9 ]", "", " ".join((text or "").lower().split()))


def runs_on_into(new: str, next_old: str, probe: int = RUN_ON_PROBE) -> bool:
    """Does this replacement contain the opening of the act the corpus
    already holds as the NEXT entry?

    THE SECOND WAY THE MEASURE IS GAMED. The 98%-length guard below catches a
    replacement that scores better by deleting. Measured on the real corpus
    2026-09-28, the identical trick runs the other way: of the 855 readings
    that survive the length guard, 173 grow by 2x or more, and 29 of those
    grow by running straight on into the next act. `...-01328` is the clear
    case -- a complete 446-character act whose replacement fixes four real
    OCR errors in it (Lircoln, Confirraotion, usurtl, Jamas) and then
    continues "To the bishop of Meath. Mandate to make order..." which the
    corpus already holds whole as `...-01329`. Fold it and the corpus holds
    that mandate twice, once in its own entry and once as a tail inside its
    neighbour. The score rises for exactly the reason it rose on deletion:
    more words in the vocabulary arrive.

    This module's first line asks whether a re-OCR can be folded in WITHOUT
    changing which entries exist. A reading that has absorbed its neighbour
    changes what an entry IS, which is the same question in another costume,
    so it is refused here rather than counted as an improvement.

    `probe` is 60 characters of comparable text because the formulae that
    legitimately recur between neighbouring entries are shorter than that --
    "the like" (8), "teste ut supra" (13), "mandate to the bishop of" (24) --
    so 60 is reliably past the formula and into the names that identify one
    act rather than another. A neighbour with less than `probe` characters
    cannot identify a run-on and so never refuses one.
    """
    nxt = _comparable(next_old)
    if len(nxt) < probe:
        return False
    return nxt[:probe] in _comparable(new)


def better_pairs(rows: list, proposed: list, vocab: set) -> tuple[list, dict]:
    """Aligned (corpus, proposal) pairs verdicted BETTER, as ledger-ready
    dicts, plus the summary counts main() prints. One home for the verdict:
    scripts/reocr_fold.py must see exactly the same "better" set this prints,
    or the two could disagree about which readings are safe to touch the way
    a person page once disagreed with a search count (CLAUDE.md decision 1).

    `rows` are sqlite3.Row-like with id/slug/entry_text; `proposed` are the
    dicts loaded from a proposal JSONL, with an entry_text key.
    """
    ctexts = [r["entry_text"] or "" for r in rows]
    ptexts = [p.get("entry_text") or "" for p in proposed]
    pairs = list(align(ctexts, ptexts))
    out = []
    counts = {"aligned": len(pairs), "better": 0, "worse": 0, "same": 0,
              "shorter": 0, "ran_on": 0}
    for i, j in pairs:
        old, new = ctexts[i], ptexts[j]
        if not old or not new:
            continue
        mo = OFK.measure_texts([old], vocab)
        mn = OFK.measure_texts([new], vocab)
        so, sn = mo.get("english", 0.0), mn.get("english", 0.0)
        # A SHORTER TEXT SCORES BETTER BY LOSING THE RECORD. The measure
        # is the share of words in the corpus's own vocabulary, so
        # deleting the garbage raises it -- and deleting the sentence
        # raises it further. Of the 1,392 pairs this called an
        # improvement before the guard, 373 (26.8%) were under 90% of the
        # original length, the worst of them 967 characters down to 42
        # and 2,515 down to 136. Every one of those would have been
        # applied as a repair.
        #
        # Fidelity to the roll is the governing aim of this project, so a
        # reading that is cleaner because it is missing is not better. A
        # replacement must keep at least 98% of the characters.
        if len(new) < len(old) * 0.98:
            counts["shorter"] += 1
            continue
        # ...and the same measure gamed in the other direction: see
        # runs_on_into. Refused before scoring, like the length guard, because
        # both ask "is this a reading of THIS entry" -- which is prior to
        # "is it a better one".
        if i + 1 < len(ctexts) and runs_on_into(new, ctexts[i + 1]):
            counts["ran_on"] += 1
            continue
        if sn > so + 0.02:
            counts["better"] += 1
            out.append({"entry_id": rows[i]["id"], "slug": rows[i]["slug"],
                        "original_text": old, "new_text": new,
                        "score_before": so, "score_after": sn})
        elif so > sn + 0.02:
            counts["worse"] += 1
        else:
            counts["same"] += 1
    return out, counts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--db", default=os.path.join(ROOT, "data",
                                                 "rolls_public_demo.db"))
    ap.add_argument("--volume", default="")
    ap.add_argument("--sample", type=int, default=0)
    args = ap.parse_args(argv)

    conn = connect(args.db)
    conn.row_factory = sqlite3.Row
    vocab = OFK.english_vocab(conn)

    vols = [args.volume] if args.volume else BETTER
    # Both refusal columns are printed, never folded into one total: this
    # project has shipped a check that matched nothing and read as a pass,
    # so a guard that stops saying how much it stopped is a guard that has
    # quietly stopped working.
    print(f"  {'volume':<28}{'corpus':>8}{'new':>7}{'aligned':>9}"
          f"{'better':>8}{'worse':>7}{'same':>7}{'SHORT':>9}{'RAN-ON':>8}")
    for v in vols:
        path = os.path.join(PROPOSALS, v + ".jsonl")
        if not os.path.exists(path):
            print(f"  {v:<28} no proposal")
            continue
        proposed = []
        with open(path) as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        proposed.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
        rows = conn.execute(
            "SELECT id, slug, entry_text FROM entries"
            " WHERE source_url LIKE ? ORDER BY entry_order",
            (f"%{v}%",)).fetchall()

        out, counts = better_pairs(rows, proposed, vocab)
        for shown, r in enumerate(out):
            if shown >= args.sample:
                break
            print(f"\n    {r['slug']}   {r['score_before']:.2f} ->"
                  f" {r['score_after']:.2f}")
            print(f"      corpus: {' '.join(r['original_text'].split())[:96]}")
            print(f"      re-OCR: {' '.join(r['new_text'].split())[:96]}")
        print(f"  {v:<28}{len(rows):>8,}{len(proposed):>7,}"
              f"{counts['aligned']:>9,}{counts['better']:>8,}"
              f"{counts['worse']:>7,}{counts['same']:>7,}"
              f"{counts['shorter']:>9,}{counts['ran_on']:>8,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
