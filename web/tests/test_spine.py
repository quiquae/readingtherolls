"""The person page reads the served corpus's own tables into a profile:
structured facts (each named entity a link, with a search fallback), the
reconstructed lives, and a filterable, sortable, reachable entry list.
"""
import json
import sqlite3
import sys; sys.path.insert(0, ".")

from web import spine


def _db():
    c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row
    c.executescript("""
      CREATE TABLE persons (id INTEGER PRIMARY KEY, slug TEXT, canonical_name TEXT,
        forename TEXT, surname TEXT, date_min TEXT, date_max TEXT, n_entries INT,
        n_acts INT, odnb_url TEXT, wikidata_url TEXT, titles TEXT,
        status TEXT, is_religious INT, name_inferred INT, entry_count INT, surname_key TEXT);
      CREATE TABLE person_same_as (person_id INT, external_uri TEXT, relation TEXT, confidence REAL);
      CREATE TABLE wikidata_labels (qid TEXT, label TEXT, description TEXT, birth_year INT, death_year INT);
      CREATE TABLE person_variants (person_id INT, variant_name TEXT, frequency INT, source TEXT);
      CREATE TABLE person_relationships (person_id INT, role TEXT, related_name TEXT,
        related_person_id INT, entry_id INT, event_type TEXT, inferred INT, uncertain INT);
      CREATE TABLE person_lives (person_id INT, seq INT, date_from TEXT, date_to TEXT,
        y0 INT, y1 INT, n_entries INT, death_date TEXT, death_slug TEXT, widow TEXT, band TEXT);
      CREATE TABLE person_fact (person_id INT, predicate TEXT, role TEXT,
        object_kind TEXT, object_text TEXT, entry_id INT, year INT, basis TEXT);
      CREATE TABLE entry_appellation (entry_id INT, person_id INT, appellation TEXT, kind TEXT, basis TEXT);
      CREATE TABLE entry_persons (entry_id INT, person_id INT, confidence REAL, method TEXT);
      CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT, year INT, entry_text TEXT, location_id INT, entry_date TEXT, primary_type TEXT);
      CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT, canonical_name TEXT, county TEXT);
      CREATE TABLE person_succession (person_id INT, entry_id INT, year INT,
        son_name TEXT, father_name TEXT, act TEXT, same_name INT);
    """)
    c.execute("INSERT INTO persons (id,slug,canonical_name,forename,surname,date_min,date_max,"
              "n_entries,n_acts,odnb_url,wikidata_url,titles,status,is_religious,name_inferred,"
              "entry_count,surname_key) VALUES (1,'hugh','Hugh le Despenser','Hugh','le Despenser',"
              "'1290-01-01','1349-06-01',999,40,'https://www.oxforddnb.com/view/10.1093/ref:odnb/7553','https://www.wikidata.org/wiki/Q2685455',"
              "'Earl of Winchester','candidate',0,0,5,'despenser')")
    c.execute("INSERT INTO persons (id,slug,canonical_name,surname,date_min,date_max,entry_count)"
              " VALUES (2,'eleanor','Eleanor le Despenser','le Despenser','1300','1340',3)")
    c.execute("INSERT INTO person_same_as VALUES (1,'http://www.wikidata.org/entity/Q123','probableSameAs',0.6)")
    c.execute("INSERT INTO wikidata_labels VALUES ('Q123','Hugh, 1st Earl of Winchester','English baron',1261,1326)")
    # family: a resolved wife (id 2), an unresolved child (no id -> search fallback),
    # and a spelling-variant duplicate of the wife that must fold away
    c.executemany("INSERT INTO person_relationships (person_id,role,related_name,related_person_id,entry_id,uncertain) VALUES (?,?,?,?,?,?)", [
        (1, "husband", "Eleanor le Despenser", 2, 10, 1),  # attested in entry 10, uncertain reading
        (1, "husband", "Eleanor le Dispenser", None, None, 0),  # OCR variant -> folds to the above
        (1, "parent", "Edward le Despenser", None, None, 0),    # unresolved -> /people?q=
        (1, "cousin", "Roger de Test", None, None, 0),         # extended kin -> the 'kin' rung
        (1, "beneficiary", "Adam the Clerk", None, None, 0),   # not kinship -> 'other ties'
    ])
    c.executemany("INSERT INTO person_variants (person_id,variant_name,frequency) VALUES (1,?,?)",
                  [("Hugh le Despensier", 97), ("Hugh le Dispenser", 37), ("Hugh le Despenser", 200)])
    c.execute("INSERT INTO locations VALUES (100,'westminster','Westminster','Middlesex')")
    c.execute("INSERT INTO person_succession (person_id,entry_id,year,son_name,father_name,act,same_name)"
              " VALUES (1,13,1330,'Hugh','Hugh the elder','homage',1)")
    band = json.dumps({"widow": "Eleanor le Despenser", "heir_who": "Edward",
                       "offices": [{"name": "Earl of Winchester", "office_slug": "earl-of-winchester", "n": 3}]})
    band2 = json.dumps({"offices": [{"name": "Knight", "office_slug": "knight", "n": 1}]})
    c.executemany("INSERT INTO person_lives (person_id,seq,y0,y1,n_entries,death_date,band) VALUES (?,?,?,?,?,?,?)", [
        (1, 0, 1290, 1326, 40, "1326-11-24", band),
        (1, 1, 1326, 1349, 9,  "1349-06-01", band2),
    ])
    c.executemany("INSERT INTO person_fact (person_id,predicate) VALUES (?,?)",
                  [(1, "lands-in-ward"), (1, "lands-in-ward"), (1, "attorney-for")])
    # five dated entries + one undated; appellations on two of them
    rows = [(10, "e10", 1295, "Grant to Hugh, the younger.", 100, "1295-05-01"),
            (11, "e11", 1300, "Hugh the elder, a longer entry than the others here.", 100, "1300-03-02"),
            (12, "e12", 1310, "Pardon to Hugh.", None, "1310-06-06"),
            (13, "e13", 1330, "Grant to Hugh, knight.", None, "1330-01-01"),
            (14, "e14", None, "Undated writ naming Hugh.", None, None)]
    c.executemany("INSERT INTO entries (id,slug,year,entry_text,location_id,entry_date) VALUES (?,?,?,?,?,?)", rows)
    c.executemany("INSERT INTO entry_persons (entry_id,person_id) VALUES (?,1)", [(r[0],) for r in rows])
    c.executemany("INSERT INTO entry_persons (entry_id,person_id) VALUES (?,2)", [(10,), (11,)])  # Eleanor co-occurs
    c.executemany("INSERT INTO entry_appellation (entry_id,person_id,appellation,kind) VALUES (?,1,?,?)", [
        (10, "the younger", "generation"), (11, "the elder", "generation")])
    return c


def test_identity_counts_only_reachable_entries_and_frames_the_doubt():
    pr = spine.profile(_db(), 1)
    idn = pr["identity"]
    assert idn["name"] == "Hugh le Despenser"
    # his entries' own years (1295 to 1330), not the stored envelope 1290 to
    # 1349 (SEO audit item 16)
    assert (idn["y0"], idn["y1"]) == (1295, 1330)
    assert idn["n_entries"] == 5           # entry_persons rows, NOT persons.n_entries (999)
    assert idn["doubt"]["men"] == 2        # two reconstructed lives
    # a RECORD link reaches the page; a search for the name does not
    # (web.spine.authority_record). The fixture held placeholders, which
    # asserted only that the column was copied through.
    assert "ref:odnb/7553" in idn["odnb"]
    assert idn["wikidata"].endswith("/wiki/Q2685455")


def test_every_relative_is_a_link_resolved_or_a_search_fallback():
    pr = spine.profile(_db(), 1)
    married = next(g for g in pr["family"] if g["key"] == "spouses")["people"]
    # the OCR spelling variant folded into one entry
    assert len(married) == 1 and married[0]["name"] == "Eleanor le Despenser"
    assert married[0]["resolved"] and married[0]["href"] == "/person/eleanor"
    child = next(g for g in pr["family"] if g["key"] == "children")["people"][0]
    assert not child["resolved"] and child["href"].startswith("/people?q=")


def test_the_authority_block_names_the_wikidata_candidates():
    a = spine.profile(_db(), 1)["authority"]
    c0 = a["candidates"][0]
    assert c0["qid"] == "Q123" and c0["label"] == "Hugh, 1st Earl of Winchester"
    assert c0["years"] == "1261 to 1326" and "baron" in c0["description"]


def test_the_identity_carries_the_status_badges():
    idn = spine.profile(_db(), 1)["identity"]
    assert idn["religious"] is False and idn["name_inferred"] is False
    assert idn["single"] is False     # five entries, not one


def test_no_stated_relationship_is_dropped_extended_kin_and_ties():
    fam = {g["key"]: g for g in spine.profile(_db(), 1)["family"]}
    assert "Roger de Test" in [p["name"] for p in fam["kin"]["people"]]     # cousin -> kin
    assert "Adam the Clerk" in [p["name"] for p in fam["ties"]["people"]]   # beneficiary -> ties


def test_the_seo_description_varies_by_person_not_one_template():
    c = _db()
    m = spine.person_context(c, 1, "hugh")["meta_description"]
    assert "Hugh le Despenser" in m and "1295" in m and "entries" in m
    assert "Earl of Winchester" in m       # its chief office varies the sentence


def test_offices_collapse_by_identity_and_link_their_page():
    pr = spine.profile(_db(), 1)
    earl = next(o for o in pr["offices"] if o["slug"] == "earl-of-winchester")
    assert earl["n"] == 3 and earl["name"] == "Earl of Winchester"


def test_holdings_come_from_the_parsed_fact_layer():
    pr = spine.profile(_db(), 1)
    ward = next(h for h in pr["holdings"] if h["predicate"] == "lands-in-ward")
    assert ward["n"] == 2


def test_lives_carry_their_span_offices_and_dominant_appellation():
    pr = spine.profile(_db(), 1)
    first = pr["lives"][0]
    assert (first["y0"], first["y1"]) == (1290, 1326)
    assert first["appel"] in ("the younger", "the elder")   # from entry_appellation by year
    assert first["offices"][0]["slug"] == "earl-of-winchester"


def test_entries_filter_by_year_and_appellation_and_sort():
    c = _db()
    allp = spine.person_entries(c, 1)
    assert allp["total"] == 5                       # includes the undated one
    ranged = spine.person_entries(c, 1, year_from=1305, year_to=1320)
    assert ranged["total"] == 1 and ranged["entries"][0]["year"] == 1310
    called = spine.person_entries(c, 1, app="the elder")
    assert called["total"] == 1 and called["entries"][0]["slug"] == "e11"
    longest = spine.person_entries(c, 1, sort="length")
    assert longest["entries"][0]["slug"] == "e11"   # the longest entry_text
    # a page of entries carries its appellations for the badges
    assert "the younger" in dict((e["slug"], e["apps"]) for e in allp["entries"])["e10"]


def test_family_is_enriched_with_years_and_the_uncertain_mark():
    wife = next(g for g in spine.profile(_db(), 1)["family"]
                if g["key"] == "spouses")["people"][0]
    assert wife["name"] == "Eleanor le Despenser" and wife["resolved"]
    assert wife["y0"] == 1295 and wife["uncertain"] is True   # attested in entry 10


def test_the_carried_over_sections_populate_and_link():
    pr = spine.profile(_db(), 1)
    # name variants: the spellings, canonical elided
    assert any(v["name"] == "Hugh le Despensier" for v in pr["variants"])
    assert not any(v["name"] == "Hugh le Despenser" for v in pr["variants"])
    # places: where the entries sit, counted, linked
    assert pr["places"][0]["name"] == "Westminster" and pr["places"][0]["n"] == 2
    # associates: the co-occurring person, resolved to their slug
    assert pr["associates"][0]["slug"] == "eleanor" and pr["associates"][0]["n"] == 2
    # successions: the dated handover, citing its entry
    assert pr["successions"][0]["year"] == 1330 and pr["successions"][0]["slug"] == "e13"


def test_the_year_histogram_counts_dated_entries_per_year_in_order():
    hist = spine.year_histogram(_db(), 1)
    assert [h["y"] for h in hist] == [1295, 1300, 1310, 1330]   # dated years, sorted
    assert all(h["n"] == 1 for h in hist)                       # one entry each here
    assert 1330 in [h["y"] for h in hist] and None not in [h["y"] for h in hist]
