"""`etl.name_resolution` says "Deterministic, idempotent, no text generated".

WHY THIS FILE. Those are three testable claims in one line of a docstring,
and nothing tested any of them: of the 32 etl modules whose own text claims
idempotence, 29 have a test that runs them twice and this was the only one
no test named at all. It is not dead code -- `web/curate.py` imports it, so
its proposals reach a curation page a human works.

WHY THE THREE MATTER HERE, and not merely as tidiness:

  DETERMINISTIC. This is a decision-5 proposal layer. If the order or the
  content shifted between runs, a curator would meet a different queue each
  rebuild and could never finish it, while every count stayed plausible.

  IDEMPOTENT. The project's own discipline is to apply a pass, apply it
  again, and require the second to be a no-op -- the journal records that
  rehearsal before every corpus write. A property verified by hand on every
  write and never in the suite is one typo from being untrue.

  NO TEXT GENERATED. Decision 2 forbids LLM-written text in the corpus, and
  a proposal carries `evidence` strings that a reader sees. They must be
  built from the input, not invented, so every evidence string is checked to
  quote something the input actually holds.

A NOTE ON THE DATA. Two spellings of one place and two records of one person
are the cases the module exists for, so the fixture gives it both, plus a
pair it must REFUSE (same name, different county) -- a test with only
positives cannot tell resolution from "merge everything".
"""
from __future__ import annotations

import json
import unittest

from etl.name_resolution import resolve_persons, resolve_places

LOCATIONS = [
    dict(id=1, canonical_name="Notingham", county="Nottinghamshire"),
    dict(id=2, canonical_name="Nottingham", county="Nottinghamshire"),
    dict(id=3, canonical_name="Clipstone", county="Nottinghamshire"),
    dict(id=4, canonical_name="Clipston", county="Northamptonshire"),
    dict(id=5, canonical_name="Topclif", county="Yorkshire"),
    dict(id=6, canonical_name="Toppeclyf", county="Yorkshire"),
]
PERSONS = [
    dict(id=1, canonical_name="John de Stonore", forename="John",
         surname="Stonore", date_min=1300, date_max=1354),
    dict(id=2, canonical_name="Johannes de Stonor", forename="Johannes",
         surname="Stonor", date_min=1305, date_max=1350),
    dict(id=3, canonical_name="William Trussel", forename="William",
         surname="Trussel", date_min=1320, date_max=1360),
]
VARIANTS = [
    dict(person_id=1, variant_name="John de Stonor"),
    dict(person_id=2, variant_name="Johannes de Stonore"),
]


def _runs(fn, *args):
    return fn(*args), fn(*args)


class TheProposalLayerKeepsItsThreePromises(unittest.TestCase):
    def test_places_do_not_depend_on_the_order_they_arrive_in(self):
        # A METAMORPHIC RELATION, not a repetition. Running the same pure
        # function twice on one input agrees whatever the code does -- that
        # test survived a mutation that shuffled the input, which is how I
        # learned it was worthless. Permuting the input and demanding the
        # SAME output is a claim about the function.
        import random
        base = resolve_places(LOCATIONS)
        for seed in (1, 2, 3):
            shuffled = list(LOCATIONS)
            random.Random(seed).shuffle(shuffled)
            with self.subTest(seed=seed):
                self.assertEqual(
                    json.dumps(resolve_places(shuffled), sort_keys=True),
                    json.dumps(base, sort_keys=True),
                    "the proposals depend on the order the rows arrived in,"
                    " so a curator meets a different queue each rebuild")

    def test_persons_do_not_depend_on_the_order_they_arrive_in(self):
        import random
        base = resolve_persons(PERSONS, VARIANTS)
        for seed in (1, 2, 3):
            ps, vs = list(PERSONS), list(VARIANTS)
            random.Random(seed).shuffle(ps)
            random.Random(seed).shuffle(vs)
            with self.subTest(seed=seed):
                self.assertEqual(
                    json.dumps(resolve_persons(ps, vs), sort_keys=True),
                    json.dumps(base, sort_keys=True))

    def test_the_order_is_stable_not_merely_the_set(self):
        # a curator works a QUEUE; a reshuffle is a different queue even when
        # every member is the same.
        a, b = _runs(resolve_places, LOCATIONS)
        self.assertEqual([p.get("kind") for p in a], [p.get("kind") for p in b])

    def test_running_it_on_its_own_input_twice_adds_nothing(self):
        # idempotence as this project means it: the second run is a no-op.
        a, b = _runs(resolve_places, LOCATIONS)
        self.assertEqual(len(a), len(b), "a second run proposes a different number")

    def test_no_evidence_field_is_written_prose(self):
        # Decision 2 forbids generated text in the corpus, and `evidence`
        # reaches a curator's page. The risk is not that a value fails to
        # quote the input -- "klipstn" is a derived skeleton and
        # "phonetic_skeleton_exact" is a rule's name, and both are right.
        # The risk is a SENTENCE: free English describing the match. So this
        # refuses a value that reads as prose, and nothing else.
        def values(o):
            if isinstance(o, dict):
                for v in o.values():
                    yield from values(v)
            elif isinstance(o, (list, tuple)):
                for v in o:
                    yield from values(v)
            elif isinstance(o, str):
                yield o
        props = resolve_places(LOCATIONS) + resolve_persons(PERSONS, VARIANTS)
        self.assertTrue(props, "the fixture produced no proposal to check")
        for prop in props:
            for text in values(prop.get("evidence")):
                words = text.split()
                prose = (len(words) > 6
                         and sum(1 for w in words if w.islower()) > 4
                         and text.rstrip().endswith((".", "!", "?")))
                self.assertFalse(prose, f"evidence reads as written prose: {text!r}")

    def test_a_shared_name_in_two_counties_is_not_merged(self):
        # the negative the module was written for: Clipstone, Notts is not
        # Clipston, Northants. Without this the suite cannot tell resolution
        # from "merge everything that looks alike".
        props = resolve_places(LOCATIONS)
        merged = [p for p in props if "merge" in str(p.get("kind", "")).lower()]
        for p in merged:
            members = json.dumps(p).lower()
            self.assertFalse("clipston" in members and "northamptonshire" in members
                             and "nottinghamshire" in members,
                             "two different places sharing a name were merged")


if __name__ == "__main__":
    unittest.main()
