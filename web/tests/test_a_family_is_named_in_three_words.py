"""A family page names itself in three spellings and counts the rest.

Read by eye on 2026-09-24, all sixty family pages. The ordering was already
biggest-first, which had fixed "FAMILIES Marshall ... Storministre -- insane!".
What it had not fixed was what those biggest strings ARE: `Burton, Burton',
Northburton`, `Talbot, Talebot, TALEBOT`, `Giffard, Gift'ard, Giflfard`,
`Bello Campo, Beauchamp`. Three of those four print the same name twice and
call it two forms, so the "and N other forms" beside them is not a count of
spellings at all -- it is a count of strings, and it is too high.
"""
from __future__ import annotations

from web.textfmt import spelling_exemplars


def test_a_suspension_mark_is_not_a_second_spelling():
    """`Burton'` is Burton with the ending abbreviated."""
    shown, others = spelling_exemplars(
        {"Burton": 60, "Burton'": 30, "Northburton": 5, "Burtun": 4})
    assert shown[0] == "Burton"
    assert "Burton'" not in shown
    # Burton, Northburton, Burtun -- three spellings, so nothing is left over
    assert others == 0


def test_scan_damage_is_not_a_second_spelling():
    """TALEBOT is the OCR shouting, not a form anyone wrote."""
    shown, _ = spelling_exemplars({"Talbot": 40, "Talebot": 12, "TALEBOT": 9})
    assert shown == ["Talbot", "Talebot"]


def test_the_undamaged_surface_wins_even_when_it_is_rarer():
    """Two surfaces of one spelling are one spelling, and the page should
    print the one that is not damaged -- being commoner does not make
    `PoLE` a way of writing Pole."""
    shown, _ = spelling_exemplars({"PoLE": 50, "Pole": 20})
    assert shown == ["Pole"]


def test_a_family_written_only_with_the_mark_still_shows_it():
    """Folding is by key, so a name attested only as `Thorp'` is not lost."""
    shown, _ = spelling_exemplars({"Thorp'": 7})
    assert shown == ["Thorp'"]


def test_the_english_is_named_before_the_latin():
    """The owner's standing instruction, and what `_latinises` already does
    for headwords: print the vernacular. Bello Campo outnumbers Beauchamp
    in the corpus and still must not lead the page."""
    shown, _ = spelling_exemplars(
        {"Bello Campo": 90, "Beauchamp": 40, "Bello Camp": 20, "Bealchamp": 3})
    assert shown[0] == "Beauchamp"
    assert "Bello Campo" in shown          # demoted, never dropped


def test_a_family_with_only_latin_forms_still_names_itself():
    shown, _ = spelling_exemplars({"Insula": 30, "Insala": 4})
    assert shown == ["Insula", "Insala"]


def test_biggest_first_still_holds():
    """The fix this must not undo: /family/sutn once opened on its three
    least-used forms."""
    shown, others = spelling_exemplars(
        {"Sutton": 74, "Ciotton": 1, "Foulesutton": 1, "Foulsutton": 1,
         "Suttun": 9})
    assert shown[:2] == ["Sutton", "Suttun"]
    assert others == 2


def test_the_count_is_of_spellings_not_of_strings():
    counts = {"Nevill": 50, "Nevill'": 25, "Neville": 30, "NEVILL": 6,
              "Nevyll": 4}
    shown, others = spelling_exemplars(counts)
    assert len(counts) == 5
    assert shown == ["Nevill", "Neville", "Nevyll"]
    assert others == 0                      # three spellings, not five


def test_nothing_in_no_spellings():
    assert spelling_exemplars({}) == ([], 0)
    assert spelling_exemplars(None) == ([], 0)
    assert spelling_exemplars({"": 5, "  ": 2}) == ([], 0)


def test_the_page_names_itself_first():
    """Folding the surfaces moved the counts about, and /family/lacy opened
    "Lascy, Lincoln, Lacy" -- the page's own word third, behind a title.
    Biggest-first alone had already failed this once from the other
    direction (/family/sutn, "Ciotton, Foulesutton, Foulsutton"), so the
    head is pinned instead of left to win on count."""
    counts = {"Lascy": 90, "Lincoln": 60, "Lacy": 55, "Lay": 10}
    assert spelling_exemplars(counts)[0][0] == "Lascy"          # unpinned
    assert spelling_exemplars(counts, head="Lacy")[0][0] == "Lacy"


def test_the_head_is_pinned_through_the_fold():
    """The head is matched on the same key as everything else, so a page
    headed Thorp is served by `Thorp'` when that is the only surface."""
    shown, _ = spelling_exemplars({"Thorpe": 80, "Thorp'": 9}, head="Thorp")
    assert shown[0] == "Thorp'"


def test_a_head_that_is_not_among_the_spellings_changes_nothing():
    shown, others = spelling_exemplars({"Sutton": 74, "Suttun": 9},
                                       head="Nevill")
    assert shown == ["Sutton", "Suttun"] and others == 0


# ---------------------------------------------------------------------------
# two people in one list must not read alike

from web.people import name_without_collision                    # noqa: E402


def test_two_holders_who_would_read_alike_are_named_apart():
    """/office/mayor-of-london printed "Gregory de Rokesle" at 1273 to 1285
    and again at 1280. They are two men: the second is gregory-de-rokeley,
    whose own record is named Rokeley and whose surname key folds to the
    same `roksl`."""
    rows = [{"display_name": "Gregory de Rokesle",
             "canonical_name": "Gregory de Rokesle"},
            {"display_name": "Gregory de Rokesle",
             "canonical_name": "Gregory de Rokeley"}]
    got = [r["name"] for r in name_without_collision(rows)]
    assert got == ["Gregory de Rokesle", "Gregory de Rokeley"]
    assert len(set(got)) == 2


def test_a_list_with_no_collision_is_left_exactly_as_it_was():
    """98.9% of rosters. The fold is what stops Despenser, Dispenser and
    Despenser' reading as three men, and it must keep doing that."""
    rows = [{"display_name": "Despenser", "canonical_name": "Dispenser"},
            {"display_name": "Nevill", "canonical_name": "Nevill'"}]
    got = [r["name"] for r in name_without_collision(rows)]
    assert got == ["Despenser", "Nevill"]


def test_three_alike_are_all_named_apart():
    rows = [{"display_name": "Henry de Wengham", "canonical_name": f"Henry de Wengham{s}"}
            for s in ("", "e", "am")]
    got = [r["name"] for r in name_without_collision(rows)]
    assert len(set(got)) == 3


def test_a_row_with_no_canonical_name_is_not_blanked():
    rows = [{"display_name": "John Darey", "canonical_name": None},
            {"display_name": "John Darey", "canonical_name": None}]
    got = [r["name"] for r in name_without_collision(rows)]
    assert got == ["John Darey", "John Darey"]      # nothing to tell them by


def test_nothing_in_nothing_out():
    assert name_without_collision([]) == []
    assert name_without_collision(None) == []
