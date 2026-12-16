"""`scripts/the_split_that_took_the_margin.py`, and the parser's split it reads.

The dense page is built to the shape of leaf 135 of CPR 1330-34: more lines
start in the margin (each act's date, at x 615) than at the body's edge (x
1000), and the centred place lines start further left still (x 540 and 565),
so `_gutter` takes the margin's busiest bin for the body and splits at x 627,
between a date's month and its day. The plain page beside it is the volume's
other half: its own split is right, and is the fallback."""
import sqlite3

from etl.aalt.parse_djvu import _gutter, _page_splits, _page_thresholds
from etl.aalt import ocr_tesseract
from scripts import the_split_that_took_the_margin as t

HEAD = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop"
        "\twidth\theight\tconf\ttext")

NAMES = ("Dounton", "Gaffy", "Burgleion", "Kensyngton", "Forcetti",
         "Stafford", "Sefoul", "Astele", "Ingham", "Lonnewade", "Millam",
         "Driby", "Culpho")


def tsv(lines: list[list[tuple[int, str]]], top: int = 200,
        width: int = 4000) -> str:
    """lines: each a list of (x, word) -> a Tesseract TSV, a line every 50 px,
    one block, numbered in the order given, under a page `width` wide."""
    rows = [HEAD, f"1\t1\t0\t0\t0\t0\t0\t0\t{width}\t6000\t-1\t"]
    for n, words in enumerate(lines, 1):
        for i, (x, word) in enumerate(words, 1):
            rows.append(f"5\t1\t1\t1\t{n}\t{i}\t{x}\t{top + 50 * n}\t50\t30"
                        f"\t95\t{word}")
    return "\n".join(rows) + "\n"


def act(name: str, dx: int = 0) -> list[tuple[int, str]]:
    words = f"Protection for one year for Robert {name} going to".split()
    return [(1080 + dx + 120 * i, w) for i, w in enumerate(words)]


def dense_page(names=NAMES, dx: int = 0, width: int = 4000) -> str:
    lines = []
    for k, name in enumerate(names):
        lines.append([(615 + dx, "May"), (800 + dx, f"{k + 1}.")]
                     + act(name, dx))
        if k < 5:
            lines.append([(540 + dx, "Havering"), (700 + dx, "atte"),
                          (1000 + dx, "Ireland"), (1150 + dx, "with"),
                          (1250 + dx, "him.")])
        elif k < 9:
            lines.append([(565 + dx, "Bower.")])
        if k < 12:
            lines.append([(1000 + dx, "the"), (1100 + dx, "king"),
                          (1200 + dx, "beyond"), (1350 + dx, "seas.")])
    return tsv(lines, width=width)


OTHER = tuple(n + "e" for n in NAMES)


def plain_page() -> str:
    lines = []
    for k in range(6):
        lines.append([(615, "June"), (800, f"{k + 1}.")]
                     + [(1080 + 120 * i, w) for i, w in
                        enumerate(f"Grant to Walter {k} of the".split())])
        for _ in range(3):
            lines.append([(1000, "custody"), (1150, "of"), (1250, "lands")])
    lines += [[(1000, "in"), (1100, "Kent.")]] * 2
    return tsv(lines)


TEXTS = {0: plain_page(), 1: dense_page()}


def pages():
    return [ocr_tesseract.tsv_to_page(TEXTS[leaf]) for leaf in (0, 1)]


def test_the_busiest_column_of_a_dense_margin_is_taken_for_the_body():
    starts = [line[0][0] for line in pages()[1]]
    assert starts.count(615) == 13 and starts.count(1000) == 12
    assert _gutter(starts) == 627          # between `May` and its day


def test_the_two_halves_join_to_the_parsers_split():
    own, fallback = _page_splits(pages())
    assert own == [921, 627] and fallback == 921
    assert _page_thresholds(pages()) == [921, 627]


def test_the_page_split_inside_its_margin_reads_no_date():
    found, split = t.hidden(TEXTS)
    assert split == {0: 921, 1: 627}
    assert found == [{"leaf": 1, "split": 627, "fallback": 921,
                      "scale": 1.0, "off_scale": 0,
                      "dates_own": 0, "dates_fallback": 13,
                      "years_own": 0, "years_fallback": 0}]


def test_a_page_whose_own_split_is_right_is_not_counted():
    found, _ = t.hidden({0: plain_page()})
    assert found == []


def shifted_page() -> str:
    """A page set further left, as scans drift: its own split is left of
    the volume's and right, and hides nothing."""
    lines = []
    for k in range(6):
        lines.append([(400, "July"), (500, f"{k + 1}.")]
                     + [(880 + 120 * i, w) for i, w in
                        enumerate(f"Pardon to Hugh {k} for the".split())])
        for _ in range(3):
            lines.append([(800, "death"), (950, "of"), (1050, "Roger")])
    return tsv(lines)


def test_a_split_left_of_the_volumes_that_hides_no_date_is_not_counted():
    texts = {0: plain_page(), 1: plain_page(), 2: dense_page(),
             3: shifted_page()}
    found, split = t.hidden(texts)
    assert split == {0: 921, 1: 921, 2: 627, 3: 725}
    assert [p["leaf"] for p in found] == [2]


def test_an_act_filed_on_the_leaf_before_is_placed_on_the_page():
    """Where a page reads no date, its acts are filed under the leaf before,
    as the Isabella grant is filed under leaf 134 and printed on 135."""
    words = " ".join(w for _, w in act("Gaffy"))
    rows = [{"slug": "a", "leaf": 0, "canonical": 1,
             "entry_text": words + " Havering the king beyond seas."},
            {"slug": "b", "leaf": 0, "canonical": 0,
             "entry_text": "Grant to Walter 3 of the custody of lands"}]
    on, unplaced = t.placed_on(TEXTS, {0: 921, 1: 627}, {1}, rows)
    assert dict(on) == {1: [("a", 1)]}
    assert unplaced == 1                   # `b` is on leaf 0 six times


def test_an_act_filed_two_leaves_back_is_placed_across_a_run():
    """Two dateless pages in a row file their acts under the last leaf that
    read a date, two leaves back: leaves 132 and 133 of CPR 1330-34 file
    theirs under 127 to 130 (the review of 2026-10-25)."""
    texts = {0: plain_page(), 1: plain_page(), 2: plain_page(),
             3: dense_page(), 4: dense_page(OTHER)}
    found, split = t.hidden(texts)
    assert [p["leaf"] for p in found] == [3, 4]
    words = " ".join(w for _, w in act(OTHER[1]))
    rows = [{"slug": "far", "leaf": 2, "canonical": 1,
             "entry_text": words + " Ireland with him."}]
    on, unplaced = t.placed_on(texts, split, {3, 4}, rows)
    assert dict(on) == {4: [("far", 1)]} and unplaced == 0


def test_a_page_scanned_at_another_scale_is_counted_apart():
    """Leaf 240 of `calendarpatentr05offigoog` is 0.35 of its volume's
    width, and the volume's split cuts through its body."""
    texts = {0: plain_page(), 1: plain_page(), 2: dense_page(),
             3: dense_page(OTHER, width=1400)}
    found, _ = t.hidden(texts)
    assert [(p["leaf"], p["scale"], p["off_scale"]) for p in found] == [
        (2, 1.0, 0), (3, 0.35, 1)]
    lines = t.report([dict(p, ident="v", entries=4, canonical=3)
                      for p in found])
    assert lines[0].startswith("1 pages split inside their margin, in 1")
    assert lines[1] == "  margin dates hidden: 13; years hidden: 0"
    assert lines[2] == "  entries placed on them: 4, 3 canonical"
    assert lines[3].startswith("  apart: 1 more pages scanned at another")
    assert lines[3].endswith(", 4 entries on them, not counted")


def test_a_split_left_of_the_floor_is_the_parsers_floor():
    """`_page_thresholds` never splits a page left of x 150, and the
    script reads the page where the parser does."""
    texts = {0: plain_page(), 1: plain_page(), 2: dense_page(dx=-500)}
    found, split = t.hidden(texts)
    assert split[2] == 150 and [p["leaf"] for p in found] == [2]


def test_no_page_read_is_exit_2(tmp_path, capsys):
    db = tmp_path / "c.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
                 " source_url TEXT, leaf INTEGER, entry_text TEXT)")
    conn.execute("INSERT INTO entries VALUES (1, 'a',"
                 " 'https://archive.org/details/x', 3, 'Grant to John')")
    conn.commit()
    conn.close()
    (tmp_path / "cache").mkdir()
    assert t.main([str(db), "--cache", str(tmp_path / "cache"),
                   "--workers", "1"]) == 2
    assert "no page was read" in capsys.readouterr().out
