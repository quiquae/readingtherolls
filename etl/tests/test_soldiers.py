"""Soldier-database parsing (no network — fixtures only)."""
from etl import soldiers

# Two real rows captured from a surname=Hall query.
_FIXTURE = (
    "<table><tr><th>Name</th></tr>"
    "<tr style='font-size:0.66em;'><td>Hall, Thomas atte</td><td></td>"
    "<td>Esquire</td><td>Man-at-Arms</td>"
    "<td>Retinue of Eustace de Daubridgecourt 12 March-11 Sept 1363 , Ireland</td>"
    "<td>Daubridgecourt, Sir Eustace de</td><td></td><td>Clarence, Lionel duke of</td>"
    "<td>13630312</td><td>Muster Roll</td><td>TNA, E101/28/13, m8</td></tr>"
    "<tr style='font-size:0.66em;'><td>Hall, John del</td>"
    "<td>Clistone, Bedfordshire</td><td></td><td>Archer</td>"
    "<td>Gascony / Aquitaine</td><td>Hewitt, Walter, Sir</td><td></td>"
    "<td>Plantagenet, Edward `Black Prince`</td>"
    "<td>13700404</td><td>Letters of Protection</td><td>TNA, C61/83, m. 7</td></tr>"
    "</table>"
)


def test_parse_rows_columns():
    rows = soldiers.parse_rows(_FIXTURE)
    assert len(rows) == 2
    a = rows[0]
    assert a["name"] == "Hall, Thomas atte"
    assert a["status"] == "Esquire" and a["rank"] == "Man-at-Arms"
    assert a["captain"] == "Daubridgecourt, Sir Eustace de"
    assert a["commander"] == "Clarence, Lionel duke of"
    assert a["ref"] == "TNA, E101/28/13, m8"
    assert a["date"] == "13630312" and a["year"] == 1363


def test_name_parsing():
    assert soldiers.parse_soldier_name("Hall, Thomas atte") == {
        "surname": "Hall", "forename": "Thomas", "particle": "atte"}
    assert soldiers.parse_soldier_name("Hall, John del") == {
        "surname": "Hall", "forename": "John", "particle": "del"}
    # single token, no comma
    assert soldiers.parse_soldier_name("Gascoigne")["surname"] == "Gascoigne"
    assert soldiers.parse_soldier_name("Gascoigne")["forename"] == ""


def test_dataset_derivation():
    rows = soldiers.parse_rows(_FIXTURE)
    assert rows[0]["dataset"] == "tna"            # Muster Roll / E101
    assert rows[1]["dataset"] == "protections"    # Letters of Protection / C61


def test_row_hash_stable_and_distinct():
    rows = soldiers.parse_rows(_FIXTURE)
    assert soldiers.row_hash(rows[0]) == soldiers.row_hash(rows[0])
    assert soldiers.row_hash(rows[0]) != soldiers.row_hash(rows[1])


def test_year_bounds():
    assert soldiers._year("13630312") == 1363
    assert soldiers._year("") is None
    assert soldiers._year("99999999") is None
