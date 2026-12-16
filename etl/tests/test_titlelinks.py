import csv
import sqlite3

from etl.titlelinks import (conferrals_in, index_volume_counts,
                            link_title_grants, office_lookup,
                            propose_title_merges, tag_title_holders)


def _confer(text):
    return {(c["formula"], c["title"], c["of"], c["who"])
            for c in conferrals_in(text)}


def _db():
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, entry_text TEXT,"
        " entry_date TEXT, primary_type TEXT);"
        "CREATE TABLE offices (id INTEGER PRIMARY KEY, canonical_name TEXT,"
        " title TEXT, of_place TEXT, holder_count INTEGER, also_known_as TEXT);"
        "CREATE TABLE office_holders (office_id INTEGER, person_id INTEGER,"
        " first_date TEXT, last_date TEXT);"
        "CREATE TABLE office_holder_entries (office_id INTEGER,"
        " person_id INTEGER, entry_id INTEGER);"
        "CREATE TABLE printed_index (volume_ia_id TEXT, headword TEXT,"
        " description TEXT);"
        "CREATE TABLE persons (id INTEGER PRIMARY KEY, canonical_name TEXT,"
        " forename TEXT);")
    return conn


def _office(conn, oid, canon, title, place, holders=1, also=None):
    conn.execute("INSERT INTO offices VALUES (?,?,?,?,?,?)",
                 (oid, canon, title, place, holders, also))


def _entry(conn, eid, text, date=None, ptype=None):
    conn.execute("INSERT INTO entries VALUES (?,?,?,?)", (eid, text, date, ptype))


def _index(conn, vol, headword=None, description=None):
    conn.execute("INSERT INTO printed_index VALUES (?,?,?)",
                 (vol, headword, description))


class TestWhoHeldIt:
    def _bury(self, conn):
        _office(conn, 1, "abbot of Bury St. Edmunds", "abbot", "Bury St. Edmunds")
        conn.execute("INSERT INTO office_holders VALUES (1, 7, '1300-01-01',"
                     " '1310-12-31')")

    def test_one_holder_across_the_date_is_named_as_an_inference(self):
        conn = _db()
        self._bury(conn)
        _entry(conn, 1, "Pardon to the abbot of Bury St. Edmunds.", "1305-06-01")
        tag_title_holders(conn, quiet=True)
        (r,) = conn.execute("SELECT person_id, n_candidates, confidence"
                            " FROM entry_title_holders").fetchall()
        assert r == (7, 1, "inferred")     # an attestation window, never "exact"

    def test_two_holders_across_the_date_are_both_named(self):
        conn = _db()
        self._bury(conn)
        conn.execute("INSERT INTO office_holders VALUES (1, 8, '1304-01-01',"
                     " '1320-12-31')")
        _entry(conn, 1, "Pardon to the abbot of Bury St. Edmunds.", "1305-06-01")
        tag_title_holders(conn, quiet=True)
        got = conn.execute("SELECT person_id, confidence FROM"
                           " entry_title_holders ORDER BY person_id").fetchall()
        assert got == [(7, "uncertain"), (8, "uncertain")]

    def test_a_date_outside_every_window_names_nobody(self):
        """Nobody is named — and the title is still recorded.

        The roll says "the abbot of Bury St. Edmunds" whether or not we can
        say which abbot, and that is evidence about the office even when it
        is not evidence about a man."""
        conn = _db()
        self._bury(conn)
        _entry(conn, 1, "Pardon to the abbot of Bury St. Edmunds.", "1350-06-01")
        tag_title_holders(conn, quiet=True)
        got = conn.execute("SELECT title, person_id, confidence, reason FROM"
                           " entry_title_holders").fetchall()
        assert len(got) == 1
        title, pid, conf, reason = got[0]
        assert title == "abbot of Bury St. Edmunds"
        assert pid is None and conf == "exact"
        assert "no holder" in reason

    def test_an_undated_entry_names_nobody(self):
        conn = _db()
        self._bury(conn)
        _entry(conn, 1, "Pardon to the abbot of Bury St. Edmunds.", None)
        tag_title_holders(conn, quiet=True)
        got = conn.execute("SELECT person_id, reason FROM"
                           " entry_title_holders").fetchall()
        assert len(got) == 1 and got[0][0] is None
        assert "no date" in got[0][1]

    def test_one_entry_naming_an_office_twice_records_it_once(self):
        """The UNIQUE constraint cannot do this job: SQLite counts two NULLs
        as different values, so an unnamed title would store once per
        mention."""
        conn = _db()
        self._bury(conn)
        _entry(conn, 1, "Pardon to the abbot of Bury St. Edmunds, and mandate"
                        " to the abbot of Bury St. Edmunds to admit him.",
               "1350-06-01")
        tag_title_holders(conn, quiet=True)
        assert conn.execute("SELECT COUNT(*) FROM entry_title_holders"
                            ).fetchone()[0] == 1

    def test_a_title_the_entry_already_attaches_to_a_man_needs_no_help(self):
        conn = _db()
        self._bury(conn)
        _entry(conn, 1, "Pardon to Richard de Draghton, abbot of Bury St."
                        " Edmunds.", "1305-06-01")
        tag_title_holders(conn, quiet=True)
        assert conn.execute("SELECT COUNT(*) FROM entry_title_holders"
                            ).fetchone()[0] == 0

    def test_a_rank_many_men_carry_at_once_is_left_alone(self):
        conn = _db()
        _office(conn, 2, "merchant of Luca", "merchant", "Luca")
        conn.execute("INSERT INTO office_holders VALUES (2, 9, '1300-01-01',"
                     " '1310-12-31')")
        _entry(conn, 1, "Safe conduct for the merchants of Luca.", "1305-06-01")
        tag_title_holders(conn, quiet=True)
        assert conn.execute("SELECT COUNT(*) FROM entry_title_holders"
                            ).fetchone()[0] == 0

    def test_the_entry_s_own_initial_decides_between_two_holders(self):
        conn = _db()
        _office(conn, 1, "bishop of Worcester", "bishop", "Worcester")
        conn.execute("INSERT INTO persons VALUES (7,'Godfrey Giffard','Godfrey'),"
                     " (8,'Walter de Cantilupe','Walter')")
        conn.execute("INSERT INTO office_holders VALUES (1,7,'1279-01-01',"
                     "'1300-12-31'), (1,8,'1280-01-01','1299-12-31')")
        _entry(conn, 1, "Whereas Henry le Fouz impleads G. bishop of Worcester"
                        " concerning dower.", "1286-08-17")
        tag_title_holders(conn, quiet=True)
        got = conn.execute("SELECT person_id, confidence FROM"
                           " entry_title_holders").fetchall()
        assert got == [(7, "inferred")]

    def test_an_initial_no_holder_answers_to_names_nobody(self):
        conn = _db()
        _office(conn, 1, "bishop of Worcester", "bishop", "Worcester")
        conn.execute("INSERT INTO persons VALUES (7,'Godfrey Giffard','Godfrey')")
        conn.execute("INSERT INTO office_holders VALUES (1,7,'1279-01-01',"
                     "'1300-12-31')")
        _entry(conn, 1, "Order to W. bishop of Worcester to do right.",
               "1286-08-17")
        tag_title_holders(conn, quiet=True)
        got = conn.execute("SELECT person_id, reason FROM"
                           " entry_title_holders").fetchall()
        # Godfrey is not W., so he is not offered. The office is still named.
        assert len(got) == 1 and got[0][0] is None
        assert "initial" in got[0][1]

    def test_a_folded_spelling_still_finds_its_office(self):
        conn = _db()
        _office(conn, 1, "earl of Gloucester", "earl", "Gloucester", 2,
                also="Earl of Gloucestre")
        assert office_lookup(conn)["earl of gloucestre"] == 1


class TestWhatMadeThemAHolder:
    def test_naming_an_office_is_not_conferring_it(self):
        # every one of these mentions an office AND a conferring act, and in
        # none of them did the act confer that office
        for text in (
                "Grant to William Mareschal, chaplain, of the custody of the"
                " free chapel at Islep.",
                "Presentation of Hugh Wacham, parson of Babkary, to the"
                " church of Trou.",           # he is ALREADY parson of Babkary
                "Appointment of Walter de Gloucestre, escheator beyond Trent,"
                " and Robert de Grendon, sheriff of Glamorgan, to select men.",
                "Appointment of John le Blund, mayor, and Hugh Pourt, sheriffs"
                " of London, to go to the Friars Minors.",
                "Commitment to Thomas Lytewyn of the keeping of lands in the"
                " county of Surrey.",
                "Pardon to the abbot of Bury for a trespass."):
            # the church of Trou IS conferred in that one; Babkary is not
            assert {c for c in _confer(text) if c[2] != "Trou"} == set(), text

    def test_the_shapes_that_do_confer_one(self):
        assert ("appointed", "sheriff", "Kent", "John Poucyn") in _confer(
            "Appointment of John Poucyn as sheriff of Kent, during pleasure.")
        # ONE act: the entry presents him to a church and never says whether
        # the editors will file him as parson, rector or vicar
        assert _confer("Presentation of Robert de Rissheton to the church of"
                       " Gaytyngton, in the diocese of Lincoln.") == {
            ("presented", None, "Gaytyngton", "Robert de Rissheton")}
        assert ("created", "earl", "Suffolk", "Robert de Ufford") in _confer(
            "Order to pay 10l. to Robert de Ufford, whom the king lately"
            " created earl of Suffolk.")
        assert ("granted the dignity", "earl", "Salisbury", "William Montagu") \
            in _confer("Grant to William Montagu of the earldom of Salisbury,"
                       " to hold to him and his heirs.")

    def test_a_dignity_recited_is_not_a_dignity_given(self):
        assert _confer("Grant to John Belde of the office of feodary of lands"
                       " pertaining to the earldom of Salisbury.") == set()

    def _kent(self, conn, first, last):
        _office(conn, 1, "sheriff of Kent", "sheriff", "Kent")
        conn.execute("INSERT INTO persons VALUES (7,'John Poucyn','John')")
        conn.execute("INSERT INTO office_holders VALUES (1,7,?,?)",
                     (first, last))

    def test_a_grant_the_fasti_agrees_with_is_exact(self):
        conn = _db()
        self._kent(conn, "1300-01-01", "1310-12-31")
        _entry(conn, 1, "Appointment of John Poucyn as sheriff of Kent, during"
                        " pleasure.", "1300-01-01", "appointment")
        link_title_grants(conn, quiet=True)
        (r,) = conn.execute("SELECT entry_id, formula, office_id, person_id,"
                            " confidence FROM office_grants").fetchall()
        assert r == (1, "appointed", 1, 7, "exact")

    def test_a_grant_later_than_the_first_attestation_is_doubted(self):
        conn = _db()
        self._kent(conn, "1290-01-01", "1310-12-31")
        _entry(conn, 1, "Appointment of John Poucyn as sheriff of Kent, during"
                        " pleasure.", "1305-01-01", "appointment")
        link_title_grants(conn, quiet=True)
        assert conn.execute("SELECT confidence FROM office_grants"
                            ).fetchone()[0] == "inferred"

    def test_a_conferral_the_fasti_never_heard_of_is_kept_anyway(self):
        # the office layer has no such tenure. The act still happened, and the
        # entry still says so, so the words are kept and the gap is countable
        conn = _db()
        _office(conn, 1, "sheriff of Kent", "sheriff", "Kent")
        conn.execute("INSERT INTO persons VALUES (7,'John Poucyn','John')")
        _entry(conn, 1, "Appointment of John Poucyn as sheriff of Kent.",
               "1300-01-01", "appointment")
        got = link_title_grants(conn, quiet=True)
        assert got["grants"] == 1 and got["linked"] == 1
        (r,) = conn.execute("SELECT confidence, evidence, first_attested"
                            " FROM office_grants").fetchall()
        assert r[0] == "inferred" and "sheriff of Kent" in r[1] and r[2] is None

    def test_a_presentation_takes_the_word_the_fasti_uses(self):
        conn = _db()
        _office(conn, 1, "rector of Gaytyngton", "rector", "Gaytyngton")
        conn.execute("INSERT INTO persons VALUES (7,'Robert de Rissheton',"
                     "'Robert')")
        _entry(conn, 1, "Presentation of Robert de Rissheton to the church of"
                        " Gaytyngton.", "1300-01-01", "presentation")
        link_title_grants(conn, quiet=True)
        assert conn.execute("SELECT title, office_id FROM office_grants"
                            ).fetchall() == [("rector", 1)]

    def test_a_church_the_fasti_files_nobody_under_is_not_given_a_word(self):
        conn = _db()
        conn.execute("INSERT INTO persons VALUES (7,'Robert de Rissheton',"
                     "'Robert')")
        _entry(conn, 1, "Presentation of Robert de Rissheton to the church of"
                        " Gaytyngton.", "1300-01-01", "presentation")
        link_title_grants(conn, quiet=True)
        assert conn.execute("SELECT title FROM office_grants").fetchall() \
            == [("incumbent",)]

    def test_an_office_the_corpus_does_not_have_is_still_recorded(self):
        conn = _db()
        conn.execute("INSERT INTO persons VALUES (7,'John Poucyn','John')")
        _entry(conn, 1, "Appointment of John Poucyn as sheriff of Kent.",
               "1300-01-01", "appointment")
        got = link_title_grants(conn, quiet=True)
        assert got["grants"] == 1 and got["linked"] == 0
        (r,) = conn.execute("SELECT title, of_place, grantee, office_id,"
                            " confidence FROM office_grants").fetchall()
        assert r == ("sheriff", "Kent", "John Poucyn", None, "uncertain")


class TestMergingSpellings:
    def _pair(self, conn, head, variant, title, place_head, place_var):
        _office(conn, 1, head, title, place_head, 5)
        _office(conn, 2, variant, title, place_var, 1)

    def test_a_variant_no_volume_prints_folds_into_one_two_volumes_do(self, tmp_path):
        conn = _db()
        self._pair(conn, "nun of Hegham", "nun of Heyham", "nun",
                   "Hegham", "Heyham")
        for v in ("vol1", "vol2", "vol3"):
            _index(conn, v, headword="Hegham")
        out = tmp_path / "m.csv"
        propose_title_merges(conn, csv_path=str(out), quiet=True)
        rows = list(csv.DictReader(out.open()))
        assert [r["variant"] for r in rows] == ["nun of Heyham"]
        assert rows[0]["status"] == "proposed" and rows[0]["decided_by"]

    def test_two_real_places_are_a_collision_and_are_refused(self, tmp_path):
        conn = _db()
        self._pair(conn, "clerk of Herefordshire", "clerk of Hertfordshire",
                   "clerk", "Herefordshire", "Hertfordshire")
        for v in ("vol1", "vol2", "vol3"):
            _index(conn, v, headword="Herefordshire")
            _index(conn, v, headword="Hertfordshire")
        out = tmp_path / "m.csv"
        got = propose_title_merges(conn, csv_path=str(out), quiet=True)
        assert got["proposed"] == 0
        assert got["both spellings are real: a collision, not a misreading"] == 1

    def test_a_head_only_one_volume_prints_cannot_lead(self, tmp_path):
        conn = _db()
        self._pair(conn, "nun of Hegham", "nun of Heyham", "nun",
                   "Hegham", "Heyham")
        _index(conn, "vol1", headword="Hegham")      # one volume is not evidence
        out = tmp_path / "m.csv"
        got = propose_title_merges(conn, csv_path=str(out), quiet=True)
        assert got["proposed"] == 0
        assert got["head spelling is not in two volumes of the index"] == 1

    def test_a_sheriff_is_never_folded_into_an_escheator(self, tmp_path):
        conn = _db()
        _office(conn, 1, "sheriff of Norfolk", "sheriff", "Norfolk", 9)
        _office(conn, 2, "escheator of Norfolc", "escheator", "Norfolc", 1)
        for v in ("vol1", "vol2"):
            _index(conn, v, headword="Norfolk")
        out = tmp_path / "m.csv"
        assert propose_title_merges(conn, csv_path=str(out), quiet=True
                                    )["proposed"] == 0

    def test_a_different_first_letter_is_two_places_not_one(self, tmp_path):
        # Terni and Ferns are four real letters apart from being the same see
        conn = _db()
        self._pair(conn, "bishop of Ferns", "bishop of Terni", "bishop",
                   "Ferns", "Terni")
        for v in ("vol1", "vol2"):
            _index(conn, v, headword="Ferns")
        out = tmp_path / "m.csv"
        assert propose_title_merges(conn, csv_path=str(out), quiet=True
                                    )["proposed"] == 0

    def test_where_two_heads_answer_the_closest_wins_and_says_so(self, tmp_path):
        conn = _db()
        _office(conn, 1, "canon of Rheims", "canon", "Rheims", 9)
        _office(conn, 2, "canon of Rhemes", "canon", "Rhemes", 8)
        _office(conn, 3, "canon of Reims", "canon", "Reims", 1)
        for v in ("vol1", "vol2"):
            _index(conn, v, headword="Rheims")
            _index(conn, v, headword="Rhemes")
        out = tmp_path / "m.csv"
        propose_title_merges(conn, csv_path=str(out), quiet=True)
        rows = [r for r in csv.DictReader(out.open())
                if r["variant"] == "canon of Reims"]
        assert len(rows) == 1                    # one head, not two proposals
        assert "answers to it too" in rows[0]["note"]

    def test_a_curators_row_survives_a_rerun_untouched(self, tmp_path):
        conn = _db()
        self._pair(conn, "nun of Hegham", "nun of Heyham", "nun",
                   "Hegham", "Heyham")
        for v in ("vol1", "vol2"):
            _index(conn, v, headword="Hegham")
        out = tmp_path / "m.csv"
        propose_title_merges(conn, csv_path=str(out), quiet=True)
        text = out.read_text().replace("proposed", "rejected")
        out.write_text(text)
        propose_title_merges(conn, csv_path=str(out), quiet=True)
        rows = list(csv.DictReader(out.open()))
        assert len(rows) == 1 and rows[0]["status"] == "rejected"


def test_one_volume_is_never_evidence():
    conn = _db()
    _index(conn, "vol1", headword="Gloucester", description="earl of Gloucester")
    _index(conn, "vol2", headword="Gloucester")
    counts = index_volume_counts(conn)
    assert counts["gloucester"] == 2
    assert counts["earl of gloucester"] == 1
