"""Wikidata reconciliation: name de-Latinisation, scoring, and the
'never crown one' conflation rule. All pure — no network (the driver test
monkeypatches the Wikidata calls)."""
from etl import reconcile as R


# --- de-Latinisation --------------------------------------------------------

def test_delatinize_keeps_raw_and_substitutes_in_place():
    forms = R.de_latinize("Roger de Mortuo Mari")
    assert forms[0] == "Roger de Mortuo Mari"          # raw always first
    # the particle-preserving form is what Wikidata actually resolves
    assert "Roger de Mortimer" in forms


def test_delatinize_montagu_and_valence_keep_the_particle():
    assert "William de Montagu" in R.de_latinize("William de Monte Acuto")
    assert "Aymer de Valence" in R.de_latinize("Aymer de Valencia")


def test_delatinize_scribal_y_to_i():
    # the real miss that motivated the fix: 'Clynton' must also be queried as 'Clinton'
    assert "William de Clinton" in R.de_latinize("William de Clynton")


def test_delatinize_strips_particles_generically():
    # even without a curated entry, forename + last token is offered
    forms = R.de_latinize("Henry de Percy")
    assert "Henry Percy" in forms


# --- title tokens (the medieval disambiguator) ------------------------------

def test_title_tokens_fold_scribal_variants():
    toks = R.title_tokens("earl of Surraye; earl of Surrey")
    assert "surrey" in toks and "earl" in toks
    assert "surraye" not in toks                        # folded onto 'surrey'


def test_title_tokens_drop_stopwords():
    toks = R.title_tokens("constable of Dover Castle")
    assert "of" not in toks and "castle" not in toks
    assert "constable" in toks and "dover" in toks


# --- scoring ----------------------------------------------------------------

def _person(**kw):
    base = dict(id=1, display_name="John de Warenna", forename="John",
                surname="Warenna", date_min="1241-09-25", date_max="1365-05-27",
                titles="earl of Surrey", is_religious=0)
    base.update(kw)
    return base


def test_nonhuman_is_disqualified():
    sc, _ = R.score_candidate(_person(), "Surrey", "county in England", False, None, None)
    assert sc < 0


def test_title_and_floruit_make_a_strong_hit():
    sc, reasons = R.score_candidate(
        _person(), "John de Warenne, 7th Earl of Surrey",
        "English nobleman", True, 1286, 1347)
    assert sc >= 9
    assert any(r.startswith("title:") for r in reasons)
    assert any(r.startswith("floruit∩") for r in reasons)
    assert R.tier_for(sc, True) == "high"


def test_floruit_conflict_penalised():
    # a same-named person who lived entirely outside the attestation window
    sc, reasons = R.score_candidate(
        _person(date_min="1241-01-01", date_max="1260-01-01"),
        "John Warenne", "18th-century merchant", True, 1720, 1790)
    assert any("floruit✗" in r for r in reasons)


def test_human_only_is_weak_not_confirmed():
    sc, _ = R.score_candidate(_person(titles="", date_min=None, date_max=None),
                              "John Smith", "a person", True, None, None)
    assert R.tier_for(sc, False) in ("weak", "fair")
    assert R.RELATION.get(R.tier_for(sc, False)) != "sameAs"


def test_ranges_overlap():
    assert R.ranges_overlap(1240, 1370, 1286, 1347)     # candidate inside envelope
    assert R.ranges_overlap(1240, 1300, 1290, 1350)     # partial overlap
    assert not R.ranges_overlap(1240, 1260, 1720, 1790)


def test_ranges_overlap_open_ended_lifespan():
    # birth-only: born 1287, attested as an adult 1300-1360 -> MUST overlap
    # (the bug this fixes: collapsing to a point rejected the common case)
    assert R.ranges_overlap(1300, 1360, 1287, None)
    # death-only: died 1347, attested 1300-1340 -> overlaps
    assert R.ranges_overlap(1300, 1340, None, 1347)
    # but a birth-only that is genuinely too late still does not overlap
    assert not R.ranges_overlap(1240, 1280, 1450, None)


def test_birth_only_match_corroborates_not_penalised():
    # the real-data case: true match is birth-only in Wikidata
    sc, reasons = R.score_candidate(
        _person(date_min="1300-01-01", date_max="1360-01-01"),
        "John de Warenne, Earl of Surrey", "English nobleman", True, 1287, None)
    assert any(r.startswith("floruit∩") for r in reasons)
    assert not any("floruit✗" in r for r in reasons)


def test_title_match_is_word_boundary():
    # 'kent' as a title token must NOT fire inside 'Kentish'
    p = _person(titles="earl of Kent", date_min=None, date_max=None)
    sc, reasons = R.score_candidate(p, "John", "brought up in Kentish Town", True, None, None)
    assert not any(r.startswith("title:") for r in reasons)
    # but a real 'Kent' mention does fire
    sc2, reasons2 = R.score_candidate(p, "John, Earl of Kent", "English noble", True, None, None)
    assert any(r.startswith("title:") for r in reasons2)


def test_alt_qids_parsing_is_injection_proof():
    # the exact serialized shape reconcile_person emits (';' inside the parens)
    field = "Q679266(Roger Mortimer, 2nd Earl of March;1328-1360); Q31299(Someone;1300-1350)"
    assert R._alt_qids(field) == ["Q679266", "Q31299"]
    # a label containing '; Q999' must NOT inject a spurious QID
    assert R._alt_qids("Q12(a label; Q999 is unrelated;1300-1350)") == ["Q12"]
    assert R._alt_qids("") == []


# --- driver: 'never crown one' on a conflation ------------------------------

def test_conflation_lists_alternates_and_downgrades(monkeypatch):
    # Two equally strong Despensers (father d.1326, son d.1326; and a later one)
    # both fall inside a 1233–1374 envelope -> must NOT crown one.
    person = _person(id=7, display_name="Hugh le Despenser", forename="Hugh",
                     surname="Despenser", date_min="1233-01-27",
                     date_max="1374-11-06", titles="earl of Winchester")

    def fake_search(name, cache, lang="en"):
        return [{"id": "Q334509", "label": "Hugh Despenser the Elder"},
                {"id": "Q1636216", "label": "Hugh Despenser the Younger"}]

    def fake_entities(ids, cache):
        return {
            "Q334509": {"claims": {"P31": [_snak_id("Q5")]},
                        "labels": {"en": {"value": "Hugh Despenser the Elder, Earl of Winchester"}},
                        "descriptions": {"en": {"value": "English nobleman"}}},
            "Q1636216": {"claims": {"P31": [_snak_id("Q5")]},
                         "labels": {"en": {"value": "Hugh Despenser the Younger"}},
                         "descriptions": {"en": {"value": "English nobleman, earl of Winchester"}}},
        }

    monkeypatch.setattr(R, "search", fake_search)
    monkeypatch.setattr(R, "get_entities", fake_entities)
    monkeypatch.setattr(R, "claim_year", lambda e, pid: None)  # no years -> both stay strong on title

    row = R.reconcile_person(person, cache_dir=None)
    assert row["qid"] in ("Q334509", "Q1636216")
    assert row["alt_qids"]                       # the other one is kept, co-equal
    assert row["relation"] == "probableSameAs"   # never 'sameAs' when >1 strong
    assert "conflates namesakes" in row["basis"]


def _snak_id(qid):
    return {"mainsnak": {"datavalue": {"value": {"id": qid}}}}
