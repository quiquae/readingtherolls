"""The people network, one rule at a time.

Every test here pins a decision the pass makes about evidence: what counts as
two witnesses, what a long list is worth, and what a person record is allowed
to claim about time. The numbers are small enough to check by hand; the corpus
behaviour they stand for is in the module docstring.
"""
import sqlite3

import numpy as np

from etl import network as nw


# ---------------------------------------------------------------------------
# A corpus small enough to read
# ---------------------------------------------------------------------------

def make_db(entries, links, persons=None, rels=(), deaths=(), places=()):
    """entries: (id, year, text_hash). links: (entry_id, person_id)."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
      CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT, year INTEGER,
        date_confidence TEXT, text_hash TEXT, entry_text TEXT,
        location_id INTEGER);
      CREATE TABLE entry_persons (entry_id INTEGER, person_id INTEGER);
      CREATE TABLE persons (id INTEGER PRIMARY KEY, slug TEXT,
        canonical_name TEXT, display_name TEXT, surname TEXT,
        surname_key TEXT);
      CREATE TABLE person_relationships (person_id INTEGER, role TEXT,
        related_person_id INTEGER, entry_id INTEGER);
      CREATE TABLE life_events (subject_person_id INTEGER, kind TEXT,
        entry_date TEXT);
      CREATE TABLE family_labels (surname_key TEXT, label TEXT);
      CREATE TABLE locations (id INTEGER PRIMARY KEY, county TEXT);
    """)
    for eid, year, th in entries:
        conn.execute("INSERT INTO entries (id, slug, year, date_confidence,"
                     " text_hash, entry_text) VALUES (?,?,?,'exact',?,?)",
                     (eid, f"e{eid}", year, th, f"text of entry {eid}"))
    conn.executemany("INSERT INTO entry_persons VALUES (?,?)", links)
    for p in (persons or sorted({l[1] for l in links})):
        if isinstance(p, tuple):
            conn.execute("INSERT INTO persons (id, slug, canonical_name,"
                         " surname, surname_key) VALUES (?,?,?,?,?)", p)
        else:
            conn.execute("INSERT INTO persons (id, slug, canonical_name)"
                         " VALUES (?,?,?)", (p, f"p{p}", f"Person {p}"))
    conn.executemany("INSERT INTO person_relationships VALUES (?,?,?,?)", rels)
    conn.executemany("INSERT INTO life_events VALUES (?,?,?)", deaths)
    conn.executemany("INSERT INTO locations VALUES (?,?)", places)
    conn.commit()
    return conn


# ---------------------------------------------------------------------------
# Packing: the graph is built in numpy, so ids must survive the round trip
# ---------------------------------------------------------------------------

def test_a_pair_is_the_same_pair_in_either_order():
    a = np.array([7, 900, 3], dtype=np.int64)
    b = np.array([900, 7, 3], dtype=np.int64)
    assert nw.pack_pair(a, b)[0] == nw.pack_pair(b, a)[0]
    lo, hi = nw.unpack_pair(nw.pack_pair(a, b))
    assert list(lo) == [7, 7, 3] and list(hi) == [900, 900, 3]


def test_the_widest_id_the_corpus_can_hold_still_packs():
    top = np.array([nw._IDMAX], dtype=np.int64)
    lo, hi = nw.unpack_pair(nw.pack_pair(top, top))
    assert int(lo[0]) == int(hi[0]) == nw._IDMAX


def test_an_id_too_wide_to_pack_is_refused_not_silently_wrapped():
    too_big = np.array([nw._IDMAX + 1], dtype=np.int64)
    try:
        nw.pack_pair(too_big, too_big)
    except ValueError:
        return
    raise AssertionError("a person id past the packing width must raise")


# ---------------------------------------------------------------------------
# The same entry twice is not two witnesses
# ---------------------------------------------------------------------------

def test_a_repeated_entry_is_counted_once():
    # two scans of one volume: identical text, different rows
    conn = make_db([(1, 1300, "aaa"), (2, 1300, "aaa")],
                   [(1, 10), (1, 11), (2, 10), (2, 11)])
    c = nw.Corpus(conn, quiet=True)
    assert len(c.entry_id) == 1
    keys, _ = c.pair_instances()
    assert keys.size == 1


def test_an_entry_naming_one_person_makes_no_pair():
    conn = make_db([(1, 1300, "a"), (2, 1300, "b")],
                   [(1, 10), (2, 10), (2, 11)])
    c = nw.Corpus(conn, quiet=True)
    assert list(c.entry_id) == [2]
    assert c.pair_instances()[0].size == 1


def test_every_pair_in_an_entry_is_produced_exactly_once():
    conn = make_db([(1, 1300, "a")], [(1, 10), (1, 11), (1, 12), (1, 13)])
    keys, eidx = nw.Corpus(conn, quiet=True).pair_instances()
    assert keys.size == 6 == len(set(keys.tolist()))
    assert set(eidx.tolist()) == {0}


# ---------------------------------------------------------------------------
# A name in a list of 951 is not a companion
# ---------------------------------------------------------------------------

def test_a_two_name_entry_is_worth_one_and_longer_lists_less():
    conn = make_db([(1, 1300, "a"), (2, 1300, "b")],
                   [(1, 10), (1, 11)] + [(2, p) for p in range(20, 31)])
    c = nw.Corpus(conn, quiet=True)
    w = nw.entry_weights(c, alpha=0.8)
    by_size = dict(zip(c.entry_size.tolist(), w.tolist()))
    assert by_size[2] == 1.0
    assert by_size[11] < 0.2                     # a list of eleven, per pair
    assert by_size[11] > 0


def test_the_weight_falls_as_the_list_grows_at_every_size():
    sizes = np.array([2, 3, 5, 10, 50, 200, 951])
    fake = type("C", (), {"entry_size": sizes})()
    w = nw.entry_weights(fake, alpha=0.8)
    assert list(w) == sorted(w, reverse=True)
    assert w[-1] < w[0] / 100                    # 951 names, versus two


def test_the_decay_is_measured_from_stated_kin_not_assumed():
    # Two-name entries pair kin; a long list pairs nobody in particular. The
    # fitted exponent must come out positive (association really does decay).
    entries = [(i, 1300, f"h{i}") for i in range(1, 41)]
    links = []
    rels = []
    for i in range(1, 21):                       # 20 two-name entries, all kin
        a, b = 100 + i, 200 + i
        links += [(i, a), (i, b)]
        # the clause is read from some OTHER entry, so this pairing is real
        # evidence and not the relationship vouching for itself
        rels.append((a, "son", b, 900 + i))
    for i in range(21, 41):                      # 20 lists of twelve strangers
        links += [(i, 300 + j) for j in range(12)]
    conn = make_db(entries, links, rels=rels)
    c = nw.Corpus(conn, quiet=True)
    rows, alpha = nw.size_decay(c, conn, shuffles=2, quiet=True)
    assert alpha > 0
    small = [r for r in rows if r["band"] == "2-2"][0]
    assert small["kin_pairs_observed"] > 0


def test_kin_stated_in_an_entry_do_not_vouch_for_themselves():
    # the only co-occurrence is the very entry the relationship was read from
    conn = make_db([(1, 1300, "a")], [(1, 10), (1, 11)],
                   rels=[(10, "son", 11, 1)])
    c = nw.Corpus(conn, quiet=True)
    rows, _ = nw.size_decay(c, conn, shuffles=1, quiet=True)
    assert sum(r["kin_pairs_observed"] for r in rows) == 0


# ---------------------------------------------------------------------------
# A person record belongs to a span
# ---------------------------------------------------------------------------

def test_a_record_attested_after_its_own_death_holds_more_than_one_man():
    conn = make_db([(1, 1300, "a"), (2, 1350, "b")],
                   [(1, 10), (1, 11), (2, 10), (2, 11)],
                   deaths=[(10, "death", "1310-05-01")])
    cls = nw.life_classes(conn, window=51)
    assert cls[10] == nw.LIFE_CONTRADICTED


def test_a_record_dying_in_two_different_years_holds_more_than_one_man():
    conn = make_db([(1, 1300, "a")], [(1, 10), (1, 11)],
                   deaths=[(10, "death", "1300-01-01"),
                           (10, "death", "1340-01-01")])
    assert nw.life_classes(conn, window=51)[10] == nw.LIFE_CONTRADICTED


def test_a_record_attested_longer_than_a_career_is_probably_several_men():
    conn = make_db([(1, 1200, "a"), (2, 1290, "b")],
                   [(1, 10), (1, 11), (2, 10), (2, 11)])
    cls = nw.life_classes(conn, window=51)
    assert cls[10] == nw.LIFE_WIDE


def test_a_record_inside_one_career_is_left_alone():
    conn = make_db([(1, 1300, "a"), (2, 1320, "b")],
                   [(1, 10), (1, 11), (2, 10), (2, 11)])
    assert nw.life_classes(conn, window=51)[10] == nw.LIFE_TIGHT


def test_the_career_window_is_read_off_records_their_own_death_allows():
    # one record dies at 1350 having first appeared in 1330 (a 20 year career);
    # the other goes on being named for another century and is excluded
    conn = make_db([(1, 1330, "a"), (2, 1350, "b"), (3, 1450, "c")],
                   [(1, 10), (1, 11), (2, 10), (2, 11), (3, 20), (3, 21)],
                   deaths=[(10, "death", "1350-01-01"),
                           (20, "death", "1340-01-01")])
    out = nw.career_window(conn, quiet=True)
    assert out["attested_after_their_own_death"] == 1
    assert out["behave_like_one_man"] == 1
    assert out["window_years"] == 20


# ---------------------------------------------------------------------------
# Time discipline on an edge
# ---------------------------------------------------------------------------

def test_the_densest_window_finds_the_generation_that_carries_the_edge():
    years = np.array([1200, 1305, 1310, 1315, 1400])
    mass = np.array([1.0, 1.0, 1.0, 1.0, 1.0])
    lo, hi, m, n = nw.densest_window(years, mass, window=51)
    assert (lo, hi, n) == (1305, 1315, 3)
    assert m == 3.0


def test_the_densest_window_weighs_evidence_not_entries():
    years = np.array([1200, 1210, 1400])
    mass = np.array([0.01, 0.01, 5.0])           # one close pairing outweighs two lists
    lo, hi, m, n = nw.densest_window(years, mass, window=51)
    assert (lo, hi, n) == (1400, 1400, 1)
    assert m == 5.0


def test_a_window_wide_enough_swallows_everything():
    years = np.array([1200, 1300, 1400])
    lo, hi, m, n = nw.densest_window(years, np.ones(3), window=500)
    assert (lo, hi, n) == (1200, 1400, 3)


# ---------------------------------------------------------------------------
# Grouping pairs, and the popularity bands
# ---------------------------------------------------------------------------

def test_pairs_are_grouped_with_their_evidence_intact():
    keys = np.array([5, 5, 7], dtype=np.int64)
    w = np.array([1.0, 0.5, 2.0])
    years = np.array([1300, 1310, 1290], dtype=np.int32)
    uniq, mass, count, starts, order, (ys,) = nw.reduce_pairs(keys, w, years)
    assert list(uniq) == [5, 7]
    assert list(mass) == [1.5, 2.0]
    assert list(count) == [2, 1]
    assert list(ys[starts[0]:starts[1]]) == [1300, 1310]


def test_popularity_bands_are_geometric_and_cover_the_whole_range():
    deg = np.array([0, 1, 2, 5, 40, 900])
    bins = nw.degree_bins(deg)
    assert bins[0] == 1 and bins[-1] >= 900
    b = nw.band_of(np.array([1, 900]), bins)
    assert b[0] == 0 and b[1] == len(bins) - 1


def test_a_pair_of_bands_does_not_depend_on_which_end_is_named_first():
    deg = np.array([0, 1, 3, 90, 900])
    bins = nw.degree_bins(deg)
    x = nw.pair_band(np.array([1]), np.array([4]), deg, bins)
    y = nw.pair_band(np.array([4]), np.array([1]), deg, bins)
    assert x[0] == y[0]


# ---------------------------------------------------------------------------
# The vocabulary is words, and it is the project's own
# ---------------------------------------------------------------------------

def test_the_confidence_words_are_the_ones_the_rest_of_the_pipeline_uses():
    from etl import houses
    assert {nw.CONF_EXACT, nw.CONF_INFERRED, nw.CONF_UNCERTAIN} == \
        {houses.CONF_EXACT, houses.CONF_INFERRED, houses.CONF_UNCERTAIN}


def test_the_life_classes_are_words_and_they_say_what_they_mean():
    for w in (nw.LIFE_CONTRADICTED, nw.LIFE_WIDE, nw.LIFE_TIGHT):
        assert "man" in w and not any(ch.isdigit() for ch in w)


# ---------------------------------------------------------------------------
# End to end, on a corpus of eleven entries
# ---------------------------------------------------------------------------

def _tiny_corpus():
    """Two men who always appear together, inside one long list of strangers
    who never do."""
    entries = [(i, 1300 + i, f"h{i}") for i in range(1, 6)]
    links = [(i, 10) for i in range(1, 6)] + [(i, 11) for i in range(1, 6)]
    entries.append((6, 1305, "big"))
    links += [(6, p) for p in range(20, 60)] + [(6, 10), (6, 11)]
    persons = [(10, "p10", "Adam Marshall", "Marshall", "marshl"),
               (11, "p11", "Ralph Mareschal", "Mareschal", "marshl")]
    persons += [(p, f"p{p}", f"Stranger {p}", f"S{p}", f"s{p}") for p in range(20, 60)]
    return make_db(entries, links, persons=persons)


def test_build_keeps_the_constant_companions_and_writes_their_evidence(tmp_path):
    conn = _tiny_corpus()
    out = str(tmp_path / "net.db")
    rep = nw.build(conn, out, shuffles=2, quiet=True)
    got = sqlite3.connect(out)
    got.row_factory = sqlite3.Row
    rows = got.execute("SELECT * FROM person_edges").fetchall()
    pair = [r for r in rows if {r["a_id"], r["b_id"]} == {10, 11}]
    assert pair, "the two men who always appear together must survive"
    r = pair[0]
    assert r["entries"] == 6
    assert r["evidence"].split()                 # the entries are named
    assert r["confidence"] in (nw.CONF_INFERRED, nw.CONF_UNCERTAIN)
    assert rep["edges"] >= 1


def test_build_records_how_a_person_record_behaves_in_time_on_every_edge(tmp_path):
    conn = _tiny_corpus()
    out = str(tmp_path / "net.db")
    nw.build(conn, out, shuffles=2, quiet=True)
    got = sqlite3.connect(out)
    got.row_factory = sqlite3.Row
    for r in got.execute("SELECT a_life, b_life FROM person_edges"):
        assert r["a_life"] in (nw.LIFE_TIGHT, nw.LIFE_WIDE,
                               nw.LIFE_CONTRADICTED, "")
        assert r["b_life"] in (nw.LIFE_TIGHT, nw.LIFE_WIDE,
                               nw.LIFE_CONTRADICTED, "")


def test_a_stated_relationship_is_called_exact_whatever_the_statistics_say(tmp_path):
    conn = make_db([(1, 1300, "a")], [(1, 10), (1, 11)],
                   rels=[(10, "son", 11, 99)])
    out = str(tmp_path / "net.db")
    nw.build(conn, out, shuffles=1, quiet=True)
    got = sqlite3.connect(out)
    got.row_factory = sqlite3.Row
    rows = got.execute("SELECT * FROM person_edges").fetchall()
    assert [r["confidence"] for r in rows] == [nw.CONF_EXACT]
    assert rows[0]["basis"] == "stated"


def test_an_edge_spread_over_centuries_is_narrowed_or_dropped(tmp_path):
    # the same two names in 1220 and again in 1420: not one pair of men
    entries = [(1, 1220, "a"), (2, 1222, "b"), (3, 1420, "c"), (4, 1422, "d")]
    links = [(e, p) for e in (1, 2, 3, 4) for p in (10, 11)]
    conn = make_db(entries, links)
    out = str(tmp_path / "net.db")
    rep = nw.build(conn, out, shuffles=1, window=51, quiet=True)
    got = sqlite3.connect(out)
    got.row_factory = sqlite3.Row
    rows = got.execute("SELECT * FROM person_edges").fetchall()
    assert rep["killed_by_time"] + rep["narrowed_by_time"] >= 1
    for r in rows:
        assert r["window_last"] - r["window_first"] <= 51


def test_a_corpus_that_records_no_death_does_not_invent_a_career_length():
    conn = make_db([(1, 1200, "a"), (2, 1420, "b")], [(1, 10), (1, 11),
                                                      (2, 10), (2, 11)])
    out = nw.career_window(conn, quiet=True)
    assert out["window_available"] is False
    assert out["window_years"] == nw.NO_WINDOW


def test_families_are_judged_against_the_network_and_proposed_not_applied(tmp_path):
    conn = _tiny_corpus()
    out = str(tmp_path / "net.db")
    nw.build(conn, out, shuffles=2, quiet=True)
    csv = str(tmp_path / "fams.csv")
    res = nw.families(conn, out, csv, quiet=True)
    assert res["families_tested"] >= 1
    # the two Marshalls are written two different ways and stand together in
    # five entries, so the phonetic merge is corroborated
    assert "network supports the merge" in res["verdicts"]
    with open(csv, encoding="utf-8") as f:
        head, first = f.readline(), f.readline()
    assert "status" in head and "decided_by" in head
    assert "proposed" in first


def test_a_family_too_quiet_to_test_is_said_to_be_so_not_scored(tmp_path):
    # two men who share a surname key and appear once each, never together:
    # chance would not have put them together either, so nothing is proved
    conn = make_db([(1, 1300, "a"), (2, 1300, "b")],
                   [(1, 10), (1, 12), (2, 11), (2, 13)],
                   persons=[(10, "p10", "A Hale", "Hale", "hal"),
                            (11, "p11", "B Hayle", "Hayle", "hal"),
                            (12, "p12", "C Other", "Other", "oth1"),
                            (13, "p13", "D Other", "Other", "oth2")])
    out = str(tmp_path / "net.db")
    nw.build(conn, out, shuffles=1, quiet=True)
    res = nw.families(conn, out, str(tmp_path / "f.csv"), quiet=True)
    assert "too quiet to test" in res["verdicts"]
