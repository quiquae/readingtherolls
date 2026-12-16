"""Phonetic skeleton clustering for medieval spelling variants."""
from etl.phonetic import skeleton, normalize_token


def test_spelling_variants_share_skeleton():
    variants = ["Sackville", "Sakeville", "Saukevill", "Sakevyll"]
    skels = {skeleton(v) for v in variants}
    assert len(skels) == 1, skels


def test_distinct_names_differ():
    assert skeleton("Westminster") != skeleton("Canterbury")


def test_u_v_and_i_j_folding():
    assert skeleton("Vyncent") == skeleton("Uincent")
    assert normalize_token("Iohn") == normalize_token("John")


def test_consonantal_v_is_kept():
    # the Neel/Nevill bug: folding v->u erased the consonant and merged them
    assert skeleton("Neel") != skeleton("Nevill")
    assert skeleton("Nele") != skeleton("Neville")
    # but true Nevill spellings still cluster
    nevill = {skeleton(s) for s in
              ("Nevill", "Neville", "Nevile", "Neyvill", "Nevyll")}
    assert len(nevill) == 1, nevill
    # medial v vs u/v spelling still unify (Savage = Sauvage)
    assert skeleton("Savage") == skeleton("Sauvage")
    # initial U/V interchange unifies, but initial u-as-vowel does NOT
    assert skeleton("Uincent") == skeleton("Vincent")
    assert skeleton("Ufford") != skeleton("Vincent")
    # Sackville variants still cluster with v kept
    assert skeleton("Sackville") == skeleton("Saukevill") == skeleton("Sakeville")


def test_empty_and_short():
    assert skeleton("") == ""
    assert skeleton("a") == "a"


def test_short_names_keep_first_vowel():
    # the Lacy bug: vowel-free frames merged unrelated short surnames
    lacy = {skeleton(s) for s in ("Laci", "Lacy", "Lascy", "Lasey")}
    assert len(lacy) == 1                       # true variants still cluster
    assert skeleton("Lucy") != skeleton("Lacy")  # different first vowel
    assert skeleton("Lewes") != skeleton("Lacy")
    assert skeleton("Lose") != skeleton("Lacy")
    assert skeleton("Lewes") == skeleton("Lewys")  # Lewis variants merge
    assert skeleton("Luce") == skeleton("Lucy")
    assert skeleton("Grey") != skeleton("Gour")    # the user's Grey/Gour case
    assert skeleton("Grey") == skeleton("Greye")


def test_long_frames_do_not_overmerge():
    # the Barton bug: a vowel-free consonant frame fused ~29 distinct
    # B-r-t-n spellings into one 'brtn' family. Keeping the first vowel must
    # split them by their distinguishing vowel while still clustering true
    # scribal variants of each individual family.
    family = ["Barton", "Berton", "Birton", "Burton", "Bourton", "Breton",
              "Briton", "Bratton", "Brereton", "Brotton", "Bruton"]
    assert len({skeleton(s) for s in family}) >= 9, \
        {s: skeleton(s) for s in family}
    # vowel-only variants must NOT merge
    assert skeleton("Barton") != skeleton("Burton") != skeleton("Breton")
    # true variants of one family still cluster
    assert skeleton("Burton") == skeleton("Burtone")
    assert skeleton("Birton") == skeleton("Byrton")
    assert skeleton("Brereton") == skeleton("Breuerton")
    # the double-r survives the run-collapse (distinct from Breton)
    assert skeleton("Brereton") != skeleton("Breton")


def test_higher_bar_keeps_vowel_drop_doubles_apart():
    # a doubled consonant exposed by dropping the vowel between it must NOT
    # collapse, so distinct families stay split (the user's Percy/Perers case)
    assert skeleton("Percy") != skeleton("Perers")
    assert skeleton("Percy") == skeleton("Perci")        # true variants merge
    assert skeleton("Perers") == skeleton("Pereres")     # Perrers variants merge
    # genuine doubled letters in the source spelling still collapse, so
    # ordinary scribal variants are unaffected
    assert skeleton("Sackville") == skeleton("Sakeville") == skeleton("Saukevill")
