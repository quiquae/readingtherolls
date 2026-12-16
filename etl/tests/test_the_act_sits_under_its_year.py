"""The position reader of `scripts/the_act_sits_under_its_year.py`.

The pages are built to the shape that made it necessary: leaf 86 of CPR
1340-43, where Tesseract set the margin column AHEAD of the body, so that in
the TSV's order every year and every date comes before any act."""
from scripts import the_act_sits_under_its_year as t

HEAD = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop"
        "\twidth\theight\tconf\ttext")


def tsv(lines: list[tuple[int, int, int, str]]) -> str:
    """lines: (block, x, y, text) -> a Tesseract TSV, one line per tuple,
    its words 60 px apart, numbered in the order given."""
    rows, seen = [HEAD], {}
    for block, x, y, text in lines:
        seen[block] = seen.get(block, 0) + 1
        for i, word in enumerate(text.split()):
            rows.append(f"5\t1\t{block}\t1\t{seen[block]}\t{i + 1}\t{x + 60 * i}"
                        f"\t{y}\t50\t30\t95\t{word}")
    return "\n".join(rows) + "\n"


# The margin is block 1 and read first; the body is block 2. Printed order:
# 1340. / Dec. 22 act / 1341. / Jan. 3 act / 1340. / Dec. 20 act.
LEAF_86 = tsv([
    (1, 10, 100, "1340."), (1, 10, 140, "Dec. 22."), (1, 10, 400, "1341."),
    (1, 10, 440, "Jan. 3."), (1, 10, 700, "1340."), (1, 10, 740, "Dec. 20."),
    (2, 300, 140, "Grant to William de Kelleseye of the custody"),
    (2, 300, 180, "of the hospital of Saint Leonard"),
    (2, 300, 440, "Pardon to Robert Aldeby of the king's suit"),
    (2, 300, 740, "Protection with clause volumus for Hugh Despenser"),
])
THR = 200


def test_each_act_is_read_under_the_year_printed_above_it():
    page = t.read_page(LEAF_86, THR)
    assert page["years"] == [(100, 1340), (400, 1341), (700, 1340)]
    for text, year in (("Grant to William de Kelleseye", 1340),
                       ("Pardon to Robert Aldeby of the", 1341),
                       ("Protection with clause volumus for", 1340)):
        y, why = t.place(page, text)
        assert why is None
        assert t.year_and_day(page, y)[0][1] == year


def test_the_day_printed_beside_an_act_is_its_own_not_the_last_read():
    page = t.read_page(LEAF_86, THR)
    y, _ = t.place(page, "Grant to William de Kelleseye")
    assert t.year_and_day(page, y)[1] == (12, 22)


def test_a_december_act_carrying_a_neighbours_january_day():
    """The reach's leaf 215 of CPR 1327-30: a `Dec. 22` act of 1340 held as
    `Jan. 3` of 1341 sits under 1340, and the verdict says the day is not
    its own -- the shape every year disagreement measured turned out to be."""
    page = t.read_page(LEAF_86, THR)
    v = t.judge(page, "Grant to William de Kelleseye of the custody",
                "Jan. 3", new_year=1341, old_year=1340)
    assert v["why"] == t.OLD
    assert v["above"] == 1340
    assert v["own_day"] is False
    v = t.judge(page, "Pardon to Robert Aldeby of the king's suit",
                "Jan. 3", new_year=1341, old_year=1340)
    assert (v["why"], v["own_day"]) == (t.AGREES, True)


def test_a_margin_misread_18xx_is_read_back_and_said_so():
    page = t.read_page(tsv([
        (1, 10, 100, "1830."), (1, 10, 140, "Jan. 10."),
        (2, 300, 140, "Grant to queen Isabella of the marks due"),
    ]), THR)
    v = t.judge(page, "Grant to queen Isabella of the marks", "Jan. 10",
                new_year=1330, old_year=1335)
    assert v["why"] == t.MISREAD_AGREES
    assert t.read_back(1827) == 1327 and t.read_back(1327) == 1327


def test_an_act_beginning_mid_line_is_found():
    page = t.read_page(tsv([
        (1, 10, 100, "1402."), (1, 10, 140, "Jan. 7."),
        (2, 300, 140, "of his lands. Pardon to Robert Aldeby alias Aldby"),
    ]), THR)
    y, why = t.place(page, "Pardon to Robert Aldeby alias Aldby of Bishop")
    assert (y, why) == (140, None)


def test_a_repeated_opening_is_retried_longer_then_refused():
    page = t.read_page(tsv([
        (1, 10, 100, "1402."),
        (2, 300, 140, "Grant for life to the king's esquire William Loveney"),
        (2, 300, 300, "Grant for life to the king's esquire John Sutton"),
    ]), THR)
    assert t.place(page, "Grant for life to the king's esquire William Loveney"
                   )[0] == 140
    assert t.place(page, "Grant for life to the king's esquire") == (None,
                                                                     t.TWICE)


def test_unplaceable_acts_say_why():
    page = t.read_page(LEAF_86, THR)
    assert t.place(page, "Inspeximus and confirmation of letters patent") == (
        None, t.NOWHERE)
    assert t.place(page, "To") == (None, t.SHORT)
    assert t.judge(None, "anything at all here", "Jan. 3", 1341, 1340) == {
        "why": t.NO_PAGE}


def test_an_act_above_every_year_on_its_page_has_no_year():
    page = t.read_page(tsv([
        (1, 10, 400, "1341."),
        (2, 300, 100, "Order to the sheriff of York to take"),
    ]), THR)
    assert t.judge(page, "Order to the sheriff of York to take", "Jan. 6",
                   1341, 1340)["why"] == t.NO_YEAR


def test_a_year_level_with_an_undated_act_heads_the_act_below():
    """Leaf 326 of CPR 1441-46: `1445.` is printed beside a one-line
    "Mandate in pursuance", and is the year of the `Jan. 7` under it."""
    page = t.read_page(tsv([
        (1, 10, 100, "1444."), (1, 10, 140, "Dec. 12."), (1, 10, 400, "1445."),
        (1, 10, 440, "Jan. 7."),
        (2, 300, 140, "Grant to the mayor and bailiffs of Bristol"),
        (2, 300, 400, "Mandate in pursuance to the mayor and bailiffs."),
        (2, 300, 440, "Pardon to John Hood chaplain of the"),
    ]), THR)
    y, _ = t.place(page, "Mandate in pursuance to the mayor and bailiffs.")
    assert t.year_and_day(page, y) == ((100, 1444), (12, 12))
    y, _ = t.place(page, "Pardon to John Hood chaplain of the")
    assert t.year_and_day(page, y) == ((400, 1445), (1, 7))


def test_a_year_and_a_date_read_as_one_margin_line_count_for_their_act():
    page = t.read_page(tsv([
        (1, 10, 100, "1340."), (1, 10, 140, "Dec. 22."),
        (1, 10, 440, "1341. Jan. 3."),
        (2, 300, 140, "Grant to William de Kelleseye of the custody"),
        (2, 300, 440, "Pardon to Robert Aldeby of the king's suit"),
    ]), THR)
    y, _ = t.place(page, "Pardon to Robert Aldeby of the king's suit")
    assert t.year_and_day(page, y) == ((440, 1341), (1, 3))


def test_a_date_above_the_year_governing_an_act_is_not_its_day():
    """The Joan enrolment on leaf 353 of Close 1339-41: no date of its own
    under a fresh `1339.`, and the `Jan. 10` above that line is another
    act's. The row carries `Jan. 10`, so the verdict must not say it carries
    the day its page gives it."""
    page = t.read_page(tsv([
        (1, 10, 100, "1340."), (1, 10, 140, "Jan. 10."), (1, 10, 400, "1339."),
        (2, 300, 140, "To John de Shardelowe and his fellows"),
        (2, 300, 440, "Enrolment of grant by Joan late the wife"),
    ]), THR)
    y, _ = t.place(page, "Enrolment of grant by Joan late the wife")
    assert t.year_and_day(page, y) == ((400, 1339), None)
    v = t.judge(page, "Enrolment of grant by Joan late the wife", "Jan. 10",
                new_year=1340, old_year=1345)
    assert (v["why"], v["own_day"]) == (t.OTHER, None)


def test_an_act_either_side_of_the_anniversary_is_named_with_its_own_day():
    """Leaf 87 of CPR 1388-92, checked on its scan: `1389.` over `July 3.`
    acts of 13 Richard II, the foot's `1390.` `June 16.` given to every
    entry on the page. June 16 in that regnal year is 1390, so the row is a
    year from its page, and the line naming it must show the day to check."""
    page = t.read_page(tsv([
        (1, 10, 100, "1389."), (1, 10, 140, "July 3."),
        (1, 10, 700, "1390."), (1, 10, 740, "June 16."),
        (2, 300, 140, "Grant to Thomas Sparkeford of the prebend"),
        (2, 300, 740, "John Nicholservant Slake clerk for not"),
    ]), THR)
    v = t.judge(page, "Grant to Thomas Sparkeford of the prebend", "June 16",
                new_year=1390, old_year=1395)
    assert (v["why"], v["above"], v["own_day"]) == (t.OTHER, 1389, False)
    assert t.beside(v) == "printed 1389 beside July 3"
    v = t.judge(page, "John Nicholservant Slake clerk for not", "June 16",
                new_year=1390, old_year=1395)
    assert (v["why"], v["own_day"]) == (t.AGREES, True)


def test_an_act_with_no_day_of_its_own_says_so():
    assert t.beside({"above": 1339, "printed_day": None}) == (
        "printed 1339, no day of its own")
    assert t.beside({"above": 1339, "printed_day": (None, 4)}) == (
        "printed 1339 beside ? 4")


def test_a_year_the_ocr_could_not_read_is_a_year_this_cannot_see():
    """Leaf 421 of CPR 1317-21, checked on its scan: the `1319.` over
    `Dec. 26.` was read `oO).` at confidence 25, so the act under it is read
    under the `1320.` above. This is why the reader is a witness for
    checking a repair and never a source for writing one. If the reader
    ever learns to read such a year, this is the test to change."""
    page = t.read_page(tsv([
        (1, 10, 100, "1320."), (1, 10, 140, "Jan. 2."),
        (1, 10, 480, "oO)."), (1, 10, 520, "Dec. 26."),
        (2, 300, 140, "Pardon to John atte Lone for acquiring"),
        (2, 300, 520, "Grant for life with the assent of Geoffrey"),
    ]), THR)
    assert page["years"] == [(100, 1320)]
    y, _ = t.place(page, "Grant for life with the assent of Geoffrey")
    assert t.year_and_day(page, y) == ((100, 1320), (12, 26))


def test_nothing_judged_is_not_a_pass():
    """A worktree's `data/aalt/tess_cache` dangles; pointed at it, the first
    version printed "0 on a page printing two years" and PASS (found by the
    review, 2026-10-03)."""
    assert t.verdict(0, 0, 0)[0] == 2
    assert t.verdict(1103, 1, 0)[0] == 1
    assert t.verdict(1103, 0, 1)[0] == 1
    assert t.verdict(1103, 0, 0)[0] == 0


def test_how_far_a_stored_date_is_from_its_page():
    """Leaf 215 of CPR 1327-30: a `Dec. 30.` act under `1827.` held as
    `Jan. 7`, 1328 as repaired and 1327 as it was."""
    v = {"above": 1827, "printed_day": (12, 30)}
    assert t.days_from_page(v, "1328-01-07") == 8
    assert t.days_from_page(v, "1327-01-07") == 357
    assert t.days_from_page({"above": 1389, "printed_day": (7, 38)},
                            "1390-06-16") is None
    assert t.days_from_page({"above": 1389, "printed_day": None},
                            "1390-06-16") is None


def test_an_act_printed_overleaf_is_found_there():
    """`close-ia_calendarofclose01grea-01386`, filed under leaf 253: five
    of its opening words also open another act there, and the act itself is
    the first on leaf 254, under `1328.` The longer match wins."""
    leaf_253 = t.read_page(tsv([
        (1, 10, 100, "1327."), (1, 10, 140, "Dec. 23."),
        (2, 300, 140, "Mandate to the treasurer and barons the sheriff of"),
        (2, 300, 180, "Kent to account for the issues of the county"),
    ]), THR)
    leaf_254 = t.read_page(tsv([
        (1, 10, 100, "1328."), (1, 10, 140, "Jan. 3."),
        (2, 300, 140, "To the treasurer and barons the like order for John"),
        (2, 300, 180, "de Brumpton to have his account of the issues"),
    ]), THR)
    text = ("To the treasurer and barons the like order for John de Brumpton"
            " to have his account of the issues")
    assert t.place_across([leaf_253, leaf_254], text)[:2] == (1, 140)
    v = t.judge(leaf_253, text, "Jan. 12", new_year=1328, old_year=1327,
                overleaf=leaf_254)
    assert (v["why"], v["above"], v["overleaf"]) == (t.AGREES, 1328, True)
    assert t.place_across([leaf_253, None], text)[:2] == (0, 140)
    # An opening printed once on each leaf, equally long: the filed leaf wins.
    assert t.place_across([leaf_254, leaf_254], text)[:2] == (0, 140)


def test_a_date_printed_just_below_its_acts_first_line_is_its_own():
    """Tesseract sets a margin date a few pixels below the top of the body
    line beside it; within half a line it is that act's."""
    page = t.read_page(tsv([
        (1, 10, 100, "1340."), (1, 10, 140, "Dec. 20."),
        (1, 10, 410, "Dec. 22."),
        (2, 300, 140, "Grant to William de Kelleseye of the custody"),
        (2, 300, 400, "Pardon to Robert Aldeby of the king's suit"),
    ]), THR)
    y, _ = t.place(page, "Pardon to Robert Aldeby of the king's suit")
    assert t.year_and_day(page, y) == ((100, 1340), (12, 22))


def test_a_date_more_than_half_a_line_below_is_the_next_acts():
    page = t.read_page(tsv([
        (1, 10, 100, "1340."), (1, 10, 140, "Dec. 20."),
        (1, 10, 425, "Dec. 22."),
        (2, 300, 140, "Grant to William de Kelleseye of the custody"),
        (2, 300, 400, "Pardon to Robert Aldeby of the king's suit"),
        (2, 300, 425, "Protection with clause volumus for Hugh Despenser"),
    ]), THR)
    y, _ = t.place(page, "Pardon to Robert Aldeby of the king's suit")
    assert t.year_and_day(page, y)[1] == (12, 20)
    y, _ = t.place(page, "Protection with clause volumus for Hugh Despenser")
    assert t.year_and_day(page, y)[1] == (12, 22)


def test_an_act_whose_first_word_ocr_damaged_is_found_without_it():
    page = t.read_page(tsv([
        (1, 10, 100, "1340."),
        (2, 300, 140, "Grnat to the abbot of Westminster of the manor"),
    ]), THR)
    assert t.place(page, "Grant to the abbot of Westminster of the manor of"
                   " Pyrford") == (140, None)


def test_what_would_warrant_a_revert():
    """The decision rests on these two, so they are what the exit code
    gates: a December act of 1327 carrying `Jan. 7` warrants nothing; an act
    carrying its own day under another year does; and so does a row whose
    old date was nearer the date its page prints than its repaired one."""
    page = t.read_page(LEAF_86, THR)
    v = t.judge(page, "Grant to William de Kelleseye of the custody",
                "Jan. 3", new_year=1341, old_year=1340)
    assert t.faults(v, "1341-01-03", "1340-01-03") == []
    v = t.judge(page, "Pardon to Robert Aldeby of the king's suit",
                "Jan. 3", new_year=1340, old_year=1345)
    assert t.faults(v, "1340-01-03", "1345-01-03") == [t.OWN_DAY_OTHER_YEAR]
    v = {"why": t.OTHER, "own_day": False, "above": 1327,
         "printed_day": (1, 5)}
    assert t.faults(v, "1328-01-07", "1327-01-07") == [t.NEARER_AS_IT_WAS]


# --corpus: the day each act carries against the day printed beside it.

def words_tsv(words: list[tuple[int, int, int, int, str]]) -> str:
    """words: (block, line, x, top, word) -> a Tesseract TSV, word by word,
    so that one word's box can sit above its line's."""
    rows = [HEAD]
    for i, (block, line, x, top, word) in enumerate(words):
        rows.append(f"5\t1\t{block}\t1\t{line}\t{i + 1}\t{x}\t{top}\t50\t30"
                    f"\t95\t{word}")
    return "\n".join(rows) + "\n"


def test_a_margin_read_ahead_of_the_body_drops_every_date_but_the_last():
    """Leaf 87 of CPR 1388-92: Tesseract read the margin's dates as blocks of
    their own before any act, so the parser opens an entry for each, finds
    it empty and drops it, and every act takes the foot's `June 16.`."""
    page = t.read_page(LEAF_86, THR)
    assert page["read"] == [(140, (12, 22)), (440, (1, 3)), (740, (12, 20))]
    assert page["dropped"] == 2


def test_a_page_read_in_its_printed_order_drops_nothing():
    page = t.read_page(tsv([
        (1, 10, 100, "1340."), (1, 10, 140, "Dec. 22."),
        (2, 300, 140, "Grant to William de Kelleseye of the custody"),
        (3, 10, 440, "Jan. 3."),
        (4, 300, 440, "Pardon to Robert Aldeby of the king's suit"),
    ]), THR)
    assert page["dropped"] == 0


def test_one_word_box_above_its_line_does_not_lift_the_act_off_its_date():
    """Leaf 501 of CPR 1307-13: `Protection,` has a box 51 px above the rest
    of its line, and an act's height taken as its least top judged it by
    the `Aug. 8.` above instead of its own `Aug. 9.`, which the scan prints."""
    page = t.read_page(words_tsv([
        (1, 1, 10, 4706, "Aug."), (1, 1, 60, 4706, "8."),
        (1, 1, 300, 4706, "Acquittance"), (1, 1, 360, 4706, "to"),
        (1, 1, 420, 4706, "Alexander"), (1, 1, 480, 4706, "de"),
        (1, 1, 540, 4706, "Cumpton"),
        (2, 1, 10, 5070, "Aug."), (2, 1, 60, 5072, "9."),
        (2, 1, 300, 5019, "Protection,"), (2, 1, 360, 5064, "until"),
        (2, 1, 420, 5064, "All"), (2, 1, 480, 5064, "Saints'"),
        (2, 1, 540, 5066, "Day,"), (2, 1, 600, 5064, "for"),
        (2, 1, 660, 5066, "Hugh"),
    ]), THR)
    v = t.day_verdict([page, None], "Protection, until All Saints' Day, for"
                      " Hugh", "Aug. 9")
    assert (v["why"], v["printed_day"]) == (t.OWN_DAY, (8, 9))
    # and where the margin was read as lines of its own, ahead of the body
    page = t.read_page(words_tsv([
        (1, 1, 10, 4706, "Aug."), (1, 1, 60, 4706, "8."),
        (1, 2, 10, 5070, "Aug."), (1, 2, 60, 5072, "9."),
        (2, 1, 300, 4706, "Acquittance"), (2, 1, 360, 4706, "to"),
        (2, 1, 420, 4706, "Alexander"), (2, 1, 480, 4706, "de"),
        (2, 2, 300, 5019, "Protection,"), (2, 2, 360, 5064, "until"),
        (2, 2, 420, 5064, "All"), (2, 2, 480, 5064, "Saints'"),
        (2, 2, 540, 5066, "Day,"), (2, 2, 600, 5064, "for"),
        (2, 2, 660, 5066, "Hugh"),
    ]), THR)
    v = t.day_verdict([page, None], "Protection, until All Saints' Day, for"
                      " Hugh", "Aug. 8")
    assert (v["why"], v["printed_day"]) == (t.PAGE_DAY, (8, 9))


def test_an_act_beside_a_month_the_ocr_misread_is_said_to_be():
    """Leaf 489 of CPR 1307-13 prints `July 23.`, and Tesseract read `Suly
    23.`: neither the parser nor `_MARGIN_DATE_RE` can see it, so the date
    above, `July 22.`, would be taken for the act's own."""
    page = t.read_page(tsv([
        (1, 10, 100, "1312."), (1, 10, 140, "July 22."),
        (1, 10, 440, "Suly 23."), (1, 10, 740, "July 25."),
        (2, 300, 140, "Protection until Christmas for John"),
        (2, 300, 440, "Protection, for one year, for Ermetrada de Saukeville"),
        (2, 300, 740, "Licence for the alienation in mortmain by Richard"),
    ]), THR)
    assert page["unread"] == [(440, (None, 23))]
    v = t.day_verdict([page, None], "Protection, for one year, for Ermetrada"
                      " de Saukeville", "July 25")
    assert v["why"] == t.BESIDE_UNREAD
    for text in ("Nov.28.", "Jan, 22.", "Jan.21."):
        assert t._UNREAD_DATE_RE.search(text), text
    for text in ("Westminster.", "Membrane 12.", "m. 12.", "1340."):
        assert not t._UNREAD_DATE_RE.search(text), text


def test_the_day_an_act_carries_is_judged_against_the_day_beside_it():
    page = t.read_page(LEAF_86, THR)
    grant = "Grant to William de Kelleseye of the custody"
    v = t.day_verdict([page, None], grant, "Dec. 20")
    assert (v["why"], v["last_read"]) == (t.PAGE_DAY, True)
    v = t.day_verdict([page, None], "Protection with clause volumus for Hugh"
                      " Despenser", "Dec. 20")
    assert (v["why"], v["last_read"]) == (t.OWN_DAY, True)
    assert t.day_verdict([page, None], grant, None)["why"] == t.NO_DAY_CARRIED
    assert t.day_verdict([page, None], grant, "Dec. 22")["why"] == t.OWN_DAY
    assert t.day_verdict([None, None], grant, "Dec. 22")["why"] == t.NO_PAGE


def test_its_own_day_is_dated_by_the_arithmetic_the_parser_uses():
    """Leaf 87: an act of 13 Richard II printed `July 6.` is 6 July 1389;
    the `June 16.` it carries is the far side of the 22 June anniversary,
    1390, which is how it came to be a year out."""
    e = {"regnal_year": 13, "reign": "ric2"}
    assert t.by_its_own_day(e, (7, 6)) == "1389-07-06"
    assert t.by_its_own_day(e, (6, 16)) == "1390-06-16"
    assert t.move_days("1390-06-16", "1389-07-06") == 345
    assert t.by_its_own_day({"regnal_year": None, "reign": "ric2"},
                            (7, 6)) is None
    assert t.by_its_own_day(e, (7, 38)) is None
    assert [t.reach(d) for d in (0, 3, 345, 2000, None)] == [
        "0 days", "1-7 days", "320-410 days", "over 410 days",
        "no date to measure"]


def test_the_corpus_survey_reads_a_volume_and_says_when_it_judged_nothing(
        tmp_path, capsys):
    import sqlite3
    db = tmp_path / "c.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);"
        "INSERT INTO monarchs VALUES (4, 'edw3');"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, monarch_id INTEGER);"
        "INSERT INTO volumes VALUES (1, 4);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " source_url TEXT, leaf INTEGER, raw_date_text TEXT,"
        " entry_date TEXT, entry_text TEXT, regnal_year INTEGER,"
        " monarch_id INTEGER, volume_id INTEGER DEFAULT 1);")
    url = "https://archive.org/details/vol86"
    conn.executemany(
        "INSERT INTO entries VALUES (?, ?, ?, 0, ?, ?, ?, 14, 4, 1)", [
            (1, "a", url, "Dec. 20", "1340-12-20",
             "Grant to William de Kelleseye of the custody"),
            (2, "b", url, "Dec. 20", "1340-12-20",
             "Pardon to Robert Aldeby of the king's suit"),
            (3, "c", url, "Dec. 20", "1340-12-20",
             "Protection with clause volumus for Hugh Despenser")])
    conn.commit()
    conn.close()
    cache = tmp_path / "cache"
    cache.mkdir()
    out = tmp_path / "rows.csv"
    assert t.corpus_main(str(db), str(cache), str(out), 1) == 2
    assert "NOTHING JUDGED" in capsys.readouterr().out
    (cache / "vol86_leaf0.tsv").write_text(LEAF_86)
    assert t.corpus_main(str(db), str(cache), str(out), 1) == 0
    text = capsys.readouterr().out
    assert "carries another act's day, printed on its leaf" in text
    rows = out.read_text().splitlines()
    assert [r.split(",")[0] for r in rows[1:]] == ["a", "b"]


def test_the_corpus_measurement_reads_every_act_alone(tmp_path, monkeypatch):
    """`--corpus` is the measurement of 2026-10-04, cited for its counts: it
    reads every act alone, without the editors' note the day pass reads
    since 2026-10-26 and the address it reads since 2026-10-29. Deleting
    `addresses=False` left every other test green (the independent review
    of the address's write, 2026-10-29)."""
    import sqlite3
    seen = {}

    class Asked(Exception):
        pass

    def survey(*args, **kwargs):
        seen.update(kwargs)
        raise Asked

    monkeypatch.setattr(t, "survey_corpus", survey)
    db = tmp_path / "c.db"
    sqlite3.connect(db).close()
    try:
        t.corpus_main(str(db), str(tmp_path), None, 1)
    except Asked:
        pass
    assert seen.get("notes", "the default") is False
    assert seen.get("addresses", "the default") is False
    assert seen.get("address_line", "the default") is False


def test_the_parser_given_a_page_in_position_gives_each_act_its_own_day():
    """The repair's design, measured before it is built: Tesseract's order
    hands the parser every date before any act, so all three acts take the
    foot's `Dec. 20.`; the same page in printed order gives each the day
    beside it. Each act's first line here sits a little ABOVE its date's,
    as on leaf 87 of CPR 1388-92 (`Grant to Thomas Sparkeford` at 1062,
    `July 8.` at 1071), which is what the half line is for."""
    from etl.aalt.parse_djvu import _parse_pages
    page = tsv([
        (1, 10, 100, "1340."), (1, 10, 140, "Dec. 22."), (1, 10, 440, "1341."),
        (1, 10, 480, "Jan. 3."), (1, 10, 740, "Dec. 20."),
        (2, 500, 132, "Grant to William de Kelleseye of the custody"),
        (2, 500, 172, "of the hospital of Saint Leonard, York."),
        (2, 500, 472, "Pardon to Robert Aldeby of the king's suit"),
        (2, 500, 732, "Protection with clause volumus for Hugh Despenser"),
    ])
    # a page this sparse gets the parser's fallback split, 400
    as_read = _parse_pages([(t.ocr_tesseract.tsv_to_page(page), None, 0)],
                           "vol", "edw3", split=True)
    assert {r["raw_date_text"] for r in as_read} == {"Dec. 20"}
    by_position = _parse_pages(
        [(t.ocr_tesseract.tsv_to_page(page, tops=True), None, 0)],
        "vol", "edw3", split=True, by_position=True)
    assert [(r["raw_date_text"], r["entry_text"][:12]) for r in by_position] == [
        ("Dec. 22", "Grant to Wil"), ("Jan. 3", "Pardon to Ro"),
        ("Dec. 20", "Protection w")]
