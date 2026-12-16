"""Every complaint the owner has made, checked against the site they see.

WHY THIS EXISTS

Going back over this project's failures, they are not separate mistakes. They
are one mistake repeated:

    written                     what I checked        what the owner saw
    parse_latin                 tests pass            nothing routed to it
    shared reign vocabulary     unit test green       wrong build path
    restore_compound_surnames   surname column right  display_name still wrong
    a 577k-entry corpus         queried it locally    a two-day-old file served

Each time the code was correct and the artifact was not, and those are
different objects. The purest case is the third: a query showed
surname='Mortuo Mari' and it was reported fixed, but the owner reads
display_name, which still said "Roger de Mortuo". Verifying my own edit is not
verifying their complaint.

So a complaint is not closed by a passing unit test. It is closed by a check
that fetches the live site over HTTP and asserts on the bytes that reach a
browser. That is what this file is. If a complaint is not in here, it is not
fixed, whatever the commit log says.

NOT A LIST OF SPECIAL CASES

The owner has asked repeatedly not to hardcode. Their complaints are
necessarily specific ("the Mortuo thing"), but the *check* is not: each one is
written as the general rule the complaint is an instance of, and derives its
vocabulary from the corpus rather than restating it. The Mortuo check knows no
Latin; it asks etl.latinheads which heads the corpus itself shows to be
compound, and then rejects any name truncated to one. Fixing Mortuo by hand
would leave Sancto, Bello, Alta and the rest broken; this way they are all one
rule, and the rule improves on its own as more volumes are OCR'd.

    python3 scripts/complaints.py                 # against the live site
    python3 scripts/complaints.py --base http://127.0.0.1:8010
    python3 scripts/complaints.py --quiet         # exit code only
"""
from __future__ import annotations

import argparse
import collections
import html
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from etl import net                                               # noqa: E402

LIVE = "https://readingtherolls.com"
# Long enough for a cold worker to load a five-gigabyte corpus, short enough
# that a hung service fails the run instead of hanging it.
TIMEOUT = 45


# ---------------------------------------------------------------- fetching

class SiteTooSlow(Exception):
    """The site did not answer, so this run learned nothing about the page.

    Distinct from a failed check on purpose. "Not fixed" and "could not look"
    are different states, and reporting the second as the first is how a busy
    afternoon turns into a list of complaints that were never reopened."""


#: What the EDGE says when it answers instead of the site. A Cloudflare
#: interstitial or block page is well over the 500-byte floor `arrived`
#: uses, so every check downstream read it as a page that rendered and
#: happened to contain nothing about the complaint.
#:
#: Measured 2026-09-26, and it was self-inflicted: the managed challenge put
#: on /search that night to stop a 20,000-request-an-hour scrape turned FOUR
#: complaints from fixed to OPEN in this file's own output ("403
#: /search?advanced=1", "no <main>, so this check read nothing"). The site
#: was right and the checker could not see it. Scored against the origin
#: through an ssh tunnel the same run read 42/45 where the edge read 38/45.
#:
#: This is exactly the distinction SiteTooSlow was written for, arriving by
#: a door it did not know about.
_EDGE_WALL = re.compile(
    r"Just a moment|Checking your browser|cf-browser-verification"
    r"|Attention Required!|cf-challenge|Enable JavaScript and cookies",
    re.I)


def _is_edge_wall(body: str) -> bool:
    """The edge answered and the site did not.

    Requires the absence of <main> as well as the marker, so a page that
    merely MENTIONS Cloudflare (the about page, a note about the scrape)
    is not mistaken for a block.
    """
    return bool(_EDGE_WALL.search(body)) and "<main" not in body


def _fetch(base: str, path: str) -> tuple[str, str]:
    """One request: the body, and the status code curl reports for it.

    "000" when curl could not ask at all, which `get` below waits out rather
    than reads: an empty body from a timeout looks to every check in this
    file exactly like a page that rendered and contained nothing."""
    r = net.curl_response(base.rstrip("/") + path, timeout=TIMEOUT,
                          ua=net.user_agent("selfcheck"))
    return r.body, (f"{r.status:03d}" if r.status else "000")


def get(base: str, path: str) -> str:
    """A page as a browser would receive it.

    curl rather than urllib because this project already reaches the network
    that way everywhere else (etl.net), and because Python's SSL stack has
    failed on this machine before.

    A 429 is waited out rather than read. The heavy pages (a family, a network,
    the itinerary) share a per-IP bucket of twenty a minute, and this file opens
    forty family pages in one check: without this, a run reports the site
    broken when the only thing wrong is the speed of the checker, which is the
    worst kind of false alarm because it looks exactly like a real one. The
    wait comes from the site's own setting, so raising the limit shortens the
    run by itself.
    """
    for attempt in range(3):
        body, code = _fetch(base, path)
        # curl reports 000 when --max-time runs out. An empty body then looks
        # to every check below exactly like a page that rendered and contained
        # nothing, and the check duly reports the complaint OPEN. That happened:
        # a run marked three front-page example searches as finding nothing
        # while all three were in fact returning 1,374, 165 and 298 entries,
        # and marked /families and /people/connections broken, on a day the
        # site was answering under a crawl of 14.4 requests a second. Silence
        # is not an answer, and a checker that cannot tell the two apart says
        # the site is wrong whenever the site is merely busy.
        if code == "000":
            time.sleep(5 * (attempt + 1))
            continue
        if code != "429":
            if _is_edge_wall(body):
                raise SiteTooSlow(
                    f"{path} was answered by the edge, not the site"
                    f" ({code}): a challenge or block page. The site may be"
                    " perfectly correct and this run cannot tell. Score"
                    " through the origin instead:\n"
                    "    ssh -f -N -L 8013:127.0.0.1:8010 user@your-server\n"
                    "    python3 scripts/complaints.py --base"
                    " http://127.0.0.1:8013")
            return body
        time.sleep(_rate_window() + 1)
    if code == "000":
        raise SiteTooSlow(f"{path} did not answer in {TIMEOUT}s, three times")
    return body


def _rate_window() -> int:
    """The seconds the site's expensive bucket refills over, asked of the site
    rather than restated here."""
    try:
        from web.config import Settings
        return int(Settings().rl_expensive[1])
    except Exception:
        return 60


def visible(markup: str) -> str:
    """The words a reader sees: scripts, styles and tags removed.

    Checks must not pass or fail on something buried in a JSON blob or a CSS
    rule that no reader will ever encounter.
    """
    markup = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", markup)
    return html.unescape(re.sub(r"(?s)<[^>]+>", " ", markup))


def arrived(markup: str) -> bool:
    """Did a page come back at all?

    A check that cannot tell "the page says nothing about X" from "the page
    never arrived" reports the wrong complaint: a cold worker loading a
    four-gigabyte corpus times out, the body is empty, and the check blames the
    feature it was looking for. Everything that walks a list of pages asks this
    first. 500 bytes is the threshold the site-is-up check already uses.
    """
    return len(markup.strip()) >= 500


def names_on(markup: str) -> list:
    """Every person name the page links to, in page order."""
    return [html.unescape(m) for m in
            re.findall(r'/person/[^"]+">([^<]{2,70})<', markup)]


def one_line(markup: str) -> str:
    """The text of one element, tags out and whitespace flattened.

    Every template on this site wraps, and a label that renders over two lines
    carries a newline in the middle of it. Checks that compared such a label
    with a name, or matched a sentence with a literal space in the pattern,
    have failed on the whitespace rather than on the thing they were about, and
    a check failing for the wrong reason is indistinguishable from one that has
    quietly stopped looking. Flattening lives here so no caller has to remember
    it, and so a label that gains a nested span inside it keeps reading as the
    words a reader sees.
    """
    return re.sub(r"\s+", " ", visible(markup)).strip()


# ----------------------------------------------------------------- checks
#
# Each returns a list of complaints-about-the-complaint: empty is a pass. They
# take the base URL so the same suite can be pointed at a local port before a
# swap and at the public site after one.

def truncated_compound_names(base: str) -> list:
    """"i keep having to check": a name cut off at a word that is never a
    surname on its own.

    "Roger de Mortuo" is not a man. Mortuo Mari is the family, and Mortuo
    alone is half of a Latin place-name that the OCR line-break split. The
    rule is general and the corpus supplies the vocabulary: etl.latinheads
    measures, for every head, how often it appears with a following noun
    versus standing alone, and calls the lopsided ones compound-head. A
    display name ending in one of those is a name we truncated.
    """
    from etl import latinheads
    heads = latinheads.load()
    if not heads:
        return ["etl.latinheads has no derived heads: run it to restore"
                " this check (it is measuring, not a word list)"]
    bad = []
    for path in ("/people", "/families"):
        for name in names_on(get(base, path)):
            last = name.split()[-1] if name.split() else ""
            if last.lower() in heads:
                bad.append(f"{path}: {name!r} stops at {last!r}, which the"
                           f" corpus shows is never a surname by itself")
    return sorted(set(bad))


# "246 people named March\', Marcha, Marche and 25 other spellings, in 6,159
# entries between 1199 and 1498."
TAGS_RE = re.compile(r"<[^>]+>")

# The sentence has been worded three ways now: "Spelt A - B" (chips), "people
# named A, B, C and N other spellings", and since 21 September "people filed
# here by the sound of the surname: A, B, C and N other forms" -- the last
# because calling an unevidenced sound-match a "spelling" is a claim the
# corpus cannot support. Each rewording silently broke a check that read the
# old words, so all three are accepted and the noun is not load-bearing.
_FAMILY_SPELLINGS = re.compile(
    r"(?:people named|by the sound of the surname:) (.+?)"
    r"(?:\s+and\s+[\d,]+ other (?:spellings|forms))?, in [\d,]+ entr")


def spelling_groups_on_markup(markup: str) -> list:
    """The spellings a family page shows, as (key, label).

    THESE USED TO BE REMOVABLE CHIPS and the Stage 4 redesign replaced them
    with a sentence at the head of the page and a "Suggest a correction to
    this grouping" form. The chip selector therefore matched nothing, and both
    checks that use it had been reporting "the selector has stopped matching,
    so this check is not checking anything" rather than passing, which is the
    behaviour this file asks for and the reason the regression was visible at
    all.

    ONE THING IS GENUINELY WEAKER NOW and is worth saying: the sentence names
    only the first few spellings and then says "and 25 other spellings", so a
    check can judge what is shown and no more. The chips listed every one.
    Whether hiding the tail is right is a question for the owner, since the
    complaint behind this check was the LENGTH of that list.

    Takes markup rather than fetching, so a caller that needs two things off
    one page pays for one request. Two checks below do.
    """
    # Whitespace collapsed first: stripping tags leaves newlines mid-sentence
    # and `.` will not cross one. And the page says "people named" twice, the
    # other being "people named once" in the fold-spellings control, so the
    # pattern has to carry through to ", in N entries" to pick the right one.
    text = re.sub(r"\s+", " ", html.unescape(TAGS_RE.sub(" ", markup)))
    m = _FAMILY_SPELLINGS.search(text)
    if not m:
        return []
    names = [n.strip() for n in m.group(1).split(",") if n.strip()]
    return [(n.lower(), n) for n in names]


def family_head_on_markup(markup: str) -> str:
    """The name the page is actually built on.

    One chip on a family page carries no ✕ and no href: `chip-base`, the one
    spelling that cannot be dropped because the page is keyed on it. Every
    chip `spelling_groups_on_markup` returns is a spelling to be judged
    AGAINST this one, not against whichever of them happened to autocombine
    first. Comparing against the first REMOVABLE chip instead -- what this
    check used to do, there being no other candidate in reach of a plain
    regex -- was grading the page against a stranger it had mistaken for the
    reference: /family/westn's own head is "Weston", and its first removable
    chip is "Westwode", a different place, pulled in for reasons of its own.
    """
    # The chip-base is gone with the rest of the chips; the name the page is
    # keyed on is its <h1>, which is the same name and is harder to lose.
    m = (re.search(r'class="chip chip-base"[^>]*>([^<]+)<', markup)
         or re.search(r"<h1[^>]*>([^<]+)<", markup))
    return html.unescape(m.group(1)).strip() if m else ""


def families_of_unrelated_names(base: str) -> list:
    """"FAMILIES Marshall · Mareschal · Charleton · Cherlton · Parco ·
    Karleton · Storministre" -- "insane!"

    Spelling variants of one name belong together; different names do not,
    and telling the two apart is not one question, it is two, asked in
    order, because neither alone is reliable.

    First, the evidence. etl.surnamepairs measures, off the printed indexes,
    which pairs the editors seat apart and which they tie together, and
    where it has an opinion the opinion wins over how the strings look: it
    is what catches Bourne/Boure, a 0.909 spelling ratio that LOOKS like one
    name and is two places the indexes seat apart three times over.

    Second, where the evidence is silent: not a flat similarity ratio, which
    cannot tell OCR noise from a different name because both sit on either
    side of any fixed bar alike (Despenser/Despenscr, one name, scores 0.89;
    Weston/Whetstone, two places, scores 0.80), but whether the spelling
    could BE the head with a small, bounded number of letters misread,
    scaled to the word's own length rather than to a ratio
    (etl.textnorm.misreading_of, the shared test this project already uses
    for "one office spelled two ways, one place spelled four"). That is what
    stopped an earlier version of this check calling Despenser/Despenscr/
    Despeuser five families, and it is what keeps it from calling
    Middleton's own OCR damage a mixed family now: Mddleton, Middeiton and
    Middclton are each one or two letters from the page's own nine-letter
    head, and Charleton, Cherlton, Parco, Karleton and Storministre are not
    remotely close to Marshall's, whatever a ratio alone would have said.

    The variants live on the family page as chips, not on the index, so this
    walks the index and opens each family. Written that way after the first
    version scraped the index, matched nothing, and reported a pass.
    """
    from etl import surnamepairs
    from etl.textnorm import misreading_of
    refused = surnamepairs.load()
    joined = surnamepairs.load(relation=surnamepairs.ONE_NAME)

    def is_a_stranger(head: str, label: str) -> bool:
        if surnamepairs.are_two_names(head, label, refused):
            return True                    # the indexes say so; the strings
        if surnamepairs.are_one_name(head, label, joined):
            return False                   # don't get a vote either way
        bound = 2 if len(head) >= 8 else 1        # etl.people's own scaling
        return not misreading_of(head.lower(), label.lower(), bound)

    bad = []
    found_a_head = False
    for key in re.findall(r'/family/([^"?]+)"', get(base, "/families"))[:40]:
        markup = get(base, f"/family/{key}")
        chips = spelling_groups_on_markup(markup)
        if len(chips) < 2:
            continue
        head = family_head_on_markup(markup)
        if not head:
            continue
        found_a_head = True
        strangers = [label for _, label in chips if is_a_stranger(head, label)]
        if len(strangers) >= 2:
            bad.append(f"/family/{key}: {head} also holds"
                       f" {' · '.join(strangers[:6])}")
    if not found_a_head:
        # A check that matches nothing reports a pass. This one has been
        # written that way once before, so it says so instead.
        return ["no family page showed its own chip-base: the selector has"
                " stopped matching, so this check is not checking anything"]
    return bad


def combined_families_offered_as_suggestions(base: str) -> list:
    """"all the info bc it's still often confusing and seemingly
    contradictory".

    The contradiction was literal and on the page twice. /family/sutn showed
    Suthton and Stutton as chips of "this family's name" AND listed the same
    two under "Possibly the same family (suggestions, not merged)";
    /family/mortmr said it of Marchia and Mortuo. A reader asked to judge a
    merge that has already been made cannot answer.

    The rule is general and needs no vocabulary at all: whatever a page has
    already counted, it may not also offer. So this compares the two lists of
    KEYS the page itself emits and asserts they do not overlap.
    """
    bad = []
    looked = 0
    for key in re.findall(r'/family/([^"?]+)"', get(base, "/families"))[:40]:
        markup = get(base, f"/family/{key}")
        counted = {k for k, _ in spelling_groups_on_markup(markup)}
        offered = set(re.findall(r'href="/family/[^"?]+\?with=([^"]+)"', markup))
        if not counted and not offered:
            continue
        looked += 1
        both = counted & offered
        if both:
            bad.append(f"/family/{key}: {', '.join(sorted(both))} is both"
                       f" counted in the family and offered as unmerged")
    if not looked:
        # A check that matches nothing reports a pass. This one has been
        # written twice for that reason, so it says so instead.
        return ["no family page emitted either list: the selectors have"
                " stopped matching, so this check is not checking anything"]
    return bad


#: how many characters of warrant may sit inline beside a borrowed name,
#: the owner's instruction of 26 September being "a few words, not a
#: sentence". Every string etl.familymerge can print for a merge fits:
#: "same first letters" is 18, the longest fixed one.
BORROWED_WHY_BAR = 24
_BORROWED = re.compile(
    r'<span class="borrowed-why" title="([^"]*)">\(([^<)]+)\)</span>')
#: the printed surface immediately before a warrant, as the sentence sets it
_BORROWED_AFTER = re.compile(r"([^\s<>]+) <span class=\"borrowed-why\"")


def a_borrowed_name_says_what_brought_it(base: str) -> list:
    """"/family/mortmr: Mortimer also holds Marche, Morte" (2026-08-07),
    the half of that complaint nothing has answered until now.

    The other half was the names, and it is fixed and checked above: the
    page combined by phonetic KEY, so a sound cross-reference to "Mortuo"
    imported all 59 people filed under `mort`. What was never answered is
    that a reader still could not tell WHICH of the names in the opening
    sentence the family owns and which it borrowed, nor on what warrant.
    6,380 strong bridges make that claim across this corpus and 1,247 of
    them rest on one uncorroborated test, the shared four letters. So the
    weakest claims the site makes were the ones it made most quietly.

    Three things are asked of the page, and the third is the one that
    goes wrong by accident: a surface can sit under the base sound key
    AND under a borrowed one, and annotating it tells the reader the
    family borrowed its own name. Measured over the 400 busiest families
    on 2026-09-27, before this check existed: 125 pages carried 163
    warrants, none over the bar, and none on a family's own name.
    """
    bad = []
    looked = annotated = warrants = 0
    for key in re.findall(r'/family/([^"?]+)"', get(base, "/families"))[:40]:
        markup = get(base, f"/family/{key}")
        if "filed here by the sound of the surname" not in markup:
            continue
        looked += 1
        found = _BORROWED.findall(markup)
        if not found:
            continue
        annotated += 1
        warrants += len(found)
        head = family_head_on_markup(markup)
        for title, shown in found:
            shown = shown.strip()
            if len(shown) > BORROWED_WHY_BAR:
                bad.append(f"/family/{key}: the warrant \"{shown}\" is"
                           f" {len(shown)} characters inline, and the bar is"
                           f" {BORROWED_WHY_BAR}; the sentence belongs in the"
                           " tooltip")
            if not title.strip():
                bad.append(f"/family/{key}: \"{shown}\" has no sentence"
                           " behind it, so the tooltip says nothing")
        for surface in _BORROWED_AFTER.findall(markup):
            if head and surface.strip().lower() == head.lower():
                bad.append(f"/family/{key}: the page says it borrowed"
                           f" \"{head}\", which is its own name")
    if not looked:
        # A check that matches nothing reports a pass. Two checks in this
        # file were written that way once, so this one says so instead.
        return ["no family page printed its summary sentence: the selector"
                " has stopped matching, so this check is not checking"
                " anything"]
    if not annotated:
        bad.append(f"{looked} family pages named their spellings and not one"
                   " said what brought any of them: either nothing on these"
                   " pages is borrowed, or the warrant has stopped being"
                   " printed")
    return bad


def spellings_joined_on_sound_alone(base: str) -> list:
    """"we are STILL having surname combining problems!!!!!" and, for Thomas
    Marshall, "(FAMILIES Marshall ... Charleton ... Storministre) -- insane!"

    A family page lists the spellings it treats as one name. Some of those
    the evidence positively refuses: the editors' General Index seats Melton
    and Milton apart under different counties in twelve volumes, and Catton
    apart from Sutton in four. Presenting a refused spelling as a plain
    spelling of the family name is the complaint.

    No names are listed here. The refusals come from etl.surnamepairs, which
    measures them off the printed indexes, so this check improves as more
    volumes are OCR'd and says nothing the corpus has not said. A refused
    spelling may still APPEAR on the page: what it may not do is appear in the
    group the page presents as ordinary spellings, unlabelled.
    """
    from etl import surnamepairs
    refused = surnamepairs.load()
    if not refused:
        return ["etl.surnamepairs has no derived refusals: run it to restore"
                " this check (it is measuring, not a word list)"]
    bad = []
    looked = 0
    for key in re.findall(r'/family/([^"?]+)"', get(base, "/families"))[:40]:
        markup = get(base, f"/family/{key}")
        # family_head_on_markup, not a second selector. This asked for
        # `<h1 class="page-h1">` and the family page renders a bare `<h1>`,
        # so `head` was always None, `looked` never left zero, and the check
        # reported "not checking anything" while the check two functions
        # above read the same pages fine off the shared helper. Two parsers
        # for one heading is how one of them goes stale unnoticed.
        head_name = family_head_on_markup(markup)
        # "Spelt “A” · “B”" is the group the page offers as ordinary spellings;
        # the labelled groups below it are excluded on purpose.
        #
        # 11 August: the family page stopped saying "Spelt" and started
        # showing the same group as chips, and this check spent the interval
        # reporting "not checking anything" -- which is the guard doing its
        # job, and nobody read it. The chips carry the identical list and are
        # already parsed by spelling_groups_on_markup for two checks above, so
        # they are the fallback rather than a second parser. The lesson is in
        # the shape: read the group by whichever of the two the page offers,
        # and only give up when it offers neither.
        block = re.search(r"Spelt\s*(.*?)</p>", markup, re.S)
        forms = (re.findall(r"[“\"]([^”\"<]{2,60})[”\"]", block.group(1))
                 if block else
                 [lbl for _key, lbl in spelling_groups_on_markup(markup)])
        if not head_name or not forms:
            continue
        looked += 1
        label = head_name
        for form in forms:
            if surnamepairs.are_two_names(label, form, refused):
                bad.append(f"/family/{key}: “{form}” is offered as a spelling"
                           f" of {label}, which the printed indexes refuse")
    if not looked:
        return ["no family page emitted a spellings group: the selector has"
                " stopped matching, so this check is not checking anything"]
    return sorted(set(bad))


def surnames_sold_as_places(base: str) -> list:
    """"i think our place categorization has maybe gotten worse? eg. 'Alice
    Westminster' x2 ... = Westminster ... it's often the case surnames are
    the same as a place but need to make sure we don't read them
    accidentally."

    Westminster's own page lists "John Westminster" x580 among its spellings
    in the source. That is not a spelling of the place, it is a man named
    after it, counted as though the scribe had written the place oddly.

    The rule is general: a spelling of a place may not begin with a
    forename. What counts as a forename is asked of etl.forenames, which
    already holds the project's lexicon, so no names are restated here.
    """
    from etl.forenames import is_forename
    bad = []
    for slug in re.findall(r'/place/([a-z0-9\-]+)"',
                           get(base, "/places"))[:25]:
        for form in re.findall(r"[“\"]([^”\"<]{3,60})[”\"]\s*<span",
                               get(base, f"/place/{slug}")):
            head = form.split()[0] if form.split() else ""
            if len(form.split()) >= 2 and is_forename(head):
                bad.append(f"/place/{slug}: {form!r} is a person, listed as a"
                           f" spelling of the place")
    return sorted(set(bad))


# What the site QUOTES rather than writes. A dash inside an entry's own
# text is the Victorian editor's printing and fidelity to it is the point of
# this project; a dash in a citation's date range is what a citation style
# requires. Neither is the interface, and neither may be "fixed".
_QUOTED = re.compile(
    r'(?s)<(?:div|span|p|blockquote|pre)[^>]*class="[^"]*\b'
    r'(?:result-snippet|result-body|snippet|entry-text|entry-body|quote|'
    r'citation|cite-block|bibtex|band-card)\b[^"]*".*?</(?:div|span|p|blockquote|pre)>')


def dashes_in_the_interface(base: str) -> list:
    """"zero em/en dashes" -- an instruction given more than once.

    SCOPED EXPLICITLY, BECAUSE IT USED TO BE SCOPED BY ACCIDENT. This walked
    /, /people, /browse and /about, and passed because those four happen to
    carry no entry text. Every other page does: /tag/admin shows "Francia,
    — Domino legato Francie", which is the roll, and /entry/ prints "Charter
    Rolls, Henry III (1226-1257)" with an en dash because that is what a
    citation is. A sweep that reads those as interface reports five faults
    and none of them may be touched.

    So the quoted blocks come out by class and the check can then walk
    everywhere the site writes in its own voice, which is where the
    instruction applies and where it could not see before.
    """
    bad = []
    for path in ("/", "/people", "/browse", "/about", "/search?q=abbot",
                 "/families", "/titles", "/coverage", "/document-types",
                 "/tag/pardon", "/places", "/kings", "/help", "/cite",
                 "/people/connections", "/counties"):
        markup = get(base, path)
        if not arrived(markup):
            continue
        for line in visible(_QUOTED.sub(" ", markup)).splitlines():
            if "—" in line or "–" in line:
                bad.append(f"{path}: {line.strip()[:80]}")
    return bad


def counts_that_are_really_limits(base: str) -> list:
    """"a count must be a real count, never a LIMIT."

    A page that says "50 entries" while showing exactly 50 rows is usually
    reporting its own page size as a finding. Round page-shaped numbers beside
    a countable noun are the tell.
    """
    bad = []
    for path in ("/people", "/places", "/families"):
        text = visible(get(base, path))
        for n, noun in re.findall(r"\b(\d{2,4})\s+(entries|people|places)\b",
                                  text):
            if int(n) in (20, 25, 50, 100, 200, 500):
                bad.append(f"{path}: {n} {noun} is a page size, not a count")
    return bad


def a_big_record_can_be_navigated(base: str) -> list:
    """"how can we organize like a hundred things in a way that can help
    people navigate to entries that refer to a particular person?"

    The complaint is about scale, so the check goes and finds the scale: it
    takes the most-recorded people the site itself lists and asks whether their
    entries can be narrowed at all. A chip that filters is only useful if its
    number is true, so each one is opened and its count compared with the total
    the page behind it prints. That is the pairing that used to be free to
    drift: the panel counted one way, the list another.
    """
    bad = []
    index = get(base, "/people")
    if not arrived(index):
        return ["/people did not arrive, so nothing below was checked"]
    people = re.findall(r'href="/person/([a-z0-9\-]+)"', index)
    checked = missing = 0
    for slug in dict.fromkeys(people):
        page = get(base, f"/person/{slug}/entries")
        if not arrived(page):
            missing += 1
            continue
        if "Ways in" not in page:
            continue                      # a small record, rightly bare
        checked += 1
        chips = re.findall(
            r'<a class="chip[^"]*" href="(/person/' + re.escape(slug) +
            r'/entries\?[^"]+)"[^>]*>([^<]*)<span class="freq">([\d,]+)</span>',
            page)
        if len(chips) < 2:
            bad.append(f"/person/{slug}/entries: a panel with no ways in it")
        for href, label, n in chips[:6]:
            # The deck, which is where the filtered total is stated:
            # "<b>175</b> of <a ...>2,325 entries</a>, in this reading."
            # This asked for <strong>, which is in no person template, so it
            # matched nothing and reported "no total" for a page that has
            # one -- and never reached the comparison it exists to make.
            got = re.search(r'<p class="deck"><(?:b|strong)>([\d,]+)'
                            r'</(?:b|strong)> of',
                            get(base, html.unescape(href)))
            if not got:
                bad.append(f"{href}: no total, so the {n} on the chip"
                           f" ({label.strip()}) answers to nothing")
            elif got.group(1) != n:
                bad.append(f"{href}: the chip says {n}, the page says"
                           f" {got.group(1)}")
        if checked >= 3:
            break
    if not checked:
        bad.append(
            f"{missing} of the people on /people did not answer at all"
            if missing else
            "no person on /people offers a way into their entries: the panel"
            " is not reaching the records it was built for")
    return bad


def a_big_record_is_organised_by_when(base: str) -> list:
    """"we already sort of have this with the info about lifetimes from
    whatever but need to go further".

    The lifetimes info was a run of decades under the conflation warning. It
    was dead type, and it was stale: it came from the row the person-splitter
    wrote when it last ran, so on the served corpus Hugh le Despenser's decades
    summed to 3,733 above a counts bar reading 3,032, and put fifty-nine
    entries in a decade the corpus now holds none in.

    Going further means two things, and this checks both. The run has to be a
    way IN, so every decade opens its own entries; and it has to be MEASURED,
    so the numbers on it add up to the record. The second is the part that
    cannot be faked: the check adds the decades up itself, adds the two
    residues the page names (undated, and years no reign covers), and compares
    the sum with the total the same page prints. It also opens one decade and
    holds the chip's number against the count on the page behind it.

    Written against the biggest records the site itself lists, not against a
    slug typed in here, so it keeps working as the corpus changes.
    """
    bad = []
    index = get(base, "/people")
    if not arrived(index):
        return ["/people did not arrive, so nothing below was checked"]
    checked = 0
    for slug in dict.fromkeys(re.findall(r'href="/person/([a-z0-9\-]+)"', index)):
        page = get(base, f"/person/{slug}")
        # Gated on the thing this check READS. "Ways in" moved to the
        # entries tab in the redesign while the cluster rail stayed on the
        # profile, so gating on the one and reading the other skipped every
        # person and the check reported that it could not see anything.
        if not arrived(page) or 'class="rail-n"' not in page:
            continue
        # THE DECADE CHIPS WENT, as the owner asked ("get rid of the weird
        # decade bar things?? i'd rather just have lines for the entries"),
        # and clusters took their place: a link carrying the range and a
        # `rail-n` holding the count. The selector followed the chips out of
        # the page and this check had been reporting that it could not see
        # anything rather than passing. The rule is unchanged: whatever the
        # page divides the record into, the parts must add up to the whole.
        chips = re.findall(
            r'href="/person/' + re.escape(slug) +
            r'\?date_from=(\d+)&amp;date_to=\d+"'
            r'(?:(?!href=).)*?<span class="rail-n">([\d,]+)<',
            page, re.S)
        if not chips:
            continue                     # a record inside one decade, rightly
        checked += 1
        run = sum(int(n.replace(",", "")) for _, n in chips)
        # what the page says is left over, in its own words. Whitespace-loose:
        # the numbers wrap in the markup, and a check that a line break defeats
        # reports a pass on a page it never read.
        resid = re.search(r"The decades hold\s+([\d,]+)\s+of\s+([\d,]+)\.(.{0,240})",
                          visible(page), re.S)
        if not resid:
            # no residue line means the run should BE the record
            total = re.search(r"([\d,]+)\s+Documents", visible(page))
            if total and int(total.group(1).replace(",", "")) != run:
                bad.append(f"/person/{slug}: the decades add up to {run:,},"
                           f" the page counts {total.group(1)}")
        else:
            held, total = (int(g.replace(",", "")) for g in resid.groups()[:2])
            left = sum(int(n.replace(",", ""))
                       for n in re.findall(r"([\d,]+) carr(?:y|ies)", resid.group(3)))
            if held != run:
                bad.append(f"/person/{slug}: the decades add up to {run:,},"
                           f" the line above them says {held:,}")
            if held + left != total:
                bad.append(f"/person/{slug}: {held:,} in decades plus {left:,}"
                           f" left over is not the {total:,} it claims")
        # and the chip's number is the number the page behind it reports
        # ?decade= is retired with the chips; a cluster carries its own range.
        d, n = chips[len(chips) // 2]
        m_to = re.search(r'date_from=' + re.escape(d) + r'&amp;date_to=(\d+)', page)
        if m_to:
            url = f"/person/{slug}?date_from={d}&date_to={m_to.group(1)}"
            opened = get(base, url)
            # "N entries in these years", which is the FILTERED count. A
            # plain "N entries" also matches "2,325 entries across the whole
            # record" further up, and reading that instead made a page that
            # filters correctly look like one that ignores its own link.
            got = re.search(r"([\d,]+)\s+entries in these years",
                            visible(opened))
            if not got:
                bad.append(f"{url}: no total, so the {n} on the cluster"
                           f" answers to nothing")
            elif got.group(1) != n:
                bad.append(f"{url}: the cluster says {n}, the page it opens"
                           f" says {got.group(1)}")
        if checked >= 3:
            break
    if not checked:
        # Decades were the implementation, not the complaint. On 10 August
        # the owner asked why we "filter by decade when we have the little
        # date thing", and on 11 August the chips came off the person page.
        # A check that then demands them fails the site for obeying him. What
        # he asked for here was a way IN by time whose numbers are real, so
        # that is what is asked, and if some other control now carries it the
        # arithmetic above no longer runs and this says so rather than
        # reporting a pass it did not earn.
        page = get(base, "/people")
        slug = re.search(r'href="/person/([a-z0-9\-]+)"', page)
        one = get(base, f"/person/{slug.group(1)}") if slug else ""
        if slug and re.search(r"date_from=\d|date_to=\d|type=\"range\"", one):
            bad.append(f"/person/{slug.group(1)}: the decade chips are gone as"
                       f" asked and a date control stands in their place, so"
                       f" the run of counts this check adds up no longer"
                       f" exists: the arithmetic half of this complaint is"
                       f" unwatched, not fixed")
        else:
            bad.append("no person the site lists offers a way into their"
                       " entries by time at all: the one way in that a record"
                       " spanning two centuries needs")
    return bad


def a_timeline_of_one_name(base: str) -> list:
    """"why do we have the weird people name timeline thing if you have the
    same name throughout?"

    A section headed "Her names over time" is an answer to "when was she
    enrolled under which name". It only has an answer where there is more than
    one name, and the guard counted ENTRIES, so two entries were enough to
    raise it over a single row. Its own opening sentence, "the rolls enrol her
    under more than one surname", was then untrue on the page printing it.

    The check is the sentence's own claim: wherever the section appears, count
    the names it lists. A row for the entries that write no surname at all is
    the residue, not one of her identities, and cannot be the second name.

    WHERE IT LOOKS. The section can only arise for a woman the rolls enrol
    under more than one surname, and none of those is on the first page of the
    most-attested people, so a walk of /people would examine nothing and report
    a pass. The forenames come from etl.forenames, which is the project's own
    lexicon and the same list the page's own guard consults, and the site's
    search finds the women; nothing about which women is written down here.
    """
    from etl.forenames import FEMALE_FORENAMES
    bad, looked = [], 0
    seen: set[str] = set()
    for fore in sorted(FEMALE_FORENAMES)[:12]:
        found = get(base, f"/people?q={fore}")
        if not arrived(found):
            continue
        # the index prints a woman of two families as "Forename A / B", which
        # is exactly the population this section can appear for
        for slug, name in re.findall(
                r'/person/([a-z0-9\-]+)">([^<]{2,70})<', found):
            if " / " not in html.unescape(name) or slug in seen:
                continue
            seen.add(slug)
            page = get(base, f"/person/{slug}")
            if not arrived(page):
                continue
            looked += 1
            block = re.search(r"names over time.*?</ul>", page, re.S)
            if not block:
                continue
            rows = re.findall(r'<span class="roster-what">(.*?)</span>',
                              block.group(0), re.S)
            named = [r for r in rows if "no surname written" not in r]
            if len(named) < 2:
                bad.append(f"/person/{slug}: a names-over-time section over"
                           f" {len(named)} name(s)")
            if len(seen) >= 8:
                break
        if len(seen) >= 8:
            break
    if not looked:
        bad.append("no woman of two families was reachable from /people, so"
                   " this checked nothing: fix the check, not the page")
    return bad


def a_relationship_shows_its_evidence(base: str) -> list:
    """"we ALWAYS need a source, nicely linked/done", and "machine proposes,
    human disposes".

    Two rules, one check, because they fail together. Every relationship the
    site asserts has to lead to the entry it was read out of, and everything the
    machine merely measured has to be marked as a proposal rather than dressed
    as a fact. Asked of the corpus-wide list, which is where the measured ones
    live, and then of one person's own.
    """
    bad = []
    page = get(base, "/people/connections")
    if not arrived(page):
        return ["/people/connections did not arrive, so nothing was checked"]
    if "not part of this build" in page:
        return ["the people network is built and the site does not show it"]
    if "proposal" not in visible(page).lower():
        bad.append("/people/connections: nothing says these are proposals")
    for word in ("exact", "inferred", "uncertain"):
        if f">{word}<" not in page:
            bad.append(f"/people/connections: the word {word!r} is missing,"
                       f" so confidence is being said some other way")
    # a score is never printed: the words carry it, not the numbers
    for m in re.finditer(r"\b\d+(?:\.\d+)?\s*(?:x|×|%)\b", visible(page)):
        bad.append(f"/people/connections: prints a score, {m.group(0)!r}")
    # and one person's own connections must reach the entries behind them
    slug = (re.search(r'href="/person/([a-z0-9\-]+)"', page) or [None, ""])[1] \
        if re.search(r'href="/person/([a-z0-9\-]+)"', page) else ""
    if slug:
        own = get(base, f"/person/{slug}/connections")
        if f"/person/{slug}/entries?with=" not in own:
            bad.append(f"/person/{slug}/connections: names people it gives no"
                       f" way to check")
        if "The editors state it" in own and "/entry/" not in own:
            bad.append(f"/person/{slug}/connections: states a kinship without"
                       f" linking the entry it was read from")
    return bad


def a_connection_is_two_different_people(base: str) -> list:
    """"the connections thing looks horrible and is super annoying to navigate"
    and "half of the connections stuff looks like **the same person** being
    named".

    They were reading page one, and page one is where the defect lived. The
    corpus-wide list was ordered by how much two people stand together, and two
    spellings of ONE man stand together in every entry that names him, so they
    sorted to the very top: measured over the live edge set, 6 of the first 25
    rows against 467 of all 91,783 (0.5%).

    WHERE THE PAIRS ARE NOW. That corpus-wide list is gone, on purpose:
    /people/connections is a way of finding one person and nothing else, a
    table of names with how many relatives each has and how many entries. So
    nothing on it is a pair any more, and a check still reading pairs off it
    read nothing and said so. The pairs a reader meets are on that person's own
    connections page, one card per person the rolls put beside them, and that
    is where this asks now: the subject of the page against every name carded
    on it.

    The rule, not the instance: a page that sets out what two PEOPLE did
    together may not be mostly one person meeting himself. It asks the same
    question the site asks, through the site's own function, so a spelling the
    site folds together anywhere else counts here too and the check cannot
    drift from the page.

    AND NOTHING MAY BE DROPPED. The other half of the complaint was navigation,
    and a page that answers "annoying to navigate" by showing less has not
    fixed it. The corpus-wide list did this with a door to the pairs it held
    back; a person's page does it with the row of kind chips above the cards,
    Everyone against Parents, Married, Children and Other kin. So the parts
    have to account for the whole: if they do not, somebody is in no list at
    all, which is deletion wearing progressive disclosure's coat.
    """
    from web.network import one_person_twice
    index = get(base, "/people/connections")
    if not arrived(index):
        return ["/people/connections did not arrive"]
    bad, looked, carded = [], 0, 0
    for slug in list(dict.fromkeys(re.findall(
            r'href="/person/([a-z0-9\-]+)/connections"', index)))[:5]:
        page = get(base, f"/person/{slug}/connections")
        if not arrived(page):
            continue
        head = re.search(r"(?s)<h1[^>]*>(.*?)</h1>", page)
        subject = one_line(head.group(1)) if head else ""
        named = [one_line(m) for m in re.findall(
            r'(?s)<a class="tcard-name"[^>]*>(.*?)</a>', page)]
        if not subject or not named:
            continue
        looked += 1
        carded += len(named)
        same = [n for n in named if one_person_twice(subject, n)]
        if same:
            bad.append(f"/person/{slug}/connections: {len(same)} of the"
                       f" {len(named)} people carded beside {subject} are"
                       f" {subject} spelled again, e.g. {same[0]}")
        # The chips are the door to everyone the cards do not show. A chip that
        # is one of several must be part of a partition, so its siblings and it
        # add up to the "Everyone" the page opens on.
        chips = re.findall(
            r'(?s)<a class="chip[^"]*" href="[^"]*">(.*?)'
            r'<span class="freq">([\d,]+)</span>', page)
        if len(chips) > 1:
            whole = int(chips[0][1].replace(",", ""))
            parts = sum(int(n.replace(",", "")) for _label, n in chips[1:])
            if parts != whole:
                bad.append(f"/person/{slug}/connections: the page says it holds"
                           f" {whole:,} people and its chips reach {parts:,},"
                           f" so {abs(whole - parts):,} are in no list")
    if not looked:
        return ["no person's connections page could be reached from"
                " /people/connections: the selector has stopped matching, so"
                " this check is not checking anything"]
    if not carded:
        bad.append(f"the {looked} connections pages walked card nobody at all:"
                   f" the selector has stopped matching, so this check is not"
                   f" checking anything")
    return bad


def a_reader_page_needs_no_key(base: str) -> list:
    """"still some weird font stuff i've flagged before like the weird columns
    of entries from the person page when you look at eg. married here etc",
    which is the fourth time a chart on a reading page has been turned down.

    The rule the complaints share: if a row needs a legend before it means
    anything, the row is not saying what it means. A line of type needs no key.
    So no reading page may carry a legend of coloured swatches, or a picture
    glyph standing in for a word, and the dated lists must be the roster.

    U+2B24 is in here by name because it shipped: it is a black circle used as
    "she is also enrolled under another married name", and it passed the emoji
    test only because that test's ranges do not reach it.

    NOT EVERY MARK IS A KEY. The family table's `.fam-strip` of `.rail-tick`
    hairlines is ink the owner asked for three times ("and we still didn't
    bring back the timelines on the family pages!") and scripts/houserules.py
    holds it as KEPT. It stands beside the years and the count in type, so it
    needs no legend and is not what this rejects. What this rejects is a mark
    that has to be looked up before the row means anything.
    """
    bad = []
    fam = get(base, "/families")
    if not arrived(fam):
        return ["/families did not arrive, so nothing below was checked"]
    keys = re.findall(r'href="(/family/[a-z0-9\-\.]+)"', fam)
    looked = rostered = 0
    for key in list(dict.fromkeys(keys))[:8]:
        page = get(base, key)
        if not arrived(page):
            continue
        looked += 1
        # Asked of the page already in hand. Fetching it a second time to
        # confirm the roster made a slow worker look like a missing feature,
        # which is the failure this whole file exists to avoid.
        #
        # TWO SHAPES OF ROSTER, because the family page changed shape and this
        # knew only the old one. An office page still sets its holders out as
        # marginal dates in `.roster-when`; a family page's members became ONE
        # SORTABLE TABLE on 17 September, the two groupings that listed the
        # same people twice folded into a single Name / Years / Entries table,
        # and the years moved into a `.col-years` cell. Both are a dated list
        # in type, which is the whole of what this half asserts, so both count.
        # Written as the years rather than the class name so a row with an
        # empty cell cannot pass as a roster.
        # THE YEAR MAY BE WRAPPED. A years cell now reads
        # `<td class="col-years"><time datetime="1199">1199</time> to ...`,
        # and requiring the digits to follow the `>` immediately reported
        # eight family pages with no dated roster while every one of them
        # had 115 of them. Opening tags are allowed in front of the year;
        # the year itself is still required, so an empty cell cannot pass.
        rostered += bool(re.search(
            r'class="(?:roster-when|col-years)"[^>]*>(?:\s*<[^/][^>]*>)*\s*\d{3,4}',
            page))
        for drawn in ("fam-track", "fam-swatch", "fam-tick", "fam-axis",
                      "⬤", "●", "⬛"):
            if drawn in page:
                bad.append(f"{key}: still carries {drawn!r}")
    if not looked:
        return ["no family page arrived: the selector has stopped matching,"
                " so this check is not checking anything"]
    # The roster has to be PRESENT somewhere, or the absence above proves
    # nothing: a page that failed to render carries no chart either.
    if not rostered:
        bad.append(f"none of the {looked} family pages set out a dated roster,"
                   f" so the absence of a chart above is not evidence of one")
    return bad


def the_masthead_is_short(base: str) -> list:
    """"how can we minimize difficulty? easy navigation etc. don't display
    EVERYTHING if not needed ... i want to show this to my mom and have her not
    be confused".

    The masthead is the one control on every page, so it is where an item costs
    most. Nine of them is a list to read rather than a choice to make. The
    number is not a taste: what is dropped from it has to be reachable, so the
    check also insists every destination the masthead used to carry is still
    one click away, from /browse.
    """
    home = get(base, "/")
    if not arrived(home):
        return ["/ did not arrive"]
    nav = re.search(r'<ul class="main-nav".*?</ul>', home, re.S)
    if not nav:
        return ["no masthead navigation found: this check is not checking"
                " anything"]
    items = re.findall(r'href="([^"]+)"', nav.group(0))
    bad = []
    if len(items) > 6:
        bad.append(f"the masthead offers {len(items)} destinations: {items}")
    browse = get(base, "/browse")
    if not arrived(browse):
        return bad + ["/browse did not arrive, so the fallback was not checked"]
    reachable = set(items) | set(re.findall(r'href="([^"]+)"', browse))
    for gone in ("/people", "/places", "/itinerary", "/map"):
        if gone not in reachable:
            bad.append(f"{gone} is neither in the masthead nor on /browse")
    return bad


def nothing_is_plotted_that_words_could_say(base: str) -> list:
    """"i still don't like the graph STYLE for this Abbot of Evesham 1297 - 2
    entries ... the bars just look bad", said three times over three shapes.

    The complaint is specific and the rule is not: an office's holders, a
    person's offices and the names a woman was enrolled under are all "a list
    whose subject is when", and none of them may be drawn. So this walks real
    office pages the site itself lists and asserts two things about each: that
    the dated list is TYPE (a marginal date in `.roster-when`), and that none
    of the retired drawing survives on it.

    The second assertion is the one that matters, because the first version of
    this shape passed a check like this while still reading as a plot. A
    selector that matches nothing reports a pass, so the roster is confirmed
    present before anything is concluded from its absence.
    """
    bad = []
    index = get(base, "/titles")
    if not arrived(index):
        return ["/titles did not arrive, so nothing below was checked"]
    slugs = re.findall(r'href="/office/([a-z0-9\-]+)"', index)
    looked = 0
    for slug in list(dict.fromkeys(slugs))[:12]:
        page = get(base, f"/office/{slug}")
        if not arrived(page):
            continue
        if 'class="roster-when"' not in page:
            continue                    # one holder, rightly no list at all
        looked += 1
        for drawn in ("span-roster", "span-hit", "span-when", "span-count",
                      "<canvas", "cov-bar", "fam-track"):
            if drawn in page:
                bad.append(f"/office/{slug}: still draws {drawn!r}")
        # the same holder must not be set out twice, which is what the roster
        # above the succession list was doing
        for href, n in collections.Counter(
                re.findall(r'href="(/person/[a-z0-9\-]+)"', page)).items():
            if n > 1:
                bad.append(f"/office/{slug}: sets out {href} {n} times")
    if not looked:
        return ["no office page emitted a dated roster: the selector has"
                " stopped matching, so this check is not checking anything"]
    return sorted(set(bad))[:8]


def one_destination_is_offered_once(base: str) -> list:
    """"Sweep the whole site for links and controls that say the same thing
    twice", and "no i kind of don't like the whole button thing too ir just
    looks a bit weird".

    Two rules that fail together, because a button beside a link to the same
    place is the commonest way this happens. The check is the general one: on
    any page, inside the reading area, no href may be worded two ways. The
    masthead and the footer are excluded, since one wording of a thing in the
    chrome and the SAME wording in the body is not a contradiction; two
    wordings is, and that is what this catches.

    Walked on the pages the owner actually looks at, which the site supplies
    rather than this file naming them.
    """
    bad = []
    home = get(base, "/")
    if not arrived(home):
        return ["/ did not arrive, so nothing below was checked"]
    # An entry slug carries the Internet Archive identifier it was read from,
    # so it holds underscores: a pattern of letters, digits and hyphens matched
    # none of them and the entry page was silently never opened, which is the
    # failure this whole file exists to stop.
    person = re.search(r'href="/person/([a-z0-9\-]+)"', get(base, "/people"))
    entry = re.search(r'href="/entry/([A-Za-z0-9_.\-]+)"', home)
    paths = ["/", "/browse", "/titles", "/search?q=abbot"]
    if person:
        paths.append(f"/person/{person.group(1)}")
    if entry:
        paths.append(f"/entry/{entry.group(1)}")
    else:
        bad.append("the home page offers no entry, so the entry page, which is"
                   " where a name used to be linked twice, was not read")
    for path in paths:
        markup = get(base, path)
        if not arrived(markup):
            continue                  # a page that never came is not a finding
        main = re.search(r"(?s)<main\b.*?</main>", markup)
        if not main:
            bad.append(f"{path}: no <main>, so this check read nothing")
            continue
        # Pagination is the one exemption, and it is a real one rather than a
        # convenience: "2" and "Next" both go to page two everywhere on the
        # web, they are different affordances (jump to a place, step forward),
        # and a reader has never had to choose between them. Everything else
        # in the reading area is held to one wording.
        body = re.sub(r'(?s)<nav class="pagination".*?</nav>', " ",
                      main.group(0))
        wordings: dict = {}
        for href, inner in re.findall(r'(?s)<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
                                      body):
            text = html.unescape(re.sub(r"\s+", " ",
                                        re.sub(r"<[^>]+>", "", inner))).strip()
            if text:
                wordings.setdefault(href, set()).add(text)
        for href, texts in wordings.items():
            if len(texts) > 1:
                shown = " / ".join(sorted(texts)[:3])
                bad.append(f"{path}: {href} is worded {len(texts)} ways: {shown}")
    return sorted(set(bad))[:8]


def the_theming_is_one_system(base: str) -> list:
    """"still confused also w/ how we're doing theming? etc."

    A reader cannot see a stylesheet, so what this checks is the thing that
    made the site unreadable AS a system: colour arriving from somewhere other
    than the one token block. Three ways that happened, all of them real:
    a `var(--token, #fallback)` whose fallback is a colour the token is not, a
    raw hex outside `:root`, and a rule for a theme the site does not have.

    Fetched over HTTP rather than read off disk, because what a browser
    applies is the served bytes: a stylesheet can be correct in the checkout
    and stale in the worker, which is this project's oldest failure.

    WHICH STYLESHEETS. The page says. This check used to name three files, and
    when one of them (entry_filter.css, deleted with the slider it styled)
    stopped existing, the check reported the SITE broken rather than itself
    out of date. A list of filenames written down here is a second record of
    something the served HTML already states, so it reads that instead and
    cannot go stale again.

    The cache-buster is allowed for. Every stylesheet is now linked with a
    `?v=` hash on it, and a pattern that required the quote straight after
    `.css` matched neither of the two the home page links, so this reported
    that it had read nothing at all. The name is taken without the query, which
    is what the file is served under either way.
    """
    bad = []
    seen = {}
    home = get(base, "/")
    names = dict.fromkeys(re.findall(
        r'href="/static/css/([a-z0-9_.\-]+\.css)(?:\?[^"]*)?"', home))
    if not names:
        return ["the home page links no stylesheet of its own, so this check"
                " read nothing"]
    for name in names:
        raw = get(base, f"/static/css/{name}")
        if not raw.strip():
            return [f"/static/css/{name} did not arrive, so nothing was checked"]
        if len(raw) < 200:
            return [f"/static/css/{name} served {len(raw)} bytes"]
        # A comment is prose, not a rule. This file's own explanation of the
        # purple that used to be here says the words "prefers-color-scheme" and
        # "var(--token, #fallback)", and an earlier version of this check read
        # its own documentation and reported the site broken.
        css = re.sub(r"(?s)/\*.*?\*/", " ", raw)
        seen[name] = css
        if "prefers-color-scheme" in css:
            bad.append(f"{name}: a colour-scheme rule, and this site has one"
                       f" theme, so one component would change and no other")
        for token, fallback in re.findall(r"var\((--[a-z0-9-]+)\s*,\s*([^)]+)\)",
                                          css):
            bad.append(f"{name}: var({token}) carries the fallback"
                       f" {fallback.strip()}, which is a second value for"
                       f" {token} that nobody will see until it renders")
    css = seen.get("site.css", "")
    root = re.search(r"(?s):root\s*\{.*?\n\}", css)
    if not root:
        return bad + ["site.css: no :root block, so the tokens are not in it"]
    outside = css.replace(root.group(0), "")
    stray = sorted(set(re.findall(r"#[0-9a-fA-F]{3,8}\b", outside)))
    if stray:
        bad.append(f"site.css: {len(stray)} raw colours outside :root"
                   f" ({', '.join(stray[:6])}), which is a second palette")
    return bad[:8]


def the_site_is_up(base: str) -> list:
    """Nothing else in this file means anything if the site is down, and it
    has been down twice under the load of my own background jobs."""
    markup = get(base, "/")
    if not markup.strip():
        return [f"{base} returned nothing at all"]
    if len(markup) < 500:
        return [f"{base} returned {len(markup)} bytes, which is an error page"]
    return []


def the_newest_corpus_is_the_served_one(base: str) -> list:
    """"HOW DID YOU SERVE THE OLD THINGS WHEN YOU SAID YOU HADN'T?"

    Delegated to the script written for that failure, so there is one
    implementation rather than two that can disagree.
    """
    out = subprocess.run([sys.executable,
                          os.path.join(ROOT, "scripts", "served_is_current.py"),
                          "--quiet"], capture_output=True, text=True)
    if out.returncode == 1:
        return ["a newer corpus is built and not served"
                " (scripts/served_is_current.py)"]
    return []


def religious_houses_reach_a_place_page(base: str) -> list:
    """"A previous session read the Victoria County History and built a
    register of religious houses, and none of it reaches a reader" -- this
    project's own diagnosis of its besetting failure, said again of this
    register.

    etl.houses read the calendars' own text for the abbeys, priories,
    hospitals and friaries the rolls name (data/aalt/religious_houses.csv);
    etl.aalt.vch_link matched them against what the Victoria County History
    prints about each one (data/aalt/vch_house_links.csv). Neither reached a
    reader until web/houses.py wired them onto the place page. The two local
    files are read only to learn which place SHOULD show something and never
    to decide whether it does, so this still reports a real failure if the
    corpus being checked has since dropped the row: what settles it is
    always the live fetch below, of the best-attested house that also
    carries a confirmed or probable county history match, so one page checks
    both halves (the house itself, and the source linked for it) at once.
    """
    houses_path = os.path.join(ROOT, "data", "aalt", "religious_houses.csv")
    links_path = os.path.join(ROOT, "data", "aalt", "vch_house_links.csv")
    if not (os.path.exists(houses_path) and os.path.exists(links_path)):
        return ["data/aalt/religious_houses.csv or vch_house_links.csv is"
                " missing: run etl.houses and etl.aalt.vch_link to restore"
                " this check"]
    import csv as _csv
    with open(houses_path, encoding="utf-8-sig", newline="") as f:
        houses = {r["key"]: r for r in _csv.DictReader(f)}
    with open(links_path, encoding="utf-8-sig", newline="") as f:
        strong = [r for r in _csv.DictReader(f)
                 if r.get("confidence") in ("confirmed", "probable")]
    linked = [(houses[r["house_key"]], r) for r in strong
             if r.get("house_key") in houses
             and houses[r["house_key"]].get("place_slug")]
    if not linked:
        return ["no proposed house both sits at a place and carries a"
                " confirmed or probable county history match: nothing to"
                " check against"]
    house, link = max(linked, key=lambda hl: int(hl[0].get("mentions") or 0))
    slug = house["place_slug"]
    markup = get(base, f"/place/{slug}")
    if not arrived(markup):
        return [f"/place/{slug} did not arrive"]
    text = visible(markup)
    bad = []
    if house["name"] not in text:
        bad.append(f"/place/{slug}: {house['name']!r}, the rolls' best"
                   f"-attested house here ({house['mentions']} mentions),"
                   " is not on the page")
    if house.get("kind") and house["kind"] not in text.lower():
        bad.append(f"/place/{slug}: its kind ({house['kind']}) is not on"
                   " the page")
    if f'href="{link["vch_page_url"]}"' not in markup:
        bad.append(f"/place/{slug}: no link to the county history page it"
                   f" was matched to ({link['vch_page_url']})")
    return bad


# The complaints, in the owner's words, with the date they said it. The words
# are kept verbatim: a paraphrase drifts toward what I found convenient to fix.
def the_front_page_says_what_is_missing(base: str) -> list:
    """"the honest statement of what is NOT covered matters as much as what
    is", said of the front page after ninety five years of rolls were added.

    Two failures to catch, and the second is the one that will actually
    happen. First, the front page must state what is missing at all. Second,
    every figure it states must be the figure /coverage states, because the
    moment the two pages count separately one of them starts lying and there
    is no way for a reader to tell which. So the series table on the home page
    is read back against the series sections on /coverage and compared name by
    name.

    REVISED 11 August, and the revision is the owner's, not a convenience.
    On 10 August he said: "i want the 'what is here/not here' on its own page
    NOT the front page (as I hinted before)", and on 11 August the table was
    duly moved off the front page and left as a link to /coverage. Read
    literally, this check then failed the site for obeying him. The principle
    it defends is that the honest statement is REACHABLE and that no two
    pages count the same thing differently, and neither of those requires the
    statement to be printed twice. So: the front page must LEAD to it by a
    link that names it, and any series figure the front page still prints
    must agree with /coverage. Where the front page prints none, that half
    has nothing to compare and says so rather than passing quietly.
    """
    bad = []
    home, cov = get(base, "/"), get(base, "/coverage")
    if not arrived(home) or not arrived(cov):
        return ["/ or /coverage did not arrive, so nothing below was checked"]
    seen = visible(home)
    leads = re.search(r'(?is)<a[^>]+href="/coverage"[^>]*>([^<]*not[^<]*)</a>',
                      home)
    if "What is not here" not in seen and not leads:
        bad.append("/ neither says what is not here nor offers a link that"
                   " names it: the honest statement is now unreachable from"
                   " the front page")
    # what the home page claims: one row per series, name then entry count
    rows = re.findall(
        r'(?s)<th scope="row"><a href="/search\?roll=[^"]+">([^<]+)</a></th>'
        r'\s*<td>([\d,]+)</td>', home)
    if not rows:
        # The table moved to /coverage on purpose, so there is no row to
        # compare row by row. The guarantee it existed for -- that the two
        # pages never count the same corpus differently -- is kept by adding
        # /coverage's series up and holding the sum against the total the
        # front page still prints. Dropping the cross-check instead, on the
        # grounds that the page had changed, is how a check quietly stops
        # being one.
        parts = [int(n.replace(",", "")) for n in re.findall(
            r'(?s)<h2 id="s-[^"]+">[^<]+</h2>\s*<p>([\d,]+) entries', cov)]
        said = re.search(r"([\d,]+)\s+entries from", seen)
        if not parts or not said:
            return bad + ["neither page states a figure this check can hold"
                          " against the other, so it is not checking anything"]
        if sum(parts) != int(said.group(1).replace(",", "")):
            bad.append(f"/ says {said.group(1)} entries and /coverage's"
                       f" series add up to {sum(parts):,}")
        return bad
    # what /coverage counts, from its own per-series heading and summary
    counted = {name: n for name, n in re.findall(
        r'(?s)<h2 id="s-[^"]+">([^<]+)</h2>\s*<p>([\d,]+) entries', cov)}
    if not counted:
        return bad + ["/coverage lists no series at all: the selector has"
                      " stopped matching, so this check is not checking"]
    for name, n in rows:
        if name not in counted:
            bad.append(f"/ lists {name!r}, which /coverage does not")
        elif counted[name] != n:
            bad.append(f"{name}: / says {n} entries, /coverage says"
                       f" {counted[name]}")
    for name in counted:
        if name not in dict(rows):
            bad.append(f"/coverage lists {name!r}, which / does not")
    return bad


# Link text that names no destination. "See all 1,240 entries" is fine and so
# is "Search those words": what is banned is a link whose whole text could sit
# on any link on the site.
_VAGUE = {"read more", "more", "see", "see them", "see it", "see more",
          "click here", "here", "this", "link", "view", "view all", "go",
          "learn more", "details", "continue", "browse", "open", "next steps"}


def a_link_says_where_it_goes(base: str) -> list:
    """"informative links", from the outstanding discovery list.

    A link is a promise about a destination, and "See them" makes none. The
    check is general rather than a list of the offenders found once: any link
    in the reading area whose entire visible text is a phrase that would fit
    every link on the site. Arrows and ellipses are stripped first, since
    "See them" and "See them ->" are the same failure.
    """
    bad = []
    paths = ["/", "/browse", "/coverage", "/about", "/search?q=pardon"]
    entry = re.search(r'href="/entry/([a-z0-9\-]+)"', get(base, "/"))
    if entry:
        paths.append(f"/entry/{entry.group(1)}")
    looked = 0
    for path in paths:
        markup = get(base, path)
        if not arrived(markup):
            continue
        main = re.search(r"(?s)<main\b.*?</main>", markup)
        if not main:
            continue
        # NAVIGATION IS EXEMPT. A nav link is named after where it goes, so
        # "Browse" pointing at /browse is the most informative text it could
        # carry -- and /coverage has a tab strip inside <main>, which is how
        # this check reported the site's own main navigation as a fault for
        # weeks. A check that cries wolf on correct markup teaches the reader
        # to skip its output, which costs more than the check is worth.
        region = re.sub(r"(?is)<nav\b.*?</nav>", " ", main.group(0))
        for inner in re.findall(r"(?s)<a\b[^>]*>(.*?)</a>", region):
            text = html.unescape(re.sub(r"<[^>]+>", "", inner))
            text = re.sub(r"\s+", " ", text).strip(" →….·")
            if not text:
                continue
            looked += 1
            if text.lower() in _VAGUE:
                bad.append(f"{path}: a link reads {text!r} and names no"
                           f" destination")
    if not looked:
        return ["no link text was read at all: the selector has stopped"
                " matching, so this check is not checking anything"]
    return sorted(set(bad))[:8]


def suggested_searches_are_told_apart(base: str) -> list:
    """"SEARCH TRY Westminster pardons - Going beyond seas - ... idk how to
    rearrange but seems like lots of undifferentiated text bits rn."

    Two things have to be true of that row. Each suggestion must be told apart
    from its neighbours, which here means each one carries a gloss of its own
    saying what kind of search it is, rather than the row being a line of link
    text with separators in it. And each must lead somewhere: a specimen search
    that returns nothing teaches a first-time reader that the site is empty.
    Both are checked against the rendered page, and the whole check refuses to
    pass if it found no suggestions to look at.

    SUPERSEDED 10 August: "i really don't like the try a search thing now -->
    maybe we get rid of the old suggestions? just looks weird now". Telling
    them apart was the remedy asked for on the 8th; removing them is the one
    asked for on the 10th, and the later wording is the specification. So an
    absent block is now a pass here and the removal is watched by its own
    check below. Nothing is dropped: the two rules above still run in full
    the moment the block comes back.
    """
    bad = []
    home = get(base, "/")
    if not arrived(home):
        return ["/ did not arrive, so nothing below was checked"]
    block = re.search(r'(?s)<div class="home-specimens".*?</div>', home)
    if not block:
        return ([] if not re.search(r"(?i)try a search", visible(home))
                else ["the home page still says \"Try a search\" but this"
                      " check can no longer find the suggestions under it:"
                      " the selector has stopped matching"])
    items = re.findall(r"(?s)<li>(.*?)</li>", block.group(0))
    if not items:
        return ["the suggestion row is empty, so it teaches nothing"]
    for item in items:
        hrefs = re.findall(r'href="([^"]+)"', item)
        gloss = html.unescape(re.sub(r"<[^>]+>", " ",
                                     re.sub(r"(?s)<a\b.*?</a>", " ", item)))
        gloss = re.sub(r"[\s·]+", " ", gloss).strip()
        if len(hrefs) != 1:
            bad.append(f"a suggestion carries {len(hrefs)} links, so it is not"
                       f" one thing: {item.strip()[:60]}")
            continue
        if len(gloss) < 8:
            bad.append(f"{hrefs[0]} is offered with no gloss, so it reads as"
                       f" undifferentiated text")
        page = get(base, hrefs[0])
        m = re.search(r"([\d,]+) entr(?:y|ies)", visible(page))
        if not m or int(m.group(1).replace(",", "")) == 0:
            bad.append(f"{hrefs[0]} is offered on the front page and finds"
                       f" nothing")
    return bad


def every_link_arrives(base: str) -> list:
    """"broken-link sweep", from the outstanding discovery list.

    Every href here is generated from the corpus, so links rot without anyone
    touching them: a slug moves in a rebuild and the page that points at it
    still renders perfectly. The walk itself lives in scripts/linkcheck.py,
    which is the same code the wider sweep uses, so this is one implementation
    with two budgets rather than two implementations that can disagree.

    A link that takes longer than the sweep's timeout counts as broken, and
    should: a page a reader waits a minute for did not arrive.

    A 403 is NOT a rotted link and must not be reported as one. Since
    2026-09-26 the edge challenges /search and /topic to stop a scrape, so
    the sweep meets a block page there and every such href looked broken.
    The site is fine; the sweep cannot see it, which is a different state
    and is raised as one.
    """
    from scripts import linkcheck
    found = linkcheck.sweep(base, limit=45)
    blocked = [f for f in found if "403" in str(f)]
    if blocked and len(blocked) == len(found):
        raise SiteTooSlow(
            f"the link sweep met a challenge or block page on every failure"
            f" it found ({blocked[0]}); those links are not rotted and this"
            " run cannot tell whether any are. Sweep the origin instead:"
            " ssh -f -N -L 8013:127.0.0.1:8010 user@your-server")
    found = [f for f in found if "403" not in str(f)]
    if not found:
        return []
    return found[:8]


def a_reading_page_states_rather_than_asks(base: str) -> list:
    """"Gloucester 2211 / Gloucestre 216 ... probably should be combined no?"
    and "how can we get better on this?"

    The panel the owner was reading said "Possibly the same place (suggestions,
    not merged)" and "Kept separate until a human confirms", and it stood on
    2,542 of the 2,910 place pages. Each hedge was honest on its own; together
    they turned a reading page into a review queue, and the question it asked
    was one the corpus answers.

    Two things have to hold, so both are checked. A reading page may not
    address the reader as a curator; and Gloucestre, which is settled, must
    still be REACHABLE from Gloucester, because taking a decision must not
    quietly hide 216 entries. A check that only looked for the absent panel
    would pass just as well on a page that had lost the link too.
    """
    apparatus = ("suggestions, not merged", "Kept separate until a human",
                 "Possibly the same place", "Similarly-spelled",
                 "Request a place merge", "Request a family merge")
    bad = []
    for path in ("/place/gloucester", "/place/nottingham", "/place/windsor",
                 "/place/york", "/person/john-de-mowbray"):
        markup = get(base, path)
        if not markup:
            bad.append(f"{path} did not render")
            continue
        for phrase in apparatus:
            if phrase.lower() in markup.lower():
                bad.append(f"{path} still asks the reader: {phrase!r}")
    glos = get(base, "/place/gloucester")
    if glos and "/place/gloucestre" not in glos:
        bad.append("/place/gloucester no longer reaches Gloucestre, whose 216"
                   " entries were settled onto it")
    return bad


def a_settled_decision_is_recorded_with_its_reason(base: str) -> list:
    """"i need you to think: how could i do better? and then do better."

    The queue had 40,361 rows in it and no row in any file had ever been
    disposed of, because every pass wrote `proposed` and nothing but a person
    could move it. A pass that decides for itself has to leave more behind than
    a changed status: the pair, the measure, and the numbers, in the file a
    curator can overrule it in.

    Read off the decisions file rather than the site, because that is where the
    reason has to survive; a rebuild can regenerate a page but not a judgement.
    """
    import csv as _csv
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(
        __file__))), "data", "aalt", "place_decisions.csv")
    if not os.path.exists(path):
        return ["data/aalt/place_decisions.csv is missing"]
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(_csv.DictReader(f))
    acted = [r for r in rows if (r.get("status") or "").strip() == "acted"]
    if not acted:
        return ["nothing in place_decisions.csv is acted: the machine still"
                " proposes everything and decides nothing"]
    bad = [f"{r['name_a']} -> {r['name_b']} acted with no reason recorded"
           for r in acted if len((r.get("note") or "").strip()) < 20]
    if not any(r["name_a"] == "Gloucestre" for r in acted):
        bad.append("Gloucestre is still not settled onto Gloucester")
    return bad


def a_pooled_record_shows_the_men_in_it(base: str) -> list:
    """"and can we do lifetimes with suggested death/marriage events? somehow
    or display in a disaggregating way?", and then: "if we know laurence is
    dead by X date and this one has XX parents, this one doesn't -- how can we
    portray that?"

    A pooled record used to be one thing with a warning on it. The warning
    named a death bound with no entry behind it, because the rows it was read
    from are stripped out of the public corpus with the source they came from:
    a date a reader could not check, on the one panel that has to be trusted.

    So the check is the project's two standing rules, asked of this display:
    every claim reaches its source, and every count is a count.

      1. a band that says "Dead by 1326" links the entry that says so;
      2. the bands are a PARTITION -- their counts and the undated add up to
         the number the page prints at the top of the record, so a reader who
         adds them up gets the record;
      3. no page prints an unsourced bound and a sourced one, which would hand
         a reader two death dates for one man.

    WHERE IT LOOKS. Not at a named person: pooled records are the most
    recorded ones, so /people's own first page is where they are, and the walk
    stops at the first few that carry the display.

    AND WHICH PAGE. It was the profile, headed "Lifetimes". On 17 September the
    whole block moved to the person's connections page and was renamed "Dated
    facts": every row on it is a relationship, so it went to the page about
    relationships, and it took the widow, the death bound and the office spans
    with it. Nothing was cut, but a check keyed to the old heading on the old
    page matched nothing and reported that it had checked nothing, which is
    what it is for. The bands are now `li.band-card`, the count on each is
    `.life-count`, and the undated remainder is stated in the note under them.
    """
    bad, looked = [], 0
    index = get(base, "/people")
    if not arrived(index):
        return ["/people did not arrive, so nothing below was checked"]
    for slug in dict.fromkeys(re.findall(r'href="/person/([a-z0-9\-]+)"', index)):
        page = get(base, f"/person/{slug}/connections")
        if not arrived(page):
            continue
        if not re.search(r">Dated facts</h\d>", page):
            continue
        # A band is read as its own card rather than by slicing the section it
        # sits in. The section holds nested <section>s of its own -- one per
        # kind of relationship -- so cutting at the first </section> stopped
        # 43,000 characters early and lost most of the bands; and a band's list
        # of offices closes a </ul> of its own, so it cannot be cut at that
        # either. Splitting on the card class is the one boundary the markup
        # states outright.
        rows = re.split(r'<li class="tcard band-card"', page)[1:]
        if not rows:
            # One life: its dated facts are rows, not bands, and there is no
            # band to ask about. A heading over nothing is still a fault.
            if 'class="lifemark-row' not in page:
                bad.append(f"/person/{slug}: a Dated facts heading over nothing")
            continue
        looked += 1
        for row in rows:
            # 1. a bound is a claim, so it carries the entry it was read from.
            # An unsourced one renders as a bare <span> where a sourced one
            # renders as an <a>, which is the difference this asks about.
            bound = re.search(r'(?s)<span class="band-bound">(.*?)</span>\s*'
                              r'<span class="badge', row)
            claim = bound.group(1) if bound else row[:800]
            stated = re.findall(r"Dead by \d{4}|Widowed by \d{4}"
                                r"|Heir named \d{4}", claim)
            if stated and '/entry/' not in claim:
                bad.append(f"/person/{slug}: an anchor with no entry behind it")
            # 3. ONE DEATH BOUND PER MAN, NOT TWO. This used to read the
            # sentence "attest a man of this name dead by ...", the unsourced
            # warning that stood above the bands; that sentence has been taken
            # off the site, so the words it matched are in no template and it
            # could never fire again. A negative rule whose subject has been
            # deleted passes for ever, so it is asked of the shape instead: a
            # band is one man's span, and a band that states two ends for it is
            # two death dates for one man however either of them is sourced.
            if len(stated) > 1:
                bad.append(f"/person/{slug}: one band states"
                           f" {' and '.join(stated[:2])}, two ends for one man")
        # 2. the bands partition the record
        counted = sum(int(n.replace(",", "")) for n in re.findall(
            r'class="life-count"><a[^>]*>([\d,]+) entr', page))
        undated = re.search(r"([\d,]+) undated entries are on the profile", page)
        counted += int(undated.group(1).replace(",", "")) if undated else 0
        # The record's own total, taken from the record's own page. The profile
        # heads its list with it, and it is the number every other page about
        # this person prints, so it is the number a reader will have added the
        # bands up against.
        total = re.search(r'<h2 class="list-count"[^>]*><b>([\d,]+)</b>\s*entr',
                          get(base, f"/person/{slug}"))
        if not total:
            bad.append(f"/person/{slug}: no record total to add the bands up"
                       f" against")
        elif int(total.group(1).replace(",", "")) != counted:
            bad.append(f"/person/{slug}: the bands hold {counted:,} of"
                       f" {total.group(1)} entries, so they are not the record")
        if looked >= 4:
            break
    if not looked:
        bad.append("no record on /people shows the lives it holds, so this"
                   " checked nothing: fix the check, not the page")
    return bad


# WHAT A CONTROL IS FOR, read off the query key it sets rather than off its
# label. A chip, a dropdown and a text box that all set `decade` are three
# askings of one question however differently they are worded, and a rule
# written against labels would have missed every one of them. Keys the site
# does not filter on (q, page, mode) have no job and are ignored.
CONTROL_JOBS = {
    "decade": "when", "king": "when", "reign": "when", "year": "when",
    "date_from": "when", "date_to": "when",
    "place": "where", "location": "where", "mentions": "where",
    "county": "which county",
    "type": "what kind of act", "etype": "what kind of act",
    "roll": "which roll", "volume": "which roll",
    "person": "which person",
    "office": "which office", "theme": "which theme",
    "spelling": "which spelling",
}
# KEYS DELIBERATELY ABSENT, because they name different things in different
# places and a check that assumed one meaning reported two families broken:
#   `with`   on /person/X/entries is a companion; on /family/X it is a
#            spelling group being merged in.
#   `people` is the compare form's selection, and choosing two records to set
#            side by side is not narrowing a list.
#   `name`   is the commonest attribute name in HTML and means nothing on its
#            own.
# A key earns a job here only where it means one thing everywhere it appears.


def _job_of(key: str) -> str:
    """The question a query key asks, or "" if it asks none.

    Plurals are folded, because the same dimension was written `type` in one
    place and `data-types` in another, and a check that knew only the singular
    would have walked straight past the dropdown it was written to catch.
    """
    key = (key or "").strip().lower().replace("-", "_")
    if key.startswith("data_"):
        key = key[5:]
    return (CONTROL_JOBS.get(key)
            or (CONTROL_JOBS.get(key[:-1]) if key.endswith("s") else "")
            or "")


def controls_asking(body: str) -> dict:
    """Every filtering control in a page's reading area, as question -> the
    shapes of control that ask it.

    Split out from the check so it can be held against a page's markup
    directly. The check that used to live here read only `name="..."`, and the
    dropdowns it was written to catch declared themselves as
    `data-attr="data-place"` with no name at all: it would have reported a
    clean site while looking straight at four of them. Anything that names a
    query key counts, however it names it.
    """
    asks: dict = {}

    def add(key, shape):
        job = _job_of(key)
        if job:
            asks.setdefault(job, set()).add(shape)

    # A form is ONE control however many fields it holds: its fields are
    # submitted together, so they combine rather than compete. This is why the
    # search page's filter panel is one control and not eight.
    for i, form in enumerate(re.findall(r"(?s)<form\b.*?</form>", body)):
        for name in re.findall(r'<(?:input|select)[^>]*\bname="([a-z_\-]+)"',
                               form):
            add(name, f"a form ({i + 1})")
    loose = re.sub(r"(?s)<form\b.*?</form>", " ", body)
    for tag in re.findall(r"<select\b[^>]*>", loose):
        for attr in ("data-attr", "name", "id", "aria-label"):
            m = re.search(attr + r'="([^"]+)"', tag)
            if m and _job_of(m.group(1)):
                add(m.group(1), "a dropdown")
                break
    if re.search(r'<input[^>]*type="range"', loose):
        asks.setdefault("when", set()).add("a slider")
    for href in re.findall(
            r'<a[^>]*class="[^"]*\b(?:chip|facet-line)\b[^"]*"[^>]*href="([^"]+)"',
            body):
        for key in re.findall(r"[?&]([a-z_]+)=", html.unescape(href)):
            add(key, "chips")
    return asks


def rankings_on(body: str) -> list:
    """Every ranked list in a page's reading area, as (what it is headed, its
    ordered name-and-number pairs).

    A ranked list is the site's commonest block: a row of chips, or a
    mini-list, each line a name and a count. The heading is carried only so a
    finding can be worded; the COMPARISON is on the pairs, because two blocks
    that rank the same things in the same order with the same numbers are one
    list however differently they are titled and wherever they link. That
    matters here, since the pair this rule was written for linked to two
    different places, which is exactly why no earlier check saw it.

    NOTHING HERE MAY BE A TAG NAME OR A SINGLE CLASS, because all three of the
    ones this used to name have since changed under it and the rule went blind
    on every page at once: a chip row became a <div class="body chip-row"> in
    a fold rather than a <p>, a chip became a <button> or a <span> where it
    files a word into the search rather than an <a>, and the count beside a
    name became `.n` where it used to be `.freq`. Eleven pages were walked and
    not one ranked list was seen. So the container is any element carrying a
    ranked-list class, the line is an <li> or anything classed as a chip, and
    the count is any of the three spans the site prints a number in, with the
    brackets the search page puts round its own allowed for.
    """
    out = []
    for m in re.finditer(
            r'(?s)<(p|ul|ol|div)\b[^>]*class="[^"]*'
            r'\b(?:chip-row|mini-list|people-match-list)\b[^"]*"[^>]*>(.*?)</\1>',
            body):
        block = m.group(2)
        # ONE LINE OF THE LIST, and the two shapes it comes in are not nested
        # the same way: a chip carries its count INSIDE it, a mini-list line is
        # an <li> and carries its count AFTER the anchor. A single pattern for
        # both matched `<li><a ...>Westminster</a>`, which stops before the
        # number, so every mini-list read as no pairs at all and the rule found
        # nothing to compare on the very page it was written for.
        items = (re.findall(r"(?s)<li\b.*?</li>", block)
                 or re.findall(
                     r'(?s)<(?:a|button|span)\b[^>]*class="[^"]*\bchip\b.*?'
                     r'</(?:a|button|span)>', block))
        pairs = []
        for item in items:
            n = re.search(r'class="(?:n|freq|facet-n)"[^>]*>\s*\(?\s*([\d,]+)',
                          item)
            label = re.search(r"(?s)<a\b[^>]*>(.*?)</a>", item)
            if not n:
                continue
            # A line's name is the anchor where it has one. Where it has none
            # it is the line itself: a chip that files a word into the search
            # rather than opening a page is a <button>, and a chip that states
            # a fact with nowhere to go ("lands in ward 29") is a <span>. Both
            # rank things and both were skipped for want of an <a>.
            inner = label.group(1) if label else item
            # The count comes OUT before the tags do. Written the other way
            # round it stripped the tags first and then looked for a <span>
            # that no longer existed, so every chip read as "westminster 912"
            # against a mini-list's "westminster" and the two never matched.
            text = re.sub(r"\s+", " ", html.unescape(re.sub(
                r"<[^>]+>", " ",
                re.sub(r'(?s)<span class="(?:n|freq|facet-n)".*?</span>', " ",
                       inner)))).strip()
            if text:
                pairs.append((text.lower(), n.group(1).replace(",", "")))
        if len(pairs) >= 3:
            before = body[:m.start()]
            head = re.findall(r"(?s)<(?:h2|h3|dt)[^>]*>(.*?)</(?:h2|h3|dt)>",
                              before)
            name = re.sub(r"\s+", " ", html.unescape(
                re.sub(r"<[^>]+>", " ", head[-1]))).strip() if head else "a list"
            out.append((name[:40], pairs))
    return out


def rankings_repeated(body: str) -> tuple:
    """(the pairs of blocks that rank the same things, how many ranked blocks
    were read at all).

    The second number is returned so the caller can tell "nothing is repeated"
    from "nothing was found", which on this project is the difference between
    a pass and a check that has quietly stopped working.
    """
    blocks = rankings_on(body)
    repeats = []
    for i, (name_a, a) in enumerate(blocks):
        for name_b, b in blocks[i + 1:]:
            # The first few settle it: two rankings that agree on their top
            # five and then diverge are still the same measurement, one of
            # them merely cut shorter than the other.
            depth = min(5, len(a), len(b))
            if depth >= 3 and a[:depth] == b[:depth]:
                repeats.append((f"“{name_a}”", f"“{name_b}”"))
    return repeats, len(blocks)


def one_question_is_asked_by_one_control(base: str) -> list:
    """"we have so much redundancy in these ways: like why filter by decade
    when we have the little date thing? can we do a big check on all these
    pages for weird redundant/annoying extra stuff", and "idk just feels like
    we have so many old bits and bots stuck on these pages".

    The person page had THREE controls for time: a year slider, a From/To pair
    and the decade chips. It also had dropdowns for place and act type beside
    chips that named the same places and the same act types. Nobody added a
    duplicate on purpose; each was reasonable when it went in, and nothing
    afterwards asked whether the last one had made an earlier one pointless.
    That is what accumulates, so the check has to be the general rule rather
    than a list of the four controls that were removed.

    TWO RULES, and neither needs a vocabulary of this site's controls.

      1. ONE JOB, ONE CONTROL. Every control is read for the query key it
         sets, that key is mapped to the question it asks, and a page may
         offer only one control per question. Controls inside a single form
         count once between them: they are submitted together, so they
         combine rather than compete, which is why the search page's filter
         panel is one control and not eight.

      2. A CONTROL ACTS ON THE RECORD, NOT ON THE SAMPLE. A dropdown or a
         slider outside any form can only be worked by script, and script can
         only reach the rows already rendered. Both these pages cap that at
         five hundred. So on a page that says it is showing the first N of M,
         such a control looks like a filter over M and is a filter over N,
         which is worse than no filter: the reader cannot see that the answer
         is wrong. Links and form submits are exempt because they go back to
         the server, which holds all of M.

      3. ONE RANKING, PRINTED ONCE. The rules above read controls, and the
         same complaint arrives as CONTENT too: the person page carried the
         same ten place names with the same ten numbers in the same order in
         two blocks, "Issued at" and "Top places". Neither is a control, so
         neither rule saw it. Any two blocks whose ranked (name, number) pairs
         agree are one list printed twice, whatever they are headed and
         wherever they link, so the ranking itself is the fingerprint.

    WHERE IT LOOKS. At the pages the site itself offers, found by following
    its own indexes, so this keeps working as the corpus changes and cannot be
    satisfied by a slug typed in here. The reading area only: the masthead,
    the footer and the report-a-problem form are chrome, and a form that files
    a report is not a filter.
    """
    bad = []
    home = get(base, "/")
    if not arrived(home):
        return ["/ did not arrive, so nothing below was checked"]
    paths = ["/", "/browse", "/coverage", "/search?q=abbot"]
    for index, pattern in (("/people", r'href="(/person/[a-z0-9\-]+)"'),
                           ("/places", r'href="(/place/[a-z0-9\-]+)"'),
                           ("/families", r'href="(/family/[a-z0-9\-.]+)"')):
        found = re.findall(pattern, get(base, index))
        # The BIGGEST record of each kind, which is the one these pages are
        # sorted by and the one an accumulated control is worst on. A place
        # named twice never grew the apparatus that Westminster did.
        paths.extend(list(dict.fromkeys(found))[:2])
    # An entry slug carries the Internet Archive identifier it was read from,
    # so it holds underscores and dots; a pattern of letters and hyphens
    # matched none of them, and the check that made that mistake read no entry
    # page at all and reported a pass.
    entry = re.search(r'href="(/entry/[A-Za-z0-9_.\-]+)"', home)
    if entry:
        paths.append(entry.group(1))
    else:
        bad.append("the home page offers no entry, so no entry page was read")

    looked = controls_seen = rankings_seen = 0
    for path in paths:
        markup = get(base, path)
        if not arrived(markup):
            continue
        main = re.search(r"(?s)<main\b.*?</main>", markup)
        if not main:
            bad.append(f"{path}: no <main>, so this check read nothing on it")
            continue
        # The report form is not a filter, and it is the only <form> on a
        # reading page that posts. Dropped by what it DOES, not by its class.
        body = re.sub(r'(?s)<form[^>]*method="post".*?</form>', " ",
                      main.group(0))
        looked += 1

        asks = controls_asking(body)
        loose = re.sub(r"(?s)<form\b.*?</form>", " ", body)
        controls_seen += sum(len(v) for v in asks.values())
        for job, shapes in sorted(asks.items()):
            if len(shapes) > 1:
                bad.append(f"{path}: {len(shapes)} controls ask \"{job}\": "
                           + ", ".join(sorted(shapes)))

        # Rule 2. A script-only filter over a list the page says is cut.
        cut = re.search(r"Showing\s+the\s+\w+\s+([\d,]+)\s+of\s+([\d,]+)",
                        visible(body))
        if cut and (re.search(r"<select", loose)
                    or re.search(r'<input[^>]*type="range"', loose)):
            bad.append(f"{path}: a control that only script can work, on a"
                       f" page showing {cut.group(1)} of {cut.group(2)}: it"
                       f" filters the {cut.group(1)}, not the record")

        # Rule 3. The same ranking printed twice.
        repeats, n_blocks = rankings_repeated(body)
        rankings_seen += n_blocks
        for a, b in repeats:
            bad.append(f"{path}: one ranking printed twice, as {a} and as {b}")

    if not looked:
        return bad + ["no page arrived, so this check is not checking anything"]
    # A check that matches nothing reports a pass, and each rule above would
    # have been green on a site whose controls or lists had merely been
    # renamed. So each says how much it actually saw.
    if not controls_seen:
        bad.append(f"none of the {looked} pages walked carries a single"
                   f" control this check can see: the selectors have stopped"
                   f" matching, so rules 1 and 2 checked nothing")
    if not rankings_seen:
        bad.append(f"none of the {looked} pages walked carries a ranked list"
                   f" this check can see, so rule 3 checked nothing")
    return sorted(set(bad))[:10]


def _person_pages(base: str, marker: str, limit: int = 3, tab: str = "",
                  stop: str = r"</section>"):
    """(slug, page, the block under `marker`) for the busiest records.

    /people is sorted by how much the corpus holds, so its first page is where
    the apparatus this file checks actually accumulates. Yields nothing rather
    than guessing a slug, and every caller counts what it looked at: a check
    that examined no page must say so instead of reporting a pass.

    `tab` and `stop` exist because a person's record is no longer one page. It
    is a profile with three sub-pages beside it -- entries, connections, the
    printed index -- and through September the blocks this file watches moved
    out onto them: the lives to connections, the index apparatus to its own
    page. A caller says which of them it is about. `stop` is how the block
    ends, because a fold closes on </details> where a section closes on
    </section>, and a caller that gets that wrong reads either nothing or the
    whole rest of the page.
    """
    index = get(base, "/people")
    if not arrived(index):
        return
    seen = 0
    for slug in dict.fromkeys(re.findall(r'href="/person/([a-z0-9\-]+)"', index)):
        page = get(base, f"/person/{slug}{tab}")
        if not arrived(page):
            continue
        head = re.search(marker, page)
        if not head:
            continue
        rest = page[head.end():]
        end = re.search(stop, rest)
        yield slug, page, (rest[:end.start()] if end else rest)
        seen += 1
        if seen >= limit:
            return


def _office_rows(block: str) -> list:
    """(where the row links, the office as printed, the count beside it) for
    one person's Offices held.

    Shared, because the two checks below read the same roster and a pattern
    written out twice goes stale twice. It has gone stale once already: the
    roster became a fold of chips, so the anchor gained a class in front of its
    href and the label gained a <span> inside it, and a pattern anchored on
    `<a href="/office/` followed by `([^<]+)</a>` matched not one row on any
    page on the site. Read loosely for that reason: any anchor into /office/,
    its text with the count taken out of it, and the count on its own.
    """
    out = []
    for m in re.finditer(
            r'(?s)<a\b[^>]*href="(/office/[a-z0-9\-]+[^"]*)"[^>]*>(.*?)</a>',
            block):
        inner = m.group(2)
        label = one_line(re.sub(r'(?s)<span class="n"[^>]*>.*?</span>', " ",
                                inner))
        count = re.search(r'class="n"[^>]*>\s*([\d,]+)', inner)
        if label:
            out.append((m.group(1), label, count.group(1) if count else ""))
    return out


def one_office_however_it_is_spelled(base: str) -> list:
    """"1325 to 1463 Earl of Pembroke 351 · 1346 to 1347 Earl of Penbruch 4 ·
    1351 Earl of Pem 1", and then the page's own warning that "3 of the 3
    dated offices here run across the same years as another, so some of them
    will belong to different men of one name".

    One earldom, scanned three ways, listed as three offices and then used as
    evidence that there were three men. The rule this is an instance of:

      1. NO TWO ROWS OF ONE ROSTER ARE SPELLINGS OF ONE OFFICE. Which
         spellings are one office is not decided here: it is read from
         `data/aalt/title_merges.csv`, the file `etl.offices` folds by and a
         curator owns, so this check improves as that file does and knows no
         Pembroke of its own.
      2. A COUNT BESIDE A LINK IS THE LENGTH OF WHAT THE LINK OPENS. The row
         said 351 where the entries behind it are 295, because one counts
         title mentions and the other counts entries.

    WHERE THE ROSTER IS. It was a dated list under an "Offices held" heading;
    it is now a fold of that name under the entries, each office a chip with
    its count on it, and each chip opens the office's own page at the row for
    this person. So rule 2 follows the link the chip actually offers and holds
    the number on the chip against the number on the row it lands on.

    AND AGAINST THE ENTRIES. That pair can agree and still both be wrong,
    because they come off the same denormalised column; the drift rule 2 was
    written for is between a count of title mentions and a count of entries,
    which are two different questions asked in two different places. The
    record's own entries page names the same offices in its Ways in panel and
    counts them its own way, so where both name an office they have to agree,
    and this holds them against each other as well.
    """
    from etl.offices import load_merges
    merges = load_merges()
    if not merges:
        return ["title_merges.csv settles no office spelling, so this checked"
                " nothing: run python3 -m etl.offices --record-folds"]
    bad, looked = [], 0
    for slug, _page, block in _person_pages(
            base, r">Offices held[ <]", stop=r"</details>"):
        rows = _office_rows(block)
        if not rows:
            bad.append(f"/person/{slug}: an Offices held fold over no rows")
            continue
        looked += 1
        heads: dict = {}
        for _href, label, _n in rows:
            name = label.lower()
            head = merges.get(name, name)
            if head in heads:
                bad.append(f"/person/{slug}: '{heads[head]}' and '{label}' are"
                           f" spellings of one office, listed as two")
            heads[head] = label
        # the busiest two rows: every row is a page fetch, and the site's own
        # rate bucket is what this run has to live inside
        for href, label, n in [r for r in rows if r[2]][:2]:
            path, _, anchor = html.unescape(href).partition("#")
            page = get(base, path)
            at = page.find(f'id="{anchor}"') if anchor else -1
            opened = (re.search(r'class="roster-n">\s*([\d,]+)', page[at:])
                      if at >= 0 else None)
            if not opened:
                # Not only unmeasurable: unreachable. The chip deep-links a row
                # on the office page by its anchor, and a busy office pages its
                # holders, so a reader who is not on page one lands on somebody
                # else's list with no way to the row the chip was about.
                bad.append(f"/person/{slug}: '{label}' opens {href} and the"
                           f" page it lands on carries no row for this person,"
                           f" so the {n} on it leads nowhere and answers to"
                           f" nothing")
            elif opened.group(1) != n:
                bad.append(f"/person/{slug}: '{label}' says {n} entries and the"
                           f" page it opens says {opened.group(1)}")
        # The same offices, counted by the record's own list of entries. One
        # fetch, not one per office, because the panel names them all at once.
        ways = dict(re.findall(
            r'href="/person/' + re.escape(slug) + r'/entries\?office=([a-z0-9\-]+)"'
            r'[^>]*>[^<]*<span class="freq">([\d,]+)<',
            get(base, f"/person/{slug}/entries")))
        for href, label, n in rows:
            office = html.unescape(href).partition("#")[0].rsplit("/", 1)[-1]
            if n and office in ways and ways[office] != n:
                bad.append(f"/person/{slug}: '{label}' is {n} on the record's"
                           f" offices and {ways[office]} on its entries, so one"
                           f" of them is not counting entries")
    if not looked:
        bad.append("no person page on /people lists an office, so this checked"
                   " nothing: fix the check, not the page")
    return bad


# THE WORDS A PRINTED-INDEX LINE IS CUT ON. An index line runs "Despenser,
# Hugh le, the elder, earl of Winchester, 231, 445" and the page numbers are
# stripped off it, so whatever is left ends wherever the numbers began. A
# phrase that ends on one of these has been cut at a page reference; both rules
# below are about that, so they share the one list.
CUT_WORDS = {"of", "to", "in", "by", "for", "with", "from", "on", "at",
             "and", "or", "the", "a", "an", "de", "le", "la", "du", "del"}
# The same damage arrives from the other end, and not all of these words can do
# it. "the elder" and "a knight" are things the editors do call people; "of
# Richards Castle", "de Hertford" and "le the younger" are one line's tail
# filed as though it were the line, so the articles come out of the set that
# tests the opening word and nothing else does.
# "of" is NOT a cut when it OPENS a phrase, whatever it means at the end.
# Measured over 60,000 printed-index descriptions: 6,934 of them (11.6%)
# begin "of X" and they are the editors' ordinary place qualifier, "of
# Southampton, merchant", "of Yarmouth". The phrases that really are the
# tail of a sheared line begin on a NAME particle instead, "de Osgodby",
# "le the younger", and there are 1,990 of those (3.3%). Treating the
# first group as damage would throw away real evidence to catch the
# second, so the rule is narrowed rather than the page changed.
OPENING_CUT_WORDS = CUT_WORDS - {"the", "a", "an", "of"}


def _index_notes(page: str) -> list:
    """Every phrase a printed-index page sets out as the editors' own words.

    One `.n` span carries three different things on this page -- how many
    citations a spelling has, the county the editors filed it under, and the
    note they wrote beside it -- and only the count is not a statement about
    the person. So the count is taken out by its own wording, the site's own
    "could not be read off the scan" caveat with it, and what is left is split
    on the commas the template joined it with.

    Shared by the two rules below because they read the same words and had
    drifted into reading them two ways: the older one was still looking for the
    sentence "They call this person ...", which was the profile's one-line
    summary of exactly this, and which no longer exists anywhere on the site.
    """
    out = []
    for block in re.findall(r'(?s)<ul class="cites">(.*?)</ul>', page):
        for item in re.findall(r"(?s)<li>(.*?)</li>", block):
            for span in re.findall(r'(?s)<span class="n"[^>]*>(.*?)</span>',
                                   item):
                text = one_line(span)
                if (not text or text == "listed, no page given"
                        or re.match(r"^[\d,]+ citations? in ", text)
                        or text.startswith("the editors' note here")):
                    continue
                out.extend(p.strip() for p in text.split(", ") if p.strip())
    return out


def the_index_apparatus_is_a_line_and_a_link(base: str) -> list:
    """"we need dropdown if interested in indexing", and then: "let's not do
    dropdowns ... i want things to be linked in a useful way ... (can we just
    link them to a search?)".

    Seven rows of index citations, most of them saying the same thing, stood
    above the entries a reader came for, and two of them printed scan damage
    as though the editors had written it: "carl of Pembroke" is earl, and
    "earl of Pem- Haughley" is a word broken at a column edge with the next
    headword glued to it.

    Three rules, none of them about this person:

      1. THE APPARATUS IS A LINE, NOT A LIST, ABOVE THE ENTRIES. The reading
         page may not carry it.
      2. THE LIST IS A LINK, AND THE COUNT ON IT IS REAL. It is one link away
         from the record, and what it promises is what it sets out.
      3. NOTHING IS PRINTED AS AN EDITORIAL STATEMENT THAT IS NOT ONE. A
         phrase the editors are said to have written never ends mid-phrase,
         never begins on the tail of one, and never carries a word broken at a
         column edge.

    WHERE THE APPARATUS IS NOW, and why this stopped checking anything. The
    site did more than was asked: the rows are not a line above the entries,
    they are a page of their own at /person/X/index, reached by a tab. So rule
    1 is asked of the reading page, which must not have kept a copy, and rule 2
    of the page that now holds it. A check still reading the profile found no
    apparatus there and correctly refused to call that a pass.

    Rule 3 loses one test in the move and is no weaker for it. It used to
    require that a capacity begin with a word `etl.relations` knows, which was
    a stand-in for "this is not a cut line" and worked while the profile
    printed capacities only. The page prints the editors' whole note now --
    appellations ("the elder"), ordinals ("second earl of Northumberland"),
    counties -- and that vocabulary of 88 role words rejects all of those,
    which is a check crying wolf rather than a check. The thing it was standing
    in for is tested directly instead, at both ends of the phrase.
    """
    bad, looked, seen = [], 0, 0
    for slug, page, _block in _person_pages(
            base, r">How the editors indexed this name</h\d>", tab="/index",
            stop=r'<div class="page-foot"'):
        looked += 1
        profile = get(base, f"/person/{slug}")
        if not arrived(profile):
            bad.append(f"/person/{slug}: the record itself did not arrive, so"
                       f" whether it still carries the apparatus is unknown")
            continue
        # 1. not above the entries a reader came for
        if re.search(r">How the editors indexed this name</h\d>", profile):
            bad.append(f"/person/{slug}: the index apparatus is back on the"
                       f" reading page")
        # 2. one link away, and the count on it is real. What it promises is
        # what it holds: the citations it sets out under each spelling have to
        # add up to the number at the head of the page, which is the only
        # number a reader has to go on.
        if f'href="/person/{slug}/index"' not in profile:
            bad.append(f"/person/{slug}: the record offers no way to the"
                       f" citations the editors printed")
        promised = re.search(r"<b>([\d,]+)</b>\s*citation", page)
        holds = sum(int(n.replace(",", "")) for n in re.findall(
            r'class="n"[^>]*>\s*([\d,]+) citations? in ', page))
        if not promised:
            bad.append(f"/person/{slug}/index: sets out citations and states no"
                       f" count of them, so nothing on it answers to anything")
        elif int(promised.group(1).replace(",", "")) != holds:
            bad.append(f"/person/{slug}/index: promises {promised.group(1)}"
                       f" citations and sets out {holds:,}")
        # 3. nothing printed as an editorial statement that is not one
        for phrase in _index_notes(page):
            seen += 1
            words = [w.strip(".,'’").lower() for w in phrase.split()]
            if len(words) > 1 and words[0] in OPENING_CUT_WORDS:
                bad.append(f"/person/{slug}: \"{phrase}\" is printed as the"
                           f" editors' own word and opens on"
                           f" \"{words[0]}\", so it is the tail of a line and"
                           f" not the line")
            if words[-1:] and words[-1] in CUT_WORDS and len(words) > 1:
                bad.append(f"/person/{slug}: \"{phrase}\" stops mid-phrase")
            if re.search(r"\w-\s+\S", phrase):
                bad.append(f"/person/{slug}: \"{phrase}\" carries a word"
                           f" broken at a column edge")
    if not looked:
        bad.append("no person page on /people shows a printed-index line, so"
                   " this checked nothing: fix the check, not the page")
    elif not seen:
        bad.append(f"the {looked} printed-index pages walked print no editors'"
                   f" note at all: the selector has stopped matching, so rule 3"
                   f" checked nothing")
    return sorted(set(bad))[:10]


# ------------------------------------------------- the night of 10-11 August
#
# Twenty five more complaints arrived between the evening of the 10th and the
# morning of the 11th. They were read, routed to agents, reported back as
# done, and relayed to the owner as done. Not one of them was written into
# this file, so not one of them was ever fetched and looked at, and the
# failure this whole file exists to prevent happened anyway -- by the single
# route the file did not cover. Not a check that was wrong: a complaint that
# was never entered. Everything below is that omission repaired.
#
# Several of these are the second or third time of asking. Where an earlier
# check above already watches part of the same ground and passes, the new one
# says why it passed and what it could not see, because "there is a check for
# that" is exactly the sentence that let these through.


def _corpus_candidates() -> list:
    """Where the served corpus might be, best first.

    This file usually runs from a worktree, where web.config resolves to the
    small fixture database rather than the served corpus. A fixture answers
    every query and knows almost nothing, which quietly turns a check into one
    that finds nothing and reports a pass. Callers try these in order and use
    the first that holds real data; if none does, they say so rather than pass.
    """
    main_checkout = re.sub(r"/\.claude/worktrees/[^/]+/?$", "", ROOT)
    candidates = [os.environ.get("ROLLS_DB")]
    try:
        from web.config import Settings
        candidates.append(Settings().db_path)
    except Exception:
        pass
    return candidates + [os.path.join(d, "data", "rolls_public_demo.db")
                         for d in dict.fromkeys([ROOT, main_checkout])]


def _corpus_places() -> dict:
    """Every spelling the corpus holds for a place, mapped to the place.

    VOCABULARY ONLY. Which spellings are one place is a question this project
    has already answered and stored, and restating any of it here would be
    both the hardcoding the owner has objected to repeatedly and a copy that
    rots. Nothing below takes a verdict from this dict: it decides only which
    pairs of names on the page are worth comparing, and what settles a
    complaint is always the fetched page.

    Read-only, and empty rather than raising if the corpus is not beside the
    checker, so pointing --base at a machine this file is not on degrades to
    "this checked nothing" instead of to a false pass.
    """
    import sqlite3
    # This file usually runs from a worktree, where web.config resolves to the
    # small fixture database rather than the served corpus. A fixture answers
    # every query and knows almost no place, which would quietly turn the
    # check below into one that finds nothing and reports a pass. So the
    # candidates are tried in order and the first one holding a real place
    # vocabulary wins, and if none does the caller is told, not passed.
    for db in _corpus_candidates():
        if not db or not os.path.exists(db):
            continue
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            rows = con.execute(
                "SELECT lower(v.variant_name), l.slug FROM location_variants v"
                " JOIN locations l ON l.id = v.location_id").fetchall()
            # Canonical names last: a place's own name wins any collision.
            rows += con.execute(
                "SELECT lower(canonical_name), slug FROM locations").fetchall()
        except sqlite3.Error:
            continue
        finally:
            con.close()
        if len(rows) >= 100:
            return dict(rows)
    return {}


def nobody_is_their_own_parent(base: str) -> list:
    """"can we fix the datafault there? and also eg. having a husband and son
    with the same name is OK" (11 August).

    The second half is the instruction, and it forbids the easy fix. Hugh le
    Despenser's page says he is the child of Hugh le Despenser and the parent
    of Hugh le Despenser, eight times, each one linking back to the page it
    is printed on; John de Insula's says it five times. The tempting repair
    is to drop kin whose name matches, and the owner ruled that out in
    advance: a father and a son of one name is the ordinary case in these
    rolls, not the fault. The fault is the LINK. Two men are being written
    down as one record, and that record is then related to itself.

    So the rule is about identity, not about names: no relationship may point
    at the record it is stated on. It needs no vocabulary of kin words beyond
    the ones the corpus already uses, and it stays true after any split.
    """
    from etl.relations import KIN_WORDS
    kin = "|".join(sorted((set(KIN_WORDS) | {"child", "parent"}),
                          key=len, reverse=True))
    bad, looked, rows_seen = [], 0, 0
    index = get(base, "/people")
    if not arrived(index):
        return ["/people did not arrive, so this checked nothing"]
    for slug in list(dict.fromkeys(
            re.findall(r'href="/person/([a-z0-9\-]+)"', index)))[:3]:
        page = get(base, f"/person/{slug}")
        if not arrived(page):
            continue
        looked += 1
        rows = re.findall(
            r'(?i)\b(%s)\s+of\s*<a[^>]+href="/person/([a-z0-9\-]+)"' % kin,
            page)
        rows_seen += len(rows)
        for word, other in rows:
            if other == slug:
                bad.append(f"/person/{slug}: the page says this record is"
                           f" \"{word} of\" itself")
    if not looked:
        return ["no person page arrived, so this checked nothing"]
    if not rows_seen:
        # A check that matches nothing reports a pass, and this one would
        # look identical on a site that had merely renamed its kin markup.
        bad.append(f"the {looked} busiest person pages state no kin at all:"
                   f" the selector has stopped matching, so this check is not"
                   f" checking anything")
    return sorted(set(bad))


def folio_apparatus_is_not_a_spelling(base: str) -> list:
    """"i want some kind of nice bracket extraction thing. see also for
    example "Lateran. (f. 158(/.)" x2 ... the (f. XX) is NOT just an
    alternative spelling but sould be extracted" (10 August).

    The papal registers print the folio of the register beside the place the
    letter was dated from, and the parser kept the whole string as the place.
    So "Avignon" is filed under a hundred and more different "spellings", of
    which the differing part is a folio number, and the place page prints
    them at the reader as though the editors had spelled the town a hundred
    ways.

    The general rule, needing no vocabulary: A PLACE NAME DOES NOT CONTAIN A
    NUMBER. Whatever the bracket looks like after the scan mangled it -- "(f.
    54</.)", "(£. 183d.)", "Cf. 172d.)", "(fragment, f . 9.)" -- the digits
    are the giveaway, and no place in these rolls is named with a digit. That
    makes the check indifferent to how badly the apparatus was scanned, which
    a pattern for "(f." would not be.
    """
    index = get(base, "/places")
    if not arrived(index):
        return ["/places did not arrive, so this checked nothing"]
    bad, looked, spellings_seen = [], 0, 0
    for slug in list(dict.fromkeys(
            re.findall(r'href="/place/([a-z0-9\-]+)"', index)))[:5]:
        page = get(base, f"/place/{slug}")
        if not arrived(page):
            continue
        looked += 1
        spellings = re.findall(r"[“]([^”]{2,60})[”]",
                               visible(page))
        spellings_seen += len(spellings)
        numbered = [s for s in spellings if re.search(r"\d", s)]
        if numbered:
            bad.append(f"/place/{slug}: {len(numbered)} of its"
                       f" {len(spellings)} spellings carry a number, so they"
                       f" are apparatus and not spellings"
                       f" ({'; '.join(numbered[:3])})")
    if not looked:
        return ["no place page arrived, so this checked nothing"]
    if not spellings_seen:
        bad.append(f"the {looked} busiest place pages quote no spelling at"
                   f" all: the selector has stopped matching, so this check"
                   f" is not checking anything")
    return bad


def the_editors_word_is_a_description(base: str) -> list:
    """"How the editors indexed this name ... They call this person gift to.
    ... SO MUCH RANDOM TEXT THAT DOESN'T MAKE SENSE!!!!!!" (10 August), and
    with it: "really need this to be intuitive for your average genealogy mom
    and useful for academics at the same time".

    "gift to" is not what anyone calls a person. It is the tail of a printed
    index line, cut at a page reference, and 77 index rows carry it. The line
    on the page then reads as a sentence about a human being, which is what
    makes it nonsense rather than merely untidy.

    There is already a check above, from 8 August, that tests this line, and
    it passes: it rejects a phrase that stops at " of" and this one stops at
    " to". Fixing the preposition that had been complained about, and not the
    class it belongs to, is the whole of why this complaint came back. So the
    rule here is the class: a phrase the site prints as the editors' own
    description of a person may not END on a function word (it is cut), and
    may not BE one (it is apparatus -- "the", "q.v", a stray column letter).

    WHERE THE WORDS ARE NOW. The sentence "They call this person ..." was the
    profile's summary of the printed index, and the printed index moved to a
    page of its own. Nothing was summarised there: the page prints the editors'
    note beside each spelling and each citation, which is the same words with
    the sentence taken off. So this reads them off that page, through the same
    reader the check above uses, and a pattern hunting a sentence that is in no
    template on the site stops standing in for the rule.
    """
    # "de", "le" and "la" are in the shared set because a phrase that stops on
    # one has stopped in the middle of a name: /person/henry-de-percy's index
    # says the editors called it "Henry de".
    dangling = CUT_WORDS
    apparatus = dangling | {"q.v", "g.v", "qv", "ib", "ibid", "cont", "see"}
    # "his son" is nobody's description of anybody: it is the relational tail
    # of a printed index line, standing where a description should be, and it
    # is the same nonsense as "gift to" arriving from the other end of the
    # line.
    possessive = {"his", "her", "their", "its"}
    bad, looked, phrases_seen = [], 0, 0
    for slug, page, _block in _person_pages(
            base, r">How the editors indexed this name</h\d>", tab="/index",
            stop=r'<div class="page-foot"'):
        looked += 1
        for phrase in _index_notes(page):
            if phrase.startswith("and "):
                continue
            phrases_seen += 1
            words = [w.strip(".,'’").lower() for w in phrase.split()]
            if not words:
                continue
            if words[-1] in dangling and len(words) > 1:
                bad.append(f"/person/{slug}: the page says the editors call"
                           f" this person \"{phrase}\", which stops on"
                           f" \"{words[-1]}\" and is a line cut at a page"
                           f" reference, not a description of anyone")
            elif words[0] in possessive:
                bad.append(f"/person/{slug}: the page says the editors call"
                           f" this person \"{phrase}\", which describes"
                           f" somebody else's relation to a third party, not"
                           f" this person")
            elif len(words) == 1 and words[0] in apparatus:
                bad.append(f"/person/{slug}: the page says the editors call"
                           f" this person \"{phrase}\", which is index"
                           f" apparatus, not a description of anyone")
    if not looked:
        return ["no person page shows a printed-index line, so this checked"
                " nothing"]
    if not phrases_seen:
        bad.append(f"the {looked} person pages walked print no editors'"
                   f" description at all: the selector has stopped matching,"
                   f" so this check is not checking anything")
    return sorted(set(bad))[:8]


def an_office_roster_folds_its_spellings(base: str) -> list:
    """"1325 to 1463 Earl of Pembroke 351 entries / 1346 to 1347 Earl of
    Penbruch 4 entries / 1351 Earl of Pem 1 entry" (10 August).

    There is a check for this above, and it passes, and the complaint is
    still on the page. It folds by data/aalt/title_merges.csv. That file
    settles 114 spellings under 111 heads, against 8,531 offices in the
    corpus, and two of the 114 rows are "earl of pem" and "earl of penbruch"
    -- the exact two strings the owner typed. The example was fixed and the
    rule was not, and a check that folds only by the curator's file cannot
    ever report an office the curator has not already reached. That is the
    quick patch this file was written to expose, so the same complaint is put
    a second way here, asked of the corpus instead of the curator.

    Hugh le Despenser's roster today lists "Earl of Winchester" (236
    entries), "Earl of Wyncestre" (1) and "Earl of Win" (2) as three offices
    at three different URLs, and the page then reasons from the overlap that
    they belong to different men.

    AN OFFICE IS A TITLE AND A PLACE, so two rows of one roster are one
    office when the titles are equal and the places are spellings of one
    place. Which spellings are one place is not decided here either: it comes
    from the corpus's own location_variants, the table the place pages are
    built from, so this improves as the place data does and knows no
    Winchester of its own. It matters that the test is place identity and not
    spelling distance: "Earl of Warwick" and "Earl of Berwick" are two
    letters apart and are two different earldoms, and any distance rule wide
    enough to tie Wyncestre to Winchester ties those two as well.

    Second, TRUNCATION. A place of three letters or fewer that is the opening
    of a longer place on the same roster is the scan losing the rest of the
    word, not a place.
    """
    places = _corpus_places()
    if not places:
        return ["the corpus is not readable beside this checker, so which"
                " spellings are one place could not be asked and this checked"
                " nothing"]
    bad, looked, rows_seen = [], 0, 0
    # The same roster the check above reads, through the same shared reader:
    # it is a fold of chips now rather than a dated list under a heading, and
    # the two checks must never disagree about what a row is.
    for slug, _page, block in _person_pages(
            base, r">Offices held[ <]", stop=r"</details>"):
        looked += 1
        rows = _office_rows(block)
        rows_seen += len(rows)
        seen: dict = {}
        for _href, label, _n in rows:
            title, _, place = label.partition(" of ")
            if not place:
                continue
            key = (title.lower(), places.get(place.lower()))
            if key[1] and key in seen:
                bad.append(f"/person/{slug}: \"{seen[key]}\" and \"{label}\""
                           f" name one place and are listed as two offices")
            elif key[1]:
                seen[key] = label
            for other in [lbl for _h, lbl, _c in rows]:
                o_title, _, o_place = other.partition(" of ")
                if (other != label and o_title.lower() == title.lower()
                        and len(place) <= 3
                        and o_place.lower().startswith(place.lower())):
                    bad.append(f"/person/{slug}: \"{label}\" is \"{other}\""
                               f" with the rest of the word lost in the scan,"
                               f" listed as an office of its own")
    if not looked:
        return ["no person page shows an Offices held block, so this checked"
                " nothing"]
    if not rows_seen:
        bad.append(f"the {looked} person pages walked list no office at all:"
                   f" the selector has stopped matching, so this check is not"
                   f" checking anything")
    return sorted(set(bad))[:8]


def the_front_page_is_not_the_coverage_page(base: str) -> list:
    """"yeah and also add cleaning up the front page too (again we have like
    too much text or stuff that's on other pages already!)" (10 August), and
    then, explicitly: "i want the 'what is here/not here' on its own page NOT
    the front page (as I hinted before)".

    "As I hinted before" is the part that matters: this is the second time of
    asking, and the coverage page already exists at /coverage. The front page
    keeps a full copy of its table anyway -- eight record series, their entry
    counts, their spans -- followed by the five paragraphs of what is not
    here. So a reader meets the whole apparatus before the search box has
    done anything, and the two copies can now disagree.

    The check is content, not markup, so it survives the restyling that is
    going on around it: whatever /coverage prints as its own subject may not
    be reprinted on the front page. It reads the series and their counts off
    /coverage and looks for them on /, rather than knowing any series name of
    its own, and it fails first if /coverage has stopped printing them, since
    then it is watching nothing.
    """
    cover = get(base, "/coverage")
    home = get(base, "/")
    if not arrived(cover) or not arrived(home):
        return ["/coverage or / did not arrive, so this checked nothing"]
    pairs = re.findall(r"([A-Z][A-Za-z .]{4,40}?Rolls|[A-Z][A-Za-z .]{4,40}?"
                       r"Registers|Inquisitions [A-Za-z ]{3,20}?)\s+([\d,]{4,})",
                       visible(cover))
    series = {name.strip(): count for name, count in pairs}
    if len(series) < 3:
        return ["/coverage no longer prints its series and their counts, so"
                " this check cannot tell whether the front page is repeating"
                " it: fix the check, not the page"]
    main = re.search(r"(?s)<main\b.*?</main>", home)
    if not main:
        return ["/ has no <main>, so this checked nothing"]
    text = visible(main.group(0))
    repeated = [n for n, c in series.items() if n in text and c in text]
    bad = []
    if len(repeated) >= 3:
        bad.append(f"/: the coverage page's own table is reprinted here,"
                   f" {len(repeated)} series and counts of it"
                   f" ({', '.join(sorted(repeated)[:4])})")
    if re.search(r"What is not here", text):
        bad.append("/: \"What is not here\" is still a section of the front"
                   " page, and it has its own page at /coverage")
    return bad


def every_reading_reaches_its_scan(base: str) -> list:
    """"yeah worst come to worse just comimt to a scan (eg. see the volume?
    and not sure why SO MANY have none to even link to ? wow!)" (10 August),
    said straight after asking for the image button back.

    203,394 of the 577,718 entries served -- 35 per cent -- carry neither a
    page number nor a leaf, so there is no way from the reading back to the
    scan it was read off. The owner's own fallback is in the complaint and is
    the thing to check: WORST COME TO WORST, THE VOLUME. An entry whose page
    is unknown can still name the book it came out of and link it, and then
    every reading on the site is traceable, which is the promise the front
    page makes ("Each entry links to the scanned page it was read from, so
    any word can be checked").

    So: an entry page must offer a route to the scan -- the page image, or
    failing that the volume in the archive it was scanned from. Walks entries
    the site itself offers rather than slugs typed in here.
    """
    index = get(base, "/people")
    if not arrived(index):
        return ["/people did not arrive, so this checked nothing"]
    first = re.search(r'href="/person/([a-z0-9\-]+)"', index)
    if not first:
        return ["/people offers no person, so this checked nothing"]
    listing = get(base, f"/person/{first.group(1)}/entries")
    if not arrived(listing):
        return [f"/person/{first.group(1)}/entries did not arrive, so this"
                f" checked nothing"]
    slugs = list(dict.fromkeys(
        h.split("?")[0] for h in
        re.findall(r'href="(/entry/[A-Za-z0-9_.\-]+(?:\?[^"]*)?)"', listing)))
    bad, looked = [], 0
    for path in slugs[:5]:
        page = get(base, path)
        if not arrived(page):
            continue
        looked += 1
        if not (re.search(r'src="[^"]*/facsimile/', page)
                or re.search(r'href="https?://[^"]*archive\.org/', page)):
            bad.append(f"{path}: no route back to the scan, neither the page"
                       f" image nor the volume it was read from")
    if not looked:
        return ["no entry page arrived, so this checked nothing"]
    if len(bad) == looked:
        # Every page failing is what a broken selector looks like as well as
        # what a real fault looks like, and the two must not be reported the
        # same way. So one entry the site's own front page offers is opened
        # as a control: if that one has its scan, the selector works and the
        # sample above is telling the truth.
        home = get(base, "/")
        control = re.search(r'href="(/entry/[A-Za-z0-9_.\-]+)"', home)
        proof = get(base, control.group(1)) if control else ""
        if not (re.search(r'src="[^"]*/facsimile/', proof)
                or re.search(r'href="https?://[^"]*archive\.org/', proof)):
            return [f"all {looked} entries sampled lack a scan AND so does"
                    f" the one the front page offers: this may be the"
                    f" selector, not the corpus. Fix this check first."]
        bad.append(f"all {looked} entries sampled lack a scan; {control.group(1)}"
                   f" has one, so the selector is sound and this is the corpus")
    return bad


def a_page_says_how_to_cite_it(base: str) -> list:
    """"we also want to add a standardised "cite as ..." button" (10 August).

    Standardised is the word doing the work. An office page ends with a
    citation line today; an entry page, which is the thing a reader would
    actually cite, has none, and neither has a person page. One page out of
    three is not a standard, it is the same one-page fix this file keeps
    finding.

    The check looks at the three kinds of page a reader lands on, and one of
    them is the office page that already has the line: if that one stops
    matching too, the failure is in this check and it says so rather than
    reporting three pages broken.
    """
    paths, bad = [], []
    home = get(base, "/")
    if not arrived(home):
        return ["/ did not arrive, so this checked nothing"]
    entry = re.search(r'href="(/entry/[A-Za-z0-9_.\-]+)"', home)
    if entry:
        paths.append(entry.group(1))
    else:
        bad.append("/ offers no entry, so no entry page was read")
    for index, pattern in (("/people", r'href="(/person/[a-z0-9\-]+)"'),
                           ("/titles", r'href="(/office/[a-z0-9\-]+)"')):
        found = re.search(pattern, get(base, index))
        if found:
            paths.append(found.group(1))
    looked = 0
    without = []
    for path in paths:
        page = get(base, path)
        if not arrived(page):
            continue
        looked += 1
        if not re.search(r"(?i)\bcite\b", visible(page)):
            without.append(path)
    if not looked:
        return bad + ["no page arrived, so this checked nothing"]
    if len(without) == looked:
        bad.append(f"none of the {looked} pages walked says how to cite it,"
                   f" including the office page that had the line: the"
                   f" selector has stopped matching, so fix this check first")
    else:
        bad += [f"{p}: no way to cite it, while another kind of page has one"
                for p in without]
    return bad


def the_way_into_entries_is_a_time_bar(base: str) -> list:
    """"we have so much redundancy in these ways: like why filter by decade
    when we have the little date thing?" (10 August), and the next morning,
    having seen what was done about it: "i kind of dislike that whole bar
    thing anyway: they should all have a simpler thing. i kind of dislike the
    need to click tons of buttons too --> maybe just simplify to a time bar?"

    The instruction has two halves and they were carried out in the wrong
    order: the decade chips were to go and the date control was to stay. On
    the person page today the decade chips are still there, twelve of them,
    and there is no date control left anywhere on it. Both halves failed, and
    a check on either alone would have passed on some day of this.

    Rule one: NO PAGE OFFERS A DECADE CHIP. Rule two: A PAGE THAT LISTS
    ENTRIES OFFERS A DATE CONTROL.

    WHAT COUNTS AS THE CONTROL CHANGED, AND THE OWNER CHANGED IT. This used
    to count `<input>` and `<select>` only, on the reasoning that "a link is
    not a control -- the lifetimes roster links date_from/date_to ranges and
    those are readings of the record, not a way for a reader to set one".
    That distinction is still right about the roster and was wrong about the
    rail. scripts/houserules KEPT records the decision: on 17 September,
    looking at the rail proposed to replace the bar, they said "sure. cluster
    by time is important", and GO on a proposal whose cut list read "Drag
    timebar (2 inputs) -- replaced by the rail".

    So the requirement is unchanged and the control is not: the page must
    still filter its entries by time, FROM A PICTURE OF WHERE THEY FALL,
    without typing. Two shapes satisfy that, the timebar's range inputs and
    the cluster rail, and the rail only counts when it draws the
    distribution (`rail-tick`) -- otherwise any list of dated links would
    qualify and the roster would be back in.

    A check that has been loosened has to prove it can still fail, so this
    counts what it found: if NO page offered either shape, the selectors have
    gone stale and it says so instead of passing everything.
    """
    paths = ["/search?q=abbot"]
    for index, pattern in (("/people", r'href="(/person/[a-z0-9\-]+)"'),
                           ("/places", r'href="(/place/[a-z0-9\-]+)"')):
        found = re.search(pattern, get(base, index))
        if found:
            paths.append(found.group(1))
    bad, looked, offered = [], 0, 0
    for path in paths:
        markup = get(base, path)
        if not arrived(markup):
            continue
        main = re.search(r"(?s)<main\b.*?</main>", markup)
        if not main:
            continue
        looked += 1
        body = re.sub(r'(?s)<form[^>]*method="post".*?</form>', " ",
                      main.group(0))
        decades = set(re.findall(r"[?&]decade=(\d{3,4})", body))
        if decades:
            bad.append(f"{path}: {len(decades)} decade chips, which the owner"
                       f" asked to lose in favour of the date control")
        typed = (re.search(r'<input[^>]*type="range"', body)
                 or re.search(r'<(?:input|select)[^>]*name="'
                              r'(?:date_from|date_to|year_from|year_to|from|to|'
                              r'year)"', body))
        # the cluster rail: a nav of year windows drawn over the entries' own
        # distribution. Both halves are required -- the date_from link and
        # the ticks that make it a picture.
        # NOT `<nav class="rail"\b`: a quote followed by a space has no word
        # boundary between them, so that matched nothing on a page that has
        # the rail. Anchored on the character that really follows instead.
        rail = re.search(r'(?s)<nav class="rail"[ >].*?</nav>', body)
        railed = bool(rail and "date_from=" in rail.group(0)
                      and "rail-tick" in rail.group(0))
        offered += bool(typed) + railed
        if not (typed or railed):
            bad.append(f"{path}: no date control a reader can set, neither"
                       f" the time bar nor a cluster rail, so the \"little"
                       f" date thing\" is not on this page either")
    if not looked:
        return ["no page with a <main> arrived, so this checked nothing"]
    if not offered:
        return ["not one page offered a time bar OR a cluster rail: both"
                " selectors have gone stale, so this checked nothing"]
    return bad


def a_connection_carries_years(base: str) -> list:
    """"the connections thing is looking better but needs to be way more
    interactive (+ we need **years** not just # entries). at the very least
    if we have death recorded of someone we need to split them (then it's
    unlikely that a marriage is with the dead guy so there's at least a few
    more). plus the formatting looks weird." (11 August).

    The testable half is the parenthesis, and it is exact: years, not just a
    count of entries. /people/connections prints a person, a number of
    relatives and a number of entries, and no date anywhere, so a reader
    cannot tell a connection made in 1220 from one made in 1470 -- which is
    also why the dead man is still being married off, the second half of the
    same sentence.
    """
    page = get(base, "/people/connections")
    if not arrived(page):
        return ["/people/connections did not arrive, so this checked nothing"]
    rows = re.findall(r"(?s)<tr\b.*?</tr>", page)
    rows = [r for r in rows if "/person/" in r]
    if not rows:
        return ["/people/connections lists no person row: the selector has"
                " stopped matching, so this check is not checking anything"]
    undated = [r for r in rows if not re.search(r"\b1[0-5]\d\d\b", visible(r))]
    if undated:
        return [f"/people/connections: {len(undated)} of its {len(rows)} rows"
                f" carry no year, only counts"]
    return []


def the_front_page_offers_no_canned_searches(base: str) -> list:
    """"i really don't like the try a search thing now --> maybe we get rid
    of the old suggestions? just looks weird now" (10 August), in the same
    breath as "tryig to streamline everything and you've failed on that
    consistnetly".

    This supersedes the 8 August complaint above, which asked for the four
    suggestions to be told apart from one another and is checked above and
    passes. Told apart was the earlier remedy; gone is the later one, and
    when the owner revises an instruction the later wording is the
    specification. The word was "maybe", so this is the one check in the file
    that states a preference rather than a fault, and it is here so that the
    preference is visible and can be overruled deliberately instead of
    quietly outliving its own complaint.
    """
    home = get(base, "/")
    if not arrived(home):
        return ["/ did not arrive, so this checked nothing"]
    main = re.search(r"(?s)<main\b.*?</main>", home)
    if not main:
        return ["/ has no <main>, so this checked nothing"]
    if not re.search(r"(?i)try a search", visible(main.group(0))):
        return []
    canned = re.findall(r'href="/search\?q=([^"&]+)"', main.group(0))
    return [f"/: the \"Try a search\" block is still on the front page, with"
            f" {len(canned)} canned queries on it"]


def no_ko_fi(base: str) -> list:
    """"maybe add a link to my Ko-Fi somewhere?" (10 August, 20:16), and
    eight minutes later: "ix-nay on ofi-kay btw".

    Nothing is wrong with the site here. It is in the file because a
    retracted instruction is the easiest kind to carry out by accident -- it
    was briefed to an agent in between -- and because a check that watches a
    thing NOT arriving costs one request that is being made anyway.
    """
    home = get(base, "/")
    about = get(base, "/about")
    if not arrived(home) or not arrived(about):
        return ["/ or /about did not arrive, so this checked nothing"]
    bad = []
    for path, markup in (("/", home), ("/about", about)):
        if re.search(r"(?i)ko-?\s?fi", markup):
            bad.append(f"{path}: links Ko-fi, which the owner retracted"
                       f" the same evening (\"ix-nay on ofi-kay\")")
    return bad


def the_masthead_does_not_jump(base: str) -> list:
    """The owner, 18 September: "the top bar shifting".

    The home page hides the masthead search box because it carries its own,
    which is the right rule and is R-? in DESIGN-RULES. The consequence nobody
    checked is that the header is then a different HEIGHT on the home page than
    everywhere else, so the bar moves under the reader on their first click.
    A rule about how many search boxes a page has should not be visible as
    motion.

    Reports the paths whose masthead differs from the majority, so the answer
    is "make them agree", not "remove the rule".
    """
    seen = {}
    for path in ("/", "/browse", "/people", "/families", "/person/john-de-rithre",
                 "/family/rithr"):
        try:
            m = get(base, path)
        except Exception:
            continue
        seen[path] = "mast-search" in m
    if not seen:
        return ["could not fetch any page"]
    majority = sum(seen.values()) > len(seen) / 2
    return [f"{p} masthead {'has' if v else 'lacks'} the search box, unlike the rest"
            for p, v in seen.items() if v != majority]


def a_fold_opens_onto_something_readable(base: str) -> list:
    """The owner, 18 September: "show another entry not working".

    It does open. What it opens onto was a pair of raw database slugs --
    "close-ia_calendarofclo02grea-03138  this one" -- so a reader clicks, gets
    an identifier, and learns nothing about which scan they are looking at or
    why there are two. Working and useful are different tests, and only the
    first one had ever been run.

    A disclosure whose contents are slugs is a disclosure nobody can use, so
    this fails when a readings fold's body is mostly identifiers.
    """
    import re
    bad = []
    for path in ("/person/john-de-rithre", "/person/hugh-le-despenser"):
        try:
            m = get(base, path)
        except Exception:
            continue
        for d in re.findall(r"<details[^>]*class=\"[^\"]*readings[^\"]*\"[^>]*>(.*?)</details>",
                            m, re.S):
            body = re.sub(r"<summary.*?</summary>", "", d, flags=re.S)
            words = visible(body).split()
            if not words:
                bad.append(f"{path}: a readings fold opens onto nothing")
                continue
            slugs = sum(1 for w in words if re.match(r"^[a-z]+-[a-z0-9_]+-\d+$", w))
            if slugs and slugs >= len(words) / 3:
                bad.append(f"{path}: a readings fold is {slugs} slugs of "
                           f"{len(words)} words, which is an identifier not a reading")
    return bad


def the_edge_serves_what_the_origin_serves(base: str) -> list:
    """The owner, 18 September: "i think not" -- when told the redesign was live.

    It was live at the origin and stale at the edge for hours, and every check
    I ran said otherwise. scripts/restart.sh does not purge the Cloudflare
    cache; only scripts/deploy.sh does. A merge is not a deploy, a restart is
    not a deploy, and reading cf-cache-status with a HEAD request while reading
    the body with a GET is two requests against two cache entries.

    Comparing ORIGIN bytes with EDGE bytes cannot be fooled by any of that.
    The tolerance allows for Cloudflare's injected bridge.js and a per-response
    nonce, which differ by about 1.3 KB and are not staleness.
    """
    import os
    import urllib.request
    # THE ORIGIN IS NOT THIS LAPTOP, AND HAS NOT BEEN SINCE 2026-09-25.
    # This read http://127.0.0.1:8010, which was one of two cloudflared
    # origins when it was written and is now a development server nothing
    # routes to. On 2026-09-26 it therefore compared the real site (151,227
    # bytes, carrying a fix deployed an hour earlier) against a stale laptop
    # (170,477 bytes) and reported THE SITE as stale. The one check written
    # to be unfoolable was reading the wrong machine.
    origin_base = os.environ.get("ROLLS_ORIGIN", "http://127.0.0.1:8013")
    if base.rstrip("/") == origin_base.rstrip("/"):
        return []               # scoring the origin: nothing to compare it to
    out = []
    for path in ("/person/robert-blundi", "/family/mortmr"):
        try:
            edge = len(get(base, path))
        except Exception as e:
            out.append(f"{path}: could not read the edge ({type(e).__name__})")
            continue
        try:
            with urllib.request.urlopen(origin_base + path, timeout=90) as r:
                origin = len(r.read().decode("utf-8", "replace"))
        except Exception as e:
            # NOT a verdict. Without an origin there is nothing to compare,
            # and saying "stale" here is how this check lied for an hour.
            out.append(
                f"{path}: could not reach the origin at {origin_base}"
                f" ({type(e).__name__}), so staleness is unknown. Open the"
                " tunnel and re-run:\n"
                "    ssh -f -N -L 8013:127.0.0.1:8010 user@your-server\n"
                "    (or set ROLLS_ORIGIN to wherever the origin answers)")
            continue
        if abs(edge - origin) > 4096:
            out.append(f"{path}: edge {edge}B vs origin {origin}B -- the edge is "
                       f"stale, purge the zone")
    return out

def a_non_record_never_outranks_a_record(base: str) -> list:
    """The owner, 18 September: "so many obvious problems still".

    Search for `Sackville` and the first ten results were a publisher's
    advertisements and a library bookplate. Search for `york`, the likeliest
    search on this site, and the first was

        York, March 2, | York. March 4, York. March 5, York.

    which is not a record. It is the left-hand date column of a printed
    Calendar page, scooped up by the segmenter, 52 characters long, and it
    ranks first because bm25 rewards term density.

    Both were already known. etl.textclass had classified the advertisements
    `paratext` and its docstring promised non-records were "excluded from
    search"; nothing in web/ ever read the column, so the promise was not kept
    and the classifier's own worked example was still the first thing a reader
    saw. That is the failure this file exists for: correct data, wrong artifact.

    NOT A LIST OF SPECIAL CASES. The terms are not written here. Each is taken
    from a classified non-record's own commonest word, which is precisely the
    query that non-record is built to win, so the check follows the corpus as
    more volumes are classified instead of restating today's examples.

    A run that compares nothing FAILS. Without that this check would pass
    brilliantly on a corpus with no classifications and on a page whose markup
    changed under it.
    """
    import collections
    import sqlite3
    import urllib.parse

    stop = set("the to of and in for a at on by that it is be as with from an "
               "same like all not or which who whom their its this these was "
               "were are had has have been being into upon".split())

    rows = []
    for db in _corpus_candidates():
        if not db or not os.path.exists(db):
            continue
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            rows = con.execute(
                "SELECT e.slug, e.entry_text FROM entry_text_class tc"
                " JOIN entries e ON e.id = tc.entry_id"
                " WHERE tc.text_class <> 'record' AND e.entry_text IS NOT NULL"
                " AND length(e.entry_text) < 400").fetchall()
            con.close()
        except sqlite3.Error:
            continue
        if rows:
            break
    if len(rows) < 20:
        return ["no classified non-records found beside this checker, so "
                "nothing was compared -- this is not a pass"]

    banned = {slug for slug, _ in rows}
    # each non-record's own commonest word: the query it is built to win
    terms = collections.Counter()
    for _slug, text in rows:
        words = [w.lower() for w in re.findall(r"[A-Za-z]{4,}", text)]
        words = [w for w in words if w not in stop]
        if words:
            terms[collections.Counter(words).most_common(1)[0][0]] += 1

    out, compared = [], 0
    for term, _n in terms.most_common(6):
        try:
            html = get(base, "/search?q=" + urllib.parse.quote(term))
        except SiteTooSlow:
            # NOT a finding. `except Exception` here caught the one signal
            # this file has for "could not look" and filed it as a verdict
            # on the complaint, which is the exact thing SiteTooSlow's
            # docstring warns against. Re-raised so the run counts it apart.
            raise
        except Exception as e:
            out.append(f"q={term}: could not fetch ({type(e).__name__})")
            continue
        slugs = re.findall(r'href="/entry/([^"?]+)', html)
        if not slugs:
            out.append(f"q={term}: no results parsed from the page -- the "
                       f"markup moved, so this check stopped checking")
            continue
        compared += 1
        for rank, slug in enumerate(slugs[:10], 1):
            if slug in banned:
                out.append(f"q={term}: result {rank} is /entry/{slug}, "
                           f"classified not-a-record, above real entries")
    if not compared:
        out.append("no search page could be read -- nothing was compared")
    return out



def a_date_is_never_shown_as_iso(base: str) -> list:
    """R-89: chrome prints "14 May 1268"; ISO 8601 belongs in attributes.

    /office/sheriff-of-york is a succession list, which is almost nothing but
    dated links, and it printed 134 of them as "1230-07-12". The same page's
    own heading, and every other date on the site, read the long way. The
    citation block was worse: the string a reader pastes into a footnote said
    “Close Rolls: 1313-07-11”.

    This is written as the RULE, not as those pages. An earlier fix put
    long_date into one macro (entry_label) and stopped, which left the 134 on
    the succession page untouched because that page uses a different macro
    (entry_line) -- fixing the instance instead of the class. A check that
    names pages would have done the same thing. This one sweeps every page
    type and asks only "does a medieval date appear in ISO form in text a
    reader sees".

    Years are bounded to the corpus (1199-1509) so the citation's own
    "accessed 2026-09-20" is left alone: ISO is the convention there, and it
    is not a date in the rolls.

    Fails if it read nothing, so a moved route cannot report a pass.
    """
    import urllib.parse
    iso = re.compile(r"\b(1[0-5]\d\d)-\d{2}-\d{2}\b")
    tag = re.compile(r"<[^>]*>")
    script = re.compile(r"(?is)<(script|style)[^>]*>.*?</\1>")

    paths = ["/people", "/families", "/places", "/counties", "/titles",
             "/kings", "/volumes", "/years", "/document-types", "/browse",
             "/coverage", "/desk", "/glossary", "/help", "/about", "/cite",
             "/map", "/itinerary", "/viz", "/search?q=york",
             "/county/yorkshire", "/office/sheriff-of-york", "/king/edw3",
             "/place/westminster", "/person/john-de-rithre",
             "/family/mortmr",
             "/entry/close-ia_calendarofclo02grea-00001"]
    out, read = [], 0
    for path in paths:
        try:
            html = get(base, path)
        except Exception:
            continue                      # a 404 here is another check's job
        if len(html) < 500:
            continue
        read += 1
        text = tag.sub(" ", script.sub(" ", html))
        hits = iso.findall(text)
        if hits:
            shown = ", ".join(sorted(set(hits))[:3])
            out.append(f"{path}: {len(hits)} date(s) shown as ISO to a reader "
                       f"({shown}) -- R-89 says 14 May 1268")
    if read < len(paths) // 2:
        out.append(f"only {read} of {len(paths)} pages could be read, so this "
                   f"checked almost nothing -- not a pass")
    return out


_FLAG_FOLD = re.compile(
    r'<section class="flag-section"[^>]*>\s*<details class="fold"( open)?>')


def the_correction_form_is_open(base: str) -> list:
    """"do we still have the modification/info forms for each person bc i
    loved that and want to bring it back"

    The form never went. On 2026-09-09 the design pass folded it shut at the
    foot of every page, 95% of the way down a person page, where it read as
    gone. So the check reads the fold, not the form, on one page of each kind
    taken from the site's own index, and a page with no form at all fails.
    """
    out = []
    for index, prefix in (("/people", "/person/"), ("/places", "/place/"),
                          ("/families", "/family/")):
        links = re.findall(r'href="(' + re.escape(prefix) + r'[a-z0-9\-]+)"',
                           get(base, index))
        if not links:
            out.append(f"{index}: no {prefix} link, so nothing was checked")
            continue
        page = get(base, links[0])
        if not arrived(page):
            out.append(f"{links[0]} did not arrive")
            continue
        m = _FLAG_FOLD.search(page)
        if not m:
            out.append(f"{links[0]}: no correction form on the page")
        elif not m.group(1):
            out.append(f"{links[0]}: the correction form is folded shut")
    return out


COMPLAINTS = [
    ("2026-11-09", "do we still have the modification/info forms for each "
                   "person bc i loved that and want to bring it back",
     the_correction_form_is_open),
    ("2026-09-19", "so many obvious problems still (search returning page furniture above records)",
     a_non_record_never_outranks_a_record),
    ("2026-09-18", "the top bar shifting",
     the_masthead_does_not_jump),
    ("2026-09-18", "show another entry not working",
     a_fold_opens_onto_something_readable),
    ("2026-09-18", "i think not -- when told the redesign was live",
     the_edge_serves_what_the_origin_serves),

    ("2026-08-08", "the site was down when I looked",
     the_site_is_up),
    ("2026-08-08", "HOW DID YOU SERVE THE OLD THINGS WHEN YOU SAID YOU "
                   "HADN'T? So disappointing.",
     the_newest_corpus_is_the_served_one),
    ("2026-08-07", "we're still having problems with eg. mortuo mari as a "
                   "surname",
     truncated_compound_names),
    ("2026-08-07", "FAMILIES Marshall · Mareschal · Charleton · Cherlton · "
                   "Marescall · Parco · Karleton -- insane!",
     families_of_unrelated_names),
    ("2026-08-08", "we are STILL having surname combining problems!!!!! how "
                   "can we make this better?",
     spellings_joined_on_sound_alone),
    ("2026-08-08", "how can we simplify the different spellings (similar etc) "
                   "all the info bc it's still often confusing and seemingly "
                   "contradictory",
     combined_families_offered_as_suggestions),
    ("2026-08-07", "/family/mortmr: Mortimer also holds Marche, Morte (asked "
                   "a second way: the check above fixed WHICH names are "
                   "imported and left the page silent about why)",
     a_borrowed_name_says_what_brought_it),
    ("2026-08-07", "i think our place categorization has maybe gotten worse? "
                   "eg. \"Alice Westminster\" x2 ... = Westminster",
     surnames_sold_as_places),
    ("2026-08-05", "zero em/en dashes",
     dashes_in_the_interface),
    ("2026-08-05", "a count must be a real count, never a LIMIT",
     counts_that_are_really_limits),
    ("2026-08-08", "the next thing is some kind of people-splitting; how can "
                   "we organize like a hundred things in a way that can help "
                   "people navigate to entries that refer to a particular "
                   "person?",
     a_big_record_can_be_navigated),
    ("2026-08-08", "we already sort of have this with the info about lifetimes "
                   "from whatever but need to go further",
     a_big_record_is_organised_by_when),
    ("2026-08-08", "why do we have the weird people name timeline thing if you "
                   "have the same name throughout?",
     a_timeline_of_one_name),
    ("2026-08-08", "i want like a person network (popularity etc adjusted) "
                   "where we can create interesting relationship connections "
                   "(perhaps familial/marriage as well as others)?",
     a_relationship_shows_its_evidence),
    ("2026-08-08", "i still don't like the graph STYLE for this Abbot of "
                   "Evesham 1297 - 2 entries ... the bars just look bad",
     nothing_is_plotted_that_words_could_say),
    ("2026-08-08", "still confused also w/ how we're doing theming? etc.",
     the_theming_is_one_system),
    ("2026-08-08", "no i kind of don't like the whole button thing too ir "
                   "just looks a bit weird / Sweep the whole site for links "
                   "and controls that say the same thing twice",
     one_destination_is_offered_once),
    ("2026-08-08", "the honest statement of what is NOT covered matters as "
                   "much as what is",
     the_front_page_says_what_is_missing),
    ("2026-08-08", "SEARCH TRY Westminster pardons - Going beyond seas - ... "
                   "idk how to rearrange but seems like lots of "
                   "undifferentiated text bits rn",
     suggested_searches_are_told_apart),
    ("2026-08-08", "informative links",
     a_link_says_where_it_goes),
    ("2026-08-08", "broken-link sweep",
     every_link_arrives),
    ("2026-08-09", "a previous session read the Victoria County History and "
                   "built a register of religious houses, and none of it "
                   "reaches a reader",
     religious_houses_reach_a_place_page),
    ("2026-08-10", "Possibly the same place (suggestions, not merged) ... "
                   "Gloucester 2211 / Gloucestre 216 --> probably should be "
                   "combined no? how can we get better on this?",
     a_reading_page_states_rather_than_asks),
    ("2026-08-10", "i need you to think: how could i do better? and then do "
                   "better",
     a_settled_decision_is_recorded_with_its_reason),
    ("2026-08-10", "the connections thing looks horrible and is super annoying "
                   "to navigate / half of the connections stuff looks like "
                   "the same person being named",
     a_connection_is_two_different_people),
    ("2026-08-10", "still some weird font stuff i've flagged before like the "
                   "weird columns of entries from the person page when you "
                   "look at eg. married here etc",
     a_reader_page_needs_no_key),
    ("2026-08-10", "how can we minimize difficulty? easy navigation etc. "
                   "don't display EVERYTHING if not needed ... i want to show "
                   "this to my mom and have her not be confused",
     the_masthead_is_short),
    ("2026-08-10", "and can we do lifetimes with suggested death/marriage "
                   "events? somehow or display in a disaggregating way? / if "
                   "we know laurence is dead by X date and this one has XX "
                   "parents, this one doesn't -- how can we portray that?",
     a_pooled_record_shows_the_men_in_it),
    ("2026-08-10", "we have so much redundancy in these ways: like why filter "
                   "by decade when we have the little date thing? can we do a "
                   "big check on all these pages for weird redundant/annoying "
                   "extra stuff / idk just feels like we have so many old bits "
                   "and bots stuck on these pages",
     one_question_is_asked_by_one_control),
    ("2026-08-10", "1325 to 1463 Earl of Pembroke / 1346 to 1347 Earl of "
                   "Penbruch / 1351 Earl of Pem ... and we need a way to link "
                   "people to the entries that tag eg. the different roles of "
                   "the guy",
     one_office_however_it_is_spelled),
    ("2026-08-10", "we need dropdown if interested in indexing / let's not do "
                   "dropdowns that go down in weird column on the right hand "
                   "side, i want things to be linked in a useful way",
     the_index_apparatus_is_a_line_and_a_link),

    # The night of 10 to 11 August: raised, routed to agents, reported done,
    # and never entered here until now.
    ("2026-08-11", "can we fix the datafault there ? and also eg. having a "
                   "husband and son with the same name is OK",
     nobody_is_their_own_parent),
    ("2026-08-10", "yes i want some kind of nice bracket extraction thing. "
                   "see also for example “Lateran. (f. 158(/.)” ×2 ... "
                   "the (f. XX) is NOT just an alternative spelling but sould "
                   "be extracted",
     folio_apparatus_is_not_a_spelling),
    ("2026-08-10", "person stuff still not working well (eg. see How the "
                   "editors indexed this name ... They call this person gift "
                   "to ... SO MUCH RANDOM TEXT THAT DOESN'T MAKE SENSE!!!!!!)",
     the_editors_word_is_a_description),
    ("2026-08-10", "1325 to 1463 Earl of Pembroke / 1346 to 1347 Earl of "
                   "Penbruch / 1351 Earl of Pem (asked a second way: the "
                   "check above folds only what a curator already folded)",
     an_office_roster_folds_its_spellings),
    ("2026-08-10", "add cleaning up the front page too (again we have like "
                   "too much text or stuff that's on other pages already!) / "
                   "i want the \"what is here/not here\" on its own page NOT "
                   "the front page (as I hinted before)",
     the_front_page_is_not_the_coverage_page),
    ("2026-08-10", "yeah worst come to worse just comimt to a scan (eg. see "
                   "the volume? and not sure why SO MANY have none to even "
                   "link to ? wow!)",
     every_reading_reaches_its_scan),
    ("2026-08-10", "we also want to add a standardised \"cite as ...\" button",
     a_page_says_how_to_cite_it),
    ("2026-08-11", "why filter by decade when we have the little date thing? "
                   "/ i kind of dislike that whole bar thing anyway ... maybe "
                   "just simplify to a time bar?",
     the_way_into_entries_is_a_time_bar),
    ("2026-08-11", "the connections thing is looking better but needs to be "
                   "way more interactive (+ we need **years** not just # "
                   "entries)",
     a_connection_carries_years),
    ("2026-08-10", "i really don't like the try a search thing now --> maybe "
                   "we get rid of the old suggestions? just looks weird now",
     the_front_page_offers_no_canned_searches),
    ("2026-08-10", "ix-nay on ofi-kay btw",
     no_ko_fi),
]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="complaints", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default=LIVE,
                    help="site to check (default: the live one)")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    failures = unchecked = 0
    for said_on, words, check in COMPLAINTS:
        mark, found = "fixed", []
        try:
            found = check(args.base)
            mark = "OPEN " if found else "fixed"
        except SiteTooSlow as exc:
            # Not a verdict on the complaint. Counted apart so a slow
            # afternoon cannot read as a page of regressions.
            mark, found, unchecked = "SLOW ", [str(exc)], unchecked + 1
        except Exception as exc:                       # a broken check is a
            found = [f"the check itself failed: {exc!r}"]   # failure, not a pass
            mark = "OPEN "
        if not args.quiet:
            print(f"[{mark}] {said_on}  {words[:64]}")
            for line in found[:6]:
                print(f"         {line}")
            if len(found) > 6:
                print(f"         ... and {len(found) - 6} more")
        failures += mark == "OPEN "

    if not args.quiet:
        checked = len(COMPLAINTS) - unchecked
        print(f"\n{checked - failures}/{checked} of the owner's complaints are"
              f" fixed on {args.base}")
        if unchecked:
            print(f"{unchecked} could not be checked: the site did not"
                  f" answer in {TIMEOUT}s, or the EDGE answered instead of"
                  " the site (a challenge or block page). That is not a"
                  " verdict on them; the reason is printed under each.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
