"""`etl.twindate`: one writ read twice, its words counted at one glyph a word.

Guard 1 and the chain path ask that two readings be one writ read twice: the
two texts sharing 0.8 of the LONGER one's words (`share_of_longer`). Run 48
read the near pairs that stop chains at 0.75 to 0.79 (`-02148`, `-01570`,
`-02309`, `-02728`) and found each one writ read twice, short, its unshared
words OCR misreadings on one side or the other (`boberto` for Roberto,
`yicecomes` for vicecomes). Run 49 calibrated a share that counts a word of
one reading shared where the other holds a word within one edit of it, on
the 4,385 pairs of the Latin volumes, against 6,440 adjacent DIFFERENT writs
of the same two scans (a reading against the other reading of the writ above
or below it): at 0.8 of the longer text it lets in one negative the plain
share refuses (two Armagh writs to different addressees, 33 of 41 words), so
the threshold is 0.82, above it; there it takes 104 of the 223 positive pairs
the plain share refuses and no negative. A word of three letters within one
edit is too often another word (`cum`, `eum`), so only words of four letters
or more are matched. Asked only of the Latin volumes, the population it was
calibrated on. Opt-in and a report (`--one-glyph`) until run 59 made it the
default, in one commit with the 12 writs it carries written; the plain share
alone is the report now (`--without-one-glyph`).
"""
from __future__ import annotations

from fractions import Fraction

import pytest

from etl import latinday, twindate
from etl.tests.test_the_chain_carried_from_a_second_reading import (
    BODY1, BODY2, C1, C2, ROOT, ROOT_BODY, T_ROOT_CLAUSE, UT, _corpus)

# C1's second reading, misread one glyph a word in six words: the plain
# share falls under 0.8, the share at one glyph stays whole.
BODY1_MISREAD = ("Mandatum est yicecomiti Wiltesire quod habere faciat"
                 " Wiilelmo de Cantilupo sex damas in foresta de Chipebam de"
                 " dono regis ad pareum suum de Eston instaurandnm sicut rex"
                 " ei coneessit.")
# the same four words misread two glyphs each: no word comes back
BODY1_TWO = ("Mandatum est yicecomitl Wiltesire quod habere faciat"
             " Wiilelno de Cantilupo sex damas in foresta de Chlpebam de"
             " dono regis ad pnreum suum de Eston instanrandnm sicut rex"
             " ei coneesslt.")
# another writ of the same formula: another sheriff, grantee and forest
OTHER_WRIT = ("Mandatum est vicecomiti Sumersete quod habere faciat Ricardo"
              " de Wrotham decem damas in foresta de Selewode de dono regis"
              " ad parcum suum de Stoke instaurandum sicut rex ei concessit.")


def _plain(a, b):
    return twindate.share_of_longer(a, b)


def _glyph(a, b):
    return twindate.share_at_one_glyph(a, b)


def test_the_fixture_s_misreading_is_under_the_plain_share_only():
    assert _plain(BODY1 + " " + UT, BODY1_MISREAD + " " + UT) < twindate.SHARE
    assert _glyph(BODY1 + " " + UT, BODY1_MISREAD + " " + UT) == 1
    assert _glyph(BODY1 + " " + UT, BODY1_TWO + " " + UT) < twindate.SHARE
    assert _glyph(BODY1, OTHER_WRIT) < twindate.GLYPH_SHARE


def test_a_word_one_substitution_off_is_shared():
    assert _glyph("Roberto filio Walteri", "Boberto filio Walteri") == 1
    assert _plain("Roberto filio Walteri", "Boberto filio Walteri") \
        == Fraction(2, 3)


def test_a_word_one_letter_longer_or_shorter_is_shared():
    assert _glyph("custodiam nostram habeat", "custodiamm nostram habeat") == 1
    assert _glyph("custodiam nostram habeat", "custodam nostram habeat") == 1


def test_a_word_of_three_letters_is_never_matched_at_one_glyph():
    """`nec` and `nee` are one edit apart, as `cum` and `eum` are: two words."""
    assert _glyph("nec habeat terram", "nee habeat terram") == Fraction(2, 3)


def test_a_word_of_four_letters_is_matched_at_one_glyph():
    """`GLYPH_LEN` is 4: `suum` read `snum` is one word (run 51's review: a
    length of 5 lived, and would drop 9 of the 104 calibration pairs)."""
    assert _glyph("suum habeat terram", "snum habeat terram") == 1


@pytest.mark.parametrize("a, b", [("sum habeat terram", "suum habeat terram"),
                                  ("suum habeat terram", "sum habeat terram")])
def test_a_word_of_three_letters_is_matched_to_no_word_of_four(a, b):
    """Both words must be of four letters or more, on either side: `sum`
    and `suum` are one edit apart and two words."""
    assert _glyph(a, b) == Fraction(2, 3)


def test_a_word_two_glyphs_off_is_not_shared():
    assert _glyph("roherto habeat terram", "boberto habeat terram") \
        == Fraction(2, 3)


def test_each_word_is_matched_once():
    """Two `roberto` in one reading, one `boberto` in the other: one match."""
    assert _glyph("roberto roberto habeat", "boberto habeat") == Fraction(2, 3)


def test_the_share_is_of_the_longer_text():
    assert _glyph("roberto habeat", "boberto habeat terram nostram") \
        == Fraction(2, 4)


def test_the_share_at_one_glyph_is_never_under_the_plain_share():
    pairs = [(BODY1, BODY1_MISREAD), (BODY1, OTHER_WRIT),
             (BODY1, BODY1_TWO), ("", ""), (None, "x"), (ROOT_BODY, BODY1)]
    for a, b in pairs:
        assert _glyph(a, b) >= _plain(a, b)


def test_one_writ_asks_the_glyph_share_only_when_told_to():
    a, b = BODY1 + " " + UT, BODY1_MISREAD + " " + UT
    assert not twindate.one_writ(a, b)
    assert twindate.one_writ(a, b, glyphs=True)
    assert twindate.one_writ(BODY1, BODY1)           # the plain share holds
    assert not twindate.one_writ(BODY1, OTHER_WRIT, glyphs=True)


def test_the_threshold_sits_above_the_negative_control():
    """The calibration's highest different-writ pair the plain share refuses
    scores 33 of 41 at one glyph: the threshold refuses it."""
    assert twindate.GLYPH_SHARE > Fraction(33, 41)
    assert twindate.GLYPH_SHARE == Fraction(41, 50)


def _misread_twin(conn, twin_id, text):
    conn.execute("UPDATE entries SET entry_text = ? WHERE id = ?",
                 (text, twin_id))
    conn.commit()
    return conn


def _survey(conn, tmp_path, glyphs=True):
    """The chain fixture's survey, its twin's scan read again holding the
    twin's own stored texts (so the scan misreads as the twin does).
    `glyphs=None` names no share, so `survey` takes its own default."""
    aalt = tmp_path / "aalt"
    aalt.mkdir(exist_ok=True)
    texts = [t for (t,) in conn.execute(
        "SELECT entry_text FROM entries WHERE volume_id = 2"
        " ORDER BY entry_order")]
    stream = latinday.stream_of([(1, " ".join(texts).split())])

    def no_page(*a, **k):
        raise AssertionError("a Latin writ asks no page or day reader")
    share = {} if glyphs is None else {"glyphs": glyphs}
    return twindate.survey(conn, cache=str(tmp_path), aalt=str(aalt),
                           pages_for=no_page, days_for=no_page,
                           seen_days={}, seen_pages={},
                           stream_for=lambda ident: stream, **share)


def test_a_link_misread_one_glyph_a_word_is_refused_by_the_plain_share(
        tmp_path):
    """T1 misread: C1 fails guard 1, and C2's chain fails at its link C1."""
    conn = _misread_twin(_corpus(tmp_path / "r.db"), 5,
                         BODY1_MISREAD + " " + UT)
    got = _survey(conn, tmp_path, glyphs=False)
    assert got["slugs"] == []
    assert got["classes"] == {twindate.ONE_WRIT: 1, twindate.C_LINK: 1}


def test_a_survey_naming_no_share_asks_the_share_at_one_glyph(tmp_path):
    """Run 59's flip: the post-write report and any caller that names no
    share judge as the write did."""
    conn = _misread_twin(_corpus(tmp_path / "r.db"), 5,
                         BODY1_MISREAD + " " + UT)
    got = _survey(conn, tmp_path, glyphs=None)
    assert sorted(got["slugs"]) == [C1, C2], got["classes"]
    assert got["glyphed"] == [C1]


def test_asked_at_one_glyph_the_row_and_the_chain_below_it_are_carried(
        tmp_path):
    conn = _misread_twin(_corpus(tmp_path / "r.db"), 5,
                         BODY1_MISREAD + " " + UT)
    got = _survey(conn, tmp_path, glyphs=True)
    assert sorted(got["slugs"]) == [C1, C2], got["classes"]
    assert got["classes"] == {twindate.CHAIN_CARRIED: 2}
    assert got["glyphed"] == [C1]
    for slug in (C1, C2):       # the row itself is the first writ of its chain
        note = {c["why"] for c in got["cells"] if c["slug"] == slug}.pop()
        assert "; 1 writ(s) of its chain one writ read twice only at one" \
            " glyph a word" in note, note


def test_a_root_misread_one_glyph_a_word_is_carried_only_at_one_glyph(
        tmp_path):
    misread = ROOT_BODY
    for word, as_read in (("Matildem", "Matiidem"), ("conversos", "eonversos"),
                          ("Londonie", "Londouie"), ("admittatis", "admittalis"),
                          ("presentium", "presentinm"),
                          ("Christianam", "Chrlstianam"),
                          ("fidelibus", "fldelibus"),
                          ("Stephano", "Stepbano"), ("mandamus", "mandamns")):
        assert misread.count(word) == 1, word
        misread = misread.replace(word, as_read)
    conn = _misread_twin(_corpus(tmp_path / "r.db"), 4,
                         misread + " " + T_ROOT_CLAUSE)
    a, b = (t for (t,) in conn.execute(
        "SELECT entry_text FROM entries WHERE id IN (1, 4) ORDER BY id"))
    assert twindate.share_of_longer(a, b) < twindate.SHARE
    assert twindate.share_at_one_glyph(a, b) == 1
    got = _survey(conn, tmp_path, glyphs=False)
    assert got["classes"] == {twindate.C_ROOT_TWIN: 2}
    got = _survey(conn, tmp_path, glyphs=True)
    assert sorted(got["slugs"]) == [C1, C2], got["classes"]
    # the root is the one writ of the chain read twice only at one glyph,
    # and each carried row's note says so (run 51's review: unpinned)
    assert got["glyphed"] == [ROOT]
    for slug in (C1, C2):
        note = {c["why"] for c in got["cells"] if c["slug"] == slug}.pop()
        assert "; 1 writ(s) of its chain one writ read twice only at one" \
            " glyph a word" in note, note


def test_two_glyphs_a_word_is_refused_even_when_asked(tmp_path):
    conn = _misread_twin(_corpus(tmp_path / "r.db"), 5, BODY1_TWO + " " + UT)
    got = _survey(conn, tmp_path, glyphs=True)
    assert got["slugs"] == []
    assert got["classes"] == {twindate.ONE_WRIT: 1, twindate.C_LINK: 1}


def test_another_writ_of_the_same_formula_is_refused_even_when_asked(
        tmp_path):
    conn = _misread_twin(_corpus(tmp_path / "r.db"), 5, OTHER_WRIT + " " + UT)
    got = _survey(conn, tmp_path, glyphs=True)
    assert got["slugs"] == []
    assert got["classes"] == {twindate.ONE_WRIT: 1, twindate.C_LINK: 1}


def test_only_the_latin_volumes_are_asked_at_one_glyph(tmp_path):
    """The population the share was calibrated on: an English volume's
    pair keeps the plain share whatever is asked."""
    conn = _misread_twin(_corpus(tmp_path / "r.db"), 5,
                         BODY1_MISREAD + " " + UT)
    conn.execute("UPDATE volumes SET language = 'english'")
    conn.commit()
    got = _survey(conn, tmp_path, glyphs=True)
    # refused at guard 1 and at the link, as by default: not by a later
    # guard an English volume would fail anyway (its neighbours, its heads)
    assert got["classes"] == {twindate.ONE_WRIT: 1, twindate.C_LINK: 1}
    assert got["glyphed"] == []


def test_the_command_refuses_to_write_by_the_plain_share_alone(tmp_path):
    """The plain share alone is a report: a write by it would leave rows
    the default survey carries, which the next default write then takes."""
    db = tmp_path / "r.db"
    _misread_twin(_corpus(db), 5, BODY1_MISREAD + " " + UT).close()
    ledger = tmp_path / "ledger.csv"
    for flag in ("--apply", "--revert"):
        assert twindate.main([str(db), "--without-one-glyph", flag, "--cache",
                              str(tmp_path), "--ledger", str(ledger)]) == 2
    assert not ledger.exists()


def test_the_command_asks_the_share_at_one_glyph_unless_told_not_to(
        tmp_path, monkeypatch):
    """The write and its gate's remedy ask the default survey: since run 59
    that is the share at one glyph, and `--without-one-glyph` the plain one."""
    db = tmp_path / "r.db"
    _misread_twin(_corpus(db), 5, BODY1_MISREAD + " " + UT).close()
    asked = []

    def spy(conn, cache, **kw):
        asked.append(kw["glyphs"])
        return {"seen": 0}
    monkeypatch.setattr(twindate, "survey", spy)
    monkeypatch.setattr(twindate, "report", lambda conn, got: None)
    ledger = str(tmp_path / "ledger.csv")
    twindate.main([str(db), "--cache", str(tmp_path), "--ledger", ledger])
    twindate.main([str(db), "--cache", str(tmp_path), "--ledger", ledger,
                   "--without-one-glyph"])
    assert asked == [True, False]
    with pytest.raises(SystemExit):     # the opt-in flag is gone
        twindate.main([str(db), "--one-glyph", "--cache", str(tmp_path)])


@pytest.mark.parametrize("a, b", [("habeat", "habeas"), ("habeat", "habeant"),
                                  ("habeat", "habet"), ("habeat", "habeat")])
def test_within_one_edit(a, b):
    assert twindate._within_one(a, b)


@pytest.mark.parametrize("a, b", [("habeat", "habeas!"), ("habeat", "hbeas"),
                                  ("habeat", "tabeas"), ("abc", "abcde")])
def test_not_within_one_edit(a, b):
    assert not twindate._within_one(a, b)


def test_a_pair_off_the_chain_path_keeps_the_plain_share(tmp_path):
    """C1's twin prints a clause, so C1 is slice 2's (the Latin path), not
    the chain's: guard 1 asks it the plain share even at one glyph, and so
    does C2's chain of its link C1 (run 51's review: run 49 walked the chain
    through C1 at one glyph, so C2 was dated below a link its own guard 1
    left undated)."""
    conn = _misread_twin(_corpus(tmp_path / "r.db"), 5,
                         BODY1_MISREAD + " " + UT)
    conn.execute("UPDATE entries SET raw_date_text = 'xv. die Decembris'"
                 " WHERE id = 5")
    conn.commit()
    got = _survey(conn, tmp_path, glyphs=True)
    assert got["slugs"] == [], got["classes"]
    assert got["classes"] == {twindate.ONE_WRIT: 1, twindate.C_LINK: 1}


@pytest.mark.parametrize("text, raw, twin_text, twin_raw, chain", [
    (BODY1 + " " + UT, None, BODY1 + " " + UT, None, True),
    (BODY1 + " " + UT, "", BODY1 + " " + UT, "  ", True),
    # the canonical's "ut supra" misread, its second reading the witness
    (BODY1 + " Teste at supra.", None, BODY1 + " " + UT, None, True),
    (BODY1 + " Teste at supra.", None, BODY1 + " Teste at supra.", None,
     False),
    (BODY1 + " " + UT, None, BODY1 + " " + UT, "xv. die Decembris", False),
    (BODY1 + " " + UT, "xv. die Decembris", BODY1 + " " + UT, None, False),
    (BODY1 + " " + T_ROOT_CLAUSE, None, BODY1 + " " + UT, None, False),
], ids=["no-date-text", "blank-date-text", "misread-witnessed",
        "misread-unwitnessed", "twin-prints-a-date", "row-prints-a-date",
        "own-clause-dated"])
def test_on_the_chain_path(text, raw, twin_text, twin_raw, chain):
    assert twindate.on_the_chain_path(text, raw, twin_text, twin_raw) is chain


# Run 51's review: a reading holding part of its neighbour lowers the share,
# and the share at one glyph must not carry such a pair over a witness clause
# the other reading lacks.
# four words: short enough that the share at one glyph reaches 0.82, so
# the clause, not the share, is what refuses the pair
NEIGHBOUR_CLAUSE = "Teste rege apud Windesoram."


def test_a_pair_one_clause_apart_is_not_one_writ_at_one_glyph():
    a = BODY1 + " " + UT
    b = NEIGHBOUR_CLAUSE + " " + BODY1_MISREAD + " " + UT
    assert twindate.share_of_longer(a, b) < twindate.SHARE
    assert twindate.share_at_one_glyph(a, b) >= twindate.GLYPH_SHARE
    assert (latinday._clauses(a), latinday._clauses(b)) == (1, 2)
    assert not twindate.one_writ(a, b, glyphs=True)
    assert not twindate.one_writ(b, a, glyphs=True)


def test_a_neighbour_s_heading_holding_no_clause_is_still_one_writ():
    """`-02309`'s shape: its second reading also holds the next writ's
    heading and address, no clause (run 49, read on the scan)."""
    a = BODY1 + " " + UT
    b = BODY1_MISREAD + " " + UT + " Pro Curzun."
    assert twindate.share_of_longer(a, b) < twindate.SHARE
    assert twindate.share_at_one_glyph(a, b) >= twindate.GLYPH_SHARE
    assert latinday._clauses(a) == latinday._clauses(b) == 1
    assert twindate.one_writ(a, b, glyphs=True)


def test_a_link_whose_twin_holds_another_clause_is_refused_at_one_glyph(
        tmp_path):
    """T1 misread one glyph a word and opening with the writ above's clause:
    refused as a row and as C2's link, even when asked at one glyph."""
    conn = _misread_twin(_corpus(tmp_path / "r.db"), 5,
                         NEIGHBOUR_CLAUSE + " " + BODY1_MISREAD + " " + UT)
    a, b = (t for (t,) in conn.execute(
        "SELECT entry_text FROM entries WHERE id IN (2, 5) ORDER BY id"))
    assert twindate.share_of_longer(a, b) < twindate.SHARE
    assert twindate.share_at_one_glyph(a, b) >= twindate.GLYPH_SHARE
    got = _survey(conn, tmp_path, glyphs=True)
    assert got["slugs"] == [], got["classes"]
    assert got["classes"] == {twindate.ONE_WRIT: 1, twindate.C_LINK: 1}


def test_a_root_whose_twin_holds_another_clause_is_refused_at_one_glyph(
        tmp_path):
    misread = ROOT_BODY
    for word, as_read in (("Matildem", "Matiidem"), ("conversos", "eonversos"),
                          ("Londonie", "Londouie"), ("admittatis", "admittalis"),
                          ("presentium", "presentinm"),
                          ("Christianam", "Chrlstianam"),
                          ("fidelibus", "fldelibus"),
                          ("Stephano", "Stepbano"), ("mandamus", "mandamns")):
        misread = misread.replace(word, as_read)
    conn = _misread_twin(_corpus(tmp_path / "r.db"), 4,
                         NEIGHBOUR_CLAUSE + " " + misread + " "
                         + T_ROOT_CLAUSE)
    a, b = (t for (t,) in conn.execute(
        "SELECT entry_text FROM entries WHERE id IN (1, 4) ORDER BY id"))
    assert twindate.share_of_longer(a, b) < twindate.SHARE
    assert twindate.share_at_one_glyph(a, b) >= twindate.GLYPH_SHARE
    got = _survey(conn, tmp_path, glyphs=True)
    assert got["slugs"] == [], got["classes"]
    assert got["classes"] == {twindate.C_ROOT_TWIN: 2}
