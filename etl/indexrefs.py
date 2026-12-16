"""Harvest name cross-references from the printed calendar indexes.

The HMSO General Indexes carry the editors' own equivalences as
cross-references:

    Sabrichesworth. See Sawbridgeworth.
    Salvagius. See Sauvage.

These are human-verified spelling links — including pairs no phonetic
algorithm would connect — so they make high-trust "possibly the same
family/place" suggestions. We extract only the name pairs (facts), never the
index text itself.

Two kinds of "See" entries appear; we keep the first and drop the second:

* a bare headword followed directly by ``. See Target.`` — a true spelling
  cross-reference (kept);
* an office/role reference like ``, bishop of. See David ap …`` — points to a
  person under another headword, not a spelling variant (dropped, recognized
  by the comma clause before the period).

Usage:
    python -m etl.indexrefs data/rolls.db [--indexes REF/indexes] [--quiet]
    python -m etl.indexrefs data/rolls.db --without-indexes [--quiet]

Writes the ``name_xrefs`` table (replacing any previous harvest). Safe to run
against the live database: it only adds one table. It refuses, and writes
nothing, where the index directory is not there, holds no index file, or
holds one it cannot read: the printed indexes alone gave 74,865 rows where
the served table holds 97,315 (2026-11-08), so that harvest must be asked
for (``--without-indexes``).
"""

from __future__ import annotations

import argparse
import os
import re
import sqlite3

from etl.db import connect as db_connect
import sys
from collections import Counter

from .nameparts import LATIN_SURNAME_HEADS
from .phonetic import skeleton

# In the source text every token sits on its own line; flatten first.
_WS_RE = re.compile(r"\s+")

# Headword directly before the period (no ", bishop of"-style clause), then
# "See", then the target up to its closing period. Names may be multiword
# (Salso Marisco, Michaelchurch on Arrow) and carry medieval apostrophes.
_XREF_RE = re.compile(
    r"(?<![,;])\b"
    r"(?P<src>[A-Z][A-Za-z'’-]+(?:\s+[A-Za-z'’-]+){0,3})\s*\.\s+"
    r"See\s+"
    r"(?P<dst>[A-Z][A-Za-z'’-]+(?:\s+[A-Za-z'’-]+){0,3})\s*[.,]"
)

# Targets sometimes continue ", co. Norfolk" or similar; cut the gazetteer
# tail so only the name remains.
_TAIL_RE = re.compile(r",?\s+(?:co|cos)\.\s.*$")

_STOP_TOKENS = {"the", "of", "de", "under", "also", "above", "below"}

# A word no name can END with, because it needs a word after it: a
# preposition or a conjunction, a particle that joins a name to the next
# one, or the abbreviation of a saint's name. Refused at the END only:
# "St Albans", "In Insula", "Ap Rhys" begin with one and are names.
#
# _STOP_TOKENS's end rule left these through, and they were the same fault
# again. Measured on the served corpus, 2026-11-08: 293 of the 365 rows of
# the key 'in' were headings cut after "in" ("Exchequer in", "Wutton in",
# "Templars in"), and 'in' is also Joan's key, so a search ending in "Joan"
# was widened by the 266 other keys those rows name; "Milton by" keyed 117
# rows 'bi', "Bury St" (the target's "St." read as its closing full stop)
# 172 rows 'st', and "Kingston on", "Stratford at", "John atte", "Clifton
# upon", "Madoc ap", "John del" the rest: 732 of the table's 98,047 rows,
# each keyed on a word that is no surname, beside whichever family holds
# that key. A trailing apostrophe is the index's abbreviation mark, and
# "Heugh in’" needs a word after it as much as "Heugh in".
_CUT_TAILS = frozenset({
    # prepositions and conjunctions
    "in", "by", "at", "atte", "on", "upon", "near", "next", "juxta",
    "and", "to", "for", "within", "without",
    # particles that join a name to the next one
    "ap", "del", "du", "des", "da",
    # a saint's name abbreviated, cut at its own full stop
    "st", "ste",
})

# And an article at the end, which does not always need a word after it but
# can never be keyed. Measured on the served corpus's name_xrefs, 2026-11-08:
# 157 rows end in "le" (92) or "la" (65). Some are a heading cut after the
# article ("William le. See Butiller."), and some a whole name the index
# prints inverted ("Annicensis. See Puy le.", Le Puy; "Hounce la", Lahonce).
# Keyed by its last word, every one keyed on the article, and the article's
# key is a surname's: skeleton("le") is Lee's, Lea's, Leye's and Ley's (the
# 100 persons keyed 'le' hold 1,529 entries, 1,308 of them Lee's), and
# skeleton("la") is Lay's. So a search for Lee was widened from 58 keys to
# 142 by every "William le" heading's target, the fault 'in' did to Joan.
# Keyed instead on the word before the article, which is an inversion's own
# key ("Le Puy" keys on Puy), 83 rows put a forename or a particle there
# ("William le", "Robert de la") and would key on the forename; of the other
# 74, 8 become a key linked to itself, and most of the rest join a place to a
# surname ("Pole la. See Welshpool." brings Welshpool to the 112 persons keyed
# 'pol', the de la Poles) or two real keys through a misread line ("CO.
# Staff. See Newton le."). Keying a surname's inversion that its pair spells
# out ("Lawarre. See Warre la.") would add a join, which is its own item
# (TODO.md), not this refusal's. docs/review/2026-11-08-a-name-ends-in-no-article.md.
_ARTICLE_TAILS = frozenset({"le", "la"})

# And a last word that is a king's or a pope's number, or one letter. The key
# is made from the last word's letters alone (skeleton drops everything else),
# and neither is a surname. Measured on the served corpus's name_xrefs,
# 2026-11-09 (97,158 rows): 131 rows were keyed 'i', where skeleton folds
# "III", "II", "I", "J", "j", "y" and "j=" alike, and 'i' is the key of Joye,
# Jay and Joy. 79 names end in a regnal numeral ("Edward I. See
# Plantagenet.", "Henry III. See Monte Forti.", "Gregory IX. See Pope."), a
# subject cross-reference, keyed 'i' (51), Ive's 'iv' (11), 'vi', 'ksi',
# 'v', 'ksksi' or 'iks'. 187 names in 184 rows end in a word of one letter,
# an OCR line's column marks or a word broken before its last letter
# ("Harthill j= j= = J", "Woubour n. See Woburn.", "Le A. See Tyndale."),
# keyed on that letter (53 'a', 47 'i', 16 's', 16 'e', ...), the elided
# article "l'" among them ("Aigle l'. See Laigle.", "Eustace de l'. See
# Aqua."), which _ARTICLE_TAILS cannot see once its apostrophe is stripped.
# Two one-word names are one letter and junk, past the length test only by
# their marks ("|i)", 's+"'), and a numeral alone is no name either: 265
# rows in all, 101 of the 131 keyed 'i'. A one-word "Joye" or "Jay" keeps its
# key, as the editors' own spelling of Joy.
# docs/review/2026-11-09-a-numeral-keys-nothing.md.
_REGNAL_NUMERAL_RE = re.compile(r"(?=[ivx])x{0,3}(?:ix|iv|v?i{0,4})")


def _last_letters(toks: list[str]) -> str:
    """The letters of the last word, lowercased: what skeleton keys it by."""
    return re.sub(r"[^a-z]", "", toks[-1].lower())


def _clean(name: str) -> str | None:
    name = _TAIL_RE.sub("", name.strip().rstrip(".,"))
    name = _WS_RE.sub(" ", name)
    toks = name.split()
    # drop refs whose "name" is really a phrase ("See above", "See the ...")
    if not toks or toks[0].lower() in _STOP_TOKENS:
        return None
    # The same rule at the other end, because the family key is taken from the
    # END of the name. A line cut mid-phrase leaves "Bello Campo of", "John
    # Giffard of", "Edmund de": the key becomes "of" or "de", and every family
    # that ever lost its last word is filed together under a particle. 1,974
    # of the harvested pairs were keyed that way.
    if toks[-1].lower() in _STOP_TOKENS:
        return None
    # And a name cut after a word that needs another (_CUT_TAILS). Asked of a
    # name of two words or more, so "In" or "By" as a whole name is left to
    # the length test below, as it always was.
    if len(toks) >= 2 and toks[-1].lower().rstrip(".'’") in _CUT_TAILS:
        return None
    # And a name ending in an article (_ARTICLE_TAILS), cut or inverted: its
    # last word keys it on Lee's or Lay's key, and the word before would key
    # a cut on its forename.
    if len(toks) >= 2 and toks[-1].lower().rstrip(".'’") in _ARTICLE_TAILS:
        return None
    # And a last word of one letter, or a king's or a pope's number
    # (_REGNAL_NUMERAL_RE): neither keys a family, after a name or alone.
    last = _last_letters(toks)
    if len(last) == 1 or _REGNAL_NUMERAL_RE.fullmatch(last):
        return None
    if len(name) < 3 or len(name) > 40:
        return None
    return name


def xref_key(name: str) -> str:
    """The family key a cross-referenced name belongs to.

    A Latin compound surname is TWO words and keys on both. The editors print
    "Mortimer. See Mortuo Mari." twenty-three times, which is them saying the
    two are one family, and they are right: skeleton("Mortuo Mari") is
    'mortmr', the same key as "Mortimer". Keyed on the tail alone it came out
    'mar', so the editors' own equivalence was recorded as a link between the
    Mortimers and a different family, the Maris, and every search for Mortimer
    was widened into it.

    Which words behave this way is not a list somebody typed: etl.latinheads
    asks the corpus and etl.nameparts holds the answer, the same set the
    person parser uses, so a compound is one name to the index and to the
    prosopography alike.
    """
    toks = (name or "").split()
    if not toks:
        return ""
    if len(toks) >= 2 and toks[-2].lower() in LATIN_SURNAME_HEADS:
        return skeleton(" ".join(toks[-2:]))
    return skeleton(toks[-1])


def xrefs_in_text(text: str):
    """Yield (source, target) cross-reference name pairs found in one file."""
    flat = _WS_RE.sub(" ", text)
    for m in _XREF_RE.finditer(flat):
        src = _clean(m.group("src"))
        dst = _clean(m.group("dst"))
        if not src or not dst or src.lower() == dst.lower():
            continue
        yield src, dst


def harvest(indexes_dir: str, quiet: bool = False,
            strict: bool = False) -> Counter:
    """Walk the index volumes; count each (source, target) pair across files.

    `strict` raises OSError on a file that cannot be read instead of skipping
    it, which is how `main` refuses to write a table short of that file."""
    pairs: Counter = Counter()
    n_files = 0
    for root, _dirs, files in os.walk(indexes_dir):
        for fn in sorted(files):
            if not fn.endswith(".txt"):
                continue
            path = os.path.join(root, fn)
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
            except OSError as e:
                if strict:
                    raise OSError(e.errno, f"could not read {path}:"
                                           f" {e.strerror or e}") from e
                continue
            n_files += 1
            for src, dst in xrefs_in_text(text):
                pairs[(src, dst)] += 1
    if not quiet:
        print(f"indexrefs: {len(pairs)} distinct cross-references"
              f" from {n_files} index files", file=sys.stderr)
    return pairs


def harvest_printed_index(conn, quiet: bool = False) -> Counter:
    """Cross-references from the PERSISTED printed indexes (etl.aalt.index_ingest)
    — the 80+ OCR'd volumes' 'See X' equivalences, which the REF-era text files
    never covered. Same cleaning rules as the text harvest, one output table."""
    import json as _json
    pairs: Counter = Counter()
    try:
        rows = conn.execute("SELECT headword, see, see_also FROM printed_index"
                            " WHERE see IS NOT NULL OR see_also != '[]'").fetchall()
    except sqlite3.OperationalError:
        return pairs                       # no printed_index yet
    for head, see, see_also in ((r[0], r[1], r[2]) for r in rows):
        src = _clean(head or "")
        if not src:
            continue
        targets = []
        if see:
            targets.append(see)
        try:
            targets += _json.loads(see_also or "[]")
        except Exception:
            pass
        for t in targets:
            dst = _clean(t or "")
            if dst and src.lower() != dst.lower():
                pairs[(src, dst)] += 1
    if not quiet:
        print(f"indexrefs: {len(pairs)} distinct cross-references"
              f" from the printed_index tables", file=sys.stderr)
    return pairs


def write_table(conn: sqlite3.Connection, pairs: Counter,
                quiet: bool = False) -> int:
    conn.execute("DROP TABLE IF EXISTS name_xrefs")
    conn.execute(
        "CREATE TABLE name_xrefs ("
        " id INTEGER PRIMARY KEY,"
        " source_name TEXT NOT NULL,"
        " target_name TEXT NOT NULL,"
        " source_key TEXT NOT NULL,"
        " target_key TEXT NOT NULL,"
        " n_seen INTEGER NOT NULL,"  # = number of index files citing the pair
        " UNIQUE(source_name, target_name))")
    rows = []
    for (src, dst), n in pairs.items():
        sk, dk = xref_key(src), xref_key(dst)
        if not sk or not dk:
            continue
        rows.append((src, dst, sk, dk, n))
    conn.executemany(
        "INSERT OR IGNORE INTO name_xrefs (source_name, target_name,"
        " source_key, target_key, n_seen) VALUES (?,?,?,?,?)", rows)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_xrefs_source"
                 " ON name_xrefs(source_key)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_xrefs_target"
                 " ON name_xrefs(target_key)")
    conn.commit()
    if not quiet:
        print(f"indexrefs: wrote {len(rows)} pairs to name_xrefs",
              file=sys.stderr)
    return len(rows)


def _index_files(indexes_dir: str) -> int:
    """How many index files `harvest` would read under the directory."""
    return sum(1 for _root, _dirs, files in os.walk(indexes_dir)
               for fn in files if fn.endswith(".txt"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("db", help="path to rolls.db")
    ap.add_argument("--indexes", default=None,
                    help="directory of index volumes"
                         " (default REF/indexes, where this is run)")
    ap.add_argument("--without-indexes", action="store_true",
                    help="harvest the printed_index tables alone")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    # The index files were skipped, silently, wherever the directory was not
    # there, and the default is relative to where this is run: a checkout's
    # root holds REF/indexes (tracked, 363 files), any other directory does
    # not. Measured on the served corpus, 2026-11-08, with this rule: the
    # files read, 97,315 rows, the served table row for row; skipped,
    # 74,865, 22,450 pairs gone and 16,238 with a lower n_seen, which the
    # families layer's two-volume test reads; exit 0 either way. A file
    # that could not be read was skipped the same way. So the directory
    # must be there and hold index files, each of which is read, or the
    # printed indexes alone must be asked for; every refusal comes before
    # the corpus is opened, so nothing is written.
    if args.without_indexes and args.indexes:
        print("indexrefs: --indexes and --without-indexes ask for two"
              " harvests. Nothing written.", file=sys.stderr)
        return 2
    indexes = None if args.without_indexes else (args.indexes or "REF/indexes")
    if indexes is not None:
        if not os.path.isdir(indexes):
            print(f"indexrefs: no index directory at {indexes!r}"
                  f" ({os.path.abspath(indexes)}). Point --indexes at it, or"
                  " pass --without-indexes to harvest the printed indexes"
                  " alone. Nothing written.", file=sys.stderr)
            return 2
        if not _index_files(indexes):
            print(f"indexrefs: {indexes!r} holds no index file (*.txt)."
                  " Nothing written.", file=sys.stderr)
            return 2
    pairs = Counter()
    if indexes is not None:
        try:
            pairs += harvest(indexes, quiet=args.quiet, strict=True)
        except OSError as e:
            print(f"indexrefs: {e}. Nothing written.", file=sys.stderr)
            return 2
    conn = db_connect(args.db)
    pairs += harvest_printed_index(conn, quiet=args.quiet)
    try:
        n = write_table(conn, pairs, quiet=args.quiet)
    finally:
        conn.close()
    return 0 if n else 1


if __name__ == "__main__":
    raise SystemExit(main())
