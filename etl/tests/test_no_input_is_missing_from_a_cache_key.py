"""Every input a cached reader depends on must appear in its key.

THE INCIDENT. `tsv_path` named a leaf's Tesseract cache
`<identifier>_leaf<n>.tsv` and took no account of the MODEL. On 19 November
a volume re-read with the fine-tuned `rolls` model produced a file
byte-identical to September's `eng` proposal -- sha256 c61242d487201070...
both ways, 431 entries both ways -- because 784 cached TSVs were read back
and the new model never saw a pixel. Measured that way a model that cuts
character error from 2.104% to 0.758% looks like NO CHANGE AT ALL.

THE CLASS HAS A NAME, in three industries' words. An "unkeyed input"
(PortSwigger, on cache poisoning: components of a request not in the cache
key); a "false cache hit" (Bazel: "A normal cache miss only costs time. A
false cache hit is worse, because it reuses the wrong bytes"); an undeclared
task input (Gradle: "With cacheable tasks incorrect results are stored
permanently, and can come back to haunt you later"). All three state the
same asymmetry, which is the design rule here: LEAVING AN INPUT OUT CORRUPTS
RESULTS; PUTTING A NEEDLESS ONE IN ONLY COSTS HIT RATE.

THE PROPERTY IS SOUNDNESS, NOT INJECTIVITY. `key(x) == key(y)` must imply
`f(x) == f(y)`. Plain injectivity would forbid legitimate normalisation --
two spellings of one model name may share a key.

WHY A HAND-WRITTEN TWO-CASE TEST IS NOT ENOUGH, and this loops over the
signature instead: a test naming `eng` and `rolls` keeps passing on the day
a fifth parameter is added and left out of the key. The loop fails that day.

A NOTE FOR WHOEVER ADDS ONE. If a new parameter genuinely must not affect
the path, name it in UNKEYED below with the reason. Silence is the bug.
"""
from __future__ import annotations

import inspect
import unittest

from etl.aalt.ocr_tesseract import tsv_path

# Parameters that legitimately do not change the file a reader lands on.
# cache_dir names WHERE the tree lives, not WHICH reading is in it.
UNKEYED = {"cache_dir"}

# A value for each parameter, and a DIFFERENT value for each, so the loop can
# vary one at a time.
A = dict(identifier="vol", leaf=7, cache_dir="/c", lang="eng")
B = dict(identifier="other", leaf=8, cache_dir="/d", lang="rolls")


class NoInputIsMissingFromACacheKey(unittest.TestCase):
    def test_every_parameter_is_either_keyed_or_declared_unkeyed(self):
        params = [p for p in inspect.signature(tsv_path).parameters]
        for p in params:
            self.assertIn(p, A, f"the test does not know a value for {p!r};"
                                f" add one, and decide whether it is keyed")

    def test_changing_any_keyed_input_changes_the_path(self):
        base = tsv_path(**A)
        for p in inspect.signature(tsv_path).parameters:
            if p in UNKEYED:
                continue
            with self.subTest(parameter=p):
                other = dict(A, **{p: B[p]})
                self.assertNotEqual(
                    tsv_path(**other), base,
                    f"{p!r} does not reach the cache key: two different"
                    f" values give one file, so a reader gets the wrong"
                    f" bytes rather than a miss")

    def test_an_unkeyed_parameter_is_declared_not_merely_absent(self):
        # the asymmetry: a needless input costs hit rate, a missing one
        # corrupts. So anything NOT in the key must be named on purpose.
        for p in UNKEYED:
            self.assertIn(p, inspect.signature(tsv_path).parameters,
                          f"{p!r} is declared unkeyed but is not a parameter")

    def test_the_incident_itself(self):
        # the assertion that would have failed on 19 November
        self.assertNotEqual(tsv_path("vol", 7, "/c", "eng"),
                            tsv_path("vol", 7, "/c", "rolls"))

    def test_the_key_is_sound_not_merely_injective(self):
        # equal keys must mean equal readings: the same model twice is one
        # file, and that is correct, not a collision.
        self.assertEqual(tsv_path("vol", 7, "/c", "eng"),
                         tsv_path("vol", 7, "/c", "eng"))


if __name__ == "__main__":
    unittest.main()
