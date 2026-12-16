"""The standing rules, checked against the pages a reader actually gets.

WHY THIS FILE EXISTS

The owner, tonight: "but above all i want CLARITY" / "which you keep messing
up" / "what can you do to actually enforce this?" / "not just for joan (just 1
example) but more braodly on this project".

Promises have not worked. `scripts/complaints.py` did, because it holds their
complaints as live checks and a complaint is only closed when the live site
says so. This is the same idea for the standing rules: things that are true of
every page, not of one grievance.

THE FAILURE THIS IS MOSTLY FOR

Twice now a thing the owner LIKED was deleted, because their objection to
seeing one fact three times was read as an objection to the fact's picture:

    "and why did we get rid of the lifetime bar thing? i liked that. that was
     good. just not the other couple times we gave the same thing"

    "again i did actually like the timeline thing for families. you just made
     a worse version instead for some reason"

Nothing in this repository could notice that. Tests guard what the code does;
no test guarded what the site had. `KEPT` below is that guard: a register of
what the owner has said is good, each entry a live check. Removing one is now
a failing check rather than a silent regression, and the register is the first
place to look before "simplifying" a page.

A register is only honest if it can fail. Every check reports HOW MUCH IT SAW,
so a selector that has stopped matching says so instead of passing quietly:
this project has shipped a check that matched nothing and read as a pass.

    python3 -m scripts.houserules                    # against the live site
    python3 -m scripts.houserules --base http://127.0.0.1:8010
"""
from __future__ import annotations

import argparse
import collections
import re
import sys

from scripts.complaints import LIVE, SiteTooSlow, get


# ---------------------------------------------------------------- helpers

def _text(html: str) -> str:
    """Rendered words, scripts and styles removed."""
    body = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S | re.I)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body))


# What the ROLLS say, as against what this site says about them. An entry
# preview, an entry's text, a facsimile line: quoted medieval prose, printed
# because quoting it is the point of the site.
# `entry-link` and the `a` tag were added 2026-09-17, when the entry row
# started saying what happened instead of saying "Entry": the clerk's words
# moved from a <div class="snippet"> into the link text, and the moment they
# did, "one fact, printed once" reported "son of Hugh le Despenser printed 2
# times" on a page where both printings were inside two different writs. The
# class list has to follow the markup, or every rule here starts judging the
# rolls instead of the site.
_QUOTED = re.compile(
    r'<(p|div|blockquote|a)[^>]*class="[^"]*\b(?:result-snippet|entry-text|'
    r'entry-body|snippet|entry-link|facsimile-line|ocr-line)\b[^"]*"[^>]*>.*?</\1>',
    re.S | re.I)


def _our_words(html: str) -> str:
    """The site's own prose, with the quoted rolls taken out.

    Every rule here judges what WE wrote. Reading the quotations too turns the
    site's whole purpose into a violation: /person/laurence-de-hastynges was
    reported as printing "wife of Laurence de Hastynge" thirty times, and all
    thirty were the clerk's words inside entry previews ("Order to deliver to
    Agnes late the wife of Laurence de Hastynges, earl of Pembroke..."), which
    is a phrase that recurs across writs because the writs recur. Measured on
    that page: 11 of the 14 flagged pairs were in quoted text and 3 were ours.
    On /person/joan-de-sakeville it was 3 of 3 quoted, so the rule was
    reporting a duplicate that did not exist."""
    return _text(_QUOTED.sub(" ", html))


# Classes that contain the word "bar" and are not pictures of anything. The
# generous rule below matched `search-bar` on /families and `cmp-bar` on every
# family page, so the entry that guards the family timeline reported "kept" for
# a day while the timeline was not on the page at all -- a check passing over
# its own fault, which is the failure this register exists to stop.
_NOT_A_PICTURE = re.compile(
    r"\b(?:search-bar|nav-bar|navbar|toolbar|side-bar|sidebar|cmp-bar|"
    r"counts-bar|wip-banner|progress-bar|scroll-bar)\b", re.I)


def _drawn(html: str) -> int:
    """How many things on this page are DRAWN rather than written.

    An `<svg>`, a `<canvas>`, or an element whose class says it is a bar or a
    band. Generous about HOW a picture is built, because a redesign is free to
    change that -- but not so generous that a text input or a page banner
    counts as a drawing, which is what it did until 11 August."""
    classes = [c for c in re.findall(r'class="([^"]*\b(?:bar|band|track|'
                                     r'span-bar|seg|timebar)\b[^"]*)"', html, re.I)
               if not _NOT_A_PICTURE.search(c)]
    return (len(re.findall(r"<svg\b", html, re.I))
            + len(re.findall(r"<canvas\b", html, re.I))
            + len(classes))


# ------------------------------------------------- the register of what is good

# Each entry: the page, what the owner said, and what must still be true.
# `test` takes the page's HTML and returns None if the rule holds, or the
# reason it does not.
KEPT = [
    ("/person/hugh-le-despenser",
     "2026-08-10  'why did we get rid of the lifetime bar thing? i liked that'",
     lambda h: None if _drawn(h) else
     "the person page draws nothing: the lifetime bar is a list again"),

    # Superseded 2026-08-13: "for families the 'active' thing when sorting
    # should say a date? not sure why its a bar lol" -- the INDEX writes its
    # dates; the timeline lives on the family PAGE, checked below.
    ("/families",
     "2026-08-13  'the active thing when sorting should say a date'",
     lambda h: None if 'class="fam-years"' in h else
     "the families index lost its years column"),

    # "what happened to the image button? want to still be able to check image
    # against the OCR text if its bad but doesnt need to be like a super
    # obvious optin but should still be there" (2026-08-10).
    #
    # It had not been removed. It is on this entry as "Compare the scanned
    # page", already as quiet as they asked for. What they hit is the other
    # half of the corpus: 209,579 entries of 583,903 carry NO page_number and
    # no leaf, so there is nothing for the link to point at, and all 209,579
    # are `ia`-sourced. The link is right; the coverage is the work. Recording
    # the button here stops it being tidied away while that is fixed.
    ("/entry/close-ia_calendarofclo03grea-03051",
     "2026-08-10  'what happened to the image button? ... should still be there'",
     lambda h: None if "/facsimile/" in h else
     "an entry with a known page offers no way to see the scan"),

    # THE TIME BAR, removed once and asked back twice, which is the third time
    # this pattern has cost us a thing the owner liked. "we have so much
    # redundancy in these ways: like why filter by decade when we have the
    # little date thing?" was heard as "remove the filters", and the sweep
    # deleted the little date thing while KEEPING the decade and king chips
    # that were the redundancy. Then: "i said to KEEP the time bar line for
    # filtering and get rid of decades/king", and "i kind of dislike the need
    # to click tonsof buttons too --> maybe just simplify to a time bar?".
    #
    # Both halves are checked, because half of this was right: the bar is
    # here, AND it is the only filter, AND the way out is a pre-filled search.
    # SUPERSEDED 2026-09-17 by the cluster rail, and the supersession is
    # written here rather than in a commit message because this register is
    # the only place a removal has to argue with what the owner said.
    #
    # What they said then: "i said to KEEP the time bar line for filtering and
    # get rid of decades/king". What they said on 17 September, looking at the
    # rail that was proposed to replace it: "i still don't like the decades
    # rail. a decade doesn't say anything about how we group events", then
    # "sure. cluster by time is important. so early lifetime cluster maybe not
    # the same as late lifetime cluster" -- and then GO on a proposal whose
    # cut list reads "Drag timebar (2 inputs) -- replaced by the rail".
    #
    # SO THE REQUIREMENT IS UNCHANGED AND THE CONTROL IS NOT: the page must
    # still filter its entries by time, from a picture of where they fall,
    # without typing. That is what is checked.
    ("/person/hugh-le-despenser",
     "2026-08-11  'i said to KEEP the time bar line for filtering and get rid "
     "of decades/king'  (the control is the cluster rail from 2026-09-17)",
     lambda h: None if 'class="rail"' in h
     and re.search(r'class="rail-row[^"]*"[^>]*href="[^"]*date_from=\d{4}', h)
     else "the person page offers no way to narrow its entries by time"),

    ("/person/hugh-le-despenser",
     "2026-08-11  'simplify + clean up the filtering ... to just the timebar? "
     "(+ maybe with a link to filter more through search)'",
     lambda h: ("the chip runs the time bar replaced are back"
                if 'class="ways-in"' in h else
                None if "/search?" in h else
                "no way out to the search, so cutting the chips lost something")),

    # THE THIRD ROUND ON ONE CONTROL. The bar was deleted, asked back, rebuilt
    # as a decade plot over two From/To boxes, and asked back again -- because
    # "time bar" was relayed as the words and not as the thing. In the owner's
    # own words the thing is a range you DRAG:
    #
    #   "i wanted the timeline thing with the dots you could move and decide
    #    your interval NOT a write-in"
    #
    # A picture of the years with a form underneath satisfies every check that
    # asks whether a time filter is present, which is why two rebuilds passed.
    # This one asks what KIND of control it is, so a fourth round cannot ship.
    # THE FOURTH ROUND, and this time the control changed on purpose. The
    # objection in the owner's words was to a WRITE-IN: "i wanted the timeline
    # thing with the dots you could move and decide your interval NOT a
    # write-in". The cluster rail is not a write-in either -- it is a set of
    # windows the entries themselves define, each one a link -- so the thing
    # that was actually rejected is what this now checks for.
    #
    # THE LOSS IS REAL AND IT IS RECORDED: an ARBITRARY range can no longer be
    # set here. It is set in the search, which the tab row links. If that
    # turns out to matter, this entry is where the argument starts.
    ("/person/hugh-le-despenser",
     "2026-08-11  'i wanted the timeline thing with the dots you could move "
     "and decide your interval NOT a write-in'  (windows you click, 2026-09-17)",
     lambda h: a_window_you_click_and_not_a_write_in(h)),

    # THE LIFE TIMELINE, for a person nobody has flagged and the rolls anchor
    # at neither end -- which is most of them. Joan de Mortuo Mari: 116
    # entries across 129 years, a warning about that span, and no picture of
    # it; her years were WRITTEN and nothing was drawn.
    # Matched on the class PREFIX, not on `class="lifebar"` exactly. The exact
    # form broke the day the strip gained a modifier (`lifebar lifebar-dense`)
    # and reported this timeline missing from a page that was drawing thirty
    # marks -- a check inventing a fault, which is as bad as one passing over
    # a real one and is the same brittleness that had `_drawn` matching a
    # search box.
    ("/person/joan-de-mortuo-mari",
     "2026-08-11  'i wanted a little life timeline like the family ones we "
     "used to have for the individuals!!! NOT just writing out the year'",
     # The drawing is the cluster rail now (the lifebar strip it checked for
     # was superseded 2026-08-14 by the pinned timebar, and that by the rail
     # on 2026-09-17). Still one timeline for the whole page, still drawn.
     lambda h: None if 'class="rail-track"' in h and 'class="rail-tick"' in h
     else "this person's years are written out and not drawn"),

    # "and always make sure there's a way for people to flag stuff". The
    # connections map was one of the pages with no way at all: a reader could
    # see a wrong link between two people and had nowhere to say so.
    ("/person/hugh-le-despenser/connections",
     "2026-08-11  'and always make sure there's a way for people to flag stuff'",
     lambda h: None if 'class="flag-form"' in h else
     "the connections map offers no way to report what it draws"),

    # THE FAMILY TIMELINE, which is where the owner first saw this and liked
    # it. The /families entry above guards the INDEX; nothing guarded a family
    # page, and the timeline sat removed through three rounds of asking for it
    # back -- "and we still didn't bring back the timelines on the family
    # pages!". One bar per member on one shared axis, drawn by the same macro
    # as the person page's, so this asks for the drawing BY NAME rather than
    # for anything bar-shaped.
    # The roster became ONE SORTABLE TABLE on 2026-09-17 -- the page listed the
    # same people twice in two groupings and only one could stay -- and the
    # member strips came with it, as a column. Same requirement, same shared
    # axis, asked of the markup that now carries it.
    ("/family/despnsr",
     "2026-08-11  'and we still didn't bring back the timelines on the family "
     "pages!'",
     lambda h: (None if 'class="fam-table"' in h and 'class="fam-strip"' in h
                and 'class="rail-tick"' in h else
                "the family page draws no timeline for its members")),

    # THE PERSON TIMELINE, large and clickable. "when we do the timeline i want
    # it large and clickable (so you can see the different birth/death etc
    # events)" and "just generally ugly --> i want to be able to click+hover".
    # It was a 9px strip of 3px ticks, every one of them aria-hidden and out of
    # the tab order, so the events were mouse-only and anonymous.
    # ON /connections FROM 2026-09-17. The life chart -- "Dated facts about
    # this person", one row per marriage, death bound and office -- was the
    # largest block on the profile and every row on it is a RELATIONSHIP, so
    # it moved to the page about relationships. Nothing was cut; the page it
    # is asked of changed.
    ("/person/hugh-le-despenser/connections",
     "2026-08-11  'i want it large and clickable (so you can see the different "
     "birth/death etc events)'",
     lambda h: a_timeline_you_can_click(h)),

    # THE PLOT BEHIND THE HANDLES IS THE ENTRIES, not a decade histogram. A
    # decade column draws a boundary the rolls do not have and hides where
    # inside its ten years the entries fall; the owner read it as clutter and
    # said what they wanted instead, which is denser and more honest at once.
    # THE ENTRY MARKS, ON THE TIMELINE ITSELF. "i want to see the entry marks
    # on the timelines!" -- the ticks were dropped because each was a 1.5px
    # link where WCAG asks 24px, which is an argument against making one a
    # CLICK TARGET and not against drawing it. Drawn as ink, one hairline per
    # year, with the row carrying the label and the click.
    #
    # Only the person page is asked here. The family page's ink needs a
    # per-member query in app.py, which a running rebuild forbids restarting
    # for; it is covered by web/tests/test_families_page.py until then and
    # belongs in this register the moment the service comes back.
    ("/person/hugh-le-despenser",
     "2026-08-11  'i want to see the entry marks on the timelines!'",
     lambda h: entry_marks_on_the_timeline(h)),

    # The family page's ink, which this register said belonged here "the
    # moment the service comes back". It is back, and it is a column of the
    # one members table.
    ("/family/despnsr",
     "2026-08-11  'i want to see the entry marks on the timelines!'",
     lambda h: (None if len(re.findall(r'class="fam-strip"', h)) and
                len(re.findall(r'class="rail-tick"', h)) > 5 else
                "the member rows draw a name and a number and no entries")),

    # NOT BLUE, and the timeline is the way into the entries.
    ("/person/hugh-le-despenser",
     "2026-08-12  'can we make it not blue? why do we have a blue overlay on "
     "the people pages?' + 'i also want the ability to click on an entry on "
     "hover from the timeline / maybe have it highlighted below'",
     lambda h: the_timeline_indexes_the_entries(h)),

    ("/person/hugh-le-despenser",
     "2026-08-11  'get rid of the weird decade bar things?? i'd rather just "
     "have lines for the entries so i could see how thick it was'",
     lambda h: ("the decade bar chart is back behind the handles"
                if 'class="timebar-col"' in h else
                None if 'class="rail-tick"' in h else
                "the time filter draws no entries at all, so a reader cannot "
                "see where the record is before choosing")),
]


def the_timeline_indexes_the_entries(html: str):
    """The timeline is not blue, and it can find the entries below it.

    THE BLUE was `var(--link)` on the parent and child event kinds, which
    painted 38 of Hugh le Despenser's 55 rows in the colour this site uses to
    mean "you can click this".

    THE COUPLING is server-rendered: every mark carries `data-year` and every
    entry row carries `data-year`, so the picture can index the list without
    fetching anything, and the page is unchanged with script switched off.
    """
    if re.search(r'class="lifemark[^"]*"[^>]*var\(--link\)', html):
        return "the timeline is painting events in the link blue again"
    # The rail draws one tick per year and every entry row carries its year,
    # so the picture and the list are indexed by the same key. From
    # 2026-09-17 the rail also does the harder half in the markup itself: a
    # row IS a link to the entries of that cluster, so the coupling survives
    # with script switched off, which hover never did.
    if not re.search(r'class="rail-row[^"]*"[^>]*href="[^"]*date_from=\d{4}', html):
        return "the timeline strip is not a way into the entries below it"
    rows = len(re.findall(r'<li class="entry-row" data-year="\d{4}"', html))
    if not rows:
        return ("the entries carry no year, so the timeline can light "
                "nothing below it")
    return None


def entry_marks_on_the_timeline(html: str):
    """The timeline strip carries the entries, and they are not click targets.

    Both halves are checked, because both were asked for: the marks must be
    THERE (they were dropped once), and they must not be links (that is why
    they were dropped -- 1.5px where WCAG asks for 24). On the cluster rail
    the ROW is the link and the whole row is the target, so the marks sit
    inside a link without being one."""
    tracks = re.findall(r'<span class="rail-track".*?</span>\s*<span class="rail-n"',
                        html, re.S)
    if not tracks:
        return "the person page draws no timeline strip at all"
    ink = sum(len(re.findall(r'class="rail-tick"', t)) for t in tracks)
    if not ink:
        return ("the timeline strip shows only a band, so a reader cannot see "
                "where the entries fall or where they stop")
    if any("<a" in t for t in tracks):
        return ("the entry marks are links again: each is about 2px wide "
                "and WCAG asks for 24px, so the ROW carries the click")
    return None


def a_timeline_you_can_click(html: str):
    """Events on the life chart are named, typed and reachable.

    MATCHED ON THE WHOLE TAG, never on the order of its attributes. This asked
    for `href` immediately after the class and reported "55 of 55 events go
    nowhere" the day a `data-year` was added between them -- every link
    present, every one of them followed, and the check inventing a fault.

    That is the third time a rule here has broken on markup that changed
    around it rather than on the thing it guards (`_drawn` counting a search
    box, `class="lifebar"` exactly). A check that fails when nothing is wrong
    gets switched off, and takes the honest checks with it.
    """
    rows = re.findall(r'<a\b[^>]*class="lifemark-row"[^>]*data-kind="(\w+)"[^>]*>', html)
    if not rows:
        return "the person page draws no life chart with events on it"
    linked = sum(1 for tag in re.findall(r'<a\b[^>]*class="lifemark-row[^>]*>', html)
                 if 'href="' in tag)
    if linked < len(rows):
        return (f"{len(rows) - linked} of {len(rows)} events on the timeline "
                "go nowhere")
    if len(set(rows)) < 2:
        return (f"every event is drawn as the same kind ({rows[0]}), so the "
                "chart cannot show a death from a marriage")
    # named in words, so no legend has to be memorised
    if not re.search(r'<span class="lifemark-when">\s*\S', html):
        return "the events are drawn but not named, so the chart needs a legend"
    return None


# ---------------------------------------------------- what KIND of control

def _time_filter(html: str) -> str:
    """The one filter on a list of entries, as markup."""
    m = re.search(r'<nav class="rail".*?</nav>', html, re.S)
    return m.group(0) if m else ""


def a_window_you_click_and_not_a_write_in(html: str):
    """The year filter is a picture you act on, never a pair of boxes.

    THE REJECTED THING IS THE WRITE-IN. Two rebuilds shipped a drawn plot with
    typed From/To fields underneath and passed every check that asked whether
    a time filter was present, so this asks what KIND of control it is. What
    changed on 2026-09-17 is only the gesture: the windows are the clusters
    the entries themselves make, and each is a link. Both spellings satisfy
    the owner's sentence; a text box satisfies neither.
    """
    rail = _time_filter(html)
    if not rail:
        return "the person page offers no time filter at all"
    typed = [t for t in re.findall(r"<input\b[^>]*>", rail)
             if re.search(r'type="(?:text|number|search)"', t)
             and re.search(r'name="date_(?:from|to)"', t)]
    if typed:
        return ("the year range is a write-in again: " + typed[0][:80])
    windows = re.findall(r'href="[^"]*date_from=(\d{4})&amp;date_to=(\d{4})', rail)
    if len(windows) < 2:
        return (f"{len(windows)} year windows to choose from; a filter with "
                "one setting is not a filter")
    if not re.search(r'class="rail-tick"', rail):
        return ("the windows are written out and not drawn, so a reader "
                "cannot see where the record is before choosing")
    return None


# RETIRED 2026-09-17 with the control it guarded. `a_drag_and_not_a_write_in`
# asked for two `type="range"` inputs; the year filter is the cluster rail
# now, and `a_window_you_click_and_not_a_write_in` above carries the half of
# this that was the actual requirement -- not a text box.


# --------------------------------------------------------- the standing rules

# The three words this site is allowed to use about how sure it is. Anything
# else is a fourth level a reader has to learn. A concurrent sweep found
# "Roles in transactions (low confidence)" shipped on the person page, which
# is exactly the drift this catches.
CONFIDENCE_WORDS = ("exact", "inferred", "uncertain")
FOURTH_WORDS = ("low confidence", "high confidence", "medium confidence",
                "probable", "possible match", "likely", "confidence:")

# A sentence that would still be true if deleted. The owner's example:
# "the editors state the relationship" -- "about the most unhelpful thing ever
# to say". A caption earns its line by adding a fact, a number or a way in.
EMPTY_SENTENCES = (
    "the editors state the relationship",
    "this is what the editors say",
    "as recorded",
    "based on the data",
)


def one_type_scale(html: str) -> list:
    """How many type sizes does this page ask a reader to distinguish?

    Measured, not guessed. Asked of the stylesheet and the templates on
    2026-08-10, before any of this was tidied:

        font-size    46 distinct in site.css, 15 more inline in templates
                     across 183 uses
        color        26 distinct
        line-height   8 distinct
        font-weight   4 distinct

    The owner, on one list of sixteen spellings: "each line has like different
    font/size (why??) we want everything always to look nice and be smart".
    Four weights is a system. Fifty sizes is an accident, and it is visible as
    exactly the raggedness they are pointing at.

    This counts INLINE sizes only, because those are the ones a page carries
    itself and the ones that accumulate without anyone deciding. The
    stylesheet's scale is a separate, deliberate thing; a page that reaches
    past it is the defect."""
    # A token IS the scale, so reaching for one is not reaching past it.
    # This rule was written when the sizes were raw (.85rem, .78rem, 46 of
    # them in the stylesheet); once the scale existed as `var(--t-sm)` and
    # friends, the same count started flagging the CURE. Five findings on the
    # first run after the fix landed were all tokens. A rule that penalises
    # the repair is worse than no rule, because it is the kind that gets
    # switched off and takes the honest rules with it.
    sizes = collections.Counter(
        v for v in (m.group(1).strip() for m in re.finditer(
            r"font-size\s*:\s*([^;\"'}]+)", html))
        if not v.startswith("var(--"))
    if not sizes:
        return []
    if len(sizes) <= INLINE_SIZE_BUDGET:
        return []
    return [f"{len(sizes)} distinct inline font-sizes on one page "
            f"({', '.join(f'{v} x{n}' for v, n in sizes.most_common(6))})"]


# A page may reach past the stylesheet's scale this many times before it is
# an accident rather than an exception. Set at the smallest number that is not
# zero: one deliberate departure is a decision, several are drift. Raising it
# is a decision someone has to make in this file, in the open.
INLINE_SIZE_BUDGET = 1


def only_three_words_for_doubt(html: str) -> list:
    """No fourth level of confidence, and no number standing in for one."""
    text = _our_words(html).lower()
    found = [w for w in FOURTH_WORDS if w in text]
    # A bare probability reaching the reader is the same fault wearing a
    # number: person_relationships.confidence is a float (0.7, 0.65).
    if re.search(r"\bconfidence\b[^.]{0,20}\b0\.\d+", text):
        found.append("a raw confidence number")
    return [f"a fourth word for doubt: {w!r}" for w in found]


def no_sentence_that_says_nothing(html: str) -> list:
    """A caption that would still be true if deleted should be deleted."""
    text = _our_words(html).lower()
    return [f"a sentence that adds nothing: {s!r}"
            for s in EMPTY_SENTENCES if s in text]


def one_fact_is_printed_once(html: str) -> list:
    """The same relationship, printed several times on one record.

    Joan de Sakeville's page printed her one marriage to Andrew de Saukevill
    four times: as a lifetime band, under "death", under "marriage", and bare.
    The owner: "why is joan coded as 'wife of andrew de saulville' twice? ...
    isn't it andrew's death? not herS?"

    The cause is in the data, not the template: `person_relationships` holds
    ONE ROW PER ENTRY, so thirteen writs saying "late the wife of Andrew" make
    thirteen rows. 36,788 pairs have two rows, 5,448 have three, 5,186 have
    four, with a tail past eight, so this is every busy record.

    This counts how often one person's name is printed with a relationship
    word beside it. Twice is a duplicate, not a nuance."""
    text = _our_words(html)
    # "wife of Andrew de Saukevill", "husband Andrew de Sackville", ...
    pairs = collections.Counter(
        (m.group(1).lower(), re.sub(r"\W+", "", m.group(2)).lower()[:18])
        for m in re.finditer(
            r"\b(wife|husband|son|daughter|father|mother|brother|sister|"
            r"widow|kinsman)\s+(?:of\s+)?([A-Z][\w']+(?:\s+[a-z]{1,3})?"
            r"\s+[A-Z][\w']+)", text))
    over = [(r, n, c) for (r, n), c in pairs.items() if c > 1]
    return [f"{r} of {n} printed {c} times on one page"
            for r, n, c in sorted(over, key=lambda x: -x[2])[:5]]


def a_sentence_written_for_many_must_survive_one(html: str) -> list:
    """Prose that reads well at 49 and is absurd at 1.

    The owner, on a person with a single index citation:

        "How the editors indexed this name
         The volume editors' own General Indexes: 1 citation across 1 volume,
         under 1 spelling. They call this person gift to. No volume's index
         separates two men of this name.
         All 1 citation, volume by volume ->"
        "SO MUCH RANDOM TEXT THAT DOESN'T MAKE SENSE!!!!!!"

    Every clause is correct and the paragraph is gibberish. "1 citation across
    1 volume, under 1 spelling" counts to one three times; "No volume's index
    separates two men of this name" answers a question nobody could ask of a
    single citation; "All 1 citation" is a plural construction with a singular
    in it. The same block reads properly at 49 citations across 8 volumes,
    which is why it shipped.

    The rule: a sentence generated from counts must be written for its
    SMALLEST case, or not printed at that size. This is the degenerate-case
    check the templates never had, and it is cheaper to enforce here than to
    trust every future author to think of n=1.

    They also want both audiences at once: "really need this to be intuitive
    for your average genealogy mom and useful for academics at the samet ime".
    A paragraph that counts to one three times serves neither."""
    text = _our_words(html)
    bad = []
    if re.search(r"\b1 citation across 1 volume", text):
        bad.append("'1 citation across 1 volume, under 1 spelling'")
    if re.search(r"\bAll 1 \w+,", text):
        bad.append("'All 1 <thing>,' a plural frame around a singular")
    # A claim about telling two people apart, printed where there is one.
    if ("separates two men" in text or "separates two people" in text) \
            and re.search(r"\b1 citation\b", text):
        bad.append("'separates two men of this name' on a single citation")
    return [f"prose that only works in the plural: {b}" for b in bad]


# An index "description" is meant to be how the editors identified a person:
# "son of John de, earl of Pembroke". These are fragments of the surrounding
# index entry that were captured instead, and they read as nonsense after
# "They call this person".
NOT_A_DESCRIPTION = ("gift to", "grant to", "licence to", "pardon to",
                     "writ to", "order to", "see also", "and others")


def a_description_describes_somebody(html: str) -> list:
    """"They call this person gift to." is not a description of a person."""
    m = re.search(r"They call this person ([^.]{1,60})\.", _text(html))
    if not m:
        return []
    said = m.group(1).strip().lower()
    if said in NOT_A_DESCRIPTION or re.fullmatch(r"[a-z]+ (to|of|in|by)", said):
        return [f"an index fragment served as a description: {said!r}"]
    return []


# An assertion about one entity, made out of numbers: "3 times, 1318",
# "named here 12 times", "47 entries". The trailing year (or year range) is
# swallowed deliberately, so the whole claim has to be reachable, not just the
# count at the front of it.
_COUNT_CLAIM = re.compile(
    r"\b\d[\d,]*\s+(?:times?|mentions?|entries|entry)"
    r"(?:\s*,\s*\d{3,4}(?:\s*(?:to|–|-)\s*\d{3,4})?)?", re.I)

# A link into THIS site: href="/entry/...", "/search?...", "/person/...".
# An href to somewhere else is an outside authority, not the record the claim
# was read from, which is the whole of what went wrong on the place page: the
# only link on the row was a Victoria County History volume.
_OWN_LINK = re.compile(r"""<a\b[^>]*\bhref\s*=\s*["']/(?!/)""", re.I)


_LI_EDGE = re.compile(r"<li\b|</li\s*>", re.I)


def _list_items(html: str) -> list:
    """Every <li> on the page, as raw markup, each one WHOLE.

    Depth-counted rather than matched with a non-greedy <li>...</li>, which
    closes on the first </li> it meets and so hands back a truncated row the
    moment anything nests inside it.

    An item KEEPS what nests inside it, and that is the point rather than an
    accident. A row that holds its evidence behind a fold -- the roles rows on
    the person page put their entries inside a <details> -- has offered the
    reader a way in, and a check that cannot see into the fold reports a dead
    end that is not there. Four of this rule's first nine findings were exactly
    that. Nested items are still examined in their own right, because each
    <li> opens a chunk of its own, so nothing hides inside a parent that
    happens to carry one link."""
    out = []
    for m in re.finditer(r"<li\b", html, re.I):
        depth, pos, end = 0, m.start(), len(html)
        for e in _LI_EDGE.finditer(html, pos):
            depth += 1 if e.group(0).lower().startswith("<li") else -1
            if depth == 0:
                end = e.start()
                break
        out.append(html[pos:end])
    return out


def every_count_reaches_its_entries(html: str) -> list:
    """A row that counts something must offer a way to what it counted.

    The owner, reading a place page (2026-08-11):

        "Religious houses (named in the rolls here)
         Westderham abbey
         abbey house: exact 3 times, 1318
         --> we always need a source"

    That is three assertions -- a kind, a count and a year -- and a reader
    could reach none of the three entries behind them. The row did carry one
    link, to a Victoria County History volume, which is somebody else's book:
    an outside authority is not the record we read the number off.

    "we always need a source" is a general statement, not a note about one
    block, which is why it is a standing rule.

    WHAT IS ASKED, and what deliberately is not. The site's own convention is
    stronger than this check: `macros.roster_count` and `macros.life_count`
    make the COUNT ITSELF the link, so a row never carries a second label
    sending a reader to the same place, and that is how new work should be
    written. But a row whose NAME is the link and whose count sits beside it,
    pointing at the same record, is not the fault the owner found -- the front
    page's reigns are written that way and have never been the complaint. So
    what is enforced is the floor: a row that states a number must contain at
    least one link into this site. A row with none of them is a dead end, and
    a dead end is what "we always need a source" is about.

    Scoped to <li>, because a list item is where a page makes a claim about
    ONE thing. A running sentence ("577,718 entries from 8 printed record
    series") is a summary of the corpus with no single entity to link to."""
    html = _QUOTED.sub(" ", html)
    bad = []
    for item in _list_items(html):
        if _OWN_LINK.search(item):
            continue
        for m in _COUNT_CLAIM.finditer(_text(item)):
            bad.append(m.group(0).strip())
    # Deduplicated: one broken convention repeated down a list of forty houses
    # is one thing to fix, and forty lines of report would hide every other
    # rule under it.
    seen = list(dict.fromkeys(bad))
    return [f"a count with no way to the entries behind it: {c!r}"
            for c in seen[:5]]


# Every name this site has called its report form. "and always make sure
# there's a way for people to flag stuff" is a request for ONE way, findable
# because it is always called the same thing and always in the same place; six
# names for it is six things a reader has to recognise. Found on 11 August:
# "Flag a data issue" on the entry page, "Tell us about an error" twice on the
# place page, "Tell us →" on the titles index pointing at /about instead of at
# the form, "Report an issue" in the footer, and the help page still telling a
# reader to look for a heading no page had used for weeks.
OTHER_NAMES_FOR_REPORTING = (
    "flag a data issue", "tell us about an error", "report an issue",
    "spotted an error", "flag an issue", "tell us →",
)


def one_wording_for_reporting(html: str) -> list:
    """One name for the report form, everywhere."""
    text = _our_words(html).lower()
    return [f"a second name for the report form: {w!r}"
            for w in OTHER_NAMES_FOR_REPORTING if w in text]


def no_template_punctuation(html: str) -> list:
    """A brace in our own words is a template's, printed to a reader.

    /about, /coverage and /help each printed a lone `{` from 2 September to 1
    November 2026, and the owner found them, not a check. `<code>` is left
    out because /about quotes `GET /api/entry/{slug}` on purpose. The
    templates themselves are read by
    web/tests/test_no_template_punctuation_reaches_a_reader.py; this asks the
    same of what is actually being served."""
    body = re.sub(r"<(code|pre)\b.*?</\1>", " ", html, flags=re.S | re.I)
    words = _our_words(body)
    return [repr(words[max(0, m.start() - 30):m.end() + 30])
            for m in re.finditer(r"[{}]|%\}", words)]


def a_comma_not_an_interpunct(html: str) -> list:
    """DESIGN-RULES §19, 2026-09-09: "A comma. The interpunct survives only in
    the kicker", and the page <title>. The templates are read by
    web/tests/test_one_page_head.py; this reads what reaches a page, which is
    also what Python and JavaScript built."""
    body = re.sub(r"<head\b.*?</head>", " ", html, flags=re.S | re.I)
    body = re.sub(r'<(div|span)[^>]*class="kicker"[^>]*>.*?</\1>', " ", body,
                  flags=re.S | re.I)
    words = _our_words(body)
    return [repr(words[max(0, m.start() - 30):m.end() + 30])
            for m in re.finditer("\u00b7", words)]


RULES = [
    ("one type scale", one_type_scale),
    ("one wording for reporting", one_wording_for_reporting),
    ("every count reaches its entries", every_count_reaches_its_entries),
    ("written for one, not only for many",
     a_sentence_written_for_many_must_survive_one),
    ("a description describes somebody", a_description_describes_somebody),
    ("three words for doubt, no fourth", only_three_words_for_doubt),
    ("no sentence that says nothing", no_sentence_that_says_nothing),
    ("one fact, printed once", one_fact_is_printed_once),
]

# The pages the standing rules are asked of. A reader's route through the
# site, not a sample: the record they land on, a woman named through a
# husband, a pooled record, a place, a family, and the front door.
PAGES = ("/person/joan-de-sakeville", "/person/hugh-le-despenser",
         "/person/laurence-de-hastynges", "/place/westminster",
         "/family/despnsr", "/")


# Pages made only of the site's own words, so anything odd on them is ours.
# A separate list, not more of PAGES: the rules above were written for pages
# with records on them, and a page of prose has no entry count to reach.
OUR_PROSE = ("/about", "/coverage", "/help", "/cite", "/privacy", "/browse")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="houserules", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default=LIVE)
    args = ap.parse_args(argv)

    bad = slow = 0
    print("What the owner asked to keep")
    for path, said, test in KEPT:
        try:
            why = test(get(args.base, path))
        except SiteTooSlow as exc:
            print(f"  [SLOW ] {path}  {exc}")
            slow += 1
            continue
        print(f"  [{'kept ' if not why else 'GONE '}] {path}  {said}")
        if why:
            print(f"           {why}")
            bad += 1

    print("\nThe standing rules")
    for path in PAGES:
        try:
            html = get(args.base, path)
        except SiteTooSlow as exc:
            print(f"  [SLOW ] {path}  {exc}")
            slow += 1
            continue
        found = [(name, f) for name, rule in RULES for f in rule(html)]
        print(f"  [{'ok   ' if not found else 'BROKE'}] {path}"
              f"  ({len(html):,} bytes read)")
        for name, f in found[:6]:
            print(f"           {name}: {f}")
        bad += len(found)

    print("\nThe site's own words")
    for path in OUR_PROSE:
        try:
            html = get(args.base, path)
        except SiteTooSlow as exc:
            print(f"  [SLOW ] {path}  {exc}")
            slow += 1
            continue
        found = no_template_punctuation(html) + a_comma_not_an_interpunct(html)
        print(f"  [{'ok   ' if not found else 'BROKE'}] {path}"
              f"  ({len(html):,} bytes read)")
        for f in found[:6]:
            print(f"           punctuation: {f}")
        bad += len(found)

    print(f"\n{bad} broken rule{'' if bad == 1 else 's'} on {args.base}"
          + (f"; {slow} page(s) did not answer, which is not a verdict"
             if slow else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
