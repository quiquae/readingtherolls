"""better_pairs() is the loop scripts/reocr_align.py's main() used to run
inline, extracted so scripts/reocr_fold.py can reuse the exact same verdict
--- including the 98%-length guard --- when it captures which readings it is
about to touch. Two callers computing "better" by slightly different rules
is exactly how the corpus disagreed with itself before (CLAUDE.md decision
1), so this is the one place the verdict is computed.
"""
from __future__ import annotations

from scripts.reocr_align import better_pairs

VOCAB = {"the", "king", "grants", "unto", "great", "manor", "of", "roger",
         "by", "charter", "realm"}

# Shared 24+-letter-only prefix so align()'s fingerprint (first 24 letters,
# punctuation and spaces stripped) matches between old and new -- the typo
# that separates them sits after that window, the way a real OCR fix would.
PREFIX = "the king grants unto the great "
OLD_TYPO = PREFIX + "mnaor of roger by charter of the realm"
NEW_FIXED = PREFIX + "manor of roger by charter of the realm"


def _row(id_, slug, text):
    return {"id": id_, "slug": slug, "entry_text": text}


def test_a_real_word_fix_is_better_and_returned():
    rows = [_row(1, "e1", OLD_TYPO)]
    proposed = [{"entry_text": NEW_FIXED}]
    out, counts = better_pairs(rows, proposed, VOCAB)
    assert counts["better"] == 1
    assert counts["worse"] == counts["shorter"] == 0
    assert len(out) == 1
    assert out[0]["entry_id"] == 1
    assert out[0]["slug"] == "e1"
    assert out[0]["original_text"] == OLD_TYPO
    assert out[0]["new_text"] == NEW_FIXED
    assert out[0]["score_after"] > out[0]["score_before"]


def test_a_worse_reading_is_counted_but_not_returned():
    rows = [_row(1, "e1", NEW_FIXED)]     # corpus already has the clean text
    proposed = [{"entry_text": OLD_TYPO}]  # proposal introduces the typo
    out, counts = better_pairs(rows, proposed, VOCAB)
    assert counts["worse"] == 1
    assert counts["better"] == 0
    assert out == []


def test_an_unchanged_reading_counts_as_same_not_better():
    rows = [_row(1, "e1", NEW_FIXED)]
    proposed = [{"entry_text": NEW_FIXED}]
    out, counts = better_pairs(rows, proposed, VOCAB)
    assert counts["same"] == 1
    assert out == []


def test_a_shorter_reading_is_refused_even_when_its_ratio_scores_better():
    """The failure mode the guard exists for: deleting the second half of the
    sentence raises the vocabulary share because there is less of it to be
    wrong. This must be refused, not proposed."""
    truncated = PREFIX.strip()  # only the identical, error-free prefix survives
    rows = [_row(1, "e1", OLD_TYPO)]
    proposed = [{"entry_text": truncated}]
    assert len(truncated) < len(OLD_TYPO) * 0.98
    out, counts = better_pairs(rows, proposed, VOCAB)
    assert counts["shorter"] == 1
    assert counts["better"] == 0
    assert out == []


def test_texts_that_do_not_align_produce_nothing():
    """A change inside the first 24 letters breaks the fingerprint anchor, so
    the pair is never even compared -- align() must refuse to guess."""
    rows = [_row(1, "e1", "Notification to the archbishop of Armagh")]
    proposed = [{"entry_text": "Exemplification and confirmation of an exchange"}]
    out, counts = better_pairs(rows, proposed, VOCAB)
    assert counts["aligned"] == 0
    assert out == []


def test_an_empty_side_is_skipped_not_scored():
    rows = [_row(1, "e1", "")]
    proposed = [{"entry_text": ""}]
    out, counts = better_pairs(rows, proposed, VOCAB)
    assert out == []
    assert counts["better"] == counts["worse"] == counts["same"] == counts["shorter"] == 0


# ---------------------------------------------------------------------------
# the run-on guard
#
# The 98%-length guard catches a replacement that scores better by DELETING.
# Measured on the real corpus 2026-09-28, the same measure is gamed the other
# way too: 173 of the 855 survivors grow 2x or more, and 29 of them grow by
# running on into the act the corpus already holds as the NEXT entry. Folding
# one of those in makes the corpus hold that act twice -- once whole in its
# own entry, once as a tail inside its neighbour. The score rises for the
# same reason it rose on deletion: more real words arrive. Fidelity governs,
# and an entry that has absorbed its neighbour is not a better reading of
# that entry.

NEXT_ACT = ("To the bishop of Meath. Mandate to make order in the cause "
            "between Matthew Cromp and Hugh cardinal of St Mary's in Porticu, "
            "about the archdeaconry of Meath.")


def test_a_replacement_that_runs_on_into_the_next_entry_is_refused():
    rows = [_row(1, "e1", OLD_TYPO), _row(2, "e2", NEXT_ACT)]
    proposed = [{"entry_text": NEW_FIXED + " " + NEXT_ACT},
                {"entry_text": NEXT_ACT}]
    out, counts = better_pairs(rows, proposed, VOCAB)
    assert counts["ran_on"] == 1
    assert [r["entry_id"] for r in out] != [1]
    assert all(r["entry_id"] != 1 for r in out)


def test_a_genuine_completion_of_a_truncated_entry_is_still_accepted():
    """The guard must not cost the fold its most valuable repairs. A corpus
    entry that stops mid-sentence, completed by text that does NOT belong to
    the next entry, is exactly what the fold is for."""
    truncated = PREFIX + "mnaor of"
    completed = PREFIX + "manor of roger by charter of the realm"
    rows = [_row(1, "e1", truncated), _row(2, "e2", NEXT_ACT)]
    proposed = [{"entry_text": completed}, {"entry_text": NEXT_ACT}]
    out, counts = better_pairs(rows, proposed, VOCAB)
    assert counts["ran_on"] == 0
    assert counts["better"] == 1
    assert [r["entry_id"] for r in out] == [1]


def test_the_run_on_guard_ignores_a_next_entry_too_short_to_identify():
    """'The like.' and 'Teste ut supra.' are formulae that recur all over
    these calendars (CLAUDE.md decision 3). A neighbour that short cannot
    identify a run-on, so it must not be used to refuse one.

    The filler is built from VOCAB words on purpose: with a real formula
    ('The like.') the pair scores `same` rather than `better`, because the
    out-of-vocabulary word drags the share down, and the test would then be
    passing for a reason that has nothing to do with the guard."""
    rows = [_row(1, "e1", OLD_TYPO), _row(2, "e2", "The realm.")]
    proposed = [{"entry_text": NEW_FIXED + " The realm."},
                {"entry_text": "The realm."}]
    out, counts = better_pairs(rows, proposed, VOCAB)
    assert counts["ran_on"] == 0
    assert counts["better"] == 1


def test_the_last_entry_in_a_volume_has_no_next_entry_to_run_into():
    rows = [_row(1, "e1", OLD_TYPO)]
    proposed = [{"entry_text": NEW_FIXED}]
    out, counts = better_pairs(rows, proposed, VOCAB)
    assert counts["ran_on"] == 0
    assert counts["better"] == 1
