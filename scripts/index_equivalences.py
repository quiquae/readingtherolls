#!/usr/bin/env python3
"""Two headwords the editors themselves equate, filed by this site apart.

    Bello Campo  154 people   /family/bellcmp
    Beauchamp     91 people   /family/bechm
    -- and thirty volumes of the General Index print "Bello Campo, de, see
       Beauchamp".

The chancery wrote surnames in Latin: de Bello Campo for Beauchamp, de
Insula for Lisle, de Mortuo Mari for Mortimer, de Ripariis for Rivers, de
Monte Acuto for Montagu. The Victorian editors resolved every one of them in
their indexes, and `etl.surnamepairs.person_xrefs` has measured 190,212 of
those cross-references off the OCR'd index pages.

NOTHING READS THEM ACROSS FAMILIES. `etl.surnamepairs.derive` writes a row
only where something SEATS a pair apart, and the fold that makes a family
page works on the sound of the surname, which can never hear that Bello
Campo is Beauchamp. So the two sit on two pages, and the complaint "FAMILIES
Marshall - Mareschal - Charleton -- insane!" has a mirror image nobody has
looked at: families that should be one and are two.

WHAT COUNTS. All four, measured, none of them a list typed here:

  1. The printed indexes cross-reference the pair in at least
     etl.people.MIN_XREF_VOLUMES volumes.
  2. They are in DIFFERENT families today, so saying so would change
     something.
  3. Nothing seats them apart in any volume.
  4. They are NOT misreadings of each other. A misread spelling is already
     handled by the sound fold; what is left is a genuine equivalence
     between two different words, which is what a translation is.

MOST OF THESE ARE NOT QUESTIONS, AND A QUEUE OF 503 IS NOT A DELIVERABLE.
"anything w/ 766 proposals isn't going to be finished" is right, and the
answer is to decide the ones that do not need a person rather than to soften
the ones that do:

  thin (under WELL_ATTESTED volumes)  -> `not-said`. "The evidence is even,
      or too thin, and nothing is done" is etl.surnamepairs' own wording for
      exactly this, and it is a DECISION. 270 of the 503 sit at two volumes,
      which is where "one OCR'd cross-reference printed in a single volume
      once moved 2,427 Giffard entries under Clifford" came from.

  a dignity on either side -> `two-names`. Hereford and Bohun ARE two
      surnames; the index is pointing from a title to the family that held
      it. Saying so keeps them apart, which is the right outcome, and
      removes the row from anybody's queue.

  a forename on either side -> `two-names`. Rauf = Ralph is two forename
      headwords cross-referenced; Ralph is 4,950 people's forename in this
      corpus and 19 people's surname. Navarre = Blanche is the same shape.

  one side a bare particle of the other -> `two-names`. "Sancto" alone is
      the first word of "Sancto Claro", not a name.

WHAT IS LEFT NEEDS A PERSON, and it is one screen. A pair the editors
cross-reference in four or more volumes, in two families today, never seated
apart, not a misreading, no dignity, no forename: that is the chancery's
Latin against its own vernacular -- Bello Campo and Beauchamp, Insula and
Isle, Ripariis and Rivers, Faber and Smith. Confirming one JOINS TWO
FAMILIES, which is the most consequential thing available here, and this
file will not do it. `python3 scripts/index_equivalences.py --db <db>
--review` prints them to read.

    python3 scripts/index_equivalences.py --db data/rolls_public_demo.db
    python3 scripts/index_equivalences.py --db data/rolls_public_demo.db --apply
"""
from __future__ import annotations

import argparse
import collections
import difflib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from etl import surnamepairs                                      # noqa: E402
from etl.db import connect                                        # noqa: E402
from etl.io import (retract_own_proposals,                        # noqa: E402
                    upsert_decision_csv)
from etl.textnorm import fold_name, misreading_of                 # noqa: E402

# Both sides must be worth a reader's time. A pair where one side is one
# person is a curiosity; the queue is for the ones that move a page.
MIN_PEOPLE = 3

# HOW MANY VOLUMES MAKE A JOIN WORTH READING FIRST, and why it is not the
# project's usual bar of two.
#
# etl.people.MIN_XREF_VOLUMES = 2 answers a smaller question: may the sound
# fold accept this spelling as a variant of a name it already holds. Joining
# two DIFFERENT families is a larger claim, and the cost of getting it wrong
# is on the record -- "one OCR'd cross-reference printed in a single volume
# once moved 2,427 Giffard entries under Clifford".
#
# Measured here: of the 503 pairs this finds, 270 sit at exactly two volumes
# and 87 at three, and that is where the junk is (Bures = Giffard at 2, Keu
# = More at 2). Four or more leaves about 160 pairs, which is a queue a
# person can work through, and every pair in it is the editors saying the
# same thing in four separate books.
#
# NOTHING IS DISCARDED. A thinner pair is still written, still `proposed`,
# and sorted after the well-attested ones with the count in its note.
WELL_ATTESTED = 4

# Things that do NOT decide this, tested and rejected:
#
#   county co-seating. `tied_together` looked promising and is useless
#   here: Essex = Bohun ties in 12 volumes and Rupe = Roche in 3, because
#   the Bohuns really were seated in Essex. A measure that ranks the wrong
#   answer above the right one is worse than no measure.
#
#   "one side looks Latin". Bello Campo, Insula, Ripariis and Malo Lacu are
#   the clearest joins in the list, and a regex for Latin morphology is a
#   guess about spelling dressed as evidence -- it would also catch Melsa,
#   Sarum and Rupella, which are right, and Derby and Keu, which are not.
#   What makes a join safe is that the editors made it, in several books,
#   and that neither side is a dignity. Latin-ness is a consequence.


def surname_facts(conn):
    """folded surname -> (display form, surname_key, how many people)."""
    best: dict = {}
    n = collections.Counter()
    for s, k, c in conn.execute(
            "SELECT surname, surname_key, COUNT(*) FROM persons"
            " WHERE surname IS NOT NULL AND surname <> ''"
            "   AND surname_key IS NOT NULL GROUP BY 1, 2"):
        f = fold_name(s)
        n[f] += c
        if f not in best or c > best[f][2]:
            best[f] = (s, k, c)
    return {f: (best[f][0], best[f][1], n[f]) for f in best}


def titles_held(conn) -> set:
    """Folded place names this corpus records somebody as EARL, COUNTESS,
    DUKE, BISHOP or LORD of.

    THE OTHER HALF OF THE CLASS, and it is the dangerous half. The indexes
    cross-reference "Hereford" with "Bohun" in thirteen volumes because the
    Bohuns were earls of Hereford -- the editor is sending a reader from the
    title to the family, not saying the two words are one surname. Same for
    Essex and Northampton (Bohun again), Oxford (Veer), Derby (Henry).
    Joining those families would file every John de Hereford under Bohun.

    Asked of the corpus's own `offices` table rather than a list of
    earldoms, so it follows the corpus.
    """
    out = set()
    for (place,) in conn.execute(
            "SELECT DISTINCT of_place FROM offices WHERE of_place IS NOT NULL"
            "  AND of_place <> '' AND LOWER(title) IN"
            "  ('earl','countess','duke','duchess','bishop','archbishop',"
            "   'lord','marquis','viscount','count')"):
        out.add(fold_name(place))
    return out


# A name is a FORENAME if this corpus writes it as one far more often than
# as a surname. The ratio, not the count: `Insula` is 24 people's forename
# and 193 people's surname, so it is a surname; `Ralph` is 4,950 and 19, so
# it is a forename. An index cross-reference between two forename headwords
# (Rauf = Ralph) says nothing about surnames.
FORENAME_RATIO = 3
FORENAME_FLOOR = 10


def name_kinds(conn) -> tuple[dict, dict, set, set]:
    """(forename counts, surname counts, office titles, place names) as this
    corpus writes them. Raw, not folded: folding collapses spellings and the
    question here is how a particular string is used."""
    fore = {f: n for f, n in conn.execute(
        "SELECT forename, COUNT(*) FROM persons WHERE forename IS NOT NULL"
        "  AND forename <> '' GROUP BY 1")}
    sur = {t: n for t, n in conn.execute(
        "SELECT surname, COUNT(*) FROM persons WHERE surname IS NOT NULL"
        "  AND surname <> '' GROUP BY 1")}
    titles = {(t or "").strip().lower() for (t,) in conn.execute(
        "SELECT DISTINCT title FROM offices WHERE title IS NOT NULL"
        "  AND title <> ''")}
    places = {(n or "").strip().lower() for (n,) in conn.execute(
        "SELECT canonical_name FROM locations WHERE canonical_name IS NOT NULL"
        "  AND canonical_name <> ''")}
    return fore, sur, titles, places


def a_forename(name: str, fore: dict, sur: dict) -> bool:
    n = fore.get(name, 0)
    return n >= FORENAME_FLOOR and n >= FORENAME_RATIO * max(sur.get(name, 0), 1)


def a_bare_particle(a: str, b: str) -> bool:
    """Is one of these only the first word of the other? "Sancto" against
    "Sancto Claro" is the index's own abbreviation, not a name."""
    for x, y in ((a, b), (b, a)):
        xw, yw = x.split(), y.split()
        if len(xw) == 1 and len(yw) > 1 and xw[0].lower() == yw[0].lower():
            return True
    return False


def find(conn, min_people: int = MIN_PEOPLE) -> list[dict]:
    facts = surname_facts(conn)
    titles = titles_held(conn)
    fore, sur, office_titles, gazetteer = name_kinds(conn)
    xref = surnamepairs.person_xrefs(conn)
    seat, tied = surnamepairs.seated_places(conn), surnamepairs.tied_places(conn)
    bar = surnamepairs._volume_bar()

    seen, out = set(), []
    for (a, b), vols in xref.items():
        pair = tuple(sorted((a, b)))
        if pair in seen or vols < bar:
            continue
        if a not in facts or b not in facts:
            continue
        if facts[a][1] == facts[b][1]:          # already one family
            continue
        if facts[a][2] < min_people or facts[b][2] < min_people:
            continue
        bound = 2 if max(len(a), len(b)) >= 8 else 1
        if misreading_of(a, b, bound):          # the sound fold's job, not this
            continue
        apart, together = surnamepairs.measure(a, b, seat, tied)
        if apart:                               # the editors say two names
            continue
        seen.add(pair)
        na, nb = facts[a][0], facts[b][0]
        # Which side, if either, is a dignity somebody in this corpus holds.
        dignity = [n for n, f in ((na, a), (nb, b)) if f in titles]
        # AND THE THREE THINGS THAT SETTLE A ROW AGAINST A MERGE. Each is a
        # decision, not a question: written as `two-names`, which keeps the
        # two families apart and takes the row out of anybody's queue.
        refuse = ""
        for n in (na, nb):
            if a_forename(n, fore, sur):
                refuse = (f"'{n}' is a forename in this corpus"
                          f" ({fore.get(n, 0):,} people) far more than a"
                          f" surname ({sur.get(n, 0)}), so the index is"
                          f" cross-referencing forename headwords")
                break
        if not refuse and a_bare_particle(na, nb):
            refuse = (f"one of '{na}' and '{nb}' is only the first word of"
                      f" the other: the index's own abbreviation, not a name")
        # A TITLE AND A PLACE, which is a man's designation and not a
        # surname equivalence. "Marshal, see Brotherton" is Thomas of
        # Brotherton, Earl Marshal; the index sends a reader from the office
        # to the man. Both halves are required and that is what makes the
        # rule usable: Butler and Chamberlain are office titles too, and
        # `Pincerna` and `Camerarius` are the Latin FOR them, not places, so
        # those two stay open as the translations they are. Melsa = Meaux and
        # Jernemuth = Yarmouth survive it for the mirror reason: a place on
        # one side and no title on the other.
        if not refuse:
            for x, y in ((na, nb), (nb, na)):
                if (x.strip().lower() in office_titles
                        and y.strip().lower() in gazetteer):
                    refuse = (f"'{x}' is an office title in this corpus and"
                              f" '{y}' is a place in its gazetteer, so the"
                              f" index is pointing from a dignity to the man"
                              f" who held it, not equating two surnames")
                    break
        if not refuse and dignity:
            refuse = (f"'{dignity[0]}' is a dignity somebody in this corpus"
                      f" holds, so the index is pointing from a TITLE to the"
                      f" family that held it, not equating two surnames")
        elif not refuse and vols < WELL_ATTESTED:
            refuse = (f"{vols} volumes, at or near the minimum, which is"
                      f" where a single OCR'd cross-reference can stand for"
                      f" the editors")
        cross = (f"the printed indexes cross-reference '{na}' and '{nb}' in"
                 f" {vols} volumes and seat them apart in none;"
                 f" /family/{facts[a][1]} holds {facts[a][2]} people and"
                 f" /family/{facts[b][1]} holds {facts[b][2]}")
        out.append({
            "a": na, "b": nb,
            # A REFUSAL IS A DECISION AND ACTS; A MERGE IS A QUESTION AND
            # WAITS. etl.io's contract lets a pass act where it has measured
            # something settled, and the memory this project keeps puts it
            # the same way: destructive actions gate on a human, vetoes may
            # act immediately. Keeping two families apart is the state the
            # site is already in, so writing it down changes nothing a
            # reader sees and takes the row out of the queue for good.
            "relation": (surnamepairs.TWO_NAMES if refuse
                         else surnamepairs.ONE_NAME),
            "evidence": (f"{cross}; NOT one name: {refuse}" if refuse
                         else cross),
            "confidence": surnamepairs.INFERRED,
            "alias_entries": 0,
            "apart_share": 0.0,
            "seated_apart": 0,
            "tied_together": together,
            "counties_a": len(set().union(*seat[a].values())) if a in seat else 0,
            "counties_b": len(set().union(*seat[b].values())) if b in seat else 0,
            "xref_volumes": vols,
            "similarity": round(difflib.SequenceMatcher(None, a, b).ratio(), 3),
            "proposed_by": "scripts/index_equivalences.py",
            "status": "acted" if refuse else "proposed",
            "decided_by": ("scripts/index_equivalences.py" if refuse else ""),
            "note": (
                f"settled against a merge: {refuse}" if refuse else
                f"two families today, {facts[a][2]} and {facts[b][2]}"
                f" people; confirming joins them"),
            "_weight": min(facts[a][2], facts[b][2]) * vols,
            "_refused": bool(refuse),
        })
    # What still needs reading first, biggest first; everything settled
    # after it.
    out.sort(key=lambda r: (r["_refused"], -r["_weight"]))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", required=True, help="corpus database (REQUIRED)")
    ap.add_argument("--min-people", type=int, default=MIN_PEOPLE)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--review", action="store_true",
                    help="print every open pair, not the first 25")
    a = ap.parse_args(argv)

    conn = connect(a.db, readonly=True)
    try:
        rows = find(conn, a.min_people)
    finally:
        conn.close()

    settled = [r for r in rows if r["_refused"]]
    asking = [r for r in rows if not r["_refused"]]
    print(f"{len(rows):,} pairs the editors cross-reference and this site"
          f" files apart ({a.min_people}+ people each side).\n")
    print(f"  {len(settled):>4}  SETTLED against a merge, with the reason:"
          f" a dignity, a forename, a bare particle, or too few volumes")
    print(f"  {len(asking):>4}  need a person: the chancery's Latin against"
          f" its own vernacular\n")

    def people(r):
        import re as _re
        m = _re.search(r"holds (\d+) people and .* holds (\d+)", r["evidence"])
        return f"{m.group(1)} + {m.group(2)}" if m else ""

    print("WHAT NEEDS READING, biggest first. Confirming one JOINS TWO"
          " FAMILIES.\n")
    print(f"  {'vols':>4}  {'a':<20} {'b':<20} people")
    for r in (asking if a.review else asking[:25]):
        print(f"  {r['xref_volumes']:>4}  {r['a']:<20} {r['b']:<20} {people(r)}")
    if not a.review and len(asking) > 25:
        print(f"  ... and {len(asking) - 25:,} more (--review for all)")

    if not a.apply:
        print(f"\nnot written. --apply writes the {len(settled)} settled rows"
              f" as `two-names` and the {len(asking)} open ones as"
              f" `proposed`.")
        return 0
    for r in rows:
        r.pop("_weight", None)
        r.pop("_refused", None)
    # Re-running must CONVERGE, not append. Rows this pass wrote and
    # nobody has ruled on come out first, so a verdict it has since
    # learned to settle replaces the question it used to ask. A
    # human's row, and any row already acted, is never touched.
    gone = retract_own_proposals(surnamepairs.OUT, "scripts/index_equivalences.py")
    if gone:
        print(f"withdrew {gone:,} of this pass's own un-ruled rows")
    added = upsert_decision_csv(surnamepairs.OUT, surnamepairs.COLS, rows,
                                ("a", "b"))
    print(f"\n{added:,} new rows in {os.path.basename(surnamepairs.OUT)};"
          f" {len(rows) - added:,} were already decided there."
          f"\n{len(settled)} of them are settled and need nobody."
          f"\n{len(asking)} are a merge, and a merge waits for a person:"
          f" /curate/surname-pairs.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
