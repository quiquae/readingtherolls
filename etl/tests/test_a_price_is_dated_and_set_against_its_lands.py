"""A ward's price takes its entry's year, or a short volume's middle, and is set against a yearly value of lands.

Measured on 24 November 2026 (a coverage run of the price tests): no test ran `year_of`, which dates every price the
series draws, or `lands_yearly`, which the ward page's "price against the lands' yearly value" table divides by.

`lands_yearly` takes a value only where the words call it yearly after the sum ("a year") or it is an extent. Loosened
to also take "of the yearly value of X" with nothing after it, it would add 4 of the 915 series sales; read whole, 2 of
the 4 were right (an heir's lands "extended as of the yearly value of") and 2 wrong (one manor of the five a custody
sold, and land the buyer held for life), so the rule stays. It takes the first value: 8 entries list several manors and
are set against one (`TODO.md`)."""
from scripts import ward_marriage_prices as wmp


def test_a_price_takes_its_entrys_year():
    assert wmp.year_of(1327, "1320-01-01", "1340-12-31") == (1327, "entry")


def test_an_undated_price_takes_the_middle_of_a_volume_of_twelve_years_or_fewer():
    assert wmp.year_of(None, "1327-01-25", "1330-12-31") == (1328, "volume")
    assert wmp.year_of(None, "1327-01-25", "1339-01-01") == (1333, "volume")      # twelve years: still near
    assert wmp.year_of(None, "1327-01-25", "1340-01-01") == (None, "")            # thirteen: no year


def test_no_volume_or_a_span_that_runs_backwards_dates_nothing():
    assert wmp.year_of(None, None, None) == (None, "")
    assert wmp.year_of(None, "1340-01-01", "1327-01-01") == (None, "")


def test_an_extent_is_a_yearly_value_whatever_follows_it():
    assert wmp.lands_yearly("the lands, extended at 20l. a year") == 20 * 240
    assert wmp.lands_yearly("extended by the escheator at 10 marks") == 10 * 160


def test_a_value_is_yearly_only_where_the_words_say_so():
    assert wmp.lands_yearly("lands of the value of 10l. a year") == 10 * 240
    assert wmp.lands_yearly("goods of the value of 10l.") is None                 # a capital sum
    assert wmp.lands_yearly("land of the yearly value of 30l. which the king had granted to him for life") is None


def test_the_marriages_own_value_is_no_value_of_the_lands():
    assert wmp.lands_yearly("the marriage, worth 40l. yearly") is None
    assert wmp.lands_yearly("the marriage, worth 40l. yearly; the lands, extended at 5l. a year") == 5 * 240
