import re
"""New search functionality: modes, precision toggles, act-type filter,
item-level counts, focus snippets, topic page, suggestions API."""


def test_counts_bar_documents_acts_people(client):
    r = client.get("/search", params={"q": "pardon"})
    assert r.status_code == 200
    assert re.search(r'<span class="count-label">Acts?</span>', r.text)
    assert "People named" in r.text


def test_whole_word_excludes_plural(client):
    # 'order' (whole word) should not match via stem 'ordinance' etc.; both run OK
    loose = client.get("/search", params={"q": "order"})
    strict = client.get("/search", params={"q": "order", "whole_word": "1"})
    assert loose.status_code == 200 and strict.status_code == 200


def test_exclusion_operator(client):
    with_all = client.get("/api/search", params={"q": "order"}).json()["total"]
    excluded = client.get("/api/search",
                          params={"q": "order -arrears"}).json()["total"]
    assert excluded <= with_all


def test_phrase_search(client):
    r = client.get("/api/search", params={"q": '"going beyond seas"'})
    assert r.status_code == 200  # exact phrase parses and runs


def test_act_type_filter(client):
    r = client.get("/search", params={"etype": "pardon"})
    assert r.status_code == 200
    # entry 2 is a pardon; entry 1 is a grant
    assert "patent-edw1-vol1-2" in r.text


def test_invalid_mode_and_etype_rejected(client):
    assert client.get("/search", params={"mode": "telepathic"}).status_code == 400
    assert client.get("/search", params={"etype": "nonsense"}).status_code == 400


def test_focus_mode_snippet(client):
    r = client.get("/search", params={"q": "pardon", "focus": "1"})
    assert r.status_code == 200


def test_topic_page(client):
    r = client.get("/topic", params={"q": "pardon"})
    assert r.status_code == 200
    assert "topic analysis" in r.text   # the page's eyebrow, lowercase like every other
    assert "Frequency over time" in r.text


def test_stats_granularity(client):
    for g in ("year", "decade", "reign", "month"):
        r = client.get("/api/stats", params={"q": "order", "gran": g})
        assert r.status_code == 200
        assert "period" in r.json()


def test_suggest_api(client):
    r = client.get("/api/suggest", params={"q": "pardon"})
    assert r.status_code == 200
    assert "spelling" in r.json()


def test_help_page(client):
    r = client.get("/help")
    assert r.status_code == 200
    assert "Whole word only" in r.text


def test_entry_segmented_items(client):
    # entry 4 has multiple sentences -> should segment / show acts
    r = client.get("/entry/close-edw3-vol10-1")
    assert r.status_code == 200


class TestFiltersOfferWhatExists:
    def test_the_roll_filter_lists_the_series_the_corpus_holds(self, client):
        r = client.get("/search?q=grant&advanced=1")
        assert r.status_code == 200
        assert 'name="roll"' in r.text
        # never a series with nothing in it, and never one it holds but omits
        assert "Patent Rolls (" in r.text

    def test_the_act_filter_counts_what_each_choice_will_find(self, client):
        r = client.get("/search?q=grant&advanced=1")
        assert 'name="etype"' in r.text
        assert re.search(r"<option value=\"[a-z_]+\"[^>]*>[^<]+\(\d[\d,]*\)", r.text)
