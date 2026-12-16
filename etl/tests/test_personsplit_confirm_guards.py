"""Only a human confirms a split, and only a real name is a second man.

`apply_confirmed_splits` is the one pass that mutates the person graph, so
its two gates are the whole safety of the split contract. Both were written
to a narrower rule than their comments claimed, and both were latent only
because nothing in the file is `confirmed` yet:

* the machine gate tested one literal, `"etl.personsplit"`, while the file
  is written by `etl.personsplit.deaths`, `etl.personsplit.spouses`,
  `etl.kinship`, `etl.kinship.buckets` and `claude-fable-5` -- 3,847 of
  3,985 rows could have confirmed themselves.
* the member gate tested for a space, which excludes `many-spouses` and
  `dead-by-1327` but admits `the elder` and `the younger`, 46 rows that
  QUALIFIER_RE itself defines as qualifiers.
"""
import csv
import sqlite3

import pytest

from etl.personsplit import (MACHINE_DECIDERS, QUALIFIER_RE, SPLIT_FIELDS,
                             apply_confirmed_splits, decided_by_machine)

# Every name the proposers in etl/personsplit.py and etl/kinship.py write.
MACHINE_PROPOSERS = ["etl.personsplit", "etl.personsplit.deaths",
                     "etl.personsplit.spouses", "etl.kinship",
                     "etl.kinship.buckets", "claude-fable-5",
                     "claude-opus-5", ""]


# --------------------------------------------------------------------------
# The gates, as rules
# --------------------------------------------------------------------------
def test_no_machine_proposer_can_confirm_its_own_row():
    passed = [n for n in MACHINE_PROPOSERS if not decided_by_machine(n)]
    assert not passed, f"these would confirm their own proposal: {passed}"


def test_a_curator_still_confirms():
    for human in ("creagh", "Creagh Factor", "someone@example.org"):
        assert not decided_by_machine(human), human


def test_the_gate_is_not_fooled_by_case_or_padding():
    assert decided_by_machine("  ETL.Kinship.Buckets  ")


def test_the_prefixes_name_machines_not_people():
    """A curator whose name merely begins with those letters is not caught:
    the prefixes end in a separator, so `etlwyn` is a person."""
    assert not decided_by_machine("etlwyn")
    assert decided_by_machine("etl.anything")
    assert all(p.endswith((".", "-")) for p in MACHINE_DECIDERS)


def test_every_multi_word_qualifier_is_refused_as_a_surname():
    for qualifier in ("the elder", "the younger", "the father", "the son",
                      "The Elder"):
        assert QUALIFIER_RE.fullmatch(qualifier), qualifier


def test_a_real_surname_is_not_mistaken_for_a_qualifier():
    for surname in ("le Despenser", "de Sakeville", "of Lancaster",
                    "fitz Richard"):
        assert " " in surname and not QUALIFIER_RE.fullmatch(surname), surname


# --------------------------------------------------------------------------
# The applier itself, which is the thing that mutates the graph
# --------------------------------------------------------------------------
@pytest.fixture()
def graph():
    """One envelope record naming two men, and the entries that spell them."""
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE persons (id INTEGER PRIMARY KEY, slug TEXT,"
        " canonical_name TEXT, display_name TEXT, forename TEXT,"
        " surname TEXT, surname_key TEXT, status TEXT, notes TEXT,"
        " name_inferred INTEGER DEFAULT 0, auto_created INTEGER DEFAULT 0,"
        " entry_count INTEGER DEFAULT 0, act_count INTEGER DEFAULT 0,"
        " date_min TEXT, date_max TEXT, odnb_url TEXT, wikidata_url TEXT);"
        "CREATE TABLE person_variants (person_id INTEGER, variant_name TEXT,"
        " frequency INTEGER, source TEXT,"
        " UNIQUE(person_id, variant_name));"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, entry_text TEXT,"
        " entry_date TEXT);"
        "CREATE TABLE entry_persons (entry_id INTEGER, person_id INTEGER,"
        " confidence REAL, method TEXT);")
    c.execute("INSERT INTO persons (id, slug, canonical_name, display_name,"
              " forename, surname, entry_count) VALUES"
              " (1,'john-de-morteyn','John de Morteyn','John de Morteyn',"
              " 'John','de Morteyn',2)")
    # entry 3 SPELLS the qualifier, so a guard that lets "the elder"
    # through really does reach split_plan and really does mint a record:
    # without it the qualifier test passes on an empty plan and proves
    # nothing.
    for eid, text in ((1, "Grant to John de Morteyn of the manor."),
                      (2, "Pardon to John de Bassingbourn, knight."),
                      (3, "Licence to John the elder to grant the manor.")):
        c.execute("INSERT INTO entries VALUES (?,?,?)",
                  (eid, text, "1300-01-01"))
        c.execute("INSERT INTO entry_persons VALUES (?,1,0.9,'x')", (eid,))
    c.commit()
    return c


def _csv_with(tmp_path, member, decided_by, status="confirmed"):
    path = tmp_path / "person_splits.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=SPLIT_FIELDS)
        w.writeheader()
        w.writerow({"envelope": "John de Morteyn", "member": member,
                    "label": "", "from_year": "", "to_year": "",
                    "evidence": "test", "status": status,
                    "decided_by": decided_by, "note": ""})
    return str(path)


@pytest.mark.parametrize("proposer", MACHINE_PROPOSERS)
def test_a_confirmed_machine_row_is_skipped(graph, tmp_path, proposer):
    done = apply_confirmed_splits(
        graph, _csv_with(tmp_path, "de Bassingbourn", proposer), quiet=True)
    assert done["records"] == 0, f"{proposer!r} confirmed its own proposal"
    assert done["skipped"] >= 1


@pytest.mark.parametrize("qualifier",
                         ["the elder", "the younger", "the father", "the son"])
def test_a_confirmed_qualifier_is_never_read_as_a_surname(graph, tmp_path,
                                                          qualifier):
    done = apply_confirmed_splits(
        graph, _csv_with(tmp_path, qualifier, "creagh"), quiet=True)
    assert done["records"] == 0, f"{qualifier!r} was split on as a surname"


@pytest.mark.parametrize("minted", ["many-spouses", "many-parents",
                                    "dead-by-1327", "senior", "junior"])
def test_the_single_token_qualifiers_are_still_refused(graph, tmp_path,
                                                       minted):
    """What the passes mint themselves. The space test caught these before
    and must keep catching them now the vocabulary test sits beside it."""
    done = apply_confirmed_splits(
        graph, _csv_with(tmp_path, minted, "creagh"), quiet=True)
    assert done["records"] == 0, f"{minted!r} was split on as a surname"


def test_a_curators_real_surname_still_applies(graph, tmp_path):
    """The path this change must not break."""
    done = apply_confirmed_splits(
        graph, _csv_with(tmp_path, "de Bassingbourn", "creagh"), quiet=True)
    assert done["records"] == 1, done
    names = " ".join(r[0] for r in
                     graph.execute("SELECT canonical_name FROM persons"))
    assert "Bassingbourn" in names, names
