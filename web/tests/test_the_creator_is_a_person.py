"""The dataset names Creagh Factor, with the ORCID Google reads.

WHAT WAS WRONG. Both Dataset blocks declared
`"creator": {"@type": "Organization", "name": "Reading the Rolls"}`: the
project crediting itself. Google attributes a person only to a Person, and
it reads `identifier` for the ORCID, so no person was credited anywhere on
the site and Search declined to attribute one.

None of the 24 existing SEO tests could see it: they assert the blocks are
valid, not who they credit.

WHAT THIS PINS: the creator is a Person, it is the author named once in
config, and it carries the ORCID. The Organization moves to `publisher`,
which is what it honestly is.
"""
from __future__ import annotations

from web.config import SITE_AUTHOR, SITE_AUTHOR_ORCID
from web.seo import corpus_dataset_jsonld, volume_dataset_jsonld

BASE = "https://readingtherolls.com"
ORCID = f"https://orcid.org/{SITE_AUTHOR_ORCID}"


def _blocks():
    """ALL THREE Dataset blocks. There were three and two were fixed: the
    home page builds its own inside website_jsonld, and it is the first one
    Google reads."""
    from web.seo import website_jsonld
    home = [d for d in website_jsonld(BASE, "Reading the Rolls", "d",
                                      {"entry_count": 584660})
            if d.get("@type") == "Dataset"]
    assert len(home) == 1, "the home page should build exactly one Dataset"
    return home + [
        corpus_dataset_jsonld(BASE, {"entry_count": 584660}, 183, 285423, 2902),
        # n_entries matters: the builder returns None for an empty dataset,
        # "better silent than advertising an empty one".
        volume_dataset_jsonld(BASE, {"id": 1, "title": "Patent Rolls, vol. 1",
                                     "volume_code": "cpr-1",
                                     "roll_name": "Patent Rolls",
                                     "date_range_start": "1216",
                                     "date_range_end": "1225"},
                              n_entries=4321),
    ]


def test_every_dataset_credits_a_person_not_the_project():
    for d in _blocks():
        c = d["creator"]
        assert c["@type"] == "Person", f"{d['@type']} credits a {c['@type']}"
        assert c["name"] == SITE_AUTHOR


def test_the_creator_carries_the_orcid_google_reads():
    for d in _blocks():
        c = d["creator"]
        assert c["identifier"] == ORCID, "identifier is the field Google reads"
        assert ORCID in c.get("sameAs", [])


def test_the_project_is_the_publisher():
    for d in _blocks():
        p = d["publisher"]
        assert p["@type"] == "Organization"
        assert p["name"] == "Reading the Rolls"


def test_the_author_is_named_once_and_not_hardcoded_here():
    """config names the author; seo must not spell it a second time."""
    import pathlib
    src = (pathlib.Path(__file__).resolve().parents[1] / "seo.py").read_text()
    assert "Creagh" not in src, "the name belongs in config, not in seo.py"
    assert SITE_AUTHOR_ORCID not in src, "the ORCID belongs in config too"
