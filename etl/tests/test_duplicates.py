"""Repeated/rewritten entry linkage: the rare-token distinctiveness gate,
kind classification by similarity × date distance, editor markers, orphans."""
import sqlite3

from etl import duplicates as D
from etl.textnorm import text_hash

BOILER = ("Mandate in pursuance to the treasurer and barons of the Exchequer "
          "touching the keeping of the peace and the doing of all other things "
          "aforesaid in the counties on this side Trent.")

PROT = ("Protection with clause volumus, for one year, for {name}, staying in "
        "England on the king's service, with his men, lands, goods and all "
        "possessions in the counties of Kent and Sussex until the feast of "
        "St. Michael next following.")

GRANT_A = ("Grant to William de Kaynesham of the manor of Penbeher with the "
           "advowson of the church of Wrangelthorp and all liberties belonging "
           "to the said manor, to hold for life of the king's gift.")
GRANT_B = ("Grant to William de Kaynesham of the manor of Penbeher with the "
           "advowson of the church of Wrangelthorp and all liberties belonging "
           "to the said manor, to hold for life by gift of the king. "
           "Vacated because otherwise below.")

REISSUE = ("Protection with clause volumus for one year for Roger de Mortemer "
           "of Wyggemor staying in Wales on the king's service with the men of "
           "his household and all his lands goods and possessions.")

ORPHAN = ("Commitment to Simon de Osgodeby of the wardenship of the hospital "
          "of Sanquintin by Neubolt during pleasure, so that he answer at the "
          "Exchequer for the issues. Vacated because otherwise below.")

EXTERNAL = ("Commitment to Adam de Fyncheden of the bailiwick of the hundred "
            "of Grimeshowe during pleasure rendering the ancient farm therein. "
            "Vacated because otherwise on the fine roll.")


def _db():
    conn = sqlite3.connect(":memory:")
    conn.execute("""CREATE TABLE entries(id INTEGER PRIMARY KEY, slug TEXT,
        volume_id INT, entry_date TEXT, entry_text TEXT, text_hash TEXT)""")
    rows, nid = [], 0

    def add(text, vol, date):
        nonlocal nid
        nid += 1
        rows.append((nid, f"e{nid}", vol, date, text, text_hash(text)))
        return nid

    # 12 identical boilerplate mandates (distinct acts!) -> tokens become common
    for i in range(12):
        add(BOILER, 100 + i, f"13{10+i:02d}-01-01")
    # 12 formulaic protections, different beneficiaries -> boilerplate common
    names = ["John de Neuton", "Richard de Overa", "Henry de Sutton",
             "Walter de Frome", "Robert de Askeby", "Hugh de Lacy",
             "Peter de Malton", "Adam de Wroxton", "Gilbert de Stok",
             "Thomas de Hoo", "Nicholas de Ry", "Edmund de Poles"]
    for i, n in enumerate(names):
        add(PROT.format(name=n), 200, f"1320-0{1 + i % 9}-02")
    a = add(GRANT_A, 1, "1300-05-01")            # the enrolled-twice pair
    b = add(GRANT_B, 1, "1300-05-03")
    c = add(REISSUE, 2, "1301-06-01")            # the same instrument, a year apart
    d = add(REISSUE, 3, "1302-06-01")
    o = add(ORPHAN, 4, "1305-02-01")             # editor says twin exists; none here
    x = add(EXTERNAL, 5, "1306-03-01")           # marker points outside the corpus
    conn.executemany("INSERT INTO entries VALUES (?,?,?,?,?,?)", rows)
    conn.commit()
    return conn, dict(a=a, b=b, c=c, d=d, o=o, x=x)


def test_boilerplate_and_formulaic_entries_never_link():
    conn, ids = _db()
    D.link_duplicates(conn, quiet=True)
    # none of the 12 identical mandates nor the 12 protections link to each other
    bad = conn.execute(
        "SELECT COUNT(*) FROM entry_links WHERE entry_id < ? AND other_id < ?",
        (ids["a"], ids["a"])).fetchone()[0]
    assert bad == 0


def test_enrolled_twice_pair_links_and_is_editor_attested():
    conn, ids = _db()
    D.link_duplicates(conn, quiet=True)
    row = conn.execute(
        "SELECT kind, similarity, editor_attested, evidence FROM entry_links "
        "WHERE entry_id=? AND other_id=?", (ids["a"], ids["b"])).fetchone()
    assert row, "the Kaynesham/Penbeher pair must link"
    kind, sim, attested, ev = row
    assert kind in ("duplicate", "rewrite")
    assert sim >= D.SIM_REWRITE
    assert attested == 1                       # 'Vacated because otherwise below'
    assert "penbeher" in ev or "kaynesham" in ev   # explainable evidence


def test_identical_text_a_year_apart_is_a_reissue():
    conn, ids = _db()
    D.link_duplicates(conn, quiet=True)
    row = conn.execute(
        "SELECT kind, similarity, method FROM entry_links "
        "WHERE entry_id=? AND other_id=?", (ids["c"], ids["d"])).fetchone()
    assert row and row[0] == "reissue" and row[1] == 1.0 and row[2] == "text_hash"


def test_orphan_marker_reported_external_marker_not(tmp_path):
    conn, ids = _db()
    orphans = str(tmp_path / "orphans.csv")
    stats = D.link_duplicates(conn, quiet=True, orphans_path=orphans)
    body = open(orphans, encoding="utf-8").read()
    assert f"{ids['o']}" in body               # nearby-marked, twin missing -> reported
    assert f"{ids['x']}" not in body           # fine-roll marker -> expected miss
    assert stats["marker_orphans"] == 1


def test_idempotent_rebuild():
    conn, _ = _db()
    s1 = D.link_duplicates(conn, quiet=True)
    s2 = D.link_duplicates(conn, quiet=True)
    assert s1["links"] == s2["links"]
    n = conn.execute("SELECT COUNT(*) FROM entry_links").fetchone()[0]
    assert n == s2["links"]


def test_marker_target_taxonomy():
    assert D.marker_target("below") == "nearby"
    assert D.marker_target("above") == "nearby"
    assert D.marker_target("") == "nearby"
    assert D.marker_target("on the close roll") == "cross_roll"
    assert D.marker_target("on the fine roll") == "external"
    assert D.marker_target("on the schedule attached") == "external"
    assert D.marker_target("on the dorse") == "external"


def test_classify_thresholds():
    close = (100000, 100010, False)   # 10 days apart
    far = (100000, 100500, False)     # ~500 days apart
    assert D._classify(0.98, *close[:2], False) == "duplicate"
    assert D._classify(0.90, *close[:2], False) == "rewrite"
    assert D._classify(0.95, *far[:2], False) == "reissue"
    assert D._classify(0.88, *far[:2], False) is None      # never guess
    # dateless pairs: trusted only on the same roll
    assert D._classify(0.98, None, None, True) == "duplicate"
    assert D._classify(0.98, None, None, False) == "reissue"


# --- the editors' marker, when the note is its own entry ------------------

def test_a_note_only_entry_marks_the_act_it_follows():
    """The marginal note is segmented as an entry of its own by the OCR pass.
    A note alone has no words to match, so the editors' statement reached
    nothing; on the page it follows the act it cancels."""
    norm = {1: "order to cause a coroner for salop to be elected in place of john de warenne",
            2: "vacated because otherwise below",
            3: "order to cause a coroner to be elected in place of john le warenne of ightefeld"}
    vol = {1: 7, 2: 7, 3: 7}
    marked = D.editor_markers(norm, vol)
    assert marked == {1: "nearby"}, "the note belongs to the entry before it"


def test_a_marker_inside_a_real_act_stays_where_it_is():
    norm = {1: "grant to william de kaynesham of the manor of penbeher with the "
               "advowson of the church of wrangelthorp to hold for life of the "
               "king's gift vacated because otherwise below",
            2: "an unrelated protection for one year"}
    marked = D.editor_markers(norm, {1: 3, 2: 3})
    assert marked == {1: "nearby"}


def test_a_note_at_the_top_of_a_volume_marks_nothing():
    """Nothing before it on this roll: the note is dropped rather than
    attached to the last entry of another volume."""
    assert D.editor_markers({5: "vacated because otherwise below"}, {5: 2}) == {}
