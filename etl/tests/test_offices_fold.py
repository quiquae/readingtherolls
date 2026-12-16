"""One office, however the scanner spelled its place."""
from etl.offices import _fold_misreadings


def _office(canonical, title, of, holders):
    return {"canonical": canonical, "title": title, "of": of, "religious": 0,
            "holders": {p: [f, l, n] for p, (f, l, n) in holders.items()},
            "entries": {p: [p * 10] for p in holders}}


def test_a_misread_letter_does_not_make_a_second_office():
    offices = {
        "sheriff of norfolk and suffolk": _office(
            "sheriff of Norfolk and Suffolk", "sheriff", "Norfolk and Suffolk",
            {1: ("1300-01-01", "1302-01-01", 4), 2: ("1310-01-01", None, 2)}),
        "sheriff of norfolk and suttolk": _office(
            "sheriff of Norfolk And Suttolk", "sheriff", "Norfolk And Suttolk",
            {3: ("1299-01-01", "1299-06-01", 1)}),
    }
    out = _fold_misreadings(offices, quiet=True)
    assert list(out) == ["sheriff of norfolk and suffolk"]
    kept = out["sheriff of norfolk and suffolk"]
    assert set(kept["holders"]) == {1, 2, 3}          # the succession is whole
    assert kept["also"] == ["sheriff of Norfolk And Suttolk"]


def test_two_real_places_are_never_folded_into_each_other():
    """York is not a misreading of Cork: the gazetteer knows both."""
    offices = {
        "sheriff of york": _office("sheriff of York", "sheriff", "York",
                                   {1: (None, None, 9)}),
        "sheriff of cork": _office("sheriff of Cork", "sheriff", "Cork",
                                   {2: (None, None, 1)}),
    }
    out = _fold_misreadings(offices, known_places={"york", "cork"}, quiet=True)
    assert len(out) == 2


def test_the_best_attested_spelling_is_the_one_kept():
    offices = {
        "sheriff of kant": _office("sheriff of Kant", "sheriff", "Kant",
                                   {1: (None, None, 1)}),
        "sheriff of kent": _office("sheriff of Kent", "sheriff", "Kent",
                                   {2: (None, None, 1), 3: (None, None, 1)}),
    }
    out = _fold_misreadings(offices, known_places={"kent"}, quiet=True)
    assert [o["canonical"] for o in out.values()] == ["sheriff of Kent"]


def test_two_different_places_stay_two_offices():
    offices = {
        "sheriff of kent": _office("sheriff of Kent", "sheriff", "Kent",
                                   {1: (None, None, 3)}),
        "sheriff of devon": _office("sheriff of Devon", "sheriff", "Devon",
                                    {2: (None, None, 3)}),
    }
    assert len(_fold_misreadings(offices, quiet=True)) == 2


def test_a_sheriff_is_never_folded_into_an_escheator():
    offices = {
        "sheriff of kent": _office("sheriff of Kent", "sheriff", "Kent",
                                   {1: (None, None, 5)}),
        "escheator of kent": _office("escheator of Kent", "escheator", "Kent",
                                     {2: (None, None, 1)}),
    }
    assert len(_fold_misreadings(offices, quiet=True)) == 2


def test_folding_keeps_the_widest_dates():
    offices = {
        "sheriff of kent": _office("sheriff of Kent", "sheriff", "Kent",
                                   {1: ("1300-01-01", "1305-01-01", 2),
                                    9: (None, None, 1)}),
        "sheriff of kont": _office("sheriff of Kont", "sheriff", "Kont",
                                   {1: ("1298-01-01", "1310-01-01", 1)}),
    }
    out = _fold_misreadings(offices, known_places={"kent"}, quiet=True)
    h = out["sheriff of kent"]["holders"][1]
    assert h[0] == "1298-01-01" and h[1] == "1310-01-01" and h[2] == 3


def test_an_office_with_no_place_is_left_alone():
    offices = {
        "clerk": _office("clerk", "clerk", None, {1: (None, None, 9)}),
        "clerk-2": _office("clerk", "clerk", None, {2: (None, None, 1)}),
    }
    assert len(_fold_misreadings(offices, quiet=True)) == 2


# ---------------------------------------------------------------------------
# The earldom of Pembroke stood on a reader's page in three pieces: "Earl of
# Pembroke", "Earl of Penbruch" and "Earl of Pem", and the page then warned
# that all three ran across the same years, so some belonged to different men.
# ---------------------------------------------------------------------------
def _pembroke(printed):
    return {
        "earl of pembroke": _office("Earl of Pembroke", "earl", "Pembroke",
                                    {10: (None, None, 295)}),
        "earl of penbruch": _office("Earl of Penbruch", "earl", "Penbruch",
                                    {10: (None, None, 4)}),
        "earl of pem": _office("Earl of Pem", "earl", "Pem",
                               {10: (None, None, 1)}),
    }, printed


def test_a_spelling_folds_through_one_the_head_already_answers_to():
    """"Penbruch" is four letters from "Pembroke" and one from "Penbroch",
    which the editors print and the earldom has already absorbed. Comparing to
    the head's surviving name alone breaks the chain."""
    offices, printed = _pembroke({"pembroke": 65, "penbroch": 3})
    offices["earl of pembroke"]["spellings"] = {"pembroke", "penbroch"}
    out = _fold_misreadings(offices, known_places={"pembroke", "penbroch"},
                            quiet=True, printed=printed)
    assert "earl of penbruch" not in out
    assert out["earl of pembroke"]["holders"][10][2] == 295 + 4 + 1


def test_a_chain_may_not_walk_through_a_spelling_nobody_prints():
    """"Rochester Castle" sits inside Constable of Dover Castle, printed in no
    volume, one letter from "Rouchestre Castle": an unguarded chain moves a
    third castle into the second under the first one's name."""
    offices = {
        "constable of dover castle": _office(
            "Constable of Dover Castle", "constable", "Dover Castle",
            {1: (None, None, 9)}),
        "constable of rouchestre castle": _office(
            "Constable of Rouchestre Castle", "constable", "Rouchestre Castle",
            {2: (None, None, 1)}),
    }
    offices["constable of dover castle"]["spellings"] = {
        "dover castle", "rochester castle"}
    out = _fold_misreadings(offices, known_places={"dover castle"}, quiet=True,
                            printed={"dovercastle": 5})
    assert len(out) == 2


def test_a_truncation_folds_onto_the_name_it_cuts_short():
    """"Pem" is three letters, so no length rule reaches it. What settles it is
    that the editors print Pembroke, print no "Pem", and the man who holds the
    one holds the other."""
    offices, printed = _pembroke({"pembroke": 65})
    out = _fold_misreadings(offices, known_places={"pembroke"}, quiet=True,
                            printed=printed)
    assert "earl of pem" not in out
    assert "Earl of Pem" in out["earl of pembroke"]["also"]


def test_a_truncation_with_nobody_holding_both_stays_its_own_office():
    """A prefix proposes a candidate; it does not choose between two, and
    alone it is a guess."""
    offices, printed = _pembroke({"pembroke": 65})
    offices["earl of pem"]["holders"] = {99: [None, None, 1]}
    out = _fold_misreadings(offices, known_places={"pembroke"}, quiet=True,
                            printed=printed)
    assert "earl of pem" in out


def test_a_prefix_that_fits_two_printed_names_settles_nothing():
    """"North" prefixes two real counties, and nothing here sorts them."""
    offices = {
        "sheriff of northampton": _office("Sheriff of Northampton", "sheriff",
                                          "Northampton", {1: (None, None, 9)}),
        "sheriff of northumberland": _office("Sheriff of Northumberland",
                                             "sheriff", "Northumberland",
                                             {2: (None, None, 8)}),
        "sheriff of north": _office("Sheriff of North", "sheriff", "North",
                                    {3: (None, None, 1)}),
    }
    out = _fold_misreadings(
        offices, known_places={"northampton", "northumberland"}, quiet=True,
        printed={"northampton": 40, "northumberland": 33})
    assert "sheriff of north" in out


def test_the_surviving_spelling_is_the_one_the_editors_print():
    """Foston is printed in 37 volumes and "Foeaeton" in none, and more men
    happened to be tied to the damaged form."""
    offices = {
        "rector of foeaeton": _office("Rector of Foeaeton", "rector",
                                      "Foeaeton", {1: (None, None, 2),
                                                   2: (None, None, 1)}),
        "rector of foston": _office("Rector of Foston", "rector", "Foston",
                                    {3: (None, None, 5)}),
    }
    out = _fold_misreadings(offices, known_places={"foston"}, quiet=True,
                            printed={"foston": 37})
    assert "rector of foston" in out


def test_the_mayor_of_cork_is_not_the_mayor_of_york():
    """The first letter is the one the scanner is likeliest to have right, and
    it is what keeps two real cities apart once a fold has widened either."""
    offices = {
        "mayor of york": _office("Mayor of York", "mayor", "York",
                                 {1: (None, None, 9)}),
        "mayor of cork": _office("Mayor of Cork", "mayor", "Cork",
                                 {1: (None, None, 1)}),
    }
    out = _fold_misreadings(offices, quiet=True,
                            printed={"york": 107, "cork": 46})
    assert len(out) == 2


def test_a_curators_verdict_outranks_every_measurement_here():
    offices = {
        "sheriff of kent": _office("Sheriff of Kent", "sheriff", "Kent",
                                   {1: (None, None, 5)}),
        "sheriff of devon": _office("Sheriff of Devon", "sheriff", "Devon",
                                    {2: (None, None, 1)}),
    }
    out = _fold_misreadings(
        offices, known_places={"kent", "devon"}, quiet=True,
        curated={"sheriff of devon": "sheriff of kent"})
    assert list(out) == ["sheriff of kent"]
