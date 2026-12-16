"""Act-type taxonomy for entry segmentation.

A calendar "entry" frequently records several discrete acts ("Pardon to X.
... Mandate to Y. ... The like to Z."). etl/enrich.py splits entries into
items and classifies each one by its opening formula using the ordered rules
below. The codes are stored in entry_items.item_type / entries.primary_type;
the web app imports TYPE_LABELS for display.

Rule order matters: first match wins. Patterns are matched at the start of an
item (case-sensitive — the formulas are capitalized in the calendars).
"""
from __future__ import annotations

import re

# The office words an addressee is named by (see is_bare_address): the
# project's shared list, not a private copy, so the splitter recognizes
# exactly the addressees the rest of the pipeline knows.
from .relations import TITLE_WORDS

# Roll series NOT issued by the English crown. A papal letter is granted by
# the pope and dated by his pontifical year; the English reign it falls in is
# context, not authorship, so the site must never present it as a royal act.
# Everything else in the corpus is a chancery or exchequer series of the crown.
NON_CROWN_SERIES = {"papal"}


def issued_by_crown(roll_code: str | None) -> bool:
    return (roll_code or "") not in NON_CROWN_SERIES


# code -> human label (also the public vocabulary for the etype= filter)
TYPE_LABELS: dict[str, str] = {
    "pardon": "Pardon",
    "grant": "Grant",
    "licence": "Licence",
    "election": "Licence to elect",
    "protection": "Protection",
    "safe_conduct": "Safe conduct",
    "presentation": "Presentation",
    "commission": "Commission",
    "appointment": "Appointment",
    "mandate": "Mandate",
    "provision": "Provision",
    "dispensation": "Dispensation",
    "indult": "Indult",
    "faculty": "Faculty",
    "absolution": "Absolution",
    "order": "Order",
    "writ": "Writ",
    "letters": "Letters of attorney",
    "exemption": "Exemption",
    "inspeximus": "Inspeximus",
    "confirmation": "Confirmation",
    "notification": "Notification",
    "ratification": "Ratification",
    "association": "Association",
    "signification": "Signification of assent",
    "restitution": "Restitution",
    "commitment": "Commitment",
    "exemplification": "Exemplification",
    "prohibition": "Prohibition",
    "acknowledgement": "Acknowledgement",
    "recognisance": "Recognisance",
    "acquittance": "Acquittance",
    "revocation": "Revocation",
    "respite": "Respite",
    "acceptance": "Acceptance",
    "memorandum": "Memorandum",
    "note": "Administrative note",
    "latin": "Latin act",
    "inquisition": "Inquisition post mortem",
    "other": "Unclassified",
}

# Markers that take the type of the preceding item in the same entry.
INHERIT_RE = re.compile(
    r"^(?:The like\b|The same\b|In like manner\b|Eodem modo\b|Item\b)")

# The scans read the printed rules and marginal strokes as leading underscores,
# dashes, brackets and stray stops, which push the act word off position 0 and
# hide it from every anchored rule. Digits are deliberately NOT stripped: a
# leading number is the printed entry number an inquisition post mortem is
# identified by.
_SCAN_NOISE_RE = re.compile(r"^[\s_\[\]|.,;:-]+")

# Ordered (code, compiled-regex) classification rules, applied at item start.
_RULES: list[tuple[str, str]] = [
    ("pardon",        r"(?:General p|P)ardons?\b"),
    ("grant",         r"Grants?\b"),
    ("licence",       r"Licences?\b|Licenses?\b"),
    ("exemplification", r"Exemplifications?\b"),
    ("prohibition",   r"Prohibitions?\b"),
    ("acknowledgement", r"Acknowledge?ments?\b"),
    ("recognisance",  r"Recognisances?\b"),
    ("acquittance",   r"Acquittances?\b"),
    ("revocation",    r"Revocations?\b"),
    # a papal relaxation of enjoined penance is calendared with the same head
    # word as a chancery respite of a debt; one code keeps them together.
    ("respite",       r"Respites?\b|Relaxations?\b"),
    ("acceptance",    r"Acceptances?\b"),
    ("safe_conduct",  r"Safe[- ]conducts?\b|Safe conducts?\b"),
    ("protection",    r"(?:Simple p|P)rotections?\b"),
    ("presentation",  r"Presentations?\b"),
    ("commission",    r"Commissions?\b"),
    ("appointment",   r"Appointments?\b"),
    ("mandate",       r"Mandates?\b|Mandatum\b"),
    ("order",         r"Order to\b|To the [a-z]"),
    ("writ",          r"Writs?\b"),
    ("letters",       r"Letters? (?:of attorney|for|nominating|patent|close|making)\b"),
    ("exemption",     r"Exemptions?\b"),
    # "Inspeximus" is the word the scans mangle most (110+ spellings seen), and
    # it almost always heads "… and confirmation of …", which is specific enough
    # to admit a shape match: 1-4 letters, "sp", a few letters, "-mus"/"-nus".
    ("inspeximus",    r"Inspeximus\b|[A-Za-z]{1,4}sp[a-z]{2,6}[mn]us\s+and\s+confirmation\b"),
    ("confirmation",  r"Confirmations?\b"),
    ("notification",  r"Notifications?\b"),
    ("ratification",  r"Ratifications?\b"),
    ("association",   r"Associations?\b"),
    ("signification", r"Significations?\b"),
    ("restitution",   r"Restitutions?\b|Restorations?\b|Rehabilitations?\b"),
    ("commitment",    r"Commitments?\b"),
    ("memorandum",    r"Memorandum\b|Memoranda\b"),
    # Papal-register act nouns. They used to be reachable only through the
    # addressee formula below, so a register that leads with the act word
    # ("Indult to the abbot of X to …") fell through to `other`.
    ("provision",     r"Provisions?\b|Collations?\b|Reservations?\b"),
    ("dispensation",  r"Dispensations?\b"),
    ("indult",        r"Indults?\b"),
    ("faculty",       r"Facult(?:y|ies)\b"),
    ("absolution",    r"Absolutions?\b"),
    ("note",          r"Vacated\b|Cancelled\b"),
    ("latin",         r"(?:De|Pro|Rex|Quia|Cum|Sciatis)\b\s+\S"),
    # An inquisition post mortem is printed as a numbered heading: the number,
    # the dead tenant's name in small capitals, then the writ that opened the
    # inquest. No other series in the corpus numbers its entries this way.
    ("inquisition",
     r"\d{1,4}\.\s+[A-Z].{0,300}?\b(?:Writs?|Inq|Inquisitions?|Extent|Proof of age)\b"),
]
RULES: list[tuple[str, re.Pattern]] = [(c, re.compile(p)) for c, p in _RULES]

# Fallback ("phrase") rules: medieval calendar formulas that do NOT lead with a
# keyword but with the grantee's NAME, so the line-initial RULES above miss them.
# Applied (in order) only when the line-initial rules fall through to "other".
# Checked anywhere in the item text, case-insensitively.
#   * election  — congé d'élire: canons bringing news of the death, cession or
#                 resignation of a prelate receive letters of licence to elect a
#                 successor. Must precede `letters` because these entries also
#                 say "has letters …". Bounded to the opening of the entry:
#                 where the phrase turns up far in, it belongs to a later act.
#   * letters   — appointment of attorneys, in both the wordings the calendars
#                 use: "X, going beyond seas, has letters nominating A and B his
#                 attorneys" and "X puts in his place A and B to sue for him".
#                 The single biggest formula the keyword rules miss (it opens
#                 with the person, not "Letters").
#   * recognisance: a debt entered on the close roll. The later volumes print
#                 the act noun ("A to B. Recognisance for 20l., to be levied"),
#                 which the addressee formula already catches; the earlier ones
#                 print the same act as a sentence about the debtor, so it has
#                 to be recognized by the verb. Anchored to the opening clause
#                 so a recognisance recited later in an entry cannot claim it.
_FALLBACK: list[tuple[str, str]] = [
    ("election",
     r"^.{0,260}?\bbringing news of the"
     r" (?:death|cession|resignation|voidance)\b"),
    ("letters",
     r"\b(?:has|have|hath|had)\s+(?:like\s+)?letters\b[^.]{0,40}"
     r"\b(?:nominating|appointing|attorney)"),
    ("letters",
     r"^[^.]{0,140}\bputs? in (?:his|her|their|its) place\b"),
    ("recognisance",
     r"^[^.]{0,160}\backnowledges?\b[^.]{0,160}\bowe[sd]?\b"),
]
FALLBACK: list[tuple[str, re.Pattern]] = [
    (c, re.compile(p, re.IGNORECASE)) for c, p in _FALLBACK]

# Codes that ANNOTATE an act instead of opening one. "Vacated because
# surrendered", "Cancelled on payment" is the clerk's later note on the act
# above it, so it must still classify as a note but must never start one:
# cutting there tore the annotation off the act it annotates, and in a printed
# list of pardons it cut the list in half.
_NOT_A_BOUNDARY = {"note"}
# Boundary detector: an item begins where a recognized formula (or inheritance
# marker) opens a new sentence. Built from the same vocabulary as the
# classifier so segmentation and classification can't drift apart.
BOUNDARY_RE = re.compile(
    "|".join([INHERIT_RE.pattern[1:]]
             + [p for c, p in _RULES if c not in _NOT_A_BOUNDARY]))


# ---------------------------------------------------------------------------
# Segmentation: cutting one printed entry into the acts it enrolls.
#
# ONE implementation, here beside the vocabulary it cuts on, because both
# readers of the corpus need it: etl.enrich splits the stored REF/OCR entry
# text (it wants offsets, so it calls split_spans) and etl.aalt.parse_calendar
# splits a dated OCR block (it wants the strings, so it calls split_acts).
# Keeping the splitter with BOUNDARY_RE is what stops the two sources from
# segmenting the same sentence differently.
# ---------------------------------------------------------------------------

# An act can only open where the previous one closed, so a boundary has to
# follow a full stop (or a closing bracket, which is how the scans end an
# editor's insertion). The separator swallows any dash after it: the
# endorsement that closes an act often reads "By p.s.-" or "By K.—" rather
# than a clean stop, and that dash would otherwise glue the next act on.
_ACT_BREAK_RE = re.compile(r"(?<=[.\]])[-–—\s]+")
# Under this many characters a piece is not an act but a fragment: a stray
# heading, an endorsement, a scan artefact. Fragments are merged into a
# neighbour and never dropped, because entry_items IS the entry text on the
# entry page and dropping a fragment would delete it from the site.
_MIN_ACT_CHARS = 12
# A command word tells an address apart from a whole act: "To the sheriff of
# Kent." is only the front half of a writ, "To the sheriff of Kent. Order to
# deliver…" is the writ.
_ADDRESS_CMD_RE = re.compile(
    r"\b(order|mandate|writ|grant|pardon|presentation|commission|licen|confirmation|"
    r"ratification|inspeximus|exemption|protection|appointment|signification|"
    r"notification|restitution|revocation|association|acknowledg|lease|enrol|"
    r"memorandum|liberate|respite|acquittance|prohibition|safe[- ]conduct|"
    r"exemplification|admission|institution|collation)\b", re.I)
# An address opens "To …" — or, when OCR has eaten the "To", straight with
# "the <office-holder>".
_ADDR_TITLE_RE = re.compile(
    r"^(?:To\s+)?the\s+(?:" + "|".join(sorted(TITLE_WORDS, key=len, reverse=True))
    + r")s?\b", re.I)
# The Latin volumes address the same way with the salutation the letter opens
# on: "Rex vicecomiti Berk', salutem." then the command, "Sciatis quod …".
# Both halves are boundary words in the vocabulary, so the letter was being
# cut between its address and its order exactly as an English writ was.
_LATIN_SALUTE_RE = re.compile(r"\bsalutem\b\s*[.,;:]*\s*$", re.I)
# The rubric the printed calendars set before a Latin act ("De damis datis .—",
# "Pro abbate de Glaston '.—") is the act's TITLE, not an act. Two shapes: it
# closes on the dash that introduces the act, or it is simply too short to be
# one. 60 characters is above the longest rubric read in the corpus sample
# ("Quietantia perambulationis. Notingham, Leycestre, Roteland, Huntindon .—",
# which the dash catches anyway) and far below a Latin act, which recites its
# whole business before the witness clause.
_RUBRIC_DASH_RE = re.compile(r"[-–—]\s*$")
_HEADING_MAX_CHARS = 60
# The warranty closing an act ("By K.", "By p.s.-", "By bill of the Exchequer",
# the Latin "Per Macy Besill'.") is the one thing that ends in a dash without
# being a rubric: the scans read the endorsement mark as one. It belongs to the
# act ABOVE it, so it neither leads into the act below nor stands as an act.
_WARRANTY_RE = re.compile(r"^(?:By|Per)\s")
# The printed inquisitions post mortem head each record with its number and
# the dead tenant's name in small capitals ("622. SIBYL DE LA GRAVE.") and
# then print the writ that opened the inquest. The heading is that record's
# title; severing it left the writ anonymous and the name standing alone. The
# heading also carries the tenant's descent when the editors printed it ("41.
# JOHN DE BURDELEYS, knight, son and heir of John de Burdeleys, who held of
# the king in chief, a minor in the king's wardship."), so it gets a length of
# its own: the number-then-name shape is specific enough to carry it.
_IPM_HEAD_RE = re.compile(r"^\d{1,4}[.,]\s+[-'‘\"]?[A-Z]")
_IPM_HEAD_MAX_CHARS = 200
# The rubrics open with the same Latin prepositions the `latin` act rule reads
# ("De vinis .—", "Pro rege .—"), which is why they became boundaries at all.
# `Rex` is the head of a royal address the printed abbreviation splits in two
# ("Rex L. | principi de Aberfrau salutem.").
# Restricting the short-heading rule to that shape keeps it away from English
# acts, which lead with their act word and are caught by the command test.
_LEAD_WORD_RE = re.compile(r"(?:De|Pro|Rex|Quia|Item|Hibernia)\b")
# The close roll prints a recognisance as its PARTIES and then the act
# ("Lawrence de Lynford to Edward prince of Wales. Recognisance for 400
# marks…"): the same division of labour as an address, the line saying who and
# the sentence after it saying what. The taxonomy already knows the convention
# (see _NAME_FIRST_ACTS below); the splitter did not, so every debtor stood as
# an act of his own with the recognisance beside him. Gated on the act that
# follows actually BEING the recognisance: read on its own, "… to Robert de
# Watevill; for a fine." is the tail of a respite, not a party line.
_PARTIES_RE = re.compile(r"\bto\s+(?:the\s+)?[A-Z][^.]{0,140}\.?\s*$")
_PARTIES_ACT_RE = re.compile(r"Recognisances?\b")
_PARTIES_MAX_CHARS = 200
# An editorial aside is printed in brackets and can contain a boundary word
# ("[ Parl. Writs. : vol. i. p. 301.]"), so cutting inside one splits a
# citation in half. Looking back a bounded distance rather than balancing the
# whole entry keeps one stray OCR bracket from suppressing every later cut.
_BRACKET_LOOKBACK = 80
# "Quia" and "Cum" open a Latin act ("Quia rex intellexit per inquisitionem
# …") and they also open the next paragraph of the act already running ("Quia
# etiam magnates nostri Hibernie …", "Cum igitur ad optinenda predicta auxilia
# …"). The resumptive particle is what tells them apart: it points back at
# what was just said, so it can only be a continuation, and a letter to the
# archbishop of Dublin was coming out as three acts because of it.
_RESUMPTIVE_RE = re.compile(
    r"(?:Quia|Cum|Sciatis)\s+(?:etiam|vero|autem|enim|igitur|tamen|ideo|quidem)\b")


def is_bare_address(act: str) -> bool:
    """True if the piece is only an address ('To the sheriff of York.' — or the
    OCR-decapitated 'the sheriff of Stafford.', or the Latin 'Rex vicecomiti
    Berk, salutem.') with no command of its own: the front half of a writ,
    which must not be left standing as an act."""
    t = act.lstrip()
    if _ADDRESS_CMD_RE.search(t):
        return False
    if t[:3] == "To " or _LATIN_SALUTE_RE.search(t):
        return True
    # decapitated form: short, opens with a known office-holder, ends like an
    # address (the command would have carried the verbs)
    return bool(_ADDR_TITLE_RE.match(t)) and len(t.split()) <= 10


def leads_into_next_act(piece: str, nxt: str = "") -> bool:
    """True if the piece introduces the act that FOLLOWS it instead of being
    one: an address, a printed rubric, an inquisition's numbered heading.

    `nxt` is the opening of that following act, which one rule has to read
    (see _PARTIES_ACT_RE). Every case here merges two pieces into one, so the
    rule can only ever under-split. That is deliberate: a false boundary makes
    two false records out of one true one, which is the worse error.
    """
    t = piece.strip()
    if not t or INHERIT_RE.match(t) or _WARRANTY_RE.match(t):
        return False        # "The like …" is an act, however short it is,
                            # and a warranty belongs to the act above
    if _ADDRESS_CMD_RE.search(t):
        return False        # it carries a command of its own: it is an act
    if is_bare_address(t) or _RUBRIC_DASH_RE.search(t):
        return True         # a rubric closes on the dash that opens its act
    if (len(t) <= _PARTIES_MAX_CHARS and _PARTIES_ACT_RE.match(nxt.lstrip())
            and _PARTIES_RE.search(t)):
        return True         # "A to B." naming the parties of the act after it
    if len(t) <= _IPM_HEAD_MAX_CHARS and _IPM_HEAD_RE.match(t):
        return True         # an inquisition's numbered heading
    return len(t) < _HEADING_MAX_CHARS and bool(_LEAD_WORD_RE.match(t))


def is_warranty(piece: str) -> bool:
    """True if the piece is only the note of who warranted the act ABOVE it."""
    t = piece.strip()
    return (bool(_WARRANTY_RE.match(t)) and len(t) < _HEADING_MAX_CHARS
            and not _ADDRESS_CMD_RE.search(t))


# How far back to look for the lead-in sentence an act really starts on.
# Long enough for a full close-roll address ("To Master Richard de Clifford,
# escheator this side Trent."), short enough not to reach the act before it.
_LEAD_IN_LOOKBACK = 220
# How many candidate sentence starts to try. The calendars abbreviate inside an
# address ("… for common pleas in co. Middlesex."), and every one of those stops
# looks like a sentence end, so the nearest candidate is often only the tail of
# the address. A few tries reach the real start; many would reach the act above.
_LEAD_IN_TRIES = 4


def _act_starts_at(text: str, pos: int, floor: int) -> int:
    """Where the act cut at `pos` really begins, never before `floor`.

    The close roll prints "To [addressee]. Order to […]" and only "Order" is a
    boundary word, so an addressee named in person (rather than by office, which
    the vocabulary does read) was left on the END of the act above: six writs on
    one membrane came out with five addressees attached to the wrong writ. If a
    sentence in front of the cut only leads into an act, the act starts there.
    """
    starts = [m.end() for m
              in _ACT_BREAK_RE.finditer(text, max(floor, pos - _LEAD_IN_LOOKBACK), pos)
              if floor < m.end() < pos]   # the break AT pos is the cut itself
    nxt = text[pos:pos + 40]
    for q in reversed(starts[-_LEAD_IN_TRIES:]):
        if leads_into_next_act(text[q:pos], nxt):
            return q
    return pos


def act_cut_points(text: str) -> list[int]:
    """Offsets in `text` where a new act opens (0 is always one of them)."""
    cuts = [0]
    for m in _ACT_BREAK_RE.finditer(text):
        # match at a position rather than on a slice: no pattern in
        # BOUNDARY_RE is anchored, so the two are equivalent, and slicing a
        # 90,000-character entry once per candidate boundary is not.
        if not BOUNDARY_RE.match(text, m.end()):
            continue
        if _RESUMPTIVE_RE.match(text, m.end()):
            continue        # the next paragraph of this act, not the next act
        back = text[max(0, m.end() - _BRACKET_LOOKBACK):m.end()]
        if back.rfind("[") > back.rfind("]"):
            continue        # inside an editorial aside, not between acts
        cuts.append(_act_starts_at(text, m.end(), cuts[-1]))
    return sorted(set(cuts))


def split_spans(text: str) -> list[tuple[int, int]]:
    """(start, end) of every act in `text`, in order, covering it with no gaps.

    Two repairs stop the boundary vocabulary from over-splitting, which is the
    dangerous failure: a false boundary turns one true record into two false
    ones, where a missed one merely leaves them together.

      * a lead-in joins the act that FOLLOWS it, because "To the sheriff of
        Kent.", "De damis datis .—" and "622. SIBYL DE LA GRAVE." are the
        opening of the next act, not acts (see leads_into_next_act);
      * a fragment too short to be an act joins the act BEFORE it, because
        what is printed after an act and under this length ("By K.", "Vacated.",
        "Pro rege.") is that act's endorsement, not the next act's opening.
    """
    if not text or not text.strip():
        return []
    cuts = act_cut_points(text)
    spans = [(c, cuts[i + 1] if i + 1 < len(cuts) else len(text))
             for i, c in enumerate(cuts)]
    joined: list[tuple[int, int]] = []
    i = 0
    while i < len(spans):
        start, end = spans[i]
        i += 1
        # greedy: the Latin letter is rubric, then address, then command
        # ("De conductu . Rex … salutem. Sciatis quod …"), so a lead-in
        # followed by another lead-in still ends at the one act they open
        while i < len(spans) and leads_into_next_act(
                text[start:end], text[spans[i][0]:spans[i][0] + 40]):
            end = spans[i][1]
            i += 1
        joined.append((start, end))
    # Fragments and warranties attach to the nearest real act, never to each
    # other: two fragments in a row ("… Teste ut supra. Pro rege. De vinis
    # .—Mandatum …") would otherwise add up past the length floor and stand as
    # a third act that nobody enrolled.
    out: list[tuple[int, int]] = []
    head: int | None = None            # fragments still waiting for their act
    for start, end in joined:
        # judged on the piece's OWN length: a run of fragments must not add up
        # to something that clears the floor.
        chunk = text[start:end]
        if len(chunk.strip()) < _MIN_ACT_CHARS or is_warranty(chunk):
            if out:
                out[-1] = (out[-1][0], end)   # tail of the act before it
            elif head is None:
                head = start                  # head of the act that follows
            continue
        out.append((head if head is not None else start, end))
        head = None
    if head is not None:               # nothing in the text reached act length
        out.append((head, len(text)))
    return out


def split_acts(text: str) -> list[str]:
    """The text of each act in `text`. A block with no internal formula stays
    whole, so this returns [text] rather than nothing for ordinary prose."""
    return [text[s:e].strip() for s, e in split_spans(text)] or [text]


# Some entries name the ADDRESSEE first and the act after it ("To Thomas de
# Broncille, rector of Chelmesforde. Dispensation to hold…"), where the
# English chancery usually leads with the act ("Grant to…"). Reading only the
# opening word left most of the Papal Registers unclassified (around 70% of
# some volumes) and mislabelled others as bare orders. Requiring an explicit
# act word straight after the addressee is more specific than the generic
# "To the …" rule, so this runs first.
# The addressee clause itself contains periods, since the registers abbreviate
# freely ("To T. de B., rector of X."), so the clause cannot simply be "text up
# to the first period": the act word is located directly instead.
_ADDRESSED_START_RE = re.compile(r"^(?:To\s+)?[A-Z]")
_ADDRESSED_WINDOW = 220
# the generic catch-all inside RULES: a match on this alone is weak evidence,
# so an explicit act word after the addressee outranks it
_WEAK_ORDER_RE = re.compile(r"^To the [a-z]")
# The act words a clerk can write after the addressee are the SAME vocabulary
# as the line-initial rules, so they are derived from it rather than kept as a
# second list that would drift. Four codes are held back: `order`'s own pattern
# IS the address shape, so it is restated as a plain word here; `note` (a later
# marginal annotation), `latin` (a bare preposition, far too common mid-text)
# and `inquisition` (a numbered heading) never follow an addressee.
_ADDRESSED_SKIP = {"order", "note", "latin", "inquisition"}
_ADDRESSED_EXTRA = (
    ("order", r"(?:Strict o|O)rders?\b"),
    ("licence", r"Leave\b"),
    ("mandate", r"Concurrent mandate\b"),
)
_ADDRESSED_RULES = [(c, re.compile(rx)) for c, rx in _RULES
                    if c not in _ADDRESSED_SKIP] + \
                   [(c, re.compile(rx)) for c, rx in _ADDRESSED_EXTRA]
# Acts whose calendars print the PARTIES before the act word: the papal
# registers ("Walter de Maydenstan. Provision of a canonry"), where the scans
# lose the "To" outright, and the close-roll recognisance ("A to B.
# Recognisance for 20l."). Every other act is read only after an explicit
# "To …" address: an entry that opens with anything else opens with its OWN
# act, and reading past it would type a run-on entry by its second act.
_NAME_FIRST_ACTS = {"provision", "dispensation", "indult", "faculty",
                    "absolution", "respite", "restitution", "mandate",
                    "licence", "confirmation", "inspeximus", "grant",
                    "protection", "recognisance"}
# An act word heads a formula, and a calendar formula runs on in lower case
# ("Order to…", "Writ of aid", "Grant, for life,", "Provision ; of a canonry",
# "Faculty (recapitulating…"). A capital or a full stop after the word means it
# is a citation or a heading, not this entry's act ("[Foedera; Parl. Writs.]").
_ACT_TAIL_RE = re.compile(r"[,;:(\s]+[a-z]")


def classify_addressed(text: str) -> tuple[str, str] | None:
    """(type, source) for an entry that names its addressee first, else None."""
    t = text.lstrip()
    if not _ADDRESSED_START_RE.match(t):
        return None
    head = t[:_ADDRESSED_WINDOW]
    named = t.startswith("To ")
    # The scans read the full stop that closes an address as a comma often
    # enough to matter ("To the same, Faculty to confer…"). Only after an
    # explicit address: after a bare name a comma is just a comma.
    breaks = (". ", ", ") if named else (". ",)
    best = None                       # the EARLIEST act word wins, so a later
    for code, rx in _ADDRESSED_RULES:  # mention cannot outrank the real act
        if not named and code not in _NAME_FIRST_ACTS:
            continue
        for m in rx.finditer(head):
            if m.start() > 3 and head[m.start() - 2:m.start()] in breaks \
                    and _ACT_TAIL_RE.match(head, m.end()):
                if best is None or m.start() < best[0]:
                    best = (m.start(), code)
                break
    return (best[1], "address-formula") if best else None


def classify(text: str, prev_type: str | None,
             language: str | None = None) -> tuple[str, str]:
    """Return (type_code, type_source) for an item's text.

    prev_type carries the act type of the antecedent ("The like…" inherits it).
    In the live corpus each entry is a single item, so prev_type is supplied by
    the caller from the *previous entry in the same source file* (etl.enrich),
    which is how a "The like for the city of York" entry inherits the type of
    the act it elaborates.

    `language` is the LANGUAGE OF THE VOLUME the item sits in
    (`volumes.language`), and it exists because every rule above is an
    ENGLISH calendar formula, matched case-sensitively: "Pardon to", "Grant
    to", "Mandate to". A Latin original cannot match them, so it fell to
    "other" and the site printed "Unclassified" over it -- which says the
    edition tried to identify the act and failed, when in truth the English
    vocabulary was never applicable. Measured 2026-10-24 on the served
    corpus: **55,819 of the 73,304 entries in Latin volumes, 76.1%, were
    typed "other"**, and they are 35% of every unclassified entry in the
    corpus. The one Latin rule above catches only the six openings
    `De|Pro|Rex|Quia|Cum|Sciatis`.

    So a Latin volume's fall-through is `latin`, the type code and label
    ("Latin act") this taxonomy already has. It is a statement about which
    vocabulary applies, not a guess at the act.

    Only `language == "latin"` does this. A `mixed` volume holds both, so
    failing the English rules there is weak evidence, and its 1,856
    fall-throughs are deliberately left alone.
    """
    t = _SCAN_NOISE_RE.sub("", text.lstrip(), count=1)
    if INHERIT_RE.match(t):
        if prev_type:
            return prev_type, "inherited"
        # no antecedent (e.g. first entry on a page): fall through and try to
        # classify the elliptical text on its own merits rather than defaulting.
    for code, rx in RULES:
        if rx.match(t):
            # "To the abbot of X. Faculty to absolve" matches the generic
            # catch-all but is really a faculty: let an explicit act word
            # after the addressee outrank it, and only it.
            if code == "order" and _WEAK_ORDER_RE.match(t):
                break
            return code, "formula"
    addressed = classify_addressed(t)
    if addressed:
        return addressed
    for code, rx in RULES:            # the weak catch-all, if nothing better
        if rx.match(t):
            return code, "formula"
    for code, rx in FALLBACK:
        if rx.search(t):
            return code, "phrase"
    # Last: the volume's own language. An English formula never matched
    # because none was ever going to. See the docstring for the 55,819.
    if (language or "").lower() == "latin":
        return "latin", "volume-language"
    return "other", "default"
