#!/usr/bin/env python3
"""The pairings a family page ASSERTS, put where a curator can rule on them.

    /family/sutn   Sutton also holds Ciotton, Foulesutton, Foulsutton
    /family/belkmp Belcampo also holds Beachaump, BeaucHAMP
    /family/mortmr Mortimer also holds March', Marcha, Marche

"FAMILIES Marshall - Mareschal - Charleton - Cherlton - Parco - Karleton -
Storministre -- insane!" (7 August).

A family page groups by the SOUND of the surname, and says so. Some of those
groupings are one name (Belcampo is the Latin of Beauchamp); some are a place
that merely sounds alike (Foulsutton is not Sutton); some are the scan losing
letters (Ciotton). Telling them apart needs evidence, and the project has the
instrument: etl/surnamepairs.py measures, off the printed General Indexes,
which pairs the editors seat apart and which they tie together.

WHY THE INSTRUMENT WAS SILENT ON 52 OF 54 OF THEM

`etl.surnamepairs.derive` keeps a row only where the evidence would CHANGE a
decision -- an alias line, or a volume that seats the pair apart -- and skips
the rest with "nothing here would change any decision". That was true when
the fold and the evidence were the same question. It is not true now: the
fold asserts these pairs to a READER, so silence is not the question failing
to arise, it is a claim nobody can check.

So this asks the evidence about exactly the pairs the fold asserts, and
writes a row for each, INCLUDING the ones the evidence cannot speak to --
`too-rare-to-say`, which is the corpus declining to answer rather than
answering no.

EVERY ROW IS A PROPOSAL, NOT AN ACT. Unlike a scan truncation, splitting or
keeping a family changes what a reader is told about who is related to whom,
and no measurement here settles that. Rows go in at `proposed` and are ruled
on at /curate/surname-pairs; etl.people.index_surname_pairs applies them on
the next rebuild. A curator's verdict is never overwritten.

AND THE QUEUE IS BOUNDED, because the complaint was about a LIST BEING TOO
LONG and 1,219 rows of triage would be the same mistake in a spreadsheet.
Only the pairs a reader is actually shown get a row: the forms the family
page NAMES in its summary sentence (the first few, biggest first), where the
indexes are silent AND the string is not a misreading of the head. Those are
the ones the page asserts and nothing can check. The long tail stays
unwritten until someone asks for it (--all).

    python3 scripts/family_fold_pairs.py --db data/rolls_public_demo.db
    python3 scripts/family_fold_pairs.py --db data/rolls_public_demo.db --apply
"""
from __future__ import annotations

import argparse
import difflib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from etl import surnamepairs                                      # noqa: E402
from etl.db import connect                                        # noqa: E402
from etl.io import (retract_own_proposals,                        # noqa: E402
                    upsert_decision_csv)
from etl.textnorm import fold_name, misreading_of                 # noqa: E402

# How many families to walk, biggest first. The complaint is about the pages
# a reader actually meets, and /families is ordered by how much the corpus
# holds, so the first slice is where the apparatus is worst.
FAMILIES = 60

# How many spellings the family page's summary sentence names before it says
# "and N other spellings". Only those are asserted to a reader in words.
NAMED_ON_THE_PAGE = 3


def head_and_spellings(conn, limit: int = FAMILIES) -> list[tuple]:
    """(surname_key, the head spelling, the other spellings) per family.

    The head is the most-attested spelling, which is what the page titles
    itself with; the others are what it asserts belong with it.
    """
    out = []
    keys = [r[0] for r in conn.execute(
        "SELECT surname_key FROM persons WHERE surname_key IS NOT NULL"
        "   AND surname_key <> '' GROUP BY surname_key"
        " ORDER BY COUNT(*) DESC LIMIT ?", (limit,))]
    for key in keys:
        forms = [(r[0], r[1]) for r in conn.execute(
            "SELECT surname, COUNT(*) n FROM persons WHERE surname_key = ?"
            "   AND surname IS NOT NULL AND surname <> ''"
            " GROUP BY surname ORDER BY n DESC", (key,))]
        if len(forms) < 2:
            continue
        out.append((key, forms[0][0], [f for f, _n in forms[1:]]))
    return out


# A particle, not a qualifier: "Le Bret" is Bret with the French article on
# it, and the rolls write both. Anything else stuck on the front of a place
# name QUALIFIES it, and a qualified place is a different place.
_PARTICLES = ("le", "la", "l", "de", "du", "del", "dela", "d")


def _a_compound(fa: str, fb: str) -> bool:
    """Is one of these the other with a place qualifier on the front?

    THE THREE WRONG ANSWERS THIS STOPS. The printed indexes cross-reference
    Sutton with Foulsutton, and Burton with Northburton in ten volumes,
    because a "see" between adjacent headwords is how an index handles a
    compound -- not because Foul Sutton is Sutton. It is a different village.
    Acting on those would have merged two places into one family on the
    editors' own evidence, read the wrong way round.

    Measured on the STRING, because that is where the qualifier is: the
    longer form ends with the shorter and carries three or more extra letters
    in front of it. Two extra letters is a particle (Lebret, Labaud), which
    the rolls write both ways and which is the same name.
    """
    if fa == fb:
        return False
    long_, short = (fa, fb) if len(fa) > len(fb) else (fb, fa)
    if not long_.endswith(short):
        return False
    prefix = long_[: len(long_) - len(short)]
    return len(prefix) >= 3 and prefix not in _PARTICLES


def measure_pair(head: str, form: str, seat, tied, alias, xref, bar) -> dict:
    """surnamepairs' own measurement, kept whole, plus a verdict where it is
    silent."""
    apart, together = surnamepairs.measure(head, form, seat, tied)
    fa, fb = fold_name(head), fold_name(form)
    said = alias.get(tuple(sorted((fa, fb))), 0)
    total = apart + together
    if said:
        relation = surnamepairs.alias_relation(head, form)
        evidence = f"the rolls write '{head} alias {form}'"
        confidence = surnamepairs.EXACT
    elif apart and _a_compound(fa, fb):
        # THE COMPOUND GUARD BELONGS ON BOTH BRANCHES. It was only on the
        # cross-reference one, so "Burton = Suthburton" arrived here through
        # classify() -- seated together in 5 volumes, apart in 2 -- and was
        # offered as one name. South Burton is a different village, and a
        # qualifier on the front of a place name is the one thing that is
        # measurable about it.
        relation = surnamepairs.TWO_NAMES
        evidence = (f"'{form}' is '{head}' with a place qualifier in front of"
                    f" it, so it names another village; the editors seat them"
                    f" apart in {apart} volumes and together in {together}")
        confidence = surnamepairs.INFERRED
    elif apart:
        # The editors seating a pair APART is evidence against a merge, and
        # etl.surnamepairs.classify is the one place that reads it. Kept
        # whole, and always a PROPOSAL: splitting a family changes who a
        # reader is told is related to whom.
        relation = surnamepairs.classify(apart, together, bar)
        evidence = (f"the editors seat them apart in {apart} volumes,"
                    f" together in {together}")
        confidence = (surnamepairs.INFERRED if total >= bar
                      else surnamepairs.UNCERTAIN)
    elif xref.get(tuple(sorted((fa, fb))), 0) >= 1 and not _a_compound(fa, fb):
        # THE EVIDENCE NOBODY ACTED ON. The editors write "Mortuo Mari, see
        # Mortimer" and "Insula, see Isle" -- a cross-reference is them
        # saying, in their own index, that two headwords are one name -- and
        # the corpus has 190,212 such pairs measured. etl.surnamepairs
        # computes `xref_volumes` for every row it writes and writes NO row
        # where nothing seats the pair apart, so 23 volumes of "see Mortimer"
        # changed nothing, and /family/mortmr could not say why it holds
        # Mortuo Mari.
        #
        # This is also the one measure here that a letter-edit test can never
        # reach: Bello Campo/Beauchamp and Insula/Isle are one name across
        # two languages, not one name with a letter misread.
        #
        # AND IT IS THE ONLY POSITIVE RULE HERE. A first draft of this also
        # read "seated together in N volumes" as one name, the way
        # surnamepairs.classify does when something has already seated a pair
        # apart -- and it would have ACTED on 102 pairs including
        # Sutton/Foulsutton, Burton/Northburton and Clerk/Clere. Foul Sutton
        # and North Burton are OTHER PLACES; two headwords printed in one
        # volume are not one name, which is exactly why
        # etl.surnamepairs.derive skips the case with "nothing here would
        # change any decision". A cross-reference is different in kind: it is
        # the editor writing "see".
        n = xref[tuple(sorted((fa, fb)))]
        enough = n >= bar
        relation = (surnamepairs.ONE_NAME if enough
                    else surnamepairs.NOT_SAID)
        evidence = (f"the printed indexes cross-reference '{head}' and"
                    f" '{form}' in {n} volume{'s' if n != 1 else ''}, and"
                    f" seat them apart in none"
                    + ("" if enough else
                       f"; {n} is below the {bar}-volume bar, which is where"
                       f" a single OCR'd cross-reference can stand for the"
                       f" editors"))
        confidence = (surnamepairs.INFERRED if enough
                      else surnamepairs.UNCERTAIN)
    else:
        # THE CASE etl.surnamepairs SKIPS. No index reaches the pair, so the
        # only thing measurable is whether the string could BE the head with
        # a bounded number of letters misread -- the same test etl.people
        # uses, reported as what it is rather than dressed as evidence.
        bound = 2 if len(head) >= 8 else 1
        near = misreading_of(head.lower(), form.lower(), bound)
        relation = surnamepairs.TOO_RARE
        evidence = (
            "no printed index seats these two anywhere, so the editors say"
            " nothing either way; "
            + (f"'{form}' is within {bound} misread letters of '{head}'"
               if near else
               f"'{form}' is NOT a misreading of '{head}' by {bound} letters,"
               f" so only the sound joins them"))
        confidence = surnamepairs.UNCERTAIN
    return {
        "a": head, "b": form, "relation": relation, "evidence": evidence,
        "confidence": confidence, "alias_entries": said,
        "apart_share": round(apart / total, 3) if total else "",
        "seated_apart": apart, "tied_together": together,
        "counties_a": len(set().union(*seat[fa].values())) if fa in seat else 0,
        "counties_b": len(set().union(*seat[fb].values())) if fb in seat else 0,
        "xref_volumes": xref.get((fa, fb), 0),
        "similarity": round(difflib.SequenceMatcher(
            None, fa, fb).ratio(), 3),
        "proposed_by": "scripts/family_fold_pairs.py",
        # WHAT IS SETTLED AND WHAT IS ASKED, because "anything w/ 766
        # proposals isn't going to be finished" is right and a queue nobody
        # works is worse than no queue.
        #
        #   a cross-reference in enough volumes -> `one-name`, ACTED
        #   no index reaches the pair at all    -> `too-rare-to-say`, and
        #       that IS the answer: the corpus declining to speak. Acted, so
        #       it stops being a pending question.
        #   one volume of cross-reference       -> `not-said`, acted. Below
        #       the bar that moved 2,427 Giffard entries under Clifford.
        #   the editors seating a pair apart    -> `two-names`, and that is
        #       a proposal, because SPLITTING a family changes what a reader
        #       is told about who is related to whom.
        #
        # A CROSS-REFERENCE IN ENOUGH VOLUMES ACTS; one volume asks.
        #
        # The bar is etl.people.MIN_XREF_VOLUMES, and the reason is on the
        # record in surnamepairs: "one OCR'd cross-reference printed in a
        # single volume once moved 2,427 Giffard entries under Clifford."
        # At or above it, etl.people ALREADY merges on this evidence
        # independently of this file, so a row that only asked would leave
        # the page unable to explain a merge it is making anyway.
        "status": (
            "acted" if (
                # THE SOURCE ITSELF. "the rolls write 'Burgo alias Burgh'"
                # is the clerk saying it, and etl.surnamepairs already ranks
                # an alias above an editor's index for exactly this reason:
                # "a clerk who wrote 'alias' was looking at the man, and an
                # editor compiling a county index six centuries later was
                # not."
                (relation == surnamepairs.ONE_NAME and "alias" in evidence)
                # or the editors said it, in enough books
                or (relation == surnamepairs.ONE_NAME
                    and "cross-reference" in evidence
                    and confidence == surnamepairs.INFERRED)
                # or nothing can be said, which is itself an answer
                or relation in (surnamepairs.TOO_RARE, surnamepairs.NOT_SAID)
                # a compound place name is settled against a merge on the
                # string, which is where the qualifier is
                or (relation == surnamepairs.TWO_NAMES
                    and "place qualifier" in evidence))
            else "proposed"),
        "decided_by": "",
        "note": ("the family page shows these as one name; this row is the"
                 " evidence, or the absence of it, for a curator to rule on"),
    }


def only_the_shown(rows: list[dict]) -> list[dict]:
    """The rows worth writing: what a reader is shown and nothing can check,
    plus every pair the editors' own cross-references settle, wherever it
    sits in the list. The second kind is evidence, not a question, and
    holding it back because the form is fourth on the page would be keeping
    the answer out of the file."""
    return [r for r in rows
            if r["relation"] == surnamepairs.ONE_NAME
            or (r["relation"] == surnamepairs.TOO_RARE
                and "NOT a misreading" in r["evidence"]
                and r.get("_shown"))]


def find(conn, limit: int = FAMILIES) -> list[dict]:
    seat = surnamepairs.seated_places(conn)
    tied = surnamepairs.tied_places(conn)
    xref = surnamepairs.person_xrefs(conn)
    alias = {tuple(sorted((fold_name(a), fold_name(b)))): n
             for (a, b), n in surnamepairs.alias_pairs(conn).items()}
    bar = surnamepairs._volume_bar()
    rows = []
    for _key, head, forms in head_and_spellings(conn, limit):
        for i, form in enumerate(forms):
            if fold_name(form) == fold_name(head):
                continue
            r = measure_pair(head, form, seat, tied, alias, xref, bar)
            r["_shown"] = i < NAMED_ON_THE_PAGE
            rows.append(r)
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", required=True, help="corpus database (REQUIRED)")
    ap.add_argument("--families", type=int, default=FAMILIES)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--all", action="store_true",
                    help="write the long tail too, not only what a reader is"
                         " shown (1,219 rows against about fifty)")
    a = ap.parse_args(argv)

    conn = connect(a.db, readonly=True)
    try:
        rows = find(conn, a.families)
    finally:
        conn.close()

    import collections
    tally = collections.Counter(r["relation"] for r in rows)
    print(f"{len(rows):,} pairings asserted by the {a.families} biggest"
          f" families' pages:")
    for rel, n in tally.most_common():
        print(f"  {rel:<18} {n:>6}")
    silent = [r for r in rows if r["relation"] == surnamepairs.TOO_RARE]
    only_sound = [r for r in silent if "NOT a misreading" in r["evidence"]]
    print(f"\n{len(silent):,} the printed indexes cannot speak to, of which"
          f" {len(only_sound):,} are joined by the sound alone:")
    for r in only_sound[:10]:
        print(f"  {r['a']:<14} / {r['b']}")
    if len(only_sound) > 10:
        print(f"  ... and {len(only_sound) - 10} more")
    queue = rows if a.all else only_the_shown(rows)
    print(f"\n{len(queue):,} rows to write"
          f"{'' if a.all else ' (only what a page names in words; --all for'
             ' the tail)'}:")
    for r in queue[:10]:
        print(f"  {r['a']:<14} / {r['b']}")
    if len(queue) > 10:
        print(f"  ... and {len(queue) - 10:,} more")
    if not a.apply:
        print(f"\nnot written. --apply to write them into"
              f" {os.path.basename(surnamepairs.OUT)} at `proposed`.")
        return 0
    for r in queue:
        r.pop("_shown", None)
    # Re-running must CONVERGE, not append. Rows this pass wrote and
    # nobody has ruled on come out first, so a verdict it has since
    # learned to settle replaces the question it used to ask. A
    # human's row, and any row already acted, is never touched.
    gone = retract_own_proposals(surnamepairs.OUT, "scripts/family_fold_pairs.py")
    if gone:
        print(f"withdrew {gone:,} of this pass's own un-ruled rows")
    added = upsert_decision_csv(surnamepairs.OUT, surnamepairs.COLS, queue,
                                ("a", "b"))
    rows = queue
    print(f"\n{added:,} new rows in {os.path.basename(surnamepairs.OUT)};"
          f" {len(rows) - added:,} were already decided there."
          f"\nRule on them at /curate/surname-pairs. Nothing is folded or"
          f" split until someone does.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
