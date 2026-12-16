"""Free-form (natural language) query understanding."""
from web import freeform

COUNTIES = {"Kent", "Middlesex", "Yorkshire"}


def test_full_sentence_extraction():
    fp = freeform.parse("pardons in Kent under Edward II in the 1310s", COUNTIES)
    assert fp["kings"] == ["edw2"]
    assert fp["county"] == "Kent"
    assert fp["etype"] == "pardon"
    assert fp["date_from"] == "1310" and fp["date_to"] == "1319"
    assert fp["q"] == ""        # everything was understood


def test_year_range_and_roll():
    fp = freeform.parse("wool from 1290 to 1300 in the close rolls", COUNTIES)
    assert fp["roll"] == "close"
    assert fp["date_from"] == "1290" and fp["date_to"] == "1300"
    assert fp["q"] == "wool"     # residual stays a text search


def test_single_year():
    fp = freeform.parse("debt 1293", COUNTIES)
    assert fp["date_from"] == "1293" == fp["date_to"]
    assert fp["q"] == "debt"


def test_bare_acttype_not_stolen():
    # 'pardons' alone must remain a text search, not become an empty-q filter
    assert freeform.parse("pardons", COUNTIES) == {}
    assert freeform.looks_freeform("pardons") is False


def test_edward_iii_not_matched_as_i():
    fp = freeform.parse("grants under Edward III", COUNTIES)
    assert fp["kings"] == ["edw3"]


def test_trigger_only_when_extractable():
    assert freeform.looks_freeform("Sackville") is False
    assert freeform.looks_freeform("pardon 1300") is True
    assert freeform.looks_freeform("under edward ii") is True


def test_route_applies_and_offers_literal(client):
    r = client.get("/search", params={"q": "order in Kent under Edward III"})
    assert r.status_code == 200
    assert "Understood as:" in r.text
    assert "literal=1" in r.text
    # literal escape really is literal
    r2 = client.get("/search", params={"q": "order in Kent under Edward III",
                                       "literal": "1"})
    assert "Understood as:" not in r2.text
