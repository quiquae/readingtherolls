"""The guard that refuses to "correct" a word that was already right.

Both halves are the point. A guard that refuses everything is not a guard, it
is an off switch, so the POSITIVE CONTROL below asserts that every genuine
misreading measured on this corpus is still proposed after the guard is in
place. The negative cases are the four real failures this project has made:
`wessex -> essex` and `orford -> oxford` from the substitution learner, and
`Season -> Reason` and `Hermits -> Permit` from the index-head repair pass.
"""
import pytest

from etl.vouch import Vouchers

# corpus counts as measured on data/rolls_public_demo.db, so the test does not
# need the 5.3 GB corpus to reproduce the decisions
FREQ = {
    "wessex": 87, "essex": 29480, "orford": 297, "oxford": 22978,
    "treland": 379, "ireland": 36393, "season": 707, "reason": 49485,
    "norton": 4870, "noiton": 0, "rrx": 3281, "hermit": 279, "permit": 11208,
    "richard": 175553, "bichard": 280, "isabel": 10050, "tsabel": 23,
    "scutage": 2173, "seutage": 29, "chancellor": 15518, "chanceller": 47,
    "edmund": 32677, "edmand": 12, "treasure": 1159, "treasurer": 54126,
    "victual": 116, "victuals": 8981, "santee": 2, "sancte": 3534,
}


@pytest.fixture(scope="module")
def v():
    g = Vouchers(conn=None, freq=FREQ)
    if not g.has_lexicon:
        pytest.skip("no system word list; the dictionary authority is absent")
    # the geocoded gazetteer, as the corpus holds it
    g.gazetteer = {"essex", "oxford", "orford", "ireland", "london"}
    return g


# ---------------------------------------------------------------------------
# POSITIVE CONTROL: the guard must still fire on a genuine error.
# If this fails the guard has become an off switch.
# ---------------------------------------------------------------------------

GENUINE = [
    ("treland", "ireland"),       # filed on 2,727 entries, and is Ireland
    ("bichard", "richard"),
    ("tsabel", "isabel"),
    ("seutage", "scutage"),
    ("chanceller", "chancellor"),
    ("edmand", "edmund"),
    ("noiton", "norton"),
]


@pytest.mark.parametrize("bad,good", GENUINE)
def test_genuine_misreadings_are_still_proposed(v, bad, good):
    assert v.refuses(bad, good) is None, (
        f"the guard blocked a real correction {bad}->{good}")


def test_the_headline_case(v):
    """Treland is the case the whole pass exists for."""
    assert v.refuses("treland", "ireland") is None
    assert v.vouch("treland") == "corpus"      # frequency alone vouches...
    assert v.refuses("treland", "ireland") is None  # ...and 96x overrides it


# ---------------------------------------------------------------------------
# NEGATIVE CONTROL: the four failures this project actually made.
# ---------------------------------------------------------------------------

REAL_WORDS = [
    ("season", "reason", "dictionary"),    # Season is a word
    ("hermit", "permit", "dictionary"),    # so is Hermit
    ("treasure", "treasurer", "shape"),    # and Treasure; also a length change
    ("victual", "victuals", "shape"),      # a head's own plural is not a fix
    ("santee", "sancte", "dictionary"),
    ("wessex", "essex", "shape"),          # OCR does not invent a leading W
    ("orford", "oxford", "gazetteer"),     # a geocoded place
    ("richard", "bichard", "dictionary"),  # never fold the common onto the rare
]


@pytest.mark.parametrize("token,rival,why", REAL_WORDS)
def test_a_real_word_is_never_corrected(v, token, rival, why):
    assert v.refuses(token, rival) == why


def test_frequency_alone_never_settles_it():
    """The named blind spot: a systematic misreading repeated often enough
    looks frequent. `rrx` occurs 3,281 times and is not a word, so a `corpus`
    vouch must stay overridable where the other three are not."""
    g = Vouchers(conn=None, freq=FREQ)
    assert g.vouch("rrx") == "corpus"
    assert g.vouch("rrx") != "dictionary"


def test_a_refusal_is_always_named(v):
    """Every drop can be explained to a reviewer."""
    for token, rival, _why in REAL_WORDS:
        assert isinstance(v.refuses(token, rival), str)


def test_identity_is_not_a_correction(v):
    assert v.refuses("ireland", "ireland") == "identical"
    assert v.refuses("", "ireland") == "identical"


def test_a_missing_word_list_is_visible_not_silent():
    """A guard that quietly stops guarding is worse than no guard."""
    g = Vouchers(conn=None, freq=FREQ)
    g.lexicon, g.has_lexicon = set(), False
    assert g.has_lexicon is False
    assert g.refuses("season", "reason") == "corpus"   # weaker, but not None
