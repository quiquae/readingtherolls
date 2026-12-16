import sqlite3

from etl.backrefs import anaphors_in, names_in, resolve_backrefs, titles_at


def _db():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY,"
                 " volume_id INTEGER, entry_order INTEGER, entry_text TEXT)")
    return conn


def _add(conn, vol, order, text):
    return conn.execute(
        "INSERT INTO entries (volume_id, entry_order, entry_text)"
        " VALUES (?,?,?)", (vol, order, text)).lastrowid


def _refs(conn, eid=None):
    sql = ("SELECT entry_id, surface, kind, head, resolved_name,"
           " source_entry_id, alternatives, confidence FROM entry_backrefs")
    args = ()
    if eid is not None:
        sql += " WHERE entry_id = ?"
        args = (eid,)
    return [dict(zip(("entry_id", "surface", "kind", "head", "resolved_name",
                      "source_entry_id", "alternatives", "confidence"), r))
            for r in conn.execute(sql + " ORDER BY char_start", args)]


class TestWhatCountsAsStranding:
    def test_a_bare_forename_strands_the_reader_a_full_name_does_not(self):
        assert [a["head"] for a in anaphors_in(
            "Grant to John de Grey. The said John shall hold it.")] == ["John"]
        assert anaphors_in("Grant to John de Grey. The said John de Grey"
                           " shall hold it.") == []

    def test_a_dignity_that_states_its_place_is_not_stranding(self):
        assert anaphors_in("The said earl of Gloucester came.") == []
        assert [a["kind"] for a in anaphors_in("The said earl came.")] == ["title"]

    def test_things_are_never_resolved(self):
        # the commonest back-reference in the corpus by a wide margin, and the
        # one where naming an antecedent would be a guess
        for txt in ("the same manor", "the said sum of 40l.", "the same county",
                    "for the same term", "to be levied as aforesaid"):
            assert anaphors_in(txt) == [], txt

    def test_a_full_stop_after_the_head_does_not_hide_the_reference(self):
        # "the said John. Grant to Robert" — reading "Grant" as John's surname
        # would silently drop a real back-reference
        got = anaphors_in("Licence to the said John. Grant to Robert of a market.")
        assert [a["head"] for a in got] == ["John"]

    def test_the_opening_capital_is_read(self):
        got = anaphors_in("The same Joan acknowledges that she owes 100 marks.")
        assert got and got[0]["surface"] == "The same Joan"


class TestNameAndTitleScanning:
    def test_only_names_carrying_a_surname_can_answer(self):
        # "the said John" resolved to "John" tells the reader nothing new
        assert names_in("Grant to John of a market.") == []
        assert [n[2] for n in names_in("Grant to John de Grey.")] == ["John de Grey"]

    def test_a_patronymic_is_a_name(self):
        # "the said Thomas" used to reach past its own entry because the shared
        # name pattern stops at the forename here
        got = [n[2] for n in names_in(
            "custody of the lands late of Thomas son of Ralph de Normanvill.")]
        assert "Thomas son of Ralph de Normanvill" in got

    def test_a_patronymic_that_identifies_nobody_is_not_collected(self):
        assert [n[2] for n in names_in("Nicholas son of Robert, of Hokesworth.")] \
            == []

    def test_the_inner_man_of_a_double_patronymic_is_found_too(self):
        got = [n[2] for n in names_in(
            "Nicholas son of Robert son of Nicholas de Orston of Hokesworth.")]
        assert "Robert son of Nicholas de Orston" in got

    def test_a_bare_la_is_still_a_surname(self):
        assert [n[2] for n in names_in("held by William la Zouche the younger")] \
            == ["William la Zouche"]

    def test_only_dignities_naming_a_place_can_answer(self):
        assert titles_at("Gilbert, an earl, came.") == []
        assert [t[2] for t in titles_at("Gilbert de Clare, earl of Gloucester.")] \
            == ["earl of Gloucester"]


class TestResolution:
    def test_one_candidate_in_the_same_entry_is_exact(self):
        conn = _db()
        e = _add(conn, 1, 1, "Grant to John de Grey of a market at Ely."
                             " The said John shall hold it for life.")
        resolve_backrefs(conn, quiet=True)
        (r,) = _refs(conn)
        assert r["resolved_name"] == "John de Grey"
        assert r["source_entry_id"] == e and r["confidence"] == "exact"
        assert r["alternatives"] is None

    def test_two_men_of_the_name_keep_both_and_say_so(self):
        conn = _db()
        _add(conn, 1, 1, "Grant to John de Grey and John de Bures."
                         " The said John shall hold it.")
        resolve_backrefs(conn, quiet=True)
        (r,) = _refs(conn)
        assert r["confidence"] == "uncertain"
        assert r["resolved_name"] == "John de Bures"        # the nearer
        assert r["alternatives"] == "John de Grey"          # not thrown away

    def test_nobody_is_made_their_own_sister(self):
        # the real shape: "John Wadham son and heir of Elizabeth Wadham sister
        # of the said Elizabeth" — the nearer Elizabeth is ruled out by the
        # words in between, so the earlier one answers
        conn = _db()
        _add(conn, 1, 1,
             "Elizabeth Popham, Marjory and Alice, kinswomen and heirs of John"
             " Popham. John Wadham son and heir of Elizabeth Wadham sister of"
             " the said Elizabeth.")
        resolve_backrefs(conn, quiet=True)
        (r,) = _refs(conn)
        assert r["resolved_name"] == "Elizabeth Popham"

    def test_the_kin_phrase_may_carry_a_verb(self):
        # "William Cosyn is son and heir of the aforesaid William" — the son is
        # not the father, however the sentence is built
        conn = _db()
        _add(conn, 1, 1, "William Payn held the manor. William Cosyn is son"
                         " and heir of the aforesaid William and Beatrice.")
        resolve_backrefs(conn, quiet=True)
        (r,) = _refs(conn)
        assert r["resolved_name"] == "William Payn"

    def test_an_earlier_entry_answers_when_this_one_cannot(self):
        conn = _db()
        base = _add(conn, 1, 1, "Joan Poucyn acknowledges that she owes 200 marks.")
        e2 = _add(conn, 1, 2, "The same Joan acknowledges that she owes 100 marks.")
        resolve_backrefs(conn, quiet=True)
        (r,) = _refs(conn, e2)
        assert r["resolved_name"] == "Joan Poucyn"
        assert r["source_entry_id"] == base and r["confidence"] == "inferred"

    def test_a_run_of_them_all_reach_the_one_entry_that_names_her(self):
        conn = _db()
        base = _add(conn, 1, 1, "Joan Poucyn acknowledges that she owes 200 marks.")
        for i in range(2, 6):
            _add(conn, 1, i, "The same Joan acknowledges that she owes 100 marks.")
        resolve_backrefs(conn, quiet=True)
        got = _refs(conn)
        assert len(got) == 4
        assert {r["source_entry_id"] for r in got} == {base}

    def test_a_reference_deep_in_its_own_entry_never_reaches_a_neighbour(self):
        # the entry has introduced its own Joan somewhere; answering from the
        # entry above would name a stranger
        conn = _db()
        _add(conn, 1, 1, "Joan Poucyn acknowledges that she owes 200 marks.")
        deep = _add(conn, 1, 2, "Inquisition taken at Cantebreg on the Monday"
                                " after the Annunciation touching the lands and"
                                " tenements held in chief of the king as of the"
                                " honour of Boulogne, services not known, and"
                                " the extent thereof, of the said Joan.")
        resolve_backrefs(conn, quiet=True)
        assert _refs(conn, deep) == []

    def test_a_reference_never_reaches_across_a_volume(self):
        conn = _db()
        _add(conn, 1, 1, "Joan Poucyn acknowledges that she owes 200 marks.")
        _add(conn, 2, 1, "The same Joan acknowledges that she owes 100 marks.")
        resolve_backrefs(conn, quiet=True)
        assert _refs(conn) == []

    def test_a_reference_never_reaches_further_than_the_lookback(self):
        conn = _db()
        _add(conn, 1, 1, "Joan Poucyn acknowledges that she owes 200 marks.")
        for i in range(2, 8):
            _add(conn, 1, i, "Grant to the abbot of Bury of a fair.")
        stranded = _add(conn, 1, 9, "The same Joan owes 100 marks.")
        resolve_backrefs(conn, quiet=True, lookback=2)
        assert _refs(conn, stranded) == []

    def test_a_dignity_resolves_to_the_last_one_named(self):
        conn = _db()
        e = _add(conn, 1, 1, "Pardon to Gilbert de Clare, earl of Gloucester."
                             " The said earl has letters of protection.")
        resolve_backrefs(conn, quiet=True)
        (r,) = _refs(conn)
        assert r["kind"] == "title" and r["resolved_name"] == "earl of Gloucester"
        assert r["source_entry_id"] == e

    def test_the_antecedent_is_quoted_so_the_reading_can_be_checked(self):
        conn = _db()
        _add(conn, 1, 1, "Grant to John de Grey of a market at Ely."
                         " The said John shall hold it for life.")
        resolve_backrefs(conn, quiet=True)
        (r,) = conn.execute("SELECT evidence FROM entry_backrefs").fetchall()
        assert "John de Grey" in r[0]

    def test_idempotent_and_self_cleaning(self):
        conn = _db()
        e = _add(conn, 1, 1, "Grant to John de Grey. The said John shall hold it.")
        first = resolve_backrefs(conn, quiet=True)["resolved"]
        assert resolve_backrefs(conn, quiet=True)["resolved"] == first == 1
        conn.execute("UPDATE entries SET entry_text = 'Grant to John de Grey.'"
                     " WHERE id = ?", (e,))
        assert resolve_backrefs(conn, quiet=True)["resolved"] == 0
