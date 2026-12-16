"""The furniture of the printed page, sitting inside the reading.

A calendar page is not only calendar. It carries a running head in capitals
("33 HENRY III."), the printed page number beside it, the year, the marginal
place of issue where the letter was sealed, a "Membrane 12--cont." heading
where a new membrane begins, and sometimes a bracketed "[m. 24.]". None of
that is an act of the king. All of it is in the entry text.

WHY IT IS THERE, which decides what can be done about it. The Internet
Archive publishes three renderings of the same OCR for every scan:
`_djvu.txt` (flat), `_djvu.xml` (the same words with coordinates) and
`_abbyy.gz`. All three answer 200 for the volumes in this corpus.
`etl.urls.ia_djvu_text` fetches the flat one. ABBYY writes a page in READING
ORDER, so the head, the page number and the margin note come down the wire as
ordinary prose, and `etl.build.run_parse` then reads `.txt` files one per page
with no coordinates at all. By the time anything here can look at the text,
the furniture is indistinguishable from the record. It was never "left in".

WHY IT LANDS MID-SENTENCE. An entry that runs across a page break is
assembled from two page files, and the second file opens with its own band,
so the band is joined into the middle of the sentence:

    ...notwithstanding that they had no 7 EDWARD II. 63 commission from...

An entry that starts a page gets the band at its head instead:

    Westminster. 95 HENRY III. 7 Membrane 22-cont. William Butet for...

THE MECHANISM IS CONFIRMED BY A COLUMN THIS FILE DOES NOT WRITE. Where a band
carries a page number and the entry also has a stored `page_number`, the two
can be compared. Of 198 such cases the band's number is the stored page PLUS
ONE in 138 and equal in 7: 73% is exactly the two situations above, and most
of the rest are garbled digits. So the repair can check itself against
evidence it did not produce, which is worth more than any rule here.

WHAT THE SIGNAL IS, and it is one thing: CAPITALS. A running head reads "4
EDWARD I." and a date in an entry reads "4 Edward I.". Twenty-two random
matches on the capitalised form were read by hand and twenty-two were
furniture. A case-insensitive pattern instead counts 40,439 entries and is
mostly matching ordinary regnal-year dates, which are correct text. The other
trap is the page number: in "7 EDWARD II. 63" the 7 is the regnal year and 63
is the page, and a first attempt at this that read them the other way round
scored 1.1%.

Measured over the served corpus, 584,660 entries:

    ALL-CAPS running head                 6,097
    Membrane heading                      8,746
    both, the full band                   2,722
    place of enrolment spliced mid-text   5,000   (137 places, Westminster 3,706)
    entry opening with its own page number  849

SOME ENTRIES ARE NOTHING BUT A BAND. "35 HENRY III. 327 Membrane 15--cont."
is a whole entry. Those are NOT deleted here: this project marks and collapses
at view time and never deletes a reading, so they are reported for
`data/aalt/entries_not_entries.csv` and left alone.

    python3 -m etl.pagefurniture --db data/rolls.db            # count and show
    python3 -m etl.pagefurniture --db data/rolls.db --sample 40
    python3 -m etl.pagefurniture --db data/rolls.db --propose  # annotates
"""
from __future__ import annotations

import argparse
import re
import sqlite3

from etl.db import connect

REIGNS = r"HENRY|EDWARD|RICHARD|JOHN|STEPHEN|WILLIAM"

# The anchor: a reign in capitals, optionally preceded by its regnal year and
# followed by "-- PART II" as the Patent Rolls volumes print it. Capitals
# only, never re.I: that is the whole signal.
_HEAD = (r"(?:\d{1,3}\s+)?(?:" + REIGNS + r")\s+[IVXLC]+\.?"
         r"(?:\s*[-–—]*\s*P\s?A\s?R\s?T\s*[IVX0-9]+\.?)?")

# Tokens that may sit beside the head and are furniture too. Kept separate so
# the band can grow outwards from the anchor and stop at real prose.
_MEMBRANE = r"M\s?e\s?m\s?b\s?r\s?a\s?n\s?[eS]\s*\d{1,3}[a-z]?\.?"
_CONT = r"[-–—\s]*c[o0][n7ri]{1,2}[t/]\.?"      # cont. cunt. co7it. con/.
_MDOT = r"\[\s*m\.\s*\d{1,3}[a-z]?\.?\s*\]"
_YEAR = r"1[0-5]\d\d[.*]?"
_PAGE = r"\(?\s*\d{1,4}\s*\)?"

_BAND_TOKEN = re.compile(
    r"\s*(?:" + _MEMBRANE + r"|" + _MDOT + r"|" + _CONT + r"|" + _YEAR
    + r"|" + _PAGE + r")\s*")

_ANCHOR = re.compile(_HEAD)

# A marginal place of issue, wedged where a proper noun cannot go: after a
# determiner or an ordinal, and followed by lower case. "the Westminster.
# fealty of Thomas" is the margin note of the page; "abbot of Westminster,
# going beyond seas" is English and must not be touched. The places that DO
# take an article in English are excluded by the caller.
# Names in the gazetteer that are ALSO ordinary English nouns, which this
# rule cannot tell apart from the noun: "by reason of the lands of the
# Hospital" is the Knights Hospitaller, not a margin note, and a pass without
# this list cut it and left "of the lands of the and by reason". The test is
# not whether the place exists but whether English puts an article in front
# of the word.
ARTICLED = {"tower", "fleet", "marshalsea", "temple", "strand", "exchequer",
            "wardrobe", "mint", "staple", "cinque ports",
            "hospital", "abbey", "priory", "castle", "church", "chapel",
            "mill", "grange", "park", "forest", "marsh", "moor", "bridge",
            "ford", "hall", "court", "cross", "green", "well", "wood",
            "manor", "grove", "field", "hill", "haven", "gate", "town",
            "borough", "city", "bank", "close", "lodge", "house",
            # ADDED 2026-09-28, each from a span this rule had already
            # proposed against the served corpus and a reader was already
            # seeing folded away. The list above was written from the words
            # a first pass got wrong; these are the words the SHIPPED pass
            # got wrong, read one by one out of `entry_furniture`. 205
            # spans, 4.0% of the 5,116, every occurrence of every word here
            # checked by hand and every one of them record text.
            #
            #   the compass, 102 spans -- "the earl of Huntyngdon, admiral
            #   in the West", "Pieter Vink on the East, and John Sepp on the
            #   West". north and south cost nothing today and are the same
            #   word class.
            "north", "south", "east", "west",
            #   an office or a title, 53 spans -- "by the hands of J. bishop
            #   of Ely, the Treasurer", "at the instance of Margaret the
            #   Queen", "By letter of the Keeper", "Gilbert Marshall the
            #   Earl". abbot and bishop are the saint's epithet and nothing
            #   else: every one of the 25 reads "St. Benedict the Abbot",
            #   "St. Richard the Bishop". `abbey` and `priory` were already
            #   here; the people who ran them were not.
            "treasurer", "keeper", "queen", "king", "earl",
            "abbot", "bishop", "prior",
            #   an ordinary noun the rolls put an article in front of, 33
            #   spans -- "the manor of Crosseby near the Water", "Thornton
            #   in the More", "in the Riding, co. York", "one William in
            #   the Croft", "Watton at the Stone". `hope` is the case the
            #   docstring of place_pattern already names and the list never
            #   carried: "an inn called le Tabbard on the Hope", "Stanford
            #   in the Hope".
            "water", "more", "riding", "hope", "croft", "stone", "hurst",
            #   17 spans, and two different words -- the month ("on the said
            #   6th March") and the Welsh border ("the custom of the March,
            #   in a competent place in the March"). Neither is a place of
            #   enrolment.
            "march"}


def _grow(text: str, start: int, end: int) -> tuple[int, int]:
    """Widen a match over the furniture tokens touching it on either side.

    A BARE NUMBER IS TAKEN AT MOST ONCE PER SIDE, because only one of them is
    the page. An earlier version looped over any number it met and cut
    "EDWARD I. 287 600" out of "...he paid the king G EDWARD I. 287 600 marks
    for the issues...", where 600 marks is the record. The named tokens
    (membrane, [m. N], a year, "cont.") are self-identifying and may repeat;
    an anonymous run of digits may not.
    """
    named = "(?:" + _MEMBRANE + "|" + _MDOT + "|" + _CONT + "|" + _YEAR + ")"
    right_named = re.compile(r"\s*" + named + r"\s*")
    right_page = re.compile(r"\s*" + _PAGE + r"(?=\s|$)")
    took_page_r = took_page_l = False
    moved = True
    while moved:
        moved = False
        m = right_named.match(text, end)
        if m and m.end() > end:
            end = m.end()
            moved = True
            continue
        if not took_page_r:
            m = right_page.match(text, end)
            if m and m.end() > end:
                end, took_page_r, moved = m.end(), True, True
                continue
        for tok, is_page in ((_MEMBRANE, False), (_MDOT, False),
                             (_YEAR, False), (_PAGE, True)):
            if is_page and took_page_l:
                continue
            m = re.search(r"(?:" + tok + r")\s*$", text[:start])
            if m:
                start = m.start()
                took_page_l = took_page_l or is_page
                moved = True
                break
    return start, end


def bands(text: str) -> list[tuple[int, int, str]]:
    """Every run of page furniture in `text`, as (start, end, what was cut)."""
    out: list[tuple[int, int, str]] = []
    for m in _ANCHOR.finditer(text):
        s, e = _grow(text, m.start(), m.end())
        if out and s <= out[-1][1]:          # overlapping runs merge
            ps, pe, _ = out.pop()
            s, e = min(ps, s), max(pe, e)
        out.append((s, e, text[s:e]))
    return out


def page_in(band: str) -> int | None:
    """The PRINTED PAGE number in a band: the number after the reign, never
    the regnal year before it."""
    m = re.search(r"(?:" + REIGNS + r")\s+[IVXLC]+\.?"
                  r"(?:\s*[-–—]*\s*P\s?A\s?R\s?T\s*[IVX0-9]+\.?)?"
                  r"\D{0,3}(\d{1,4})\b", band)
    return int(m.group(1)) if m else None


def strip(text: str) -> tuple[str, list[str]]:
    """`text` with its page furniture removed, and what was removed.

    Whitespace is closed up but nothing else is rewritten: if the band sat
    mid-sentence the two halves are rejoined with a single space, which is
    what the printed line did before the scanner saw it.
    """
    found = bands(text)
    if not found:
        return text, []
    out, last, cut = [], 0, []
    for s, e, got in found:
        out.append(text[last:s])
        cut.append(got.strip())
        last = e
    out.append(text[last:])
    joined = " ".join(p.strip() for p in out if p.strip())
    return re.sub(r"\s{2,}", " ", joined).strip(), cut


def place_pattern(places) -> "re.Pattern | None":
    """A matcher for the marginal place of issue, wedged where a proper noun
    cannot stand: after a determiner or an ordinal and before a lower-case
    word. "Order to take the Westminster. fealty of Thomas" is the margin
    note of the page; "abbot of Westminster, going beyond seas" is English.

    The grammar is the whole test, which is why the places that DO take an
    article in English (the Tower, the Fleet) are dropped from the
    vocabulary: "constable of the Tower. de Kendale" is not a splice, and an
    earlier pass counted it as one.
    """
    # A PLURAL NAME IS A PEOPLE OR A GROUP, and English gives it an article.
    # "emperor elect of the Romans, to the pope" is correct text, and a first
    # pass cut Romans out of it and left "of the to the pope". Westminster,
    # Windsor, Dover and the rest of the real margin notes are singular, so
    # dropping the plurals costs almost nothing and removes a whole class of
    # false cut.
    # A BARE FORENAME IN THE GAZETTEER IS A PERSON, and the corpus already
    # keeps the list that says so. 15 of the 2,175 single-word names in
    # `locations` are one -- Adam, Constance, Edmund, Henry, Hugh, John,
    # Martin, Peter, Philip, Ralph, Richard, Robert, Simon, Walter, William
    # -- and eight of them had fired, 27 spans, every one on a person:
    # "late the John, duke of Norfolk", "By testimony of the Ralph, parson
    # of the church of Chisshulle", "the goods late of the William, who was
    # held to the king in divers debts". The grammar this rule rests on
    # cannot tell those apart from a margin note, because they have exactly
    # the shape it is looking for. `etl.forenames` is asked rather than a
    # list being written here, so the two cannot drift apart.
    from .forenames import ALL_FORENAMES_LC
    names = sorted({p for p in places
                    if p and " " not in p and len(p) > 3
                    and not p.endswith("s")
                    and p.lower() not in ARTICLED
                    and p.lower() not in ALL_FORENAMES_LC},
                   key=len, reverse=True)
    if not names:
        return None
    # "a" and "an" are NOT in the determiner list. A place almost never takes
    # them, and in this corpus "an" is usually the OCR of "and": the same pass
    # read "Essex an Hertford, so that he answer" as a splice and left
    # "Essex an so that he answer".
    return re.compile(
        r"\b(?P<det>the|his|her|their|\d{1,3}(?:th|st|nd|rd))\s+"
        r"(?P<place>" + "|".join(re.escape(n) for n in names) + r")[.,]"
        # A CUT THAT LEAVES A DOUBLED ARTICLE WAS THE WRONG CUT. "between the
        # Coke on the Hope, the tenement of Gilbert" is an inn, not a margin
        # note, and removing Hope leaves "on the the tenement". Cheap, and it
        # costs only the rare margin note that happens to precede its own
        # determiner.
        r"(?!\s+(?:the|his|her|their)\b)"
        r"(?=\s+[a-z])")


def strip_margin(text: str, pat) -> tuple[str, list[str]]:
    """Take the marginal place out, leaving the sentence it interrupted."""
    if pat is None:
        return text, []
    cut: list[str] = []

    def _drop(m):
        cut.append(m.group("place"))
        return m.group("det")

    out = pat.sub(_drop, text)
    return (re.sub(r"\s{2,}", " ", out).strip(), cut) if cut else (text, [])


def strip_leading_place(text: str, place: str | None) -> tuple[str, str | None]:
    """An entry that OPENS with its own place of issue, verified.

    Only cut when the leading word IS the place the corpus recorded for this
    entry, which is a field this module did not write. Without that check a
    legitimate opening ("Westminster, 12 May. Grant to...") would go too.
    """
    if not place:
        return text, None
    m = re.match(r"\s*" + re.escape(place) + r"\s*[.,]\s+(?=[A-Z0-9])", text)
    if not m:
        return text, None
    return text[m.end():].strip(), place


def survey(conn: sqlite3.Connection, limit: int = 0) -> dict:
    """Count what would change, and check it against `page_number`."""
    seen = {"entries": 0, "with_band": 0, "emptied": 0,
            "page_same": 0, "page_plus1": 0, "page_other": 0, "page_none": 0,
            "chars_removed": 0}
    # page_number only corroborates; an older build without the column can
    # still be surveyed and cleaned.
    cols = {r[1] for r in conn.execute("PRAGMA table_info(entries)")}
    pg_col = "page_number" if "page_number" in cols else "NULL AS page_number"
    sql = (f"SELECT id, slug, {pg_col}, entry_text FROM entries"
           " WHERE entry_text IS NOT NULL")
    if limit:
        sql += f" LIMIT {int(limit)}"
    pat = place_pattern(
        p[0] for p in conn.execute("SELECT canonical_name FROM locations"))
    for r in conn.execute(sql):
        seen["entries"] += 1
        cleaned, cut = strip(r["entry_text"])
        cleaned, margin = strip_margin(cleaned, pat)
        seen["margin"] = seen.get("margin", 0) + len(margin)
        cut = cut + margin
        if not cut:
            continue
        seen["with_band"] += 1
        seen["chars_removed"] += len(r["entry_text"]) - len(cleaned)
        if len(cleaned) < 12:
            seen["emptied"] += 1
        pg = next((page_in(b) for b in cut if page_in(b) is not None), None)
        stored = r["page_number"]
        if pg is None or stored is None:
            seen["page_none"] += 1
        elif pg == stored:
            seen["page_same"] += 1
        elif pg == stored + 1:
            seen["page_plus1"] += 1
        else:
            seen["page_other"] += 1
    return seen


_LEADING_NUMBER = re.compile(r"^\s*\.?\s*(\d{1,4})\.?\s+(?=\S)")


def leading_page(text: str, page_number) -> "tuple[int, int, str] | None":
    """A reading that opens with the very page number the corpus recorded.

    Every other rule in this file infers furniture from how the text LOOKS,
    which is how a pass over twelve thousand readings went wrong once
    already. This one does not infer. It asks whether the number the reading
    opens with is the number `entries.page_number` independently holds for
    that entry, and proposes nothing when they differ.

    /entry/close-ia_calendarofclose05grea-01071 opened ". 231 To Lambert de
    Trikingham and John Biroun, guardians of the archbishopric of York" while
    the citation printed beside it read "m. 22, p. 231". The site already
    knew 231 was the page and was also printing it as the record's first
    word.

    Only the LEADING number is taken, which is what keeps it off money and
    regnal years: ". 147 castle about the Nativity of St. Mary ... and 147.
    6s. 8d. expended" has 147 twice and only the first is the page.
    """
    if page_number in (None, ""):
        return None
    m = _LEADING_NUMBER.match(text or "")
    if not m:
        return None
    if m.group(1).lstrip("0") != str(page_number).strip().lstrip("0"):
        return None
    return m.start(), m.end(), text[m.start():m.end()]


_SERIES_BAND = re.compile(
    r"^\s*(?:\d{1,4}\s+)?"
    r"(?:PATENT|CLOSE|FINE|CHARTER|LIBERATE|INQUISITIONS?)\s+ROLLS?\.?\s*"
    r"1[0-5]\d\d\.?\s*"
    r"\[\s*m\.\s*\d{1,3}[a-z]?\.?\s*\]\s*")


def series_band(text: str) -> "tuple[int, int, str] | None":
    """The OTHER running head: the series name, not the reign.

    `bands()` anchors on a reign in capitals -- "4 EDWARD I." -- which is the
    form the Calendar prints on most pages and the only one this file knew.
    Some volumes head the page with the SERIES instead, and /place/westminster
    opens several of its readings on one:

        20 PATENT ROLLS. 1217. [m. 14.] Rex Philippe Marci, vicecomiti
        Notingehamie, salutem...

    The page number, the series, the year and the membrane, and then the
    record. None of it is an act of the king and all of it was being read as
    the opening words.

    THE WHOLE BAND IS REQUIRED, not any part of it. `page_number` is NULL for
    every one of these, so the cross-check `leading_page` relies on is not
    available here and the pattern is carrying the proof by itself -- which is
    only safe if the pattern cannot match prose. A series name in capitals,
    followed by a four-digit year, followed by a bracketed membrane, is not a
    sentence in any language. Matching on "PATENT ROLLS" alone finds 110 and
    would be an inference; requiring the full band finds 64 and is a reading
    of what the page printed.
    """
    m = _SERIES_BAND.match(text or "")
    if not m or m.end() >= len(text or ""):
        return None                       # a band that IS the whole entry
    return m.start(), m.end(), text[m.start():m.end()]


def proposed_spans(conn: sqlite3.Connection,
                   seen: dict | None = None) -> list[tuple]:
    """Every span the rules propose against the corpus as it stands now.

    ONE PLACE THE RULES ARE RUN, and that is the point of the function
    existing at all. `propose` writes these into `entry_furniture` and
    `veto_no_longer_proposed` asks which of the table's rows are no longer
    among them; a second copy of the loop is how a table comes to disagree
    with itself about its own contents.

    Rows are (entry_slug, span_start, span_end, kind, span_text), which is
    the shape `entry_furniture` takes, with the row's own UNIQUE key --
    (entry_slug, span_start, span_end) -- as its first three fields.
    """
    if seen is None:
        seen = {}
    for k in ("entries", "spans", "head", "margin", "page", "series"):
        seen.setdefault(k, 0)

    pat = place_pattern(
        p[0] for p in conn.execute("SELECT canonical_name FROM locations"))
    places = {r[0]: r[1] for r in
              conn.execute("SELECT id, canonical_name FROM locations")}

    rows = []
    for r in conn.execute("SELECT slug, entry_text, location_id, page_number"
                          "  FROM entries WHERE entry_text IS NOT NULL"):
        t, touched = r["entry_text"], False
        # the one rule here that checks rather than infers
        lp = leading_page(t, r["page_number"])
        if lp:
            rows.append((r["slug"], lp[0], lp[1], "page", lp[2]))
            seen["page"] += 1
            touched = True
        sb = series_band(t)
        if sb:
            # KIND IS 'head', not 'series'. `entry_furniture` carries
            # CHECK (kind IN ('head','membrane','page','margin','year')), so
            # a new word is silently refused by INSERT OR IGNORE -- which is
            # exactly what happened on the first run of this rule: all 64
            # rows were discarded and the script still printed "64 series",
            # because it was counting what it meant to write. A series
            # running head IS a head, so no schema change is needed.
            rows.append((r["slug"], sb[0], sb[1], "head", sb[2]))
            seen["series"] = seen.get("series", 0) + 1
            touched = True
        for s0, e0, got in bands(t):
            rows.append((r["slug"], s0, e0, "head", got))
            seen["head"] += 1
            touched = True
        if pat is not None:
            for m in pat.finditer(t):
                rows.append((r["slug"], m.start("place"), m.end("place"),
                             "margin", m.group("place")))
                seen["margin"] += 1
                touched = True
        place = places.get(r["location_id"])
        if place:
            head = re.match(r"\s*" + re.escape(place) + r"\s*[.,]\s+(?=[A-Z0-9])", t)
            if head:
                rows.append((r["slug"], head.start(), head.end(), "margin",
                             t[head.start():head.end()]))
                seen["margin"] += 1
                touched = True
        seen["entries"] += touched
    return rows


def propose(conn: sqlite3.Connection) -> dict:
    """Record every span of furniture as a PROPOSAL. Nothing is rewritten.

    There was an `apply` here that rewrote `entries.entry_text`. It is gone
    on purpose. Rules of this kind are validated by sampling, sampling cannot
    say which hundred of twelve thousand heterogeneous readings it got wrong,
    and a reading is the one thing in this corpus that fidelity is owed to.
    The view suppresses a confirmed span; a curator disposes of a proposed
    one; nothing here touches the text.

    INSERT OR IGNORE, so a curator's verdict survives the next run -- and so
    this can only ever ADD. What it therefore cannot do is notice that a row
    already in the table is no longer proposed by anything; that is
    `veto_no_longer_proposed`, and the count is reported here so a run says
    whether there is any.
    """
    from etl.db import ensure_entry_furniture
    ensure_entry_furniture(conn)

    seen: dict = {}
    rows = proposed_spans(conn, seen)

    # COUNT WHAT LANDED, NOT WHAT WAS MEANT. The first run of the series rule
    # proposed 64 spans, `INSERT OR IGNORE` refused every one of them against
    # a CHECK constraint on `kind`, and this function returned 64 anyway. The
    # caller printed a success line for rows that do not exist. So the number
    # reported is now the difference the database actually shows.
    before = conn.execute("SELECT COUNT(*) FROM entry_furniture").fetchone()[0]
    conn.executemany(
        "INSERT OR IGNORE INTO entry_furniture"
        " (entry_slug, span_start, span_end, kind, span_text, status, decided_by)"
        " VALUES (?,?,?,?,?,'proposed','etl.pagefurniture')", rows)
    conn.commit()
    after = conn.execute("SELECT COUNT(*) FROM entry_furniture").fetchone()[0]
    seen["spans"] = len(rows)
    seen["written"] = after - before
    seen["already_there_or_refused"] = len(rows) - seen["written"]
    proposes = {r[:3] for r in rows}
    seen["no_longer_proposed"] = conn.execute(
        "SELECT COUNT(*) FROM entry_furniture WHERE status='proposed'"
    ).fetchone()[0] - sum(
        1 for r in conn.execute(
            "SELECT entry_slug, span_start, span_end FROM entry_furniture"
            " WHERE status='proposed'") if tuple(r) in proposes)
    return seen


def veto_no_longer_proposed(conn: sqlite3.Connection,
                            decided_by: str = "etl.pagefurniture") -> dict:
    """A span the rules no longer propose is marked vetoed, never deleted.

    WHY THIS HAD TO BE WRITTEN. `propose` only ever adds, which is right --
    a curator's verdict must survive the next run -- and the cost is that
    `entry_furniture` cannot notice its own verdict has changed. On
    2026-09-28 the re-OCR fold rewrote 779 readings; three of them carried
    a margin annotation whose splice the new reading does not have, and the
    rows sat at `status='proposed'` pointing at ordinary record words
    ('Avignon' at [57:64], now reading 'eanonry'). The same week the
    gazetteer's offices and compass points came off the margin rule, and
    232 spans that the site was already folding away in front of readers
    stopped being proposed by anything. Nothing said so in either case.
    This is decision 6 in the annotation layer, and it is closed the way
    `withdraw_no_longer_proposed` closed it in `scripts/reocr_fold.py`.

    THE ASYMMETRY IS DELIBERATE, and it is decision 5's. A veto only ever
    RESTORES words to the reading -- it can never hide one -- so it is the
    reversible direction and a machine may take it unattended. A CONFIRMED
    span is never touched however stale: a human said that span is
    furniture and only a human may unsay it. It is counted and reported
    instead, because a confirmed span the rule has dropped is precisely the
    row somebody needs to look at. Nothing is deleted, so every row stays
    as the record of what was once proposed and one UPDATE puts it back.
    """
    pat_names = [p[0] for p in
                 conn.execute("SELECT canonical_name FROM locations")]
    if place_pattern(pat_names) is None:
        # THE FAILURE THIS GUARD EXISTS TO PREVENT. An empty or unreadable
        # `locations` makes place_pattern return None, every margin
        # proposal then looks dropped, and a single unattended run would
        # veto the lot -- 5,116 correct annotations withdrawn because a
        # table failed to load. A check that saw nothing must not act.
        raise RuntimeError(
            "no gazetteer: `locations` yielded no usable place name, so"
            " every margin proposal would look dropped. Refusing to veto"
            " anything.")

    proposes = {r[:3] for r in proposed_spans(conn)}
    got = {"rows": 0, "still_proposed": 0, "vetoed": 0,
           "confirmed_but_stale": 0, "already_vetoed": 0}
    drop = []
    for r in conn.execute("SELECT id, entry_slug, span_start, span_end,"
                          " status FROM entry_furniture"):
        got["rows"] += 1
        live = (r[1], r[2], r[3]) in proposes
        if r[4] == "vetoed":
            got["already_vetoed"] += 1
        elif live:
            got["still_proposed"] += 1
        elif r[4] == "confirmed":
            got["confirmed_but_stale"] += 1
        else:
            drop.append((r[0],))
    conn.executemany(
        "UPDATE entry_furniture SET status='vetoed', decided_by=?,"
        " note='the rules no longer propose this span' WHERE id=?",
        [(decided_by, i[0]) for i in drop])
    conn.commit()
    got["vetoed"] = len(drop)
    return got


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/rolls.db")
    ap.add_argument("--limit", type=int, default=0,
                    help="only look at the first N entries")
    ap.add_argument("--sample", type=int, default=0,
                    help="print N before/after pairs and stop")
    ap.add_argument("--propose", action="store_true",
                    help="record the spans in entry_furniture (never edits text)")
    ap.add_argument("--veto-stale", action="store_true",
                    help="mark vetoed every PROPOSED span the rules no longer"
                         " propose (never deletes, never touches a confirmed"
                         " span, and can only restore words to a reading)")
    args = ap.parse_args(argv)

    conn = connect(args.db)
    conn.row_factory = sqlite3.Row

    if args.sample:
        shown = 0
        cols = {r[1] for r in conn.execute("PRAGMA table_info(entries)")}
        pg_col = "page_number" if "page_number" in cols else "NULL AS page_number"
        for r in conn.execute(f"SELECT slug, {pg_col}, entry_text FROM entries"
                              " WHERE entry_text IS NOT NULL"):
            cleaned, cut = strip(r["entry_text"])
            if not cut:
                continue
            print(f"\n{r['slug']}   printed p.{r['page_number']}")
            print(f"  cut   : {cut}")
            print(f"  before: {' '.join(r['entry_text'][:150].split())}")
            print(f"  after : {' '.join(cleaned[:150].split())}")
            shown += 1
            if shown >= args.sample:
                break
        return 0

    s = survey(conn, args.limit)
    print(f"  entries read                 : {s['entries']:,}")
    print(f"  carrying page furniture      : {s['with_band']:,}"
          f"  ({100 * s['with_band'] / max(1, s['entries']):.2f}%)")
    print(f"  characters that would go     : {s['chars_removed']:,}")
    print(f"  marginal places taken out    : {s.get('margin', 0):,}")
    print(f"  left with nothing but a band : {s['emptied']:,}"
          "   (reported, never deleted)")
    print("  checked against the stored page_number:")
    print(f"    band page == stored        : {s['page_same']:,}")
    print(f"    band page == stored + 1    : {s['page_plus1']:,}"
          "   (the entry ran onto the next page)")
    print(f"    neither                    : {s['page_other']:,}")
    print(f"    not comparable             : {s['page_none']:,}")
    if args.propose:
        got = propose(conn)
        # EVERY KIND, NOT THE TWO THAT EXISTED WHEN THIS WAS WRITTEN. The
        # line named head and margin only, so the 810 spans the page-number
        # rule proposed on its first run were reported as nothing at all --
        # the totals moved and the breakdown did not mention them.
        _bookkeeping = ("spans", "entries", "written",
                        "already_there_or_refused")
        kinds = ", ".join(f"{got[k]:,} {k}" for k in sorted(got)
                          if k not in _bookkeeping and got[k])
        print(f"\n  proposed {got['spans']:,} spans over {got['entries']:,} entries"
              f"   ({kinds})")
        print(f"  NEW ROWS ACTUALLY WRITTEN: {got.get('written', 0):,}"
              f"   (already there or refused: "
              f"{got.get('already_there_or_refused', 0):,})")
        # SAY IT EVEN THOUGH THIS RUN CANNOT FIX IT. INSERT OR IGNORE only
        # adds, so a row the rules have stopped proposing stays `proposed`
        # and the view goes on folding it away. Printing the count is what
        # turns an invisible stale layer into a visible one.
        stale = got.get("no_longer_proposed", 0)
        print(f"  proposed rows the rules NO LONGER propose: {stale:,}"
              + ("   (--veto-stale withdraws them)" if stale else ""))
        print("  nothing was rewritten; entry_text is untouched")
    if args.veto_stale:
        v = veto_no_longer_proposed(conn)
        print(f"\n  read {v['rows']:,} spans:"
              f" {v['still_proposed']:,} still proposed,"
              f" {v['already_vetoed']:,} already vetoed")
        print(f"  VETOED: {v['vetoed']:,}"
              "   (status only; the row and its text are kept)")
        if v["confirmed_but_stale"]:
            print(f"  left alone: {v['confirmed_but_stale']:,} CONFIRMED spans"
                  " the rules no longer propose -- a human confirmed those"
                  " and only a human may unsay it")
        print("  nothing was deleted; entry_text is untouched")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
