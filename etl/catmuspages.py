"""The page CATMuS read, beside each entry of six Latin record editions.

WHY THIS EXISTS. Six volumes here are the Record Commission's editions of the
rolls themselves, printed in the clerks' abbreviated Latin: Rotuli Litterarum
Clausarum I and II, Rotuli Chartarum, Excerpta e Rotulis Finium I and II and
Rotuli de Oblatis et Finibus. Their stored text is the Internet Archive's OCR
(Tesseract 5.3.0 by the Archive's own record for five of them; the Rotuli
Chartarum records no engine), and it reads the abbreviations as letters it
knows: a Close Roll writ is stored as "Rex R. Vié de Abizun 4€. Mandam? vob
rogantes" where CATMuS reads "REX R. Viẽ de Abizun te. Mandamꝯ vob rogantes"
(`rotuli-litterarum-clausarum-vol-1-03125`). Between 24 and 28 November 2026
the CATMuS-Print Large model (Simon Gabay, Université de Genève, CC BY 4.0,
doi 10.5281/zenodo.10592716) read their 3,866 pages again
(`scripts/catmus_read.py`; the readings are in `data/catmus.nosync/`).
Counting combining marks and the letters ꝑ ꝓ ꝗ ꝙ ⁊ ꝟ ꝯ ꝵ, CATMuS keeps 23.59
per thousand characters where the stored text keeps 12.83, many of those an é
or a ü standing for a mark, and the Rotuli Chartarum's stored text keeps none.

WHAT IT DOES, AND WHAT IT NEVER DOES. The owner's rule of 6 August -- "if
something is copied twice, we want to have BOTH copies ... OK to indicate but
NOT to fully delete/erase" -- and her decision of 1 December, "keep both but
put CATMUS first as visible as possible", settle the shape: CATMuS's reading is
ADDED beside the stored one, never written over it. This pass writes two tables
of its own and a ledger, and nothing else. `entries` is never written, and the
pass proves it inside its own write: every row of `entries` is hashed before
and after under one immediate transaction, which no other writer can enter, and
a difference rolls the whole write back. So no date, regnal year or place
derived from the stored text moves, because every parser keeps reading what it
read before.

HOW AN ENTRY FINDS ITS PAGE. No entry of these volumes records its page
(`leaf` and `page_number` are empty for all 21,266), so the page is found from
the entry's own words and the book's order, and refused where the two do not
agree:

1. ANCHOR: an entry whose rare words (on at most RARE of the volume's pages)
   mostly name one page, no other page as often, is pinned to that page.
2. ORDER: entries are in book order (the number ending every slug), so the
   pins must never go backwards. Only the longest run of pins that does not is
   kept; a pin off it is a wrong pin, and its entry is placed as if unpinned.
3. BETWEEN: an entry between two kept pins is placed on their page if they
   share one, on both if they sit on consecutive pages (the entry may turn the
   page), and refused if they are further apart, or if it lies before the
   first pin or after the last.
4. WITNESS: an entry's own words must sit at least as well on the page or
   pages given as on the page either side of them. A pin they do not witness
   anchors nothing, so the entries between pins are placed only between pins
   their own words hold; then every placement is asked again, and one that
   fails is refused, naming the page its words prefer.

Measured on Rotuli Litterarum Clausarum I before any of this was written,
words alone pinned 33.2% of 11,878 entries to one page, and 99.4% of those pins
lay on one run that never goes backwards. The settings RARE, MIN_RARE and SHARE
were chosen on a tuning split, each volume's first half, and what they place
is measured on its second half: `TUNING` below records both.

WHAT IT PLACES, on the served corpus on 7 December 2026: 20,206 of 21,266
entries (95.0%), 9,675 pinned by their own words, 6,698 on one page between
pins and 3,833 across a page turn; 1,060 refused by name, 420 of them in
Excerpta e Rotulis Finium II and 290 in Rotuli Litterarum Clausarum II.
Checked by a negative control on the entries placed by order alone, whose
words never chose their page (300 drawn per volume, all 89 of Rotuli de
Oblatis's): their words sit on the page given at a median of 0.60 to 0.71 by
volume and on a random page more than five away at 0.12 to 0.24, and the page
given wins 1,585 of 1,589 draws.

WHAT IT DOES NOT MEND. CATMuS read each page line by line, and where these
editions print two columns side by side it sometimes reads across them. The
stored text witnesses the order: placing CATMuS's lines in it by words both
readings print once, 140 of 598 pages of Rotuli Litterarum Clausarum I that
hold six such lines have more than 15% of them off its order (the median page
8%), and 8 to 29 pages of each other volume (3% to 15%). A page is shown as
CATMuS read it, with a sentence saying so and a link to its scan.

A placement acts at once: it overwrites nothing, and `--revert` drops both
tables. A person disposes in the ledger. A row they mark `rejected` shows its
entry no page, and its pin anchors no neighbour; a row they mark `confirmed`
shows the leaves its `leaves` column names. Either is kept as they left it,
found again by its slug (an entry's id is a rowid, and a rebuild renumbers
them), however the file spells the status.

    python3 -m etl.catmuspages <db>               # report, writes nothing
    python3 -m etl.catmuspages <db> --apply       # both tables, then the ledger
    python3 -m etl.catmuspages <db> --revert      # drop both tables

Where no readings directory stands (`data/` is not code, so every fresh
checkout and worktree), the pass says so and writes nothing, so a rebuild runs
on; `etl.verify` then fails a corpus that lacks the layer.

The database is a required argument: there is no default, and no default to
the served corpus (`etl/cli.py` records why).
"""
from __future__ import annotations

import argparse
import bisect
import collections
import csv
import glob
import hashlib
import os
import re
import sqlite3
import sys
import unicodedata

from etl.db import connect, table_exists
from etl.io import ACTED, CONFIRMED, REJECTED, status_of

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATMUS_DIR = os.path.join(ROOT, "data", "catmus.nosync")
LEDGER = os.path.join(ROOT, "data", "aalt", "catmus_page_placements.csv")
MODEL = "CATMuS-Print Large (Simon Gabay, Université de Genève), doi 10.5281/zenodo.10592716"
DECIDED_BY = "etl.catmuspages"
LEDGER_FIELDS = ["entry_id", "slug", "volume_code", "leaves", "how", "why",
                 "status", "decided_by"]
REFUSED = "refused"
PERSONS = (REJECTED, CONFIRMED)     # a person's verdicts: kept as they stand

WORD = re.compile(r"[a-z]{4,}")
RARE = 6        # a word on at most this many pages can pin a page
MIN_RARE = 1    # an entry needs at least this many rare words to be pinned
SHARE = 0.6     # the pinned page must hold at least this share of them

# How those three were chosen, again on 7 December 2026 after the code review
# made unwitnessed pins anchor nothing. Every volume is aligned whole and
# scored in two halves by book order: the settings are chosen on each volume's
# first half and reported on its second. The score is what a reader is shown,
# the placements the witness keeps. The policy, the owner's to move: no setting
# may be less precise than the first, hand-set one (3, 2, 0.6) by a stricter
# witness than the pass's own, under which no page within three either side
# may hold more of the entry's words than the page given. The looser settings
# show more and miss the bar by a few entries in ten thousand: 6, 1, 0.4 holds
# 99.465% on the tuning halves and shows 10,245 held out (96.3%) at 99.06%.
TUNING = {
    "grid": "89 settings: RARE 2-6 x MIN_RARE 1-3 x SHARE 0.5-0.9, and RARE 6,"
            " 8, 10, 15, 25 x MIN_RARE 1 x SHARE 0.3-0.5",
    "policy": "strict witness on the tuning halves at least the hand-set"
              " 3, 2, 0.6's: 10,014 of 10,065 (99.49%)",
    "tuning halves": "10,294 of 10,632 entries shown, 99.52% strict",
    "held-out halves": "9,912 of 10,634 shown (93.2%), 99.04% strict;"
                       " the hand-set 9,675 (91.0%), 99.03%",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS catmus_pages (
    volume_id INTEGER NOT NULL,
    leaf      INTEGER NOT NULL,
    text      TEXT    NOT NULL,
    model     TEXT    NOT NULL,
    PRIMARY KEY (volume_id, leaf)
);
CREATE TABLE IF NOT EXISTS entry_catmus_pages (
    entry_id  INTEGER NOT NULL,
    volume_id INTEGER NOT NULL,
    leaf      INTEGER NOT NULL,
    how       TEXT    NOT NULL,
    PRIMARY KEY (entry_id, leaf)
);
CREATE INDEX IF NOT EXISTS entry_catmus_pages_entry ON entry_catmus_pages(entry_id);
"""


def fold(text: str) -> str:
    """CATMuS writes diplomatic Unicode and the stored text bare letters with
    stray accents: strip combining marks and map the abbreviation letters so
    the two readings meet."""
    t = unicodedata.normalize("NFD", text)
    t = "".join(ch for ch in t if unicodedata.category(ch) != "Mn")
    t = t.translate(str.maketrans({"ꝑ": "p", "ꝓ": "p", "ꝗ": "q",
                                   "ꝙ": "q", "⁊": "et"}))
    return t.lower()


def words(text: str | None) -> list[str]:
    return WORD.findall(fold(text or ""))


def load_pages(volume_dir: str) -> dict[int, str]:
    pages = {}
    for f in glob.glob(os.path.join(volume_dir, "*.cat.txt")):
        m = re.search(r"_leaf(\d+)\.cat\.txt$", f)
        if m:
            with open(f, encoding="utf-8", errors="replace") as fh:
                pages[int(m.group(1))] = fh.read()
    return pages


def entry_number(slug: str) -> int:
    m = re.search(r"-(\d+)$", slug)
    return int(m.group(1)) if m else -1


def longest_non_decreasing(seq: list[int]) -> set[int]:
    """Indices of one longest non-decreasing subsequence of `seq`."""
    tails: list[int] = []
    tail_idx: list[int] = []
    prev = [-1] * len(seq)
    for i, v in enumerate(seq):
        k = bisect.bisect_right(tails, v)
        if k:
            prev[i] = tail_idx[k - 1]
        if k == len(tails):
            tails.append(v)
            tail_idx.append(i)
        else:
            tails[k] = v
            tail_idx[k] = i
    keep: set[int] = set()
    i = tail_idx[-1] if tail_idx else -1
    while i != -1:
        keep.add(i)
        i = prev[i]
    return keep


def _row(eid, slug, leaves=(), how=REFUSED, why=""):
    return {"entry_id": eid, "slug": slug, "leaves": list(leaves), "how": how,
            "why": why}


def _sits_better(own: set, leaves, page_words: dict) -> tuple[int, int] | None:
    """(words, leaf) of a page either side of `leaves` that holds more of an
    entry's words than any page given, else None. A comparison, so it has no
    setting, and a tie keeps the pages given."""
    given = max(len(own & page_words[leaf]) for leaf in leaves)
    sides = [leaf for leaf in (min(leaves) - 1, max(leaves) + 1) if leaf in page_words]
    better = max(((len(own & page_words[leaf]), leaf) for leaf in sides), default=(-1, None))
    return better if better[0] > given else None


def _because(better, given_words: int) -> str:
    return f"its words sit better on leaf {better[1]} ({better[0]} against {given_words})"


def align(entries, pages, rare=RARE, min_rare=MIN_RARE, share=SHARE,
          unpinned=frozenset()) -> list[dict]:
    """One volume's entries, (entry_id, slug, entry_text), each placed on its
    page or pages with how, or refused with why: steps 1 to 3 of the module
    docstring, with step 4 asked of the pins before anything is placed between
    them. An entry whose slug is in `unpinned` (a person rejected its page)
    pins nothing."""
    page_words = {leaf: set(words(text)) for leaf, text in pages.items()}
    inv: dict[str, set[int]] = collections.defaultdict(set)
    for leaf, ws in page_words.items():
        for w in ws:
            inv[w].add(leaf)

    unordered = [e for e in entries if entry_number(e[1]) < 0]
    order = sorted((e for e in entries if entry_number(e[1]) >= 0),
                   key=lambda e: entry_number(e[1]))
    pins: list[tuple[int, int]] = []
    for pos, (_id, slug, text) in enumerate(order):
        if slug in unpinned:
            continue
        rare_words = [w for w in set(words(text)) if 0 < len(inv.get(w, ())) <= rare]
        if not rare_words or len(rare_words) < min_rare:
            continue
        votes = collections.Counter(p for w in rare_words for p in inv[w])
        top = votes.most_common(2)
        n1 = top[0][1]
        n2 = top[1][1] if len(top) > 1 else 0
        if n1 / len(rare_words) >= share and n1 > n2:
            pins.append((pos, top[0][0]))

    kept = longest_non_decreasing([p for _, p in pins])
    off_order = {pins[i][0] for i in range(len(pins)) if i not in kept}
    anchors, unheld = {}, {}
    for i in sorted(kept):
        pos, page = pins[i]
        own = set(words(order[pos][2]))
        better = _sits_better(own, [page], page_words)
        if better:
            unheld[pos] = _because(better, len(own & page_words[page]))
        else:
            anchors[pos] = page
    positions = sorted(anchors)

    out = [_row(e[0], e[1], why="its slug gives no place in the book's order")
           for e in unordered]
    for pos, (eid, slug, _text) in enumerate(order):
        if pos in anchors:
            out.append(_row(eid, slug, [anchors[pos]], "anchored"))
            continue
        k = bisect.bisect_left(positions, pos)
        before = positions[k - 1] if k else None
        after = positions[k] if k < len(positions) else None
        if before is None or after is None:
            row = _row(eid, slug, why="before the first anchor or after the last")
        else:
            a, b = anchors[before], anchors[after]
            if a == b:
                row = _row(eid, slug, [a], "between, one page")
            elif b == a + 1:
                row = _row(eid, slug, [a, b], "between, a page turn")
            else:
                row = _row(eid, slug, why=f"anchors {b - a} pages apart ({a} to {b})")
        notes = [n for n in (unheld.get(pos), "its own words pinned a page off"
                             " the book's order" if pos in off_order else None) if n]
        if notes:
            row["why"] = "; ".join([row["why"]] * bool(row["why"]) + notes)
        out.append(row)
    return out


def witness(rows: list[dict], pages: dict[int, str], texts: dict[int, str]) -> list[dict]:
    """Step 4 asked of every placement: refuse one whose entry's words sit
    better on the page either side of the pages it was given."""
    page_words = {leaf: set(words(text)) for leaf, text in pages.items()}
    out = []
    for r in rows:
        if r["leaves"]:
            own = set(words(texts.get(r["entry_id"])))
            better = _sits_better(own, r["leaves"], page_words)
            if better:
                given = max(len(own & page_words[leaf]) for leaf in r["leaves"])
                why = _because(better, given)
                r = _row(r["entry_id"], r["slug"],
                         why=f"{why}; {r['why']}" if r["why"] else why)
        out.append(r)
    return out


def read_ledger(path: str) -> dict[str, dict]:
    """The ledger as written, by slug; {} when there is none yet. Each row
    keeps its status as spelled and gains `_status`, read as `etl.io.status_of`
    reads one. Read as utf-8-sig, because a spreadsheet saves a BOM; a row with
    no slug (a cleared line) is skipped, and a slug named twice is an error,
    never a choice."""
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        missing = set(LEDGER_FIELDS) - set(reader.fieldnames or ())
        if missing:
            raise SystemExit(f"{path} lacks {sorted(missing)}")
        out: dict[str, dict] = {}
        for r in reader:
            slug = (r.get("slug") or "").strip()
            if not slug:
                continue
            if slug in out:
                raise SystemExit(f"{path} names {slug} twice")
            r["_status"] = status_of(r)
            out[slug] = r
    return out


def leaves_of(row: dict) -> list[int]:
    """The leaves a ledger row names, or a sentence naming the row."""
    try:
        return [int(x) for x in (row.get("leaves") or "").split()]
    except ValueError:
        raise SystemExit(f"the ledger row for {row.get('slug')} names leaves "
                         f"{row.get('leaves')!r}, not numbers") from None


def entries_digest(conn: sqlite3.Connection) -> str:
    """Every row and column of `entries`, hashed, so a write can prove it moved
    none of them."""
    h = hashlib.sha256()
    for row in conn.execute("SELECT * FROM entries ORDER BY id"):
        h.update(repr(tuple(row)).encode("utf-8"))
    return h.hexdigest()[:16]


def volumes_read(conn: sqlite3.Connection, catmus_dir: str) -> list[tuple[int, str, str]]:
    """(volume_id, volume_code, identifier) for every volume CATMuS read. A
    directory naming no volume, or more than one, is an error, never skipped."""
    out = []
    for ident in sorted(os.listdir(catmus_dir)):
        if not os.path.isdir(os.path.join(catmus_dir, ident)) or ident.startswith(("_", ".")):
            continue
        rows = conn.execute("SELECT id, volume_code FROM volumes WHERE volume_code LIKE ?",
                            (f"%_{ident}",)).fetchall()
        if len(rows) != 1:
            raise SystemExit(f"{ident}: {len(rows)} volumes match its name, not 1")
        out.append((rows[0][0], rows[0][1], ident))
    return out


def plan(conn: sqlite3.Connection, catmus_dir: str, ledger: str | None = None,
         rare=RARE, min_rare=MIN_RARE, share=SHARE) -> list[dict]:
    """Every volume CATMuS read: its pages, and each entry placed or refused,
    a person's verdict in the ledger standing over the machine's. A run that
    would read fewer volumes than the ledger names refuses, because writing it
    would take away every page of the volumes it missed."""
    if not os.path.isdir(catmus_dir):
        raise SystemExit(f"no CATMuS readings at {catmus_dir}")
    read = volumes_read(conn, catmus_dir)
    if not read:
        raise SystemExit(f"no volume read under {catmus_dir}: nothing to place")
    standing = read_ledger(ledger) if ledger else {}
    unread = sorted({r["volume_code"] for r in standing.values() if r.get("volume_code")}
                    - {code for _v, code, _i in read})
    if unread:
        raise SystemExit(f"the ledger names {', '.join(unread)}, which {catmus_dir} "
                         "does not hold: this run would take away their pages")
    decided = {slug: r for slug, r in standing.items() if r["_status"] in PERSONS}
    rejected = frozenset(s for s, r in decided.items() if r["_status"] == REJECTED)
    out, seen = [], set()
    for vid, code, ident in read:
        pages = load_pages(os.path.join(catmus_dir, ident))
        if not pages:
            raise SystemExit(f"{ident}: no pages read")
        ents = conn.execute("SELECT id, slug, entry_text FROM entries WHERE volume_id = ?",
                            (vid,)).fetchall()
        texts = {e[0]: e[2] for e in ents}
        rows = witness(align(ents, pages, rare, min_rare, share, unpinned=rejected),
                       pages, texts)
        for r in rows:
            d = decided.get(r["slug"])
            if d is None:
                continue
            r["decided"] = d
            if d["_status"] == REJECTED:
                r.update(leaves=[], how=REFUSED)
            else:
                named = leaves_of(d)
                if not named or any(leaf not in pages for leaf in named):
                    raise SystemExit(f"the ledger confirms {r['slug']} on leaves "
                                     f"{d['leaves']!r}, which {ident} was not read on")
                r.update(leaves=named, how=CONFIRMED)
        seen.update(r["slug"] for r in rows)
        out.append({"volume_id": vid, "volume_code": code, "identifier": ident,
                    "pages": pages, "rows": rows})
    # A person's verdict on an entry no volume holds now (a reparse took it)
    # is kept as it stands: it decides nothing here, and it is theirs.
    out[0]["kept"] = [r for s, r in decided.items() if s not in seen]
    return out


def report(plans: list[dict]) -> int:
    total = placed = 0
    for p in plans:
        if p.get("kept"):
            print(f"  {len(p['kept']):,} rows a person decided name no entry now: kept as they stand")
        hw = collections.Counter(r["how"] for r in p["rows"])
        n_placed = len(p["rows"]) - hw[REFUSED]
        n_people = sum(1 for r in p["rows"] if "decided" in r)
        total += len(p["rows"])
        placed += n_placed
        print(f"  {p['identifier'][:36]:36} {len(p['pages']):>5} pages "
              f"{n_placed:>6,} of {len(p['rows']):>6,} entries placed "
              f"({hw['anchored']:,} anchored, {hw['between, one page']:,} on one page, "
              f"{hw['between, a page turn']:,} at a page turn), {hw[REFUSED]:,} refused"
              + (f"; {n_people:,} as a person decided" if n_people else ""))
    print(f"  {placed:,} of {total:,} entries placed over {len(plans):,} volumes")
    return placed


def ledger_rows(plans: list[dict]) -> list[dict]:
    rows = []
    for p in plans:
        for d in p.get("kept", ()):
            rows.append({k: d.get(k, "") for k in LEDGER_FIELDS})
        for r in p["rows"]:
            if "decided" in r:
                # As the person left it, found again by slug: only the id and
                # volume code are this corpus's, so the row names its entry.
                row = {k: r["decided"].get(k, "") for k in LEDGER_FIELDS}
                row.update(entry_id=r["entry_id"], volume_code=p["volume_code"])
                rows.append(row)
                continue
            rows.append({"entry_id": r["entry_id"], "slug": r["slug"],
                         "volume_code": p["volume_code"],
                         "leaves": " ".join(str(x) for x in r["leaves"]),
                         "how": r["how"], "why": r["why"],
                         "status": REFUSED if r["how"] == REFUSED else ACTED,
                         "decided_by": DECIDED_BY})
    rows.sort(key=lambda r: (r["volume_code"] or "", entry_number(r["slug"]), r["slug"]))
    return rows


def write_ledger(plans: list[dict], path: str) -> int:
    rows = ledger_rows(plans)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=LEDGER_FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)
    return len(rows)


def _immediately(conn: sqlite3.Connection, write) -> None:
    """Run `write(conn)` inside one immediate transaction, `entries` hashed at
    its start and end. No other writer can commit inside it, so a difference
    is this write's own, and it is rolled back whole."""
    level = conn.isolation_level
    conn.isolation_level = None
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            before = entries_digest(conn)
            write(conn)
            after = entries_digest(conn)
            if after != before:
                raise SystemExit(f"entries changed inside this write ({before} to "
                                 f"{after}): rolled back, nothing written")
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.isolation_level = level


def apply(conn: sqlite3.Connection, plans: list[dict], ledger: str) -> tuple[int, int]:
    """Both tables, replacing only this pass's own rows, then the ledger: so a
    write that rolls back leaves the ledger that describes the corpus."""
    counts = [0, 0]

    def write(c):
        for stmt in SCHEMA.split(";"):
            if stmt.strip():
                c.execute(stmt)
        c.execute("DELETE FROM entry_catmus_pages")
        c.execute("DELETE FROM catmus_pages")
        for p in plans:
            for leaf, text in sorted(p["pages"].items()):
                c.execute("INSERT INTO catmus_pages VALUES (?,?,?,?)",
                          (p["volume_id"], leaf, text, MODEL))
                counts[0] += 1
            for r in p["rows"]:
                for leaf in r["leaves"]:
                    c.execute("INSERT INTO entry_catmus_pages VALUES (?,?,?,?)",
                              (r["entry_id"], p["volume_id"], leaf, r["how"]))
                    counts[1] += 1

    _immediately(conn, write)
    write_ledger(plans, ledger)
    return counts[0], counts[1]


def revert(conn: sqlite3.Connection) -> list[str]:
    dropped: list[str] = []

    def write(c):
        for t in ("entry_catmus_pages", "catmus_pages"):
            if table_exists(c, t):
                c.execute(f"DROP TABLE {t}")
                dropped.append(t)

    _immediately(conn, write)
    return dropped


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.catmuspages",
                                 description=__doc__.splitlines()[0])
    ap.add_argument("db_path", help="the corpus to read, and to write with --apply")
    ap.add_argument("--catmus-dir", default=CATMUS_DIR)
    ap.add_argument("--ledger", default=LEDGER)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--apply", action="store_true", help="write both tables, then the ledger")
    g.add_argument("--revert", action="store_true", help="drop both tables")
    a = ap.parse_args(argv)

    if not os.path.exists(a.db_path):
        print(f"no corpus at {a.db_path}", file=sys.stderr)
        return 2
    if not a.revert and not os.path.isdir(a.catmus_dir):
        print(f"  skipped: no CATMuS readings at {a.catmus_dir}, so nothing is placed "
              "or written; etl.verify fails a corpus that lacks the layer")
        return 0
    conn = connect(a.db_path, readonly=not (a.apply or a.revert))

    if a.revert:
        dropped = revert(conn)
        print(f"  dropped {', '.join(dropped) if dropped else 'nothing: no CATMuS tables'};"
              " entries untouched")
        return 0

    plans = plan(conn, a.catmus_dir, a.ledger)
    report(plans)
    if not a.apply:
        print("  a report: nothing written. --apply writes both tables, then the ledger")
        return 0
    n_pages, n_links = apply(conn, plans, a.ledger)
    print(f"  wrote {n_pages:,} pages and {n_links:,} entry-to-page links;"
          f" ledger {a.ledger}; entries untouched")
    return 0


if __name__ == "__main__":
    sys.exit(main())
