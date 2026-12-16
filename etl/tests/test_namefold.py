"""The joins worth keeping must survive; the fused keys must be flagged."""
from etl.namefold import clusters, particle_class, score

# Real spellings, taken from the served corpus.
NEVILL = ["Nevill", "Nevill'", "Neville", "Nevile", "Nevell", "Nevyll",
          "Nevil", "Nevyle", "Nevel"]
MORTIMER = ["Mortuo Mari", "Mortymer", "Mortimer", "Mortuomari",
            "Mortemer", "Mortymar"]
BEAUCHAMP = ["Bello Campo", "Bello Camp", "Bellocampo"]
# key `burg`: the de Burgh lineage fused with anyone living by a bridge.
BURGH = ["Burgo", "Burgh", "Burg", "Borgh", "Brugge", "Brigge", "Brigg", "Bregge"]
# key `er`: a family, a forename, and a common noun.
EURE = ["Eure", "Eyre", "Eyr", "Henry", "Henri", "Herry", "Heir", "Here"]


def test_the_latin_join_survives():
    """Mortuo Mari = Mortimer is the merge a reader cannot make alone. Any
    change to folding that loses it has failed, whatever else it fixes."""
    n, kinds, suspect, _why = score(MORTIMER, ["Ralph de " + s for s in MORTIMER])
    assert n == 1, f"Mortimer split into {n} clusters"
    assert not suspect


def test_beauchamp_in_latin_survives():
    n, _k, suspect, _w = score(BEAUCHAMP, ["Guy de " + s for s in BEAUCHAMP])
    assert n == 1 and not suspect


def test_one_family_spelled_nine_ways_is_left_alone():
    n, _k, suspect, _w = score(NEVILL, ["John de " + s for s in NEVILL])
    assert n == 1, f"Nevill split into {n} clusters"
    assert not suspect


def test_the_fused_key_is_flagged():
    """`burg` holds two families. It need not be split automatically — it must
    be put in front of a human."""
    _n, _k, suspect, why = score(
        BURGH, ["John de Burgo", "Walter atte Brigge", "Peter del Bregge"])
    assert suspect, why


def test_the_catastrophic_key_is_flagged():
    _n, _k, suspect, why = score(
        EURE, ["John de Eure", "John le Eyr", "Henry", "Roger le Heir"])
    assert suspect, why


def test_a_particle_says_what_kind_of_byname_it_is():
    assert particle_class("John de Burgo") == "topo"
    assert particle_class("Walter atte Brigge") == "locative"
    assert particle_class("Peter del Bregge") == "locative"
    assert particle_class("John le Heir") == "byname"
    assert particle_class("Robert fitz Walter") == "patronymic"


def test_a_dropped_de_is_not_a_different_kind_of_name():
    """Clerks drop 'de' freely; treating bare and de- forms as different
    kinds would flag every large family as suspect."""
    assert particle_class("Ralph Nevill") == particle_class("Ralph de Nevill")


def test_a_single_spelling_is_one_cluster():
    assert clusters(["Sackville"]) == 1
    assert clusters([]) == 1


def test_clustering_does_not_chain_two_families_into_one_by_accident():
    """Not a chaining test — that is what the particle signal is for — but
    plainly distinct names must not land in one cluster."""
    assert clusters(["Nevill", "Mortimer", "Beauchamp"]) == 3


# --- a bare forename in the surname column is a parse failure -------------
from etl.namefold import surname_is_a_stray_forename as stray

FORENAMES = {"henry", "john", "william", "lucy", "pateshull", "walerand", "payn"}


def test_a_bare_forename_as_a_surname_is_a_parse_failure():
    assert stray("John Henry", "Henry", FORENAMES)
    assert stray("Robert Walerand", "Walerand", FORENAMES)


def test_a_particle_makes_it_a_real_surname():
    """de Lucy is the chief justiciar's family; de Pateshull is a village.
    Both words are also forenames, and neither is a parse failure."""
    assert not stray("Richard de Lucy", "Lucy", FORENAMES)
    assert not stray("Hugh de Pateshull", "Pateshull", FORENAMES)


def test_a_patronymic_is_a_real_surname_too():
    """fitz Henry is 'son of Henry' — a surname, not the forename column
    bleeding across."""
    assert not stray("Robert fitz Henry", "Henry", FORENAMES)


def test_an_ordinary_surname_is_untouched():
    assert not stray("Andrew de Sackville", "Sackville", FORENAMES)
    assert not stray("Ralph Nevill", "Nevill", FORENAMES)


def test_a_compound_surname_is_never_a_stray_forename():
    assert not stray("Ralph de Mortuo Mari", "Mortuo Mari", FORENAMES)
