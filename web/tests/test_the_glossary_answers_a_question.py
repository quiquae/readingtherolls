"""Every act the corpus records has a sentence, and the sentence comes first.

Search Console, three months to 13 September 2026: 117 distinct queries, and
every single one a known-item lookup - a person hunted by name ("walter
hackelutel", "john gote") or an exact phrase out of an entry. Not one
informational query. The corpus classifies an act 584,660 times and there was
no page on this site that said what the act was, so there was nothing for
anybody asking to find.

The glossary is the answer, and it has two failure modes worth holding shut.

FIRST, IT CAN GO OUT OF STEP WITH THE CORPUS. `etl.itemtypes.TYPE_LABELS` is
the one act vocabulary here: the extractor writes those codes into
`entries.primary_type` and the etype= filter reads them back. A glossary
keyed on anything else would be a second list, and a second list drifts - add
an act type to the ETL and the glossary silently has a page-shaped hole where
its definition should be. So the two key sets must be IDENTICAL, in both
directions: a type with no sentence is a blank on a page, and a sentence for
a type the ETL never emits is a page about an act this corpus does not
contain.

SECOND, THE DEFINITION CAN STOP BEING FIRST. Current behaviour across
ChatGPT, Perplexity and Google's AI Overviews converges on one mechanic: the
engine reads the opening sentence or two of a section to decide whether it
answers the query, and moves on if it turns out to be context-setting. A
glossary page that opens "In the medieval period, the chancery..." is a
glossary page that does not get quoted. So the `short` text must lead with
the term and say what it is, and the meta description must be that sentence
rather than the site's boilerplate.
"""
from __future__ import annotations

import json
import re

import pytest

from etl.itemtypes import TYPE_LABELS
from web import glossary


class TestTheGlossaryTracksTheCorpusVocabulary:

    def test_every_act_the_etl_emits_has_a_definition(self):
        missing = glossary.missing_definitions()
        assert not missing, (
            f"act types with no glossary sentence: {sorted(missing)}. These "
            f"are codes the extractor writes into entries.primary_type, so "
            f"each one is a page with a blank where the definition goes.")

    def test_no_definition_describes_an_act_the_corpus_lacks(self):
        extra = glossary.undefined_codes()
        assert not extra, (
            f"defined but never emitted by the ETL: {sorted(extra)}. That is "
            f"a page about an act this corpus does not contain.")

    def test_the_two_vocabularies_are_the_same_set(self):
        assert set(glossary.TERMS) == set(TYPE_LABELS)

    def test_every_term_is_labelled_from_the_one_place(self):
        """The label a reader sees comes from TYPE_LABELS, not from a copy
        beside the definition, so the glossary and the entry pages cannot
        call the same act two different things."""
        for t in glossary.all_terms():
            assert t["label"] == TYPE_LABELS[t["code"]]


class TestTheDefinitionComesFirst:

    @pytest.mark.parametrize("t", glossary.all_terms(),
                             ids=lambda t: t["code"])
    def test_the_sentence_opens_by_defining_the_term(self, t):
        """It must not open with scene-setting. The cheap, checkable version
        of that rule: the first few words name the thing being defined."""
        opening = " ".join(t["short"].split()[:6]).lower()
        head = t["label"].split()[0].lower().rstrip(":,")
        assert head in opening or t["code"].split("_")[0] in opening, (
            f"{t['code']}: the definition opens {opening!r}, which does not "
            f"name {t['label']!r}. An answer engine reads the first sentence "
            f"and moves on if it is not an answer.")

    @pytest.mark.parametrize("t", glossary.all_terms(),
                             ids=lambda t: t["code"])
    def test_the_sentence_is_one_sentence_and_is_finished(self, t):
        s = t["short"].strip()
        assert s.endswith("."), f"{t['code']}: definition is unterminated"
        assert 30 < len(s) < 400, f"{t['code']}: {len(s)} chars"

    def test_the_papal_acts_are_marked_as_papal(self):
        """A papal letter is not a royal act, and the site must never
        present it as one - etl.itemtypes.NON_CROWN_SERIES draws the same
        line for the same reason. These five are the pope's."""
        papal = {t["code"] for t in glossary.all_terms()
                 if t["authority"] == glossary.PAPAL}
        assert {"provision", "dispensation", "indult", "faculty",
                "absolution"} <= papal

    def test_cross_references_resolve(self):
        """`see` is a link, so a bad code is a 404 on a written page."""
        for t in glossary.all_terms():
            for other in t["see"]:
                assert other in glossary.TERMS, \
                    f"{t['code']} points at unknown term {other!r}"

    def test_nothing_points_at_itself(self):
        for t in glossary.all_terms():
            assert t["code"] not in t["see"], t["code"]


class TestTheGlossaryIsServedAndFindable:

    def test_the_index_lists_every_term(self, client):
        r = client.get("/glossary")
        assert r.status_code == 200
        linked = set(re.findall(r'href="/glossary/([a-z_]+)"', r.text))
        assert linked == set(glossary.TERMS), (
            f"index links {len(linked)} of {len(glossary.TERMS)} terms")

    def test_a_term_page_answers_in_its_description(self, client):
        """The meta description is what a searcher reads in the result list,
        and for this page it must be the definition rather than the site's
        default blurb."""
        r = client.get("/glossary/recognisance")
        assert r.status_code == 200
        desc = re.findall(r'name="description" content="(.*?)"', r.text)[0]
        assert desc.lower().startswith("a recognisance is"), desc[:80]

    def test_an_unknown_act_is_a_404(self, client):
        assert client.get("/glossary/nosuchact").status_code == 404

    def test_a_term_page_declares_a_defined_term(self, client):
        """DefinedTerm is the honest type for this and one Google renders."""
        types = []
        for blk in re.findall(
                r"(?s)application/ld\+json[^>]*>(.*?)</script>",
                client.get("/glossary/pardon").text):
            obj = json.loads(blk)
            for o in (obj if isinstance(obj, list) else [obj]):
                types.append(o.get("@type"))
        assert "DefinedTerm" in types, types

    def test_the_index_declares_the_set(self, client):
        found = False
        for blk in re.findall(
                r"(?s)application/ld\+json[^>]*>(.*?)</script>",
                client.get("/glossary").text):
            obj = json.loads(blk)
            for o in (obj if isinstance(obj, list) else [obj]):
                if o.get("@type") == "DefinedTermSet":
                    found = True
                    assert len(o.get("hasDefinedTerm") or []) == \
                        len(glossary.TERMS)
        assert found, "the glossary index declares no DefinedTermSet"

    def test_the_sitemap_offers_every_term(self, client):
        sm = client.get("/sitemap-core.xml").text
        listed = set(re.findall(r"/glossary/([a-z_]+)</loc>", sm))
        assert listed == set(glossary.TERMS)

    def test_something_links_to_the_glossary(self, client):
        """A page in the sitemap and linked from nowhere is the fault this
        whole branch is about (see
        test_a_sitemap_url_has_a_link_pointing_at_it)."""
        assert 'href="/glossary"' in client.get("/browse").text

    def test_a_term_page_is_cacheable_like_any_reading_page(self, client):
        from web import caching
        assert caching.cacheable("/glossary", []), \
            "the glossary index is not opted in to the edge cache"
        assert caching.cacheable("/glossary/pardon", []), \
            "a glossary term page is not opted in to the edge cache"
