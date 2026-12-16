#!/usr/bin/env python3
"""Lost letters: royal grants written out again because the holder lost them.

WHY THIS EXISTS

The owner, 16 November 2026: "i think lost grants are interesting", after a
probe of the citation network found letters "accidentally lost" in about 300
entries. A grant lived twice: in the letters the holder kept, and in the
chancery's enrolment of them. An annuitant showed his letters at the Exchequer
to be paid; a pardoned man showed his pardon in court. When the letters were
lost the chancery copied the enrolment out again (an exemplification), granted
again "in lieu of" them, or issued a new writ, often on the holder's oath
"that the letters have been accidentally lost and he will surrender them if
found".

A document is read as lost where the entry says so of the document itself:
"letters ... have been (accidentally) lost, burnt, stolen", "he has lost the
said letters", "letters which he has lost", "cannot be found", or a loss word
with the promise to surrender the letters "if found". Each row says:

  act       copied (an exemplification), granted again, confirmed, a new writ
            or order, or said in passing
  cause     war, fire, theft, sea, decay, accident, or not said
  what      what the lost document was or granted
  holder    who lost it
  sworn     oath, promise (to surrender if found), both, or neither
  swearer   the holder, or another person (an attorney, a servant)
  lost_date the first dated letters the entry recites (etl.entrylinks.citations_in)
  county    for the map: a house or town by confirmation_prices.place_of,
            else the first "co. X", else the one county of its linked places

    python3 scripts/lost_letters.py --db data/rolls_current.db

Writes data/aalt/lost_letters.csv. Read-only on the corpus.
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import confirmation_prices as cp  # noqa: E402
from etl.db import connect  # noqa: E402
from etl.entrylinks import citations_in  # noqa: E402
from etl.forenames import is_forename  # noqa: E402
from etl.textnorm import dehyphenate  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "aalt", "lost_letters.csv")

# "lust" is the scan's "lost" ("These letters have been casually lust").
LOSS = (r"(?:lost|lust|burnt|burned|stolen|destroyed|consumed|perished|eaten\s+by\s+(?:worms|rats|mice|vermin)"
        r"|torn\s+up|carried\s+off|taken\s+away|purloined|embezzled|amiss\w*|perdit\w*)")
DOC = (r"(?:letters|charters?|patents?|writs?|deeds?|muniments|evidences|indentures?|bulls?|exemplifications?"
       r"|originals?|tall(?:y|ies)|writings?|chirographs?|pardons?|licen[cs]es?|commissions?|protections?"
       r"|safe-?conducts?|acquittances?|accounts|litter\w*|cart(?:a|e|am|as|is)|scriptum)")
ADV = r"(?:(?:[\w-]+ly|so|since|all|both|either|thereby|there|now|afterwards|then|by\s+accident|by\s+mischance),?\s+){0,2}"
DOC_RE = re.compile(rf"\b{DOC}\b", re.I)
# "letters ... have been lost": the passive needs "been", or "having stolen" would count
PASSIVE = re.compile(rf"(?P<gap>[^.;:]{{0,90}}?)\b(?:(?:are|were|was|is|being)\s+{ADV}|(?:have|has|had|having)\s+{ADV}been\s+{ADV}"
                     rf"|(?:asserts?\s+|alleges?\s+|said\s+|says\s+|sworn\s+)?to\s+have\s+been\s+{ADV}){LOSS}\b"
                     rf"(?!\s*\(fracta\))", re.I)
NOT_FOUND = re.compile(r"(?P<gap>[^.;:]{0,60}?)\b(?:(?:cannot|could\s+not|can\s+not)\s+be\s+found|are\s+not\s+to\s+be\s+found)",
                       re.I)
ACTIVE = re.compile(rf"\b(?:(?:has|have|had|having)\s+{ADV}|(?:he|she|they|who)\s+{ADV}){LOSS}\s+(?:the\s+said\s+|the\s+|his\s+"
                    rf"|her\s+|their\s+|a\s+like\s+|a\s+|its\s+)?(?:[\w-]+\s+){{0,2}}{DOC}\b", re.I)
RELATIVE = re.compile(rf"\b{DOC}\b[^.;:]{{0,70}}?\bwhich\s+(?:he|she|they|it|the\s+said\s+[\w-]+|[A-Z][\w-]+)\s+(?:has|have|had)\s+"
                      rf"{ADV}(?:lost|mislaid)\b", re.I)
BARE = re.compile(rf"\b{DOC},?\s+{ADV}{LOSS}\s+(?:by|in|at|through|on|or)\b", re.I)
# a clause boundary or another thing lost between the document and the verb
GAP_BAD = re.compile(r"\b(?:as|that|who|whom|because|whereas|since|parts|tenements?|goods|lands?|ships?|horses?|castles?"
                     r"|towns?|manors?|church|merchandise|wools?|houses?|men|lieges|people|life|lives|sight|limbs?)\b", re.I)
# the promise that a found original goes back to be cancelled
PROMISE = re.compile(r"\b(?:surrender(?:ed)?|restored?|cancelled|delivered|returned)\b[^.;]{0,45}?\bif\s+(?:they\s+(?:are|be)\s+"
                     r"|it\s+(?:is|be)\s+|the\s+same\s+(?:are|be)\s+)?(?:ever\s+)?f?ound\b(?!\s+(?:that|later|to\b|guilty|remiss|fit"
                     r"|in\b|by\b|on\b))|\bif\s+found\b[^.;]{0,30}?\b(?:surrender|cancel)\w*", re.I)
LOSS_WORD = re.compile(r"\b(?:lost|lust|burnt|burned|stolen|destroyed)\b", re.I)
OATH = re.compile(r"\boath\b|\bsworn\b|\bswore\b|\btestif\w+|\btestimony\b", re.I)
SWEARER = re.compile(r"\b(?:as|on\s+the\s+oath\s+of|testimony\s+of)\s+(?P<who>he|she|they|it|[A-Z][\w'’-]+(?:\s+[\w'’-]+){0,6}?)"
                     r"(?:,[^,;.]{0,60},)?\s+(?:has|have|had)?\s*(?:personally\s+)?(?:taken|made|that\b|,?\s*(?:knight|esquire))", re.I)


def loss(t: str) -> tuple | None:
    """(start, end) of the words saying a document was lost, or None."""
    for d in DOC_RE.finditer(t):          # every document word: one failed reading must not hide the next
        for pat in (PASSIVE, NOT_FOUND):
            m = pat.match(t, d.end())
            if m and not GAP_BAD.search(m.group("gap")):
                return d.start(), m.end()
    for pat in (ACTIVE, RELATIVE, BARE):
        m = pat.search(t)
        if m:
            return m.span()
    p = PROMISE.search(t)
    if p:
        near = [w for w in LOSS_WORD.finditer(t) if abs(w.start() - p.start()) < 400]
        if near:
            return min(near, key=lambda w: abs(w.start() - p.start())).span()
    return None


# the scan's "Eixemplification", "Exeniplification"; or the copy's own words when the first is lost
EXEMPLIFY = re.compile(r"\b\w{0,2}x\w{0,4}pli\w{0,5}tion\b|\btenou?r\s+of\s+(?:the\s+)?(?:enrolment|letters)\b", re.I)
CONFIRM = re.compile(r"^\W*(?:inspeximus|inspexirnus|intpeximus|confirmation|ratification)", re.I)
GRANT = re.compile(r"^\W*(?:grant|the\s+like|appointment|commitment|licence|pardon|protection|presentation|whereas|revocation"
                   r"|in\s+consideration|release)\b|\bin\s+lieu\s+of\b|\bagain\b|\banew\b", re.I)
PAPERWORK = {"writ", "writs", "tally", "tallies", "indenture", "indentures", "accounts", "acquittance", "acquittances"}
ARCHIVE = re.compile(r"\bmuniments\b|\bevidences\b|\bcharters\s+and\s+(?:muniments|writings|evidences)\b|\bwritings\b", re.I)


def act_of(t: str, doc: str, roll: str) -> str:
    if EXEMPLIFY.search(t[:160]):
        return "copied"
    if CONFIRM.match(t):
        return "confirmed"
    if doc in PAPERWORK and roll != "patent":
        return "a new writ or order"
    if GRANT.search(t[:300]) or roll == "patent" and GRANT.search(t):
        return "granted again"
    return "said in passing"


# War needs an agent or an event: "(French)" is the letters' language, "[French Roll]" the editor's
# reference, and "lent to the king for the war" no loss by war.
CAUSES = [(k, re.compile(p, re.I)) for k, p in (
    ("war", r"\b(?:by|of)\s+(?:the\s+|certain\s+)?(?:Scots|Scotch|Scottish|French|Welsh|Bretons?|Flemings|rebels|enemies|commons"
            r"|insurgents|men\s+of\s+Flanders)\b|\bthe\s+French\s+entered\b|\b(?:Welsh|Scotch)\s+(?:rebels|wars?)\b"
            r"|\benem(?:y|ies)\b|\binsurrection\b|\binsurgents\b|\binvasions?\b|\braids?\b|\bsiege\b|\bwars?\s+of\b"
            r"|\bin\s+(?:the\s+)?(?:last\s+|late\s+)?(?:time\s+of\s+)?(?:the\s+)?wars?\b|\brebels?\b|\bhostil\w*"),
    ("fire", r"\b(?:fire|burnt|burned|lightning|conflagration|flames?|consumed)\b"),
    ("theft", r"\b(?:stolen|robbed|robbers?|thieves|theft|taken\s+away|carried\s+off|purloined|embezzled)\b"),
    ("sea", r"\b(?:sea|ships?|shipwreck|drowned|floods?|wreck\w*)\b"),
    ("decay", r"\b(?:worms|rats|mice|vermin|rotten|worn|decay\w*|torn\s+up)\b"),
    ("accident", r"\b(?:accident\w*|casual\w*|mischance|mishap|misfortune|misadventure|negligen\w*|careless\w*)\b"))]
WHAT = [(k, re.compile(p, re.I)) for k, p in (
    ("a pardon", r"\bpardon"),
    ("a wardship or marriage", r"\bwardship\b|\bcustody\s+and\s+marriage\b|\bmarriage\s+of\b|\bcustody\s+of\s+the\s+(?:lands|possessions)"),
    ("an office or keeping", r"\boffice\s+of\b|\bkeep(?:er|ing)\s+of\b|\bcustody\s+of\b|\bconstable\w*|\bsteward\w*|\bbailiff\b"
                             r"|\bbailiwick\b|\bforester\w*|\bparker\b|\bporter\b|\bappoint\w*|\bwardenship\b|\busher\b"),
    ("an annuity or wages", r"\byearly\b(?!\s+rent)|\ba\s+year\b|\bdaily\b|\ba\s+day\b|\bannuity\b|\bpension\b|\bwages\b"
                            r"|\bfee\s+of\b"),
    ("a licence", r"\blicen[cs]e\b"),
    ("liberties, a market or fair", r"\bliberties\b|\bfranchises?\b|\bmarkets?\b|\bfairs?\b|\bfree\s+warren\b|\bcharters?\b"),
    ("land or rent", r"\bmanors?\b|\blands?\b|\btenements?\b|\bin\s+fee\b|\bmessuages?\b|\brents?\b|\badvowsons?\b"
                     r"|\bplot\s+of\s+ground\b|\bacres?\b|\bisle\s+of\b"),
    ("a protection or safe-conduct", r"\bprotection\b|\bsafe-?conduct\b"))]
HOLDERS = [(k, re.compile(p, re.I)) for k, p in (
    ("a religious house", r"\babbots?\b|\babbess\b|\bpriors?\b|\bprioress\b|\bconvent\b|\bcanons\b|\bnuns\b|\bmonks\b"
                          r"|\bdean\s+and\s+chapter\b|\bhospital\b|\bbrethren\b|\bcollege\b"),
    ("a town", r"\bburgesses\b|\bcitizens\b|\bmayor\b|\bcommonalty\b|\bmen\s+of\s+the\s+town\b|\bgood\s+men\s+of\b"
               r"|\binhabitants\b|\bbarons\s+of\b(?!\s+the\s+exchequer)|\bgild\b|\bguild\b"),
    ("a lord or lady", r"\b(?:duke|duchess|earl|countess|marquis|baron|lord|lady)\b"),
    ("the king's household", r"\b(?:king'?s|his)\s+(?:yeoman|esquire|servant|serjeant|groom|valet|clerk|knight|squire|carpenter|mason"
                             r"|physician|surgeon|minstrel|falconer|huntsman|chaplain|confessor|butler|cook|usher|porter"
                             r"|messenger|chamberlain|kinsman|kinswoman|damsel|nurse|tailor|skinner|armourer|bowyer)"
                             r"|\b(?:groom|yeoman|serjeant|usher|valet|clerk)\s+of\s+the\s+(?:king'?s\s+)?(?:chamber|household"
                             r"|hall|larder|kitchen|buttery|pantry|stable|wardrobe|scullery|spicery|poultry|bakehouse|cellar"
                             r"|crown)|esquire\s+(?:for|of)\s+the\s+body|about\s+the\s+king'?s\s+person"),
    ("a knight", r"\bknight\b|\bchivaler\b"),
    ("an esquire", r"\besquire\b|\bgentleman\b"),
    ("a clerk or priest", r"\bclerk\b|\bchaplain\b|\bparson\b|\bvicar\b|\brector\b|\bmaster\b|\bdean\b|\b(?:arch)?bishop|\bcardinal\b"),
    ("a woman", r"\blate\s+the\s+wife\b|\bwife\b|\bwidow\b|\bdaughter\b|\bdame\b|\bsister\b|\bshe\s+has\b"),
    ("a merchant", r"\bmerchants?\b|\bdraper\b|\bmercer\b|\bgoldsmith\b|\bfishmonger\b|\bvintner\b|\bgrocer\b"))]
CO = re.compile(r"\bco\.\s*([A-Z][a-z]+)|\bcount(?:y|ies)\s+of\s+([A-Z][a-z]+)")


def first_kind(table, text: str, other: str) -> str:
    return next((k for k, p in table if p.search(text)), other)


def holder_words(t: str) -> str:
    """The words naming who the letters were for: after "at the request of", "in favour of" or "to"."""
    head = t[:300]
    m = re.search(r"\b(?:at\s+the\s+request\s+of|in\s+favour\s+of|on\s+the\s+oath\s+of)\s+(?:the\s+)?", head, re.I)
    if m:
        return head[m.end():m.end() + 120]
    m = re.search(r"\b(?:to|for)\s+(?:the\s+)?(?=[A-Z]|king|abbot|prior|mayor|burgesses|citizens|dean)", head)
    return head[m.end():m.end() + 120] if m else head


def read(text: str) -> dict | None:
    """The lost document in one entry, or None where the entry loses none."""
    t = dehyphenate(" ".join((text or "").split()))
    span = loss(t)
    if not span:
        return None
    a, b = span
    clause = t[a:b]
    d = DOC_RE.search(clause)
    doc = d.group(0).lower() if d else ""
    window = t[max(0, a - 30):b + 120]
    who = holder_words(t)
    # the requester may be a townsman for his town: "at the request of John Aldey ... a grant to the mayor and barons of Sandwich"
    holder = first_kind(HOLDERS, who, "") or first_kind(HOLDERS[:2], t[:300], "")
    if not holder and re.search(r"\bshe\s+has\b", t):
        holder = "a woman"
    oath, promise = bool(OATH.search(t)), bool(PROMISE.search(t))
    s = SWEARER.search(t) if oath else None
    swearer = ""
    if s:
        name = s.group("who")
        # "as he has taken oath" is the holder; "as John Roggers has taken oath" may be another
        swearer = ("the holder" if name.lower() in ("he", "she", "they", "it") or name.split()[0].lower() in who.lower()
                   else "another person")
    # the loss and how, to the end of its sentence: "lost through an invasion of the Scots"
    end = re.search(r"[.;]\s", t[b:b + 140])
    return {"clause": clause[:160], "doc": doc, "words": t[a:b + (end.start() if end else 140)][:220],
            "cause": first_kind(CAUSES, window, "not said"),
            "what": ("a writ, tally or account" if doc in PAPERWORK else
                     "a house's or family's archive" if ARCHIVE.search(t[max(0, a - 80):b])
                     else first_kind(WHAT, t[:600], "not said")),
            "holder": holder or "a person, no rank given",
            "sworn": "both" if oath and promise else "oath" if oath else "promise" if promise else "neither",
            "swearer": swearer, "span": span,
            "cited": [(iso, pos) for _, iso, _, _, pos in citations_in(t)]}


_UNITS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9}
_TEENS = {"tenth": 10, "eleventh": 11, "twelfth": 12, "thirteenth": 13, "fourteenth": 14, "fifteenth": 15, "sixteenth": 16,
          "seventeenth": 17, "eighteenth": 18, "nineteenth": 19, "twentieth": 20, "thirtieth": 30, "fortieth": 40,
          "fiftieth": 50}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}
MONTH_NO = {m.lower(): i for i, m in enumerate(("January", "February", "March", "April", "May", "June", "July", "August",
                                                 "September", "October", "November", "December"), 1)}
# "dated 11 May in the king's third year": the reigning king's year, as the Edward III volumes write it
OWN_YEAR = re.compile(r"\bdated\s+(\d{1,2})\s*(" + "|".join(MONTH_NO) + r")(?:\b|(?=in\b)),?\s*(?:in\s*)?(?:the\s+king'?s|his|the)\s+"
                      r"((?:twenty|thirty|forty|fifty)[\s-]?)?(\w+)\s+year", re.I)


def own_year_date(t: str, king: str) -> str:
    """The ISO date of letters "dated D Month in the king's Nth year" of the reigning king, or ""."""
    from etl.parsing import regnal_to_year
    m = OWN_YEAR.search(t)
    if not m or not king:
        return ""
    tens, word = (m.group(3) or "").strip(" -").lower(), m.group(4).lower()
    n = _TENS.get(tens, 0) + _UNITS.get(word, 0) if tens else _UNITS.get(word) or _TEENS.get(word)
    if not n:
        return ""
    day, month = int(m.group(1)), MONTH_NO[m.group(2).lower()]
    year = regnal_to_year(king, n, month, day)
    return f"{year}-{month:02d}-{day:02d}" if year and 1 <= day <= 31 else ""


# Words that name nobody: the copy and its original share them by form, not by person.
NOT_A_NAME = {"exemplification", "these", "westminster", "chancery", "edward", "henry", "richard", "john", "king", "exchequer",
              "calendar", "letters", "patent", "england", "london", "the", "grant", "with", "this", "that", "they", "membrane",
              "part", "cont", "inspeximus", "confirmation", "pardon", "licence", "appointment", "michaelmas", "easter",
              "trinity", "hilary", "saint", "mary", "william", "thomas", "robert", "walter", "roger", "hugh", "nicholas",
              "richard", "simon", "geoffrey", "ralph", "peter", "philip", "adam", "stephen", "alice", "joan", "margaret",
              "parr"}  # "Parr" is the scan's "Part"
NAME = re.compile(r"\b[A-Z][a-z'’]{3,}\b")
# "Henry de Lacy, earl of Lincoln": a title, which other entries of the day share without being the grant
TITLED = re.compile(r"\b(?:earl|bishop|duke|lord|count|countess|archbishop|prior|abbot|dean|lady)\s+of\s+([A-Z][a-z'’]+)")


def originals(conn, rows: list, texts: dict) -> int:
    """Find each lost letter's own enrolment: an entry of the cited date on the Patent or Charter Roll sharing
    names with the copy. Fill what, who and where from it where the copy does not say. Returns how many found."""
    found = 0
    for r in rows:
        # letters patent and charters only: an inquisition's lost writ shares a surname with anyone that day
        if not r["lost_date"] or r["roll"] not in ("patent", "charter") or r["act"] not in ("copied", "granted again",
                                                                                            "confirmed"):
            continue
        t = texts[r["slug"]]
        mine = {w.lower() for w in NAME.findall(t)} - NOT_A_NAME - {w.lower() for w in TITLED.findall(t)}
        best = []
        for slug, text in conn.execute("SELECT slug, entry_text FROM entries WHERE entry_date = ? AND is_canonical = 1"
                                       " AND roll_type_id IN (1, 8) AND slug <> ?", (r["lost_date"], r["slug"])):
            shared = mine & ({w.lower() for w in NAME.findall(text or "")} - NOT_A_NAME)
            best.append((len(shared), slug, " ".join((text or "").split()), sorted(shared)))
        best.sort(reverse=True)
        if not best:
            continue
        top, second = best[0][0], best[1][0] if len(best) > 1 else 0
        # two shared names and no other entry of that day as good; or one surname that no other entry shares
        if not (top >= 2 and second < top or top == 1 and second == 0 and len(best[0][3][0]) >= 5):
            continue
        found += 1
        _, slug, t, shared = best[0]
        r["original"], r["shared"] = slug, " ".join(shared)
        filled = []
        if r["what"] == "not said":
            w = first_kind(WHAT, t[:600], "not said")
            if w != "not said":
                r["what"] = w
                filled.append("what")
        if r["holder"] == "a person, no rank given":
            h = first_kind(HOLDERS, t[:300], "")
            if h:
                r["holder"] = h
                filled.append("holder")
        r["filled"] = " ".join(filled)
    return found


def busy_places(conn, floor: int = 3) -> set:
    """Spellings of places the corpus links to `floor` entries or more. A stray row
    is rare: the corpus's own "Hexham" (1 entry) sits in Suffolk."""
    best = collections.Counter()
    for name, n in conn.execute("SELECT v.variant_name, l.entry_count FROM location_variants v JOIN locations l ON l.id = v.location_id"
                                " UNION ALL SELECT canonical_name, entry_count FROM locations"):
        k = cp._key(name or "")
        best[k] = max(best[k], n or 0)
    return {k for k, n in best.items() if n >= floor}


def county_of(t: str, holder: str, issue: str, look: tuple, span: tuple, roll: str = "patent",
              busy: frozenset | set = frozenset()) -> tuple:
    """(place, county, how) for the map, or ("", "", ""). A "co. X" counts in the
    opening or near the loss: one far down a list of exceptions put Thomas de
    Dacre's pardon in Lancashire. An inquisition or a close roll entry may hold
    several records ("Inquisition ... in co. Suffolk", then a petition about
    Denbigh), so there only a county near the loss counts. The places the corpus
    links to an entry are not used: they put the earl of Arundel in Sussex and a
    grant issued at Reading in Berkshire."""
    if holder in ("a religious house", "a town"):
        kind = "religious" if holder == "a religious house" else "town"
        place, county = cp.place_of(t, kind, issue, look)
        if county:
            return place, county, "house or town"
    a, b = span
    near = lambda i: a - 200 <= i <= b + 200  # noqa: E731
    opening = 0 if roll in ("ipm", "inq-misc", "close") else 400
    for m in CO.finditer(t):
        if m.start() >= opening and not near(m.start()):
            continue
        c = cp.county_name(m.group(1) or m.group(2))
        if c:
            return "", c, "co."
    places = look[1]
    for m in NAMED.finditer(t[:400]):
        if not opening and not near(m.start()) or cp._key(m.group(1)) not in busy:
            continue
        k = cp._key(m.group(1))
        before = t[:m.start()].split()[-1:] or [""]
        # the place of issue is spliced into the text ("at the request of the Westminster, king's yeoman");
        # "a charter dated at York" was sealed there; a man is no place: "heir of Edmund de Mortuo Mari"
        if (k in ("westminster", cp._key(issue)) or TITLE.search(t[max(0, m.start() - 30):m.start() + 3])
                or before[0].lower() == "dated" or is_forename(m.group(1).split()[0])
                or is_forename(before[0].strip(",;"))):
            continue
        if places.get(k):
            return m.group(1), places[k], "a place named"
    return "", "", ""


NAMED = re.compile(r"\b(?:of|in|at)\s+(?:the\s+(?:town|city|castle|manor|park|forest|port|lordship|honour|vill)\s+of\s+)?"
                   r"((?:St\.?\s+)?[A-Z][a-z'’]+(?:[\s-]+(?:upon|on|in|le|by|under)?[\s-]*[A-Z][a-z'’]+){0,2})")
# "earl of Huntingdon", "bishop of Lincoln": a title, not where the grant was
TITLE = re.compile(r"\b(?:earl|duke|duchess|count|countess|marquis|bishop|archbishop|lord|baron|abbot|abbess|prior|prioress"
                   r"|dean|archdeacon|chancellor|treasurer|justice|warden|master)\s+of\s*$", re.I)


def rows(conn) -> list:
    q = " OR ".join(("lost", "lust", "burnt", "burned", "stolen", "destroyed", "consumed", "perished", "eaten",
                     '"torn up"', "purloined", "embezzled", '"carried off"', '"taken away"', "amiss*", "perdit*",
                     '"cannot be found"', '"could not be found"', '"not to be found"'))
    return conn.execute(
        "SELECT e.id, e.slug, e.year, e.entry_date, rt.code, m.short_code, e.regnal_year, e.volume_id, e.entry_text,"
        " e.raw_location_text, e.location_id FROM entries_fts f JOIN entries e ON e.id = f.rowid"
        " JOIN roll_types rt ON rt.id = e.roll_type_id LEFT JOIN monarchs m ON m.id = e.monarch_id"
        " WHERE entries_fts MATCH ? AND e.is_canonical = 1 AND rt.code <> 'papal'", (q,)).fetchall()


# An entry that opens as an exemplification; up to two words before it are the margin's place of issue.
OPENS_EXEMPLIFICATION = re.compile(r"^\W*(?:[\w']+,?\s+){0,2}\w{0,2}x\w{0,4}pli\w{0,5}tion\b", re.I)
# The periods the page and the doc compare: reigns, with Edward IV cut at his return in 1471.
PERIODS = (("Edward II", "edw2", None), ("Edward III", "edw3", None), ("Richard II", "ric2", None),
           ("Henry IV", "hen4", None), ("Henry V", "hen5", None), ("Henry VI", "hen6", None),
           ("Edward IV, 1461-70", "edw4", (1461, 1470)), ("Edward IV, 1471-74", "edw4", (1471, 1474)),
           ("Edward IV, 1475-83", "edw4", (1475, 1483)))


def in_period(king: str, year, period: tuple) -> bool:
    """A period is (label, king or None for any, (first year, last year) or None)."""
    _, k, span = period
    return (k is None or king == k) and (span is None or bool(year) and span[0] <= int(year) <= span[1])


def copies(conn, lost: set, periods: tuple = PERIODS) -> list:
    """Per period: (label, Patent Roll entries, exemplifications, of them saying a document was lost)."""
    n = collections.Counter()
    for king, year, c in conn.execute("SELECT m.short_code, e.year, COUNT(*) FROM entries e JOIN monarchs m ON m.id = e.monarch_id"
                                      " WHERE e.is_canonical = 1 AND e.roll_type_id = 1 GROUP BY m.short_code, e.year"):
        for p in periods:
            if in_period(king, year, p):
                n[p[0]] += c
    ex, ex_lost = collections.Counter(), collections.Counter()
    for slug, king, year, text in conn.execute(
            "SELECT e.slug, m.short_code, e.year, e.entry_text FROM entries_fts f JOIN entries e ON e.id = f.rowid"
            " JOIN monarchs m ON m.id = e.monarch_id WHERE entries_fts MATCH 'exemplification OR exemplication'"
            " AND e.is_canonical = 1 AND e.roll_type_id = 1"):
        if OPENS_EXEMPLIFICATION.match(" ".join(text.split())[:80]):
            for p in periods:
                if in_period(king, year, p):
                    ex[p[0]] += 1
                    ex_lost[p[0]] += slug in lost
    return [(p[0], n[p[0]], ex[p[0]], ex_lost[p[0]]) for p in periods]


def tables(conn, out: list) -> None:
    """Per 1,000 canonical entries by reign; the oath and the lag by reign; Edward IV by year and by volume."""
    order = [k for k, in conn.execute("SELECT short_code FROM monarchs ORDER BY reign_start")]
    base = ("SELECT {key}, COUNT(*) FROM entries e JOIN monarchs m ON m.id = e.monarch_id"
            " JOIN roll_types rt ON rt.id = e.roll_type_id WHERE e.is_canonical = 1 AND {where} GROUP BY {key}")
    n_all = dict(conn.execute(base.format(key="m.short_code", where="rt.code <> 'papal'")))
    n_pat = dict(conn.execute(base.format(key="m.short_code", where="rt.code = 'patent'")))
    pat = [r for r in out if r["roll"] == "patent"]
    print(f"\n{'reign':6} {'patent':>7} {'/1,000':>7} {'all':>5} {'/1,000':>7} {'sworn':>6} {'by another':>10} {'median lag':>10}")
    for k in order:
        if n_pat.get(k, 0) < 1000:
            continue
        p = [r for r in pat if r["king"] == k]
        a = [r for r in out if r["king"] == k]
        rep = [r for r in a if r["act"] in ("copied", "granted again")]
        sworn = sum(1 for r in rep if r["sworn"] in ("oath", "both"))
        who = [r["swearer"] for r in rep if r["swearer"]]
        other = f"{who.count('another person')}/{len(who)}" if who else ""
        share = f"{100 * sworn / len(rep):.0f}%" if rep else ""
        lags = [r["lag_years"] for r in a if r["lag_years"] != ""]
        print(f"{k:6} {len(p):7} {1000 * len(p) / n_pat[k]:7.2f} {len(a):5} {1000 * len(a) / n_all[k]:7.2f}"
              f" {share:>6} {other:>10} {(statistics.median(lags) if lags else ''):>10}")
    by_year = dict(conn.execute("SELECT e.year, COUNT(*) FROM entries e JOIN roll_types rt ON rt.id = e.roll_type_id"
                                " WHERE e.is_canonical = 1 AND rt.code = 'patent' AND e.year BETWEEN 1440 AND 1490 GROUP BY e.year"))
    lost_y = collections.Counter(r["year"] for r in pat)
    print("\npatent, per 1,000 by year:", " ".join(f"{y}:{1000 * lost_y[y] / n:.1f}" for y, n in sorted(by_year.items())
                                                   if n >= 200))
    vol_n = dict(conn.execute("SELECT v.volume_code, COUNT(*) FROM entries e JOIN volumes v ON v.id = e.volume_id"
                              " WHERE e.is_canonical = 1 AND v.roll_type_id = 1 GROUP BY v.volume_code"))
    vol_span = {v: (a, b) for v, a, b in conn.execute("SELECT volume_code, date_range_start, date_range_end FROM volumes")}
    lost_v = collections.Counter(r["volume"] for r in pat)
    print("\npatent volumes 1399-1509, per 1,000:")
    for v, n in sorted(vol_n.items(), key=lambda kv: vol_span[kv[0]][0] or ""):
        a, b = vol_span[v]
        if a and "1399" <= a[:4] <= "1509" and n >= 500:
            print(f"  {a[:4]}-{(b or '')[:4]} {v:44} {lost_v[v]:4} of {n:6,} = {1000 * lost_v[v] / n:.2f}")
    print("\nexemplifications per 1,000 Patent Roll entries, and how many say the letters were lost:")
    for label, n, ex, ex_lost in copies(conn, {r["slug"] for r in out}):
        if n:
            print(f"  {label:20} {ex:4} of {n:6,} = {1000 * ex / n:5.2f}   lost {ex_lost:3} ({100 * ex_lost / ex if ex else 0:.0f}%)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True)
    args = ap.parse_args()
    conn = connect(args.db, readonly=True)
    found = []
    for eid, slug, year, date, roll, king, ry, vol, text, issue, loc in rows(conn):
        r = read(text)
        if r:
            found.append((eid, slug, year, date, roll, king, ry, vol, text, issue, r))
    look = cp.gazetteer(conn)
    busy = busy_places(conn)
    vols = dict(conn.execute("SELECT id, volume_code FROM volumes"))
    out, texts = [], {}
    for eid, slug, year, date, roll, king, ry, vol, text, issue, r in found:
        t = dehyphenate(" ".join(text.split()))
        texts[slug] = t
        place, county, how = county_of(t, r["holder"], (issue or "").strip(" .,"), look, r.pop("span"), roll, busy)
        cited = r.pop("cited")
        lost = cited[0][0] if cited else own_year_date(t, king or "")
        out.append({"slug": slug, "year": year or "", "date": date or "", "roll": roll, "king": king or "",
                    "regnal_year": ry or "", "volume": vols.get(vol, ""), "act": act_of(t, r["doc"], roll), **r,
                    "lost_date": lost, "lag_years": (year - int(lost[:4])) if year and lost else "",
                    "place": place, "county": county, "placed_by": how, "original": "", "shared": "", "filled": ""})
    print(f"  dated by 'the king's Nth year': {sum(1 for r in out if r['lost_date'] and not OWN_YEAR.search(texts[r['slug']]) is None)}")
    print(f"  originals found: {originals(conn, out, texts)}")
    for r in out:
        if r["original"] and not r["county"]:
            t = " ".join(conn.execute("SELECT entry_text FROM entries WHERE slug = ?", (r["original"],)).fetchone()[0].split())
            place, county, _ = county_of(dehyphenate(t), r["holder"], "", look, (0, 0), "patent", busy)
            if county:
                r.update(place=place, county=county, placed_by="the original", filled=(r["filled"] + " county").strip())
    out.sort(key=lambda r: (r["year"] or 0, r["slug"]))
    cols = ["slug", "year", "date", "roll", "king", "regnal_year", "volume", "act", "cause", "what", "holder", "sworn",
            "swearer", "lost_date", "lag_years", "place", "county", "placed_by", "original", "shared", "filled", "doc",
            "clause", "words"]
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(out)
    print(f"{len(out):,} lost documents -> {os.path.relpath(OUT, ROOT)}")
    for k in ("roll", "act", "cause", "what", "holder", "sworn", "swearer"):
        print(f"  {k}: {collections.Counter(r[k] for r in out).most_common()}")
    lags = [r["lag_years"] for r in out if r["lag_years"] != ""]
    print(f"  dated: {len(lags):,}; median lag {statistics.median(lags)} years")
    print(f"  placed by county: {sum(1 for r in out if r['county']):,} of {len(out):,}")
    tables(conn, out)


if __name__ == "__main__":
    main()
