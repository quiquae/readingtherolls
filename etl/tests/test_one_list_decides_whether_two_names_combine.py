"""One ordered list decides whether two surnames are one family.

Phase 1 changes no verdict. These tests pin TODAY'S behaviour so that
the refactor is provably behaviour-preserving, and so that phase 3 has
something to push against when the order is finally reordered on
measured evidence.

The order, strongest first:

    1 the ledger says two-names        refuse
    2 a title explains the link        refuse
    3 the index, 3+ volumes            merge
    4 string ratio >= 0.82             merge
    5 shared prefix >= 4               merge
    6 anything else                    offer

Rows 3 to 5 apply only to index candidates, and a non-index candidate
merges on its own score >= 0.88. That asymmetry is not a tidy design,
it is what web/routes/family.py did before this module existed, and
phase 1 reproduces it exactly.
"""
from __future__ import annotations

import pytest

from etl.familymerge import SOURCES, Verdict, shared_prefix, verdict


def idx(label, n_seen=1, index_name=None):
    return {"label": label, "index_name": index_name, "via": "index",
            "n_seen": n_seen, "score": 1.0}


def spell(label, score):
    return {"label": label, "index_name": None, "via": "spelling",
            "n_seen": 0, "score": score}


def test_shared_prefix_counts_leading_characters():
    assert shared_prefix("mortuo", "mortimer") == 4
    assert shared_prefix("march", "mortimer") == 1
    assert shared_prefix("", "anything") == 0


def test_the_ledger_refusal_wins_over_everything():
    v = verdict("Ros", idx("Roger", n_seen=99),
                two_names=lambda a, b: "the indexes seat them apart")
    assert v.action == "refuse"
    assert v.source == "ledger"
    assert v.reason == "the indexes seat them apart"


def test_a_ledger_refusal_with_no_reason_text_still_refuses():
    """two_names's contract is `str | None`: refusal must follow from
    an answer existing, not from that answer being non-empty text.
    surnamepairs.why() returns "" exactly when a two-names pair's
    evidence column is empty while are_two_names() is still True, so
    this is a real shape even though no row in the corpus hits it
    today."""
    v = verdict("Ros", idx("Roger", n_seen=99), two_names=lambda a, b: "")
    assert v.action == "refuse"
    assert v.source == "ledger"
    assert v.reason  # never blank, even when the ledger gave no text


def test_a_title_refuses_even_a_well_corroborated_index_link():
    v = verdict("Mortuo Mari", idx("Marchia", n_seen=14, index_name="March"),
                title=lambda name: "Earl of March" if name == "March" else None)
    assert v.action == "refuse"
    assert v.source == "title"
    assert "Earl of March" in v.reason


def test_the_title_test_is_asked_about_the_name_the_index_printed():
    """Not the bucket's commonest surname. For `markh` that is Marche,
    and the index named March."""
    seen = []
    verdict("Mortuo Mari", idx("Marche", n_seen=14, index_name="March"),
            title=lambda name: seen.append(name) or None)
    assert seen == ["March"]


def test_three_volumes_of_index_merge():
    v = verdict("Mortuo Mari", idx("Mortuo", n_seen=3))
    assert v.action == "merge"
    assert v.source == "index"
    assert "3" in v.short


def test_two_volumes_of_index_is_offered_not_merged():
    """INDEX_VOLUMES's lower edge. Same pair as
    test_a_weak_index_link_is_offered_not_merged below, one volume
    higher: the index rule must still not fire at n_seen=2, so a drift
    from 3 to 2 is the only thing that would merge this."""
    v = verdict("Ros", idx("Rypon", n_seen=2))
    assert v.action == "offer"
    assert v.source == "index-weak"


def test_a_close_spelling_merges_an_index_candidate():
    v = verdict("Despenser", idx("Despense", n_seen=1))
    assert v.action == "merge"
    assert v.source == "spelling"


def test_four_shared_letters_still_merge_in_phase_one():
    """Row 5, the one under suspicion. It stays until measured; phase 3
    is where it changes, and this test is what will have to change with
    it."""
    v = verdict("Pulton", idx("Pultney", n_seen=1))
    assert v.action == "merge"
    assert v.source == "prefix"


def test_three_shared_letters_is_offered_not_merged():
    """SHARED_LETTERS's lower edge, one letter short of the merge
    above. Mortimer and Morley share exactly "mor" (3), and their
    ratio, well under SAME_SPELLING, cannot merge them either, so a
    drift from 4 to 3 is the only thing that would merge this."""
    v = verdict("Mortimer", idx("Morley", n_seen=1))
    assert v.action == "offer"
    assert v.source == "index-weak"


def test_a_weak_index_link_is_offered_not_merged():
    v = verdict("Ros", idx("Rypon", n_seen=1))
    assert v.action == "offer"


def test_a_near_spelling_merges_on_its_own_score():
    v = verdict("Despenser", spell("Despenser'", 0.95))
    assert v.action == "merge"
    assert v.source == "spelling"


def test_near_spelling_at_the_bar_merges():
    """NEAR_SPELLING's edge, from above: exactly 0.88 merges, because
    the test is `>=`."""
    v = verdict("Despenser", spell("Despenser'", 0.88))
    assert v.action == "merge"
    assert v.source == "spelling"


def test_near_spelling_just_under_the_bar_is_offered():
    """NEAR_SPELLING's edge, from below: 0.87 does not merge. A drift
    to 0.70 or to 0.60 would both still merge 0.87, so this one case
    catches either."""
    v = verdict("Despenser", spell("Despenser'", 0.87))
    assert v.action == "offer"
    assert v.source == "none"


def test_a_distant_spelling_is_offered():
    v = verdict("Despenser", spell("Dene", 0.5))
    assert v.action == "offer"


def test_an_index_candidate_is_never_judged_on_its_own_score():
    """The asymmetry, pinned with a pair the weak-link test above does
    not use, so this guard cannot be satisfied by the same inputs as
    that one. similar_families sets score = 1.0 on every index hit
    (asserted below); if the score path were reachable for an index
    candidate, NEAR_SPELLING (0.88) would merge every one of them and
    the three index tests above would be dead code."""
    cand = idx("Basset", n_seen=1)
    assert cand["score"] == 1.0
    v = verdict("Wintershull", cand)
    assert v.action == "offer", (
        "an index candidate scored 1.0 by construction merged on its"
        " score; rows 3 to 5 are now unreachable")
    assert v.source == "index-weak"


def test_folding_is_required_for_the_spelling_merge():
    """fold_name lowercases and strips punctuation before ratio and
    prefix ever run. Every other candidate in this file happens to
    already be lowercase ASCII, so deleting fold_name from verdict()
    would change nothing in those tests. Unfolded, "DESPENSER" and
    "Despenser" share only their leading D (ratio 0.11, prefix 1) and
    would not merge; folded, they are the same word (ratio 1.0), which
    is what should merge them here."""
    v = verdict("DESPENSER", idx("Despenser", n_seen=1))
    assert v.action == "merge"
    assert v.source == "spelling"


def test_folding_is_required_for_the_prefix_merge():
    """Same point as above, for the prefix branch specifically, so
    that folding the ratio call alone could not make this file pass.
    Unfolded, the apostrophe right after the shared letters breaks the
    character-by-character prefix count at 1; folded, the apostrophe
    is stripped and the shared prefix reaches 4. Their ratio, 0.5,
    stays under SAME_SPELLING either way, so this candidate is decided
    by the prefix test, not the ratio test above it."""
    v = verdict("M'ontague", idx("Montfort", n_seen=1))
    assert v.action == "merge"
    assert v.source == "prefix"


def _reader_cases():
    """One candidate per value in SOURCES, so the test below can be
    parametrized over the whole set rather than a sample of three."""
    return {
        "ledger": lambda: verdict(
            "Ros", idx("Roger", n_seen=99),
            two_names=lambda a, b: "the indexes seat them apart"),
        "title": lambda: verdict(
            "Mortuo Mari", idx("Marchia", n_seen=14, index_name="March"),
            title=lambda name: (
                "Earl of March" if name == "March" else None)),
        "index": lambda: verdict("Mortuo Mari", idx("Mortuo", n_seen=3)),
        "spelling": lambda: verdict(
            "Mortuo Mari", spell("Despenser'", 0.95)),
        "prefix": lambda: verdict(
            "Mortuo Mari", idx("Mortimer", n_seen=1)),
        "index-weak": lambda: verdict(
            "Mortuo Mari", idx("Rypon", n_seen=1)),
        "none": lambda: verdict("Mortuo Mari", spell("Dene", 0.5)),
    }


def test_every_source_has_a_reader_case():
    """SOURCES is the module's own list of every branch verdict() can
    return. If it grows and this file is not updated to match, this
    fails instead of the sample below silently staying incomplete."""
    assert set(_reader_cases()) == set(SOURCES)


@pytest.mark.parametrize("source", SOURCES)
def test_every_verdict_can_be_shown_to_a_reader(source):
    v = _reader_cases()[source]()
    assert v.action in {"refuse", "merge", "offer"}
    assert v.source == source
    assert v.short, "nothing to print inline"
    assert len(v.short) <= 24, f"{v.short!r} is not a few words"
    assert len(v.reason) > len(v.short), (
        "the tooltip should say more than the inline tag, or it is noise")


def test_a_verdict_cannot_be_edited_after_the_fact():
    """Frozen, so a caller cannot quietly rewrite the reason a page
    shows for a decision the rules made."""
    v = verdict("Mortuo Mari", idx("Mortuo", n_seen=3))
    assert isinstance(v, Verdict)
    with pytest.raises(Exception):
        v.action = "refuse"
