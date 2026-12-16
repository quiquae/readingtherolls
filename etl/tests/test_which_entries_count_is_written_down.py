"""The canonical verdict is cached, and a cache has to be provably the same.

`etl.canonical` decides which entries this site counts: not the 92,327
second readings of a writ it already holds, not the publisher's advertisements
and index columns, not the OCR wreckage. Every counting query on the site ANDs
its fragment in -- that is the module's whole reason for existing, because the
query that forgets the exclusion "returns a bigger number, not an error".

The fragment used to expand to two `NOT (id IN (SELECT ...))` subqueries,
which meant scanning entry_identity's 584,660 rows PER STATEMENT. Measured on
the served corpus:

    median person page, SQL   592 ms  ->  20 ms
    person page, median       759 ms  ->  38 ms
    /browse                 1,065 ms  ->  19 ms

and person pages earn 90% of every search impression this site gets.

The saving comes from writing the verdict down per entry, and that trades a
computation for a cache. Three things then have to hold, and each has bitten
already or is one plausible edit away:

  1. the cache says exactly what the predicate says, on every row;
  2. the column is NOT indexed -- an index on it is slower than the
     subqueries it replaced, which is not obvious and is a tempting
     "improvement";
  3. the predicate stays the single definition, so adding an exclusion needs
     no second edit.
"""
from __future__ import annotations

import sqlite3

import pytest

from etl import canonical


def _corpus(with_markers: bool = True) -> sqlite3.Connection:
    """A corpus small enough to reason about: six entries, of which two are
    excluded for the two different reasons the predicate knows."""
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, entry_text TEXT)")
    c.executemany("INSERT INTO entries (id, entry_text) VALUES (?, ?)",
                  [(i, f"entry {i}") for i in range(1, 7)])
    if with_markers:
        c.execute("CREATE TABLE entry_identity"
                  " (entry_id INTEGER, is_primary INTEGER)")
        # 2 is a second reading of 1; the rest are primary.
        c.executemany("INSERT INTO entry_identity VALUES (?, ?)",
                      [(1, 1), (2, 0), (3, 1), (4, 1), (5, 1), (6, 1)])
        c.execute("CREATE TABLE entry_text_class"
                  " (entry_id INTEGER, text_class TEXT)")
        # 5 is the publisher's index, not a record.
        c.executemany("INSERT INTO entry_text_class VALUES (?, ?)",
                      [(1, "record"), (5, "index")])
    c.commit()
    return c


class TestTheCacheSaysWhatThePredicateSays:

    def test_before_materializing_there_is_no_column(self):
        c = _corpus()
        assert not canonical.materialized(c)
        assert "IN (SELECT" in canonical.canonical_sql(c, "e")

    def test_materializing_selects_exactly_the_same_entries(self):
        c = _corpus()
        pred = canonical._predicate_sql(c, "entries")
        want = {r[0] for r in c.execute(
            f"SELECT id FROM entries WHERE {pred}")}
        canonical.materialize(c)
        got = {r[0] for r in c.execute(
            "SELECT id FROM entries WHERE is_canonical = 1")}
        assert got == want
        # and the fixture is actually exercising both exclusions, or this
        # test would pass on a corpus that excludes nothing
        assert want == {1, 3, 4, 6}, want

    def test_the_fragment_switches_to_the_column(self):
        c = _corpus()
        canonical.materialize(c)
        assert canonical.materialized(c)
        assert canonical.canonical_sql(c, "e") == "e.is_canonical = 1"
        assert canonical.canonical_sql(c, "x") == "x.is_canonical = 1"

    def test_nothing_disagrees_after_materializing(self):
        c = _corpus()
        canonical.materialize(c)
        assert canonical.materialization_disagrees(c) == 0

    def test_a_stale_column_is_reported_not_trusted(self):
        """The one failure mode this optimisation introduces, and it is
        silent: re-run etl.identity after etl.precompute and every total on
        the site is quietly wrong. etl.verify asks this question."""
        c = _corpus()
        canonical.materialize(c)
        c.execute("UPDATE entry_identity SET is_primary = 0 WHERE entry_id = 3")
        c.commit()
        assert canonical.materialization_disagrees(c) == 1

    def test_no_entry_is_left_unset(self):
        c = _corpus()
        canonical.materialize(c)
        assert c.execute("SELECT COUNT(*) FROM entries"
                         " WHERE is_canonical IS NULL").fetchone()[0] == 0

    def test_it_is_idempotent(self):
        c = _corpus()
        first = canonical.materialize(c)
        assert canonical.materialize(c) == first
        assert canonical.materialization_disagrees(c) == 0


class TestACorpusWithoutMarkersStillWorks:
    """A fixture, or a build from before either pass existed, counts
    everything -- "the only honest answer available to it"."""

    def test_the_fragment_is_always_safe_to_and_in(self):
        c = _corpus(with_markers=False)
        assert canonical.canonical_sql(c, "e") == "1=1"

    def test_materializing_counts_everything(self):
        c = _corpus(with_markers=False)
        assert canonical.materialize(c) == 6
        assert canonical.canonical_sql(c, "e") == "e.is_canonical = 1"
        assert c.execute("SELECT COUNT(*) FROM entries"
                         " WHERE is_canonical = 1").fetchone()[0] == 6

    def test_no_entries_table_is_not_a_crash(self):
        c = sqlite3.connect(":memory:")
        assert canonical.materialize(c) == 0
        assert not canonical.materialized(c)


class TestTheDefinitionStaysInOnePlace:

    def test_a_new_exclusion_reaches_the_column_with_no_second_edit(self,
                                                                    monkeypatch):
        """The column is a cache of `_predicate_sql`, so extending
        `_EXCLUSIONS` must be the whole change. If materialize ever grew its
        own copy of the rule this fails, which is the point."""
        c = _corpus()
        c.execute("CREATE TABLE entry_junk (entry_id INTEGER)")
        c.execute("INSERT INTO entry_junk VALUES (4)")
        c.commit()
        monkeypatch.setattr(canonical, "_EXCLUSIONS", canonical._EXCLUSIONS + (
            ("entry_junk", "{a}.id IN (SELECT entry_id FROM entry_junk)"),))
        canonical.materialize(c)
        assert {r[0] for r in c.execute(
            "SELECT id FROM entries WHERE is_canonical = 1")} == {1, 3, 6}

    def test_materialize_leaves_the_transaction_to_its_caller(self):
        """etl.precompute.run holds ONE transaction around every table it
        builds, so that a reader never sees half a rebuild. A commit inside
        materialize would end it silently -- the same trap ensure_schema
        documents for executescript."""
        c = _corpus()
        c.execute("BEGIN")
        canonical.materialize(c)
        assert c.in_transaction, \
            "materialize committed; precompute's single transaction is gone"
        c.rollback()
        assert not canonical.materialized(c) or c.execute(
            "SELECT COUNT(*) FROM entries WHERE is_canonical IS NOT NULL"
        ).fetchone()[0] == 0


def _gate(c):
    from etl.verify import Checks, check_no_index_is_searched_by_the_canonical_flag
    ck = Checks()
    check_no_index_is_searched_by_the_canonical_flag(c, ck)
    [(status, _name, detail)] = ck.results
    return status, detail


def _schema_corpus() -> sqlite3.Connection:
    """The real schema's `entries`, the flag written, two rows."""
    from pathlib import Path
    c = sqlite3.connect(":memory:")
    c.executescript((Path(__file__).resolve().parents[2] / "db"
                     / "schema_sqlite.sql").read_text())
    c.execute("INSERT INTO entries (id, slug, volume_id, roll_type_id,"
              " monarch_id, source_url, entry_text) VALUES"
              " (1, 'a', 1, 1, 1, 'u', 'short'), (2, 'b', 1, 1, 1, 'u', ?)",
              ("x" * 6000,))
    canonical.materialize(c)
    return c


class TestNoIndexIsSearchedByTheColumn:
    """The counter-intuitive rule, and the reason it needs a test.

    is_canonical holds two values over 490,035 rows. An index led by it is
    close to the least useful thing SQLite can be handed, and SQLite will
    use it anyway: with one present, the person-page count inverted its join
    and drove from every canonical entry, probing entry_persons for each.
    501 ms, against 137.8 ms for the subqueries it replaced and 1.9 ms
    unindexed.

    Narrowed on 2026-11-07: an index led by `id` may HOLD the column, since
    a search uses a column only after an equality on every column before it
    and an equality on `id` is one row. The one pass's index is such an
    index. A column-led index is refused as it always was.
    """

    def test_the_schema_does_not_declare_one(self):
        from pathlib import Path
        schema = (Path(__file__).resolve().parents[2]
                  / "db" / "schema_sqlite.sql").read_text()
        offenders = [ln.strip() for ln in schema.splitlines()
                     if "is_canonical" in ln and "CREATE INDEX" in ln.upper()]
        assert not offenders, offenders

    def test_no_etl_module_writes_one_literally(self):
        """Any literal index naming the column, anywhere in etl, as this
        test always read. The one pass's index names it through
        canonical.COLUMN and is judged by the rule itself, below: a literal
        one would pass the rule only if led by id, and should be judged by
        it the same way, not written past it."""
        from pathlib import Path
        etl = Path(__file__).resolve().parents[1]
        bad = []
        for py in etl.rglob("*.py"):
            if "tests" in py.parts:
                continue
            for i, ln in enumerate(py.read_text().splitlines(), 1):
                if "CREATE INDEX" in ln.upper() and "is_canonical" in ln:
                    bad.append(f"{py.name}:{i}")
        assert not bad, (
            f"an index searched by is_canonical is created at {bad}. Drop "
            f"it: SQLite will drive the join from it and make every person "
            f"page slower than it was before the column existed.")

    def test_materialize_does_not_create_one(self):
        c = _corpus()
        canonical.materialize(c)
        ix = [r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='index'"
            " AND IFNULL(sql,'') LIKE '%is_canonical%'")]
        assert not ix, ix

    @pytest.mark.parametrize("ddl", [
        "CREATE INDEX idx_entries_canonical ON entries(is_canonical)",
        "CREATE INDEX x ON entries(is_canonical, id)",
        "CREATE INDEX x ON entries(entry_text, is_canonical)",
        "CREATE INDEX x ON entries((is_canonical + 0))",
        "CREATE INDEX x ON entries(id) WHERE is_canonical = 1",
        "CREATE INDEX x ON entries(id, entry_text) WHERE IS_CANONICAL = 1",
    ])
    def test_an_index_a_search_could_begin_at_is_refused(self, ddl):
        """The column-led index of the 501 ms fault first: still refused."""
        c = _corpus()
        canonical.materialize(c)
        c.execute(ddl)
        name = ddl.split()[2]
        assert canonical.searchable_by_the_flag(c) == [name]
        status, detail = _gate(c)
        assert status == "FAIL" and name in detail

    def test_an_index_a_table_constraint_made_is_read_too(self):
        """An automatic index has no SQL to search for the column's name."""
        c = sqlite3.connect(":memory:")
        c.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
                  " is_canonical INTEGER, UNIQUE (is_canonical, slug))")
        assert canonical.searchable_by_the_flag(c) == [
            "sqlite_autoindex_entries_1"]
        assert _gate(c)[0] == "FAIL"

    def test_led_by_id_only_where_id_is_the_integer_primary_key(self):
        """An equality on `id` is one row because `id` is the rowid."""
        c = sqlite3.connect(":memory:")
        c.execute("CREATE TABLE entries (id TEXT, is_canonical INTEGER)")
        c.execute("CREATE INDEX y ON entries(id, is_canonical)")
        assert canonical.searchable_by_the_flag(c) == ["y"]

    def test_an_index_led_by_id_may_hold_it(self):
        c = _corpus()
        canonical.materialize(c)
        c.execute("CREATE INDEX y ON entries(id, is_canonical)")
        c.execute("CREATE INDEX z ON entries(entry_text)")
        assert canonical.searchable_by_the_flag(c) == []
        status, detail = _gate(c)
        assert status == "PASS"
        # it says how much it saw: one index holds the flag, and which
        assert detail.startswith("1 index(es)") and "(y)" in detail

    def test_the_one_pass_index_is_one_the_rule_allows(self):
        from etl import precompute
        c = _schema_corpus()
        assert precompute.write_one_pass_index(c) == 1
        assert canonical.searchable_by_the_flag(c) == []
        status, detail = _gate(c)
        assert status == "PASS" and precompute.ONE_PASS_INDEX in detail

    def test_the_rule_reads_rows_as_etl_verify_hands_them(self, tmp_path):
        """etl.verify opens the corpus with etl.db.connect, whose rows are
        sqlite3.Row. On the rehearsal's clone the first version of the rule
        compared the leading column's row with a tuple, which a Row never
        equals, and refused the one pass's index as led by something else."""
        from etl import precompute
        from etl.db import connect
        path = tmp_path / "corpus.db"
        c = _schema_corpus()
        c.commit()
        c.execute(f"VACUUM INTO '{path}'")
        c.close()
        rows = connect(str(path))
        assert rows.row_factory is sqlite3.Row
        assert precompute.write_one_pass_index(rows) == 1
        rows.commit()
        assert canonical.searchable_by_the_flag(rows) == []
        assert _gate(rows)[0] == "PASS"
        rows.execute("CREATE INDEX idx_entries_canonical"
                     " ON entries(is_canonical)")
        assert canonical.searchable_by_the_flag(rows) == [
            "idx_entries_canonical"]
        rows.close()

    def test_a_corpus_with_no_index_on_it_says_so(self):
        c = _corpus()
        canonical.materialize(c)
        assert _gate(c) == ("PASS", "0 index(es) on entries hold is_canonical"
                            " (none), each led by id, so no search can begin"
                            " at the flag")


class TestTheOnePassIndex:
    """etl.precompute writes the index web.searchlib names, right after the
    flag it holds."""

    def test_it_holds_the_pass_columns_the_flag_and_the_length_key(self):
        from etl import precompute
        c = _schema_corpus()
        precompute.write_one_pass_index(c)
        cols = [r[2] for r in c.execute(
            "SELECT * FROM pragma_index_xinfo(?)",
            (precompute.ONE_PASS_INDEX,)) if r[5]]
        assert cols == list(precompute.ONE_PASS_READS) + ["is_canonical",
                                                          None]
        sql = c.execute("SELECT sql FROM sqlite_master WHERE name = ?",
                        (precompute.ONE_PASS_INDEX,)).fetchone()[0]
        assert sql.endswith(", (length(entry_text) > 5000))")

    def test_writing_it_twice_writes_it_once(self):
        from etl import precompute
        c = _schema_corpus()
        assert precompute.write_one_pass_index(c) == 1
        seen: list[str] = []
        c.set_trace_callback(seen.append)
        assert precompute.write_one_pass_index(c) == 1
        c.set_trace_callback(None)
        # 5 s on the served corpus: an index already as defined is kept
        assert not [s for s in seen
                    if s.lstrip().upper().startswith(("CREATE", "DROP"))], seen
        assert c.execute("SELECT COUNT(*) FROM sqlite_master WHERE name = ?",
                         (precompute.ONE_PASS_INDEX,)).fetchone()[0] == 1

    def test_an_index_of_its_name_defined_otherwise_is_written_again(self):
        """A changed column list must not leave the old index standing."""
        from etl import precompute
        c = _schema_corpus()
        c.execute(f"CREATE INDEX {precompute.ONE_PASS_INDEX} ON entries(id)")
        assert precompute.write_one_pass_index(c) == 1
        sql = c.execute("SELECT sql FROM sqlite_master WHERE name = ?",
                        (precompute.ONE_PASS_INDEX,)).fetchone()[0]
        assert sql == precompute.one_pass_index_sql()

    def test_a_corpus_without_the_flag_or_a_column_is_left_without_it(self):
        from etl import precompute
        from pathlib import Path
        c = _corpus()            # no flag, and none of the pass's columns
        assert precompute.write_one_pass_index(c) == 0
        canonical.materialize(c)  # the flag, still no volume_id
        assert precompute.write_one_pass_index(c) == 0
        assert not c.execute("SELECT 1 FROM sqlite_master WHERE name = ?",
                             (precompute.ONE_PASS_INDEX,)).fetchone()
        s = sqlite3.connect(":memory:")   # every column, but no flag yet
        s.executescript((Path(__file__).resolve().parents[2] / "db"
                         / "schema_sqlite.sql").read_text())
        assert precompute.write_one_pass_index(s) == 0

    def test_precompute_writes_it_after_the_flag(self):
        """In the build: `run` writes the flag and then the index, in its one
        transaction; `--only index` writes the index alone."""
        import inspect
        from etl import precompute
        src = inspect.getsource(precompute.run)
        assert (src.index("canonical.materialize(conn)")
                < src.index("write_one_pass_index(conn)"))
        assert "index" in precompute.ONLY


class TestVerifyAsksBothQuestions:

    def test_the_checks_are_registered(self):
        """A check nobody calls is a check that passes for the wrong
        reason."""
        from pathlib import Path
        src = (Path(__file__).resolve().parents[1] / "verify.py").read_text()
        for name in ("check_the_canonical_flag_agrees_with_the_predicate",
                     "check_no_index_is_searched_by_the_canonical_flag"):
            assert src.count(name) >= 2, \
                f"{name} is defined but never called from run()"
