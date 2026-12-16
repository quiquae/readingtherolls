"""A priced sum on no leaf is found in the Archive's djvu text and read from the region about it, asked once.

5,652 priced sums are entries read from the Archive's djvu text and filed on no leaf, in books no Tesseract page of
which is cached here (Liberate II to IV, Close 1307-13, Fine 1347-56, Charter I to V). Their djvu XML holds each
word's box on its leaf, and the leaf is the image service's (`_0002.djvu` is 2237 by 3581 pixels, as `$2` is). These
hold the route: the word is found from where its act opens, the region is named by what is asked, the route reads
only what `fetch` cached, and `fetch` asks once and records the request."""
import csv
import sqlite3
import types

from PIL import Image

from scripts import price_glyphs as pg

OPENING = "Grant to Walter de Wymundham, king's clerk, of the custody of the manor of Esthamme for eighty years"


def djvu(tmp_path, ident, leaves, stem=None):
    """An Archive `_djvu.xml`: {leaf: [line of words]}, each word 30 by 40 pixels, a line 60 below the last; its
    pages named after `stem`, the scans' own name, where that is not the identifier."""
    out = []
    for leaf, lines in leaves.items():
        body = []
        for li, line in enumerate(lines):
            top = 100 + 60 * li
            ws = "".join(f'<WORD coords="{100 + 50 * k},{top + 40},{130 + 50 * k},{top}">{w}</WORD>'
                         for k, w in enumerate(line.split()))
            body.append(f"<LINE>{ws}</LINE>")
        out.append(f'<OBJECT data="x" type="image/x.djvu" usemap="{stem or ident}_{leaf:04d}.djvu" width="2000" '
                   f'height="3000">{"".join(body)}</OBJECT>')
    (tmp_path / f"{ident}_djvu.xml").write_text("<DjVuXML>" + "".join(out) + "</DjVuXML>", encoding="utf-8")


def fresh():
    pg._DJVU.clear()
    pg._listing.cache_clear()
    pg.cached_leaves.cache_clear()


def test_a_word_is_found_from_where_its_act_opens(tmp_path):
    fresh()
    djvu(tmp_path, "lib", {5: [OPENING, "for 80 marks paid"], 9: ["the like grant for 80 marks paid"]})
    pages, index = pg.djvu_text(str(tmp_path), "lib")
    words = (OPENING + " for 80 marks paid").split()
    leaf, box = pg.djvu_find(pages, index, words, words.index("80"))
    assert (leaf, box) == (5, (150, 160, 30, 40))              # the act's own leaf, not the decoy's on leaf 9
    other = "A grant of the like for 80 marks paid".split()      # an opening the text does not hold
    assert pg.djvu_find(pages, index, other, other.index("80")) is None   # two alike in the volume: refused


def test_the_acts_own_leaf_is_asked_before_the_volume(tmp_path):
    fresh()
    djvu(tmp_path, "lib", {5: [OPENING, "of 80 marks paid"], 9: ["the like grant for 80 marks paid"]})
    pages, index = pg.djvu_text(str(tmp_path), "lib")
    words = (OPENING + " for 80 marks paid").split()
    assert pg.djvu_find(pages, index, words, words.index("80"))[0] == 5   # one neighbour on its own leaf will do
    fresh()
    djvu(tmp_path, "lib", {5: ["for 80 pounds granted"], 9: ["with 80 pounds given"]})
    pages, index = pg.djvu_text(str(tmp_path), "lib")
    other = "A grant of the like for 80 marks paid".split()
    assert pg.djvu_find(pages, index, other, other.index("80")) is None   # elsewhere, one neighbour will not
    fresh()
    djvu(tmp_path, "lib", {5: [OPENING, "for 80 marks paid"], 12: [OPENING, "for 80 marks paid"]})
    pages, index = pg.djvu_text(str(tmp_path), "lib")
    assert pg.djvu_find(pages, index, words, words.index("80")) is None   # an act printed twice: which is unknown


def test_the_region_asked_is_named_by_itself():
    assert pg.iiif_region((1000, 2000, 120, 40)) == (880, 1980, 720, 80)
    assert pg.iiif_region((20, 10, 30, 40)) == (0, 0, 630, 80)
    assert pg.iiif_name("lib", 5, (880, 1980, 720, 80)) == "lib_leaf5_880_1980_720_80.jpg"


def test_the_archive_route_reads_only_what_was_fetched(tmp_path):
    fresh()
    (tmp_path / "cache").mkdir()
    (tmp_path / "iiif").mkdir()
    djvu(tmp_path, "lib", {5: [OPENING, "for 80 marks paid"]})
    args = types.SimpleNamespace(cache=str(tmp_path / "cache"), djvu=str(tmp_path), iiif=str(tmp_path / "iiif"))
    text = OPENING + " for 80 marks paid"
    i = text.split().index("80")
    assert pg.find_in_scan(args, "e-1", text, None, "liberate/ia_lib", i) == "not fetched"
    region = pg.iiif_region((150, 160, 30, 40))
    Image.new("L", (region[2], region[3]), 255).save(tmp_path / "iiif" / pg.iiif_name("lib", 5, region))
    img, box, source, ident, leaf, path = pg.find_in_scan(args, "e-1", text, None, "liberate/ia_lib", i)
    assert (source, ident, leaf, box) == ("iiif", "lib", 5, (120, 20, 30, 40)) and img.shape == (80, 630)


def test_fetch_asks_once_and_records_each_request(tmp_path, monkeypatch):
    fresh()
    (tmp_path / "cache").mkdir()
    djvu(tmp_path, "lib", {5: [OPENING, "for 80 marks paid"]})
    db = tmp_path / "corpus.db"
    conn = sqlite3.connect(db)
    conn.executescript("CREATE TABLE volumes (id INTEGER, volume_code TEXT);"
                       "CREATE TABLE entries (slug TEXT, entry_text TEXT, leaf INTEGER, volume_id INTEGER);"
                       "INSERT INTO volumes VALUES (1, 'liberate/ia_lib');")
    conn.execute("INSERT INTO entries VALUES (?, ?, NULL, 1)", ("liberate-ia_lib-00001", OPENING + " for 80 marks paid"))
    conn.execute("INSERT INTO entries VALUES (?, ?, 3, 1)", ("liberate-ia_lib-00002", "a fine of 80 marks paid"))
    conn.commit()
    conn.close()
    asked, infos = [], []
    sid = "https://iiif.archive.org/image/iiif/3/lib%2flib_jp2.zip%2flib_jp2%2flib_0005.jp2"

    def curl(url, dest, **kw):
        asked.append(url)
        Image.new("L", (40, 20), 255).save(dest, format="JPEG")
        return True

    def info(url, **kw):
        infos.append(url)
        return {"id": sid}

    monkeypatch.setattr("etl.net.curl_to_file", curl)
    monkeypatch.setattr("etl.net.curl_json", info)
    monkeypatch.setattr(pg, "PACE", 0)
    monkeypatch.setattr(pg, "targets", lambda: [("liberate-ia_lib-00001", 80 * 160, "a licence"),
                                                 ("liberate-ia_lib-00002", 80 * 160, "a fine")])  # on a leaf: not asked
    args = types.SimpleNamespace(db=str(db), cache=str(tmp_path / "cache"), djvu=str(tmp_path),
                                 iiif=str(tmp_path / "iiif"), only=[], word=[])
    assert pg.fetch(args) == 0
    assert infos == ["https://iiif.archive.org/iiif/3/lib$5/info.json"]       # the leaf's info, then its id
    assert asked == [sid + "/30,140,630,80/max/0/default.jpg"]
    rows = list(csv.DictReader(open(tmp_path / "iiif" / "manifest.csv", encoding="utf-8")))
    assert [(r["word"], r["leaf"], r["status"], r["file"]) for r in rows] == \
        [("80", "5", "fetched from the image service", "lib_leaf5_30_140_630_80.jpg")]
    assert pg.fetch(args) == 0 and len(asked) == 1                # asked once: the second run reads the cache
    again = list(csv.DictReader(open(tmp_path / "iiif" / "manifest.csv", encoding="utf-8")))[0]
    assert again["status"] == "cached" and again["url"] == sid + "/30,140,630,80/max/0/default.jpg"
    words = (OPENING + " for 80 marks paid").split()
    args.word = [f"liberate-ia_lib-00001:{words.index('marks')}"]
    assert pg.fetch(args) == 0 and len(asked) == 2                # one word named, whatever it holds
    rows = list(csv.DictReader(open(tmp_path / "iiif" / "manifest.csv", encoding="utf-8")))
    assert [(r["word"], r["status"]) for r in rows] == [("80", "cached"), ("marks", "fetched from the image service")]


def test_an_image_is_asked_only_of_the_archive_and_a_cold_page_of_its_jp2(tmp_path, monkeypatch):
    fresh()
    (tmp_path / "cache").mkdir()
    djvu(tmp_path, "lib", {5: [OPENING, "for 80 marks paid"]}, stem="LibStem")   # as Liberate II's scans are named
    db = tmp_path / "corpus.db"
    conn = sqlite3.connect(db)
    conn.executescript("CREATE TABLE volumes (id INTEGER, volume_code TEXT);"
                       "CREATE TABLE entries (slug TEXT, entry_text TEXT, leaf INTEGER, volume_id INTEGER);"
                       "INSERT INTO volumes VALUES (1, 'liberate/ia_lib');")
    conn.execute("INSERT INTO entries VALUES (?, ?, NULL, 1)", ("liberate-ia_lib-00001", OPENING + " for 80 marks paid"))
    conn.commit()
    conn.close()
    asked = []

    def curl(url, dest, **kw):                        # the image service times out; the jp2 comes whole
        asked.append(url)
        if "iiif.archive.org" in url:
            return False
        Image.new("L", (2000, 3000), 255).save(dest, format="JPEG")
        return True

    monkeypatch.setattr("etl.net.curl_to_file", curl)
    monkeypatch.setattr(pg, "PACE", 0)
    monkeypatch.setattr(pg, "targets", lambda: [("liberate-ia_lib-00001", 80 * 160, "a licence")])
    args = types.SimpleNamespace(db=str(db), cache=str(tmp_path / "cache"), djvu=str(tmp_path),
                                 iiif=str(tmp_path / "iiif"), only=[])
    jp2 = "https://archive.org/download/lib/LibStem_jp2.zip/LibStem_jp2/LibStem_0005.jp2"
    monkeypatch.setattr("etl.net.curl_json", lambda url, **kw: {"id": "https://elsewhere.example/lib_0005.jp2"})
    assert pg.fetch(args) == 0 and asked == [jp2]             # an id on another host is not followed
    crop = Image.open(tmp_path / "iiif" / "lib_leaf5_30_140_630_80.jpg")
    assert crop.size == (630, 80)
    row = list(csv.DictReader(open(tmp_path / "iiif" / "manifest.csv", encoding="utf-8")))[0]
    assert (row["status"], row["url"]) == ("fetched from the leaf's jp2", jp2)
    (tmp_path / "iiif" / "lib_leaf5_30_140_630_80.jpg").unlink()
    asked.clear()
    sid = "https://iiif.archive.org/image/iiif/3/lib%2flib_jp2.zip%2flib_jp2%2flib_0005.jp2"
    monkeypatch.setattr("etl.net.curl_json", lambda url, **kw: {"id": sid})
    assert pg.fetch(args) == 0 and asked == [sid + "/30,140,630,80/max/0/default.jpg", jp2]   # a cold page
