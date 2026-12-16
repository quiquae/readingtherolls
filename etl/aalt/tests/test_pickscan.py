"""One scan per volume: that the two modes share one judgement, and that the
judgement is the one argued in the module. No network, no served corpus."""
import csv
import sqlite3

from etl.aalt import pickscan as ps

# A calendar entry is formulaic, and its opening is the most formulaic part of
# it. These two writs share their first sixty characters and say different
# things, which is the case the crude test cannot tell from a duplicate.
OPENING = ("To the sheriff of Gloucester. Order to cause proclamation to be"
           " made throughout his bailiwick ")
WRIT = OPENING + ("that no wheat, beans or other victuals be carried to the"
                  " Scotch rebels, taking security of the merchants of"
                  " Bristol and Kaernarvan. By K.")
TWIN_OPENING = OPENING + ("that the men of Herefordshire assemble at"
                          " Newcastle upon Tyne with horses and arms to set"
                          " out against the enemy in Gascony. By p.s.")
# The same writ as a second library's scanner read it: a letter astray in one
# place name, a comma for a full stop at the end.
WRIT_AGAIN = WRIT.replace("Kaernarvan", "Kaernarvau").replace("By K.", "By K,.")


def test_words_are_words_and_not_speckle():
    assert ps.words("Grant to the abbot of Ramsey") == 6
    # A stained page yields tokens all day. It does not yield words.
    assert ps.words("l1 rn ; . 4 tt xj ///") == 0


def test_two_readings_of_one_writ_agree_and_a_twin_opening_does_not():
    a, b = ps.signature(WRIT), ps.signature(WRIT_AGAIN)
    assert ps.agreement(a, b) >= ps.ENTRY_MATCH
    twin = ps.signature(TWIN_OPENING)
    assert WRIT[:60] == TWIN_OPENING[:60]          # the crude test would fire
    assert ps.agreement(a, twin) < ps.ENTRY_MATCH  # this one does not


def test_overlap_is_of_the_shorter_span():
    assert ps.overlap((1300, 1310), (1300, 1310)) == 1.0
    assert ps.overlap((1300, 1310), (1305, 1400)) == 6 / 11
    assert ps.overlap((1300, 1310), (1400, 1410)) == 0.0


def test_quality_prefers_the_scan_that_kept_the_margin():
    """The scan with more entries loses when it dated fewer of them: it read
    the writs and lost the marginal column, which is the index."""
    lost_margin = {"entries": 900, "dated": 300, "words": 30000}
    kept_margin = {"entries": 850, "dated": 840, "words": 90000}
    assert ps.quality(kept_margin) > ps.quality(lost_margin)
    # And a scan that broke one writ into two is not paid twice for it: it
    # doubled its entries and the words on the page did not move.
    split = {"entries": 1680, "dated": 1660, "words": 89000}
    assert ps.quality(kept_margin) > ps.quality(split)


def test_choose_keeps_the_scan_that_leaves_the_least_behind():
    """A scan that never split a page into the writs on it carries more words
    and is still the wrong one to keep. What settles it is what a retirement
    would destroy, not what a scan weighs."""
    unsplit = {"identifier": "demo", "entries": 1333, "dated": 1333,
               "words": 300000, "span": (1272, 1281)}
    split = {"identifier": "scan", "entries": 4905, "dated": 4903,
             "words": 260000, "span": (1272, 1281)}
    assert ps.quality(unsplit) > ps.quality(split)      # on words the demo wins
    stranded = {("demo", "scan"): 900, ("scan", "demo"): 4251}
    kept = ps.choose([unsplit, split],
                     lambda m, k: stranded[(m["identifier"], k["identifier"])])
    assert [s["identifier"] for s in kept] == ["scan", "demo"]


def test_group_anchors_on_the_best_scan_and_both_modes_use_it():
    scans = [
        {"identifier": "poor", "entries": 10, "dated": 3, "words": 100,
         "span": (1300, 1302)},
        {"identifier": "best", "entries": 20, "dated": 20, "words": 900,
         "span": (1300, 1310)},
        {"identifier": "other", "entries": 20, "dated": 20, "words": 800,
         "span": (1400, 1410)},
    ]
    groups = ps.group(scans, lambda a, b:
                      ps.overlap(a["span"], b["span"]) >= ps.SAME_VOLUME_OVERLAP)
    assert [[s["identifier"] for s in g] for g in groups] == \
        [["best", "poor"], ["other"]]


def _index(entries):
    by_date = {}
    for date, text in entries:
        by_date.setdefault(date, []).append(ps.signature(text))
    return by_date


def test_covered_counts_the_share_found_in_the_other():
    a = _index([("1321-03-08", WRIT), ("1321-03-09", TWIN_OPENING)])
    b = _index([("1321-03-08", WRIT_AGAIN)])
    assert ps.covered(a, b) == (1, 2)
    assert ps.covered(b, a) == (1, 1)


def test_strangers_ignores_the_day_but_spends_each_counterpart_once():
    """The chancery repeats itself. A writ enrolled twice stands twice in the
    book, and retiring the scan that read both must count the loss."""
    # The same writ, filed by the surviving scan under a day it misread.
    loser = _index([("1321-03-08", WRIT)])
    winner = _index([("1321-03-18", WRIT_AGAIN)])
    assert ps.strangers(loser, winner) == 0
    # Enrolled twice in the loser, read once by the winner: one is lost.
    twice = _index([("1321-03-08", WRIT), ("1322-07-01", WRIT_AGAIN)])
    assert ps.strangers(twice, winner) == 1
    # And a writ the winner never read at all is lost whatever the day.
    assert ps.strangers(_index([("1321-03-08", TWIN_OPENING)]), winner) == 1


def test_align_is_the_pairing_that_strangers_counts():
    """The count in the decisions file and the pairs written into the corpus
    are one reading of the two scans, not two: what `align` could not pair is
    exactly what `strangers` counts, so the file a human decided from and the
    marks that carry the decision out cannot come to disagree."""
    loser = [("a", ps.signature(WRIT)), ("b", ps.signature(TWIN_OPENING))]
    winner = [("x", ps.signature(WRIT_AGAIN))]
    pairs = ps.align(loser, winner)
    assert [(a, b) for a, b, _score in pairs] == [("a", "x")]
    assert pairs[0][2] >= ps.ENTRY_MATCH          # and it says how well
    # The same two scans through the counting door: one writ paired, one alone.
    held = _index([("1321-03-08", WRIT), ("1321-03-09", TWIN_OPENING)])
    assert ps.strangers(held, _index([("1321-03-18", WRIT_AGAIN)])) == 1
    # Each counterpart is spent once, so a writ enrolled twice on one side and
    # read once on the other leaves its second enrolment unpaired.
    twice = [("first", ps.signature(WRIT)), ("second", ps.signature(WRIT))]
    assert [(a, b) for a, b, _s in ps.align(twice, winner)] == [("first", "x")]


def test_the_cost_of_a_retirement_is_the_same_number_twice():
    """It goes into a file a human decides from, so it cannot depend on the
    order a set happens to iterate in."""
    many = _index([(f"1321-03-{d:02d}", WRIT.replace("Bristol", f"Bristo{d}"))
                   for d in range(1, 20)])
    few = _index([("1321-03-05", WRIT_AGAIN), ("1322-01-01", TWIN_OPENING)])
    assert len({ps.strangers(many, few) for _ in range(5)}) == 1
    assert len({ps.strangers(few, many) for _ in range(5)}) == 1


def test_judge_is_the_one_ending_both_modes_share():
    """--dir and --db differ in where the scans come from and in what the
    sameness test may look at. Everything after that is this."""
    held = {"keeper": _index([("1321-03-08", WRIT),
                              ("1321-03-09", TWIN_OPENING)]),
            "loser": _index([("1321-03-08", WRIT_AGAIN)])}
    scans = [{"identifier": "keeper", "at": "keeper", "roll": "patent",
              "entries": 2, "dated": 2, "words": 60, "span": (1321, 1321)},
             {"identifier": "loser", "at": "loser", "roll": "patent",
              "entries": 1, "dated": 1, "words": 30, "span": (1321, 1321)}]
    rows = ps.judge(scans, held.get, lambda a, b: True, quiet=True)
    assert ps.chosen(rows) == ["keeper"]
    drop = ps.retired(rows)
    assert drop[0]["identifier"] == "loser"
    assert drop[0]["shared"] == 100.0     # its one writ is in the keeper
    assert drop[0]["unmatched"] == 0      # so retiring it destroys nothing


def _corpus(path, books):
    """A corpus of the shape probe_corpus reads: volumes and dated entries."""
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE volumes (id INTEGER PRIMARY KEY,"
                 " volume_code TEXT)")
    conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY,"
                 " volume_id INTEGER, source TEXT, entry_date TEXT,"
                 " entry_text TEXT)")
    for vid, (code, source, entries) in enumerate(books, start=1):
        conn.execute("INSERT INTO volumes VALUES (?,?)", (vid, code))
        for date, text in entries:
            conn.execute("INSERT INTO entries (volume_id, source, entry_date,"
                         " entry_text) VALUES (?,?,?,?)",
                         (vid, source, date, text))
    conn.commit()
    conn.close()


_ADDRESS = {"wine": "sheriff of Gloucester", "wool": "escheator beyond Trent",
            "kent": "bailiffs of Sandwich"}


def _writs(n, book="wine"):
    """n dated writs of one printed book, in that book's own names.

    Two books here share their grammar and nothing else, and two writs of one
    book share their address and nothing else, because a test whose writs all
    resemble each other proves nothing about telling books apart."""
    return [(f"13{20 + i // 30:02d}-03-{1 + i % 28:02d}",
             f"To the {_ADDRESS[book]}. Order touching Bradewell{book}{i},"
             f" Cotesbach{book}{i}, Wolstanton{book}{i}, Ashwell{book}{i},"
             f" Bicester{book}{i}, Hardwick{book}{i} and Kilsby{book}{i}.")
            for i in range(n)]


def test_survey_corpus_finds_the_book_behind_two_scans(tmp_path):
    good = _writs(60)
    # The second scan of the same book: the same writs, a letter astray in
    # each, and eight pages it never read.
    again = [(d, t.replace("Bradewell", "Bradewetl")) for d, t in good[:52]]
    other = _writs(60, book="wool")            # a different book entirely
    db = str(tmp_path / "corpus.db")
    _corpus(db, [("patent/ia_scan_a", "ia", good),
                 ("patent/ia_scan_b", "ia", again),
                 ("patent/ia_scan_c", "ia", other)])
    from etl.db import connect
    rows = ps.survey_corpus(connect(db, readonly=True), "ia", quiet=True)

    assert ps.chosen(rows) == ["patent/ia_scan_a", "patent/ia_scan_c"]
    drop = ps.retired(rows)
    assert [r["identifier"] for r in drop] == ["patent/ia_scan_b"]
    assert drop[0]["over"] == "patent/ia_scan_a"
    assert drop[0]["entries"] == 52          # exactly what retiring it costs
    assert drop[0]["unmatched"] == 0         # and none of it is unique
    assert float(drop[0]["shared"]) >= 100 * ps.SAME_BOOK_COVERAGE


def test_a_scan_that_holds_pages_the_winner_lost_says_so(tmp_path):
    good = _writs(60)
    # Same book, read worse, but it holds eight writs the winner never got.
    again = [(d, t.replace("Bradewell", "Bradewetl")) for d, t in good[:50]] \
        + _writs(8, book="kent")
    db = str(tmp_path / "corpus.db")
    _corpus(db, [("patent/ia_scan_a", "ia", good),
                 ("patent/ia_scan_b", "ia", again)])
    from etl.db import connect
    rows = ps.survey_corpus(connect(db, readonly=True), "ia", quiet=True)
    drop = ps.retired(rows)
    assert len(drop) == 1
    assert drop[0]["unmatched"] == 8


def test_two_sources_are_two_readings_and_never_a_duplicate(tmp_path):
    """The REF transcription and the OCR of one book are held side by side on
    purpose. Whatever they share, neither supersedes the other, and that holds
    against every OCR source, not only the Archive's."""
    good = _writs(60)
    db = str(tmp_path / "corpus.db")
    _corpus(db, [("patent/ia_scan_a", "ia", good),
                 ("patent/ref_vol1", "ref", good),
                 ("patent/ia_iowa_v1", "uiowa", _writs(60, book="wool")),
                 ("patent/ia_hathi_v1", "hathitrust",
                  _writs(60, book="kent"))])
    from etl.db import connect
    conn = connect(db, readonly=True)
    for source in ("ia", "uiowa", "hathitrust"):
        rows = ps.survey_corpus(conn, source, quiet=True)
        assert ps.retired(rows) == []
        assert "patent/ref_vol1" not in {r["identifier"] for r in rows}
    ref = ps.survey_corpus(conn, "ref", quiet=True)
    assert ps.retired(ref) == []
    assert [r["identifier"] for r in ref] == ["patent/ref_vol1"]


def test_the_same_book_test_never_pairs_ref_with_ocr():
    """The population keeps ref out of an OCR survey, and the same-book test
    refuses the pair as well, for any caller that hands it both: the reference
    transcription and the OCR of one book share every writ on purpose."""
    writs = _writs(40)
    sigs = {"ref": ps.index(writs), "ia": ps.index(writs),
            "uiowa": ps.index(writs)}
    scan = {s: {"identifier": f"patent/{s}_vol", "source": s, "at": s,
                "span": (1320, 1321)} for s in sigs}
    same = ps._same_book(lambda at: sigs[at])
    assert not same(scan["ref"], scan["ia"])
    assert not same(scan["uiowa"], scan["ref"])
    assert same(scan["uiowa"], scan["ia"])       # two scans, one book


def test_each_scan_carries_the_source_its_entries_came_from(tmp_path):
    db = str(tmp_path / "corpus.db")
    _corpus(db, [("patent/ia_scan_a", "ia", _writs(10)),
                 ("patent/ia_iowa_v1", "uiowa", _writs(10, book="wool")),
                 ("patent/ref_vol1", "ref", _writs(10, book="kent"))])
    from etl.db import connect
    conn = connect(db, readonly=True)
    for flag in ("ia", "uiowa", "hathitrust"):
        got = {s["identifier"]: s["source"]
               for s in ps.probe_corpus(conn, flag)}
        assert got == {"patent/ia_scan_a": "ia",
                       "patent/ia_iowa_v1": "uiowa"}
    assert {s["identifier"]: s["source"]
            for s in ps.probe_corpus(conn, "ref")} == {
        "patent/ref_vol1": "ref"}


def test_two_ocr_sources_are_two_scans_of_one_book(tmp_path):
    """Iowa's text of a calendar, the Archive's and HathiTrust's are each a
    library's copy of one printed book read by a machine, so a volume of one
    can be a second scan of a volume of another, and is judged like any pair.

    Found 2026-11-10: `patent/ia_iowa_h3v3` holds 1,090 of its 2,253 dated
    writs in `patent/ia_patentrollsreig01lytegoog` on their own day, every
    pair canonical on both sides, and the detector never asked, because the
    two volumes came from two sources. The keeper is the scan that leaves the
    least behind, whichever library made it."""
    good = _writs(60)
    again = [(d, t.replace("Bradewell", "Bradewetl")) for d, t in good[:52]]
    wool = _writs(60, book="wool")
    wool_again = [(d, t.replace("Kilsby", "Kilsbv")) for d, t in wool[:50]]
    db = str(tmp_path / "corpus.db")
    _corpus(db, [("patent/ia_scan_a", "ia", good),
                 ("patent/ia_iowa_v1", "uiowa", again),
                 ("patent/ia_scan_c", "ia", wool_again),
                 ("patent/ia_hathi_c", "hathitrust", wool)])
    from etl.db import connect
    conn = connect(db, readonly=True)
    rows = ps.survey_corpus(conn, "uiowa", quiet=True)
    # Sorted: the two books tie on their span, so the file lists them in the
    # order their keepers were read, which is not what this test is about.
    assert sorted((r["identifier"], r["over"]) for r in ps.retired(rows)) == [
        ("patent/ia_iowa_v1", "patent/ia_scan_a"),
        ("patent/ia_scan_c", "patent/ia_hathi_c")]
    assert sorted(ps.chosen(rows)) == ["patent/ia_hathi_c", "patent/ia_scan_a"]
    # One population, so asked as any of its sources it answers alike.
    assert ps.survey_corpus(conn, "ia", quiet=True) == rows
    assert ps.survey_corpus(conn, "hathitrust", quiet=True) == rows


def test_a_nomination_across_sources_survives_a_run_of_either(tmp_path,
                                                              capsys):
    """The trap the 2026-11-10 survey named: a row nominating the Iowa volume
    over the ia one, written by hand, would be dropped by the next `--source
    uiowa` run, which saw no ia volume and restated it as a keeper. Each
    flag now surveys the whole population, so each run makes the
    nomination itself and the file reads the same after both."""
    good = _writs(60)
    again = [(d, t.replace("Bradewell", "Bradewetl")) for d, t in good[:52]]
    db = str(tmp_path / "corpus.db")
    _corpus(db, [("patent/ia_scan_a", "ia", good),
                 ("patent/ia_iowa_v1", "uiowa", again)])
    path = str(tmp_path / "scan_duplicates.csv")
    assert ps.main(["--db", db, "--source", "uiowa", "--out", path,
                    "--quiet"]) == 0
    first = _ledger(path)
    assert [(r["identifier"], r["over"]) for r in first] == [
        ("patent/ia_scan_a", ""), ("patent/ia_iowa_v1", "patent/ia_scan_a")]
    # The summary says which sources it judged together.
    assert "ia, uiowa, hathitrust" in capsys.readouterr().err
    assert ps.main(["--db", db, "--source", "ia", "--out", path,
                    "--quiet"]) == 0
    assert _ledger(path) == first


def test_nothing_is_ever_emitted_as_decided(tmp_path):
    db = str(tmp_path / "corpus.db")
    _corpus(db, [("patent/ia_scan_a", "ia", _writs(40)),
                 ("patent/ia_scan_b", "ia", _writs(40))])
    from etl.db import connect
    rows = ps.survey_corpus(connect(db, readonly=True), "ia", quiet=True)
    assert rows and all(r["status"] == "proposed" for r in rows)
    assert all(r["decided_by"] == "etl.aalt.pickscan" for r in rows)


def test_merge_keeps_what_a_human_settled(tmp_path):
    path = str(tmp_path / "scan_duplicates.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=ps.COLS + ["reviewer"])
        w.writeheader()
        w.writerow({"identifier": "patent/ia_kept", "chosen": "yes",
                    "status": "confirmed", "decided_by": "owner",
                    "note": "checked against the printed volume",
                    "reviewer": "CB"})
        w.writerow({"identifier": "patent/ia_stale", "status": "proposed",
                    "decided_by": "etl.aalt.pickscan"})
    fresh = [{"identifier": "patent/ia_kept", "status": "proposed",
              "decided_by": "etl.aalt.pickscan", "note": "machine again"},
             {"identifier": "patent/ia_new", "status": "proposed",
              "decided_by": "etl.aalt.pickscan", "note": ""}]
    merged, extra = ps.merge_decisions(path, fresh)
    assert extra == ["reviewer"]
    kept = [r for r in merged if r["identifier"] == "patent/ia_kept"]
    assert len(kept) == 1                       # the machine did not restate it
    assert kept[0]["status"] == "confirmed"
    assert kept[0]["note"] == "checked against the printed volume"
    assert kept[0]["reviewer"] == "CB"
    assert [r["identifier"] for r in merged] == ["patent/ia_kept",
                                                 "patent/ia_new"]
    ps.write_decisions(path, merged, extra)
    with open(path, newline="", encoding="utf-8") as f:
        back = list(csv.DictReader(f))
    assert back[0]["reviewer"] == "CB" and back[0]["status"] == "confirmed"


def _ledger(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_a_survey_of_one_source_keeps_the_other_sources_proposals(tmp_path):
    """A run must not withdraw the nominations of a source it cannot judge.

    The Iowa ingest of 2026-11-10 needs `pickscan --db <corpus> --source
    uiowa --out data/aalt/scan_duplicates.csv`, and on that file the merge
    kept only a human's rows and this run's: 140 proposed ia rows would go,
    4 of them nominations still waiting for the owner. ia is in the uiowa
    run's population now, so the source it cannot judge is ref: a row of a
    volume this run never surveyed is not this run's to drop."""
    good = _writs(60)
    again = [(d, t.replace("Bradewell", "Bradewetl")) for d, t in good[:52]]
    db = str(tmp_path / "corpus.db")
    _corpus(db, [("patent/ia_scan_a", "ia", good),
                 ("patent/ia_scan_b", "ia", again),
                 ("patent/ref_vol1", "ref", _writs(40, book="wool"))])
    path = str(tmp_path / "scan_duplicates.csv")
    assert ps.main(["--db", db, "--source", "ia", "--out", path,
                    "--quiet"]) == 0
    before = _ledger(path)
    assert [r["identifier"] for r in before] == ["patent/ia_scan_a",
                                                 "patent/ia_scan_b"]
    assert before[1]["over"] == "patent/ia_scan_a"   # a nomination, proposed

    assert ps.main(["--db", db, "--source", "ref", "--out", path,
                    "--quiet"]) == 0
    after = _ledger(path)
    assert after[:2] == before                       # untouched, in place
    assert [r["identifier"] for r in after[2:]] == ["patent/ref_vol1"]


def test_a_proposal_for_a_volume_the_corpus_no_longer_holds_still_goes(tmp_path):
    """The other half: keeping another source's rows is no licence to keep
    every proposal. A machine row naming no volume of this corpus was only
    this pass talking, and goes as before."""
    db = str(tmp_path / "corpus.db")
    _corpus(db, [("patent/ia_scan_a", "ia", _writs(40)),
                 ("patent/ia_iowa_v1", "uiowa", _writs(40, book="wool"))])
    path = str(tmp_path / "scan_duplicates.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=ps.COLS)
        w.writeheader()
        w.writerow({"identifier": "patent/ia_gone", "status": "proposed",
                    "decided_by": "etl.aalt.pickscan"})
    assert ps.main(["--db", db, "--source", "uiowa", "--out", path,
                    "--quiet"]) == 0
    # Both volumes are this run's (one population), and the gone one goes.
    assert sorted(r["identifier"] for r in _ledger(path)) == [
        "patent/ia_iowa_v1", "patent/ia_scan_a"]


def test_a_survey_restates_its_own_sources_proposals(tmp_path):
    """And this run's own population is still this run's: a proposal it makes
    again replaces the row an earlier run wrote, so a figure that moved,
    moves, for every OCR source it judged, while the row of a source it
    cannot judge stays as it was."""
    db = str(tmp_path / "corpus.db")
    _corpus(db, [("patent/ia_scan_a", "ia", _writs(40)),
                 ("patent/ia_iowa_v1", "uiowa", _writs(40, book="wool")),
                 ("patent/ref_vol1", "ref", _writs(40, book="kent"))])
    path = str(tmp_path / "scan_duplicates.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=ps.COLS)
        w.writeheader()
        for ident in ("patent/ia_scan_a", "patent/ia_iowa_v1",
                      "patent/ref_vol1"):
            w.writerow({"identifier": ident, "entries": "999",
                        "status": "proposed",
                        "decided_by": "etl.aalt.pickscan"})
    assert ps.main(["--db", db, "--source", "ia", "--out", path,
                    "--quiet"]) == 0
    got = {r["identifier"]: r["entries"] for r in _ledger(path)}
    assert got == {"patent/ref_vol1": "999", "patent/ia_iowa_v1": "40",
                   "patent/ia_scan_a": "40"}
