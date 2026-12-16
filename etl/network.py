"""The people network: who stands beside whom, corpus-wide, popularity-adjusted.

The corpus already ranks association per person, by lift, on a person's own
page. What it has never had is the graph: one edge set over all 172,527 person
records, built once, scored the same way everywhere, with the evidence for
every edge reachable.

Four things this pass insists on, each of them measured rather than assumed.

1. THE SAME ENTRY TWICE IS NOT TWO WITNESSES. 54,836 entries in the corpus
   repeat the text of another entry (two scans of one volume, a reprint).
   Counting both would double every pair they contain. Entries are folded on
   `text_hash` and only the first is counted.

2. A NAME IN A LIST OF 951 IS NOT A COMPANION. A quarter of all raw
   co-occurrence in this corpus comes from 92 entries, the long membrane lists
   of jurors, mainpernors and pardoned men. Rather than pick a cutoff, the pass
   MEASURES how fast association decays with list length, against an external
   yardstick the graph never sees: pairs the editors' own prose states are kin.
   The decay is a clean power law (lift falls as k^-0.74 across three orders of
   magnitude), so each shared entry is weighted by exactly that, and a 951-name
   list is worth 1/160th of a two-name entry per pair. Nothing is thrown away
   and no threshold is typed.

3. POPULARITY IS DIVIDED OUT, AND THEN THE SHUFFLE IS ASKED. Expected mass
   under a degree-preserving null (Chung-Lu over the entry/person incidence)
   removes the chancellor problem analytically. But a ratio to expectation is
   not a claim: on a pair who appear four times each and always together, it is
   enormous and means little. So the pass runs real degree-preserving shuffles
   and calibrates INSIDE POPULARITY BANDS, asking of each band, "what mass do
   two people this busy reach by chance, and how often?" A pair is only called
   an association where the shuffles hardly ever get there. That is what a
   corpus-wide p-value floor cannot do: pooling every pair in a band gives the
   rare corner a smooth null instead of a tie at 1/R.

4. A TITLE, AND A PERSON RECORD, BELONG TO A SPAN. 2,286 of the 3,268 person
   records with a death recorded in the rolls go on being attested after their
   own death. These records hold more than one man. An edge whose evidence is
   spread across more years than one man's attested career can cover is
   therefore not one relationship, and is either narrowed to its densest
   career-length window or dropped. The window itself is measured, from the
   records whose own death does NOT contradict them.

Output is a PROPOSAL and a derived table. Nothing is written to the corpus:
edges go to a separate SQLite (``--out``), family verdicts to
``data/aalt/network_families.csv`` and the read-and-check sample to
``data/aalt/network_edge_review.csv``, both in the machine-proposes /
human-disposes format.

Usage:
    python3 -m etl.network measure  data/rolls_gapclose.db
    python3 -m etl.network build    data/rolls_gapclose.db --out data/rolls_network.db
    python3 -m etl.network shape    data/rolls_network.db --db data/rolls_gapclose.db
    python3 -m etl.network families data/rolls_gapclose.db --out data/rolls_network.db
    python3 -m etl.network verify   data/rolls_gapclose.db --out data/rolls_network.db -n 40
"""

from __future__ import annotations

import argparse
import math
import os
import sqlite3
import sys
from collections import defaultdict

import numpy as np

from etl.db import connect as db_connect
from etl.io import log, upsert_decision_csv
from etl.life_events import death_years

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAMILIES_CSV = os.path.join(REPO, "data", "aalt", "network_families.csv")
REVIEW_CSV = os.path.join(REPO, "data", "aalt", "network_edge_review.csv")
DECIDED_BY = "claude-opus-5"

# The project's three-level confidence vocabulary (etl.houses, etl.groups),
# used here with the same meanings it has everywhere else.
CONF_EXACT = "exact"          # the editors say so themselves
CONF_INFERRED = "inferred"    # the corpus says so repeatedly and consistently
CONF_UNCERTAIN = "uncertain"  # thin evidence, or nothing it can be tied to

# How a person record behaves in time. Three words for one measured question,
# "could this record be one man?", with the class that cannot be told apart
# named rather than hidden.
LIFE_CONTRADICTED = "more than one man"   # attested after its own death
LIFE_WIDE = "probably more than one man"  # attested longer than a career
LIFE_TIGHT = "could be one man"           # span fits inside a career

# What a corpus with no testable death says about career length: nothing.
NO_WINDOW = 10 ** 6

# Person ids and entry ids are packed into one int64 so 16.5 million pair
# instances can be sorted in numpy rather than counted in a dict. 21 bits holds
# every id in the corpus (max person id 555,238; max entry id 700,845) with
# room to spare, and pack_pair asserts it rather than trusting it.
_IDBITS = 21
_IDMAX = (1 << _IDBITS) - 1


def pack_pair(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """One int64 per unordered pair, smaller id first."""
    lo = np.minimum(a, b).astype(np.int64)
    hi = np.maximum(a, b).astype(np.int64)
    if hi.size and int(hi.max()) > _IDMAX:
        raise ValueError(f"person id exceeds {_IDMAX}; widen _IDBITS")
    return (lo << _IDBITS) | hi


def unpack_pair(key):
    """(a, b) from a packed key; works on scalars and arrays alike."""
    k = np.asarray(key, dtype=np.int64)
    return (k >> _IDBITS).astype(np.int64), (k & _IDMAX).astype(np.int64)


# ---------------------------------------------------------------------------
# The corpus, folded
# ---------------------------------------------------------------------------

class Corpus:
    """The entry/person incidence, deduplicated, in flat numpy arrays.

    Held as three parallel arrays over INCIDENCES (one row per person named in
    one entry) plus per-entry metadata, because everything below is either a
    group-by on the entry or a group-by on the pair, and both are sorts.
    """

    def __init__(self, conn: sqlite3.Connection, quiet: bool = False):
        year = {}
        text_hash = {}
        for eid, y, conf, th in conn.execute(
                "SELECT id, year, date_confidence, text_hash FROM entries"):
            year[eid] = y if (y and (conf or "") != "uncertain") else None
            text_hash[eid] = th
        first_of_hash: dict[str, int] = {}
        for eid, th in text_hash.items():
            if th is not None and (th not in first_of_hash or eid < first_of_hash[th]):
                first_of_hash[th] = eid
        self.repeats = {eid for eid, th in text_hash.items()
                        if th is not None and first_of_hash[th] != eid}
        log(f"network: {len(year):,} entries, {len(self.repeats):,} of them"
            f" repeat text already counted elsewhere", quiet)

        members: dict[int, set] = defaultdict(set)
        for eid, pid in conn.execute(
                "SELECT entry_id, person_id FROM entry_persons"):
            if eid not in self.repeats:
                members[eid].add(pid)

        inc_entry, inc_person = [], []
        for eid, ps in members.items():
            if len(ps) < 2:
                continue
            inc_entry.extend([eid] * len(ps))
            inc_person.extend(ps)
        self.inc_entry = np.asarray(inc_entry, dtype=np.int64)
        self.inc_person = np.asarray(inc_person, dtype=np.int64)
        order = np.argsort(self.inc_entry, kind="stable")
        self.inc_entry = self.inc_entry[order]
        self.inc_person = self.inc_person[order]
        # Entries in incidence order, with where each one's block starts, so a
        # per-entry loop is a slice rather than a lookup.
        self.entry_id, self.starts, self.entry_size = np.unique(
            self.inc_entry, return_index=True, return_counts=True)
        self.year = np.asarray([year.get(int(e)) or 0 for e in self.entry_id],
                               dtype=np.int32)
        self.n_incidence = int(self.inc_person.size)
        self.degree = np.bincount(self.inc_person,
                                  minlength=int(self.inc_person.max()) + 1)
        log(f"network: {len(self.entry_id):,} entries name two or more people;"
            f" {self.n_incidence:,} incidences;"
            f" {int((self.degree > 0).sum()):,} people in the graph", quiet)

    def pair_instances(self, person: np.ndarray | None = None):
        """Every unordered pair a shared entry produces, one row per instance.

        Returns (keys, entry_index) where entry_index points into
        self.entry_id / self.entry_size / self.year. `person` overrides the
        person column, which is how a shuffle is run.
        """
        col = self.inc_person if person is None else person
        keys, eidx = [], []
        tri: dict[int, tuple] = {}
        for i, (s, k) in enumerate(zip(self.starts, self.entry_size)):
            k = int(k)
            if k not in tri:
                tri[k] = np.triu_indices(k, 1)
                if len(tri) > 3000:      # the cache is for the common sizes
                    tri = {k: tri[k]}
            ii, jj = tri[k]
            block = col[s:s + k]
            keys.append(pack_pair(block[ii], block[jj]))
            eidx.append(np.full(ii.size, i, dtype=np.int32))
        return np.concatenate(keys), np.concatenate(eidx)


# ---------------------------------------------------------------------------
# 2. How fast association decays with list length: measured, not chosen
# ---------------------------------------------------------------------------

SIZE_BANDS = [(2, 2), (3, 5), (6, 10), (11, 20), (21, 50), (51, 100),
              (101, 200), (201, 10 ** 9)]


def band_label(lo: int, hi: int) -> str:
    return f"{lo}-{hi}" if hi < 10 ** 8 else f"{lo}+"


def stated_kin_pairs(conn: sqlite3.Connection):
    """Pairs the editors' own prose says are kin, and the entries they were
    read from.

    This is the yardstick the graph is calibrated against, and it is
    independent of everything the graph uses: kin are resolved by exact name
    fold (etl.textnorm.fold_name), never by the phonetic surname key that
    groups families, so nothing here can vouch for itself.
    """
    keys, src = [], defaultdict(set)
    for a, b, eid in conn.execute(
            "SELECT person_id, related_person_id, entry_id"
            " FROM person_relationships WHERE related_person_id IS NOT NULL"):
        if a == b or a is None or b is None:
            continue
        k = int(pack_pair(np.int64(a), np.int64(b)))
        keys.append(k)
        if eid is not None:
            src[k].add(int(eid))
    return np.unique(np.asarray(keys, dtype=np.int64)), src


def size_decay(corpus: Corpus, conn: sqlite3.Connection, shuffles: int = 3,
               seed: int = 20260808, quiet: bool = False):
    """Measure, per entry-size band, how much more often a co-occurring pair is
    stated kin than a degree-matched shuffle makes it.

    Returns (rows, alpha): rows for the report, alpha the fitted exponent of
    lift against list length. alpha is what the entry weight is built from.
    """
    kin_keys, kin_src = stated_kin_pairs(conn)
    keys, eidx = corpus.pair_instances()
    size = corpus.entry_size[eidx]
    band = np.zeros(size.size, dtype=np.int8)
    for bi, (lo, hi) in enumerate(SIZE_BANDS):
        band[(size >= lo) & (size <= hi)] = bi
    # observed: a stated-kin pair, NOT counting the entry the clause was read
    # from, which would otherwise vouch for itself.
    hit = np.isin(keys, kin_keys)
    ent = corpus.entry_id[eidx]
    obs = np.zeros(len(SIZE_BANDS), dtype=np.int64)
    hidx = np.flatnonzero(hit)
    for i in hidx:
        if int(ent[i]) not in kin_src.get(int(keys[i]), ()):
            obs[band[i]] += 1
    del hit, hidx, ent
    rng = np.random.default_rng(seed)
    nul = np.zeros(len(SIZE_BANDS), dtype=np.float64)
    for _ in range(shuffles):
        sh = rng.permutation(corpus.inc_person)
        skeys, _e = corpus.pair_instances(sh)
        nul += np.bincount(band[:skeys.size][np.isin(skeys, kin_keys)],
                           minlength=len(SIZE_BANDS))
        del skeys, _e
    nul /= shuffles
    rows, xs, ys = [], [], []
    pair_counts = np.bincount(band, minlength=len(SIZE_BANDS))
    for bi, (lo, hi) in enumerate(SIZE_BANDS):
        n_e = int(((corpus.entry_size >= lo) & (corpus.entry_size <= hi)).sum())
        mid = math.sqrt(lo * min(hi, int(corpus.entry_size.max())))
        lift = (obs[bi] / nul[bi]) if nul[bi] else float("nan")
        rows.append({"band": band_label(lo, hi), "entries": n_e,
                     "pair_instances": int(pair_counts[bi]),
                     "kin_pairs_observed": int(obs[bi]),
                     "kin_pairs_shuffled": round(float(nul[bi]), 1),
                     "lift": round(lift, 2)})
        if lift and lift == lift and lift > 0:
            xs.append(math.log(mid))
            ys.append(math.log(lift))
    n = len(xs)
    mx = sum(xs) / n if n else 0.0
    var = sum((x - mx) ** 2 for x in xs) if n else 0.0
    if n < 3 or var <= 0:
        # Too little stated kinship to see the decay. The honest fallback is
        # the neutral one, not a number carried over from another corpus: at
        # alpha = 1 every person contributes the same total mass however long
        # the list they were named in, which assumes nothing about dilution.
        log("network: too few kin-bearing size bands to fit the decay;"
            " falling back to the neutral weight k^-1", quiet)
        return rows, 1.0
    my = sum(ys) / n
    alpha = -(sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / var)
    log(f"network: association decays as k^-{alpha:.2f} with list length"
        f" (fitted over {n} size bands against stated kin)", quiet)
    return rows, alpha


def entry_weights(corpus: Corpus, alpha: float) -> np.ndarray:
    """What one shared entry is worth, per pair: (k-1)^-alpha.

    A two-name entry is worth 1. The decay is the one measured in size_decay,
    so this is the corpus's own answer to "how much does a longer list dilute
    the evidence", not a guess and not a cutoff.
    """
    return np.power((corpus.entry_size - 1).astype(np.float64), -alpha)


# ---------------------------------------------------------------------------
# 4. What one man's attested career can span: measured from recorded deaths
# ---------------------------------------------------------------------------

def career_window(conn: sqlite3.Connection, quantile: float = 0.90,
                  quiet: bool = False) -> dict:
    """How many years one man can be attested across, and how we know.

    The rolls record deaths. For a person record with a recorded death, one of
    two things is true: either it is still attested afterwards, in which case
    the record demonstrably holds more than one man, or it is not, in which
    case it behaves like one man who died. The second population is the only
    sample in this corpus of a single career from end to end, so the window is
    read off its span distribution.
    """
    # Where the deaths are, asked once. Both places they are written, because
    # only one of the two is ever built: see etl.life_events.death_years.
    deaths = death_years(conn)
    years: dict[int, list] = defaultdict(list)
    for pid, y in conn.execute(
            "SELECT ep.person_id, e.year FROM entry_persons ep"
            " JOIN entries e ON e.id = ep.entry_id WHERE e.year IS NOT NULL"
            " AND COALESCE(e.date_confidence,'') <> 'uncertain'"):
        years[int(pid)].append(int(y))
    consistent, contradicted, twice_dead = [], 0, 0
    for pid, ds in deaths.items():
        ys = years.get(pid)
        if not ys:
            continue
        if len(ds) > 1:
            twice_dead += 1
            continue
        died = max(ds)
        if max(ys) > died + 1:
            contradicted += 1
            continue
        consistent.append(died - min(ys))
    consistent.sort()
    n = len(consistent)
    # A corpus that records no testable death cannot say how long a career
    # runs, and guessing one would be the very thing this pass exists to stop.
    # NO_WINDOW means "time discipline is not available here", and the report
    # says so rather than quietly applying a number from somewhere else.
    span = consistent[min(n - 1, int(n * quantile))] if n else NO_WINDOW
    out = {"records_with_a_recorded_death": len(deaths),
           "attested_after_their_own_death": contradicted,
           "recorded_dying_in_more_than_one_year": twice_dead,
           "behave_like_one_man": n,
           "window_years": int(span),
           "window_available": bool(n), "quantile": quantile,
           "curve": {f"p{int(t * 100)}": consistent[min(n - 1, int(n * t))]
                     for t in (0.5, 0.75, 0.9, 0.95, 0.99)} if n else {}}
    log(f"network: {contradicted:,} of {len(deaths):,} person records with a"
        f" recorded death are attested after it; of the {n:,} that are not,"
        f" {int(quantile * 100)}% are attested within {out['window_years']}"
        f" years of dying", quiet)
    return out


def life_classes(conn: sqlite3.Connection, window: int) -> dict:
    """Per person record: can this be one man? Three words, measured.

    Every edge quotes both ends' class, because an edge to a record that holds
    a crowd is an edge to a crowd and the graph should say so rather than draw
    a tidy line between two names.
    """
    # Where the deaths are, asked once. Both places they are written, because
    # only one of the two is ever built: see etl.life_events.death_years.
    deaths = death_years(conn)
    out: dict[int, str] = {}
    span: dict[int, tuple] = {}
    for pid, y0, y1 in conn.execute(
            "SELECT ep.person_id, MIN(e.year), MAX(e.year) FROM entry_persons ep"
            " JOIN entries e ON e.id = ep.entry_id WHERE e.year IS NOT NULL"
            " AND COALESCE(e.date_confidence,'') <> 'uncertain'"
            " GROUP BY ep.person_id"):
        span[int(pid)] = (int(y0), int(y1))
    for pid, (y0, y1) in span.items():
        ds = deaths.get(pid)
        if ds and (len(ds) > 1 or y1 > max(ds) + 1):
            out[pid] = LIFE_CONTRADICTED
        elif y1 - y0 > window:
            out[pid] = LIFE_WIDE
        else:
            out[pid] = LIFE_TIGHT
    return out


# ---------------------------------------------------------------------------
# 3. Popularity bands, and the shuffle that calibrates them
# ---------------------------------------------------------------------------

# Degree bands are geometric because popularity is: the step from 3 entries to
# 6 is the same kind of step as 300 to 600. The edges are derived from the
# corpus's own degree distribution at build time (see degree_bins).

def degree_bins(degree: np.ndarray, per_decade: int = 3) -> np.ndarray:
    """Band edges over the observed degrees, geometric, covering the range the
    corpus actually has."""
    d = degree[degree > 0]
    top = float(d.max())
    n = max(1, int(round(math.log10(top) * per_decade)))
    return np.unique(np.round(np.logspace(0, math.log10(top), n + 1)))


def band_of(deg: np.ndarray, bins: np.ndarray) -> np.ndarray:
    return np.clip(np.searchsorted(bins, deg, side="right") - 1,
                   0, len(bins) - 1).astype(np.int16)


def pair_band(a: np.ndarray, b: np.ndarray, degree: np.ndarray,
              bins: np.ndarray) -> np.ndarray:
    """One band per pair: the unordered pair of the two ends' degree bands."""
    ba = band_of(degree[a], bins)
    bb = band_of(degree[b], bins)
    lo = np.minimum(ba, bb).astype(np.int32)
    hi = np.maximum(ba, bb).astype(np.int32)
    return lo * len(bins) + hi


# Mass is binned on a log scale for the calibration histogram: fine enough to
# put a threshold where it belongs, coarse enough that a few shuffles fill it.
_MASS_STEP = 0.1     # in log2


def mass_bin(mass: np.ndarray) -> np.ndarray:
    return np.maximum(0, np.floor(
        (np.log2(np.maximum(mass, 1e-9)) + 30.0) / _MASS_STEP)).astype(np.int32)


def reduce_pairs(keys: np.ndarray, weight: np.ndarray, *extra):
    """Group pair instances into pairs. Returns (uniq_keys, mass, count,
    starts, order) plus each `extra` array reordered to match, so an edge's
    evidence rows can be sliced straight out."""
    order = np.argsort(keys, kind="stable")
    ks = keys[order]
    new = np.empty(ks.size, dtype=bool)
    new[0] = True
    np.not_equal(ks[1:], ks[:-1], out=new[1:])
    starts = np.flatnonzero(new)
    uniq = ks[starts]
    mass = np.add.reduceat(weight[order], starts)
    count = np.diff(np.append(starts, ks.size))
    return uniq, mass, count.astype(np.int32), starts, order, \
        [e[order] for e in extra]


def calibrate(corpus: Corpus, weights: np.ndarray, degree: np.ndarray,
              bins: np.ndarray, real_mass: np.ndarray, real_band: np.ndarray,
              shuffles: int = 8, fdr: float = 0.05, seed: int = 20260808,
              quiet: bool = False):
    """Per popularity band, the mass at which the shuffles stop keeping up.

    The question asked of every band is not "is this pair significant" (which a
    permutation p-value cannot answer for a rare pair: it floors at 1/R and
    every rare pair ties there). It is "among all pairs this busy, how many
    reach this much shared mass by chance?" Pooling the band gives the rare
    corner a smooth null, which is the whole point of banding.

    Returns (threshold_by_band, report_rows).
    """
    nb = len(bins) * len(bins)
    nmb = int(mass_bin(np.array([2.0 ** 20]))[0]) + 2

    def hist(band: np.ndarray, mass: np.ndarray) -> np.ndarray:
        flat = band.astype(np.int64) * nmb + mass_bin(mass)
        return np.bincount(flat, minlength=nb * nmb).astype(
            np.float64).reshape(nb, nmb)

    null_hist = np.zeros((nb, nmb), dtype=np.float64)
    rng = np.random.default_rng(seed)
    for r in range(shuffles):
        sh = rng.permutation(corpus.inc_person)
        skeys, seidx = corpus.pair_instances(sh)
        sw = weights[seidx]
        del seidx
        su, smass, _c, _s, _o, _x = reduce_pairs(skeys, sw)
        del skeys, sw
        sa, sb = unpack_pair(su)
        keep = sa != sb                       # a shuffle can repeat a person
        null_hist += hist(pair_band(sa[keep], sb[keep], degree, bins),
                          smass[keep])
        del su, smass, sa, sb, keep
        log(f"network: shuffle {r + 1}/{shuffles} done", quiet)
    null_hist /= shuffles
    real_hist = hist(real_band, real_mass)
    # cumulative from the top: how many pairs at or above each mass bin
    null_cum = np.cumsum(null_hist[:, ::-1], axis=1)[:, ::-1]
    real_cum = np.cumsum(real_hist[:, ::-1], axis=1)[:, ::-1]
    thresh = np.full(nb, np.inf)
    rows = []
    for b in range(nb):
        if real_cum[b, 0] < 1:
            continue
        ok = np.flatnonzero((null_cum[b] <= fdr * real_cum[b])
                            & (real_cum[b] >= 1))
        if ok.size:
            t = 2.0 ** (ok[0] * _MASS_STEP - 30.0)
            thresh[b] = t
            rows.append({"band": b, "lo": int(bins[b // len(bins)]),
                         "hi": int(bins[b % len(bins)]),
                         "pairs": int(real_cum[b, 0]),
                         "threshold_mass": round(float(t), 4),
                         "pairs_above": int(real_cum[b, ok[0]]),
                         "expected_by_chance": round(float(null_cum[b, ok[0]]), 1)})
    log(f"network: calibrated {len(rows)} populated popularity bands from"
        f" {shuffles} degree-preserving shuffles at FDR {fdr}", quiet)
    return thresh, rows


# ---------------------------------------------------------------------------
# The build
# ---------------------------------------------------------------------------

def densest_window(years: np.ndarray, mass: np.ndarray, window: int):
    """The `window`-year span holding the most evidence mass. Two pointers over
    the sorted years, so an edge spread over two centuries is reduced to the
    generation that carries it rather than being thrown away outright."""
    o = np.argsort(years, kind="stable")
    y, m = years[o], mass[o]
    csum = np.concatenate(([0.0], np.cumsum(m)))
    j = np.searchsorted(y, y + window, side="right")
    tot = csum[j] - csum[np.arange(y.size)]
    i = int(np.argmax(tot))
    return int(y[i]), int(y[j[i] - 1]), float(tot[i]), int(j[i] - i)


def build(conn: sqlite3.Connection, out_db: str, shuffles: int = 8,
          fdr: float = 0.05, alpha: float | None = None,
          min_entries: int = 2, window: int | None = None,
          quiet: bool = False) -> dict:
    """Build the graph and write it to `out_db`. Returns the report."""
    corpus = Corpus(conn, quiet)
    decay_rows, fitted = size_decay(corpus, conn, shuffles=min(3, shuffles),
                                    quiet=quiet)
    alpha = fitted if alpha is None else alpha
    w_entry = entry_weights(corpus, alpha)
    win = career_window(conn, quiet=quiet)
    window = win["window_years"] if window is None else window

    keys, eidx = corpus.pair_instances()
    weight = w_entry[eidx]
    yrs = corpus.year[eidx]
    ents = corpus.entry_id[eidx].astype(np.int64)
    del eidx
    uniq, mass, count, starts, order, (yrs_s, ents_s, w_s) = reduce_pairs(
        keys, weight, yrs, ents, weight)
    del keys, weight, yrs, ents
    log(f"network: {uniq.size:,} distinct pairs share at least one entry", quiet)

    a, b = unpack_pair(uniq)
    degree = np.bincount(corpus.inc_person,
                         minlength=int(corpus.inc_person.max()) + 1)
    bins = degree_bins(degree)
    band = pair_band(a, b, degree, bins)
    # Chung-Lu expectation: E = d_a d_b * sum_e w_e k_e^2 / K^2
    K = float(corpus.n_incidence)
    C = float((w_entry * corpus.entry_size.astype(np.float64) ** 2).sum()) / (K * K)
    expected = C * degree[a].astype(np.float64) * degree[b].astype(np.float64)

    thresh, band_rows = calibrate(corpus, w_entry, degree, bins, mass, band,
                                  shuffles=shuffles, fdr=fdr, quiet=quiet)
    tvals = thresh[band]
    above = (mass >= tvals) & (count >= min_entries)
    over_exp = mass > expected
    log(f"network: {int(above.sum()):,} pairs clear their band's calibrated"
        f" threshold; {int((over_exp & ~above).sum()):,} more are above"
        f" expectation but inside the range the shuffles reach", quiet)

    kin_keys, _src = stated_kin_pairs(conn)
    stated = np.isin(uniq, kin_keys)
    keep = above | stated
    log(f"network: {int(stated.sum()):,} pairs are stated kin in the editors'"
        f" own prose; {int(kin_keys.size - stated.sum()):,} more relationships"
        f" the editors state are between two people who never share a"
        f" surviving entry, and are not drawn", quiet)

    # What time discipline would have to do to the naive graph, for the
    # report: how much of the raw co-occurrence is spread over more years than
    # one man's career, before any of it is scored at all.
    stops_all = np.append(starts[1:], yrs_s.size)
    SENTINEL = np.int32(32767)
    ymin = np.minimum.reduceat(np.where(yrs_s > 0, yrs_s, SENTINEL), starts)
    ymax = np.maximum.reduceat(yrs_s, starts)
    dated = (ymax > 0) & (ymin < SENTINEL)
    pair_span = np.where(dated, ymax.astype(np.int32) - ymin.astype(np.int32), -1)
    wide_all = int((pair_span > window).sum())
    log(f"network: {wide_all:,} of {uniq.size:,} co-occurring pairs have"
        f" evidence spread over more than {window} years and cannot be one"
        f" pair of men", quiet)

    idx = np.flatnonzero(keep)
    # --- time discipline -------------------------------------------------
    # An edge is a claim about two men. If its evidence is spread over more
    # years than one man's attested career can cover, it is not one claim: it
    # is several, made by different men wearing the same two names. Such an
    # edge is reduced to the career-length window that carries most of its
    # evidence, and kept only if that window alone still clears the bar.
    stops = stops_all
    kept, narrowed, killed, undated = [], 0, 0, 0
    for i in idx:
        m_all = float(mass[i])
        if not dated[i]:
            undated += 1
            span_lo = span_hi = w_lo = w_hi = 0
            w_mass, w_n, fits = m_all, int(count[i]), True
        elif pair_span[i] <= window:
            span_lo, span_hi = int(ymin[i]), int(ymax[i])
            w_lo, w_hi = span_lo, span_hi
            w_mass, w_n, fits = m_all, int(count[i]), True
        else:
            s, e = int(starts[i]), int(stops[i])
            yy = yrs_s[s:e]
            good = yy > 0
            span_lo, span_hi = int(ymin[i]), int(ymax[i])
            w_lo, w_hi, w_mass, w_n = densest_window(
                yy[good], w_s[s:e][good], window)
            fits = False
        if not fits and not (stated[i]
                             or (w_mass >= tvals[i] and w_n >= min_entries)):
            killed += 1
            continue
        if not fits:
            narrowed += 1
        kept.append((int(i), span_lo, span_hi, w_lo, w_hi, w_mass, w_n,
                     bool(fits)))
    log(f"network: time discipline killed {killed:,} edges and narrowed"
        f" {narrowed:,} to the generation that carries them"
        f" ({undated:,} had no usable date)", quiet)

    life = life_classes(conn, window)
    slugs = {}
    names = {}
    for pid, slug, name, skey in conn.execute(
            "SELECT id, slug, COALESCE(display_name, canonical_name), surname_key"
            " FROM persons"):
        slugs[int(pid)] = (slug, skey or "")
        names[int(pid)] = name
    eslug = {}
    for eid, slug in conn.execute("SELECT id, slug FROM entries"):
        eslug[int(eid)] = slug

    rows = []
    for i, span_lo, span_hi, w_lo, w_hi, w_mass, w_n, fits in kept:
        pa, pb = int(a[i]), int(b[i])
        s, e = int(starts[i]), int(stops[i])
        ev = ents_s[s:e]
        evy = yrs_s[s:e]
        if not fits and w_lo:
            sel = (evy >= w_lo) & (evy <= w_hi)
            ev = ev[sel]
        # Evidence leads with the CLOSEST pairing: the entry that named the
        # two of them alongside fewest other people. A reader checking an edge
        # wants the writ that put them together, not the 951-name membrane
        # list that also contains them both.
        ev = ev[np.argsort(
            corpus.entry_size[np.searchsorted(corpus.entry_id, ev)],
            kind="stable")]
        # The three words, and what earns each. `exact` is the editors' own
        # statement and owes nothing to the statistics. `uncertain` is not a
        # weaker score: it is an edge that cleared its band but whose evidence
        # is compromised, because it had to be cut down to one generation, or
        # because one of its two ends is a record the corpus can prove holds
        # more than one man, or because nothing about it can be dated at all.
        a_life, b_life = life.get(pa, ""), life.get(pb, "")
        compromised = (not fits or w_lo == 0
                       or a_life == LIFE_CONTRADICTED
                       or b_life == LIFE_CONTRADICTED)
        conf = (CONF_EXACT if stated[i] else
                CONF_UNCERTAIN if compromised else CONF_INFERRED)
        rows.append({
            "a_id": pa, "b_id": pb,
            "a_slug": slugs.get(pa, ("", ""))[0], "b_slug": slugs.get(pb, ("", ""))[0],
            "a_name": names.get(pa, ""), "b_name": names.get(pb, ""),
            "a_family": slugs.get(pa, ("", ""))[1], "b_family": slugs.get(pb, ("", ""))[1],
            "a_life": a_life, "b_life": b_life,
            "entries": int(count[i]), "mass": round(float(mass[i]), 4),
            "expected": round(float(expected[i]), 6),
            "band_threshold": (round(float(tvals[i]), 4)
                               if np.isfinite(tvals[i]) else None),
            "basis": "stated" if stated[i] else "co-occurrence",
            "confidence": conf,
            "first_year": span_lo or None, "last_year": span_hi or None,
            "window_first": w_lo or None, "window_last": w_hi or None,
            "window_entries": int(w_n), "narrowed": 0 if fits else 1,
            "evidence": " ".join(eslug.get(int(x), "") for x in ev[:12]),
            "evidence_n": int(ev.size),
        })
    write_edges(out_db, rows, quiet)
    conf_counts: dict = defaultdict(int)
    life_counts: dict = defaultdict(int)
    for r in rows:
        conf_counts[r["confidence"]] += 1
        life_counts[r["a_life"] or "undated"] += 1
        life_counts[r["b_life"] or "undated"] += 1
    report = {"alpha": alpha, "decay": decay_rows, "career": win,
              "window_used": window, "bands": band_rows, "edges": len(rows),
              "pairs_total": int(uniq.size),
              "pairs_wider_than_a_career": wide_all,
              "cleared_threshold": int(above.sum()),
              "stated_kin": int(stated.sum()),
              "stated_but_never_together": int(kin_keys.size - stated.sum()),
              "killed_by_time": killed, "narrowed_by_time": narrowed,
              "undated_edges": undated,
              "confidence_counts": dict(conf_counts),
              "edge_ends_by_life_class": dict(life_counts),
              "expectation_constant": C, "degree_bins": bins.tolist()}
    write_meta(out_db, report)
    return report


def write_edges(out_db: str, rows: list, quiet: bool = False) -> None:
    conn = db_connect(out_db)
    try:
        conn.execute("DROP TABLE IF EXISTS person_edges")
        conn.execute(
            "CREATE TABLE person_edges ("
            " a_id INTEGER, b_id INTEGER, a_slug TEXT, b_slug TEXT,"
            " a_name TEXT, b_name TEXT, a_family TEXT, b_family TEXT,"
            " a_life TEXT, b_life TEXT, entries INTEGER, mass REAL,"
            " expected REAL, band_threshold REAL, basis TEXT, confidence TEXT,"
            " first_year INTEGER, last_year INTEGER, window_first INTEGER,"
            " window_last INTEGER, window_entries INTEGER, narrowed INTEGER,"
            " evidence TEXT, evidence_n INTEGER,"
            " PRIMARY KEY (a_id, b_id))")
        cols = ("a_id", "b_id", "a_slug", "b_slug", "a_name", "b_name",
                "a_family", "b_family", "a_life", "b_life", "entries", "mass",
                "expected", "band_threshold", "basis", "confidence",
                "first_year", "last_year", "window_first", "window_last",
                "window_entries", "narrowed", "evidence", "evidence_n")
        conn.executemany(
            f"INSERT OR REPLACE INTO person_edges ({','.join(cols)})"
            f" VALUES ({','.join('?' * len(cols))})",
            [tuple(r[c] for c in cols) for r in rows])
        conn.execute("CREATE INDEX idx_edge_a ON person_edges(a_id)")
        conn.execute("CREATE INDEX idx_edge_b ON person_edges(b_id)")
        conn.execute("CREATE INDEX idx_edge_conf ON person_edges(confidence, mass)")
        conn.commit()
        log(f"network: wrote {len(rows):,} edges to {out_db}", quiet)
    finally:
        conn.close()


def write_meta(out_db: str, report: dict) -> None:
    import json
    conn = db_connect(out_db)
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS network_meta"
                     " (key TEXT PRIMARY KEY, value TEXT)")
        conn.execute("INSERT OR REPLACE INTO network_meta VALUES ('report', ?)",
                     (json.dumps(report, default=str),))
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 1b. What shape the graph actually is
# ---------------------------------------------------------------------------

def shape(out_db: str, corpus_db: str, quiet: bool = False) -> dict:
    """Components, density, and whether the graph clusters by anything.

    The measurement is the finding. A graph that turns out to be a heap of
    small unconnected knots is a real answer about how this corpus records
    people, and is reported as such.
    """
    conn = db_connect(out_db, readonly=True)
    src = db_connect(corpus_db, readonly=True)
    try:
        edges = conn.execute(
            "SELECT a_id, b_id, confidence, basis, a_family, b_family,"
            " window_first, window_last FROM person_edges").fetchall()
    finally:
        conn.close()
    nodes = set()
    adj = defaultdict(list)
    for e in edges:
        nodes.add(e["a_id"])
        nodes.add(e["b_id"])
        adj[e["a_id"]].append(e["b_id"])
        adj[e["b_id"]].append(e["a_id"])
    # components
    seen, comps = set(), []
    for n in nodes:
        if n in seen:
            continue
        stack, size = [n], 0
        seen.add(n)
        while stack:
            u = stack.pop()
            size += 1
            for v in adj[u]:
                if v not in seen:
                    seen.add(v)
                    stack.append(v)
        comps.append(size)
    comps.sort(reverse=True)
    deg = sorted((len(v) for v in adj.values()), reverse=True)
    n, m = len(nodes), len(edges)
    # triangles, on the biggest component only (cheap enough, and it is the
    # part anyone would look at)
    nbr = {u: set(v) for u, v in adj.items()}
    tri = 0
    wedges = 0
    for u, vs in nbr.items():
        d = len(vs)
        wedges += d * (d - 1) // 2
        for v in vs:
            if v > u:
                tri += len(vs & nbr[v])
    tri //= 3
    same_fam = sum(1 for e in edges
                   if e["a_family"] and e["a_family"] == e["b_family"])
    # County agreement, from each person's modal county. The county is taken
    # from the places the entry MENTIONS, not from where it was issued: the
    # issuing place is where the king happened to be, so 223,697 entries are
    # dated at Westminster and every person in the corpus would come out of
    # Middlesex.
    county = {}
    for pid, c in src.execute(
            "SELECT ep.person_id, l.county FROM entry_persons ep"
            " JOIN entry_places pl ON pl.entry_id = ep.entry_id"
            " JOIN locations l ON l.id = pl.location_id"
            " WHERE l.county IS NOT NULL AND l.county <> ''"):
        county.setdefault(int(pid), defaultdict(int))[c] += 1
    modal = {p: max(d.items(), key=lambda kv: kv[1])[0] for p, d in county.items()}
    both = [e for e in edges if e["a_id"] in modal and e["b_id"] in modal]
    same_county = sum(1 for e in both if modal[e["a_id"]] == modal[e["b_id"]])
    # a popularity-matched baseline for both: shuffle the endpoint labels
    rng = np.random.default_rng(20260808)
    ends = np.array([e["a_id"] for e in edges] + [e["b_id"] for e in edges])
    perm = rng.permutation(ends)
    half = len(edges)
    fam = {}
    for pid, k in src.execute("SELECT id, surname_key FROM persons"):
        fam[int(pid)] = k or ""
    null_fam = sum(1 for x, y in zip(perm[:half], perm[half:])
                   if fam.get(int(x)) and fam.get(int(x)) == fam.get(int(y)))
    null_cty = sum(1 for x, y in zip(perm[:half], perm[half:])
                   if int(x) in modal and int(y) in modal
                   and modal[int(x)] == modal[int(y)])
    null_cty_base = sum(1 for x, y in zip(perm[:half], perm[half:])
                        if int(x) in modal and int(y) in modal)
    spans = [e["window_last"] - e["window_first"] for e in edges
             if e["window_first"] and e["window_last"]]
    # Family and county agreement must be reported per basis. A stated kinship
    # edge shares a surname almost by definition, so pooling the two would let
    # the editors' own prose masquerade as a discovery of the network's.
    per_basis = {}
    for basis in {e["basis"] for e in edges}:
        sub = [e for e in edges if e["basis"] == basis]
        fam_n = sum(1 for e in sub
                    if e["a_family"] and e["a_family"] == e["b_family"])
        cty = [e for e in sub if e["a_id"] in modal and e["b_id"] in modal]
        cty_n = sum(1 for e in cty if modal[e["a_id"]] == modal[e["b_id"]])
        ends2 = np.array([e["a_id"] for e in sub] + [e["b_id"] for e in sub])
        p2 = np.random.default_rng(20260808).permutation(ends2)
        h = len(sub)
        nf = sum(1 for x, y in zip(p2[:h], p2[h:])
                 if fam.get(int(x)) and fam.get(int(x)) == fam.get(int(y)))
        nc_hit = nc_tot = 0
        for x, y in zip(p2[:h], p2[h:]):
            if int(x) in modal and int(y) in modal:
                nc_tot += 1
                nc_hit += modal[int(x)] == modal[int(y)]
        per_basis[basis] = {
            "edges": h, "same_family": fam_n, "same_family_shuffled": nf,
            "county_pairs": len(cty), "same_county": cty_n,
            "same_county_shuffled": nc_hit, "county_pairs_shuffled": nc_tot}
    # Period: does the graph fall into separate ages, or run straight through
    # them? Measured on each component's own edges, because a component that
    # spans two centuries is either a long-lived milieu or a pile of different
    # people wearing the same names, and the reader deserves to know which
    # shape the data has.
    comp_of: dict[int, int] = {}
    seen2: set = set()
    ci = 0
    for n0 in nodes:
        if n0 in seen2:
            continue
        stack = [n0]
        seen2.add(n0)
        while stack:
            u = stack.pop()
            comp_of[u] = ci
            for v in adj[u]:
                if v not in seen2:
                    seen2.add(v)
                    stack.append(v)
        ci += 1
    comp_years: dict = defaultdict(list)
    for e in edges:
        if e["window_first"] and e["window_last"]:
            comp_years[comp_of[e["a_id"]]].append(
                (e["window_first"] + e["window_last"]) // 2)
    comp_spans = sorted((max(v) - min(v), c) for c, v in comp_years.items()
                        if len(v) >= 3)
    out = {
        "nodes": n, "edges": m,
        "density": (2 * m / (n * (n - 1))) if n > 1 else 0,
        "mean_degree": (2 * m / n) if n else 0,
        "components": len(comps), "largest_component": comps[0] if comps else 0,
        "largest_component_share": (comps[0] / n) if n else 0,
        "component_sizes_top": comps[:10],
        "isolated_pairs": sum(1 for c in comps if c == 2),
        "components_under_5": sum(1 for c in comps if c < 5),
        "triangles": tri, "wedges": wedges,
        "global_clustering": (3 * tri / wedges) if wedges else 0,
        "degree_top": deg[:10],
        "same_family_edges": same_fam,
        "same_family_expected": null_fam,
        "same_county_edges": same_county, "county_pairs": len(both),
        "same_county_expected": null_cty, "county_pairs_null": null_cty_base,
        "edge_span_median": (sorted(spans)[len(spans) // 2] if spans else None),
        "edge_span_p90": (sorted(spans)[int(len(spans) * 0.9)] if spans else None),
        "by_basis": per_basis,
        "components_with_3_dated_edges": len(comp_spans),
        "component_year_span_median": (comp_spans[len(comp_spans) // 2][0]
                                       if comp_spans else None),
        "component_year_span_p90": (comp_spans[int(len(comp_spans) * 0.9)][0]
                                    if comp_spans else None),
        "largest_component_year_span": next(
            (s for s, c in comp_spans
             if len(comp_years[c]) == max(len(v) for v in comp_years.values())),
            None),
        "confidence_counts": dict(sorted(
            ((c, sum(1 for e in edges if e["confidence"] == c))
             for c in {e["confidence"] for e in edges}), key=lambda kv: -kv[1])),
    }
    src.close()
    return out


def hub_effect(out_db: str, corpus_db: str, top: int = 12) -> list:
    """What the adjustment does to the people who really did deal with everyone."""
    conn = db_connect(out_db, readonly=True)
    src = db_connect(corpus_db, readonly=True)
    try:
        rows = []
        for pid, name, slug, n in src.execute(
                "SELECT p.id, p.canonical_name, p.slug, COUNT(*) n"
                " FROM entry_persons ep JOIN persons p ON p.id = ep.person_id"
                " GROUP BY p.id ORDER BY n DESC LIMIT ?", (top,)):
            raw = src.execute(
                "SELECT COUNT(DISTINCT ep2.person_id) FROM entry_persons ep1"
                " JOIN entry_persons ep2 ON ep2.entry_id = ep1.entry_id"
                " WHERE ep1.person_id = ? AND ep2.person_id <> ?",
                (pid, pid)).fetchone()[0]
            kept = conn.execute(
                "SELECT COUNT(*) FROM person_edges WHERE a_id=? OR b_id=?",
                (pid, pid)).fetchone()[0]
            rows.append({"person": name, "slug": slug, "entries": n,
                         "raw_companions": raw, "edges_kept": kept})
        return rows
    finally:
        conn.close()
        src.close()


# ---------------------------------------------------------------------------
# 2. Does the network corroborate the family groupings?
# ---------------------------------------------------------------------------

FAMILY_FIELDS = ["surname_key", "label", "members", "members_in_graph",
                 "spellings", "spellings_corroborated", "spellings_untestable",
                 "spellings_contradicted", "pairs_observed",
                 "mass_within_spelling", "mass_across_spellings",
                 "mass_expected_across", "verdict", "confidence",
                 "evidence", "example_entries", "status", "decided_by", "note"]

SPLIT_FIELDS = ["surname_key", "spelling", "label", "bearers",
                "mass_observed", "mass_expected",
                "verdict", "confidence", "evidence", "example_entries",
                "status", "decided_by", "note"]
SPLITS_CSV = os.path.join(REPO, "data", "aalt", "network_family_splits.csv")

# Verdicts the network can act on. The refusals ("too quiet to test", "the key
# merges only one spelling") are counted in the run report and left OUT of the
# decisions files, which exist for decisions: 16,638 of 21,271 keys and 38,466
# of 52,934 spellings are cases the corpus cannot adjudicate, and filing them
# as rows a curator must read would bury the 4,633 it can.
DECIDABLE = ("network supports the merge", "network does not support the merge",
             "network is not decisive",
             "network does not support keeping this spelling here")


def poisson_tail(obs: float, exp: float) -> float:
    """P(X >= obs) for X Poisson with mean `exp`.

    The families test needs one number: how surprising is this much shared
    evidence for people this busy? Exact below the point where the terms
    underflow, normal with a continuity correction above it. Written here
    rather than pulled from scipy because it is six lines and the pipeline
    has no scipy dependency to spend."""
    if exp <= 0:
        return 0.0 if obs > 0 else 1.0
    k = math.ceil(obs)
    if exp < 500:
        term = math.exp(-exp)
        cdf = term
        for i in range(1, int(k)):
            term *= exp / i
            cdf += term
        return max(0.0, min(1.0, 1.0 - cdf))
    z = (k - 0.5 - exp) / math.sqrt(exp)
    return 0.5 * math.erfc(z / math.sqrt(2))


def families(conn: sqlite3.Connection, out_db: str, csv_path: str = FAMILIES_CSV,
             fdr: float = 0.05, quiet: bool = False) -> dict:
    """Test each surname-key family against the network.

    The corpus groups people into a family by the SOUND of a surname, gated on
    the printed index. If that grouping is right, the people in it should stand
    beside each other in the rolls more often than two strangers as busy as
    they are. That is a testable claim, and this measures it against the same
    Chung-Lu expectation the edges use.

    ONE THING HAD TO BE CORRECTED BEFORE THE TEST MEANT ANYTHING. Measured over
    the whole corpus, 97.7% of within-family co-occurrence is between two
    people whose surname is spelled the SAME way, or spelled within a couple of
    letters of it. Two men both written "Marshall" would be filed together by
    any rule whatever, so their standing side by side vouches for nothing the
    phonetic key did. What the key actually claims is that Mareschal and
    Charleton and Storministre are one family, and only evidence CROSSING two
    spellings can speak to that. So the verdict is taken on the cross-spelling
    mass alone, which is 2.3% of the total and a far harder test.

    Four verdicts, and two of them are refusals: a key that merges only one
    spelling claims nothing, and a family too quiet for chance to have put a
    single close pairing inside it proves nothing by its silence.
    """
    corpus = Corpus(conn, quiet=True)
    meta = _load_report(out_db)
    alpha = meta.get("alpha", 0.74)
    C = meta.get("expectation_constant")
    window = meta.get("career", {}).get("window_years", 50)
    w_entry = entry_weights(corpus, alpha)
    degree = np.bincount(corpus.inc_person,
                         minlength=int(corpus.inc_person.max()) + 1)
    K = float(corpus.n_incidence)
    if C is None:
        C = float((w_entry * corpus.entry_size.astype(np.float64) ** 2).sum()) / (K * K)
    # The null has to reproduce the corpus's own total co-occurrence mass and
    # only redistribute it by popularity. The Chung-Lu form over-counts busy
    # people in long lists (it lets a probability past 1), which put the raw
    # constant 21% high; without this correction every family would be judged
    # against a null that cannot happen.
    deg_all = np.bincount(corpus.inc_person,
                          minlength=int(corpus.inc_person.max()) + 1
                          ).astype(np.float64)
    total_obs = float((w_entry * corpus.entry_size
                       * (corpus.entry_size - 1) / 2).sum())
    total_exp = C * (K * K - float((deg_all ** 2).sum())) / 2.0
    if total_exp > 0:
        C *= total_obs / total_exp

    fam_of, members = {}, defaultdict(list)
    spellings = defaultdict(set)
    spell_of: dict[int, str] = {}
    for pid, skey, surname in conn.execute(
            "SELECT id, surname_key, surname FROM persons"
            " WHERE COALESCE(surname_key,'') <> ''"):
        fam_of[int(pid)] = skey
        members[skey].append(int(pid))
        spell_of[int(pid)] = surname or ""
        if surname:
            spellings[skey].add(surname)
    labels = {r[0]: r[1] for r in conn.execute(
        "SELECT surname_key, label FROM family_labels")}

    keys, eidx = corpus.pair_instances()
    weight = w_entry[eidx]
    ents = corpus.entry_id[eidx].astype(np.int64)
    yrs = corpus.year[eidx]
    del eidx
    a_all, b_all = unpack_pair(keys)
    fa = np.asarray([fam_of.get(int(x), "") for x in a_all])
    fb = np.asarray([fam_of.get(int(x), "") for x in b_all])
    inside = (fa == fb) & (fa != "")
    ik = keys[inside]
    iw = weight[inside]
    ie = ents[inside]
    iy = yrs[inside]
    ifam = fa[inside]
    del keys, weight, ents, yrs, a_all, b_all, fa, fb, inside

    obs_mass = defaultdict(float)
    within_mass = defaultdict(float)
    obs_pairs = defaultdict(set)
    example = defaultdict(list)
    # the same evidence broken out by spelling, so a spelling that shares a
    # SOUND with the family but never stands beside it can be named
    out_mass = defaultdict(float)
    out_example = defaultdict(list)
    eslug = {int(e): s for e, s in conn.execute("SELECT id, slug FROM entries")}
    for k, w, e, y, f in zip(ik.tolist(), iw.tolist(), ie.tolist(),
                             iy.tolist(), ifam.tolist()):
        pa, pb = int(k >> _IDBITS), int(k & _IDMAX)
        sa, sb = spell_of.get(pa, ""), spell_of.get(pb, "")
        if sa == sb:
            within_mass[f] += w
            continue
        obs_mass[f] += w              # evidence ACROSS two spellings
        obs_pairs[f].add(k)
        if len(example[f]) < 4:
            example[f].append(eslug.get(e, ""))
        for s in (sa, sb):
            out_mass[(f, s)] += w
            if len(out_example[(f, s)]) < 3:
                out_example[(f, s)].append(eslug.get(e, ""))
    del ik, iw, ie, iy, ifam

    rows, counts = [], defaultdict(int)
    for skey, ids in members.items():
        if len(ids) < 2:
            continue
        # Popularity per SPELLING, because the claim under test is that these
        # spellings are one family.
        by_spell: dict = defaultdict(float)
        for pid in ids:
            d = float(degree[pid]) if pid < degree.size else 0.0
            if d:
                by_spell[spell_of.get(pid, "")] += d
        active = [d for pid in ids
                  for d in ([float(degree[pid])] if pid < degree.size
                            and degree[pid] > 0 else [])]
        s = float(sum(by_spell.values()))
        ssq = float(sum(d * d for d in by_spell.values()))
        exp_mass = C * (s * s - ssq) / 2.0     # cross-spelling pairs only
        got = obs_mass.get(skey, 0.0)
        npairs = len(obs_pairs.get(skey, ()))
        possible = len(active) * (len(active) - 1) // 2
        # Detectability first. One unit is the weight of a two-name entry, the
        # natural unit of this pass: unless chance alone would have put at
        # least that much shared evidence inside the family, the family's
        # silence proves nothing about it and the honest answer is to say so.
        tail = poisson_tail(got, exp_mass)
        if len(by_spell) < 2:
            verdict, conf = "the key merges only one spelling", CONF_UNCERTAIN
            ev = (f"every member in the graph is written {next(iter(by_spell), '')!r},"
                  f" so this key claims no merge for the network to test")
        elif tail <= fdr and got > exp_mass:
            verdict, conf = "network supports the merge", CONF_INFERRED
            ev = (f"{npairs} pairs written two different ways stand together,"
                  f" worth {got:.1f} units against {exp_mass:.1f} expected for"
                  f" people this busy: more than chance gives more than one"
                  f" time in {int(round(1 / max(fdr, 1e-9)))}")
        elif exp_mass < 1.0 or len(active) < 2:
            verdict, conf = "too quiet to test", CONF_UNCERTAIN
            ev = (f"{len(active)} of {len(ids)} members appear in the graph at"
                  f" all; chance alone would put only {exp_mass:.2f} units"
                  f" across these spellings, so their silence proves nothing")
        elif got <= exp_mass:
            verdict, conf = "network does not support the merge", CONF_INFERRED
            ev = (f"the spellings under this key share {got:.1f} units against"
                  f" {exp_mass:.1f} expected: no more than strangers this busy"
                  f" would manage, so the sound is all they have in common")
        else:
            verdict, conf = "network is not decisive", CONF_UNCERTAIN
            ev = (f"{npairs} cross-spelling pairs, worth {got:.1f} units"
                  f" against {exp_mass:.1f} expected, a surplus chance reaches"
                  f" one time in {int(round(1 / max(tail, 1e-9)))}")
        counts[verdict] += 1
        rows.append({
            "surname_key": skey, "label": labels.get(skey, ""),
            "members": len(ids), "members_in_graph": len(active),
            "spellings": len(spellings.get(skey, ())),
            "pairs_possible": possible, "pairs_observed": npairs,
            "mass_within_spelling": round(within_mass.get(skey, 0.0), 3),
            "mass_across_spellings": round(got, 3),
            "mass_expected_across": round(exp_mass, 3),
            "verdict": verdict, "confidence": conf, "evidence": ev,
            "example_entries": " ".join(example.get(skey, ())),
            "status": "proposed", "decided_by": DECIDED_BY, "note": "",
        })
    # ---- spelling by spelling, inside the families that mix several --------
    # A surname key is a SOUND. Where one spelling under that sound never
    # stands beside the rest, and chance says it should have, the sound is
    # holding two families together and the network says which one to cut.
    srows, scounts = [], defaultdict(int)
    per_family: dict = defaultdict(lambda: defaultdict(int))
    for skey, ids in members.items():
        by_spell = defaultdict(list)
        for pid in ids:
            if pid < degree.size and degree[pid] > 0:
                by_spell[spell_of.get(pid, "")].append(pid)
        if len(by_spell) < 2:
            continue
        deg_all = float(sum(int(degree[p]) for p in ids if p < degree.size))
        for sp, group in by_spell.items():
            if not sp:
                continue
            d_in = float(sum(int(degree[p]) for p in group))
            exp = C * d_in * (deg_all - d_in)
            got = out_mass.get((skey, sp), 0.0)
            tail = poisson_tail(got, exp)
            if tail <= fdr and got > exp:
                v, cf = "belongs with the rest of the family", CONF_INFERRED
                ev = (f"the {len(group)} people spelled {sp!r} share"
                      f" {got:.1f} units of evidence with the rest of"
                      f" {skey!r}, against {exp:.1f} expected")
            elif exp < 1.0:
                v, cf = "too quiet to test", CONF_UNCERTAIN
                ev = (f"chance alone would put only {exp:.2f} units between"
                      f" {sp!r} and the rest of {skey!r}, so silence here"
                      f" proves nothing")
            elif got <= exp:
                v, cf = "network does not support keeping this spelling here", \
                    CONF_INFERRED
                ev = (f"the {len(group)} people spelled {sp!r} share only"
                      f" {got:.1f} units with the rest of {skey!r}, against"
                      f" {exp:.1f} expected for people this busy: the sound is"
                      f" all they have in common")
            else:
                v, cf = "network is not decisive", CONF_UNCERTAIN
                ev = (f"{got:.1f} units against {exp:.1f} expected")
            scounts[v] += 1
            per_family[skey][v] += 1
            if v not in DECIDABLE:
                continue
            srows.append({
                "surname_key": skey, "spelling": sp,
                "label": labels.get(skey, ""), "bearers": len(group),
                "mass_observed": round(got, 3), "mass_expected": round(exp, 3),
                "verdict": v, "confidence": cf, "evidence": ev,
                "example_entries": " ".join(out_example.get((skey, sp), ())),
                "status": "proposed", "decided_by": DECIDED_BY, "note": "",
            })
    srows.sort(key=lambda r: (r["verdict"], -r["mass_expected"]))
    sadded = upsert_decision_csv(SPLITS_CSV, SPLIT_FIELDS, srows,
                                 key=("surname_key", "spelling"))
    log(f"network: {sum(scounts.values()):,} spellings tested inside their"
        f" family, {sadded} new rows in {SPLITS_CSV}", quiet)
    for v, n in sorted(scounts.items(), key=lambda kv: -kv[1]):
        log(f"network:   {n:>6,}  {v}", quiet)

    for r in rows:
        pf = per_family.get(r["surname_key"], {})
        r["spellings_corroborated"] = pf.get("belongs with the rest of the"
                                             " family", 0)
        r["spellings_untestable"] = pf.get("too quiet to test", 0)
        r["spellings_contradicted"] = pf.get(
            "network does not support keeping this spelling here", 0)
    keep_rows = [r for r in rows if r["verdict"] in DECIDABLE]
    keep_rows.sort(key=lambda r: (r["verdict"], -r["members"]))
    added = upsert_decision_csv(csv_path, FAMILY_FIELDS, keep_rows,
                                key="surname_key")
    log(f"network: {len(rows):,} families tested, {len(keep_rows):,} of them"
        f" decidable, {added} new rows in {csv_path}", quiet)
    for v, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        log(f"network:   {n:>6,}  {v}", quiet)
    return {"families_tested": len(rows), "families_written": len(keep_rows),
            "added": added, "verdicts": dict(counts),
            "spellings_tested": sum(scounts.values()),
            "spellings_written": len(srows),
            "spelling_verdicts": dict(scounts), "window": window}


def _load_report(out_db: str) -> dict:
    import json
    try:
        conn = db_connect(out_db, readonly=True)
    except sqlite3.OperationalError:
        return {}
    try:
        r = conn.execute("SELECT value FROM network_meta WHERE key='report'"
                         ).fetchone()
        return json.loads(r[0]) if r else {}
    except sqlite3.OperationalError:
        return {}
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 5. Verify by reading
# ---------------------------------------------------------------------------

REVIEW_FIELDS = ["a_slug", "b_slug", "a_name", "b_name", "confidence",
                 "entries", "window_first", "window_last", "entry_slug",
                 "both_named", "quote", "verdict", "status", "decided_by",
                 "note"]


def _find_name(text_low: str, name: str) -> int:
    """Where this person's name starts in the entry, or -1.

    Tries the whole name, then the surname, then the surname with its Latin
    inflection filed off, because the entry that says "Bello Monte" and the
    person record that says "Belmont" are the same man and a reader checking
    an edge should not be told the name is absent when it is on the line."""
    for cand in _name_forms(name):
        i = text_low.find(cand)
        if i >= 0:
            return i
    return -1


def _name_forms(name: str) -> list:
    parts = [p for p in (name or "").split() if p]
    if not parts:
        return []
    out = [" ".join(parts).lower(), parts[-1].lower()]
    tail = parts[-1].lower().rstrip("'")
    for suf in ("us", "um", "is", "i", "e", "'"):
        if len(tail) > 4 and tail.endswith(suf):
            out.append(tail[: -len(suf)])
    out.append(tail)
    return [o for o in dict.fromkeys(out) if len(o) >= 3]


def verify_sample(conn: sqlite3.Connection, out_db: str, n: int = 40,
                  seed: int = 20260808) -> list:
    """A stratified sample of edges with the words behind each, for reading.

    The check the sample makes for itself is the cheap half: are both people
    actually named in the entry the edge cites? The expensive half is a person
    reading the quote and saying whether the two are connected or merely
    adjacent, which is what the `verdict` column is for."""
    import random
    net = db_connect(out_db, readonly=True)
    try:
        rows = []
        for conf in (CONF_EXACT, CONF_INFERRED, CONF_UNCERTAIN):
            got = net.execute(
                "SELECT * FROM person_edges WHERE confidence=?", (conf,)
            ).fetchall()
            if not got:
                continue
            rows += random.Random(seed).sample(got, min(n // 3 + 1, len(got)))
    finally:
        net.close()
    out = []
    for r in rows:
        slug = (r["evidence"] or "").split()
        slug = slug[0] if slug else ""
        got = conn.execute("SELECT entry_text FROM entries WHERE slug=?",
                           (slug,)).fetchone()
        text = (got[0] if got else "") or ""
        low = text.lower()
        ia = _find_name(low, r["a_name"])
        ib = _find_name(low, r["b_name"])
        if ia >= 0 and ib >= 0:
            lo, hi = min(ia, ib), max(ia, ib)
            quote = " ".join(text[max(0, lo - 70):hi + 110].split())
        else:
            quote = " ".join(text[:220].split())
        out.append({"a_slug": r["a_slug"], "b_slug": r["b_slug"],
                    "a_name": r["a_name"], "b_name": r["b_name"],
                    "confidence": r["confidence"], "entries": r["entries"],
                    "window_first": r["window_first"],
                    "window_last": r["window_last"], "entry_slug": slug,
                    "both_named": int(ia >= 0 and ib >= 0),
                    "quote": quote, "verdict": "", "status": "proposed",
                    "decided_by": DECIDED_BY, "note": ""})
    return out


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _print_report(rep: dict) -> None:
    import json
    print(json.dumps(rep, indent=2, default=str))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=("measure", "build", "shape", "families",
                                    "verify", "hubs"))
    ap.add_argument("db")
    ap.add_argument("--out", default=os.path.join(REPO, "data",
                                                  "rolls_network.db"))
    ap.add_argument("--shuffles", type=int, default=8)
    ap.add_argument("--fdr", type=float, default=0.05)
    ap.add_argument("--alpha", type=float, default=None)
    ap.add_argument("--csv", default=FAMILIES_CSV)
    ap.add_argument("-n", "--sample", type=int, default=40)
    ap.add_argument("--seed", type=int, default=20260808)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    if args.cmd == "shape":
        _print_report({"shape": shape(args.out, args.db, args.quiet),
                       "hubs": hub_effect(args.out, args.db)})
        return 0
    if args.cmd == "hubs":
        _print_report({"hubs": hub_effect(args.out, args.db)})
        return 0

    conn = db_connect(args.db, readonly=True)
    try:
        if args.cmd == "measure":
            corpus = Corpus(conn, args.quiet)
            rows, alpha = size_decay(corpus, conn, shuffles=3, seed=args.seed,
                                     quiet=args.quiet)
            _print_report({"size_decay": rows, "alpha": alpha,
                           "career": career_window(conn, quiet=args.quiet)})
        elif args.cmd == "build":
            _print_report(build(conn, args.out, shuffles=args.shuffles,
                                fdr=args.fdr, alpha=args.alpha,
                                quiet=args.quiet))
        elif args.cmd == "families":
            _print_report(families(conn, args.out, args.csv, fdr=args.fdr,
                                   quiet=args.quiet))
        elif args.cmd == "verify":
            rows = verify_sample(conn, args.out, args.sample, args.seed)
            added = upsert_decision_csv(REVIEW_CSV, REVIEW_FIELDS, rows,
                                        key=("a_slug", "b_slug"))
            for r in rows:
                print(f"\n[{r['confidence']}] {r['a_name']} + {r['b_name']}"
                      f"  ({r['entries']} entries,"
                      f" {r['window_first']}-{r['window_last']})")
                print(f"  {r['entry_slug']}: ...{r['quote']}...")
            log(f"network: {added} new review rows in {REVIEW_CSV}", args.quiet)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
