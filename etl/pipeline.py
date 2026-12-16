"""The rebuild order, executable.

`docs/REBUILD_ORDER.md` opens with the reason this file exists:

    Every layer below is *derived* from the entries. Ingest replaces entries,
    and anything derived from the old ones is silently wrong from that moment:
    not missing, which would be visible, but stale, which is not. A filter
    with no rows looks exactly like a filter with no matches.

It then lists about thirty commands that must run in order, as prose. Prose
cannot tell you which ones are stale, and the failures it records — a place
layer covering 1,002 of 390,082 entries, an empty `entry_items` that silently
killed the act-type filter corpus-wide, 2.2 million dead person links — are
all failures of *knowing what had gone stale*, not of running the commands.

So the order lives here as data. Each stage declares what it reads and what it
writes; a stage is stale when something it reads was rebuilt after it last ran,
or when what it writes is empty. `--stale` answers the question the prose
cannot, and `--run` runs only what needs running, in dependency order.

    python3 -m etl.pipeline --list
    python3 -m etl.pipeline --stale
    python3 -m etl.pipeline --run identity urlmap      # named stages, in order
    python3 -m etl.pipeline --run --all --dry-run

AND THEN IT ANSWERED NOTHING FOR THE CORPUS THAT IS SERVED. Measured
2026-09-29: `--stale` reported "never run" for 22 of the 27 stages of
`rolls_public_demo.db`, a corpus that plainly carries 1,473,868 person links,
865,410 tags and 927,839 redirects. The negative control that settles the
cause is the other database on the same disk, read by the same code on the
same day:

    rolls_rebuild.db      built BY this module       26/27 ledger rows
    rolls_public_demo.db  built by ~30 hand passes    5/27 ledger rows  <- SERVED

`pipeline_runs` is written only by `run_stage`, so it records what THIS module
ran and nothing else, and the served corpus was built before this module
existed -- all five of its rows are stamped 2026-08-22. One variable between
the two databases, and it was the only one `staleness()` read.

The useless words were not the damage. The damage was the `continue` after
them: a stage with no ledger row never reached the "writes nothing" test, so
`mentions` -- whose three output tables are ABSENT from the served corpus, the
parsed spine this preamble names as a production failure -- was reported in
exactly the same three words as `people`, with its 1,473,868 rows. The words
for "nothing is built" and the words for "everything is built, by hand" were
identical.

So the corpus is asked FIRST, because a table holding rows is stronger
evidence than a ledger only one caller writes, and a stage nothing can vouch
for is reported as UNKNOWN rather than as either neighbour:

    stale     an output table is absent or empty, or the ledger shows an input
              rebuilt since. `--run` rebuilds these.
    unknown   the output is there and no run is recorded, so nothing here can
              say whether an input changed after it. NOT run: on the served
              corpus that would rebuild 18 populated layers, three of them
              `--apply` passes. After an ingest, use `--run --all`.
    fresh     the ledger vouches for it and no input is newer.

Ordering genuinely needs the ledger -- SQLite keeps no per-table mtime -- so
"unknown" is the honest verdict and not a hedge. A hand-run pass records
nothing; `--run` is what writes the ledger.

`--stale` is the report a person reads and carries prose. `--stale-names`
prints one stage name per line and nothing else, because
`scripts/prepare_rebuild.sh` builds its run list from this output and used to
`awk '{print $1}'` the human report -- so any line of prose added here became
a stage name and the script died on "unknown stage".
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from dataclasses import dataclass, field

from .db import connect, table_exists

SCHEMA = """
CREATE TABLE IF NOT EXISTS pipeline_runs (
  stage      TEXT PRIMARY KEY,
  ran_at     TEXT NOT NULL,
  seconds    REAL,
  status     TEXT NOT NULL,
  rows_after INTEGER
);
"""


@dataclass(frozen=True)
class Stage:
    name: str
    module: str
    reads: tuple[str, ...] = ()
    writes: tuple[str, ...] = ()
    args: tuple[str, ...] = ()
    note: str = ""
    db_arg: str = "positional"     # positional | --db | none
    extra: tuple[str, ...] = field(default_factory=tuple)


# Ordered. Only the derivation layers that run against an existing corpus —
# acquisition and OCR are upstream of this file and stay in REBUILD_ORDER.md.
STAGES: tuple[Stage, ...] = (
    Stage("editions", "etl.editions", ("volumes",), (),
          note="the printed books behind the scans", db_arg="positional"),
    Stage("fragments", "etl.fragments", ("entries",), ("entries",),
          note="re-join OCR continuation fragments"),
    Stage("enrich", "etl.enrich", ("entries",), ("entry_items", "word_vocab"),
          note="segment entries into acts; build the spelling vocabulary"),
    Stage("people", "etl.people", ("entries", "entry_items"),
          ("persons", "entry_persons", "person_variants"),
          args=("--reextract",), note="people, families, titles"),
    Stage("offices", "etl.offices", ("persons", "entries"),
          ("offices", "office_holders", "office_holder_entries"),
          note="offices and their successions", db_arg="--db"),
    Stage("titlelinks", "etl.titlelinks", ("offices", "office_holders"),
          ("entry_title_holders",),
          note="who a bare 'the abbot of Bury' was; titles after offices, never"
               " before", db_arg="positional"),
    Stage("lifeevents", "etl.life_events", ("person_relationships", "entries"),
          ("life_events",),
          note="dated births, deaths and the like the relations pass caught",
          db_arg="--db"),
    Stage("duplicates", "etl.duplicates", ("entries",), ("entry_links",),
          note="text that matches, whatever the cause"),
    Stage("rereadings", "etl.aalt.rereadings", ("entries",), ("entry_rereadings",),
          note="one printed page scanned twice"),
    Stage("catmuspages", "etl.catmuspages", ("entries", "volumes"),
          ("catmus_pages", "entry_catmus_pages"), args=("--apply",),
          note="the page CATMuS read, beside each entry of six Latin editions"),
    Stage("textclass", "etl.textclass", ("entries",), ("entry_text_class",),
          note="record, paratext or damaged"),
    Stage("mentions", "etl.mentions", ("entries", "entry_items", "entry_persons",
           "person_variants", "entry_places", "location_variants"),
          ("entry_mention", "act_quarantine", "unplaced_person_link"),
          note="every named thing in every act, at its offset — the parsed layer"),
    Stage("identity", "etl.identity", ("entries", "entry_rereadings", "volumes"),
          ("entry_identity", "person_identity"),
          note="edition coordinates and person serials — mint once, never re-derive"),
    Stage("urlmap", "etl.urlmap", ("entry_identity", "person_identity", "family_labels"),
          ("url_redirects", "name_groups"),
          note="every old path keeps resolving"),
    Stage("vocab", "etl.vocab", ("offices", "entry_subjects", "locations"),
          ("term_identity",),
          note="citable serials for offices, subjects, themes and places"),
    # succession and appellations run BEFORE entryfact, because entryfact ingests
    # both (the dated handovers, and what each entry calls a person) into the one
    # fact table along with the other prior extraction.
    Stage("succession", "etl.succession", ("entries", "entry_persons"),
          ("person_succession",),
          note="the dated handover: who succeeded whom, and when"),
    Stage("appellations", "etl.appellations", ("entries", "entry_persons",
           "printed_index", "locations"), ("entry_appellation",),
          note="what each entry CALLS a person, so one name sorts into its people"),
    Stage("entryfact", "etl.entryfact", ("entries", "entry_persons",
           "entry_mention", "entry_items", "person_relationships",
           "office_holder_entries", "entry_title_holders", "person_succession",
           "life_events", "entry_appellation"), ("entry_fact", "person_fact"),
          note="one fact table over ALL sources: the corrected prior extraction"
               " (relations, offices, titles, succession, appellations) ingested,"
               " plus the text passes (owes, wardship, travel). person_fact view"),
    Stage("taxonomy", "etl.taxonomy", ("entries",), ("taxonomy", "taxonomy_closure"),
          note="the faceted SKOS subject tree the tags hang on; roll-up via"
               " the closure (highway-robbery -> robbery -> theft -> offence)"),
    Stage("entrytags", "etl.entrytags", ("entry_items", "entry_fact", "taxonomy"),
          ("entry_tag",),
          note="what each ACT is about, per act, for searching by theme:"
               " act type, bound facts and fixed formulae -- never a bare word"),
    # THE BIGGEST TAGGING PASS IN THE PROJECT, and the registry did not know
    # it. 251,617 index-stated rows and the whole 6,000-head subject
    # vocabulary come from here, and because it was in no stage, `--stale`
    # answered "nothing" for a corpus with no index tags at all and
    # scripts/prepare_rebuild.sh had to name it by hand. It chains
    # etl.foldheads (the confirmed head repairs), etl.tagconfidence (the
    # five-word verdict on every row) and etl.subjectparents (the top-fifty
    # hierarchy) itself, so one stage is the whole tail.
    Stage("indexheads", "etl.indexheads", ("printed_index", "entries",
           "taxonomy", "entry_tag"),
          ("taxonomy", "entry_tag"), args=("--apply",), db_arg="--db",
          note="the Victorian editors' own General Index heads, resolved onto"
               " entries: the only subject tagging made by people who had read"
               " the rolls. Chains foldheads, tagconfidence, subjectparents"),
    Stage("frames", "etl.frames", ("entry_mention", "entry_fact", "entry_items"),
          ("entry_mention",),
          note="the role each named person plays in its act -- grantee, juror,"
               " debtor, witness. Fills entry_mention.role, left NULL at parse"),
    Stage("conflation", "etl.personconflation", ("persons", "printed_index",
           "person_relationships", "entry_text_class"),
          ("person_conflation", "person_epithets", "person_lives",
           "person_married_alias"),
          note="which records hold more than one person, and how we know"),
    Stage("namefold", "etl.namefold", ("persons", "family_labels"),
          ("name_suspicion",),
          note="rank the surname groupings a human should check first"),
    Stage("placefold", "etl.placefold", ("locations", "printed_index", "entries"),
          ("location_identity",), args=("--apply",), db_arg="--db",
          note="one place listed several times under OCR variants of its own"
               " name: mark it, never merge it"),
    Stage("precompute", "etl.precompute",
          ("entries", "persons", "locations", "person_variants",
           "family_labels", "word_vocab", "entry_tag", "taxonomy_closure"),
          ("facet_counts", "person_summary", "place_summary", "whole_names",
           "vocab_characters", "person_folds", "subject_facts"),
          note="aggregates at build time, not request time"),
    Stage("buildinfo", "etl.buildinfo", ("entries",), (),
          note="the manifest that says which corpus this is"),
    Stage("verify", "etl.verify", ("entries",), (),
          note="must pass before anything is served"),
)

BY_NAME = {s.name: s for s in STAGES}


def _rows(conn, table: str) -> int | None:
    if not table_exists(conn, table):
        return None
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def _last_runs(conn) -> dict[str, str]:
    if not table_exists(conn, "pipeline_runs"):
        return {}
    return {r["stage"]: r["ran_at"]
            for r in conn.execute("SELECT stage, ran_at FROM pipeline_runs")}


STALE = "stale"
UNLEDGERED = "unknown"
FRESH = "fresh"


def _outputs(conn, tables: tuple[str, ...]) -> tuple[list[str], list[str], int]:
    """(absent, empty, rows) over a stage's declared outputs. Absent and empty
    are kept apart deliberately: an absent table means the pass never wrote
    here, an empty one means it wrote and produced nothing, and those want
    different reading."""
    absent: list[str] = []
    empty: list[str] = []
    rows = 0
    for t in tables:
        n = _rows(conn, t)
        if n is None:
            absent.append(t)
        elif n == 0:
            empty.append(t)
        else:
            rows += n
    return absent, empty, rows


def evidence(conn, stages: tuple[Stage, ...] = STAGES) -> list[tuple[Stage, str, str]]:
    """(stage, verdict, why) for EVERY stage, in dependency order.

    A partition -- each stage appears exactly once -- so a stage cannot fall
    through every test and be reported by none, which is how a check comes to
    match nothing and read as a pass.
    """
    runs = _last_runs(conn)
    # Every stage that writes a table, not the last one named: entry_tag is
    # written by entrytags and indexheads both, and a map of one kept only
    # indexheads, so an entrytags run after precompute left it "fresh".
    writers: dict[str, set[str]] = {}
    for st in stages:
        for t in st.writes:
            writers.setdefault(t, set()).add(st.name)
    out: list[tuple[Stage, str, str]] = []
    for s in stages:
        # The corpus first. It needs no ledger and no caller's good faith,
        # and it is the only question that can be answered for a layer built
        # by hand.
        absent, empty, rows = _outputs(conn, s.writes)
        if absent or empty:
            bits = []
            if absent:
                bits.append("no " + ", ".join(absent))
            if empty:
                bits.append(", ".join(empty) + " empty")
            out.append((s, STALE, "writes nothing: " + "; ".join(bits)))
            continue
        # Then the ledger, which is the only witness to ORDERING.
        if s.name in runs:
            newer = sorted({w for t in s.reads for w in writers.get(t, ())
                            if w != s.name and w in runs
                            and runs[w] > runs[s.name]})
            if newer:
                out.append((s, STALE, f"{', '.join(newer)} rebuilt since"))
            else:
                out.append((s, FRESH, f"ran {runs[s.name]}"))
            continue
        # No ledger row. Either the tables above vouched for the stage, or it
        # writes nothing there was ever anything to vouch with.
        if s.writes:
            # The verdict is carried by the CLASS, so `why` carries only the
            # evidence: how much was there, and which inputs would have to
            # have moved for it to be stale.
            n = len(s.writes)
            out.append((s, UNLEDGERED,
                        f"{rows:,} rows in {n} table{'' if n == 1 else 's'},"
                        f" no run recorded; reads"
                        f" {', '.join(s.reads) or 'nothing'}"))
        else:
            out.append((s, STALE, "never run, and writes no table to check"))
    return out


def staleness(conn, stages: tuple[Stage, ...] = STAGES) -> list[tuple[Stage, str]]:
    """Every stage that needs running, with the reason, in dependency order.
    Exactly what `--run` with no stage named will rebuild."""
    return [(s, why) for s, cls, why in evidence(conn, stages) if cls == STALE]


def unledgered(conn, stages: tuple[Stage, ...] = STAGES) -> list[tuple[Stage, str]]:
    """Every stage whose output is present and whose staleness therefore
    cannot be answered here. Reported, never run."""
    return [(s, why) for s, cls, why in evidence(conn, stages) if cls == UNLEDGERED]


def run_stage(stage: Stage, db: str, dry_run: bool = False) -> bool:
    cmd = [sys.executable, "-m", stage.module]
    if stage.db_arg == "positional":
        cmd.append(db)
    elif stage.db_arg == "--db":
        cmd += ["--db", db]
    cmd += list(stage.args)
    print(f"→ {stage.name}: {' '.join(cmd[2:])}")
    if dry_run:
        return True
    t0 = time.time()
    proc = subprocess.run(cmd)
    dt = time.time() - t0
    ok = proc.returncode == 0

    conn = connect(db)
    try:
        conn.executescript(SCHEMA)
        rows = None
        for t in stage.writes:
            n = _rows(conn, t)
            if n is not None:
                rows = (rows or 0) + n
        conn.execute(
            "INSERT INTO pipeline_runs (stage, ran_at, seconds, status, rows_after)"
            " VALUES (?, datetime('now'), ?, ?, ?)"
            " ON CONFLICT(stage) DO UPDATE SET ran_at=excluded.ran_at,"
            " seconds=excluded.seconds, status=excluded.status,"
            " rows_after=excluded.rows_after",
            (stage.name, round(dt, 1), "ok" if ok else "failed", rows))
        conn.commit()
    finally:
        conn.close()
    print(f"  {'ok' if ok else 'FAILED'} in {dt:.1f}s")
    return ok


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", default="data/rolls_current.db")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--stale", action="store_true",
                    help="the report a person reads: what is stale, what cannot"
                         " be judged here, and how much was looked at")
    ap.add_argument("--stale-names", action="store_true",
                    help="one stage name per line and nothing else, for a caller"
                         " that builds a run list from this output")
    ap.add_argument("--run", nargs="*", metavar="STAGE")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)

    if a.list:
        for s in STAGES:
            reads = ", ".join(s.reads) or "-"
            writes = ", ".join(s.writes) or "-"
            print(f"{s.name:12s} {s.note}\n{'':12s} reads {reads}\n{'':12s} writes {writes}")
        return 0

    conn = connect(a.db, readonly=True)
    try:
        ev = evidence(conn)
        ledgered = len(_last_runs(conn))
    finally:
        conn.close()
    stale = [(s, why) for s, cls, why in ev if cls == STALE]
    unjudged = [(s, why) for s, cls, why in ev if cls == UNLEDGERED]
    fresh = [s for s, cls, _ in ev if cls == FRESH]

    if a.stale_names:
        for s, _ in stale:
            print(s.name)
        return 0

    if a.stale or a.run is None:
        if not stale:
            print("nothing stale")
        for s, why in stale:
            print(f"{s.name:12s} {why}")
        if unjudged:
            print(f"\n-- {len(unjudged)} stage(s) carry output this module did"
                  f" not build, so their staleness CANNOT be judged here."
                  f" Reported, not run; after an ingest use --run --all.")
            for s, why in unjudged:
                print(f"{s.name:12s} {why}")
        # How much it saw, always, so a registry that has stopped matching the
        # corpus says so instead of passing quietly.
        print(f"\n{len(ev)} stages in {a.db}: {len(stale)} stale,"
              f" {len(unjudged)} unknown, {len(fresh)} fresh"
              f" ({ledgered} of {len(ev)} with a run recorded)")
        return 0

    names = a.run or []
    unknown = set(names) - set(BY_NAME)
    if unknown:
        print(f"unknown stage(s): {', '.join(sorted(unknown))}", file=sys.stderr)
        return 2
    if names:
        chosen = [s for s in STAGES if s.name in names]
    elif a.all:
        chosen = list(STAGES)
    else:
        chosen = [s for s, _ in stale]
        if unjudged:
            print(f"note: {len(unjudged)} stage(s) hold output this module did"
                  f" not build and are NOT in this run:"
                  f" {', '.join(s.name for s, _ in unjudged)}."
                  f" Use --run --all to rebuild them anyway.", file=sys.stderr)
    if not chosen:
        print("nothing to run")
        return 0
    for s in chosen:
        if not run_stage(s, a.db, a.dry_run):
            print(f"stopped at {s.name}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
