"""A list's page links carry its order only when it is not the default.

SEO audit, 10 December 2026: every page link on subject, place, county and
person lists carried `sort=year`. `sort` is a view parameter, so
/tag/pardon?sort=year&page=3 said noindex while its canonical was
/tag/pardon?page=3. Every route's default order is "year".
"""
from __future__ import annotations

import re

import web.spine

PAGE_LINKS = re.compile(r'href="(\?[^"]*page=\d+)"')


def _links(html: str) -> list[str]:
    return [h.replace("&amp;", "&") for h in PAGE_LINKS.findall(html)]


def test_the_subject_pager(subjects_client, monkeypatch):
    real = web.spine.entries_by_tag

    def three_pages(*a, **k):
        out = real(*a, **k)
        return {**out, "pages": 3, "page": 1}
    monkeypatch.setattr(web.spine, "entries_by_tag", three_pages)
    plain = _links(subjects_client.get("/tag/alpha").text)
    assert "?page=2" in plain, plain
    assert not any("sort=" in h for h in plain), plain
    longest = _links(subjects_client.get("/tag/alpha?sort=length").text)
    assert "?sort=length&page=2" in longest, longest


def _render(client, call: str, **ctx) -> str:
    env = client.app.state.templates.env
    return env.from_string("{% import '_macros.html' as m %}" + call).render(**ctx)


def _entries():
    return {"total": 150, "page": 1, "pages": 3, "offset": 0, "entries": []}


def test_the_place_and_county_pager(client):
    html = _render(client, "{{ m.ms_entry_list(entries, '/place/x', '', sort, 'entries') }}",
                   entries=_entries(), sort="year")
    assert "?page=2" in _links(html) and "sort=year&" not in html.replace("&amp;", "&")
    html = _render(client, "{{ m.ms_entry_list(entries, '/place/x', '', sort, 'entries') }}",
                   entries=_entries(), sort="length")
    assert "?sort=length&page=2" in _links(html)


def test_the_person_pager(client):
    call = "{{ m.entry_rows(entries, '/person/x', keep='', state=state) }}"
    html = _render(client, call, entries=_entries(), state=("year", "asc"))
    assert "?page=2" in _links(html) and "sort=year&" not in html.replace("&amp;", "&")
    html = _render(client, call, entries=_entries(), state=("year", "desc"))
    assert "?sort=year-desc&page=2" in _links(html)
