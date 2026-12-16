"""Judging near-identical pairs, following regnal-date citations, and the
sweep that catches a link whose reason has gone stale."""
import sqlite3

import pytest

from etl import duplicates as D
from etl import entrylinks as E
from etl.textnorm import text_hash

GRANT = ("Grant to William de Kaynesham of the manor of Penbeher with the "
         "advowson of the church of Wrangelthorp and all liberties belonging "
         "to the said manor, to hold for life of the king's gift.")
CONFIRM = ("Inspeximus and confirmation, in favour of William de Kaynesham, "
           "of letters patent dated 3 May, 28 Edward I, being a grant to him "
           "of the manor of Penbeher with the advowson of the church of "
           "Wrangelthorp. For 40s. paid in the hanaper.")
INQ = ("Writ, 3 May, 28 Edward I. Devon. Inq. taken at Exeter. The manor of "
       "Penbeher (extent given) held of the king in chief by knight service, "
       "and the advowson of the church of Wrangelthorp belonging thereto.")


def _db():
    """A corpus with two volumes of one series and one inquisition volume."""
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
      CREATE TABLE roll_types(id INTEGER PRIMARY KEY, code TEXT);
      CREATE TABLE volumes(id INTEGER PRIMARY KEY, volume_code TEXT,
                           roll_type_id INT);
      CREATE TABLE entries(id INTEGER PRIMARY KEY, slug TEXT, volume_id INT,
        entry_date TEXT, entry_text TEXT, text_hash TEXT, source_file TEXT);
      INSERT INTO roll_types VALUES (1,'patent'),(2,'ipm');
      INSERT INTO volumes VALUES (1,'patent/a',1),(2,'patent/b',1),(3,'ipm/a',2);
    """)
    rows, nid = [], 0

    def add(text, vol, date, f="f1"):
        nonlocal nid
        nid += 1
        rows.append((nid, f"e{nid}", vol, date, text, text_hash(text), f))
        return nid

    ids = {
        "grant": add(GRANT, 1, "1300-05-03"),
        "confirm": add(CONFIRM, 2, "1327-06-11"),
        "inq": add(INQ, 3, "1300-05-03"),
    }
    conn.executemany("INSERT INTO entries VALUES (?,?,?,?,?,?,?)", rows)
    conn.commit()
    return conn, ids


# --- reading a citation off the page ---------------------------------------

def test_citation_date_uses_the_reign_that_was_named():
    assert E.citation_date("3", "May", "28", "Edward", "I") == "1300-05-03"
    assert E.citation_date("30", "October", "13", "Edw", "III") == "1339-10-30"
    # the scans read I as 1 and as l
    assert E.citation_date("3", "May", "28", "Edward", "1") == "1300-05-03"


def test_a_regnal_year_outside_the_reign_is_not_a_date():
    """"88 Edward III" is a misread 38; the guard belongs to etl.aalt.reigns
    and the answer is nothing, never a fabricated year."""
    assert E.citation_date("12", "November", "88", "Edward", "III") is None
    assert E.citation_date("31", "February", "28", "Edward", "I") is None
    assert E.citation_date("3", "May", "28", "Edward", "IX") is None


def test_a_bare_date_is_not_a_citation():
    """An inquisition prints its OWN writ date. Reading that as a reference to
    an earlier enrolment is what put a 1368 inquisition on a 1334 close-roll
    order about somebody else's dower."""
    assert list(E.citations_in(INQ)) == []
    assert [c[1] for c in E.citations_in(CONFIRM)] == ["1300-05-03"]


def test_the_citing_verb_names_the_relation():
    def rel(text):
        return next(E.citations_in(text))[3]
    assert rel(CONFIRM) == "confirmation"
    assert rel("Exemplification of letters patent dated 3 May, 28 Edward I.") \
        == "exemplification"
    assert rel("Revocation of the protection granted by letters patent dated"
               " 3 May, 28 Edward I.") == "revocation"
    assert rel("He produced letters patent dated 3 May, 28 Edward I.") \
        == "recital"


def test_the_scans_print_II_as_IT_and_III_as_ITI():
    """"18 Edward IT" (a 1401 confirmation). A T is read as I only beside a
    real I, so a stray letter never becomes a reign."""
    assert E.citation_date("20", "March", "18", "Edward", "IT") == "1325-03-20"
    assert E.citation_date("7", "June", "5", "Edward", "ITI") == "1331-06-07"
    assert E.citation_date("3", "May", "28", "Edward", "T") is None
    text = ("Inspeximus and confirmation of letters patent dated 20 March, "
            "18 Edward IT, granting to the said Thomas 500l. yearly.")
    assert [c[1] for c in E.citations_in(text)] == ["1325-03-20"]


def test_a_charter_of_king_john_is_a_citation():
    """John's years carry no numeral ("2 John") and run Ascension to
    Ascension, which etl.aalt.reigns already computes."""
    text = ("Inspeximus and confirmation of a charter, dated at Gaytinton, "
            "28 November, 2 John, in favour of the church of Holy Trinity.")
    assert [c[1:3] for c in E.citations_in(text)] == [("1200-11-28", "charter")]


def test_a_numeral_the_scan_runs_into_the_name_is_still_read():
    """"25 Edwai" is "25 Edward I" with the I run into the name. Only John
    goes without a numeral; letting any king do so swallowed this one."""
    text = ("Inspeximus and confirmation of a charter dated at Westminster, "
            "23 July, 25 Edwai, in favour of the canons of Twynham.")
    assert [c[1] for c in E.citations_in(text)] == ["1297-07-23"]


def test_pagecites_reads_dates_with_the_same_pattern():
    """etl.pagecites reads the date beside a footnote as
    citation_date(*CITE_RE.groups()), so the pattern's groups are that
    function's arguments: a sixth group broke every dated footnote."""
    from etl.pagecites import references_in
    refs = references_in("Inspeximus and confirmation of letters patent dated "
                         "13 June, 28 Edward I [Calendar of Patent Rolls, "
                         "1292-1301, p. 518].")
    assert [r["cited_date"] for r in refs] == ["1300-06-13"]
    refs = references_in("Inspeximus of a charter dated 28 November, 2 John "
                         "[Calendar of Charter Rolls, Vol. I, p. 166].")
    assert [r["cited_date"] for r in refs] == ["1200-11-28"]


def test_a_month_broken_across_a_line_is_read_whole():
    """The flattened OCR keeps the printer's hyphen: "28 No- vember"."""
    text = ("Inspeximus and confirmation of a charter, dated at Gaytinton, "
            "28 No- vember 2 John, in favour of the church of Holy Trinity.")
    assert [c[1] for c in E.citations_in(text)] == ["1200-11-28"]


# --- resolving it to an entry ----------------------------------------------

def test_a_confirmation_links_to_the_grant_it_recites():
    conn, ids = _db()
    stats = E.link_citations(conn, quiet=True)
    assert stats["links"] == 1
    row = conn.execute(
        "SELECT entry_id, other_id, kind, direction, confidence, evidence,"
        " note, built_by FROM entry_links").fetchone()
    assert (row[0], row[1]) == tuple(sorted((ids["grant"], ids["confirm"])))
    assert row[2] == "confirmation"
    assert row[4] in E.MACHINE_TIERS
    assert "penbeher" in row[5]                 # the words it was read from
    assert "28 Edward I" in row[6]              # quoted, so a reader can check
    assert row[7] == E.BUILT_BY_CITATION


def test_every_link_carries_a_similarity():
    """The entry page multiplies this column to caption the link, so a NULL
    here is a broken page, not a missing number."""
    conn, _ids = _db()
    E.link_citations(conn, quiet=True)
    sims = [r[0] for r in conn.execute("SELECT similarity FROM entry_links")]
    assert sims and all(s is not None and 0 <= s <= 1 for s in sims)


def test_the_series_the_citation_names_is_the_series_it_searches():
    """The inquisition sits on the cited date and shares the manor and the
    church, but "letters patent" is not an inquisition."""
    conn, ids = _db()
    E.link_citations(conn, quiet=True)
    linked = {r[0] for r in conn.execute(
        "SELECT entry_id FROM entry_links UNION SELECT other_id FROM entry_links")}
    assert ids["inq"] not in linked


def test_a_citation_never_reaches_forward():
    """Chancery cites backwards. This is also what keeps a scan's twin out: a
    twin carries this entry's own date, never the date printed inside it."""
    conn, ids = _db()
    conn.execute("UPDATE entries SET entry_date = '1299-01-01' WHERE id = ?",
                 (ids["confirm"],))
    conn.commit()
    assert E.link_citations(conn, quiet=True)["links"] == 0


COUSIN_GRANT = ("Grant, for life or until further order, to the king's servant "
                "William Cousin, of 100s. a year from the fines of bread and ale "
                "at Oxford.")
COUSIN_CONFIRM = ("Inspeximus and confirmation of letters patent dated 10 "
                  "October, 11 Richard II, granting for life to William Cousin "
                  "100s. yearly.")


def _db_cousin(with_people=True):
    """The 1387 grant and its 1399 confirmation share only "life", "william"
    and "cousin", and in the corpus every one of those is in more than
    CITE_MAX_DF entries (cousin in 1,102), so the 401 close-roll orders here
    give them the same weight they have there."""
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
      CREATE TABLE roll_types(id INTEGER PRIMARY KEY, code TEXT);
      CREATE TABLE volumes(id INTEGER PRIMARY KEY, volume_code TEXT,
                           roll_type_id INT);
      CREATE TABLE entries(id INTEGER PRIMARY KEY, slug TEXT, volume_id INT,
        entry_date TEXT, entry_text TEXT, text_hash TEXT, source_file TEXT);
      INSERT INTO roll_types VALUES (1,'patent'),(2,'close');
      INSERT INTO volumes VALUES (1,'patent/a',1),(2,'patent/b',1),(3,'close/a',2);
    """)
    rows = [(1, "grant", 1, "1387-10-10", COUSIN_GRANT),
            (2, "rival", 1, "1387-10-10",
             "Grant to John Doget of the keeping of the park of Wodestok."),
            (3, "confirm", 2, "1399-10-20", COUSIN_CONFIRM)]
    filler = "Order to deliver to William, the king's cousin, for life, his lands."
    rows += [(9 + i, f"f{i}", 3, "1350-01-01", filler) for i in range(401)]
    conn.executemany("INSERT INTO entries VALUES (?,?,?,?,?,?,'f1')",
                     [(i, s, v, d, t, text_hash(t)) for i, s, v, d, t in rows])
    if with_people:
        conn.executescript("""
          CREATE TABLE persons(id INTEGER PRIMARY KEY, canonical_name TEXT,
                               display_name TEXT);
          CREATE TABLE entry_persons(id INTEGER PRIMARY KEY, entry_id INT,
                                     person_id INT);
          INSERT INTO persons VALUES (7, 'William Cousin', NULL),
                                     (8, 'John Doget', NULL);
          INSERT INTO entry_persons(entry_id, person_id) VALUES (1,7),(3,7),(2,8);
        """)
    conn.commit()
    return conn


def test_a_person_both_entries_name_is_evidence():
    """Neither entry has a word rare enough to be evidence, but both name one
    resolved person, and a person is a name: the grant is the act cited."""
    conn = _db_cousin()
    assert E.link_citations(conn, quiet=True)["links"] == 1
    row = conn.execute("SELECT entry_id, other_id, kind, evidence, note"
                       " FROM entry_links").fetchone()
    assert row[:3] == (1, 3, "confirmation")
    assert "cousin" in row[3]           # the sweep re-reads these in the text
    assert "William Cousin" in row[4]   # and the reader is told why


def test_when_words_and_people_point_at_different_acts_the_link_is_possible():
    """On 3 May 1300 one grant shares the manor with the confirmation and
    another names the same man. People may be right (they were in 9 of 14
    such pairs read), but a disagreement is never called probable."""
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
      CREATE TABLE roll_types(id INTEGER PRIMARY KEY, code TEXT);
      CREATE TABLE volumes(id INTEGER PRIMARY KEY, volume_code TEXT,
                           roll_type_id INT);
      CREATE TABLE entries(id INTEGER PRIMARY KEY, slug TEXT, volume_id INT,
        entry_date TEXT, entry_text TEXT, text_hash TEXT, source_file TEXT);
      CREATE TABLE persons(id INTEGER PRIMARY KEY, canonical_name TEXT,
                           display_name TEXT);
      CREATE TABLE entry_persons(id INTEGER PRIMARY KEY, entry_id INT,
                                 person_id INT);
      INSERT INTO roll_types VALUES (1,'patent'),(2,'close');
      INSERT INTO volumes VALUES (1,'patent/a',1),(2,'patent/b',1),(3,'close/a',2);
      INSERT INTO persons VALUES (9, 'Roger Wyntour', NULL);
      INSERT INTO entry_persons(entry_id, person_id) VALUES (1,9),(3,9);
    """)
    rows = [(1, "confirm", 2, "1310-01-10",
             "Inspeximus and confirmation of letters patent dated 3 May, "
             "28 Edward I, being a grant to Roger Wyntour of the manor of Penbeher."),
            (2, "by-words", 1, "1300-05-03",
             "Grant to the abbot of Wrangelthorp of the manor of Penbeher."),
            (3, "by-people", 1, "1300-05-03",
             "Grant to Roger Wynter of the keeping of the park of Clarendon.")]
    common = "Order to deliver to Roger the manor and grant of the lands."
    rows += [(10 + i, f"c{i}", 3, "1350-01-01", common) for i in range(401)]
    rows += [(500 + i, f"p{i}", 3, "1350-01-01",
              "Order touching the manor of Penbeher.") for i in range(58)]
    conn.executemany("INSERT INTO entries VALUES (?,?,?,?,?,?,'f1')",
                     [(i, s, v, d, t, text_hash(t)) for i, s, v, d, t in rows])
    conn.commit()
    E.link_citations(conn, quiet=True)
    row = conn.execute("SELECT entry_id, other_id, confidence FROM entry_links"
                       ).fetchone()
    assert row == (1, 3, "possible")


def test_a_fragment_the_corpus_classes_as_damaged_is_never_the_act_cited():
    """"Eastwood. 28 27 26." is the dating line of a charter, split off by the
    parser and classed `damaged` by etl.textclass. It shares the place with
    the citation, and must not be chosen over the charter itself."""
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
      CREATE TABLE roll_types(id INTEGER PRIMARY KEY, code TEXT);
      CREATE TABLE volumes(id INTEGER PRIMARY KEY, volume_code TEXT,
                           roll_type_id INT);
      CREATE TABLE entries(id INTEGER PRIMARY KEY, slug TEXT, volume_id INT,
        entry_date TEXT, entry_text TEXT, text_hash TEXT, source_file TEXT);
      CREATE TABLE entry_text_class(entry_id INTEGER PRIMARY KEY,
        text_class TEXT, markers TEXT, built_by TEXT);
      INSERT INTO roll_types VALUES (1,'charter');
      INSERT INTO volumes VALUES (1,'charter/a',1),(2,'charter/b',1);
      INSERT INTO entry_text_class VALUES (2,'damaged','too-short','etl.textclass');
    """)
    rows = [(1, "cite", 2, "1318-02-07", "Inspeximus and confirmation of a "
             "charter dated at Eastwood, 1 August, 9 Edward I, in favour of "
             "Denise de Monte Caniso."),
            (2, "fragment", 1, "1281-08-01", "Eastwood. 28 27 26.")]
    conn.executemany("INSERT INTO entries VALUES (?,?,?,?,?,?,'f1')",
                     [(i, s, v, d, t, text_hash(t)) for i, s, v, d, t in rows])
    conn.commit()
    assert E.link_citations(conn, quiet=True)["links"] == 0


def test_without_the_people_layer_the_same_pair_stays_unlinked():
    """The fixture is honest: words alone cannot join it."""
    conn = _db_cousin(with_people=False)
    assert E.link_citations(conn, quiet=True)["links"] == 0


def test_rebuilding_citations_is_idempotent():
    conn, _ = _db()
    a = E.link_citations(conn, quiet=True)["links"]
    b = E.link_citations(conn, quiet=True)["links"]
    assert a == b == conn.execute(
        "SELECT COUNT(*) FROM entry_links").fetchone()[0]


# --- one act done twice, or one act read twice? -----------------------------

def _pair(va, vb, ra, rb, da, db, fa="f1", fb="f1", attested=0):
    return {"va": va, "vb": vb, "ra": ra, "rb": rb, "da": da, "db": db,
            "fa": fa, "fb": fb, "editor_attested": attested}


def test_two_scans_of_one_book_are_never_a_repetition():
    scope, conf, why = E.judge(_pair(1, 2, 1, 1, "1300-05-03", "1300-05-03"),
                               same_book={(1, 2), (2, 1)}, refetched=set())
    assert scope is None and conf is None and "one printed book" in why


def test_one_page_fetched_twice_is_never_a_repetition():
    scope, _c, why = E.judge(
        _pair(1, 1, 1, 1, "1300-05-03", "1300-05-04", fa="f1", fb="f2"),
        same_book=set(), refetched={(1, "f1", "f2"), (1, "f2", "f1")})
    assert scope is None and "fetched twice" in why


def test_the_same_day_and_month_in_another_year_is_a_misread_year():
    scope, _c, why = E.judge(_pair(1, 1, 1, 1, "1265-02-20", "1266-02-20"),
                             same_book=set(), refetched=set())
    assert scope is None and "misreading" in why


def test_same_date_is_only_a_repetition_when_the_edition_says_so():
    silent = E.judge(_pair(1, 1, 1, 1, "1300-05-03", "1300-05-03"),
                     same_book=set(), refetched=set())
    assert silent[0] is None and "edition does not mark" in silent[2]
    marked = E.judge(_pair(1, 1, 1, 1, "1300-05-03", "1300-05-03", attested=1),
                     same_book=set(), refetched=set())
    assert marked[0] == "same_roll" and marked[1] == "probable"
    assert "vacated because otherwise" in marked[2]


def test_where_the_repetition_sits_is_what_it_means():
    one_roll = E.judge(_pair(1, 1, 1, 1, "1300-05-03", "1301-06-01"),
                       same_book=set(), refetched=set())
    two_vols = E.judge(_pair(1, 2, 1, 1, "1300-05-03", "1301-06-01"),
                       same_book=set(), refetched=set())
    two_rolls = E.judge(_pair(1, 3, 1, 2, "1300-05-03", "1301-06-01"),
                        same_book=set(), refetched=set())
    assert one_roll[0] == "same_roll" and one_roll[1] == "probable"
    assert two_vols[0] == "same_series" and two_vols[1] == "possible"
    assert two_rolls[0] == "across_series"
    for scope, _conf, note in (one_roll, two_vols, two_rolls):
        assert scope in E.SCOPES and note                  # always explainable


def test_an_undated_side_is_not_claimed_either_way():
    scope, _c, why = E.judge(_pair(1, 2, 1, 1, None, "1301-06-01"),
                             same_book=set(), refetched=set())
    assert scope is None and "undated" in why


def test_only_the_two_machine_words_are_ever_written():
    """"confirmed" is a human's word (etl.kinship)."""
    for row in (_pair(1, 1, 1, 1, "1300-05-03", "1301-06-01"),
                _pair(1, 2, 1, 1, "1300-05-03", "1301-06-01"),
                _pair(1, 1, 1, 1, "1300-05-03", "1300-05-03", attested=1)):
        conf = E.judge(row, same_book=set(), refetched=set())[1]
        assert conf in E.MACHINE_TIERS


# --- the sweep --------------------------------------------------------------

def _swept():
    conn, ids = _db()
    conn.execute("CREATE TABLE IF NOT EXISTS entries_dummy(x)")
    D.ensure_schema(conn)
    return conn, ids


def test_sweep_finds_a_link_at_either_end_of_which_the_entry_has_gone():
    """A reparse replaces the entries and leaves the links pointing at the
    dead. SQLite does not enforce the references, so nothing complains."""
    conn, ids = _swept()
    conn.execute("INSERT INTO entry_links(entry_id, other_id, kind, evidence)"
                 " VALUES (?,?,'duplicate','penbeher')", (ids["grant"], 999))
    conn.execute("INSERT INTO entry_links(entry_id, other_id, kind, evidence)"
                 " VALUES (?,?,'duplicate','penbeher')",
                 tuple(sorted((ids["grant"], ids["inq"]))))
    conn.execute("DELETE FROM entries WHERE id = ?", (ids["grant"],))
    conn.commit()
    found = E.sweep(conn)
    assert found["dangling_entry_id"]["count"] == 2
    assert found["dangling_other_id"]["count"] == 1
    E.sweep(conn, fix=True)
    assert conn.execute("SELECT COUNT(*) FROM entry_links").fetchone()[0] == 0


def test_sweep_finds_a_link_whose_evidence_the_entries_no_longer_contain():
    """The check a foreign key cannot make: both ids are alive and the reason
    is gone."""
    conn, ids = _swept()
    conn.execute("INSERT INTO entry_links(entry_id, other_id, kind, evidence)"
                 " VALUES (?,?,'duplicate','penbeher')",
                 tuple(sorted((ids["grant"], ids["confirm"]))))
    conn.execute("INSERT INTO entry_links(entry_id, other_id, kind, evidence)"
                 " VALUES (?,?,'rewrite','wolvesnewton')",
                 tuple(sorted((ids["grant"], ids["confirm"]))))
    conn.commit()
    found = E.sweep(conn)
    assert found["evidence_not_in_text"]["count"] == 1
    E.sweep(conn, fix=True)
    assert conn.execute(
        "SELECT evidence FROM entry_links").fetchall() == [("penbeher",)]


def test_the_table_itself_refuses_a_kind_outside_the_vocabulary():
    """"related" is what a link says when it has nothing to say. Every kind
    this layer writes names an act the calendars name."""
    conn, ids = _swept()
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO entry_links(entry_id, other_id, kind)"
                     " VALUES (?,?,'related')",
                     tuple(sorted((ids["grant"], ids["confirm"]))))


def test_sweep_wants_every_link_to_explain_itself():
    conn, ids = _swept()
    conn.execute("INSERT INTO entry_links(entry_id, other_id, kind)"
                 " VALUES (?,?,'duplicate')",
                 tuple(sorted((ids["grant"], ids["confirm"]))))
    conn.commit()
    assert E.sweep(conn)["unexplained"]["count"] == 1


def test_sweep_is_quiet_on_a_clean_layer():
    conn, _ids = _db()
    E.link_citations(conn, quiet=True)
    found = E.sweep(conn)
    assert all(r["count"] == 0 for r in found.values()), found


# --- the schema the two passes share ----------------------------------------

def test_an_old_entry_links_table_is_widened_not_dropped():
    """The similarity pass is expensive; a schema change is no reason to make
    someone run it again."""
    conn, ids = _db()
    conn.executescript("""
      CREATE TABLE entry_links (
        id INTEGER PRIMARY KEY, entry_id INTEGER NOT NULL,
        other_id INTEGER NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('duplicate','rewrite','reissue')),
        similarity REAL, shared_rare INTEGER, evidence TEXT,
        editor_attested INTEGER DEFAULT 0, method TEXT,
        CHECK (entry_id < other_id), UNIQUE(entry_id, other_id));
    """)
    conn.execute("INSERT INTO entry_links(entry_id, other_id, kind, evidence,"
                 " similarity) VALUES (?,?,'duplicate','penbeher',0.99)",
                 tuple(sorted((ids["grant"], ids["confirm"]))))
    conn.commit()
    D.ensure_schema(conn)
    row = conn.execute("SELECT evidence, similarity, built_by,"
                       " scope FROM entry_links").fetchone()
    assert row[0] == "penbeher" and row[1] == 0.99
    assert row[2] == "similarity" and row[3] is None
    # and the widened table now accepts the citation kinds
    conn.execute("INSERT INTO entry_links(entry_id, other_id, kind)"
                 " VALUES (1, 3, 'confirmation')")


def test_each_pass_clears_only_its_own_rows():
    conn, ids = _db()
    E.link_citations(conn, quiet=True)
    before = conn.execute("SELECT COUNT(*) FROM entry_links"
                          " WHERE built_by = ?", (E.BUILT_BY_CITATION,)).fetchone()[0]
    assert before == 1
    D.link_duplicates(conn, quiet=True)
    assert conn.execute("SELECT COUNT(*) FROM entry_links WHERE built_by = ?",
                        (E.BUILT_BY_CITATION,)).fetchone()[0] == before


@pytest.mark.parametrize("kind", E.CITATION_KINDS)
def test_every_citation_kind_has_words_for_both_directions(kind):
    forward, back = E.RELATION_WORDS[kind]
    assert forward and back and forward != back
