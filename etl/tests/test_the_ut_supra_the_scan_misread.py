"""`etl.twindate`, slice 4: a writ whose own clause reads "ut supra" misread.

Slice 3 (run 46) walks a chain only through writs whose own last clause
reads "ut supra" as `parse_latin.UT_SUPRA_RE` reads it. On the served corpus
of 2026-12-07 (run 48), 53 of the 65 canonical writs on that path stopped at
an undated writ that says no "ut supra", and 12 of those 34 writs (15 chain
rows below them) DO say it, misread by the scan: `Teste at supra.`,
`Teste ut snpra.`, `Teste nt supra.`, `Teste rege ut- supra.`, `Teste rege
ut / supra.`, while their second reading, carried by the parser at ingest,
reads `Teste ut supra.` exactly. So a writ's clause opening (after an
optional `rege`) with two words each one glyph from "ut" and "supra", the
marks the scan adds dropped, is read as "ut supra" only where its one other
reading's clause reads "ut supra" as the parser does: the second scan of the
same print is the witness, as slice 2 takes the twin's clause for a misread
day. Asked twice: where the row itself is judged (`judge`'s routing) and
where a chain is walked through it (`chain_judge`).
"""
from __future__ import annotations

from etl import twindate
from etl.tests.test_the_chain_carried_from_a_second_reading import (
    BODY1, C1, C2, ROOT, T1, UT, _cells, _corpus, _survey)


def _misread(conn, canonical: str, twin: str | None = UT):
    """C1's stored clause reads `canonical`; its twin T1's `twin`."""
    conn.execute("UPDATE entries SET entry_text = ? WHERE id = 2",
                 (BODY1 + " " + canonical,))
    if twin is not None:
        conn.execute("UPDATE entries SET entry_text = ? WHERE id = 5",
                     (BODY1 + " " + twin,))
    conn.commit()
    return conn


def test_a_clause_reading_at_supra_is_read_by_its_twins_ut_supra(tmp_path):
    """C1 prints 'at supra' and its twin 'ut supra': C1 is judged on the
    chain path, and C2's walk goes through it to the root."""
    conn = _misread(_corpus(tmp_path / "r.db"), "Teste at supra.")
    got = _survey(conn, tmp_path)
    assert sorted(got["slugs"]) == [C1, C2], got["classes"]
    assert got["classes"] == {twindate.CHAIN_CARRIED: 2}
    assert ("entry_date", "", "1234-12-15") in _cells(got, C1)
    assert ("entry_date", "", "1234-12-15") in _cells(got, C2)


def test_the_note_names_the_clause_as_the_scan_reads_it(tmp_path):
    conn = _misread(_corpus(tmp_path / "r.db"), "Teste rege nt supra.")
    got = _survey(conn, tmp_path)
    notes = {c["why"] for c in got["cells"] if c["slug"] == C1}
    assert len(notes) == 1
    assert "'Teste rege nt supra.'" in notes.pop()


def test_the_marks_the_scan_adds_are_dropped(tmp_path):
    for i, clause in enumerate(("Teste rege ut- supra.",
                                "Teste rege ut / supra.", "Teste ut ^upra.",
                                "Teste ut snpra.")):
        conn = _misread(_corpus(tmp_path / f"{i}.db"), clause)
        got = _survey(conn, tmp_path)
        assert sorted(got["slugs"]) == [C1, C2], (clause, got["classes"])


def test_a_misread_clause_whose_twin_reads_no_ut_supra_is_refused(tmp_path):
    """Both readings misread: nothing printed apart from the canonical's
    own glyphs says 'ut supra', so the row is not on the chain path and
    the walk from C2 stops at it."""
    conn = _misread(_corpus(tmp_path / "r.db"), "Teste at supra.",
                    "Teste at supra.")
    got = _survey(conn, tmp_path)
    assert got["slugs"] == [], got["classes"]
    assert got["classes"][twindate.C_NO_ROOT] == 1
    assert twindate.CHAIN_CARRIED not in got["classes"]


def test_a_word_two_glyphs_from_ut_or_supra_is_refused(tmp_path):
    for clause in ("Teste lit supra.", "Teste ut supnu."):
        conn = _misread(_corpus(tmp_path / f"{clause[7:10]}.db"), clause)
        got = _survey(conn, tmp_path)
        assert got["slugs"] == [], (clause, got["classes"])


def test_the_misread_words_must_open_the_clause(tmp_path):
    """'at supra' after a witness's name is no reading of the formula."""
    conn = _misread(_corpus(tmp_path / "r.db"),
                    "Teste H. de Burgo comite Kancie at supra.")
    assert _survey(conn, tmp_path)["slugs"] == []


def test_a_misread_link_with_no_second_reading_stops_the_walk(tmp_path):
    """C1 misread and read once only: no witness, so C2 has no chain."""
    conn = _misread(_corpus(tmp_path / "r.db"), "Teste at supra.")
    conn.execute("DELETE FROM entry_identity WHERE entry_id IN (2, 5)")
    conn.execute("DELETE FROM entry_rereadings WHERE entry_id = 2")
    conn.execute("DELETE FROM entries WHERE id = 5")
    conn.commit()
    got = _survey(conn, tmp_path)
    assert C2 not in got["slugs"], got["classes"]
    assert got["classes"][twindate.C_NO_ROOT] == 1


def test_the_reading_is_asked_of_the_words_alone():
    misread = twindate.ut_supra_misread
    assert misread("Pro X. Teste at supra.") == "at supra"
    assert misread("Pro X. Teste rege ut- supra. 21 HENKY III.") == "ut supra"
    assert misread("Pro X. Teste ut supra.") is None      # read already
    assert misread("Pro X. Teste rege apud Clarendonam.") is None
    assert misread("Pro X. Teste lit supra.") is None
    assert misread("Pro X, no clause at supra") is None
    assert misread(None) is None


# The walk through a dated carry. The parser carries 'ut supra' at ingest
# down from a writ dated by its own clause, and stops at the first clause it
# cannot read; on the served corpus of 2026-12-07 each of 24 chains slice 4
# reaches stops one writ further up at a writ the parser (21) or slice 3 (3)
# dated 'ut supra', below a root dated by its own clause. Such a carry is a
# link of the chain, not its root: it holds the twin's date, as inferred,
# and counts toward the parser's depth.

def _carry(conn, date="1234-12-15", conf="inferred", clause=UT):
    """C1 dated 'ut supra' (no date text), as the parser carries it."""
    conn.execute("UPDATE entries SET entry_date = ?, year = ?, month = ?,"
                 " date_confidence = ?, entry_text = ? WHERE id = 2",
                 (date, int(date[:4]), int(date[5:7]), conf,
                  BODY1 + " " + clause))
    conn.commit()
    return conn


def test_a_chain_walks_through_a_writ_the_parser_dated_ut_supra(tmp_path):
    conn = _carry(_corpus(tmp_path / "r.db"))
    got = _survey(conn, tmp_path)
    assert got["slugs"] == [C2], got["classes"]
    assert got["classes"] == {twindate.CHAIN_CARRIED: 1}
    note = {c["why"] for c in got["cells"] if c["slug"] == C2}.pop()
    # the root's own clause follows the root's slug (the review of run 48:
    # the counts between them read as the links' clause)
    assert f"2 writ(s) below {ROOT}, whose own clause reads" in note
    assert ("; 1 writ(s) of its chain already dated 'ut supra'; both"
            " readings hold") in note


def test_a_dated_carry_holding_another_date_stops_the_walk(tmp_path):
    conn = _carry(_corpus(tmp_path / "r.db"), date="1234-12-14")
    got = _survey(conn, tmp_path)
    assert got["slugs"] == [] and got["classes"] == {
        twindate.C_CARRY_OTHER: 1}, got["classes"]


def test_a_dated_carry_not_inferred_stops_the_walk(tmp_path):
    conn = _carry(_corpus(tmp_path / "r.db"), conf="uncertain")
    got = _survey(conn, tmp_path)
    assert got["slugs"] == [] and got["classes"] == {
        twindate.C_CARRY_OTHER: 1}, got["classes"]


def test_a_dated_carry_read_misread_by_its_twin_is_walked(tmp_path):
    """A carry slice 4 dated in an earlier round: 'at supra', its twin's
    'ut supra'."""
    conn = _carry(_corpus(tmp_path / "r.db"), clause="Teste at supra.")
    got = _survey(conn, tmp_path)
    assert got["slugs"] == [C2], got["classes"]


def test_a_dated_writ_with_no_date_text_and_no_ut_supra_is_no_link(tmp_path):
    conn = _carry(_corpus(tmp_path / "r.db"), clause="Teste rege.")
    got = _survey(conn, tmp_path)
    assert got["slugs"] == [] and got["classes"] == {
        twindate.C_ROOT_CARRY: 1}, got["classes"]


def test_dated_carries_count_toward_the_parsers_depth(tmp_path):
    """MAX_INHERIT_DEPTH writs dated 'ut supra' between the root and C1:
    C1 lies one deeper than the parser carries 'inferred', and C2 two."""
    from etl.aalt import parse_latin
    conn = _corpus(tmp_path / "r.db")
    for i in range(parse_latin.MAX_INHERIT_DEPTH):
        conn.execute("INSERT INTO entries (slug, volume_id, entry_text,"
                     " entry_date, year, month, date_confidence,"
                     " is_canonical, entry_order, monarch_id, regnal_year)"
                     " VALUES (?, 1, ?, '1234-12-15', 1234, 12, 'inferred',"
                     " 1, ?, 2, 19)", (f"close-ia_x-{i}", f"Rex {i} habere"
                                       " faciat. " + UT, 99.1 + i / 10))
    conn.commit()
    got = _survey(conn, tmp_path)
    assert got["slugs"] == [] and got["classes"] == {twindate.C_DEEP: 2}, \
        got["classes"]


def test_the_last_clause_is_read_not_the_first(tmp_path):
    """A row whose text holds a clause read 'at supra' and, after it, a
    clause of another kind is read by its LAST clause, as `says_ut_supra`
    reads it: the first is another writ's (the independent review of run
    48 found the opener's choice unpinned)."""
    conn = _misread(_corpus(tmp_path / "r.db"), "Teste at supra. Teste rege.")
    got = _survey(conn, tmp_path)
    assert C1 not in got["slugs"] and C2 not in got["slugs"], got["classes"]
