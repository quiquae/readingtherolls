"""A pass nobody calls is a pass that does not exist.

Five separate incidents, and every one of them shipped a green test suite:

* `restore_compound_surnames` was written, tested, and called by nothing, so
  the most-recorded man of his generation was filed under another family's
  name.
* `etl.aalt.parse_latin` was called by nothing but its own test, so six Latin
  volumes were read by a parser that cannot see a Latin date and yielded zero
  entries each.
* the stored-count recount lived only in `etl.build`, the REF path, which an
  OCR rebuild never runs, so the public site advertised counts including a
  source it had just stripped.
* the federation hub was never rebuilt after that strip, so it described the
  corpus it came FROM.
* `etl.backrefs` resolved 105,486 stranding references and `etl.titlelinks`
  named 43,236 title holders, in a corpus that held neither table.

Testing the pass harder would have caught none of them. What was missing was
a check on the WIRING, and it has three parts, all of them now shipped in
`etl.verify` so that a BUILD asks them and not only a test run:

  `check_layer_passes_have_run`  is every layer whose code is here in the
                                 finished corpus?
  `check_every_table_a_module_builds_is_guarded`  is every layer whose code is
                                 here even KNOWN to that check?
  and this file, which asks the third: is the guard itself wired, does it fail
  on a real break, and is the command it prints written down where the person
  doing the rebuild will read it?

When a test here fails, the fix is to wire the layer, not to widen the
exemption list.
"""
from __future__ import annotations

import ast
import inspect
import re
import shutil
from pathlib import Path
from unittest import mock

from etl import verify as V
from etl.db import connect

REPO = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# The source tree: is every layer we have written known to the guard?
# ---------------------------------------------------------------------------
# The derivation and the exemptions live in etl/verify.py, beside the registry
# they audit, so the shipped build asks this question too. What is tested here
# is that answer, never a second copy of it: a test that re-derived the map
# could agree with itself while the build stayed silent.

def test_every_table_a_module_builds_is_registered_or_exempt():
    ck = V.Checks()
    V.check_every_table_a_module_builds_is_guarded(ck)
    assert not ck.failed, [d for s, _n, d in ck.results if s == V.FAIL]


def test_the_closure_guard_fails_over_a_layer_nobody_registered(tmp_path):
    """The proof for the other half: a module that builds a table, dropped
    into the tree, has to stop the build until somebody decides what it is."""
    root = tmp_path / "repo"
    (root / "etl").mkdir(parents=True)
    (root / "etl" / "cartularies.py").write_text(
        'conn.execute("CREATE TABLE entry_cartularies (id INTEGER PRIMARY KEY)")\n',
        encoding="utf-8")
    ck = V.Checks()
    V.check_every_table_a_module_builds_is_guarded(ck, root=str(root))
    assert ck.failed
    said = [d for s, _n, d in ck.results if s == V.FAIL]
    assert any("entry_cartularies" in d and "cartularies.py" in d
               and "LAYER_PASSES" in d for d in said), said

    (root / "etl" / "cartularies.py").unlink()
    (root / "etl" / "nothing.py").write_text("x = 1\n", encoding="utf-8")
    ck = V.Checks()
    V.check_every_table_a_module_builds_is_guarded(ck, root=str(root))
    assert not ck.failed


def test_the_derivation_finds_the_layers_we_know_are_there():
    """A regular expression that matched nothing would pass every test above
    it in this file while auditing an empty set."""
    built = V.tables_created_by_module()
    found = {t for tables in built.values() for t in tables}
    assert built.get("etl/backrefs.py") == {"entry_backrefs"}
    # one from etl/, one from etl/aalt/, and a virtual table, because each of
    # those was a way for a table to slip past an earlier version of this
    for expected in ("religious_houses", "printed_index", "items_fts"):
        assert expected in found, (expected, sorted(found))


def test_the_derivation_reads_no_prose():
    """etl/verify.py talks ABOUT create statements and issues none. Reading it
    let a sentence in one of its own comments register itself as a layer."""
    assert "etl/verify.py" not in V.tables_created_by_module()


def test_a_temp_table_is_not_a_layer():
    """CREATE TEMP TABLE lives and dies inside one pass. Counting one as a
    layer would demand a rebuild command for a table no corpus ever holds."""
    built = V.tables_created_by_module()
    assert "doomed_persons" not in built.get("etl/slim_db.py", set())
    assert "_pcount" not in built.get("etl/aalt/link.py", set())


def test_every_exemption_is_a_table_some_module_still_creates():
    """An exemption for a table nothing builds is a reason nobody can weigh,
    and it silently excuses the next layer that takes the same name."""
    built = {t for tables in V.tables_created_by_module().values() for t in tables}
    gone = sorted(t for t in V.NOT_A_LAYER if t not in built)
    assert not gone, ("exempted, but no module creates it any more:\n  "
                      + "\n  ".join(gone))


def test_every_exemption_carries_a_reason():
    empty = sorted(t for t, why in V.NOT_A_LAYER.items() if len(why.split()) < 6)
    assert not empty, ("an exemption without a reason is a forgotten layer"
                       " with paperwork:\n  " + "\n  ".join(empty))


def test_no_table_is_both_registered_and_exempt():
    """Two answers to one question, and the reader cannot tell which is live."""
    both = sorted(V.tables_already_guarded() & set(V.NOT_A_LAYER))
    assert not both, "\n  ".join(both)


def test_registered_layers_name_a_module_that_is_here():
    missing = sorted({m for _t, m, _c, _o, _n in V.LAYER_PASSES
                      if not (REPO / m).exists()})
    assert not missing, ("etl.verify.LAYER_PASSES names a module that does not"
                         " exist:\n  " + "\n  ".join(missing))


def test_registered_layers_name_a_module_that_knows_the_table():
    """The registry says which module fills each table. If that module never
    writes the name down, the registry is pointing at the wrong pass and the
    command it prints will not rebuild anything."""
    bad = []
    for table, module, _cmd, _owes, _needs in V.LAYER_PASSES:
        if table not in (REPO / module).read_text(encoding="utf-8"):
            bad.append(f"{module} never mentions {table}")
    assert not bad, "\n  ".join(bad)


def test_registered_layers_are_named_in_the_rebuild_order():
    """A layer the guard can fail a build over must have its command written
    where the person doing the rebuild will read it."""
    order = (REPO / "docs" / "REBUILD_ORDER.md").read_text(encoding="utf-8")
    build = (REPO / "etl" / "build.py").read_text(encoding="utf-8")
    missing = []
    for table, module, _cmd, _owes, _needs in V.LAYER_PASSES:
        # etl/aalt/rereadings.py -> etl.aalt.rereadings
        dotted = module[:-3].replace("/", ".")
        if dotted not in order and dotted.split(".")[-1] not in build:
            missing.append(f"{dotted} builds {table} and is in neither"
                           f" docs/REBUILD_ORDER.md nor etl/build.py")
    assert not missing, "\n  ".join(missing)


def test_every_needs_is_a_table_something_builds():
    """A prerequisite nobody creates would silently disarm its own check."""
    built = {t for tables in V.tables_created_by_module().values() for t in tables}
    built |= {"entries", "persons", "locations", "volumes"}   # the schema's own
    bad = sorted({n for _t, _m, _c, _o, n in V.LAYER_PASSES if n not in built})
    assert not bad, ("etl.verify.LAYER_PASSES waits on a table nothing creates,"
                     " so those rows can never fire:\n  " + "\n  ".join(bad))


def _builders(path: Path) -> set[str]:
    """Which of a module's own functions put its table on disk.

    The ones that issue a create statement, and the ones that call those. Read
    off the syntax tree rather than guessed from a name, because the question
    a caller has to answer is not "does anything import this module" but "does
    anything run the part of it that builds"."""
    src = path.read_text(encoding="utf-8")
    top = {n.name: n for n in ast.parse(src).body
           if isinstance(n, ast.FunctionDef)}
    makes = {name for name, node in top.items()
             if V._CREATE_TABLE_RE.search(ast.get_source_segment(src, node) or "")}
    while True:                       # a builder's caller is a builder too
        grown = {name for name, node in top.items()
                 if {c.func.id for c in ast.walk(node)
                     if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}
                 & makes}
        if grown <= makes:
            return makes
        makes |= grown


def _layers_the_rebuild_order_never_reaches(root: Path) -> list[str]:
    """Registered layers that no command in the rebuild order actually runs.

    A layer with a `python3 -m` line of its own is reached by that line, and
    dropping it shows up in a diff of the order. A layer with no command line
    has to be reached through a module that does have one, and then the import
    is not enough on its own: two modules import `etl.backrefs` for its name
    reader and its confidence words, so it is the BUILDER that has to be
    called."""
    order = (root / "docs" / "REBUILD_ORDER.md").read_text(encoding="utf-8")
    invoked = set(re.findall(r"-m (etl[\w.]+)", order))
    unreached = []
    for table, module, _cmd, _owes, _needs in V.LAYER_PASSES:
        dotted = module[:-3].replace("/", ".")
        if dotted in invoked:
            continue
        builders = _builders(root / module)
        if any(_calls_a_builder(root, other, dotted, builders)
               for other in sorted(invoked)):
            continue
        unreached.append(f"{dotted} builds {table}, has no command line of its"
                         f" own, and no pass in docs/REBUILD_ORDER.md calls"
                         f" any of {sorted(builders)}")
    return unreached


def _calls_a_builder(root: Path, caller: str, dotted: str,
                     builders: set[str]) -> bool:
    path = root / (caller.replace(".", "/") + ".py")
    if not path.exists():
        return False
    src = path.read_text(encoding="utf-8")
    imported = {name.strip()
                for group in re.findall(rf"from {re.escape(dotted)} import"
                                        rf" ([\w, ]+)", src)
                for name in group.split(",")}
    return any(b in imported and f"{b}(" in src for b in builders)


def test_every_registered_layer_is_reached_by_the_rebuild_order():
    """The gap that cost 105,486 resolved references. `etl.backrefs` is the
    one registered layer with no command line of its own: it is filled inside
    `etl.aalt.index_ingest --link-refs` by one import and one call, and while
    those nine lines sat uncommitted the whole layer was invisible."""
    unreached = _layers_the_rebuild_order_never_reaches(REPO)
    assert not unreached, "\n  ".join(unreached)


def test_that_check_catches_the_call_being_deleted(tmp_path):
    """The proof, on a copy: take the call back out and the check has to say
    so. A guard nobody has watched fail is a guard nobody has tested."""
    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    shutil.copytree(REPO / "etl", root / "etl",
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(REPO / "docs" / "REBUILD_ORDER.md", root / "docs")
    assert _layers_the_rebuild_order_never_reaches(root) == []

    wired = root / "etl" / "aalt" / "index_ingest.py"
    src = wired.read_text(encoding="utf-8")
    broken = src.replace("        from etl.backrefs import resolve_backrefs\n"
                         "        resolve_backrefs(conn, quiet=args.quiet)\n", "")
    assert broken != src, "the call this test unwires has moved or changed"
    wired.write_text(broken, encoding="utf-8")
    said = _layers_the_rebuild_order_never_reaches(root)
    assert len(said) == 1 and "etl.backrefs" in said[0], said

    wired.write_text(src, encoding="utf-8")
    assert _layers_the_rebuild_order_never_reaches(root) == []


def test_every_check_in_verify_is_called_by_main():
    """The bug one level up, and the one this whole file exists for: a check
    that is written, tested and called by nothing looks exactly like a check
    that passes. check_dates_belong_to_their_reign shipped like that once."""
    called = inspect.getsource(V.main)
    orphan = sorted(name for name in dir(V)
                    if name.startswith("check_") and f"{name}(" not in called)
    assert not orphan, ("etl.verify defines a check that etl.verify.main never"
                        " runs, so no build has ever asked it:\n  "
                        + "\n  ".join(orphan))


# ---------------------------------------------------------------------------
# The guard itself: does it actually fail a build?
# ---------------------------------------------------------------------------

def _corpus(tmp_path, n_entries: int = 1500):
    """A corpus big enough for the guard to judge, and empty of every layer."""
    db = connect(str(tmp_path / "corpus.db"))
    db.executescript("CREATE TABLE entries (id INTEGER PRIMARY KEY);")
    db.executemany("INSERT INTO entries (id) VALUES (?)",
                   [(i,) for i in range(1, n_entries + 1)])
    db.commit()
    return db


def _run(db):
    ck = V.Checks()
    with mock.patch.object(V, "_connections_asked_for", return_value=0):
        V.check_layer_passes_have_run(db, ck)
    return ck


def test_the_guard_fails_a_corpus_missing_a_layer(tmp_path):
    """The whole point: a layer whose module is here and whose table is not
    must stop the build, and say which command puts it back."""
    ck = _run(_corpus(tmp_path))
    assert ck.failed
    said = {name: detail for status, name, detail in ck.results
            if status == V.FAIL}
    assert any("entry_backrefs" in n for n in said), said
    assert any("etl.aalt.index_ingest" in d and "--link-refs" in d
               for d in said.values()), said


def test_the_guard_is_quiet_on_a_corpus_too_small_to_judge(tmp_path):
    ck = _run(_corpus(tmp_path, n_entries=10))
    assert not ck.failed
    assert [s for s, _n, _d in ck.results] == [V.WARN]


def test_a_layer_waits_for_the_layer_it_is_derived_from(tmp_path):
    """entry_places is derived from printed_index. With no printed index, its
    absence says nothing, and a check that fired anyway would teach people to
    ignore it."""
    ck = _run(_corpus(tmp_path))
    got = {name: status for status, name, _d in ck.results
           if name.startswith("entry_places")}
    assert set(got.values()) == {V.WARN}, got


def test_a_filled_layer_passes_and_reports_a_real_count(tmp_path):
    db = _corpus(tmp_path)
    db.executescript("CREATE TABLE entry_backrefs (id INTEGER PRIMARY KEY);")
    db.executemany("INSERT INTO entry_backrefs (id) VALUES (?)",
                   [(i,) for i in range(1, 78)])
    db.commit()
    ck = _run(db)
    got = [(s, d) for s, n, d in ck.results if n.startswith("entry_backrefs")]
    assert got == [(V.PASS, "77 rows")], got


def test_an_empty_layer_fails_as_loudly_as_a_missing_one(tmp_path):
    """A table with no rows is what a pass nobody calls leaves behind once
    somebody has imported its schema. It reads exactly like a filter with no
    matches, which is why it has to be said out loud."""
    db = _corpus(tmp_path)
    db.executescript("CREATE TABLE entry_backrefs (id INTEGER PRIMARY KEY);")
    db.commit()
    ck = _run(db)
    got = [(s, d) for s, n, d in ck.results if n.startswith("entry_backrefs")]
    assert got and got[0][0] == V.FAIL and "empty" in got[0][1], got


def test_a_curator_gated_register_may_be_empty_but_not_absent(tmp_path):
    """religious_houses holds only what a human confirmed, and today that is
    nothing. Empty is an answer; absent means nobody ran the pass."""
    db = _corpus(tmp_path)
    ck = _run(db)
    absent = [s for s, n, _d in ck.results if n.startswith("religious_houses")]
    assert absent == [V.FAIL], absent

    db.executescript("CREATE TABLE religious_houses (id INTEGER PRIMARY KEY);")
    db.commit()
    ck = _run(db)
    got = [(s, d) for s, n, d in ck.results if n.startswith("religious_houses")]
    assert got and got[0][0] == V.PASS and "curator" in got[0][1], got


def test_rereadings_absence_is_judged_by_the_decisions_file(tmp_path):
    """This pass writes nothing at all, not even its schema, when no human has
    asked for a connection, so absence alone proves nothing. The decisions
    file is what tells the two cases apart."""
    db = _corpus(tmp_path)

    ck = V.Checks()
    with mock.patch.object(V, "_connections_asked_for", return_value=0):
        V.check_layer_passes_have_run(db, ck)
    got = [s for s, n, _d in ck.results if n.startswith("entry_rereadings")]
    assert got == [V.PASS], got

    ck = V.Checks()
    with mock.patch.object(V, "_connections_asked_for", return_value=28):
        V.check_layer_passes_have_run(db, ck)
    got = [(s, d) for s, n, d in ck.results if n.startswith("entry_rereadings")]
    assert got and got[0][0] == V.FAIL and "28" in got[0][1], got


def test_the_decisions_file_is_read_through_the_module_that_owns_it():
    """Not a second opinion about what `connect` means: the count comes back
    through etl.aalt.rereadings.decided, so the guard and the pass cannot
    disagree about which rows are a human's instruction."""
    from etl.aalt.pickscan import read_decisions
    from etl.aalt.rereadings import DECISIONS, decided
    rows, _extra = read_decisions(DECISIONS)
    ready, _skipped = decided(rows)
    assert V._connections_asked_for() == len(ready)


def test_entry_links_without_built_by_fails(tmp_path):
    """etl.duplicates finds text that matches; etl.entrylinks judges it and
    stamps built_by. A table of links with none of that stamp is the unjudged
    output, which on this corpus is nine tenths one printed page read twice."""
    db = _corpus(tmp_path)
    db.executescript(
        "CREATE TABLE entry_links (id INTEGER PRIMARY KEY, entry_id INT,"
        " other_id INT, kind TEXT, similarity REAL, built_by TEXT);")
    db.execute("INSERT INTO entry_links (entry_id, other_id, kind, similarity)"
               " VALUES (1, 2, 'duplicate', 0.9)")
    db.commit()
    ck = V.Checks()
    V.check_entry_links(db, ck)
    got = [(s, d) for s, n, d in ck.results if n == "entry links have been judged"]
    assert got and got[0][0] == V.FAIL and "built_by" in got[0][1], got

    db.execute("UPDATE entry_links SET built_by = 'repetition'")
    db.commit()
    ck = V.Checks()
    V.check_entry_links(db, ck)
    got = [(s, d) for s, n, d in ck.results if n == "entry links have been judged"]
    assert got and got[0][0] == V.PASS, got
