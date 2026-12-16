"""A Latin entry is priced by its own words, and every number the sum pattern admits is read.

Measured on 24 November 2026 (a coverage run of the price tests): `read_entry` sends every Latin entry to
`read_latin`, and no test ran it or `latin_number`. The sum pattern (`_LNUM`) admits "duo milia" and "tria milia", and
the parser, reading word by word, knew neither "duo" nor "tria", so a fine of 2,000 marks was no sum. In the corpus 11
entries hold a word for thousands beside "maritag", and none is read yet for other reasons (`TODO.md`): Gilbert de
Clare's 2,000 marks "pro maritanda primogenita filia sua" to the royal ward Baldwin de Reviers, and the Excerpta's
abbreviated fines ("p duo milia maré p habenda custodia")."""
from scripts import ward_marriage_prices as wmp


def test_a_latin_thousand_is_counted_whatever_word_names_it():
    assert wmp.latin_number("duo milia") == 2000
    assert wmp.latin_number("tria milia") == 3000
    assert wmp.latin_number("duo milia et quingentas") == 2500
    assert wmp.latin_number("mille") == 1000


def test_latin_numbers_in_words_and_in_numerals():
    assert wmp.latin_number("cc.") == 200 and wmp.latin_number("ducentas") == 200
    assert wmp.latin_number("c. et l.") == 150 and wmp.latin_number("quingentis") == 500
    assert wmp.latin_number("centum et quinquaginta") == 150
    assert wmp.latin_number("duodecim") == 12                   # not "duo" and then nothing
    assert wmp.latin_number("frumenti") is None and wmp.latin_number("") is None


def test_a_latin_fine_for_a_marriage_is_priced_in_its_own_unit():
    got = wmp.read_latin("Rex concessit ei, per quingentas libras pro habendo maritagio heredis, ut fiat.")
    assert (got["pence"], got["what"], got["terms"], got["rule"]) == (500 * 240, "marriage", "lump",
                                                                         "latin-sum-then-maritagium")
    got = wmp.read_latin("Habeat maritagium heredis Willelmi pro ducentis marcis.")
    assert (got["pence"], got["rule"]) == (200 * 160, "latin-maritagium-then-sum")
    got = wmp.read_latin("finem fecit per duo milia marcas pro habenda custodia terrarum et maritagio heredum")
    assert (got["pence"], got["what"]) == (2000 * 160, "both")


def test_a_latin_sum_paid_yearly_or_in_lieu_of_a_fee_is_no_lump():
    got = wmp.read_latin("per centum marcas pro habendo maritagio heredis, reddendo singulis annis ad scaccarium")
    assert (got["pence"], got["terms"]) == (100 * 160, "yearly")
    got = wmp.read_latin("Habeat maritagium heredis pro xx. libris quas percipere consuevit de feodo suo.")
    assert (got["pence"], got["terms"]) == (20 * 240, "debt")


def test_a_latin_sum_for_debts_or_a_ransom_is_no_price():
    assert wmp.read_latin("per ducentas marcas pro debitis suis pro habendo maritagio")["pence"] is None
    assert wmp.read_latin("pro centum marcis pro liberatione sua et maritagio")["pence"] is None
    assert wmp.read_latin("Rex concessit ei custodiam terrarum suarum.")["terms"] == "not_a_sale"


def test_a_latin_entry_goes_to_the_latin_reader():
    got = wmp.read_entry("per trecentas marcas pro habendo maritagio heredis", "fine", lang="latin")
    assert (got["pence"], got["lang"]) == (300 * 160, "latin")
    assert wmp.read_entry("per trecentas marcas pro habendo maritagio", "liberate", lang="latin")["rule"] == \
        "not-a-grant-roll"
