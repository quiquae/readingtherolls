"""Life-event extraction: formulaic death signals, and the IPM engine — each
inquisition IS a dated death record whose heir clauses carry kinship + age."""
from etl.life_events import extract


def test_death_signals_from_calendar_formulae():
    evs = extract("Grant to the executors of John de Grey of the manor.")
    assert any(e["kind"] == "death" and e["subject"] == "John de Grey"
               and e["signal"] == "executor" for e in evs)


def test_ipm_heading_is_a_death_record():
    t = ("3. Cecily Hosse alias Huse. Writ to the sheriff of Southampton, "
         "16 May, 20 Hen. III. Matthew Huse, her son, is her heir.")
    evs = extract(t, ipm=True)
    deaths = [e for e in evs if e["kind"] == "death"]
    assert deaths and deaths[0]["subject"] == "Cecily Hosse"
    assert deaths[0]["signal"] == "inquisition"
    # the pronoun heir clause resolves to the heading's deceased
    heirs = [e for e in evs if e["kind"] == "child_of"]
    assert heirs[0]["subject"] == "Matthew Huse"
    assert heirs[0]["related"] == "Cecily Hosse"
    assert heirs[0]["role"] == "son"


def test_ipm_son_and_heir_with_age():
    t = ("154. John de Maundeville. Writ, 10 Nov. Edmund de Maundeville, "
         "his son and heir, aged 30.")
    evs = extract(t, ipm=True)
    heirs = [e for e in evs if e["kind"] == "child_of"]
    assert heirs and heirs[0]["role"] == "son aged 30"
    assert heirs[0]["related"] == "John de Maundeville"


def test_non_ipm_text_never_gains_a_heading_death():
    # a numbered list in a normal calendar entry must not mint a death
    evs = extract("2. John de Grey holds the manor of Water Eaton.")
    assert not any(e["signal"] == "inquisition" for e in evs)
