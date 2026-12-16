"""Venn's Alumni Cantabrigienses as a register, and the proposals file.

All pure: the register text is inlined, so nothing here touches the network or
the corpus. The cases are the ones that were actually wrong before the guards
went in, read back out of the Archive scans.
"""
import csv

from etl import biography_registers as BR


# --- the OCR damage the parser has to survive -------------------------------

def test_a_word_broken_across_a_line_is_rejoined():
    """'Swan- nington' is one Norfolk parish, not two tokens."""
    assert BR._dehyphenate("R. of Swan- nington, Norfolk") == \
        "R. of Swannington, Norfolk"


def test_a_real_compound_survives_dehyphenation():
    assert BR._dehyphenate("Newton-le-Willows") == "Newton-le-Willows"


def test_a_runon_headword_starts_the_next_mans_entry():
    """The flattened OCR runs one entry into the next on a single line. The
    tail must become the next man, not be dropped and not stay attached: this
    is how William Alnewyke collected William Alnwick's bishoprics."""
    block = ("ALNEWYKE, WILLIAM. Pensioner at King's Hall, 1445-60. "
             "ALNWICK, WILLIAM B. at Alnwick. Bishop of Lincoln, 1436.")
    got = list(BR._venn_split_runons("ALNEWYKE", "WILLIAM", block))
    assert len(got) == 2
    assert got[0][0] == "ALNEWYKE" and "Bishop of Lincoln" not in got[0][2]
    assert got[1][0] == "ALNWICK" and "Bishop of Lincoln" in got[1][2]


def test_a_headword_glued_to_a_figure_still_splits():
    """'Died Aug. 20, 1349IXWORTH, JOHN' has no word boundary to anchor on."""
    got = list(BR._venn_split_runons(
        "IXWORTH", "JOHN", "IXWORTH, JOHN DE. Died Aug. 20, 1349IXWORTH, JOHN. LL.D."))
    assert len(got) == 2 and got[1][0] == "IXWORTH"


# --- what counts as a benefice ----------------------------------------------

def test_a_dated_benefice_is_parsed_with_its_place_and_year():
    """The county between the parish and the year is a phrase here, not the
    usual abbreviation, and the clause still has to resolve."""
    from etl.phonetic import skeleton
    hw = BR.parse_venn("ALBON, JOHN. LL.B. R. of Newton, Isle of Ely, 1406.", "ia1")
    assert len(hw) == 1
    assert hw[0]["year"] == 1406
    assert hw[0]["offices"][0][0] == "incumbent"
    # places are stored as phonetic skeletons: the rolls spell them as heard
    assert hw[0]["offices"][0][1] == (skeleton("Newton"),)


def test_each_benefice_becomes_its_own_dated_headword():
    """A man presented twice gives two testable years, not a range."""
    hw = BR.parse_venn(
        "BERESFORD, JAMES. V. of Chesterfield, 1484. R. of Whittington, 1487.", "ia1")
    assert sorted(h["year"] for h in hw) == [1484, 1487]


def test_serving_a_bishop_does_not_make_a_man_a_bishop():
    """'Commissary FOR Bishop of Ely, 1405' is the trap: the preposition is
    what says the office belongs to somebody else."""
    hw = BR.parse_venn(
        "ALBON, JOHN. LL.B. Commissary for Bishop of Ely, 1405.", "ia1")
    assert hw == []


def test_an_entry_naming_a_georgian_year_is_dropped_whole():
    """William Aldrich was admitted in 1745; he did not hold a living in 1506.
    The late year means the OCR ran two men together, so neither clause is
    trustworthy and the entry goes."""
    hw = BR.parse_venn(
        "ALDRICH, WILLIAM. Adm. sizar at Sidney, June 24, 1745. "
        "V. of Witchford, 1506.", "ia1")
    assert hw == []


def test_a_tudor_benefice_is_out_of_period():
    hw = BR.parse_venn("ALLEN, JOHN. R. of Dickleburgh, Norfolk, 1533.", "ia1")
    assert hw == []


# --- our side of the match ---------------------------------------------------

def test_the_office_vocabulary_is_derived_not_written_out():
    """The words come from etl.biography's shared dignities plus the corpus's
    own offices table. Nothing here should need a list typed from memory."""
    from etl.biography import _TOKEN_TO_DIGNITY
    base = BR.office_vocabulary()
    assert set(_TOKEN_TO_DIGNITY) <= set(base)          # the shared dignities

    widened = BR.office_vocabulary(["escheator", "coroner", "coshereder"])
    assert widened["escheator"] == "escheator"          # the index's own words
    assert widened["coshereder"] == "coshereder"        # even ones we never saw
    assert set(base) <= set(widened)                    # widening only adds


def test_a_missing_offices_table_is_survivable(tmp_path):
    """The matcher must still work against a bare persons JSON, just narrower."""
    assert BR.corpus_office_titles(None) == set()
    assert BR.corpus_office_titles(str(tmp_path / "nope.db")) == set()


def test_the_rolls_words_for_a_parish_priest_all_fold_together():
    """Le Neve's vocabulary has no word for a parish priest, which is why the
    incumbent class exists. Parson, rector and vicar name one benefice, and the
    corpus is the evidence: 113 places are recorded under both parson and
    rector, 47 under both parson and vicar."""
    for word in ("parson", "rector", "vicar"):
        got = BR.person_parish_offices({"titles": f"{word} of Penderyn"})
        assert got and got[0][0] == "incumbent"


def test_an_office_the_index_knows_is_read_without_being_enumerated():
    """The point of deriving: widen the vocabulary and the matcher reads the new
    word on BOTH sides, with no edit to this module."""
    vocab = BR.office_vocabulary(["escheator"])
    assert BR.person_parish_offices({"titles": "escheator of Kent"}, vocab) == \
        [("escheator", BR._title_tokens("Kent"))]
    hw = BR.parse_venn("PECHE, JOHN. Escheator of Kent, 1350.", "ia1", vocab)
    assert len(hw) == 1 and hw[0]["offices"][0][0] == "escheator"


def test_a_longer_office_word_wins_over_the_one_inside_it():
    """'archbishop of York' must not be read as 'bishop of York'."""
    got = BR.person_parish_offices({"titles": "archbishop of York"})
    assert got and got[0][0] == "archbishop"


def test_an_office_with_no_place_is_not_a_target():
    """'chaplain' identifies nobody; 'parson of Penderyn' identifies a man."""
    assert BR.person_parish_offices({"titles": "chaplain; clerk"}) == []
    assert BR.is_parish_target({"titles": "parson of Penderyn"})


def test_venn_shorthand_is_not_read_as_one_of_our_titles():
    """'R.' and 'V.' are Venn's abbreviations. Our titles field never uses them,
    and treating a bare 'V' as vicar would fire on Roman numerals."""
    assert BR.person_parish_offices({"titles": "V. of Somewhere"}) == []


# --- the extra rule: no parish, no row ---------------------------------------

def _person(**kw):
    p = {"id": 1, "display_name": "John Burwell", "forename": "John",
         "surname": "Burwell", "titles": "parson of Penderyn",
         "date_min": "1294-01-01", "date_max": "1437-01-01"}
    p.update(kw)
    return p


def test_a_matching_parish_and_office_and_date_is_confirmed():
    hw = BR.parse_venn("BURWELL, JOHN. V. of Penderyn, 1391.", "ia1")
    rows = BR.match_person_venn(_person(), hw)
    assert len(rows) == 1 and rows[0]["confidence"] == "confirmed"


def test_the_same_name_at_a_different_parish_is_not_a_match():
    """One church has one incumbent; the parish is the whole signal here."""
    hw = BR.parse_venn("BURWELL, JOHN. V. of Greenwich, Kent, 1391.", "ia1")
    assert BR.match_person_venn(_person(), hw) == []


def test_a_different_name_at_the_right_parish_is_not_a_match():
    hw = BR.parse_venn("BURWELL, JOHN. V. of Penderyn, 1391.", "ia1")
    assert BR.match_person_venn(_person(surname="Ixworth",
                                        display_name="John Ixworth"), hw) == []


def test_a_wide_attestation_window_is_flagged_not_trusted():
    """This person is 'attested' across 143 years, so the date agreed for free
    and the row must say so."""
    hw = BR.parse_venn("BURWELL, JOHN. V. of Penderyn, 1391.", "ia1")
    rows = BR.match_person_venn(_person(), hw)
    assert rows[0]["match_evidence"]["wide_window_weak_date"] is True


# --- the proposals file -------------------------------------------------------

def _result(pid, year, tier="confirmed", name="John Sutton"):
    return {
        "our_person": {"id": pid, "name": "John de Sutton", "floruit": "1259-1485",
                       "titles": "canon of Lincoln", "n_entries": 4},
        "register": {"key": "venn_alumni_cantabrigienses",
                     "source_url": "https://archive.org/details/ia1"},
        "register_headword": {"year": year, "name": name,
                              "offices": ["canon of linkln"], "line": "SUTTON, JOHN."},
        "match_evidence": {"office_matched": "canon of linkln", "year_in_window": True,
                           "wide_window_weak_date": True},
        "confidence": tier,
    }


def test_one_register_match_corroborates_the_person():
    rows = BR._proposal_rows([_result(1, 1447)])
    assert rows[0]["verdict"] == "corroborate"
    assert rows[0]["status"] == "proposed"
    assert rows[0]["decided_by"] == BR.PROPOSER


def test_two_matches_a_lifetime_apart_are_evidence_for_a_split():
    """The second end this whole pass is for: one record, two men."""
    rows = BR._proposal_rows([_result(1, 1310), _result(1, 1447)])
    assert {r["verdict"] for r in rows} == {"split-evidence"}
    assert "more than one man" in rows[0]["note"]


def test_a_row_we_do_not_believe_cannot_argue_for_a_split():
    """A Le Neve headword of 676 against a person attested from 1275 is a bad
    row, not a 599-year career. Only rows whose date lands in the window may
    testify that the envelope holds two men."""
    bad = _result(1, 676)
    bad["match_evidence"]["year_in_window"] = False
    rows = BR._proposal_rows([bad, _result(1, 1447)])
    assert {r["verdict"] for r in rows} == {"corroborate"}


def test_a_register_year_outside_the_window_says_so_on_the_row():
    r = _result(1, 1518)
    r["match_evidence"]["year_in_window"] = False
    rows = BR._proposal_rows([r])
    assert rows[0]["date_in_window"] == "no"
    assert "different man" in rows[0]["note"]


def test_proposals_are_written_as_proposals(tmp_path):
    out = tmp_path / "p.csv"
    kept, added = BR.write_proposals(BR._proposal_rows([_result(1, 1447)]), str(out))
    assert (kept, added) == (0, 1)
    got = list(csv.DictReader(out.open(encoding="utf-8")))
    assert got[0]["status"] == "proposed" and got[0]["decided_by"] == BR.PROPOSER


def test_a_decision_a_human_made_survives_a_rerun(tmp_path):
    """Machine proposes, human disposes: a rerun may not re-propose a row a
    curator has already answered, nor overwrite what they wrote."""
    out = tmp_path / "p.csv"
    BR.write_proposals(BR._proposal_rows([_result(1, 1447)]), str(out))
    rows = list(csv.DictReader(out.open(encoding="utf-8")))
    rows[0]["status"] = "rejected"
    rows[0]["note"] = "a different John Sutton"
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=BR.PROPOSAL_FIELDS)
        w.writeheader()
        w.writerows(rows)

    kept, added = BR.write_proposals(BR._proposal_rows([_result(1, 1447)]), str(out))
    assert (kept, added) == (1, 0)
    got = list(csv.DictReader(out.open(encoding="utf-8")))
    assert len(got) == 1
    assert got[0]["status"] == "rejected" and got[0]["note"] == "a different John Sutton"


# --- the survey is data, and it has to stay honest ---------------------------

def test_a_register_we_cannot_legally_ingest_is_not_marked_open():
    """The licence rule, as a test. Every edition of the Handbook of British
    Chronology is in copyright and every Archive copy is borrow-only."""
    reg = BR.REGISTERS["handbook_british_chronology"]
    assert reg["open_full_text"] is False
    assert reg["parser"] is None
    assert "IN COPYRIGHT" in reg["copyright"]


def test_a_stale_discovery_cache_cannot_hide_a_seeded_volume(tmp_path):
    """Volume VIII of the Complete Peerage is filed under a Google identifier no
    `completepeerage*` query returns, so it lives in the seed. A cache written
    before it was seeded must not keep excluding it."""
    (tmp_path / "complete_peerage_ids.json").write_text(
        '["completepeerage01cokahrish"]', encoding="utf-8")
    got = BR.discover_complete_peerage_ids(str(tmp_path))
    assert set(BR.PEERAGE_IA_SEED) <= set(got)
    assert "bub_gb_LycwAAAAYAAJ" in got


def test_venn_is_registered_as_public_domain_with_its_evidence():
    reg = BR.REGISTERS["venn_alumni_cantabrigienses"]
    assert reg["open_full_text"] is True
    assert "public domain" in reg["copyright"]
    assert len(reg["ia_ids"]) == 4          # Part I only; Part II is out of period
    assert reg["probed"]                    # a claim of availability needs a check
