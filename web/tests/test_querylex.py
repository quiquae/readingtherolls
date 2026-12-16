"""Query-language parsing: phrases, exclusions, wildcards, explanation."""
from web import querylex


def test_plain_terms():
    pq = querylex.parse("pardon westminster")
    assert [t.text for t in pq.terms] == ["pardon", "westminster"]
    assert not pq.excludes and not pq.phrases


def test_phrase_extraction():
    pq = querylex.parse('"safe conduct" beyond')
    assert pq.phrases == ["safe conduct"]
    assert [t.text for t in pq.terms] == ["beyond"]


def test_exclusion_dash_and_not():
    a = querylex.parse("pardon -marks")
    b = querylex.parse("pardon NOT marks")
    assert a.excludes == ["marks"] and b.excludes == ["marks"]


def test_wildcard():
    pq = querylex.parse("pilgrim*")
    assert pq.terms[0].wildcard is True
    assert pq.terms[0].text == "pilgrim"


def test_fts_match_quotes_user_text():
    pq = querylex.parse('a AND b')  # AND must not become an operator
    match = querylex.fts_match(pq)
    assert '"and"' in match.lower()  # treated as a literal term, quoted


def test_explain_mentions_whole_word_and_exclusion():
    pq = querylex.parse("mark -marks")
    bits = querylex.explain(pq, mode="auto", whole_word=True)
    joined = " ".join(bits)
    assert "whole word" in joined and "not" in joined
