"""Resolve every entry's written place to a place in the gazetteer.

The original build read a place off each entry and, in the same pass, created
the location rows it needed. The OCR ingest does not: it stores the marginal
place as written (`raw_location_text`) and stops. So 390,000 entries carried a
place on the page and no place in the database, which is invisible until you
notice that a place page saying "195,322 entries" lists a few hundred, or that
the map is drawn from a corpus that is one part in four hundred of the whole.

This is the resolution pass on its own, over whatever the corpus now holds:
same normalisation, same gazetteer, same variant records, and it can be re-run
after any ingest. It never invents a place. An entry whose written place
cannot be normalised keeps its raw text and no link, which is what the entry
page already knows how to show.

    python3 -m etl.placelink data/rolls.db            # report only
    python3 -m etl.placelink data/rolls.db --apply

`--relink` repairs one link this pass made wrongly, by hand and on the
evidence of the scans. The pass follows the variant record a written place
has, and a variant record can point at a place it does not spell: `Yer`
pointed at Wye (Kent), so all 7 entries reading `Yer` were linked there, and
when `etl.collapsedday --places` gave `patent-ia_calendarpatentr01britgoog-
01278` the reading its page has in printed order, `Yer`, it followed the same
link and moved a right act from York to Kent (2026-10-07). The 830 cached
leaves of that volume (CPR 1327-30, where all 7 entries were read) hold two
`Yer` tokens, on leaves 163 and 333, and both print `York.` on the scan. The
fault is the link, so the repair is the link: the variant
row and every entry linked through it move together, every original on disk
first, in their own ledger, and come back out with `--revert`.

    python3 -m etl.placelink <db> --relink Yer --to 9 --because "..."
    python3 -m etl.placelink <db> --relink Yer --to 9 --because "..." --apply
    python3 -m etl.placelink <db> --revert

`--write-place` writes the place a relink needs when the corpus has none.
`Pontoise` was linked to Montrose (Scotland), because `misreading_of
('pontoise', 'montrose', 2)` is true and no location row was Pontoise; all 18
entries reading it sit beside `Pontoise.` on their scans (CPR 1307-13, June
and July 1313), and the editors' indexes print `Pontoise, letters patent
dated at` and `Pontoise [Seine-et-Oise, France]`. `--relink` deliberately
never creates a place, and a cell ledger cannot hold an insert, so this
writes ONE location row from the index headword, its point read from an
authority (`wikidata:Q<id>`), the whole row on disk first in its own ledger,
and `--revert-places` deletes it again once nothing links to it.

    python3 -m etl.placelink <db> --write-place Pontoise --county France \\
        --at 49.050833333333,2.1008333333333 --source wikidata:Q201352 \\
        --because "<where the editors' index prints it>" [--apply]
    python3 -m etl.placelink <db> --revert-places

A reading can also be linked NOWHERE, and then neither of those reached it.
Three acts of April 1331 read `Pont Ste`, which is Tesseract keeping the
first of two margin lines: leaves 116 and 123 of `calendarpatentr05offigoog`
and 124 of its second copy print `Pont Ste.` over `Maxence.`, and the index
prints `Pont Ste. Maxence, in France, letters patent dated at, 103, 110,
122.` No variant row carries `Pont Ste`, so `--relink` refused it ("0 variant
rows"), and no entry reads the index's name, so `--write-place` refused that
("no entry reads it", 2026-10-08). `--write-place NAME --reading READING`
writes the index's name for the reading the margin gives, and `--relink`
of a reading no variant row carries links exactly the entries reading it
that are linked nowhere, with no variant row minted, and puts them back
to nowhere on `--revert`:

    python3 -m etl.placelink <db> --write-place "Pont Ste. Maxence" \\
        --reading "Pont Ste" --county France --at 49.301111111111,2.6036111111111 \\
        --source wikidata:Q1336775 --because "<the index>" --apply
    python3 -m etl.placelink <db> --relink "Pont Ste" --to <its id> \\
        --because "<the scans>" --apply

A relink from nowhere moves a reading WHOLE, and a reading is not always one
place. Five entries read `Ashbourn-in- the-Peak`, linked nowhere: on leaves
348 and 347 of `calendarofclose02grea` and its second copy two of them sit
beside `Ashbourn-in- / the-Peak.`, and the second copy's `-01952` is six
acts in one entry, opening beside `Aug. 27. Kingscliffe.`, which linked
would put a request to the abbot of Leicester on Ashbourne's page
(2026-10-10). `--only SLUG`, repeatable, moves only the entries it names,
each of which must read exactly the reading and be linked nowhere or
already at `--to`, and names every other entry it leaves:

    python3 -m etl.placelink <db> --relink "Ashbourn-in- the-Peak" \\
        --to 3800 --only <slug> --only <slug> --because "<the scans>" --apply

And what `--only` leaves, `--apply` records (`LEFT_LEDGER`, one row per
entry, `--left-ledger` for a rehearsal's): the link pass decides an entry it
has no record of, and given 3800 a point it folded the reading into it and
linked all five, `-01952` among them (the review of 2026-10-24, F2). It now
leaves each recorded entry nowhere while it reads what it was left under.
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import shlex
import sqlite3
import sys
from collections import Counter, defaultdict

from etl.db import connect as db_connect
from etl.locations import Gazetteer, attested_spelling, normalize_location
from etl.textnorm import fold_name, misreading_of, slugify

BATCH = 20000
# A written place the gazetteer does not know needs this many entries before
# it is admitted as a place of its own. Frequency alone can never make a name
# TRUSTED, because a systematic misreading repeats thousands of times: it only
# decides whether an unrecognised name is worth a page at all.
MIN_TO_STAND_ALONE = 8
# How much better attested the right spelling has to be before a near-identical
# one is treated as a misreading of it rather than a place of its own.
MISREADING_RARITY = 5
VOWELS = set("aeiouy")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# `--relink`'s own cell ledger. `etl.refile.LATER_LEDGERS` names it too,
# because a relink can write over a link `etl.collapsedday --places` wrote.
RELINK_LEDGER = os.path.join(ROOT, "data", "aalt", "place_relinks.csv")
RELINKER = "etl.placelink --relink"
RELINK_COMPANIONS = """
Places moved. Run these next, in order:

    python3 -m etl.precompute <db>              # place summaries, top places
  and re-derive the stored totals (etl.db.recount_stored_totals +
  stamp_corpus): the place a link left and the place it joined count it.
"""


def plausible(name: str) -> bool:
    """A place name, or scanner debris?

    The margin of a scanned page yields "F", "S", "SS" and worse. A name with
    no vowel or barely any letters is not a place, and admitting it puts a dot
    on the map that stands for nothing."""
    letters = [ch for ch in name.lower() if ch.isalpha()]
    return len(letters) >= 3 and any(ch in VOWELS for ch in letters)


def gazetteer_for(db_path: str) -> Gazetteer | None:
    """The OS gazetteer beside the database, then beside the code."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    near_db = os.path.dirname(os.path.abspath(db_path)) or "."
    for d in (near_db, os.path.join(near_db, os.pardir, "REF"),
              os.path.join(root, "data"), os.path.join(root, "REF")):
        p = os.path.join(d, "place_name_mapping_os.csv")
        if os.path.exists(p):
            return Gazetteer(p)
    return None


# How a location row came to have its coordinates. Anything on this list was
# matched to a real place or set by hand, so it can be the thing another
# spelling is a misreading of. A row that reached the table by being written
# in a margin cannot: that is how "Weatminster" became a place with 347
# entries.
GROUNDED = ("os_gazetteer", "os_gazetteer_disputed", "manual", "index_xref")


def _existing(conn: sqlite3.Connection) -> tuple[dict, set, set]:
    index, slugs, grounded = {}, set(), set()
    for lid, name, slug, src, lat in conn.execute(
            "SELECT id, canonical_name, slug, geocoding_source, latitude"
            " FROM locations"):
        key = (name or "").lower()
        index[key] = lid
        slugs.add(slug)
        if lat is not None or (src or "").startswith(GROUNDED) \
                or (src or "").startswith("wikidata:"):
            grounded.add(key)
    return index, slugs, grounded


def relinked_spellings(conn: sqlite3.Connection,
                       path: str | None = None) -> dict[str, tuple[int, int]]:
    """{spelling: (old, new)} for every spelling the relink ledger moved that
    THIS corpus still holds where it was moved: exactly one variant row
    carries the spelling, and it points at the ledger's `new`.

    The link pass folds a rare spelling into a trusted one by
    `misreading_of`, and that is how `Ashbourn` reached Sherburn: one
    trusted name within two letters, rare enough, and an index too thin to
    object (2 records, under `placeaudit.MIN_INDEX_SUPPORT`, so its county,
    Derby, was never compared with Sherburn's). Relinked to Ashbourne on the
    scans (2026-10-08), one `link_places --apply` on a clone sent all 9
    entries back and minted a second `Ashbourn` row on Sherburn, which the
    relink tool then refuses to move. A relink is a judgement on the scans
    of exactly one reading, so the pass follows it for exactly that reading
    (`link_places`). Keyed by the spelling as written, not its normalised
    key: keyed by the key, `Yer.` and `yer` were swept to York with `Yer`,
    and two relinked spellings sharing a key were decided by whichever
    ledger row came last (the review of 2026-10-08). Read off the corpus,
    not the ledger's status, so a reverted relink pins nothing."""
    from etl import refile
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table'"
                        " AND name='location_variants'").fetchone():
        return {}
    out: dict[str, tuple[int, int]] = {}
    for r in refile.read_day_ledger(path or RELINK_LEDGER):
        if r["table"] != "location_variants" or r.get("status") == "withdrawn":
            continue
        held = conn.execute("SELECT location_id FROM location_variants"
                            " WHERE variant_name=?", (r["slug"],)).fetchall()
        if len(held) == 1 and str(held[0][0]) == str(r["new"]):
            out[r["slug"]] = (int(r["old"]), held[0][0])
    return out


def relinked_from_nowhere(conn: sqlite3.Connection,
                          path: str | None = None) -> dict[int, int]:
    """{entry id: location id} for every entry the relink ledger linked
    from nowhere (`old` empty) that THIS corpus holds where it was sent.

    A reading no variant row carries has no spelling to pin, and pinning it
    by its spelling would send every later entry reading `Pont Ste` to Pont
    Ste. Maxence, a judgement made on three scans applied to readings
    nobody looked at. So the pass leaves exactly these entries where the
    relink sent them, and mints no variant row for them: a variant row on
    a written place is a link `--revert-places` refuses to take back past,
    and no ledger would record it. Found by its slug, read off the corpus,
    not the ledger's status, so a reverted relink pins nothing."""
    from etl import refile
    out: dict[int, int] = {}
    for r in refile.read_day_ledger(path or RELINK_LEDGER):
        if r["table"] != "entries" or r["old"] != "" \
                or r.get("status") == "withdrawn":
            continue
        held = conn.execute("SELECT id, location_id FROM entries WHERE"
                            " slug=?", (r["slug"],)).fetchall()
        if len(held) == 1 and str(held[0][1]) == str(r["new"]):
            out[held[0][0]] = held[0][1]
    return out


# What a relink from nowhere with `--only` LEFT linked nowhere: every entry
# reading the spelling, linked nowhere, that `--only` did not name, one row
# each, written at `--apply`. Until 2026-10-25 the report was the only
# record, and the link
# pass decides an entry it has no record of: given 3800 a point, it folded
# `Ashbourn-in- the-Peak` into it by `misreading_of` and linked all five
# entries reading it, the second copy's `-01952` (six acts opening at
# Kingscliffe) among them (the review of 2026-10-24, F2). A row only PREVENTS
# a link, so it acts at any status but a refusal of it (decision 5).
LEFT_LEDGER = os.path.join(ROOT, "data", "aalt", "place_left_nowhere.csv")
LEFT_FIELDS = ["slug", "reading", "relinked_to", "why", "status",
               "proposed_by", "decided_by"]
# `rejected` is a human's (`etl.io`), `withdrawn` the ledgers' word for it
RELEASED = ("rejected", "withdrawn")


def read_left_ledger(path: str | None = None) -> list[dict]:
    """The rows of the ledger of entries left nowhere, each checked as it is
    read: a row naming no entry or no reading is an error here, before the
    link pass has decided anything by it."""
    path = path or LEFT_LEDGER
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return []                 # a file `mktemp` made holds no record yet
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
        # read here: outside the `with`, a header-less file raised "I/O
        # operation on closed file" (the review of 87b6032e, N1)
        fields = reader.fieldnames or ()
    if not {"slug", "reading", "status"} <= set(fields):
        raise ValueError(f"{path}: not a ledger of entries left nowhere (it"
                         " needs slug, reading and status)")
    for i, r in enumerate(rows, start=2):
        if not (r["slug"] or "").strip() or not (r["reading"] or "").strip():
            raise ValueError(f"{path} line {i}: a row naming no entry or no"
                             " reading would hold nothing")
    return rows


def _left_key(text: str | None) -> str:
    """How a left row's reading is compared, by the writer's dedupe and by
    the link pass alike: `etl.io.upsert_decision_csv` keys a row on its
    stripped, lower-cased columns, and while the pass compared exactly, a
    reading that changed only in case (a re-OCR printing `The-Peak`) was
    "recorded there already" and held by nothing (the review of
    2026-10-25, F4)."""
    return (text or "").strip().lower()


def left_nowhere(conn: sqlite3.Connection,
                 path: str | None = None) -> dict[int, str]:
    """{entry id: slug} for every entry the left ledger holds that THIS
    corpus still holds as it was left: exactly one entry has the slug, it
    reads the reading it was left under (up to case and surrounding space,
    `_left_key`), and it is linked nowhere.

    Keyed by the entry AND its reading, because the judgement was made on
    one entry's scan under one reading: once a later pass gives it another
    reading (`etl.collapsedday --places`, a re-OCR fold) the pin holds
    nothing and the link pass decides the new reading as before; once a
    relink names it (`--only`), it is linked and the relink's own pin
    (`relinked_from_nowhere`) holds it. Read off the corpus, not the
    ledger's status, which only a refusal of the row changes."""
    out: dict[int, str] = {}
    for r in read_left_ledger(path):
        if (r.get("status") or "").strip().lower() in RELEASED:
            continue
        held = conn.execute("SELECT id, raw_location_text, location_id FROM"
                            " entries WHERE slug=?", (r["slug"],)).fetchall()
        if len(held) == 1 and _left_key(held[0][1]) == _left_key(
                r["reading"]) and held[0][2] is None:
            out[held[0][0]] = r["slug"]
    return out


def record_left(conn: sqlite3.Connection, reading: str, to: int,
                slugs: list[str], because: str,
                path: str | None = None) -> int:
    """Write a row for each entry a relink from nowhere left linked
    nowhere (`got["unnamed"]`), -> rows added. An entry left because
    something else linked it (`got["left"]`) is that link's, and gets none.

    Each must be what the relink left: exactly one entry with the slug,
    reading exactly `reading`, linked nowhere; anything else is refused
    (`NotThisRepair`) with nothing written, because a pin on an entry the
    relink did not read is a judgement nobody made. A slug already in the
    ledger under the same reading (`_left_key`) is kept exactly as it
    stands, whatever its status (`etl.io.upsert_decision_csv`): a re-run
    never revives a row a curator refused. A file that is not such a
    ledger is refused (`ValueError`), nothing written."""
    from etl.io import upsert_decision_csv
    if not (because or "").strip():
        raise NotThisRepair("say what the scans print (--because)")
    path = path or LEFT_LEDGER
    # The upsert writes back only LEFT_FIELDS, so pointed at another
    # tool's ledger it kept seven columns of it and exited 0: the relink
    # ledger lost every original it held (the review of 2026-10-25, F1).
    # A file this does not own is refused before anything is written.
    read_left_ledger(path)
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8-sig") as fh:
            cols = next(csv.reader(fh), [])
        if extra := [c for c in cols if c not in LEFT_FIELDS]:
            raise ValueError(f"{path} has columns a ledger of entries left"
                             f" nowhere does not ({', '.join(extra)}):"
                             " writing it would drop them")
    rows = []
    for slug in sorted(set(slugs)):
        held = conn.execute("SELECT raw_location_text, location_id FROM"
                            " entries WHERE slug=?", (slug,)).fetchall()
        if len(held) != 1 or held[0][0] != reading or held[0][1] is not None:
            raise NotThisRepair(
                f"{slug} is not an entry reading {reading!r} and linked"
                " nowhere, so the relink did not leave it")
        rows.append({
            "slug": slug, "reading": reading, "relinked_to": str(to),
            "why": (f"a relink from nowhere of {reading!r} to {to} named its"
                    " entries with --only and not this one, so the link pass"
                    " leaves it linked nowhere while it reads"
                    f" {reading!r}: {because.strip()}"),
            "status": "acted", "proposed_by": RELINKER,
            "decided_by": RELINKER})
    if not rows:
        return 0
    return upsert_decision_csv(path, LEFT_FIELDS, rows, ("slug", "reading"))


def written_place_keys(conn: sqlite3.Connection,
                       path: str | None = None) -> set[str]:
    """The names of the places `--write-place` wrote that THIS corpus holds.

    Grounded, such a place is trusted, and a trusted name is what a rarer
    spelling within two letters is folded into. Written for `Pontoise`, the
    next link pass on a clone folded the 3 entries reading `Pont Ste` into
    it (leaf 116 of `calendarpatentr05offigoog` prints `Pont Ste.
    Maxence.`), and no revert could take that back, because no ledger
    recorded it (the review of 2026-10-08). A written place stands for the
    readings a judgement on the scans sent there, so the link pass may link
    its own name to it and fold nothing else into it."""
    out = set()
    for r in read_place_ledger(path or PLACE_LEDGER):   # unreadable: raises
        if r.get("status") == "withdrawn" \
                or place_holds(conn, r) not in ("new", "changed"):
            continue
        # the row's name as the corpus holds it now, which a later pass may
        # have changed
        (name,) = conn.execute("SELECT canonical_name FROM locations WHERE"
                               " id=?", (int(r["id"]),)).fetchone()
        out.add((name or "").lower())
    return out


def link_places(conn: sqlite3.Connection, gazetteer: Gazetteer | None = None,
                apply: bool = False, quiet: bool = False,
                relinks: str | None = None,
                places: str | None = None,
                left: str | None = None,
                placed: str | None = None,
                only: set | frozenset | None = None) -> dict:
    """Give every entry with a written place the id of that place.

    `only` (a set of entry ids): decide those entries alone, and only those
    linked nowhere, by the same corpus-wide rules (what the corpus writes,
    what it folds, what the index refuses), and write nothing else: no other
    entry's link, no recount (a location the named entries join gains their
    count, a stale count staying as stale as it was), no variant frequency
    but their spellings' added, no empty location dropped, no spelling
    folded. Measured 2026-12-15 on a clone holding the lost pages' 63 acts
    (`etl.lostpages`): the whole pass moves rows no insert asked it to
    (docs/review/2026-12-15-the-lost-pages-companions.md).

    An entry reading exactly a spelling `--relink` moved, and linked where
    the relink found it, where it sent it, or nowhere, goes where it was
    sent (`relinked_spellings`; `relinks` names the ledger, default
    `RELINK_LEDGER`). A place `--write-place` wrote (`places`, default
    `PLACE_LEDGER`) is no spelling's misreading target. An entry `--relink`
    linked from nowhere, and still where it sent it, is left there
    (`relinked_from_nowhere`), and so is one a relink from nowhere left
    nowhere and still reading as it was left (`left_nowhere`; `left` names
    the ledger, default `LEFT_LEDGER`). A location `--place` placed
    (`placed`, default `PLACED_LEDGER`) is no misreading target either
    (`placed_place_keys`). Every other entry is decided as before."""
    index, slugs, grounded = _existing(conn)
    pins = relinked_spellings(conn, relinks)
    sent = relinked_from_nowhere(conn, relinks)
    kept = left_nowhere(conn, left)
    unfoldable = written_place_keys(conn, places) \
        | placed_place_keys(conn, placed)
    variants: dict[int, Counter] = defaultdict(Counter)
    updates: list[tuple[int, int]] = []
    new_places: list[dict] = []
    unresolved = 0
    dropped = 0
    next_id = (conn.execute("SELECT COALESCE(MAX(id), 0) FROM locations")
               .fetchone()[0]) + 1

    # First pass: what the corpus writes, and how often. Nothing is created
    # yet, because a name can only be judged a misreading against the names
    # that are well enough attested to be real.
    written: Counter = Counter()
    canon_by_key: dict[str, str] = {}
    rows = []
    for eid, raw, current in conn.execute(
            "SELECT id, raw_location_text, location_id FROM entries"
            " WHERE raw_location_text IS NOT NULL AND raw_location_text <> ''"):
        canon = normalize_location(raw)
        if not canon or not plausible(canon):
            unresolved += 1
            continue
        rows.append((eid, raw, current, canon))
        written[canon.lower()] += 1
        canon_by_key.setdefault(canon.lower(), canon)

    # Names solid enough to be places in their own right: already known, or
    # written often enough that a scanner could not have invented them.
    # Only a place we have independent grounds to believe in can be the thing
    # another spelling is a misreading OF: the places already in the corpus,
    # and the gazetteer's own names. Corpus frequency is not evidence here —
    # "Weatminster" appears 347 times and is still a misreading.
    trusted = set(grounded)
    if gazetteer:
        trusted |= set(gazetteer.by_key)          # its keys are the names
    trusted = {k for k in trusted if k}
    by_len: dict[int, list] = defaultdict(list)
    for k in trusted:
        by_len[len(k)].append(k)
    # how well attested each trusted name is: what the corpus writes now, plus
    # what the previous build already linked to it
    support = dict(written)
    for name, n in conn.execute(
            "SELECT canonical_name, entry_count FROM locations"):
        k = (name or "").lower()
        support[k] = support.get(k, 0) + (n or 0)
    # The editors' own index, which says which spellings are places and where.
    # Frequency cannot answer that: Southwark is written six times in these
    # datelines and is one of the largest towns in England.
    from etl.placeaudit import FOLDABLE, index_authority, identity_verdict
    authority = index_authority(conn)

    folded: dict[str, str] = {}
    refused: list[tuple[str, str, str]] = []
    for key in sorted(written, key=lambda k: -written[k]):
        if key in trusted:
            continue
        # a short name has too little shape for two letters of licence:
        # "Kent" and "Bent" are not the same place
        allowed = 1 if len(key) < 8 else 2
        hits = [t for n in range(len(key) - allowed, len(key) + allowed + 1)
                for t in by_len.get(n, ()) if misreading_of(key, t, allowed)]
        if len(hits) != 1:            # ambiguous means we do not know
            continue
        # A misreading is always far rarer than what it misreads. Without this
        # the corpus's own Kennington, written 3,959 times and simply absent
        # from the gazetteer, folded into Quenington. An authority that does
        # not list a place is not evidence that the place is a mistake.
        target = hits[0]
        # A written place stands for what a judgement on the scans sent
        # there (`written_place_keys`). Refused here, after the count: taken
        # out of the candidates instead, a reading within reach of it and of
        # one other place would read as unambiguous and fold into the other
        # (the review of 2026-10-08).
        if target in unfoldable:
            continue
        if written[key] * MISREADING_RARITY > support.get(target, 0):
            continue
        # …and rarity in THIS corpus is still only a count of datelines. Ask
        # the editors before replacing one place with another: they set
        # "Southwark, co. Surrey" and "Southwick, co. Hants" as separate
        # headwords in separate counties, which no edit distance can know.
        # A verdict outside FOLDABLE leaves both spellings standing, which is
        # the reversible mistake; folding is the other kind.
        verdict, _ = identity_verdict(key, target, authority)
        if verdict in FOLDABLE:
            folded[key] = target
        else:
            refused.append((key, target, verdict))

    # Names we already hold, ignoring spacing and punctuation. A spelling that
    # folds onto one of these is a damaged copy of it, not a place the editors
    # are telling us about: "St Albans.)" and "Odiham,’" are not new places.
    known_folds = {fold_name(k) for k in set(index) | trusted}

    def stands_on_the_index(key: str) -> bool:
        """Rarity in the datelines is not evidence of unreality: the king
        dated six letters at Southwark and the editors gave it a headword and
        a county. A name they set as a place stands as one however few times
        the chancery wrote it, PROVIDED it is a name we do not already hold
        under a cleaner spelling."""
        return (authority.names_a_place(key)
                and fold_name(key) not in known_folds)

    for eid, raw, current, canon in rows:
        if only is not None and (eid not in only or current is not None):
            continue
        if eid in sent and current == sent[eid]:
            continue
        if eid in kept:            # held as it was left: nowhere
            continue
        pin = pins.get(raw)
        if pin and current in (pin[0], pin[1], None):
            variants[pin[1]][attested_spelling(raw)] += 1
            if current != pin[1]:
                updates.append((pin[1], eid))
            continue
        key = folded.get(canon.lower(), canon.lower())
        if key not in index and key not in trusted \
                and written[key] < MIN_TO_STAND_ALONE \
                and not stands_on_the_index(key):
            unresolved += 1        # too rare to be sure it is anything
            continue
        lid = index.get(key)
        if lid is None:
            canon = canon_by_key.get(key, canon)   # the place, not the misreading
            hit = gazetteer.lookup(canon, raw) if gazetteer else None
            slug = slugify(canon) or f"place-{next_id}"
            if slug in slugs:
                slug = f"{slug}-{next_id}"
            slugs.add(slug)
            lid = index[key] = next_id
            next_id += 1
            new_places.append({
                "id": lid, "slug": slug, "canonical_name": canon,
                "county": hit["county"] if hit else None,
                "latitude": hit["lat"] if hit else None,
                "longitude": hit["lon"] if hit else None,
                "geocoding_source": "os_gazetteer" if hit else "none",
                "geocoding_confidence": hit["confidence"] if hit else 0.0})
        # What this entry attests is a SPELLING of the place, which is not the
        # same as the string the margin handed over: "Alice Westminster" is
        # Westminster with a woman's forename stuck to it, and filing the pair
        # as a variant published the addressee as a way of writing the place.
        variants[lid][attested_spelling(raw)] += 1
        if current != lid:
            updates.append((lid, eid))

    if apply and only is not None:
        conn.executemany(
            "INSERT INTO locations (id, slug, canonical_name, county, latitude,"
            " longitude, geocoding_source, geocoding_confidence, entry_count)"
            " VALUES (:id, :slug, :canonical_name, :county, :latitude,"
            " :longitude, :geocoding_source, :geocoding_confidence, 0)",
            new_places)
        conn.executemany("UPDATE entries SET location_id = ? WHERE id = ?",
                         updates)
        gained = Counter(lid for lid, _ in updates)
        conn.executemany(
            "UPDATE locations SET entry_count = COALESCE(entry_count, 0) + ?"
            " WHERE id = ?", [(n, lid) for lid, n in gained.items()])
        conn.executemany(
            "INSERT INTO location_variants (location_id, variant_name, frequency)"
            " VALUES (?,?,?) ON CONFLICT(location_id, variant_name)"
            " DO UPDATE SET frequency = COALESCE(frequency, 0)"
            " + excluded.frequency",
            [(lid, v, n) for lid, c in variants.items() for v, n in c.items()])
        conn.commit()
    elif apply:
        conn.executemany(
            "INSERT INTO locations (id, slug, canonical_name, county, latitude,"
            " longitude, geocoding_source, geocoding_confidence, entry_count)"
            " VALUES (:id, :slug, :canonical_name, :county, :latitude,"
            " :longitude, :geocoding_source, :geocoding_confidence, 0)",
            new_places)
        for i in range(0, len(updates), BATCH):
            conn.executemany("UPDATE entries SET location_id = ? WHERE id = ?",
                             updates[i:i + BATCH])
        conn.executemany(
            "INSERT INTO location_variants (location_id, variant_name, frequency)"
            " VALUES (?,?,?) ON CONFLICT(location_id, variant_name)"
            " DO UPDATE SET frequency = excluded.frequency",
            [(lid, v, n) for lid, c in variants.items() for v, n in c.items()])
        recount(conn)
        # A place page with no entries is a dead end. Rows left empty by this
        # pass are the debris of earlier ones ("John Westminster"), so they go
        # unless something grounded them: a coordinate or a curator.
        conn.execute(
            "DELETE FROM location_variants WHERE location_id IN ("
            "  SELECT id FROM locations WHERE entry_count = 0"
            "   AND latitude IS NULL"
            "   AND COALESCE(geocoding_source,'') NOT IN ('manual','index_xref')"
            "   AND COALESCE(geocoding_source,'') NOT LIKE 'wikidata:%')")
        dropped = conn.execute(
            "DELETE FROM locations WHERE entry_count = 0 AND latitude IS NULL"
            " AND COALESCE(geocoding_source,'') NOT IN ('manual','index_xref')"
            " AND COALESCE(geocoding_source,'') NOT LIKE 'wikidata:%'").rowcount
        conn.commit()
        # A spelling of a place may not be a person standing beside it, and
        # this is where that gets settled for a corpus, not only for the one
        # copy somebody repaired by hand. `etl.build` records
        # `attested_spelling(raw)` now, which takes off the words the margin
        # caught, but it can only take off words some vocabulary knows: the
        # scanner's own wreckage is in none, so "Ed{mund] York" survived the
        # build and stood among York's spellings on the site. fold_bled_variants
        # also folds on the strict shape, where what follows a forename is
        # exactly the place's own name, which cannot take a word off a real
        # place because the whole name has to be standing there already.
        #
        # Wired here rather than left as a repair script because a rebuilt
        # corpus dropped the repair and the complaint came back:
        # etl.verify.check_place_spellings_are_spellings_of_the_place fails a
        # build that skips it, which is how this was noticed at all.
        from .locations import fold_bled_variants
        fold_bled_variants(conn, quiet=quiet)
    if not quiet:
        if apply and dropped:
            print(f"  dropped {dropped:,} places left with no entries",
                  file=sys.stderr)
        verb = "linked" if apply else "would be linked"
        print(f"{len(updates):,} entries {verb} to a place,"
              f" {len(new_places):,} places added,"
              f" {len(folded):,} spellings folded into the place they misread,"
              f" {len(refused):,} kept apart because the editors' index names"
              f" them separately,"
              f" {unresolved:,} written places were not places at all,"
              f" {len(kept):,} left linked nowhere as a relink left them",
              file=sys.stderr)
    return {"linked": len(updates), "new_places": len(new_places),
            "folded": len(folded), "unresolved": unresolved,
            "refused": refused, "left_nowhere": len(kept)}


def recount(conn: sqlite3.Connection) -> None:
    """A stored count that outlives the links it counted is worse than none:
    a place page said 195,322 while listing a few hundred."""
    conn.execute("UPDATE locations SET entry_count = (SELECT COUNT(*) FROM"
                 " entries WHERE entries.location_id = locations.id)")
    conn.commit()


class NotThisRepair(ValueError):
    """A relink this tool will not propose, and why."""


def relink_proposals(conn: sqlite3.Connection, reading: str, to: int,
                     because: str, only: frozenset[str] | set[str] | None = None
                     ) -> tuple[list[dict], dict]:
    """-> (the cells that move one written place off the location its variant
    record names, onto `to`; {"from": id, "to": id, "names": {id: name},
    "left": [(slug, location_id)] entries carrying the reading that are
    linked elsewhere, which this leaves alone, "unnamed": [slug] entries
    linked nowhere that `only` did not name}).

    Exactly one variant row must carry `reading`, so the place it is linked
    to is one place; the entries moved are those carrying exactly `reading`
    AND linked there, so an entry a later pass linked elsewhere is not
    swept along. Where NO variant row carries it, the entries reading it
    and linked nowhere move (`_from_nowhere`), or, given `only`, the ones
    it names. Refused (`NotThisRepair`, nothing proposed) where the
    reading spells the place it is linked to -- this repairs a link that
    does not spell its reading, by `etl.collapsedday.one_place`, the test
    that found the five acts -- or where `to` is no location, or where
    `only` is given and a variant row carries the reading: a variant row
    moves every entry linked through it, so naming some would be a promise
    the relink cannot keep. Spelling is
    not asked of `to`: `Yer` does not spell York either, and the scan, not
    the letters, is the evidence, which is why `because` is required and
    written into every row."""
    from etl import refile
    from etl.collapsedday import one_place
    # `--relink ''` relinked every blank margin linked nowhere (the review
    # of 2026-10-24): the link pass skips them, so the corpus holds them.
    if not (reading or "").strip():
        raise NotThisRepair("--relink needs a reading: an empty one would"
                            " relink every blank margin linked nowhere")
    if not (because or "").strip():
        raise NotThisRepair("say what the scans print (--because): a relink"
                            " is a judgement and its ledger carries the"
                            " evidence")
    if only is not None and not only:
        raise NotThisRepair("--only names no entry")
    variants = conn.execute(
        "SELECT id, location_id FROM location_variants WHERE variant_name=?",
        (reading,)).fetchall()
    if not variants:
        return _from_nowhere(conn, reading, to, because, only)
    if only is not None:
        raise NotThisRepair(
            f"{len(variants)} variant row{'' if len(variants) == 1 else 's'}"
            f" carr{'ies' if len(variants) == 1 else 'y'} {reading!r}, and a"
            " variant row moves every entry linked through it: --only names"
            " the entries of a reading linked nowhere")
    if len(variants) != 1:
        raise NotThisRepair(f"{len(variants)} variant rows carry {reading!r};"
                            " a relink moves the one place a reading is linked"
                            " to, so it needs exactly one")
    (vid, frm), = variants
    names = dict(conn.execute(
        "SELECT id, canonical_name FROM locations WHERE id IN (?, ?)",
        (frm, to)))
    if to not in names:
        raise NotThisRepair(f"there is no location {to}")
    got = {"from": frm, "to": to, "names": names, "left": [], "unnamed": [],
           "already": []}
    # Asked before the spelling: a relink to a place written for the reading
    # (`--write-place`) leaves it linked to a place it spells, and the same
    # command again is "nothing to move", not a refusal.
    if frm == to:
        return [], got
    if one_place(reading, names.get(frm)):
        raise NotThisRepair(f"{reading!r} spells {names.get(frm)!r}, the place"
                            " it is linked to: that is no misreading of a"
                            " link, and this repair moves nothing else")
    why = (f"the written place {reading!r} was linked to {names.get(frm)!r}"
           f" ({frm}), which it does not spell; relinked to"
           f" {names.get(to)!r} ({to}): {because.strip()}")
    cells = []
    c = refile._row("location_variants", vid, reading, "location_id", frm,
                    to, why)
    c["proposed_by"] = RELINKER
    cells.append(c)
    for eid, slug, lid in conn.execute(
            "SELECT id, slug, location_id FROM entries"
            " WHERE raw_location_text=? ORDER BY id", (reading,)):
        if lid != frm:
            got["left"].append((slug, lid))
            continue
        c = refile._row("entries", eid, slug, "location_id", frm, to, why)
        c["proposed_by"] = RELINKER
        cells.append(c)
    return refile._sorted(cells), got


def _from_nowhere(conn: sqlite3.Connection, reading: str, to: int,
                  because: str, only: frozenset[str] | set[str] | None = None
                  ) -> tuple[list[dict], dict]:
    """`relink_proposals` for a reading no variant row carries: the entries
    reading exactly it and linked NOWHERE go to `to`; one linked anywhere
    is left, by name, because something else linked it. No variant row is
    proposed: a cell ledger cannot hold an insert, and a variant row on the
    place would be a link nothing records (`relinked_from_nowhere`). There
    is no old place whose spelling to test, so the scans are the whole of
    the evidence, as `because` says. `got["from"]` is None.

    Given `only`, the entries it names move and the others linked nowhere
    are left, by name, in `got["unnamed"]`. Five entries read
    `Ashbourn-in- the-Peak`, and on the scans two sit beside that margin
    and one, the second copy's `-01952`, is six acts in one entry opening
    beside `Aug. 27. Kingscliffe.` (2026-10-10): a reading moved whole
    would have put a request to the abbot of Leicester on Ashbourne's page.
    Every name must be an entry the relink reads -- exactly `reading`,
    found among the rows it reads, so the test is the relink's own --
    and linked nowhere or at `to`. One already at `to` is reported in
    `got["already"]`, whatever put it there; the link pass pins only
    what a relink wrote. Anything else is refused, because a name the
    relink cannot take is a judgement on the scans that did not
    happen."""
    from etl import refile
    names = dict(conn.execute(
        "SELECT id, canonical_name FROM locations WHERE id=?", (to,)))
    if to not in names:
        raise NotThisRepair(f"there is no location {to}")
    rows = conn.execute("SELECT id, slug, location_id FROM entries WHERE"
                        " raw_location_text=? ORDER BY id",
                        (reading,)).fetchall()
    if not rows:
        raise NotThisRepair(f"no variant row carries {reading!r} and no"
                            " entry reads it: there is nothing to relink")
    if only is not None:
        reads = {slug: lid for _, slug, lid in rows}
        for slug in sorted(only):
            if slug not in reads:
                held = conn.execute("SELECT raw_location_text FROM entries"
                                    " WHERE slug=?", (slug,)).fetchone()
                raise NotThisRepair(
                    f"--only {slug}: " + ("no entry has that slug"
                                          if held is None else
                                          f"it reads {held[0]!r}, not"
                                          f" {reading!r}"))
            if reads[slug] is not None and reads[slug] != to:
                raise NotThisRepair(
                    f"--only {slug}: it is linked to {reads[slug]}, not"
                    " nowhere; something else linked it, and a relink from"
                    " nowhere moves only what nothing links")
    got = {"from": None, "to": to, "names": names, "left": [],
           "unnamed": [], "already": []}
    why = (f"the written place {reading!r} was linked nowhere (no variant"
           f" row carries it); linked to {names[to]!r} ({to})"
           + (", this entry named by --only and not every entry reading it"
              if only is not None else "")
           + f": {because.strip()}")
    cells = []
    for eid, slug, lid in rows:
        if lid is None and only is not None and slug not in only:
            got["unnamed"].append(slug)
        elif lid is None:
            c = refile._row("entries", eid, slug, "location_id", None, to,
                            why)
            c["proposed_by"] = RELINKER
            cells.append(c)
        elif lid != to:
            got["left"].append((slug, lid))
        elif only is not None and slug in only:
            got["already"].append(slug)
    return refile._sorted(cells), got


def relink_remedies(conn: sqlite3.Connection, slugs: list[str],
                    path: str | None = None) -> list[str]:
    """The `--relink` arguments that write again what these ledger rows
    record, for the relink gate to print. An entry linked from nowhere
    (`old` empty) is named with `--only`, under the reading it holds now:
    re-run without it, a relink from nowhere moves every entry reading the
    spelling and linked nowhere, and the remedy the gate printed would
    have put `-01952`, six acts opening at Kingscliffe, on Ashbourne's
    page (the review of 2026-10-24). A variant row's relink, and an entry
    moved with one, is the relink of its spelling."""
    from etl import refile
    want = set(slugs)
    named: dict[tuple[str, str], set[str]] = defaultdict(set)
    whole: set[tuple[str, str]] = set()
    for r in refile.read_day_ledger(path or RELINK_LEDGER):
        if r["slug"] not in want or r.get("status") == "withdrawn":
            continue
        if r["table"] == "location_variants":
            whole.add((r["slug"], r["new"]))
            continue
        got = conn.execute("SELECT raw_location_text FROM entries WHERE"
                           " slug=?", (r["slug"],)).fetchone()
        reading = got[0] if got and got[0] is not None else ""
        if r["old"] == "":
            named[(reading, r["new"])].add(r["slug"])
        else:
            whole.add((reading, r["new"]))
    out = [f"--relink {shlex.quote(s)} --to {to}" for s, to in sorted(whole)]
    out += [f"--relink {shlex.quote(s)} --to {to} "
            + " ".join(f"--only {shlex.quote(e)}" for e in sorted(es))
            for (s, to), es in sorted(named.items())]
    return out


def apply_relink(conn: sqlite3.Connection, cells: list[dict],
                 path: str | None = None, write: bool = True) -> int:
    """Write the cells, every original on disk first (`refile.write_cells`).

    Every row already in the ledger that this run does not propose is KEPT
    as it is: a relink of one reading says nothing about another, and
    without `keep` a second relink would withdraw the first's rows."""
    from etl import refile
    path = path or RELINK_LEDGER
    mine = {c["slug"] for c in cells}
    keep = frozenset(r["slug"] for r in refile.read_day_ledger(path)) - mine
    return refile.write_cells(conn, cells, path, decided_by=RELINKER,
                              undo="--revert", write=write, keep=keep,
                              owner=RELINKER)


def variant_counts(conn: sqlite3.Connection,
                   path: str | None = None) -> dict[str, int]:
    """{spelling: how many `location_variants` rows carry it} for every
    variant row the relink ledger records. A relink moved ONE row, found by
    its spelling, and spellings are not unique (652 are shared on the served
    corpus of 2026-10-08), so a rebuild that re-mints the old link beside
    the relinked row leaves a ledger row the corpus cannot answer: `_holds`
    reads it as absent, the gate passed, and the revert left it silently
    (the review of 2026-10-08)."""
    from etl import refile
    names = sorted({r["slug"] for r in refile.read_day_ledger(
        path or RELINK_LEDGER) if r["table"] == "location_variants"
        and r.get("status") != "withdrawn"})
    return {n: conn.execute("SELECT count(*) FROM location_variants WHERE"
                            " variant_name=?", (n,)).fetchone()[0]
            for n in names}


def revert_relinks(conn: sqlite3.Connection,
                   path: str | None = None) -> tuple[int, list[str]]:
    """Put back every link the relink ledger records. -> (cells, left).

    Refused, nothing put back, while a spelling the ledger relinked is
    carried by more than one variant row (`variant_counts`). And an entry
    that no longer reads a spelling the ledger relinked is LEFT, by name:
    its link was moved because of the reading, so once something else has
    put its own reading back the old link is wrong for it. Undo the place
    pass before the relink and `-01278` reads `Yor` again, at York; putting
    the relink's original back would have sent `Yor` to Wye (the review of
    2026-10-08)."""
    from etl import refile
    path = path or RELINK_LEDGER
    counts = variant_counts(conn, path)
    if many := {n: k for n, k in counts.items() if k > 1}:
        raise RuntimeError(
            "; ".join(f"{k} variant rows carry {n!r}" for n, k in many.items())
            + ", and the ledger moved one: a revert cannot tell which. Nothing"
            " was put back. Delete the row a rebuild added, or relink it too")
    leave = {}
    for r in refile.read_day_ledger(path):
        if r["table"] != "entries" or r.get("status") == "withdrawn":
            continue
        # Linked from nowhere, it goes back to nowhere whatever it reads
        # now: no link is put back, so none can give a reading another
        # place's, and its reading is no spelling `counts` could know.
        if r["old"] == "":
            continue
        got = conn.execute("SELECT raw_location_text FROM entries WHERE"
                           " slug=?", (r["slug"],)).fetchone()
        if got and got[0] not in counts:
            leave[("entries", r["slug"])] = (
                f"it reads {got[0]!r} now, not a spelling this ledger"
                " relinked, so its old link would give that reading another"
                " place's")
    return refile.revert_cells(conn, path, owner=RELINKER, leave=leave)


def relinks_held(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """What THIS corpus holds of every row the relink ledger settled."""
    from etl import refile
    return refile.entries_held(conn, path or RELINK_LEDGER)


# `--write-place`'s own ledger. An insert has no original cell to keep, so
# each line is the whole row as written, and the row is found again by its id.
PLACE_LEDGER = os.path.join(ROOT, "data", "aalt", "written_places.csv")
PLACER = "etl.placelink --write-place"
PLACE_FIELDS = ["id", "slug", "canonical_name", "county", "latitude",
                "longitude", "geocoding_source", "geocoding_confidence",
                "why", "status", "proposed_by", "decided_by", "note"]
# What a written place is compared on: the cells this wrote. `entry_count` is
# the companions' to derive and `display_name` is `etl.indexnames`'s, so
# neither makes the row another row.
_WRITTEN = ("slug", "canonical_name", "county", "latitude", "longitude",
            "geocoding_source", "geocoding_confidence")
# The one authority a written place's point is read from, in the form
# `_existing` already counts as grounded (Montrose is `wikidata:Q420303`), and
# Montrose's confidence: a point typed from memory is what this refuses.
AUTHORITY = re.compile(r"wikidata:Q[1-9][0-9]*\Z")
AUTHORITY_CONFIDENCE = 0.9
# Every column that links something to a location. `--revert-places` deletes
# a written place only when none of them names it, so the relink that sent a
# reading there must go back first. `place_summary` and
# `person_summary.top_places` (JSON of [location_id, n]) are not here: they
# are `etl.precompute`'s, re-derived by the companions the revert prints.
# `offices.of_place` is text, not an id.
_LINKS_TO_A_PLACE = (("entries", "location_id"),
                     ("location_variants", "location_id"),
                     ("entry_places", "location_id"),
                     ("attestations", "place_id"),
                     ("religious_houses", "location_id"),
                     ("collective_actors", "location_id"),
                     ("location_identity", "location_id"),
                     ("location_identity", "folded_into"))


def read_place_ledger(path: str | None = None) -> list[dict]:
    """The place ledger's rows, each one checked as it is read: a row with no
    integer id is an error here, before anything is written."""
    path = path or PLACE_LEDGER
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
    if not {"id", "slug", "canonical_name", "status"} <= set(
            reader.fieldnames or ()):
        raise ValueError(f"{path} is not a place ledger (its columns are"
                         f" {reader.fieldnames})")
    for i, r in enumerate(rows, start=2):
        if not (r.get("id") or "").isdigit():
            raise ValueError(f"{path} line {i}: id {r.get('id')!r} is not an"
                             " integer")
    return rows


def save_place_ledger(rows: list[dict], path: str | None = None) -> None:
    """Exactly these rows, by id, through a neighbour and a rename."""
    path = path or PLACE_LEDGER
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=PLACE_FIELDS)
        w.writeheader()
        w.writerows({k: r.get(k, "") for k in PLACE_FIELDS}
                    for r in sorted(rows, key=lambda r: int(r["id"])))
    os.replace(tmp, path)


def _place_ledger_owned(rows: list[dict], path: str) -> None:
    foreign = sorted({r.get("proposed_by") for r in rows
                      if r.get("proposed_by") not in ("", None, PLACER)})
    if foreign:
        raise RuntimeError(f"{path} holds rows proposed by"
                           f" {', '.join(foreign)}, not {PLACER}: nothing was"
                           " read or written; pass this pass's ledger")


def _location_columns(conn: sqlite3.Connection) -> list[str]:
    return [r[1] for r in conn.execute("PRAGMA table_info(locations)")]


def place_changes(conn: sqlite3.Connection, r: dict) -> list[str] | None:
    """The cells of a written place a later pass changed, as words; None if
    no row holds its id."""
    from etl.refile import _as_written
    cols = [c for c in _WRITTEN if c in _location_columns(conn)]
    got = conn.execute(f"SELECT {', '.join(cols)} FROM locations WHERE id=?",
                       (int(r["id"]),)).fetchone()
    if got is None:
        return None
    have = {c: _as_written(v) for c, v in zip(cols, got)}
    return [f"{c} {r.get(c) or ''!r} -> {have[c]!r}" for c in cols
            if have[c] != (r.get(c) or "")]


def place_holds(conn: sqlite3.Connection, r: dict) -> str:
    """What THIS corpus holds of one written place: `new` (the row at its id
    holds every cell it wrote), `changed` (it is still that row, its slug,
    but a later pass changed a cell: a curator's county, a geofill point),
    `absent` (no row has its id, slug or name), or `other` (its id, slug or
    name is another place's). Read off the corpus, so the ledger's status
    column is a record and not a belief. `changed` is not `other` because a
    confirmed county decision is a routine write, and calling the row lost
    made the gate fail with a remedy the writer refused (the review of
    2026-10-08)."""
    moved = place_changes(conn, r)
    if moved is None:
        clash = conn.execute(
            "SELECT 1 FROM locations WHERE slug=? OR lower(canonical_name)"
            "=lower(?)", (r["slug"], r["canonical_name"])).fetchone()
        return "other" if clash else "absent"
    if any(m.startswith("slug ") for m in moved):
        return "other"
    return "changed" if moved else "new"


def place_proposal(conn: sqlite3.Connection, name: str, county: str | None,
                   at: tuple[float, float], source: str, because: str,
                   path: str | None = None,
                   reading: str | None = None) -> dict:
    """-> the ledger row that writes ONE location: `name` as the editors'
    index prints it, in `county`, at `at` read from `source`.

    Refused (`NotThisRepair`, nothing proposed) without `because` (where the
    index prints it: decision 4, the index before any gazetteer), without a
    `wikidata:Q<id>` source for the point, where a location already carries
    the name or its slug (relink to that one), and where nothing reads the
    name (a place no entry or variant row reads would sit on the map with
    nothing in it). `reading` is what the margin gives where it does not
    print the index's name whole (`Pont Ste` for `Pont Ste. Maxence`): then
    the reading is what must be read, and it must spell the name by
    `etl.collapsedday.one_place`, so a reading is given no place it is no
    way of writing. The id is the one this ledger gave the name before, so a
    write reverted and written again keeps it and the relink ledger's `new`
    still names it; otherwise one past the highest id the corpus or the
    ledger holds."""
    from etl.collapsedday import one_place
    from etl.refile import _as_written
    name = (name or "").strip()
    reading = (reading or "").strip() or name
    if not (because or "").strip():
        raise NotThisRepair("say where the editors' index prints the place"
                            " (--because): decision 4 asks the index first,"
                            " and the ledger carries the evidence")
    if not AUTHORITY.match(source or ""):
        raise NotThisRepair(f"{source!r} is no authority: the point is read"
                            " from wikidata:Q<id>, not typed")
    lat, lon = at
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise NotThisRepair(f"({lat}, {lon}) is no point on the earth")
    if not plausible(name):
        raise NotThisRepair(f"{name!r} is no place name")
    if reading != name and not one_place(reading, name):
        raise NotThisRepair(f"{reading!r} does not spell {name!r}: a place"
                            " is written for a reading that is a way of"
                            " writing it")
    slug = slugify(name)
    every = read_place_ledger(path)
    ledger = [r for r in every if r.get("status") != "withdrawn"]
    before = next((r for r in ledger if r["slug"] == slug), None)
    row = {"slug": slug, "canonical_name": name, "county": county or "",
           "latitude": _as_written(float(lat)),
           "longitude": _as_written(float(lon)), "geocoding_source": source,
           "geocoding_confidence": _as_written(AUTHORITY_CONFIDENCE),
           "why": (f"the editors' index prints {name!r}"
                   + (f", for the reading {reading!r}" if reading != name
                      else "")
                   + f"; its point read from {source}: {because.strip()}"),
           "status": "proposed", "proposed_by": PLACER, "decided_by": "",
           "note": ""}
    if before is not None:
        # Written before: the ledger's own row, so the relink ledger's `new`
        # still names its id and a cell a later pass changed is compared
        # with what was WRITTEN. Taking this command's values instead read
        # a re-run with another point as "changed" and wrote the new point
        # into the ledger as though it had been written (the review of
        # 2026-10-08). `write_place` refuses it if another row holds it now.
        differ = [c for c in _WRITTEN if c != "slug"
                  and (before.get(c) or "") != (row.get(c) or "")]
        if differ:
            raise NotThisRepair(
                f"the ledger wrote {before['canonical_name']!r} as location"
                f" {before['id']} with another {', '.join(differ)}: take it"
                " back first (--revert-places), or ask with the values it"
                " wrote")
        return dict(before)
    taken = conn.execute(
        "SELECT id, canonical_name FROM locations WHERE lower(canonical_name)"
        "=lower(?) OR slug=?", (name, slug)).fetchall()
    if taken:
        raise NotThisRepair(
            f"location {taken[0][0]} ({taken[0][1]!r}) already carries the"
            f" name or the slug {slug!r}: relink to it (--relink ... --to"
            f" {taken[0][0]})")
    readers = conn.execute("SELECT count(*) FROM entries WHERE"
                           " raw_location_text=?", (reading,)).fetchone()[0]
    has_variants = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND"
        " name='location_variants'").fetchone()
    spelled = conn.execute("SELECT count(*) FROM location_variants WHERE"
                           " variant_name=?", (reading,)).fetchone()[0] \
        if has_variants else 0
    if not readers and not spelled:
        raise NotThisRepair(f"no entry reads {reading!r} and no variant row"
                            " carries it: a place written for nothing would"
                            " sit on the map with nothing in it")
    if reading != name:
        # Written for a reading, the place stands empty unless a relink can
        # bring the reading to it, and `relink_proposals` decides which path
        # it takes by the variant rows alone: none, and the entries reading
        # it linked nowhere move; exactly one, on a place the reading does
        # not spell, and that row and the entries linked through it move;
        # two, and nothing does. So this asks the same rows the same way.
        # `--reading Westminster` was accepted, and the relink it printed
        # then refused, because `Westminster` spells the place it is linked
        # to (the review of 2026-10-08's fourth pass); and entries linked
        # nowhere were counted beside a variant row, which sends the relink
        # down the other path, where they are left (the review of the
        # served write, 2026-10-09).
        carried = conn.execute(
            "SELECT location_id FROM location_variants WHERE variant_name=?",
            (reading,)).fetchall() if has_variants else []
        if len(carried) > 1:
            raise NotThisRepair(
                f"{len(carried)} variant rows carry {reading!r} and a relink"
                " needs exactly one: no relink could bring it here, and the"
                " place would stand empty")
        if carried:
            at_place = conn.execute(
                "SELECT canonical_name FROM locations WHERE id=?",
                carried[0]).fetchone()
            if one_place(reading, at_place[0] if at_place else None):
                raise NotThisRepair(
                    f"the one variant row carrying {reading!r} is on"
                    f" {at_place[0]!r}, which it spells, and a relink"
                    " follows that row, leaving any entry linked nowhere:"
                    " no relink could bring it here, and the place would"
                    " stand empty")
        elif not conn.execute(
                "SELECT 1 FROM entries WHERE raw_location_text=? AND"
                " location_id IS NULL", (reading,)).fetchone():
            raise NotThisRepair(
                f"no variant row carries {reading!r} and no entry reading it"
                " is linked nowhere: no relink could bring it here, and the"
                " place would stand empty")
    # past every id the ledger records, a withdrawn row's too: a human
    # withdrew that row, and its id is not this one's to take
    top = conn.execute("SELECT max(id) FROM locations").fetchone()[0] or 0
    row["id"] = str(max([top] + [int(r["id"]) for r in every]) + 1)
    return row


def write_place(conn: sqlite3.Connection, row: dict,
                path: str | None = None, write: bool = True) -> int:
    """Write one location `place_proposal` gave, the whole row on disk
    first. -> 1 written, 0 already held (or `write=False`).

    The ledger keeps every other place it records as it is. A row whose id,
    slug or name the corpus holds as something else is refused: an insert
    over another place's row is no write this can undo."""
    path = path or PLACE_LEDGER
    ledger = read_place_ledger(path)
    _place_ledger_owned(ledger, path)
    rows = [r for r in ledger if r["slug"] != row["slug"]
            or r.get("status") == "withdrawn"]
    held = place_holds(conn, row)
    if held == "other":
        there = conn.execute("SELECT canonical_name FROM locations WHERE"
                             " id=?", (int(row["id"]),)).fetchone()
        raise RuntimeError(
            (f"location {row['id']} is {there[0]!r} now: another place took"
             " the id this ledger gave the name, after it was taken back."
             " Give the ledger's row a free id by hand, or take that place"
             " back first" if there else
             f"the name or slug {row['slug']!r} is another row's")
            + ": nothing was written")
    if held in ("new", "changed"):
        rows.append(dict(row, status="acted",
                         decided_by=row.get("decided_by") or PLACER))
        save_place_ledger(rows, path)
        return 0
    if links := _links_to(conn, int(row["id"])):
        raise RuntimeError(
            f"{links} already name location {row['id']}, which no row holds:"
            " a place written there would inherit them. Nothing was written")
    rows.append(dict(row, status="proposed", decided_by="", note=""))
    save_place_ledger(rows, path)            # the row, before the write
    if not write:
        return 0
    have = _location_columns(conn)
    cells = {"id": int(row["id"]), "slug": row["slug"],
             "canonical_name": row["canonical_name"],
             "county": row["county"] or None,
             "latitude": float(row["latitude"]),
             "longitude": float(row["longitude"]),
             "geocoding_source": row["geocoding_source"],
             "geocoding_confidence": float(row["geocoding_confidence"]),
             "entry_count": 0, "display_name": row["canonical_name"]}
    cells = {c: v for c, v in cells.items() if c in have}
    try:
        conn.execute(f"INSERT INTO locations ({', '.join(cells)}) VALUES"
                     f" ({', '.join('?' * len(cells))})", list(cells.values()))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    rows[-1].update(status="acted", decided_by=PLACER)
    save_place_ledger(rows, path)
    return 1


def _links_to(conn: sqlite3.Connection, lid: int) -> str:
    """What still names location `lid`, as words, or ""."""
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    said = []
    for table, col in _LINKS_TO_A_PLACE:
        if table not in tables or col not in [
                r[1] for r in conn.execute(f"PRAGMA table_info({table})")]:
            continue
        n = conn.execute(f"SELECT count(*) FROM {table} WHERE {col}=?",
                         (lid,)).fetchone()[0]
        if n:
            said.append(f"{n} {table}.{col}")
    return ", ".join(said)


def revert_places(conn: sqlite3.Connection,
                  path: str | None = None) -> tuple[int, list[str]]:
    """Delete every location the place ledger wrote that the corpus holds as
    written and nothing links to. -> (deleted, left by name and why).

    A written place something still links to is LEFT and named: deleting it
    would leave those links pointing at nothing, and the relink that sent a
    reading there is what goes back first (`--revert`). A row the corpus
    holds as something else is a later pass's, and is left too."""
    path = path or PLACE_LEDGER
    if not os.path.exists(path):
        raise RuntimeError(f"no ledger at {path}: nothing records a place"
                           " written, so nothing can be taken back")
    rows = read_place_ledger(path)
    _place_ledger_owned(rows, path)
    todo, left = [], []
    for r in rows:
        if r.get("status") == "withdrawn":
            continue
        held = place_holds(conn, r)
        if held == "absent" or (held == "other"
                                and r.get("status") != "acted"):
            # never written here, or taken back already: what holds its
            # id now is nothing of this ledger's
            r["status"], r["decided_by"] = "proposed", ""
            continue
        if held == "other":
            r["note"] = ("not taken back: the corpus holds another row at its"
                         " id, slug or name")
        elif held == "changed":
            r["note"] = ("not taken back: a later pass changed "
                         + "; ".join(place_changes(conn, r))
                         + ", so the row is not only this ledger's")
        elif links := _links_to(conn, int(r["id"])):
            r["note"] = (f"not taken back: {links} still link to it; put"
                         " back what sent them there first (python3 -m"
                         " etl.placelink <db> --revert, for what a relink"
                         " sent; anything else is a later pass's and is put"
                         " back by hand)")
        else:
            todo.append(r)
            continue
        left.append(f"{r['canonical_name']} ({r['id']}): {r['note']}")
    try:
        for r in todo:
            conn.execute("DELETE FROM locations WHERE id=?", (int(r["id"]),))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    for r in todo:
        r["status"], r["decided_by"], r["note"] = "proposed", "", ""
    save_place_ledger(rows, path)
    return len(todo), left


def places_held(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """{"acted": n, "held": [...], "lost": [...]}: of the places the ledger
    says were written, which THIS corpus holds as written."""
    out = {"acted": 0, "held": [], "changed": [], "lost": []}
    for r in read_place_ledger(path):
        if r.get("status") != "acted":
            continue
        out["acted"] += 1
        held = place_holds(conn, r)
        name = f"{r['canonical_name']} ({r['id']})"
        if held == "new":
            out["held"].append(name)
        elif held == "changed":
            out["changed"].append(
                f"{name}: {'; '.join(place_changes(conn, r))}")
        else:
            out["lost"].append(f"{name}: {held}")
    return out


# `--place`'s own ledger: the cells of a location ALREADY in the corpus,
# unplaced, given the name the editors' index prints and a point read from an
# authority. Location 3800 is the editors' `Ashbourn [co. Derby]` (the Close
# Rolls 1330-33 index, leaf 640; the Fine Rolls 1327-37 index, leaf 527) and
# was shown as `Ashborn-in- The-Peak`, its entries' reading with its stray
# space, with no county and no coordinates; `etl.indexnames` found no
# standard spelling for it, the index printing that one in one volume. A
# cell ledger (`refile.write_cells`), because an existing row has originals
# to keep, where `--write-place` inserts one that has none.
PLACED_LEDGER = os.path.join(ROOT, "data", "aalt", "placed_locations.csv")
PLACE_NAMER = "etl.placelink --place"
# The cells `--place` writes, in the order a ledger lists them. Never the id
# (a `geofill` merge repoints a variant row, and the relink pins need the
# place at exactly its id), never the slug (the place's URL), and never
# `canonical_name`, which is what `link_places` links a reading by: renamed
# `Ashbourn`, the 10 entries reading `Ashborn-in- the-Peak` (7 canonical)
# would be given a new place of their own by the next link pass (measured
# read-only on the served corpus, 2026-10-25). So the name goes in
# `display_name`, which is `etl.indexnames`'s column (that pass keeps what
# this ledger wrote, `placed_names`) and which the PLACE PAGE shows; an
# entry's header, the search rows and facets, the place lists and the map
# print `canonical_name` still, as they do for the 153 places the index
# pass names (the review of 2026-10-25; `TODO.md`). The county and the
# point reach the entry page.
_PLACED = ("display_name", "display_source", "county", "latitude",
           "longitude", "geocoding_source", "geocoding_confidence")
PLACED_DISPLAY_SOURCE = "printed-index"


def placed_names(conn: sqlite3.Connection,
                 path: str | None = None) -> set[str]:
    """The slugs of the locations whose shown name `--place` wrote and THIS
    corpus still holds. `etl.indexnames.standardize_place_names` re-derives
    every location's `display_name` from the index's standard spellings,
    and for 3800 it finds none, so without this the next run of a routine
    rebuild step would show `Ashborn-in- The-Peak` again and nothing would
    say why. Read off the corpus, not the ledger's status (`_holds`); an
    unreadable ledger raises."""
    from etl import refile
    path = path or PLACED_LEDGER
    return {r["slug"] for r in refile.read_day_ledger(path)
            if r["table"] == "locations" and r["column"] == "display_name"
            and r.get("status") != "withdrawn"
            and refile._holds(conn, r) == "new"}


def placed_place_keys(conn: sqlite3.Connection,
                      path: str | None = None) -> set[str]:
    """The names (lowercased `canonical_name`) of the locations whose point
    `--place` wrote and THIS corpus still holds.

    A point makes a name trusted (`_existing`), and a trusted name is what
    a rarer spelling within two letters is folded into. Placed, 3800 gained
    two fold rules on the served corpus, `ashbourn-in- the-peak` and
    `ashborn- in-the peak` (the review of 2026-10-25, measured read-only):
    no entry moved, only because every entry reading them is on 3800 or
    held by `data/aalt/place_left_nowhere.csv`, and a fold the next link
    pass made would be one `--revert-placed` cannot take back. So a placed
    location is folded into exactly as it was before it was placed: not
    at all, as `written_place_keys` holds a written one."""
    from etl import refile
    path = path or PLACED_LEDGER
    slugs = {r["slug"] for r in refile.read_day_ledger(path)
             if r["table"] == "locations"
             and r["column"] in ("latitude", "geocoding_source")
             and r.get("status") != "withdrawn"
             and refile._holds(conn, r) == "new"}
    if not slugs:
        return set()
    q = ",".join("?" * len(slugs))
    return {(n or "").lower() for (n,) in conn.execute(
        f"SELECT canonical_name FROM locations WHERE slug IN ({q})",
        sorted(slugs))}


def placing_proposals(conn: sqlite3.Connection, lid: int, name: str,
                      county: str | None, at: tuple[float, float],
                      source: str, because: str,
                      path: str | None = None) -> list[dict]:
    """-> one cell-ledger row per cell of location `lid` that changes: its
    shown name to `name` as the editors' index prints it, its county to
    `county`, and its point to `at` read from `source`. [] when the corpus
    holds every cell already.

    Refused (`NotThisRepair`, nothing proposed): without `because` (where
    the index prints it: decision 4); without a `wikidata:Q<id>` source; a
    point off the earth; no location `lid`; a location placed by anything
    but this ledger (its point is another pass's to answer for); a name the
    location's own readings never write (its canonical name and its
    variant rows: a place is not shown under a name nothing filed under it
    reads); and a name another location carries or shows (relink to it).
    The id, the slug and `canonical_name` never move (`_PLACED`)."""
    from etl import refile
    from etl.refile import _as_written
    name = (name or "").strip()
    if not (because or "").strip():
        raise NotThisRepair("say where the editors' index prints the place"
                            " (--because): decision 4 asks the index first,"
                            " and the ledger carries the evidence")
    if not AUTHORITY.match(source or ""):
        raise NotThisRepair(f"{source!r} is no authority: the point is read"
                            " from wikidata:Q<id>, not typed")
    lat, lon = at
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise NotThisRepair(f"({lat}, {lon}) is no point on the earth")
    if not plausible(name):
        raise NotThisRepair(f"{name!r} is no place name")
    # Left out, the county the location has stands: `"county": county or
    # ""` wrote a county away (the review of 2026-10-25, measured on the
    # fixture: 'Derby' -> NULL beside `county_source='printed-index'`).
    if county is not None and not county.strip():
        raise NotThisRepair("--county names no county: leave it out to keep"
                            " the one the location has")
    have_cols = _location_columns(conn)
    # `etl.indexnames` adds the shown-name columns; without them the name
    # would be dropped and only the county and point written, silently
    # (the second review of 2026-10-25)
    if not {"display_name", "display_source"} <= set(have_cols):
        raise NotThisRepair("locations has no display_name column: run"
                            " etl.indexnames first, which adds it")
    cols = [c for c in _PLACED if c in have_cols]
    got = conn.execute(f"SELECT slug, canonical_name, {', '.join(cols)} FROM"
                       " locations WHERE id=?", (lid,)).fetchone()
    if got is None:
        raise NotThisRepair(f"no location has the id {lid}")
    slug, canon = got[0], got[1]
    have = {c: _as_written(v) for c, v in zip(cols, got[2:])}
    ledger = [r for r in refile.read_day_ledger(path or PLACED_LEDGER)
              if r.get("status") != "withdrawn"]
    mine = {r["column"] for r in ledger if r["table"] == "locations"
            and r["slug"] == slug and refile._holds(conn, r) == "new"}
    if have.get("latitude") and "latitude" not in mine:
        raise NotThisRepair(
            f"location {lid} ({canon!r}) is placed already, from"
            f" {have.get('geocoding_source') or 'nothing recorded'}: a point"
            " this did not write is another pass's to answer for")
    reads = {(canon or "").lower()}
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND"
                    " name='location_variants'").fetchone():
        reads |= {(v or "").lower() for (v,) in conn.execute(
            "SELECT variant_name FROM location_variants WHERE"
            " location_id=?", (lid,))}
    if name.lower() not in reads:
        raise NotThisRepair(
            f"nothing filed under location {lid} ({canon!r}) reads {name!r}:"
            " a place is shown under a name its own readings write")
    taken = conn.execute(
        "SELECT id, canonical_name FROM locations WHERE id<>? AND"
        " (lower(canonical_name)=lower(?) OR lower(COALESCE(display_name,"
        " ''))=lower(?))", (lid, name, name)).fetchone()
    if taken:
        raise NotThisRepair(
            f"location {taken[0]} ({taken[1]!r}) already carries or shows"
            f" {name!r}: relink to it (--relink ... --to {taken[0]})")
    want = {"display_name": name, "display_source": PLACED_DISPLAY_SOURCE,
            "county": county.strip() if county is not None
            else have.get("county", ""),
            "latitude": _as_written(float(lat)),
            "longitude": _as_written(float(lon)), "geocoding_source": source,
            "geocoding_confidence": _as_written(AUTHORITY_CONFIDENCE)}
    why = (f"location {lid}, read {canon!r}, is the editors' {name!r}"
           + (f" [{county.strip()}]" if county else "")
           + f"; its point read from {source}: {because.strip()}")
    return [{"table": "locations", "row_id": str(lid), "slug": slug,
             "column": c, "old": have[c], "new": want[c], "why": why,
             "status": "proposed", "proposed_by": PLACE_NAMER,
             "decided_by": "", "note": ""}
            for c in cols if have[c] != want[c]]


def place_location(conn: sqlite3.Connection, cells: list[dict],
                   path: str | None = None, write: bool = True) -> int:
    """Write the cells, every original on disk first (`refile.write_cells`),
    every other location the ledger records kept as it is."""
    from etl import refile
    path = path or PLACED_LEDGER
    mine = {c["slug"] for c in cells}
    keep = frozenset(r["slug"] for r in refile.read_day_ledger(path)) - mine
    return refile.write_cells(conn, cells, path, decided_by=PLACE_NAMER,
                              undo="--revert-placed", write=write, keep=keep,
                              owner=PLACE_NAMER)


def revert_placed(conn: sqlite3.Connection,
                  path: str | None = None) -> tuple[int, list[str]]:
    """Put back every cell the ledger wrote that this corpus still holds as
    written; a cell a later pass changed (a curator's county) is left and
    named (`refile.revert_cells`)."""
    from etl import refile
    return refile.revert_cells(conn, path or PLACED_LEDGER,
                               owner=PLACE_NAMER)


def placed_held(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """What THIS corpus holds of every location the ledger named and placed,
    one location its cells together (`refile.entries_held`)."""
    from etl import refile
    return refile.entries_held(conn, path or PLACED_LEDGER)


def _main_placing(args) -> int:
    path = args.ledger or PLACED_LEDGER
    if args.revert_placed:
        conn = db_connect(args.db)
        try:
            n, left = revert_placed(conn, path)
        except (RuntimeError, ValueError) as e:
            print(f"NOT PUT BACK: {e}", file=sys.stderr)
            return 2
        print(f"put back {n} cell{'' if n == 1 else 's'} from {path}")
        for s in left:
            print(f"  LEFT {s}")
        if n:
            print(PLACED_COMPANIONS)
        return 0
    try:
        lat, lon = (float(x) for x in (args.at or "").split(","))
    except ValueError:
        print("--at takes LAT,LON as read from the authority. Nothing"
              " written.", file=sys.stderr)
        return 2
    conn = db_connect(args.db, readonly=not args.apply)
    try:
        cells = placing_proposals(conn, args.place, args.name, args.county,
                                  (lat, lon), args.source, args.because, path)
    except NotThisRepair as e:
        print(f"REFUSED: {e}. Nothing written.", file=sys.stderr)
        return 1
    except ValueError as e:
        print(f"NOT WRITTEN: {e}", file=sys.stderr)
        return 2
    for c in cells:
        print(f"  {c['slug']} {c['column']}: {c['old']!r} -> {c['new']!r}")
    print(f"{len(cells)} cell{'' if len(cells) == 1 else 's'} of location"
          f" {args.place} to write" + ("" if cells else ": held already"))
    if not args.apply:
        return 0
    try:
        n = place_location(conn, cells, path)
    except (RuntimeError, ValueError) as e:
        print(f"NOT WRITTEN: {e}", file=sys.stderr)
        return 1
    print(f"wrote {n} cell{'' if n == 1 else 's'}; every original is in"
          f" {path}")
    if n:
        print(PLACED_COMPANIONS)
    return 0


PLACED_COMPANIONS = """
A place was named, placed or put back. Run these next, in order:

    python3 -m etl.precompute <db>              # the county facet, place summaries
  and stamp_corpus. No link moves, so no stored count does.
"""


def _main_place(args) -> int:
    path = args.ledger or PLACE_LEDGER
    if args.revert_places:
        conn = db_connect(args.db)
        try:
            n, left = revert_places(conn, path)
        except (RuntimeError, ValueError) as e:
            print(f"NOT TAKEN BACK: {e}", file=sys.stderr)
            return 2
        print(f"took back {n} place{'' if n == 1 else 's'} from {path}")
        for s in left:
            print(f"  LEFT {s}")
        if n:
            print(RELINK_COMPANIONS)
        return 0
    try:
        lat, lon = (float(x) for x in (args.at or "").split(","))
    except ValueError:
        print("--at takes LAT,LON as read from the authority. Nothing"
              " written.", file=sys.stderr)
        return 2
    conn = db_connect(args.db, readonly=not args.apply)
    try:
        row = place_proposal(conn, args.write_place, args.county, (lat, lon),
                             args.source, args.because, path, args.reading)
    except NotThisRepair as e:
        print(f"REFUSED: {e}. Nothing written.", file=sys.stderr)
        return 1
    except ValueError as e:
        print(f"NOT WRITTEN: {e}", file=sys.stderr)
        return 2
    held = place_holds(conn, row)
    print(f"{row['canonical_name']!r} ({row['county'] or 'no county'}) at"
          f" {row['latitude']}, {row['longitude']} from"
          f" {row['geocoding_source']}: location {row['id']}"
          + {"new": ", written already",
             "changed": ", written already and changed since: "
             + "; ".join(place_changes(conn, row) or []),
             "other": ", which another row holds"}.get(held, ""))
    if not args.apply:
        return 0
    try:
        n = write_place(conn, row, path)
    except (RuntimeError, ValueError) as e:
        print(f"NOT WRITTEN: {e}", file=sys.stderr)
        return 1
    print(f"wrote {n} place{'' if n == 1 else 's'}; the row is in {path}."
          f" Now relink what reads it: python3 -m etl.placelink <db> --relink"
          f" {(args.reading or row['canonical_name'])!r} --to {row['id']}"
          f" --because"
          " \"<the scans>\" --apply")
    return 0


def _main_relink(args) -> int:
    path = args.ledger or RELINK_LEDGER
    if args.revert:
        conn = db_connect(args.db)
        try:
            n, skipped = revert_relinks(conn, path)
        except (RuntimeError, ValueError) as e:
            print(f"NOT PUT BACK: {e}", file=sys.stderr)
            return 2
        print(f"put back {n} cell{'' if n == 1 else 's'} from {path}")
        for s in skipped:
            print(f"  LEFT {s}")
        if n:
            print(RELINK_COMPANIONS)
        return 0
    conn = db_connect(args.db, readonly=not args.apply)
    only = frozenset(args.only) if args.only is not None else None
    try:
        cells, got = relink_proposals(conn, args.relink, args.to,
                                      args.because, only)
    except NotThisRepair as e:
        print(f"REFUSED: {e}. Nothing written.", file=sys.stderr)
        return 1
    names = got["names"]
    entries = [c for c in cells if c["table"] == "entries"]
    if got["from"] is None:
        print(f"{args.relink!r}: no variant row carries it; the"
              f" {len(entries)} entr{'y' if len(entries) == 1 else 'ies'}"
              + (" named by --only" if only is not None else
                 " reading it and linked nowhere")
              + f" go to {names.get(got['to'])!r} ({got['to']})"
              + ("" if entries else ": nothing to move"))
        for c in entries:
            print(f"    {c['slug']}")
        for slug, lid in got["left"]:
            print(f"  LEFT {slug}: linked to {lid}, not nowhere")
        for slug in got["unnamed"]:
            # whether it WAS recorded is said after the write (N2)
            print(f"  LEFT {slug}: linked nowhere, not named by --only"
                  + ("" if args.apply else "; --apply records it so the"
                     " link pass leaves it nowhere"))
        for slug in got["already"]:
            print(f"  ALREADY {slug}: linked to {got['to']} already,"
                  " nothing to move")
        if not entries and not (args.apply and got["unnamed"]):
            return 0
    elif got["from"] == got["to"]:
        print(f"{args.relink!r} is linked to {names.get(got['to'])!r}"
              f" ({got['to']}) already: nothing to move")
        return 0
    else:
        print(f"{args.relink!r}: linked to {names.get(got['from'])!r}"
              f" ({got['from']}); to go to {names.get(got['to'])!r}"
              f" ({got['to']})")
        print(f"  {len(cells) - len(entries)} variant row and"
              f" {len(entries)} entr{'y' if len(entries) == 1 else 'ies'}"
              " move:")
        for c in entries:
            print(f"    {c['slug']}")
        for slug, lid in got["left"]:
            print(f"  LEFT {slug}: linked to {names.get(lid, lid)!r}, not"
                  f" {names.get(got['from'])!r}")
    if not args.apply:
        return 0
    # What --only left is written first: it only prevents a link, so it is
    # right whether or not the cells below are written.
    if got["unnamed"]:
        if args.ledger is not None and args.left_ledger is None:
            print("--ledger names a relink ledger of its own, so name the"
                  " ledger of the entries this leaves with --left-ledger:"
                  f" the default is the tracked {LEFT_LEDGER}. Nothing"
                  " written.", file=sys.stderr)
            return 2
        left = args.left_ledger or LEFT_LEDGER
        try:
            k = record_left(conn, args.relink, args.to, got["unnamed"],
                            args.because, left)
        except (NotThisRepair, ValueError) as e:
            print(f"NOT WRITTEN: {e}", file=sys.stderr)
            return 1
        print(f"recorded {k} entr{'y' if k == 1 else 'ies'} left nowhere"
              f" in {left}" + ("" if k == len(got["unnamed"]) else
                               f"; {len(got['unnamed']) - k} recorded there"
                               " already, kept as they stand")
              + ", so the link pass leaves them nowhere")
    if not cells:
        return 0
    try:
        n = apply_relink(conn, cells, path)
    except (RuntimeError, ValueError) as e:
        print(f"NOT WRITTEN: {e}"
              + (f" (the entries left nowhere were recorded first, in"
                 f" {args.left_ledger or LEFT_LEDGER}; a record only holds"
                 " a link back)" if got["unnamed"] else ""),
              file=sys.stderr)
        return 1
    print(f"wrote {n} cell{'' if n == 1 else 's'}; every original is in"
          f" {path}")
    if n:
        print(RELINK_COMPANIONS)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.placelink", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("db")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--relink", metavar="READING",
                    help="move this written place, and every entry linked"
                    " through its variant record, to --to")
    ap.add_argument("--to", type=int, metavar="LOCATION_ID")
    ap.add_argument("--only", action="append", default=None, metavar="SLUG",
                    help="with --relink of a reading no variant row carries:"
                    " move only this entry (repeatable), and leave every"
                    " other entry reading it, by name")
    ap.add_argument("--left-ledger", default=None, metavar="CSV",
                    help="with --relink and --only: where --apply records"
                    f" the entries it leaves (default {LEFT_LEDGER}; required"
                    " beside --ledger, so a rehearsal never writes the"
                    " tracked file)")
    ap.add_argument("--because", default=None,
                    help="what the scans print: written into every ledger row")
    ap.add_argument("--revert", action="store_true",
                    help="put back every link the relink ledger records")
    ap.add_argument("--ledger", default=None,
                    help=f"the relink ledger (default {RELINK_LEDGER}), or"
                    f" with --write-place the place ledger (default"
                    f" {PLACE_LEDGER}), or with --place its own (default"
                    f" {PLACED_LEDGER})")
    ap.add_argument("--write-place", metavar="NAME", default=None,
                    help="write ONE location, named as the editors' index"
                    " prints it, its point read from --source")
    ap.add_argument("--county", default=None)
    ap.add_argument("--at", default=None, metavar="LAT,LON")
    ap.add_argument("--source", default=None, metavar="wikidata:Q<id>")
    ap.add_argument("--reading", default=None, metavar="READING",
                    help="with --write-place: the reading the place is"
                    " written for, where the margin does not print the"
                    " index's name whole")
    ap.add_argument("--revert-places", action="store_true",
                    help="take back every location the place ledger wrote"
                    " that nothing links to")
    ap.add_argument("--place", type=int, metavar="LOCATION_ID", default=None,
                    help="name and place a location already in the corpus,"
                    " unplaced: --name as the editors' index prints it,"
                    " --county, its point --at read from --source; its id,"
                    " slug and canonical name never move")
    ap.add_argument("--name", default=None, metavar="NAME",
                    help="with --place: the name the location is shown under")
    ap.add_argument("--revert-placed", action="store_true",
                    help="put back every cell the --place ledger wrote"
                    f" (default {PLACED_LEDGER})")
    ap.add_argument("--only-entries", metavar="CSV", default=None,
                    help="the link pass for the entries a ledger names by"
                    " slug (its `acted` rows where it has a status column),"
                    " each only where it is linked nowhere, and nothing"
                    " else: an insert's companion (link_places' `only`)")
    args = ap.parse_args(argv)
    if not os.path.exists(args.db):
        print(f"no corpus at {args.db}", file=sys.stderr)
        return 2
    if args.only_entries is not None:
        # the link pass's own narrow mode: every other mode's flags are
        # refused, so none of them falls through to it or it to them
        if (args.relink is not None or args.revert or args.to is not None
                or args.only is not None or args.left_ledger is not None
                or args.because is not None or args.ledger is not None
                or args.write_place is not None or args.revert_places
                or args.place is not None or args.revert_placed
                or args.name is not None or args.county is not None
                or args.at is not None or args.source is not None
                or args.reading is not None):
            print("--only-entries runs the link pass for the entries it"
                  " names and takes no other mode's flags. Nothing written.",
                  file=sys.stderr)
            return 2
        from .cli import entry_ids_for, slugs_from
        try:
            slugs = slugs_from(args.only_entries)
        except (OSError, ValueError) as e:
            print(f"{e}. Nothing written.", file=sys.stderr)
            return 2
        conn = db_connect(args.db)
        try:
            ids = entry_ids_for(conn, slugs)
        except ValueError as e:
            print(f"{e}. Nothing written.", file=sys.stderr)
            conn.close()
            return 2
        link_places(conn, gazetteer_for(args.db), apply=args.apply,
                    only=frozenset(ids))
        conn.close()
        return 0
    # Before the other modes: --county, --at and --source are --write-place's
    # flags too, and a --place that fell through to the checks below would
    # be refused under its name, or worse, reach the whole link pass.
    if args.name is not None and args.place is None:
        print("--name belongs to --place. Nothing written.", file=sys.stderr)
        return 2
    if args.place is not None or args.revert_placed:
        if (args.relink is not None or args.revert or args.to is not None
                or args.only is not None or args.left_ledger is not None
                or args.write_place is not None or args.revert_places
                or args.reading is not None):
            print("--place and --revert-placed name and place a location"
                  " already in the corpus; they take no --relink, --to,"
                  " --only, --left-ledger, --revert, --write-place,"
                  " --revert-places or --reading. Nothing written.",
                  file=sys.stderr)
            return 2
        if args.ledger is not None and not args.ledger.strip():
            print("--ledger names no file. Nothing written.", file=sys.stderr)
            return 2
        if args.revert_placed and (
                args.place is not None or args.apply
                or args.because is not None or args.name is not None
                or any(v is not None for v in (args.county, args.at,
                                               args.source))):
            print("--revert-placed puts back the whole --place ledger; it"
                  " takes only --ledger. Nothing written.", file=sys.stderr)
            return 2
        if args.place is not None and (args.name is None or args.at is None
                                       or args.source is None):
            print("--place needs --name, --at LAT,LON and --source"
                  " wikidata:Q<id>. Nothing written.", file=sys.stderr)
            return 2
        return _main_placing(args)
    placing = args.write_place is not None or args.revert_places
    own = (args.county, args.at, args.source, args.reading)
    if placing and (args.relink is not None or args.revert
                    or args.to is not None or args.only is not None
                    or args.left_ledger is not None):
        print("--write-place and --revert-places write a place, not a link;"
              " they take no --relink, --to, --only, --left-ledger or"
              " --revert. Nothing written.", file=sys.stderr)
        return 2
    # It records what --only leaves, so it means nothing without --only.
    if args.left_ledger is not None and (args.relink is None
                                         or args.only is None):
        print("--left-ledger records the entries a --relink with --only"
              " leaves; without both it would record nothing. Nothing"
              " written.", file=sys.stderr)
        return 2
    # A ledger flag naming nothing fell back to the tracked file:
    # `--ledger <scratch> --left-ledger ""`, an unset variable in a
    # script, wrote the tracked record (the review of 2026-10-25, F2).
    for flag, value in (("--ledger", args.ledger),
                        ("--left-ledger", args.left_ledger)):
        if value is not None and not value.strip():
            print(f"{flag} names no file. Nothing written.", file=sys.stderr)
            return 2
    if args.left_ledger is not None:
        # Naming a record of its own is a rehearsal, and the relink beside
        # it would write the tracked relink ledger and the corpus (F2's
        # mirror); and a record written over another tool's ledger keeps
        # seven of its columns (F1).
        if args.ledger is None:
            print("--left-ledger names a rehearsal's record, so name its"
                  f" relink ledger with --ledger too: the default is the"
                  f" tracked {RELINK_LEDGER}. Nothing written.",
                  file=sys.stderr)
            return 2
        mine = os.path.realpath(args.left_ledger)
        if mine in {os.path.realpath(p) for p in (args.ledger, RELINK_LEDGER,
                                                  PLACE_LEDGER)}:
            print("--left-ledger names a relink or place ledger; it takes a"
                  " ledger of its own. Nothing written.", file=sys.stderr)
            return 2
    if args.revert_places and (args.write_place is not None or args.apply
                               or args.because is not None
                               or any(v is not None for v in own)):
        print("--revert-places takes back the whole place ledger; it takes"
              " only --ledger. Nothing written.", file=sys.stderr)
        return 2
    if args.write_place is not None:
        if args.at is None or args.source is None:
            print("--write-place needs --at LAT,LON and --source"
                  " wikidata:Q<id>. Nothing written.", file=sys.stderr)
            return 2
        return _main_place(args)
    if args.revert_places:
        return _main_place(args)
    # A place's own flags with no --write-place would fall through to the
    # whole link pass, as a relink's did (below).
    if any(v is not None for v in own):
        print("--county, --at, --source and --reading belong to"
              " --write-place; without it this would run the whole link"
              " pass. Nothing written.", file=sys.stderr)
        return 2
    if args.revert and (args.relink is not None or args.apply
                        or args.to is not None or args.because is not None
                        or args.only is not None):
        print("--revert puts back the whole relink ledger; it takes no"
              " --relink, --to, --only, --because or --apply. Nothing"
              " written.", file=sys.stderr)
        return 2
    # A relink's own flags with no --relink are an operator who forgot it,
    # and without this they fell through to the whole link pass below:
    # `--to 9 --because "..." --apply` re-linked every place in the corpus
    # and exited 0 (the independent review of 2026-10-07).
    if not args.revert and args.relink is None and (
            args.to is not None or args.because is not None
            or args.ledger is not None or args.only is not None):
        print("--to, --only, --because and --ledger belong to --relink (or"
              " --ledger to --revert); without one this would run the whole"
              " link pass. Nothing written.", file=sys.stderr)
        return 2
    if args.relink is not None or args.revert:
        if args.relink is not None and args.to is None:
            print("--relink needs --to LOCATION_ID. Nothing written.",
                  file=sys.stderr)
            return 2
        return _main_relink(args)
    conn = db_connect(args.db)
    link_places(conn, gazetteer_for(args.db), apply=args.apply)
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
