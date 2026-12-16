"""Every page that says "Cite this" hands the citation to a reference manager.

Until 3 November 2026 a reader could copy a sentence, and only the entry page
offered BibTeX; nothing was downloadable and no page offered RIS or CSL-JSON.
The owner: "If I want to cite an entry i want an easy way to do this for
every page".

The formats are built from one record (web/citations.citation_record), so the
risk is not that they disagree but that a page type quietly stops carrying a
record and falls back to HTML. That is what this file watches.
"""
import html
import json
import re

import pytest

FORMATS = {"bib": "application/x-bibtex",
           "ris": "application/x-research-info-systems",
           "json": "application/vnd.citationstyles.csl+json"}

# One of each citable kind, read off whatever corpus is loaded so the file
# works against the fixture and the real thing alike. /cite is the corpus.
PAGES = ["/cite",
         "/entry/close-edw3-vol10-1",
         "/person/joan-sackville",
         "/place/westminster",
         "/king/edw1",
         "/volume/close/edw3_vol10"]


def _citable(client):
    """The pages above this corpus serves AND offers a citation on."""
    live = [p for p in PAGES
            if client.get(p).status_code == 200
            and 'id="citation-text"' in client.get(p).text]
    assert len(live) >= 4, (
        f"only {len(live)} of {len(PAGES)} pages carry a citation block: "
        f"{live}. A page type has stopped citing, or the slugs are stale.")
    return live


@pytest.mark.parametrize("fmt,media", FORMATS.items())
def test_every_citable_page_offers_the_format(client, fmt, media):
    pages = _citable(client)
    for path in pages:
        r = client.get(f"{path}?cite={fmt}")
        assert r.status_code == 200, f"{path} ?cite={fmt} -> {r.status_code}"
        assert r.headers["content-type"].startswith(media), (
            f"{path} ?cite={fmt} served {r.headers['content-type']}, so the "
            f"page fell back to HTML: its citation carries no record")
        assert "attachment" in r.headers.get("content-disposition", "")
    print(f"{fmt}: {len(pages)} of {len(PAGES)} pages")


def test_the_page_offers_the_links_it_answers(client):
    """The three a reader can click are the three that work."""
    body = client.get("/person/joan-sackville").text
    for fmt in FORMATS:
        assert f'href="?cite={fmt}"' in body, f"no download link for {fmt}"


def test_every_format_names_the_author(client):
    """The point of the exercise: a citation that credits a person.
    The BibTeX had no author field at all before 1 November 2026."""
    base = "/person/joan-sackville"
    assert "author" in client.get(f"{base}?cite=bib").text.lower()
    assert "\nAU  - " in client.get(f"{base}?cite=ris").text
    csl = json.loads(client.get(f"{base}?cite=json").text)
    assert csl["author"][0]["family"], "CSL-JSON has no author"


def test_an_unknown_format_serves_the_page(client):
    """?cite=nonsense is a reader mistyping, not an error."""
    r = client.get("/person/joan-sackville?cite=xml")
    assert r.status_code == 200
    assert "html" in r.headers["content-type"]


def test_an_export_is_not_offered_to_crawlers(client):
    """Three more URLs per page, of no use to an index."""
    r = client.get("/person/joan-sackville?cite=bib")
    assert r.headers.get("x-robots-tag") == "noindex"


# ---------- the classic styles ---------------------------------------------

STYLE_NAMES = ["Chicago", "MLA", "APA", "Harvard"]


def test_every_citable_page_offers_every_style(client):
    for path in _citable(client):
        body = client.get(path).text
        for name in STYLE_NAMES:
            assert f'class="cite-tab" for="cite-pick-{name.lower()}">{name}</label>' \
                in body, f"{path} offers no {name}"


def test_the_corpus_does_not_cite_itself_twice(client):
    """/cite cites the whole work, so there is no container to name. Every
    style read "Reading the Rolls," Reading the Rolls until _is_whole_work."""
    from web.citations import STYLES, citation_record
    rec = citation_record("Reading the Rolls", "", "https://example.test")
    for name, fn in STYLES.items():
        out = fn(rec)
        assert out.count("Reading the Rolls") == 1, f"{name} repeats the title: {out}"


def test_a_page_still_names_its_container(client):
    """The other half: a page IS inside the edition, and must say so."""
    from web.citations import STYLES, citation_record
    rec = citation_record("Joan Sackville", "/person/joan-sackville",
                          "https://example.test")
    for name, fn in STYLES.items():
        out = fn(rec)
        assert "Joan Sackville" in out and "Reading the Rolls" in out, name


def test_every_style_names_the_author(client):
    from web.citations import STYLES, citation_record
    rec = citation_record("A page", "/x", "https://example.test")
    for name, fn in STYLES.items():
        assert "Factor" in fn(rec), f"{name} does not credit the author"


# ---------- the panel ------------------------------------------------------

ENTRY = "/entry/close-edw3-vol10-1"


def _pane(body: str, key: str) -> str:
    """The panel's text as a reader copies it: the tint's tags are not text."""
    m = re.search(rf'(?s)<pre class="cite-code" id="cite-{key}"[^>]*>(.*?)</pre>', body)
    assert m, f"no {key} panel"
    return html.unescape(re.sub(r"<[^>]+>", "", m.group(1)))


def test_an_entry_is_cited_by_its_date_not_its_filename(client):
    """Every style and every download titled an entry "Papal Registers:
    papal-ia_calendarofentrie02lond-02797", the scan filename, until
    9 November 2026. The full sentence already said "28 April 1334"."""
    slug = ENTRY.rsplit("/", 1)[-1]
    pages = [client.get(ENTRY).text] + [
        client.get(f"{ENTRY}?cite={fmt}").text for fmt in FORMATS]
    for text in pages:
        assert f": {slug}" not in text, "an entry is titled by its filename"
    bib = client.get(f"{ENTRY}?cite=bib").text
    assert "booktitle" in bib, "the BibTeX no longer names the printed volume"


@pytest.mark.parametrize("fmt", FORMATS)
def test_what_a_reader_copies_is_what_they_download(client, fmt):
    """The entry page's BibTeX came from a second builder that disagreed
    with its own ?cite=bib download. One table now feeds both."""
    for path in _citable(client):
        shown = _pane(client.get(path).text, fmt)
        assert shown == client.get(f"{path}?cite={fmt}").text, (
            f"{path}: the {fmt} panel differs from the {fmt} download")


def test_the_tabs_work_without_a_script(client):
    """R-46 and R-44: every format is in the page as text, one tab is
    chosen, and Copy is hidden until site.js can make it work."""
    for path in _citable(client):
        body = client.get(path).text
        panel = re.search(r'(?s)<div class="cite-panel">(.*?)</div>', body).group(1)
        radios = re.findall(r'<input type="radio" class="cite-pick', panel)
        labels = re.findall(r'<label class="cite-tab"', panel)
        texts = re.findall(r'<(?:p class="citation-text"|pre class="cite-code")', panel)
        assert len(radios) == len(labels) == len(texts) == 8, (
            f"{path}: {len(radios)} radios, {len(labels)} tabs, {len(texts)} texts")
        assert panel.count(" checked>") == 1, f"{path}: no tab is chosen"
        assert re.search(r'<button type="button" class="[^"]*\bcopy-btn\b[^"]*" hidden>',
                         panel), f"{path}: Copy shows with scripting off, where it cannot work"
        downloads = re.findall(r'<a class="cite-act" href="\?cite=(\w+)"', panel)
        assert downloads == list(FORMATS), f"{path}: downloads {downloads}"
