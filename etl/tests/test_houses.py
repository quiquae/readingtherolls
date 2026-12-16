"""The house extractor, one string at a time.

Every case below is a real sentence out of the corpus (or a minimal reduction
of one), so a rule that breaks here broke on the rolls first.
"""
import csv
import os
import sqlite3
import tempfile

from collections import Counter

from etl.houses import (ORDER_WORDS, build_rows, ensure_schema, full_name,
                        house_key, house_mentions, house_slug, index_houses,
                        order_for, order_near, write_tables, House,
                        is_bare_dedication)
from etl.io import upsert_decision_csv


def names(text):
    return [full_name(m) for m in house_mentions(text)]


# ---------------------------------------------------------------------------
# What counts as a house name
# ---------------------------------------------------------------------------
def test_office_and_institution_name_the_same_house():
    assert names("Grant to the abbot of Reading of a fair.") == ["Reading"]
    assert names("the abbey of Reading was void") == ["Reading"]


def test_corporate_formula_does_not_break_the_name():
    assert names("Licence for the prior and convent of Christ Church,"
                 " Canterbury, to acquire land.") == ["Christ Church, Canterbury"]
    assert names("to the prioress and nuns of Ankerwyke of pasture") == \
        ["Ankerwyke"]


def test_the_clause_after_the_name_is_not_part_of_it():
    # the IGNORECASE trap: with a case-folded pattern this reads
    # "Reading of a fair", because [A-Z] quietly matches "of" and "a".
    assert names("Grant to the abbot and convent of Reading of a fair.") == \
        ["Reading"]
    assert names("the abbot of Seleburn by service of a knight") == ["Seleburn"]
    assert names("the abbot of Dunstaple. Mandate to the sheriff.") == \
        ["Dunstaple"]


def test_a_forename_after_the_name_is_the_next_person():
    assert names("Margaret abbess of Shaftebury, William Grendewell,"
                 " Geoffrey de Weston") == ["Shaftebury"]
    assert names("on complaint by the abbot of Barlynges and Simon de"
                 " Baumburgh, his fellow canon") == ["Barlynges"]


def test_a_forename_after_a_saint_marker_is_the_dedication():
    assert names("the hospital of St. John the Baptist, Ely") == \
        ["St. John the Baptist, Ely"]
    assert names("the abbot of St. Peter, Gloucester") == \
        ["St. Peter, Gloucester"]


def test_the_scanner_split_possessive_still_reaches_the_place():
    assert names("The abbot of St. Mary s, York, acknowledges") == \
        ["St. Mary, York"]
    assert names("abbot and convent of St. Mary's, York, to convert") == \
        ["St. Mary's, York"]


def test_a_locative_bridge_does_not_hide_the_place():
    assert names("the abbot of St. Mary s without the walls, Dublin."
                 " Mandate to deprive") == ["St. Mary, Dublin"]


def test_the_editors_bracketed_completion_is_kept():
    assert names("Acquittance to the prior of Eling[ham], for one mark") == \
        ["Elingham"]


def test_of_belongs_to_a_dedication_not_to_a_place_name():
    assert names("the bailiffs of the abbot of Hyde of Aulton") == ["Hyde"]
    assert names("prior of the Hospital of St. John of Jerusalem in England") \
        == ["St. John of Jerusalem in England"]


def test_a_plural_head_opens_a_list_not_a_place_qualifier():
    assert names("priors of Holy Trinity York, Tickford, Durham") == \
        ["Holy Trinity York"]


def test_a_dedication_beginning_with_all_survives():
    # "All" is a stop word before a place and a dedication before Saints;
    # stripping it left a house called Saints.
    assert names("the prior of All Saints without the walls of Dublin") == \
        ["All Saints"]
    assert names("the prior of All Saints without the walls, Dublin") == \
        ["All Saints, Dublin"]


def test_a_two_column_heading_that_ran_into_the_entry_is_not_a_name():
    assert names("The prior of Hereford Hereford. Roger Chaundos") == \
        ["Hereford"]


def test_a_list_of_houses_after_one_head_word_stays_a_list():
    assert names("the issues of the abbeys of Oseneye and Seleby, now void") \
        == ["Oseneye"]
    assert names("the prior of Horkeleye, Pritwell, Horton, Neuton Longevile") \
        == ["Horkeleye"]
    # and a real place qualifier still survives: ordinary prose follows it
    assert names("the prior of Christ Church, Canterbury, of lands there") == \
        ["Christ Church, Canterbury"]


def test_two_houses_in_one_sentence_stay_two():
    assert names("the abbot of Battle and the prior of Christ Church,"
                 " Canterbury") == ["Battle", "Christ Church, Canterbury"]


def test_friars_are_named_by_their_order():
    got = house_mentions("Grant to the Friars Preachers of Oxford of a plot.")
    assert [m["name"] for m in got] == ["Oxford"]
    assert got[0]["kind"] == "friary"
    assert got[0]["order"] == "Dominican"


# ---------------------------------------------------------------------------
# Identity
# ---------------------------------------------------------------------------
def test_one_house_however_the_scanner_set_the_apostrophe():
    assert house_key("St. Mary's, York") == house_key("St. Mary, York")
    assert house_key("St Mary s, York") == house_key("St. Mary's, York")


def test_a_bare_dedication_names_no_particular_house():
    assert is_bare_dedication("St. Mary")
    assert is_bare_dedication("Holy Trinity")
    assert not is_bare_dedication("St. Mary, York")
    assert not is_bare_dedication("Reading")


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------
def test_the_order_is_taken_from_the_same_clause_only():
    text = ("the prior of Lewes, of the Cluniac order, and the abbot of"
            " Waverley of the Cistercian order.")
    got = {m["name"]: m["order"] for m in house_mentions(text)}
    assert got == {"Lewes": "Cluniac", "Waverley": "Cistercian"}


def test_an_order_before_the_house_is_read_too():
    got = {m["name"]: m["order"] for m in
           house_mentions("the Cistercian abbey of Meaux and the abbot of Selby")}
    assert got == {"Meaux": "Cistercian", "Selby": None}


def test_no_order_word_means_no_order():
    assert house_mentions("Grant to the abbot of Reading.")[0]["order"] is None


def test_an_abbey_is_never_dominican():
    # "the Friars Minors of Worcester" in the next clause is what made the
    # Benedictine cathedral priory of Worcester come out Franciscan.
    order, why = order_for("priory", Counter({"Franciscan": 4, "Dominican": 2}))
    assert order == ""
    assert "never ran this kind of house" in why
    assert order_for("friary", Counter({"Franciscan": 4}))[0] == "Franciscan"


def test_a_scattered_plurality_is_not_an_order():
    order, why = order_for("abbey", Counter({"Benedictine": 1}))
    assert order == "" and "too few" in why
    order, why = order_for("abbey", Counter({"Cistercian": 4, "Benedictine": 4}))
    assert order == "" and "disagree" in why
    assert order_for("abbey", Counter({"Cistercian": 18, "Benedictine": 1}))[0] \
        == "Cistercian"


def test_order_words_map_only_to_real_orders():
    assert ORDER_WORDS["sempyngham"] == "Gilbertine"
    assert ORDER_WORDS["white monks"] == "Cistercian"
    assert order_near("of the order of Sempynghan", 0, 3) == "Gilbertine"


# ---------------------------------------------------------------------------
# The printed index, first authority
# ---------------------------------------------------------------------------
def _index_db():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE printed_index (headword TEXT, county TEXT,"
                 " volume_ia_id TEXT)")
    conn.executemany("INSERT INTO printed_index VALUES (?,?,?)", [
        ("Lenton priory", "Notts", "vol1"),
        ("Lenton priory", "Notts", "vol2"),
        ("Godstow nunnery [co. Oxford]", "Oxford", "vol1"),
        ("Vale Royal abbey", "Venice", "vol1"),
        ("Boulton in Craven priory [parish of Skipton]", None, "vol1"),
        ("Nothing here", None, "vol1"),
    ])
    return conn


def test_the_index_supplies_name_kind_county_and_volume_count():
    idx = index_houses(_index_db())
    assert idx[house_key("Lenton")]["kind"] == "priory"
    assert idx[house_key("Lenton")]["county"] == "Notts"
    assert idx[house_key("Lenton")]["volumes"] == 2
    assert idx[house_key("Godstow")]["kind"] == "abbey"     # a nunnery is an abbey
    assert house_key("Nothing here") not in idx


def test_a_county_the_shire_list_rejects_is_dropped():
    houses = {house_key("Vale Royal"): House(house_key("Vale Royal"))}
    rec = houses[house_key("Vale Royal")]
    rec.spellings["Vale Royal"] = 9
    rec.kinds["abbey"] = 9
    rec.heads["abbot"] = 9
    rec.mentions = 9
    rows = build_rows(houses, index_houses(_index_db()), {})
    assert rows[0]["county"] == ""            # "Venice" is not a shire


def test_a_bare_dedication_never_borrows_another_houses_index_row():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE printed_index (headword TEXT, county TEXT,"
                 " volume_ia_id TEXT)")
    conn.execute("INSERT INTO printed_index VALUES"
                 " ('St. Mary''s priory', 'Lincoln', 'vol1')")
    idx = index_houses(conn)
    key = house_key("St. Mary, York")
    houses = {key: House(key)}
    rec = houses[key]
    rec.spellings["St. Mary, York"] = 40
    rec.kinds["abbey"] = 40
    rec.heads["abbot"] = 40
    rec.mentions = 40
    rows = build_rows(houses, idx, {})
    assert rows[0]["index_volumes"] == 0
    assert rows[0]["county"] == ""            # not Lincoln
    assert rows[0]["kind"] == "abbey"         # not the index's "priory"


def test_both_abbot_and_prior_earns_a_note_not_a_silent_choice():
    key = house_key("Somewhere")
    rec = House(key)
    rec.spellings["Somewhere"] = 40
    rec.kinds["abbey"] = 20
    rec.kinds["priory"] = 20
    rec.heads["abbot"] = 20
    rec.heads["prior"] = 20
    rec.mentions = 40
    row = build_rows({key: rec}, {}, {})[0]
    assert "abbot and prior" in row["note"]


# ---------------------------------------------------------------------------
# Proposals, and what may reach the corpus
# ---------------------------------------------------------------------------
def test_a_rerun_never_overwrites_a_curators_row():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "houses.csv")
        fields = ["key", "name", "status", "decided_by", "note"]
        upsert_decision_csv(path, fields, [
            {"key": "battle", "name": "Battle", "status": "proposed",
             "decided_by": "machine", "note": ""}], key="key")
        # the curator edits the row
        rows = list(csv.DictReader(open(path)))
        rows[0].update(status="confirmed", name="Battle Abbey",
                       decided_by="a human", note="checked")
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
        # a rerun proposes the same key again, plus a new one
        added = upsert_decision_csv(path, fields, [
            {"key": "battle", "name": "Battle", "status": "proposed",
             "decided_by": "machine", "note": ""},
            {"key": "lewes", "name": "Lewes", "status": "proposed",
             "decided_by": "machine", "note": ""}], key="key")
        out = list(csv.DictReader(open(path)))
        assert added == 1
        assert out[0] == {"key": "battle", "name": "Battle Abbey",
                          "status": "confirmed", "decided_by": "a human",
                          "note": "checked"}
        assert out[1]["key"] == "lewes"


def test_only_a_confirmed_house_reaches_the_corpus():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT)")
    conn.execute("INSERT INTO locations VALUES (7, 'battle')")
    ensure_schema(conn)
    n = write_tables(conn, [
        {"name": "Battle Abbey", "kind": "abbey", "order": "Benedictine",
         "county": "Sussex", "place_slug": "battle", "mentions": 355,
         "entries": 340, "first_year": 1220, "last_year": 1370,
         "confidence": "exact", "evidence": "x", "status": "confirmed"},
        {"name": "Lewes", "kind": "priory", "order": "Cluniac", "county": "",
         "place_slug": "", "mentions": 744, "entries": 663, "first_year": "",
         "last_year": "", "confidence": "inferred", "evidence": "y",
         "status": "proposed"}], quiet=True)
    got = conn.execute("SELECT slug, name, location_id FROM"
                       " religious_houses").fetchall()
    assert n == 1
    assert got == [("battle-abbey-abbey", "Battle Abbey", 7)]


def test_the_slug_is_stable_for_a_name_and_kind():
    assert house_slug({"name": "Battle Abbey", "kind": "abbey"}) == \
        "battle-abbey-abbey"
