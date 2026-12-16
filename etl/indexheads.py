"""The volume editors' own subject heads, repaired, then carried to every entry.

WHY THIS LAYER AND NOT THE OTHER TWO

Three tagging layers exist and only the weakest one reaches the reader:

    printed-index subjects   163,483 entries (28%)   6,108 editor heads
    keyword themes           396,104 entries (68%)   11 buckets, 'other' = 27%
    taxonomy + entry_tag     0 entries               99 Wikidata-matched leaves

The 6,108 heads are the only subject vocabulary in this project that a person
who had READ the rolls produced, and they are 555 times deeper than the eleven
keyword themes. They cover 28% of the corpus because an editor indexed the
volume in front of them, not because the other 72% is about nothing. This
module takes that vocabulary, repairs the OCR damage in it, and applies it to
the entries no editor ever screened.

THE THREE THINGS IT DOES, IN ORDER

1. REPAIR (``repairs``).  The heads are scanned text and carry scanned text's
   damage at scale: ``Treland`` is filed on 2,727 entries and is Ireland; 272
   heads are used exactly once. Two channels, both proposals:

     head-fold   a rare head that is a misreading of a common one, on the
                 shared ``misreading_of`` test plus an equal consonant
                 skeleton -- the same instrument every other "these are one
                 thing" decision in the project uses.
     lexicon     a head whose own word is rare in the corpus when a near
                 neighbour of it is an order of magnitude commoner. This is
                 the channel that finds Treland, because the head it should
                 fold onto is not another head: no editor ever printed
                 "Ireland", so there is nothing to fold ONTO and the evidence
                 has to come from the corpus's own vocabulary.

   Nothing is merged. Rows land in data/aalt/index_head_repairs.csv with
   decided_by and status, and a human rules. The repair is used only to widen
   what a head MATCHES, which is a recall device and reversible; the tag keeps
   the editor's printed spelling until someone confirms otherwise.

2. PROPAGATE (``propagate``).  Every head becomes a node in ``taxonomy`` and
   every entry whose text says the head -- in any spelling the consonant
   skeleton reaches -- gets an ``entry_tag`` row. Every row states its source:

     index-stated    the volume editor filed this entry there. Authoritative.
     text-inferred   we matched it. A proposal.

3. MEASURE (``evaluate``).  The 163,483 index-stated entries are a held-out
   test set with the editors' own answers on it. Infer tags for them as if
   they were untagged and score per tag. A tag under MIN_PRECISION ships
   index-stated only and is excluded from inference, so the propagation is
   gated on its own measured error rate rather than on hope.

   The precision number is a FLOOR, not an estimate. An editor indexed
   selectively; an entry that says "Exchequer" and was not filed under
   Exchequer counts here as a false positive even when the tag is right. What
   the number bounds is how often the machine says something the editor, given
   the same entry, did not.

WHY THE SKELETON AND NOT THE STRING

etl/phonetic.py's consonant skeleton already holds every word in the corpus
(word_vocab, 422,992 rows) and folds the scribal and OCR variation the
calendar is full of -- appointment/apntmnt, ralph/ralf. Matching through it is
what lets a damaged entry still find its head. It over-merges on short words,
so single-token heads below MIN_TOKEN_LEN are matched literally instead, and
whatever over-merge survives that is caught by the per-tag precision gate.

    python3 -m etl.indexheads --db data/rolls_public_demo.db --repairs
    python3 -m etl.indexheads --db data/rolls_public_demo.db --scan
    python3 -m etl.indexheads --db data/rolls_public_demo.db --evaluate
    python3 -m etl.indexheads --db data/rolls_public_demo.db --apply
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import re
import sys
import time

from etl.db import connect
from etl.io import upsert_decision_csv
from etl.phonetic import skeleton
from etl.subjectvocab import normalize_head, singular, term_tokens
from etl.textnorm import misreading_of, slugify
from etl.vouch import Vouchers

# ---- repair thresholds ----------------------------------------------------
# A head used this often is the surviving spelling, not the variant.
HEAD_MIN = 50
# A head used this rarely is a candidate variant of one.
TAIL_MAX = 20
# A single-word head this common in the corpus is vouched for by the corpus and
# is never "corrected", however odd it looks.
LEX_COMMON = 5000
# A neighbour must be this many times commoner than the head's own word before
# the difference is evidence of a misreading rather than of two real words.
LEX_RATIO = 20
# ... and never less often than this in absolute terms.
LEX_FLOOR = 1000
# The shortest head the lexicon channel may touch. Below six letters the
# edit-distance-1 neighbourhood of an English word is crowded -- 'goda' is one
# letter from 'good', 'soda', 'coda' and 'gods' -- so the commonest neighbour
# says nothing about which word was on the page. Measured: at five letters and
# under the channel proposed Beets->Been, Nera->Near, Pose->Pope and Obie->Robe,
# none of them corrections. At six and over the neighbourhood is sparse enough
# that the frequency gap is the evidence it looks like.
MIN_LEX_LEN = 6

# ---- matching thresholds --------------------------------------------------
# Below four letters the consonant skeleton over-merges badly (Lacy/Lucy ->
# 'ls' in the pure-frame form), so short single-token heads match literally.
MIN_TOKEN_LEN = 4
# Below this many predictions in the held-out set, a precision is noise.
MIN_SUPPORT = 10
# The bar a tag must clear to be applied to entries no editor indexed.
MIN_PRECISION = 0.80

REPAIRS_CSV = "data/aalt/index_head_repairs.csv"
SCORES_CSV = "data/aalt/index_tag_scores.csv"
SCAN_DB = "data/db.nosync/tagging_scan.db"

REPAIR_COLS = ["head", "uses", "proposal", "channel", "evidence",
               "confidence", "decided_by", "status", "note"]

_WORD = re.compile(r"[A-Za-z][A-Za-z'-]+")
_STOP = {"and", "of", "the", "in", "to", "for", "with", "de", "la", "le"}


# ---------------------------------------------------------------------------
# the editors' vocabulary
# ---------------------------------------------------------------------------

def heads(conn) -> dict:
    """{printed head -> entries the editors filed under it}."""
    return {r[0]: r[1] for r in conn.execute(
        "SELECT subject, count(DISTINCT entry_id) FROM entry_subjects"
        " GROUP BY 1")}


def corpus_words(conn) -> dict:
    """{word -> corpus frequency}, the lexicon the repair argues from."""
    return {r[0]: r[1] for r in conn.execute(
        "SELECT word, freq FROM word_vocab")}


# ---------------------------------------------------------------------------
# 1. repair
# ---------------------------------------------------------------------------

def _deletion_index(freq: dict, floor: int) -> dict:
    """{word with one letter deleted -> the commonest word it came from}.

    Two words a single misread letter apart share a deletion variant, so this
    turns "what common word is this head a misreading of" from a scan of
    422,992 words per head into two dict lookups. Only words the corpus uses
    at least `floor` times are indexed: the answer has to be a word the rolls
    really say."""
    idx: dict = {}
    for w, f in freq.items():
        if f < floor or len(w) < MIN_TOKEN_LEN:
            continue
        for v in [w] + [w[:i] + w[i + 1:] for i in range(len(w))]:
            if freq.get(idx.get(v), 0) < f:
                idx[v] = w
    return idx


def repairs(conn, quiet: bool = True) -> tuple:
    """Proposed corrections to the printed heads, and what was refused.

    -> (proposals, refusals) where refusals counts, per authority, the
    corrections etl.vouch declined. Both are reported: a repair pass that
    prints only what it wants to change cannot be audited for what it wanted
    to change and should not have."""
    use = heads(conn)
    freq = corpus_words(conn)
    lex = _deletion_index(freq, LEX_FLOOR)
    guard = Vouchers(conn, freq=freq)
    if not guard.has_lexicon and not quiet:
        print("WARNING: no system word list -- the dictionary authority is "
              "OFF and real words may be 'corrected'", file=sys.stderr)
    refused: collections.Counter = collections.Counter()
    big = {h: n for h, n in use.items() if n >= HEAD_MIN}
    by_skel: dict = collections.defaultdict(list)
    for h in big:
        by_skel[tuple(skeleton(t) for t in term_tokens(h))].append(h)

    out = []
    for head, n in sorted(use.items(), key=lambda kv: -kv[1]):
        toks = term_tokens(head)
        if not toks:
            continue
        key = tuple(skeleton(t) for t in toks)
        low = head.lower()

        # channel 1: a rare head that is a misreading of a common one.
        if n <= TAIL_MAX:
            cands = [c for c in by_skel.get(key, ()) if c.lower() != low]
            cands += [c for c in big
                      if c.lower() != low and len(c) == len(head)
                      and misreading_of(c.lower(), low, 1)]
            best = max(set(cands), key=lambda c: use[c], default=None)
            if best and use[best] >= HEAD_MIN:
                bt = term_tokens(best)
                if len(toks) == 1 and len(bt) == 1:
                    why = guard.refuses(toks[0], bt[0])
                    if why:
                        refused[f"head-fold/{why}"] += 1
                        continue
                out.append(dict(
                    head=head, uses=n, proposal=best, channel="head-fold",
                    evidence=f"{use[best]} uses vs {n}; "
                             + ("same skeleton" if skeleton(term_tokens(best)[0])
                                == key[0] else "one letter apart"),
                    confidence="inferred" if use[best] >= 10 * n else "uncertain",
                    decided_by="etl.indexheads", status="proposed", note=""))
                continue

        # channel 2: the corpus's own vocabulary knows a commoner neighbour.
        if len(toks) != 1:
            continue
        w = toks[0]
        f = freq.get(w, 0)
        if f >= LEX_COMMON or len(w) < MIN_LEX_LEN:
            continue
        rival, rf = None, 0
        for v in [w] + [w[:i] + w[i + 1:] for i in range(len(w))]:
            cand = lex.get(v)
            if not cand or cand == w:
                continue
            cf = freq.get(cand, 0)
            if cf <= max(rf, f * LEX_RATIO, LEX_FLOOR):
                continue
            if abs(len(cand) - len(w)) > 1 or not misreading_of(cand, w, 1):
                continue
            why = guard.refuses(w, cand)
            if why:
                refused[f"lexicon/{why}"] += 1
                continue
            rival, rf = cand, cf
        if rival:
            out.append(dict(
                head=head, uses=n, proposal=rival.title(), channel="lexicon",
                evidence=f"corpus says '{rival}' {rf:,} times, '{w}' {f:,};"
                         f" rival vouched by {guard.vouch(rival) or 'corpus only'}",
                confidence="inferred" if rf >= 50 * max(f, 1) else "uncertain",
                decided_by="etl.indexheads", status="proposed", note=""))
    if not quiet:
        print(f"{len(out)} head repairs proposed, "
              f"{sum(refused.values())} refused by etl.vouch", file=sys.stderr)
        for k, n in refused.most_common():
            print(f"    refused {n:5,}  {k}", file=sys.stderr)
    return out, refused


def alias_map(path: str = REPAIRS_CSV) -> dict:
    """{printed head -> [extra spellings to match on]}.

    A proposal widens what a head MATCHES and never renames it: matching more
    spellings is reversible and costs only recall if wrong, where renaming a
    tag would put the machine's reading in the editor's mouth. A curator's
    'rejected' is honoured; everything else is used for recall."""
    out: dict = collections.defaultdict(list)
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if (r.get("status") or "").strip().lower() == "rejected":
                continue
            h, p = (r.get("head") or "").strip(), (r.get("proposal") or "").strip()
            if h and p:
                out[h].append(p)
    return dict(out)


# ---------------------------------------------------------------------------
# 2. the matcher
# ---------------------------------------------------------------------------

def tag_id_for(head: str) -> str:
    return slugify(normalize_head(head))


class Matcher:
    """Head vocabulary as two indexes over the corpus's words, and it reports
    WHICH one fired.

    The distinction is the whole measurement. A literal hit means the entry
    says the editor's word; a skeleton hit means it says something the
    consonant frame folds onto that word, which is what reaches OCR damage and
    scribal variation -- and also what over-merges. Measured on this corpus the
    skeleton alone puts 26 tags on the average entry, because `Land`, `Lands`
    and `Laundes` share a frame and fire on 31% of entries. Recording the
    channel per hit lets the per-tag score say whether the reach was worth the
    noise for that tag, instead of the two being averaged into one number that
    describes neither."""

    def __init__(self, conn, use: dict, aliases: dict):
        self.by_lit: dict = collections.defaultdict(set)
        self.by_key: dict = collections.defaultdict(set)
        self.lit_len: dict = collections.defaultdict(set)
        self.skel_len: dict = collections.defaultdict(set)
        for head in use:
            tag = tag_id_for(head)
            for spelling in [head] + aliases.get(head, []):
                toks = term_tokens(spelling)
                if not toks or not all(toks):
                    continue
                self.by_lit[toks].add(tag)
                self.lit_len[toks[0]].add(len(toks))
                # Below MIN_TOKEN_LEN a single-token head is matched literally
                # only: the consonant frame of a short word reaches half the
                # lexicon ('gaol' -> 'gal') and cannot be the basis of a tag.
                if len(toks) == 1 and len(toks[0]) < MIN_TOKEN_LEN:
                    continue
                key = tuple(skeleton(t) for t in toks)
                if not all(key):
                    continue
                self.by_key[key].add(tag)
                self.skel_len[key[0]].add(len(key))

        # Only words that can reach a head are worth resolving; everything
        # else is invisible to the scan, which is what keeps a 48-million-token
        # pass to one dict lookup per word.
        # EVERY token of every head, not just the first: a word absent from
        # this map reads as a gap in the token stream and breaks contiguity,
        # so keying on first tokens alone made all 506 multi-word heads
        # unmatchable ("Customs and subsidies" scored 0 predictions because
        # 'and' never resolved).
        want_lit = {t for toks in self.by_lit for t in toks}
        want_skel = {sk for key in self.by_key for sk in key}
        self.word2key: dict = {}
        for word, in conn.execute("SELECT word FROM word_vocab"):
            sing = singular(word)
            skel = skeleton(sing)
            if sing in want_lit or skel in want_skel:
                self.word2key[word] = (sing, skel)
        # word_vocab drops the grammar words, so 'and', 'of' and 'the' are
        # absent from it -- and term_tokens KEEPS them, because "hue and cry"
        # is three consecutive words in an entry. Without seeding them here a
        # head containing one has a permanent gap in the token stream and can
        # never match: that is why "Customs and subsidies", filed on 1,227
        # entries, scored zero predictions.
        for tok in want_lit:
            self.word2key.setdefault(tok, (tok, skeleton(tok)))
            self.word2key.setdefault(tok + "s", (tok, skeleton(tok)))

    def tags(self, text: str) -> dict:
        """{tag_id -> 'literal' | 'skeleton'} for one entry's text.

        A tag reached both ways is reported as literal, the stronger claim."""
        w2k = self.word2key
        res = [w2k.get(w) for w in _WORD.findall(text.lower())]
        n = len(res)
        out: dict = {}
        for i, r in enumerate(res):
            if r is None:
                continue
            sing, skel = r
            for size in self.lit_len.get(sing, ()):
                if i + size > n or any(x is None for x in res[i:i + size]):
                    continue
                for tag in self.by_lit.get(tuple(x[0] for x in res[i:i + size]), ()):
                    out[tag] = "literal"
            for size in self.skel_len.get(skel, ()):
                if i + size > n or any(x is None for x in res[i:i + size]):
                    continue
                for tag in self.by_key.get(tuple(x[1] for x in res[i:i + size]), ()):
                    out.setdefault(tag, "skeleton")
        return out


# ---------------------------------------------------------------------------
# 3. the corpus scan, into a sidecar so the served corpus is never locked
# ---------------------------------------------------------------------------

def scan(conn, scan_db: str = SCAN_DB, chunk: int = 20000,
         progress=None) -> dict:
    """Match every entry against the head vocabulary; results to the sidecar.

    Read in id ranges rather than one cursor: a single SELECT over 584,660
    rows holds a shared lock for the whole pass and the live site writes
    entry_flags through the same file."""
    use = heads(conn)
    m = Matcher(conn, use, alias_map())
    side = connect(scan_db)
    side.executescript(
        "PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;"
        "DROP TABLE IF EXISTS scan_hit;"
        "CREATE TABLE scan_hit (entry_id INTEGER NOT NULL, tag_id TEXT NOT NULL);")
    last, seen, hits, t0 = 0, 0, 0, time.time()
    buf = []
    while True:
        rows = conn.execute(
            "SELECT id, entry_text FROM entries WHERE id > ?"
            " ORDER BY id LIMIT ?", (last, chunk)).fetchall()
        if not rows:
            break
        for eid, text in rows:
            last = eid
            seen += 1
            for tag in m.tags(text or ""):
                buf.append((eid, tag))
        hits += len(buf)
        side.executemany("INSERT INTO scan_hit (entry_id, tag_id) VALUES (?,?)", buf)
        side.commit()
        buf = []
        if progress:
            progress(seen, hits, time.time() - t0)
    side.executescript(
        "CREATE INDEX idx_scan_tag ON scan_hit(tag_id, entry_id);"
        "CREATE INDEX idx_scan_entry ON scan_hit(entry_id);")
    side.commit()
    side.close()
    return {"entries": seen, "hits": hits, "heads": len(use),
            "seconds": round(time.time() - t0)}


def copy_stated(conn, scan_db: str = SCAN_DB) -> int:
    """The editors' answers, beside the machine's, in the sidecar.

    The VOLUME comes too, and it is what makes the measurement fair. No two
    editors indexed alike -- the median volume files 35 subject heads and one
    files 327 -- so an entry from a volume whose editor never used a head at
    all says nothing about whether that head fits it. Counting such an entry
    as a false positive measures the editor's choice of headings, not our
    matching. `tag_volume` records, per head, the volumes whose editor
    actually used it, and the score is taken only there."""
    side = connect(scan_db)
    side.executescript(
        "DROP TABLE IF EXISTS stated;"
        "CREATE TABLE stated (entry_id INTEGER NOT NULL, tag_id TEXT NOT NULL,"
        " head TEXT NOT NULL, volume_id INTEGER, confidence TEXT);"
        "DROP TABLE IF EXISTS entry_volume;"
        "CREATE TABLE entry_volume (entry_id INTEGER PRIMARY KEY,"
        " volume_id INTEGER);")
    # CONFIDENCE COMES TOO. entry_subjects records whether the editor's page
    # reference can only mean this entry (`exact`, the page held one entry) or
    # might mean a neighbour (`inferred`, the median page holds six). Dropping
    # it here is what left `entry_tag.basis` saying only 'index' for all
    # 251,610 rows, so the web layer could not tell a precise citation from
    # page proximity and /tag/murage published 1,733 entries of which 142
    # mention murage. `exact` wins a tie: if any of the editor's citations of
    # this head lands on a page holding only this entry, the filing is precise.
    rows: dict = {}
    for r in conn.execute(
            "SELECT s.entry_id, s.subject, e.volume_id, s.confidence"
            " FROM entry_subjects s JOIN entries e ON e.id = s.entry_id"):
        key = (r[0], tag_id_for(r[1]))
        prev = rows.get(key)
        if prev is None or (r[3] == "exact" and prev[2] != "exact"):
            rows[key] = (r[1], r[2], r[3])
    side.executemany("INSERT INTO stated VALUES (?,?,?,?,?)",
                     [(e, t, h, v, c) for (e, t), (h, v, c) in rows.items()])
    side.executemany("INSERT OR IGNORE INTO entry_volume VALUES (?,?)",
                     [(r[0], r[1]) for r in conn.execute(
                         "SELECT id, volume_id FROM entries")])
    side.executescript(
        "CREATE INDEX idx_stated_tag ON stated(tag_id, entry_id);"
        "CREATE INDEX idx_stated_entry ON stated(entry_id);"
        "DROP TABLE IF EXISTS tag_volume;"
        "CREATE TABLE tag_volume AS SELECT DISTINCT tag_id, volume_id"
        "  FROM stated WHERE volume_id IS NOT NULL;"
        "CREATE INDEX idx_tagvol ON tag_volume(tag_id, volume_id);")
    side.commit()
    side.close()
    return len(rows)


# ---------------------------------------------------------------------------
# 3b. does the entry's own text say the editor's word
# ---------------------------------------------------------------------------

def confirm_stated(conn, scan_db: str = SCAN_DB, chunk: int = 5000,
                   deadline: float | None = None, progress=None) -> tuple:
    """For every index-stated (entry, tag) pair: does THAT ENTRY'S text contain
    the editor's own head word? -> (pairs_tested, confirmed, finished)

    WHY THIS IS NOT `scan_hit`. The corpus scan matches every head against
    every entry through `alias_map`, which deliberately widens a head to the
    spellings a repair proposed -- so the tag `wiiliam` matches text saying
    "william" and takes 140,287 literal hits off 7 index citations. That is
    the right trade for RECALL, where a wrong alias costs only a missed entry,
    and the wrong one here: this pass exists to say whether the editor's
    filing is corroborated, and an alias would let a head be corroborated by a
    word the editor did not print. So the match is on the head's OWN spelling
    and nothing else.

    It is a plural fold, not a stemmer (`singular`), because the editors print
    heads plural and the entries say the singular; and multi-word heads must
    appear as CONSECUTIVE words, so "Customs and subsidies" is not confirmed
    by an entry that happens to say both.

    Resumable by entry id, like every other pass over this corpus, because a
    long job on this machine is reaped: `place`/`mark` in scripts/tag_corpus.py
    keep the position and this returns False when its deadline passes.
    """
    side = connect(scan_db)
    side.executescript(
        "PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;"
        "CREATE TABLE IF NOT EXISTS stated_text (entry_id INTEGER NOT NULL,"
        " tag_id TEXT NOT NULL, PRIMARY KEY (entry_id, tag_id));"
        "CREATE TABLE IF NOT EXISTS confirm_at (id INTEGER PRIMARY KEY,"
        " last_id INTEGER NOT NULL);")
    last = (side.execute("SELECT last_id FROM confirm_at WHERE id=1").fetchone()
            or (0,))[0]

    # the head's own tokens, per tag. No aliases.
    want: dict = {}
    for tag_id, head in side.execute(
            "SELECT tag_id, head FROM stated GROUP BY tag_id"):
        toks = term_tokens(head)
        if toks and all(toks):
            want[tag_id] = toks

    # which tags the editors put on each entry, for the entries at hand only
    tested = confirmed = 0
    finished = False
    while True:
        eids = [r[0] for r in side.execute(
            "SELECT DISTINCT entry_id FROM stated WHERE entry_id > ?"
            " ORDER BY entry_id LIMIT ?", (last, chunk))]
        if not eids:
            finished = True
            break
        tags: dict = collections.defaultdict(list)
        qs = ",".join("?" * len(eids))
        for e, t in side.execute(
                f"SELECT entry_id, tag_id FROM stated WHERE entry_id IN ({qs})",
                eids):
            if t in want:
                tags[e].append(t)
        texts = dict(conn.execute(
            f"SELECT id, entry_text FROM entries WHERE id IN ({qs})", eids))
        hits = []
        for eid in eids:
            toks = [singular(w) for w in _WORD.findall(
                (texts.get(eid) or "").lower())]
            one = set(toks)
            for tag in tags.get(eid, ()):
                w = want[tag]
                tested += 1
                if len(w) == 1:
                    ok = w[0] in one
                else:
                    n = len(w)
                    ok = any(tuple(toks[i:i + n]) == w
                             for i in range(len(toks) - n + 1))
                if ok:
                    hits.append((eid, tag))
        if hits:
            side.executemany(
                "INSERT OR IGNORE INTO stated_text VALUES (?,?)", hits)
            confirmed += len(hits)
        last = eids[-1]
        side.execute("INSERT OR REPLACE INTO confirm_at VALUES (1,?)", (last,))
        side.commit()
        if progress:
            progress(last, tested, confirmed)
        if deadline is not None and time.time() > deadline:
            break
    if finished:
        side.executescript(
            "CREATE INDEX IF NOT EXISTS idx_stated_text_tag"
            "  ON stated_text(tag_id, entry_id);")
        side.commit()
    side.close()
    return tested, confirmed, finished


# ---------------------------------------------------------------------------
# 4. the held-out measurement
# ---------------------------------------------------------------------------

def evaluate(scan_db: str = SCAN_DB) -> list:
    """Per-tag precision and recall over the entries the editors indexed.

    The test set is every entry carrying at least one index-stated subject.
    Inside it a prediction the editor did not make is a false positive and a
    head the editor filed that we missed is a false negative.

    Scored TWICE per tag, once on literal hits alone and once on literal plus
    skeleton, because the two channels are different bets and a tag can be
    worth making on one and not the other. The verdict then picks the widest
    channel that still clears MIN_PRECISION, so a tag keeps as much reach as
    it can pay for and no more.

    The precision figure is a FLOOR. An editor indexed selectively, so an
    entry that says "Exchequer" and was not filed under Exchequer scores as a
    false positive even where the tag is right. What it bounds is how often
    the machine says something the editor, given the same entry, did not."""
    side = connect(scan_db)
    side.execute("DROP TABLE IF EXISTS test_entry")
    side.execute("CREATE TABLE test_entry (entry_id INTEGER PRIMARY KEY,"
                 " volume_id INTEGER)")
    side.execute("INSERT INTO test_entry SELECT DISTINCT entry_id, volume_id"
                 " FROM stated")
    side.execute("CREATE INDEX idx_test_vol ON test_entry(volume_id)")
    side.commit()
    label = {r[0]: r[1] for r in side.execute(
        "SELECT tag_id, head FROM stated GROUP BY tag_id")}
    stated = dict(side.execute("SELECT tag_id, count(DISTINCT entry_id)"
                               " FROM stated GROUP BY 1"))
    vols = dict(side.execute("SELECT tag_id, count(*) FROM tag_volume GROUP BY 1"))

    def counts(where: str, fair: bool) -> tuple:
        """Predictions and true positives per tag.

        `fair` restricts the denominator to volumes whose editor used the
        head; without it a tag is charged for every volume that simply
        indexed something else."""
        join = (" JOIN tag_volume tv ON tv.tag_id=h.tag_id"
                " AND tv.volume_id=t.volume_id") if fair else ""
        pred = dict(side.execute(
            f"SELECT h.tag_id, count(DISTINCT h.entry_id) FROM scan_hit h"
            f" JOIN test_entry t ON t.entry_id=h.entry_id{join}"
            f" WHERE {where} GROUP BY 1"))
        tp = dict(side.execute(
            f"SELECT s.tag_id, count(DISTINCT s.entry_id) FROM stated s"
            f" JOIN scan_hit h ON h.entry_id=s.entry_id AND h.tag_id=s.tag_id"
            f" WHERE {where} GROUP BY 1"))
        return pred, tp

    pred_l, tp_l = counts("h.how='literal'", True)
    pred_b, tp_b = counts("1=1", True)
    naive_l, _ = counts("h.how='literal'", False)
    naive_b, _ = counts("1=1", False)
    corpus_l = dict(side.execute("SELECT tag_id, count(DISTINCT entry_id)"
                                 " FROM scan_hit WHERE how='literal' GROUP BY 1"))
    corpus_b = dict(side.execute("SELECT tag_id, count(DISTINCT entry_id)"
                                 " FROM scan_hit GROUP BY 1"))
    side.close()

    rows = []
    for tag in sorted(set(stated) | set(pred_b)):
        s_n = stated.get(tag, 0)
        pl, tl = pred_l.get(tag, 0), tp_l.get(tag, 0)
        pb, tb = pred_b.get(tag, 0), tp_b.get(tag, 0)
        prec_l = tl / pl if pl else None
        prec_b = tb / pb if pb else None
        # widest channel that pays for itself
        if pb >= MIN_SUPPORT and prec_b is not None and prec_b >= MIN_PRECISION:
            chan, prec, rec, pn, tn = "both", prec_b, tb / s_n if s_n else 0, pb, tb
        elif pl >= MIN_SUPPORT and prec_l is not None and prec_l >= MIN_PRECISION:
            chan, prec, rec, pn, tn = "literal", prec_l, tl / s_n if s_n else 0, pl, tl
        else:
            chan = "none"
            prec = prec_l if pl >= MIN_SUPPORT else prec_b
            rec, pn, tn = (tb / s_n if s_n else 0), pb, tb
        rows.append({
            "tag_id": tag, "head": label.get(tag, tag),
            "stated_entries": s_n,
            "predicted_in_test": pn, "true_positive": tn,
            "false_positive": pn - tn, "false_negative": s_n - tn,
            "precision": round(prec, 4) if prec is not None else "",
            "recall": round(rec, 4),
            "precision_literal": round(prec_l, 4) if prec_l is not None else "",
            "precision_both": round(prec_b, 4) if prec_b is not None else "",
            "predicted_literal": pl, "predicted_both": pb,
            "corpus_hits_literal": corpus_l.get(tag, 0),
            "corpus_hits_both": corpus_b.get(tag, 0),
            "precision_literal_allvols": (
                round(tp_l.get(tag, 0) / naive_l[tag], 4)
                if naive_l.get(tag) else ""),
            "editor_volumes": vols.get(tag, 0),
            "channel": chan,
            "verdict": ("inference allowed" if chan != "none" else
                        ("index-stated only (too few predictions to score)"
                         if max(pl, pb) < MIN_SUPPORT
                         else "index-stated only (precision below bar)"))})
    rows.sort(key=lambda r: -r["stated_entries"])
    return rows


def allowed_tags(scores: list) -> set:
    return {r["tag_id"] for r in scores if r["verdict"] == "inference allowed"}


# ---------------------------------------------------------------------------
# 5. write the tags
# ---------------------------------------------------------------------------

_TAXO_SQL = (
    "INSERT OR IGNORE INTO taxonomy (tag_id, parent_id, facet, label, depth,"
    " wikidata_qid, aat_id, definition, n_entries, kind)"
    " VALUES (?,NULL,'subject',?,0,NULL,NULL,NULL,?,'leaf')")


def apply(conn, scores: list, scan_db: str = SCAN_DB, chunk: int = 50000,
          progress=None) -> dict:
    """Head nodes into ``taxonomy``; index-stated then text-inferred rows into
    ``entry_tag``. Only INSERTs, and only ever its own rows are cleared."""
    use = heads(conn)
    keep = allowed_tags(scores)

    # (a) every head becomes a node. A head whose slug is already a taxonomy
    # leaf (the editors' "Outlawry" and the authority map's 'outlawry' are one
    # concept) reuses that node, so the tag rolls up its facet instead of
    # standing alone.
    existing = {r[0]: r[1] for r in conn.execute("SELECT tag_id, facet FROM taxonomy")}
    added = 0
    for head, n in use.items():
        tag = tag_id_for(head)
        if tag in existing:
            continue
        conn.execute(_TAXO_SQL, (tag, head, n))
        conn.execute("INSERT OR IGNORE INTO taxonomy_closure"
                     " (ancestor, descendant, depth) VALUES (?,?,0)", (tag, tag))
        existing[tag] = "subject"
        added += 1
    conn.commit()

    # (b) clear only this module's rows, then write them back. A corpus that
    # has never been tagged has no entry_tag at all and this used to die on
    # the DELETE; the schema comes from etl.entrytags, which owns it, rather
    # than being restated here.
    from .entrytags import SCHEMA as ENTRY_TAG_SCHEMA
    conn.executescript(ENTRY_TAG_SCHEMA)
    conn.execute("DELETE FROM entry_tag WHERE basis IN ('index','skeleton')")
    conn.commit()

    side = connect(scan_db)
    n_stated = _insert(conn, side.execute(
        "SELECT DISTINCT entry_id, tag_id FROM stated"),
        existing, "index", "index-stated", chunk, progress)
    side.execute("DROP TABLE IF EXISTS allowed")
    side.execute("CREATE TABLE allowed (tag_id TEXT PRIMARY KEY)")
    side.executemany("INSERT INTO allowed VALUES (?)", [(t,) for t in keep])
    side.commit()
    n_inferred = _insert(conn, side.execute(
        "SELECT DISTINCT h.entry_id, h.tag_id FROM scan_hit h"
        " JOIN allowed a ON a.tag_id = h.tag_id"),
        existing, "skeleton", "text-inferred", chunk, progress)
    side.close()
    return {"taxonomy_nodes_added": added, "index_stated": n_stated,
            "text_inferred": n_inferred, "tags_allowed": len(keep),
            "tags_index_only": len(use) - len(keep)}


def _insert(conn, cursor, facet_of: dict, basis: str, source: str,
            chunk: int, progress=None) -> int:
    """Chunked, because the served corpus is 5.3 GB in rollback-journal mode
    and one transaction over a million rows would hold the write lock well
    past the site's reader timeout."""
    written, buf = 0, []
    sql = ("INSERT OR IGNORE INTO entry_tag"
           " (item_id, entry_id, facet, tag_id, basis, source)"
           " VALUES (?,?,?,?,?,?)")
    for entry_id, tag in cursor:
        # A negative item_id says "this tag is on the ENTRY, not on one act of
        # it" and can never collide with a real entry_items row.
        buf.append((-entry_id, entry_id, facet_of.get(tag, "subject"), tag,
                    basis, source))
        if len(buf) >= chunk:
            conn.executemany(sql, buf); conn.commit()
            written += len(buf); buf = []
            if progress:
                progress(source, written)
    if buf:
        conn.executemany(sql, buf); conn.commit()
        written += len(buf)
    return written


# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.indexheads", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/rolls_current.db")
    ap.add_argument("--repairs", action="store_true")
    ap.add_argument("--scan", action="store_true")
    ap.add_argument("--evaluate", action="store_true")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)

    if args.apply:
        conn = connect(args.db, timeout_ms=900_000)
    else:
        conn = connect(args.db, readonly=True, timeout_ms=900_000)

    if args.repairs:
        rows, _refused = repairs(conn, quiet=False)
        added = upsert_decision_csv(REPAIRS_CSV, REPAIR_COLS, rows, "head")
        print(f"{len(rows):,} repair proposals, {added:,} new in {REPAIRS_CSV}")
        for r in rows[:15]:
            print(f"  {r['head']:<24} -> {r['proposal']:<20} "
                  f"{r['channel']:<10} {r['evidence']}")
    if args.scan:
        copy_stated(conn)
        def tick(seen, hits, secs):
            print(f"  {seen:,} entries, {hits:,} hits, {secs:.0f}s", flush=True)
        print(scan(conn, progress=tick))
    if args.evaluate or args.apply:
        scores = evaluate()
        with open(SCORES_CSV, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(scores[0]))
            w.writeheader(); w.writerows(scores)
        ok = allowed_tags(scores)
        print(f"{len(scores):,} tags scored, {len(ok):,} clear "
              f"{MIN_PRECISION:.2f} precision -> {SCORES_CSV}")
    if args.apply:
        print(apply(conn, scores))
        # apply() clears and rewrites every row whose basis is 'index' or
        # 'skeleton', which on the served corpus is 274,625 of the 863,547 in
        # entry_tag, and etl.tagconfidence's verdict lives on those rows. Left
        # to itself this pass silently discards it: the tag page goes back to
        # ranking a page-level guess level with a statement, and /tag/murage
        # goes back to opening on ten entries that do not mention murage.
        #
        # So the two run together. One concept, one place, and nobody has to
        # remember the second command.
        conn.close()
        # apply() rebuilds the taxonomy from the RAW index heads, so every
        # confirmed repair is undone: `treland` comes back and /tag/ireland
        # 404s. foldheads puts them back, and it chains tagconfidence itself,
        # so this is the whole tail of the pass in the right order.
        from . import foldheads, subjectparents
        print("\nre-applying confirmed head repairs, which apply() just undid:")
        rc = foldheads.main([args.db])
        if rc:
            return rc
        # apply() writes every head as a root at depth 0, so the same rebuild
        # that restores the heads flattens the hierarchy over the biggest
        # fifty of them. Chained for the same reason tagconfidence is: one
        # concept, one place, nobody has to remember a third command.
        print("\nre-parenting the top-fifty heads onto the tree:")
        return subjectparents.main([args.db])
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
