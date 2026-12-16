#!/usr/bin/env python3
"""Raptus in the rolls: every entry that names a rape, a ravishment or an abduction of a person.

WHY THIS EXISTS

The owner, 17 November 2026: "a full investigation of EVERY raptus case found in the rolls or similar:
what proportion are raptus? when do they specify abduction? how many cases & trends? when do we think
it's approximately that, eg. wapuit being rapuit?" The finding that shapes the reader is one case read
whole: Margery de la Beche, taken from her manor of Beaumes by Reading on Good Friday 1347, is "abducted"
in the Close Roll's order to bring her before the keeper (`close-ia_cu31924091767925-01464`), "ravished
... and abducted her against her will" in the Patent Roll's commission, "the rape of" in a Fine Roll order
and three Patent Roll pardons, and "the abduction of" in the pardon to Gilbert de Haydok. One Latin word,
raptus, read by the calendars' translators five ways. So the English word chosen is no evidence of what
the act was; what the entry says around it is. Each mention is read for:

  family    rape, ravish, abduct, away ("carried her away"), latin (rapuit, raptus, de raptu),
            latin-abduct (abduxit, abducta), sexual (violated, deflowered, carnally knew)
  sense     woman, ward (an heir or a child, taken for his marriage), nun, person (no one named),
            or no case: sussex (the rapes of Sussex, a county division), surname, goods (things,
            beasts), formula (a list of crimes in a pardon or a commission), robbery (rapina)
  estate    the woman: wife, widow, daughter, nun, servant, not said (no "status" column: that name
            marks a decision ledger under data/aalt/, and this is a reading)
  away      the entry says she (or he) was carried, taken or led away, or abducted
  goods     taken with goods (the husband's action of trespass, "cum bonis viri")
  sexual    the entry names a sexual act
  will      "against her will" or "with her consent", the words the Statute of 1382 turns on
  victim    the woman named after the word ("Joan, wife of John Kemberteslond"), so one case met in several
            entries can be counted once
  approx    the word is read through an OCR misreading (ravislied for ravished, wapuit for rapuit)

    python3 scripts/raptus.py --db data/rolls_current.db

Writes data/aalt/raptus_cases.csv, one row per entry holding a case. Read-only on the corpus.

COUNTING CASES, NOT ENTRIES (19 November 2026)

One raid, Margery de la Beche's, was 48 canonical entries, so the entries overstated the 1340s. Each row now
carries `accused` (the man pardoned, the doers a complaint names, the man an appeal is against) and `case`, the
slug of its case's earliest row, from `join_cases`: one writ read twice, one woman (forename and surname, no two
husbands), the wife a complaint names by her husband, or her forename and an accused's surname. Reading the 66
rows of no named person whole (`data/aalt/raptus_read_by_hand.csv`, applied here) found 32 no case (the rapes of
Sussex, index lines, a chirograph read as raphum, timber, rescued prisoners) and 17 women the reader could not
name (Agatha, Goditha, Parnell: no known forename). And 19 canonical "cases" were ships: "took a ship of his ...
and carried her away". The words a taking can be told in without a raptus word (eloigned, enticed, detains her)
are searched too, into data/aalt/raptus_away_words.csv, with the hand's reading where a row was read.

THE TAKINGS THE HAND FOUND (21 November 2026)

All 327 canonical away rows are read now: of the 273 left unread on 19 November, 7 are takings (5 rows of 4
heirs eloigned from the king's wardship, 2 of men said to be idiots hidden from the king's examination), against
199 rows of goods, 43 of a man who eloigned himself and 15 of a prisoner. Until then a taking the hand found
lived in the document only, because the survey admitted a row only where a raptus word stood. Now a row the hand
reads as a case is admitted where the reader finds none, `found_by` "hand" (the reader's own rows say "reader");
and the hand's same words for someone it could not name ("the eldest daughter and co-heiress of Edmund Comyn", a
writ in one roll and her mother's answer in another) join one case, which no name, text or roll could join.

THE TAKING WORDS THE READER MISSED (21 November 2026, evening)

The Moeles pardon says "taking her away from him" and the pope's letter "seized and carried off the bishop-elect",
and the reader took neither: TAKEN_AWAY knew "carried", "took", "led" and "enticed", and "carried off" only before
"his wife". So every canonical row holding no raptus case that "seized and carried", "took her away", the king's
"custody" or "keeping", "married without licence" or "carried off" reaches was read (673 rows), and 33 rows of
them and of the 10 more the widened forms reach tell a person taken: 19 new cases, 11 of them men. "Carried off"
takes goods in 366 of 403 rows, and "married without licence" is a widow's or an heir's own marriage in 243 of 245.
TAKEN_AWAY takes the forms that took a person; asked of every entry they reach 21 rows, each read by hand, and the
846 rows the reader held before are unchanged in every column.

A SEXUAL WORD AS THE ONLY WITNESS (23 November 2026)

SEXUAL ("violated", "deflowered", "carnally knew", "lay with") was read only inside a case. Asked of every entry, it
stands in 240 canonical rows holding no case, all read: it takes a woman in 54, and the king's right, a charter or
an oath, a church or a sequestration, the peace, a truce, a liberty, a name or Latin "cognovit" in the rest. 5 of
the 54 tell a raptus no raptus word tells (a rape, a rape "as it is said", an attempt, a threat, and a wife
"violated ... and taken her away with goods"); the rest are dispensations for affinity, adultery, a cleric's, a
knight's or a nun's own sin, a marriage's terms. So no sexual word takes a woman alone, but the husband's complaint
of trespass does: "violated" a named wife after his close or house was broken, and "taken her away", read only where
no raptus or taking word makes the row a case (WITNESS_VIOLATED, WITNESS_TAKEN). They reach 4 entries, 2 already
cases, and the 862 rows the reader held before are unchanged in every column. A hand row with no taking or away word
is placed at its sexual word.

THE HUSBAND THE JOIN COULD NOT SEE (26 November 2026)

Waryn's two commissions on one complaint (1383, 1384) were one case only through the hand: the second names "Isabella
his wife" after "the evildoers who broke the close and houses of William Waryn", with no "complaint by", so woman_of
read "Isabella" alone. Of the 72 reader rows naming their woman "X his wife" (or daughter), 43 take the man from a
complaint; of the other 29, 13 name the owner of a close or house broken, each within 83 characters before the word,
and husband_named now reads him there. And woman_of returned before asking "the wife of John de Bathonia" wherever a
row named no woman, so the "one husband" join had never fired on a real row; 14 such rows carry their husband now.
On the served corpus 24 rows (21 canonical) carry a husband they did not, no case merges, the CSV is byte-identical,
and Waryn's pair is one case without the hand.
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from etl.canonical import canonical_sql  # noqa: E402
from etl.db import connect  # noqa: E402
from etl.forenames import forename_key, is_female_forename  # noqa: E402
from etl.phonetic import skeleton  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "aalt", "raptus_cases.csv")
AWAY_OUT = os.path.join(ROOT, "data", "aalt", "raptus_away_words.csv")

# The forms read as themselves. Anything else that reaches a family is an OCR reading (`approx`).
EXACT = {
    "rape": "rape", "rapes": "rape", "raped": "rape", "raping": "rape",
    "ravish": "ravish", "ravished": "ravish", "ravishing": "ravish", "ravishment": "ravish",
    "ravishments": "ravish", "ravisher": "ravish", "ravishers": "ravish", "ravishes": "ravish",
    "abduct": "abduct", "abducted": "abduct", "abducting": "abduct", "abduction": "abduct",
    "abductions": "abduct", "abductor": "abduct", "abductors": "abduct",
    "rapuit": "latin", "rapuerunt": "latin", "rapuerit": "latin", "rapuerint": "latin", "rapuisse": "latin",
    "raptus": "latin", "raptu": "latin", "rapta": "latin", "raptam": "latin", "raptum": "latin",
    "raptor": "latin", "raptores": "latin", "raptorem": "latin", "raptoribus": "latin", "rapere": "latin",
    "rapiendo": "latin", "raptibus": "latin",
    "abduxit": "latin-abduct", "abduxerunt": "latin-abduct", "abduxerit": "latin-abduct",
    "abduxerint": "latin-abduct", "abduxisset": "latin-abduct", "abducta": "latin-abduct",
    "abductam": "latin-abduct", "abducere": "latin-abduct", "abduci": "latin-abduct",
}
TARGETS = sorted({w for w in EXACT if len(w) >= 6})
# Tesseract's commonest confusions in these scans, longest first: a printed sh read sli, m read rn ...
OCR_PAIRS = (("sli", "sh"), ("rn", "m"), ("cl", "d"), ("li", "h"), ("ii", "u"), ("ri", "n"), ("vv", "w"),
             ("1", "l"), ("c", "e"), ("u", "n"), ("n", "u"), ("f", "s"), ("y", "v"))
# Real words a near-miss could be: never read as the word they resemble. "captus" (taken) is one letter
# from raptus and is in 1,340 entries; its own misreadings (eaptus, oaptus) are one letter from both.
NOT_VARIANTS = {"rapid", "rapine", "rapines", "rapina", "rapinam", "rapinis", "rapins", "rapin", "raptured",
                "rapist", "abducens", "abducendo", "abducant", "abducat", "abduce", "lavish", "ravine",
                "ravines", "ravens", "raven", "ravenna", "rapuntur", "capuit", "raving", "ravings"}
CONFUSABLE = ("captus", "captum", "capta", "captam", "captis", "captos", "capti", "capto", "aptus", "aptum",
              "apta", "capture", "captured", "raptured", "rapid", "rapine", "rapina", "lavish")

TOKEN = re.compile(r"[A-Za-z][A-Za-z'-]*")
FAMILY_STEM = re.compile(r"^(?:rap|rav|rau|abd)|apuit$|apuer|avish|avisli|aptu", re.I)
FEMALE_NOUN = re.compile(r"\b(?:wife|wives|daughters?|widow|woman|women|her|she|maid\w*|damsel\w*|nuns?|prioress|"
                         r"abbess|sisters?|mother|lady|girl|wench|virgin|uxor\w*|filia\w*|mulier\w*|eam|ipsam|"
                         r"monial\w*|vidua\w*|puell\w*)\b", re.I)
WARD = re.compile(r"\b(?:heirs?|ward|wards|wardship|marriage|son\s+and\s+heir|his\s+son|boy|infant|minor|"
                  r"heredem|heres|custodi\w*|maritagi\w*)\b", re.I)
NUN = re.compile(r"\b(?:nuns?|prioress|abbess|monial\w*|religious\s+woman|sister\s+of\s+the\s+house|professed)\b", re.I)
GOODS = re.compile(r"^\W*(?:the\s+|his\s+|her\s+|their\s+|certain\s+|divers\s+|said\s+)*(?:goods|chattels|cattle|"
                   r"horses?|oxen|cows?|sheep|beasts?|swine|pigs|corn|wool|ships?|vessels?|bona|catalla|averia|equos|"
                   r"boves|oves|porcos|merchandise|money|deer|timber|hay|wine|treasure|charters|muniments|"
                   r"records?|rolls|writs?|letters)\b", re.I)
SUSSEX = re.compile(r"^\s*(?:of|de)\s+(?:the\s+)?(?:Hasting\w*|Hastyng\w*|Pevens\w*|Peven\w*|Lewes|Brembr\w*|"
                    r"Brembe\w*|Bramb\w*|Arundel\w*|Arondel\w*|Chichest\w*|Cicestr\w*|Chichestre)", re.I)
SUSSEX_BEFORE = re.compile(r"(?:bailiff|bailiwick|steward|keeper|lord|lordship|honour|within|whole|said|the)\s+$", re.I)
CRIMES = re.compile(r"\b(?:treasons?|murders?|homicides?|felon\w*|insurrections?|rebellions?|trespass\w*|"
                    r"fire|arson|forestall\w*|treasure|thesaur\w*|forestal\w*|combustion\w*|incendi\w*|"
                    r"latrocin\w*|murdr\w*|mahemi\w*|maiheim\w*|assaltu|placitis|pleas|"
                    r"robber\w*|larcen\w*|burglar\w*|extortions?|oppressions?|conspirac\w*|misprisions?|"
                    r"proditionibus|murdris|feloniis|transgressionibus)\b", re.I)
AWAY = re.compile(r"\b(?:carried|carry\w*|took|taken|taking|led|lead\w*|enticed|drew|eloign\w*|withdrew|"
                  r"conveyed)\s+(?:her|him|them|the\s+said\s+\w+|[A-Z]\w+)\s+(?:\w+\s+){0,3}?away\b|"
                  r"\b(?:carried|took|led|enticed)\s+away\s+(?:the\s+said\s+)?(?:[A-Z]\w+|her|him)|"
                  r"\babduct\w*|\babdu(?:xit|xerunt|cta|ctam|cere)\b|\babduc\w*|\beloign\w*|"
                  r"\b(?:out\s+of\s+the\s+)?custody|\bwhither\s+(?:they|he)\s+would", re.I)
WITH_GOODS = re.compile(r"\b(?:with|together\s+with|and)\s+(?:the\s+)?(?:his\s+|her\s+|their\s+)?(?:goods|chattels)"
                        r"|\bcum\s+bonis|\bbona\s+et\s+catalla", re.I)
SEXUAL = re.compile(r"\b(?:violat\w*|deflower\w*|deflour\w*|carnal\w*|lay\s+with|lain\s+with|lie\s+with|"
                    r"concubu\w*|cognov\w*|stupr\w*|ravished\s+and\s+deflowered|defiled|lechery)\b", re.I)
WILL = re.compile(r"\b(?:against\s+her\s+will|against\s+the\s+will|contra\s+voluntatem|without\s+her\s+consent|"
                  r"with\s+her\s+consent|of\s+her\s+own\s+will|consent\w*|assent\w*\s+to|willingly)\b", re.I)
ROBBERY = re.compile(r"\brapin\w*", re.I)
# A taking told by a sexual word or the passive alone, read only where no raptus or taking word makes the row a case
# (23 November 2026). Of the 240 canonical rows a SEXUAL word stands in with no case, two are the husband's complaint
# of trespass, "broke the close and house of William Waryn ..., violated Isabella his wife and carried off his goods",
# and one of them also "taken her away", which TAKEN_AWAY's "took" does not reach (3 rows in all, 3 takings). So
# "violated" is read where it names the wife after a close or house broken: the one other row it takes a woman in,
# "had violate[d] his wife", is a husband's suspicion of adultery (1354). Asked of every entry where no case stands,
# the two forms reach those 2 rows and nothing else.
WITNESS_VIOLATED = re.compile(r"\bviolat(?:ed|e)(?=\s+(?:the\s+said\s+)?[A-Z][a-z]+,?\s*(?:his|the)\s+(?:wife|daughter)\b)")
WITNESS_TAKEN = re.compile(r"\btaken\s+her\s+(?:\w+\s+){0,3}?away\b")
BROKE_IN = re.compile(r"\bbr(?:oke|oken)\b[^.;]{0,120}?\b(?:closes?|houses?|gates?|doors?)\b", re.I)


def witnesses(text: str) -> list[tuple]:
    """The mentions a sexual word or "taken her away" makes where it is the only witness: (start, end, family,
    approx, word, sense), in the order they stand."""
    out = []
    for m in WITNESS_VIOLATED.finditer(text):
        if BROKE_IN.search(text[max(0, m.start() - 300):m.start()]):
            out.append((m.start(), m.end(), "sexual", False, m.group(0), "woman"))
    for m in WITNESS_TAKEN.finditer(text):
        ship = SHIP.search(text[max(0, m.start() - 400):m.start()] + " " + text[m.end():m.end() + 80])
        out.append((m.start(), m.end(), "away", False, m.group(0), "goods" if ship else "woman"))
    return sorted(out)
# A taking told in English with no raptus word: "carried her away", and the word orders the first reader missed,
# "carried away Amabilla his wife", "took away his wife Isabella", "carried off Joan his wife", "carried her off".
# And the forms read by hand on 21 November 2026 (evening) in the rows no raptus word reaches: "taking her away"
# (the Moeles ward), "seized and carried off the bishop-elect", "carried away John Solyere, his bondman", "carried off
# John de Hoton, his fellow canon", "carried him off", "carried off the said David", "carried away and still detain
# John his son", "causing her to be carried off". Asked of every entry they reach 21 rows, each read by hand.
# Not "[Name] was carried away" (Canterbury's chest, Boston's timber) or "she was carried off" (a ship).
_TA_NAME = r"[A-Z][A-Za-z]+\*?(?:\s+(?:(?:de|le|la|atte|of)\s+)?[A-Z][a-z]+){0,2}"
_NOT_HIS = r"(?!\s?['’]\s?s\b|\s+s\s)"    # "Roger de Haule's goods", "the king s goods": his things, not him
_WHOLE = r"(?!\s+(?:(?:de|le|la|atte|of)\s+)?[A-Z][a-z]+)"    # the whole name, so "Roger" of "Roger de Haule's" is no man
TAKEN_AWAY = re.compile(r"\b(?:carried|took|taking|led|enticed)\s+(?:her|the\s+said\s+[A-Z]\w+)\s+(?:\w+\s+){0,3}?away\b|"
                        r"\b(?:carried|took|led)\s+(?:away|off)\s+(?:the\s+said\s+)?(?:" + _TA_NAME + r",?\s+)?"
                        r"(?:his|their)\s+(?:wife|daughter|son|servant|bondman|fellow[\s-]+canon)\b(?![’']s)|"
                        r"\bcarried\s+(?:her|him|the\s+said\s+[A-Z][a-z]+)\s+off\b|"
                        r"\bseized\s+and\s+carried\s+(?:off|away)\s+(?:the\s+bishop-elect\b|" + _TA_NAME + r"\b"
                        + _WHOLE + _NOT_HIS + r")|"
                        r"\bcarried\s+off\s+the\s+said\s+[A-Z][a-z]+\b" + _WHOLE + _NOT_HIS + r"|"
                        r"\bcarried\s+away\s+and\s+(?:still\s+)?detain\s+" + _TA_NAME + r",?\s+(?:his|their)\s+"
                        r"(?:son|daughter|wife)\b|"
                        r"\bher\s+to\s+be\s+carried\s+(?:off|away)\b")
SHIP = re.compile(r"\b(?:ships?|vessels?|barges?|cogs?|boats?|galleys?|balingers?|crayers?|hulks?|dro?u?mounds?|"
                  r"mariners|cargo|lading|laden|freighted|tackle|tackling|voyage|wreck)\b", re.I)


def ocr_fold(token: str) -> str:
    """The token with the scans' commonest misreadings put back, lowercased."""
    t = token.lower()
    for bad, good in OCR_PAIRS[:7]:
        t = t.replace(bad, good)
    return t


def _one_edit(a: str, b: str) -> bool:
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        return sum(x != y for x, y in zip(a, b)) == 1
    if la < lb:
        a, b = b, a
    for i in range(len(a)):
        if a[:i] + a[i + 1:] == b:
            return True
    return False


def family_of(token: str) -> tuple[str | None, bool]:
    """(family, approx) for one token: approx where it reaches the family only through an OCR misreading."""
    low = token.lower().strip("'-")
    if low in EXACT:
        return EXACT[low], False
    if low in NOT_VARIANTS or len(low) < 6 or not FAMILY_STEM.search(low):
        return None, False
    if "'" in low or token[0].isupper():
        return None, False                # "Rap'us", "Rapnor" (Radnor): a name or an abbreviation, not a slip
    folded = ocr_fold(low)
    if folded in EXACT:
        return EXACT[folded], True
    if any(_one_edit(low, c) or _one_edit(folded, c) for c in CONFUSABLE):
        return None, False
    for target in TARGETS:
        if low.endswith(target) and len(low) > len(target) + 1:
            return EXACT[target], True        # two words run together: "havingravished"
    for target in TARGETS:
        if _one_edit(folded, target) or _one_edit(low, target):
            return EXACT[target], True
    return None, False


def _clause(text: str, start: int, end: int, before: int = 220, after: int = 260) -> tuple[str, str]:
    """The words before and after a mention, cut at the sentence the mention sits in."""
    lo = max(0, start - before)
    pre = text[lo:start]
    cut = max(pre.rfind(". "), pre.rfind("; "))
    if cut > 0:
        pre = pre[cut + 2:]
    post = text[end:end + after]
    return pre, post


SUSSEX_NEAR = re.compile(r"\b(?:hundreds?|bailiwick|bailiff|port|Wynchels\w*|Winchels\w*|Hasting\w*|Hastyng\w*|"
                         r"Pevens\w*|Lewes|Brembr\w*|Bramb\w*|Arundel\w*|Chichest\w*|rope|Ropa|Sussex|"
                         r"knights'?\s+fees?|extent)\b", re.I)
INDEX_PAGE = re.compile(r",\s*\d{1,4}[.;,]")


def is_index_page(text: str) -> bool:
    """A printed index page stored as an entry ("Rape Cauardi, ... 98."): page numbers after every name."""
    return len(INDEX_PAGE.findall(text)) >= 12 and len(INDEX_PAGE.findall(text)) * 60 > len(text) * 0.5


# Latin "abducere" of timber and wares: the Close Rolls of Henry III let the king's grantees fell oaks and carry them
# away ("permittat ipsum priorem sine impedimento prosternere et abducere", "xxx. quercus ... sine impedimento
# chiminagii ... abducere", "ipsam quercum abducere"), the cheminage being the forest's toll on what is carried, and
# forbid wares to be carried out of the realm ("aliqua mercimonia ... abduci"). Of the 121 latin-abduct mentions in
# the corpus on 1 December, 22 stand beside these words, every one timber or wares: 7 had read a person or a woman
# (the hand had read 4 of them as goods; the other 3 were cases, one a canonical oak read as a woman, "ipsam quercum
# abducere"), 15 were unclear. No mention of a person taken stands beside one.
CARRIED_OFF = re.compile(r"\b(?:quercu\w*|robor\w*|arbor\w*|prostern\w*|chiminag\w*|cheminag\w*|mercimoni\w*)",
                         re.I)


def sense_of(text: str, start: int, end: int, family: str) -> str:
    """What this one mention is: a case (woman, ward, nun, person) or not one (sussex, surname ...)."""
    word = text[start:end]
    pre, post = _clause(text, start, end)
    near_after = post[:90]
    if ROBBERY.match(word):
        return "robbery"
    if family == "rape":
        if SUSSEX.match(post) or (word.lower() == "rapes" and re.match(r"^\s*of\s+[A-Z]", post)
                                  and not re.match(r"^\s*of\s+women", post)):
            return "sussex"
        if re.match(r"^\s*of\s+(?:the\s+)?[A-Z][a-z]+", post) and SUSSEX_BEFORE.search(pre[-30:]) \
                and not is_female_forename(re.match(r"^\s*of\s+(?:the\s+)?([A-Z][a-z]+)", post).group(1)) \
                and not re.match(r"^\s*of\s+(?:the\s+said\s+)?[A-Z][a-z]+,?\s+(?:wife|daughter|late)", post):
            return "sussex"
        if re.search(r"\b(?:honour|castle|hundred|lordship|barony|manor|town)\s+and\s+(?:the\s+)?$", pre, re.I) \
                or re.match(r"^\s*\(", post) or (SUSSEX_NEAR.search(pre[-120:] + " " + post[:80])
                                                   and not re.match(r"^\W*(?:and\s+abduction\s+)?of\s+(?:the\s+said\s+)?"
                                                                    r"[A-Z][a-z]+", post)):
            return "sussex"
        if word[0].isupper() and re.search(r"(?:\b[A-Z][a-z]+|\ble)\s+$", pre) and not re.search(
                r"\b(?:the|for|of|and|a)\s+$", pre, re.I):
            return "surname"
    if family == "latin" and re.match(r"^\W*(?:bona|catalla|averia|equos|boves|oves|denarios|pecuni\w*)", post):
        return "goods"
    named = re.match(r"^\W*(?:of|de)\s+(?:the\s+said\s+)?[A-Z][a-z]", post)
    if word.lower() in ("rapes", "ravishments", "raptibus") and not named:
        return "formula"                 # "a statute ... against those who commit disseisins, rapes"
    noun = family == "rape" or word.lower() in ("ravishment", "ravishments", "raptibus", "raptus", "raptu")
    if noun and (CRIMES.search(pre[-90:]) or CRIMES.search(near_after[:70])):
        # "except treason, murder, rape and common larceny": a crime named in a list, with no one it was done to
        named = re.match(r"^\W*(?:of|de)\s+(?:the\s+said\s+)?[A-Z][a-z]", post)
        if not named or re.search(r"\bexcept\b|\bsave\b|\bexcepted\b|\bexceptis\b", pre[-120:], re.I):
            return "formula"
    if family in ("abduct", "latin-abduct", "ravish") and GOODS.match(post):
        return "goods"
    if family == "latin-abduct" and CARRIED_OFF.search(pre[-120:] + " " + post[:40]):
        return "goods"
    if family == "latin-abduct" and re.search(r"\b(?:equos|equis|averia|bona|catalla|naves?|navem|blad\w*|"
                                             r"maeremi\w*|meremi\w*|vina|dolia|lanas?|merces|mercandis\w*|boves|oves)\b",
                                             pre[-80:] + post[:40], re.I):
        return "goods"
    if NUN.search(near_after) or NUN.search(pre[-60:]):
        return "nun"
    name = re.match(r"^\W*(?:of\s+)?(?:the\s+said\s+)?([A-Z][a-z]+)", post)
    if name and is_female_forename(name.group(1)):
        return "woman"
    if WARD.search(near_after[:70]) and not re.search(r"\b(?:wife|daughter|widow|woman)\b", near_after[:50], re.I):
        return "ward"
    if FEMALE_NOUN.search(near_after[:70]) or FEMALE_NOUN.search(pre[-50:]):
        return "woman"
    if FEMALE_NOUN.search(pre[-160:]) or any(is_female_forename(w) for w in re.findall(r"\b[A-Z][a-z]+", pre[-160:])):
        return "woman"
    if family == "rape" and re.search(r"[A-Z][a-z]+-?\s*$", pre[-3:] + word) and word[0].isupper():
        return "unclear"                 # "Rape-wey", "de Rape": a place or a name
    if name and family in ("rape", "ravish", "abduct", "latin", "latin-abduct"):
        return "person"
    return "person" if family in ("rape", "ravish", "latin") else "unclear"


CASES = ("woman", "ward", "nun", "person", "man", "unnamed")
# A row read whole by hand (`data/aalt/raptus_read_by_hand.csv`) may say what the reader cannot: a man or a boy
# taken (bondmen, a monk, a novice), a charge with no one named ("outlawed for rape"), or no case at all. Of the
# away words read on 21 November, "withdrew" is a man who eloigned himself (fled, deserted, left the realm), and
# "other" the word in another sense (a truce prolonged, the king's heart estranged, OCR noise).
NO_CASE_BY_HAND = ("goods", "prisoner", "formula", "robbery", "sussex", "name", "withdrew", "other")
HAND = os.path.join(ROOT, "data", "aalt", "raptus_read_by_hand.csv")
HAND_FIELDS = ("slug", "sense", "victim", "why", "words")
# `words`, for a row the hand found (found_by "hand"): the words in its text the hand read the taking by, as they
# stand there, whitespace and case aside. The row is placed at them where they stand once (`hand_words_at`), so its
# act, its accused and its woman are read where the taking is told, not at the entry's opening or at the first away
# word, which in a letter of several acts can be another act's. Empty where the hand named none; a row the reader
# found is placed at its raptus word whatever this says.


def read_by_hand(path: str = HAND) -> dict[str, dict]:
    """The rows read whole by hand, by slug. A sense the reader does not know is refused, not guessed at."""
    if not os.path.exists(path):
        return {}
    out = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["sense"] not in CASES + NO_CASE_BY_HAND:
                raise ValueError(f"{path}: {r['slug']} has sense {r['sense']!r}, not one of "
                                 f"{CASES + NO_CASE_BY_HAND}")
            out[r["slug"]] = r
    return out


def status_of(after: str) -> str:
    a = after[:160]
    if re.search(r"\b(?:nun|prioress|abbess|monial\w*)\b", a, re.I):
        return "nun"
    if re.search(r"\blate\s+(?:the\s+)?wife\b|\bwidow\b|\bquondam\s+uxor", a, re.I):
        return "widow"
    if re.search(r"\bwife\b|\buxor\w*", a, re.I):
        return "wife"
    if re.search(r"\bdaughter\b|\bfilia\w*", a, re.I):
        return "daughter"
    if re.search(r"\bservant\b|\bmaid\w*|\bancilla\w*", a, re.I):
        return "servant"
    return "not said"


# The man a woman is named by: a forename and up to three more names, "de" and "son of" inside it, but not "of" alone,
# which names where he lived ("John Chaldewell of Taxstede").
MAN = r"[A-Z][a-z]+(?:\s+(?:(?:de|le|la|del|atte|son\s+of)\s+)*[A-Z][a-z]+){0,3}"
VICTIM = re.compile(r"^\W*(?:and\s+(?:abduction|abducted|abducting)\s+)?(?:of\s+)?(?:the\s+said\s+)?"
                    r"(?P<name>[A-Z][a-z]+(?:\s+(?:(?:de|le|la|del|atte)\s+)*[A-Z][a-z]+)?)"
                    r"(?:,?\s+(?:late\s+)?(?:the\s+)?(?P<rel>wife|daughter|widow|servant)\s+of\s+(?:the\s+said\s+)?"
                    r"(?P<of>" + MAN + r"))?")


def victim_of(after: str) -> str:
    """The woman a mention names, as "Joan, wife of John Kemberteslond", so one case met in several entries
    can be counted once. Empty where the words after the mention name no woman."""
    m = VICTIM.match(re.sub(r"([a-z])-\s+([a-z])", r"\1\2", after))    # "Mar- gery": a word broken at a line end
    if not m:
        return ""
    if not is_female_forename(m.group("name").split()[0]) and m.group("rel") not in ("wife", "daughter", "widow"):
        return ""                        # "Roesia, late the wife of John de Rale": the relation says she is a woman
    out = m.group("name")
    if m.group("rel"):
        out += f", {m.group('rel')} of {m.group('of')}"
    return out


def read(text: str) -> dict | None:
    """Every raptus mention in one entry, and what the entry says around them; None where none is a case."""
    if is_index_page(text):
        return None
    mentions = []
    for m in TOKEN.finditer(text):
        fam, approx = family_of(m.group(0))
        if fam:
            mentions.append((m.start(), m.end(), fam, approx, m.group(0)))
    for m in TAKEN_AWAY.finditer(text):
        mentions.append((m.start(), m.end(), "away", False, m.group(0)))
    read_ = []
    for start, end, fam, approx, word in mentions:
        if fam == "away":
            pre, post = _clause(text, start, end)
            if SHIP.search(text[max(0, start - 400):start] + " " + text[end:end + 80]) \
                    and not re.search(r"\b(?:wife|daughter)\b", word):
                sense = "goods"              # "took a ship of his ... and carried her away": a ship is "her"
            else:
                sense = "woman" if re.search(r"\b(?:her|wife|daughter)\b", word) or FEMALE_NOUN.search(pre[-80:]) \
                    else "person"
        else:
            sense = sense_of(text, start, end, fam)
        read_.append((start, end, fam, approx, word, sense))
    cases = [r for r in read_ if r[5] in CASES]
    if not cases:
        read_ += witnesses(text)          # the only witness: never read beside a case, so no row the reader held moves
        cases = [r for r in read_ if r[5] in CASES]
    if not read_:
        return None
    if not cases:
        return {"case": False, "senses": collections.Counter(r[5] for r in read_), "mentions": read_}
    first = cases[0]
    lo = max(0, first[0] - 300)
    hi = min(len(text), cases[-1][1] + 400)
    window = text[lo:hi]
    pre, post = _clause(text, first[0], first[1])
    kinds = collections.Counter(r[5] for r in cases)
    sense = "woman" if kinds["woman"] else ("nun" if kinds["nun"] else ("ward" if kinds["ward"] else "person"))
    return {
        "case": True,
        "families": sorted({r[2] for r in cases}),
        "words": sorted({r[4] for r in cases}),
        "approx": all(r[3] for r in cases),
        "variants": sorted({r[4] for r in cases if r[3]}),
        "sense": sense,
        "status": status_of(post) if sense in ("woman", "nun") else "",
        "away": bool(AWAY.search(window)) or any(r[2] in ("abduct", "latin-abduct", "away") for r in cases),
        "goods": bool(WITH_GOODS.search(window)),
        "sexual": bool(SEXUAL.search(window)),
        "will": (WILL.search(window).group(0).lower() if WILL.search(window) else ""),
        "victim": next((v for v in (victim_of(_clause(text, c[0], c[1])[1]) for c in cases) if v), ""),
        "first": first[0],
        "snippet": " ".join(text[max(0, first[0] - 200):first[1] + 300].split()),
        "mentions": read_,
    }


# The Latin calendars name the same acts in Latin (30 November: 27 of the 137 rows still "other" were Latin writs):
# "De fuga perdonata", "Sciatis quod remisimus et quietum clamavimus" are pardons; "Mandatum est" (read "Mandatmn
# est" once), "Mandamus vobis", "Precipimus tibi" are orders; "dedit licenciam" is a licence.
ACTS = (("pardon", r"\bpardon|\bperdon|\bremisimus\b"),
        ("commission", r"\bcommission|\boyer and terminer|\bappointment of\b|\bassociation"),
        ("order", r"^(?:to\s+the|to\s+[A-Z])|\border\b|\bmandate\b|\bwrit\b|\bmandat(?:um|mn)\s+est\b|\bmandamus\b"
                  r"|\bprecipim"),
        ("inquisition", r"\binquisition|\binq\b"),
        ("licence", r"\blicen[cs]e|\blicenci"), ("grant", r"\bgrant|\bgift\b"),
        ("dispensation", r"\bdispensation|\babsolution"),
        ("acknowledgment", r"\backnowledg|\brecognisance|\bowes\b"))
# Two acts the calendars name first that ACTS does not know, read only where they open the entry: "Protection for
# the king's kinswoman Maud", "Protection and safe-conduct for Joan", "Safe-conduct for John de Leycestre"; and
# "Memorandum of a mainprise", "Memorandum that on 25 July" (5 and 7 of the 137). Anchored at the opening, because
# "the king's protection" and "the said memorandum" stand inside acts of every kind.
OPENING_KINDS = (("protection", r"^\W*(?:protection|safe-conduct)\b"), ("memorandum", r"^\W*memorandum\b"))


# The calendars name an act first ("Commission of oyer and terminer to", "Pardon to", "To the sheriff of Cornwall.
# Order to"), so an entry's opening is read in its first 40 characters only: a word deeper in a long first sentence
# ("married her without licence", "with mandate to the mayor", "by her order") is not the act. Measured on the 248
# rows reading "other" on 28 November: 40 to 80 characters move the same rows outside the inquisitions.
OPENING_CHARS = 40
# An opening that names no act: "to William Fyffyde, for the good service", in lower case, is a fragment whose act
# name the parser cut; "By an inquisition taken by the sheriff of Cambridge the king has learned" names the means the
# king acted on (284 corpus entries open "By", 122 with an act word in their first 40 characters); and "Whereas the
# king by writ commanded", "Inasmuch as", "Because" recite an earlier act, their own told at their end (418 of 4,097
# such openings hold an act word in their first 40 characters; 18 of them read, each the act recited).
CUT_OPENING = re.compile(r"^\W*(?:(?:to|[Bb]y)\s|(?:Whereas|Inasmuch|Because)\b)")
# An inquisition's record opens with its warrant ("Writ, 24 November", "Commission 10 April"), not with its act. Its
# act is the inquisition: of the 12 inq-misc reader rows on 30 November, 8 read "order" from their own warrant at
# their opening ("2216. Writ to the sheriff of Northampton to enquire whether"), 1 "grant" from a grant the jurors
# recite, and the ipm rows "licence" and "acknowledgment" from the findings ("with his licence", "it owes suit").
INQUISITION_ROLLS = ("ipm", "inq-misc")
# A recital tells its own act at its end, the king's answer to what it recites: "Whereas X is indicted of the rape
# of Y ..., the king of special grace has pardoned him", "Because the king is informed that ... the king has
# appointed". Of the 26 rows still "other" that open so (30 November), 21 end "the king ... has pardoned" or "the king
# pardons", 1 with an appointment, 1 with an order to stay process ("has commanded the justices"), and 3 with no act
# of the king's: a restoring of lands after a pardon the recital names ("the king by letters patent has pardoned ;
# the king, of special grace, has restored"), a declaration that an outlawry was null, and a papal petition. So the
# LAST clause the king is the subject of is read, and only its verb.
# Not "By an inquisition ... the king has learned that, whereas he ... commanded": its first king clause recites a
# writ inside a second "whereas", and its own act, an appointment 1,900 characters on, has "he" for its subject
# (patent-ia_calendarpatentr02changoog-04916).
RECITAL_OPENING = re.compile(r"^\W*(?:Whereas|Inasmuch|Because|Although|It\s+has\s+been\s+shown|"
                             r"Notification\s+that,?\s+whereas)\b", re.I)
# "the king ... has pardoned", the OCR's "the kinghas pardoned", "the kingpardons": the king's verb, with no full stop,
# semicolon or other king the subject between. "the king's wars" and the OCR's "the king s son" are no subject, nor
# is a king after a preposition ("pertains to the king for these trespasses ... committed", "shown to the king").
_KING = r"\bthe\s*king(?!\s?[’']\s?s\b|\s+s\s)"
KING_DOES = re.compile(r"(?<!\bto\s)(?<!\bof\s)(?<!\bfor\s)(?<!\bunto\s)(?<!\bfrom\s)(?<!\bwith\s)(?<!\bby\s)"
                       r"(?<!\bbefore\s)" + _KING + r"(?:(?!" + _KING + r")[^.;])*?(?:(?<=king)|\b)"
                       r"(?:has\s*|hereby\s+)?(pardon(?:s|ed)|appoint(?:s|ed)|grant(?:s|ed)|command(?:s|ed)|"
                       r"restore(?:s|d)|commit(?:s|ted))\b", re.I)
KING_ANSWERS = (("pardon", "pardon"), ("appoint", "commission"), ("grant", "grant"), ("command", "order"))


def answered_at_end(text: str | None) -> str:
    """The act a recital ("Whereas", "Inasmuch", "Because", "Although", "It has been shown") answers with at its end:
    the verb of the last clause whose subject is the king, where it pardons, appoints, grants or commands; "" for
    any other verb (he restores lands, commits a custody), for no such clause, and for an opening that is no
    recital."""
    text = text or ""
    if not RECITAL_OPENING.match(text):
        return ""
    last = None
    for last in KING_DOES.finditer(text):
        pass
    if last is None:
        return ""
    verb = last.group(1).lower()
    return next((act for stem, act in KING_ANSWERS if verb.startswith(stem)), "")


def named_at_opening(text: str | None) -> str:
    """The act an entry names at its opening: the first kind in ACTS whose word stands in its first OPENING_CHARS
    characters, as `act_of` reads its head (the word standing earliest gives the same act on all 922 rows and 87
    bases), else a kind of OPENING_KINDS the entry opens with; "" where none does, or where the opening names none
    (CUT_OPENING)."""
    head = (text or "").lstrip()[:OPENING_CHARS]
    if CUT_OPENING.match(head):
        return ""
    return (next((name for name, pat in ACTS if re.search(pat, head, re.I)), "")
            or next((name for name, pat in OPENING_KINDS if re.match(pat, head, re.I)), ""))


def act_of(text: str, first: int, base: str | None = None, opening: bool = True) -> str:
    """The kind of act the first mention sits in, read off the sentence that opens it, else the 600 characters
    before it. Where neither names an act, the act named at the entry's opening (`opening`: not an inquisition's),
    else the act a recital answers with at its end (`answered_at_end`), else at the opening of the entry a "The like"
    entry repeats (`base`, from `entries.like_of_entry_id`)."""
    head = text[max(0, first - 600):first]
    starts = [m.end() for m in re.finditer(r"(?:^|\.\s+)(?=[A-Z])", head)]
    lead = head[starts[-1]:] if starts else head
    for name, pat in ACTS:
        if re.search(pat, lead, re.I):
            return name
    for name, pat in ACTS:
        if re.search(pat, head, re.I):
            return name
    if opening:
        return named_at_opening(text) or answered_at_end(text) or named_at_opening(base) or "other"
    return "other"


FIELDS = ("slug", "canonical", "roll", "king", "year", "date", "decade", "volume", "page", "language", "act", "sense",
          "estate", "families", "words", "approx", "variants", "away", "goods", "sexual", "will", "victim", "accused",
          "case", "found_by", "snippet")

# A person as the calendars print one: a forename, then "son of", particles and up to two more names.
NAME = (r"[A-Z][a-z]+(?:\s+(?:son|daughter)\s+of\s+[A-Z][a-z]+)?"
        r"(?:\s+(?:(?:de|le|la|del|atte|of|ap|van|du)\s+)*[A-Z][a-z]+(?:-[A-Za-z]+)?){0,2}")
PARDONED = re.compile(r"\b(?:Pardon|The\s+like)\s+to\s+(?:the\s+said\s+)?(" + NAME + ")")
DOERS = re.compile(r"\bthat\s+(?:the\s+said\s+)?(" + NAME + r"(?:,?\s+(?:and\s+)?(?:the\s+said\s+)?" + NAME + r")*)")
APPEALED = re.compile(r"\b(?:against|versus|appellavit)\s+(?:him\s+)?(?:the\s+said\s+)?(" + NAME + ")")
# "on complaint by Thomas ap Adam", "at the suggestion of John Sotheron, knight"; the OCR writes the "by" "hy" or runs
# it into the name ("complaint byStephen").
COMPLAINANT = re.compile(r"\b(?:complaint\s+(?:by|hy|of)|suit\s+of|petition\s+of|suggestion\s+of)(?:\s+|(?=[A-Z]))(?:the\s+said\s+)?("
                         + NAME + ")")
# The wronged man an act names by his suit where it makes no complaint, measured 27 November 2026 over the 922 rows
# (docs/RAPTUS_IN_THE_ROLLS_2026-11-18.md, "The husband named otherwise, read"): the plaintiff of the plea a man was
# outlawed for not answering ("to answer touching a plea of Roger de Reyhamme that they abducted Margery his wife",
# "to answer Thomas le Coupere of Boterdon touching a plea that he ravished Joan, his wife"), and the man a trespass
# was done against ("an alleged trespass by John Halsam committed against Ralph de Percy knight, by rape of
# Philippa his wife"). That man is the husband and never the accused.
PLEA_OF = re.compile(r"\bplea\s+of\s+(?:the\s+said\s+)?(" + NAME + r")\s+that\b")
TO_ANSWER = re.compile(r"to\s+answer\s+(?:the\s+said\s+)?(" + NAME + r")[^.;]{0,60}?\btouching\s+a\s+plea\b")
WRONGED = re.compile(r"\b(?:committed|done|perpetrated)\s+against\s+(?:the\s+said\s+)?(" + NAME + ")")
WRONGED_BEFORE = re.compile(r"\b(?:committed|done|perpetrated)\s+$")
# The man a husband impleaded is the accused ("a writ whereby he impleaded Simon de Okham of having abducted
# Petronilla his wife"), and in a pardon "he" is the man pardoned for not prosecuting it.
IMPLEADED = re.compile(r"\b(?:he|who)\s+impleaded\s+(?:the\s+said\s+)?(" + NAME + ")")
# The doer a trespass is charged to: "an alleged trespass by John Halsam committed against Ralph de Percy".
TRESPASS_BY = re.compile(r"\btrespass\w*\s+by\s+(?:the\s+said\s+)?(" + NAME + ")")
# A man a "that" clause says "was" or "died" before the act's word is the man taken or the man dead, not a doer: "the
# pope is disturbed as hearing that Robert de Litelburs, knight, sent to the pope by king Edward, was on his return
# ... seized and despoiled", "given the king to understand that Robert Hanley her brother, whose heir she is, died
# seised ... and afterwards the said Thomas married her". Found 28 November 2026 placing the hand's rows at their
# words. Asked only of the clause's own words, to its first semicolon or full stop ("which traverse was tried" is
# another clause's); "who was his servant" and "William that was Robert's servant" describe a doer, and "were
# indicted" is the charge, so none of them refuses (each refused by a first, wider guard, measured on the 922 rows).
SUFFERED = re.compile(r"(?<!\bwho )(?<!\bwhich )(?<!\bthat )\b(?:was|were)\b"
                      r"(?!\s+(?:indicted|appealed|accused|charged|convicted|outlawed|attainted)\b)|\bdied\b")
CLAUSE_END = re.compile(r";|\.\s+(?=[A-Z])")


def _suffered(after: str) -> bool:
    """Whether the clause after a "that" clause's names says they "was" or "died": the man taken or the man dead."""
    return bool(SUFFERED.search(CLAUSE_END.split(after, maxsplit=1)[0]))
# The man an appeal is "of" brought it, and is the wronged man as the plaintiff of a plea is: "by reason of an appeal of
# John Ditton the elder against him ... for rape and abduction of Isabel wife of the said John"
# (close-ia_calendarofclos02grea-03353, 1385). Where she brought it herself she is no man of her husband's forename.
APPEAL_OF = re.compile(r"\bappeal\s+of\s+(?:the\s+said\s+)?(" + NAME + ")")
THE_WIFE_OF = re.compile(r"^\W*(?:and\s+abduction\s+)?(?:of\s+)?(?:the\s+said\s+)?(?:late\s+)?the\s+(?:wife|widow|daughter)\s+of\s+"
                         r"(?:the\s+said\s+)?(?P<man>" + MAN + ")")
HIS_WOMAN = re.compile(r"^\W*(?:of\s+)?(?:the\s+said\s+)?[A-Z][a-z]+,?\s+(?:his|their)\s+(?:wife|daughter|servant|sister)\b")
# "X his wife" where no complaint names the man: the owner of the close or house the act opens by saying was broken,
# "who broke the close and houses of William Waryn at Langetoft ..., ravished Isabella his wife" (a commission), "for
# having broken the close of one John Kemberteslond at Hiern and ravished Joan his wife" (a pardon). Measured on 26
# November 2026 over the 922 rows: 72 reader rows name their woman "X his wife" (or daughter), 43 with a complaint
# naming the man, and of the 29 without one, 13 name the close's owner, each within 83 characters before the word.
CLOSE_NOUN = r"(?:closes?|houses?|gates?|doors?|parks?|manors?|chambers?|granges?|dwellings?|dwelling-houses?)"
# The day can stand between the breaking and the close: "for breaking on Sunday before Christmas in the fifteenth year the
# close of John Maskarell, ravishing Clemence, wife of the said John" (patent-ia_calendarpatentr04blacgoog-01755, 1393).
ON_A_DAY = r"(?:on\s+(?:[A-Za-z]+\s+){1,8}?in\s+the\s+[a-z]+(?:-[a-z]+)?\s+year,?\s+)?"
CLOSE_OWNER = re.compile(r"\b(?:broke|broken|breaking)\s+" + ON_A_DAY + r"(?:and\s+entered\s+)?(?:into\s+)?(?:at\s+[A-Z][a-z]+\s+)?"
                         r"(?:the\s+)?" + CLOSE_NOUN + r"(?:,?\s+(?:and\s+)?(?:the\s+)?" + CLOSE_NOUN + r")*\s+of\s+"
                         r"(?:the\s+said\s+)?(?:one\s+)?(?P<man>" + MAN + ")")
# The man the act says was killed, where it names no close broken: "indicted of the death of Richard de Walleford, the
# rape of Margery daughter of the said Richard" (patent-ia_iowa_e3v10-02135, 1356), "for the death of John Fitz Hugh ...
# ravished Elizabeth his wife" (patent-ia_iowa_e3v11-03129, 1361).
DEATH_OF = re.compile(r"\bdeath\s+of\s+(?:the\s+said\s+)?(?:one\s+)?(?P<man>" + MAN + ")")
SECOND_OWNER = re.compile(r"\s*(?:,|and)\s+(?:the\s+said\s+)?[A-Z][a-z]+\s+(?:(?:de|le|la|del|atte)\s+)*[A-Z][a-z]+")
OWNER_REACH = 200        # characters from the owner's name to the word: the 13 measured sit within 83
NOT_A_NAME = {"The", "Order", "Pardon", "Commission", "King", "Writ", "Mandate", "Grant", "Licence", "Westminster"}


def _names(span: str) -> list[str]:
    return [n for n in re.findall(NAME, span) if n.split()[0] not in NOT_A_NAME and len(n.split()) > 1]


def accused_of(text: str, first: int) -> list[str]:
    """Who the act charges or pardons, read off the words before its first mention: the man pardoned ("Pardon to
    John de Dalton"), the doers a complaint names ("that Thomas son of Hugh de Gurney and others abducted"), or
    the man an appeal is brought against (never one a trespass was "committed against": he is the wronged man), the
    man a husband impleaded ("whereby he impleaded Simon de Okham"), or the doer of a trespass ("trespass by John
    Halsam"). Empty where none of these shapes stands before the word."""
    head = text[max(0, first - 700):first]
    near = head[-360:]
    for pat in (DOERS, APPEALED, IMPLEADED, TRESPASS_BY):
        hits = [h for h in pat.finditer(near)       # "committed against Ralph de Percy": the wronged man, not the accused
                if not (pat is APPEALED and WRONGED_BEFORE.search(near[:h.start()]))
                and not (pat is DOERS and _suffered(near[h.end():]))]
        if hits:
            got = _names(hits[-1].group(1))
            if got:
                return got
    hits = list(PARDONED.finditer(head))
    if hits:
        return _names(hits[-1].group(1)) or [hits[-1].group(1)]
    return []


# A bracket, bar or underscore standing alone is the OCR's margin rule ("Thomas le ] Coupere of Boterdon", "Ralph de _
# Percy").
STRAY_MARK = re.compile(r"\s[\[\]|_](?=\s)")


def _his_name(name: str) -> str:
    """A man's name without the place he is "of": "Hugh le Enveyse of Waledene" is Hugh le Enveyse, so he is keyed by
    Enveyse and not by Waledene. Kept whole where a forename alone stands before "of" ("John of Gaunt": the place is
    his name), never cut at "son of" or "daughter of", and "ap" kept ("Thomas ap Adam")."""
    for m in re.finditer(r"\s+of\s+(?=[A-Z])", name):
        before = name[:m.start()]
        if before.split()[-1] in ("son", "daughter"):
            continue
        return before if len(before.split()) > 1 else name
    return name


def _surname(name: str) -> str:
    return skeleton(re.sub(r"[^a-z]", "", name.split()[-1].lower())) if name and len(name.split()) > 1 else ""


def woman_of(victim: str, text: str = "", first: int = 0) -> tuple[str, str, str]:
    """(her forename, the man's forename, the surname) a row names its woman by, each folded; '' where unread.
    "Joan, wife of John le Hastang" gives (joan, john, hastang); "Joan Southyn" (joan, '', southyn); a bare
    "Alice his wife" takes her husband from the complaint the act opens with ("on complaint by Thomas ap Adam"), or,
    where it makes none, from the close it says was broken ("who broke the close and houses of William Waryn"). A man
    named by his forename alone ("Philippa wife of the said Ralph") takes the surname of the man those words name,
    where his forename is the same ("committed against Ralph de Percy"), and none where it is not."""
    m = re.match(r"(?P<fn>[A-Z][a-z]+)(?:\s+(?P<own>[^,]+?))?(?:,\s+(?:late\s+)?(?:the\s+)?"
                 r"(?:wife|daughter|widow|servant)\s+of\s+(?P<man>.+))?$", victim or "")
    if victim and not m:
        return "", "", ""
    fn = forename_key(m.group("fn")) if m else ""
    if m and m.group("man"):
        man = m.group("man")
        sur = _surname(man)
        if len(man.split()) == 1 and text:      # "Philippa wife of the said Ralph": the man the act names, if a Ralph
            named = husband_named(text, first)
            if named and forename_key(named.split()[0]) == forename_key(man):
                sur = _surname(named)
        return fn, forename_key(man.split()[0]), sur
    if m and m.group("own"):
        return fn, "", _surname(victim)
    if not victim and text:              # no woman named: "abducted the wife of John de Bathonia"
        wife = THE_WIFE_OF.match(re.sub(r"^\W*[A-Za-z]+", "", text[first:first + 160], count=1))
        if wife:
            return "", forename_key(wife.group("man").split()[0]), _surname(wife.group("man"))
    if text:
        after = text[first:first + 120]
        word = re.match(r"\W*[A-Za-z]+", after)
        if word and HIS_WOMAN.match(after[word.end():]):
            man = husband_named(text, first)
            if man:
                return fn, forename_key(man.split()[0]), _surname(man)
    return fn, "", ""


def husband_named(text: str, first: int) -> str:
    """The man "his wife" points to, read off the words before the mention: the complainant ("on complaint by
    Thomas ap Adam"), else the man his suit names (the plaintiff of a plea, the man a trespass was committed against,
    the man an appeal is "of"), else in a pardon the man pardoned for not prosecuting his writ ("whereby he impleaded
    Simon de Okham"), else, where no complaint or suit is made, the owner of the close or house broken ("who broke the
    close and houses of William Waryn", or on a named day, "breaking on Sunday before Christmas in the fifteenth year
    the close of John Maskarell"), else, where no close is named, the man killed ("the death of Richard de
    Walleford"). Keyed by his name, not his place ("Hugh le Enveyse of Waledene" is Hugh le Enveyse). '' where none
    stands, where the name is a forename alone, where two owners or two men killed are named ("of John Brid and
    William Hayward"), or where the suit, the owner or the man killed stands more than OWNER_REACH characters back."""
    head = STRAY_MARK.sub(" ", text[max(0, first - 700):first])
    hits = list(COMPLAINANT.finditer(head))
    if hits:
        man = hits[-1].group(1)
        return _his_name(man) if len(man.split()) > 1 else ""
    suits = [h for pat in (WRONGED, PLEA_OF, TO_ANSWER, APPEAL_OF) for h in pat.finditer(head)
             if len(head) - h.end(1) <= OWNER_REACH]
    if suits:
        man = max(suits, key=lambda h: h.end(1)).group(1)
        return _his_name(man) if len(man.split()) > 1 else ""
    impleaded = [h for h in IMPLEADED.finditer(head) if h.group(0).startswith("he") and len(head) - h.end(1) <= OWNER_REACH]
    pardoned = list(PARDONED.finditer(head))
    if impleaded and pardoned:          # "Pardon to Thomas de Hidyngham ... a writ whereby he impleaded Simon de Okham"
        man = pardoned[-1].group(1)
        return _his_name(man) if len(man.split()) > 1 else ""
    for pat in (CLOSE_OWNER, DEATH_OF):     # the owner of the close broken, else the man killed
        hits = list(pat.finditer(head))
        if hits:
            man, rest = hits[-1].group("man"), head[hits[-1].end("man"):]
            if len(man.split()) < 2 or len(rest) > OWNER_REACH or SECOND_OWNER.match(rest):
                return ""
            return man
    return ""


def _shingles(snippet: str) -> set:
    words = re.findall(r"[a-z]+", snippet.lower())
    return {" ".join(words[i:i + 4]) for i in range(max(0, len(words) - 3))}


def join_cases(rows: list[dict], span: int = 12) -> list[str]:
    """One case id per row: the slug of the case's earliest row. Rows join where they are
      one writ read twice  (the same roll, a year apart at most, 60% of their four-word runs shared);
      one woman            (forename and surname agree, no two different men named, each row within `span`
                            years of the last);
      one husband          ("the wife of John de Bathonia", joined to the rows naming John de Bathonia's wife
                            within five years, where those name at most one forename);
    one woman and a man  (her forename, and an accused who shares a surname, within five years; an accused keyed
                            by his name and not his place, so "Adam de Overend of Austewyk" is Overend);
      one person described (the hand's same words for someone it could not name, "the eldest daughter and
                            co-heiress of Edmund Comyn", each row within `span` years of the last).
    Never on a forename alone or an accused alone: two Joans are two cases until something else says one."""
    parent = list(range(len(rows)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        a, b = find(a), find(b)
        if a != b:
            parent[max(a, b)] = min(a, b)

    def yr(r):
        return int(r["year"]) if str(r.get("year") or "").isdigit() else None

    shingles = [_shingles(r["snippet"]) for r in rows]
    by_roll = collections.defaultdict(list)
    for i, r in enumerate(rows):
        by_roll[r["roll"]].append(i)
    for idx in by_roll.values():
        for a_pos, a in enumerate(idx):
            for b in idx[a_pos + 1:]:
                ya, yb = yr(rows[a]), yr(rows[b])
                if ya is not None and yb is not None and abs(ya - yb) > 1:
                    continue
                fa, fb = rows[a]["_woman"][0], rows[b]["_woman"][0]
                if fa and fb and fa != fb:
                    continue                  # two women named: two acts beside each other, not one read twice
                sa, sb = shingles[a], shingles[b]
                if sa and sb and len(sa & sb) / min(len(sa), len(sb)) >= 0.6:
                    union(a, b)
    keyed = collections.defaultdict(list)
    for i, r in enumerate(rows):
        fn, man, sur = r["_woman"]
        if fn and sur:
            keyed[(fn, sur)].append(i)
    for idx in keyed.values():
        men = {rows[i]["_woman"][1] for i in idx if rows[i]["_woman"][1]}
        parts = [idx] if len(men) <= 1 else (
            [[i for i in idx if rows[i]["_woman"][1] == m] for m in sorted(men)]
            + [[i for i in idx if not rows[i]["_woman"][1]]])
        for part in parts:
            part = sorted(part, key=lambda i: (yr(rows[i]) or 0))
            for a, b in zip(part, part[1:]):
                ya, yb = yr(rows[a]), yr(rows[b])
                if ya is None or yb is None or yb - ya <= span:
                    union(a, b)
    by_man = collections.defaultdict(list)
    for i, r in enumerate(rows):
        fn, man, sur = r["_woman"]
        if man and sur:
            by_man[(man, sur)].append(i)
    for idx in by_man.values():
        for i in idx:
            if rows[i]["_woman"][0]:
                continue                      # "the wife of John de Bathonia": her husband, not her name
            near = [j for j in idx if j != i and (yr(rows[i]) is None or yr(rows[j]) is None
                                                  or abs(yr(rows[i]) - yr(rows[j])) <= 5)]
            if len({rows[j]["_woman"][0] for j in near if rows[j]["_woman"][0]}) <= 1:
                for j in near:
                    union(i, j)
    described = collections.defaultdict(list)
    for i, r in enumerate(rows):
        victim = (r.get("victim") or "").strip()
        if victim.startswith("the "):         # only the hand writes "the heir of ...": the reader reads names
            described[victim.lower()].append(i)
    for idx in described.values():
        idx = sorted(idx, key=lambda i: (yr(rows[i]) or 0))
        for a, b in zip(idx, idx[1:]):
            ya, yb = yr(rows[a]), yr(rows[b])
            if ya is None or yb is None or yb - ya <= span:
                union(a, b)
    accused = [{_surname(_his_name(n)) for n in r["accused"].split("; ") if _surname(_his_name(n))} for r in rows]
    for i, r in enumerate(rows):
        fn, man, sur = r["_woman"]
        if not fn or not accused[i]:
            continue
        for j, s in enumerate(rows):
            if j != i and s["_woman"][0] == fn and accused[i] & accused[j]:
                ya, yb = yr(r), yr(s)
                if ya is None or yb is None or abs(ya - yb) <= 5:
                    union(i, j)
    first = {}
    for i in sorted(range(len(rows)), key=lambda i: (str(rows[i]["date"]) or "9999", rows[i]["slug"])):
        first.setdefault(find(i), rows[i]["slug"])
    return [first[find(i)] for i in range(len(rows))]


def hand_words_at(text: str, words: str):
    """Where a hand row's `words` stand in its text: the one match, whitespace and case aside; None where they stand
    nowhere or more than once, so a reading that names no one place is placed as it was before the ledger named any."""
    if not words or not words.strip():
        return None
    found = list(re.finditer(r"\s+".join(re.escape(w) for w in words.split()), text, re.I))
    return found[0] if len(found) == 1 else None


def _order_columns(conn) -> str:
    """`entries.volume_id` and `entries.entry_order` where the corpus has them (the list walk reads the rows before an
    entry), else NULLs."""
    return ("e.volume_id AS volume_id, e.entry_order AS entry_order" if _has_order(conn)
            else "NULL AS volume_id, NULL AS entry_order")


def _has_order(conn) -> bool:
    return {"volume_id", "entry_order"} <= {c[1] for c in conn.execute("PRAGMA table_info(entries)")}


# A "The like" whose base etl.likelinks took from an editors' note ("Writs.] By K.", the tail of "[Parl. Writs.]";
# "Vacated because otherwise below by the same fine."), a page head ("If. Parr I. 593 Membrane 7d", ". 485 Membrane
# 6d") or a fragment the parser cut from its act ("of the will of Eleanor", "to John Drax"): likelinks takes the row
# before the like that is no like, and such a row names no act, so the like read "other" (9 of the 12 likes still
# "other" on 1 December; on the corpus, 3,244 of the 43,166 likes with a base, 2,643 canonical, have such a base).
# Its act is the act of the row before it, the first that names an act or is none of these nor another like (a run
# of likes the note broke: "Vacated because otherwise below" stands inside one), within BASE_REACH rows.
# A base that is none of these and names no act the reader knows ("Confirmation of a demise") is left as it is: the
# act before it is not the act repeated.
NOT_A_BASE = re.compile(r"^\s*(?:[^A-Za-z\s]|[a-z]|(?:\[?Parl\.\s*)?Writs?\.?\]|Vacated\b|Cancelled\b)"
                        r"|^.{0,40}\bMembrane\s+\d", re.S)
BASE_REACH = 10


def base_text(conn, like_of) -> str | None:
    """The text of the entry a "The like" repeats: its etl.likelinks base, else, where that base is an editors' note,
    a page head or a fragment naming no act (NOT_A_BASE), the first row before it that names one or is none of these
    nor another "The like" (a run of likes the note broke shares one base)."""
    order = "entry_order" if _has_order(conn) else "NULL"
    got = conn.execute(f"SELECT entry_text, volume_id, {order} FROM entries WHERE id = ?", (like_of,)).fetchone()
    if got is None:
        return None
    text, volume, at = got[0] or "", got[1], got[2]
    if at is None or named_at_opening(text) or not NOT_A_BASE.match(text):
        return text
    for (earlier,) in conn.execute("SELECT entry_text FROM entries WHERE volume_id = ? AND entry_order < ? "
                                   "ORDER BY entry_order DESC LIMIT ?", (volume, at, BASE_REACH)):
        earlier = earlier or ""
        if named_at_opening(earlier) or not (NOT_A_BASE.match(earlier) or THE_LIKE.match(earlier)):
            return earlier
    return text


# A man of a pardon list ("Adam Astyn, for the rape of Agnes Fraunceys of Bolton, co. Lancaster.") is a row of his
# own: the parser cuts a list at each name, so his act stands in the list's head some rows before, "Pardon to the
# following, by reason of their service in Scotland :", "The like to the under-mentioned, viz.", "Pardon in like
# terms to the following :—" (31 of the 80 rows still "other" on 1 December). Walking back over the rows that name
# no act, the list is read as one act where a head stands at or before the first row that names one: the act the
# head's own clause names, else, where the head is a "The like", the act of that first row. A head whose clause names
# no act and is no like ("By p.s. to the following, in consideration of their service"), and no head before an act
# (a commission three rows up; a pardon ending ": —" with no "following"), read none: a walk by the members' shape
# stopped at members it did not know and once reached a commission.
LIST_HEAD = re.compile(r"\b(?:to|for)\s+the\s+(?:following|under-?\s*mentioned|undermentioned)\b", re.I)
LIST_REACH = 150         # rows walked back: the 31 measured reach their head within 114
MEMBER_OPENING = re.compile(r"^\W*[A-Z][a-z]")
# An entry that opens with an act's own noun is an act, not a man of a list, though ACTS may not read it ("Appointment,
# during pleasure, of Bernard Cok", whose "appointment of" is split; "Confirmation of a demise"): the away list's
# Appointment walked six rows back to another commission's "The like to the following" (1 December).
ACT_NOUN_OPENING = re.compile(r"^\W*(?:Appointment|Association|Commission|Grant|Licen[cs]e|Pardon|Order|Mandate|Writ|"
                              r"Protection|Safe-conduct|Memorandum|Confirmation|Inspeximus|Presentation|Signification|"
                              r"Notification|Exemplification|Exemption|Ratification|Revocation|Release|Remission|"
                              r"Restitution|Relaxation|Indemnity|Commitment|Request|Respite|Dispensation|Absolution|"
                              r"Acknowledgment|Recognisance|Mandatum|Mandamus|Precipimus|Rex)\b")
THE_LIKE = re.compile(r"^\W*(?:the|a)\s+like\b", re.I)


def opens_as_a_member(text: str | None) -> bool:
    """An entry that opens as a man of a list: a capitalised name, not an act's own noun (ACT_NOUN_OPENING), a "The
    like", a recital or an opening that names no act (CUT_OPENING)."""
    head = (text or "").lstrip()
    return bool(MEMBER_OPENING.match(head)) and not ACT_NOUN_OPENING.match(head) and not THE_LIKE.match(head) \
        and not RECITAL_OPENING.match(head) and not CUT_OPENING.match(head[:OPENING_CHARS])


def list_act(conn, volume, at) -> str:
    """The act of the list an entry stands in, read from its head walking back from `at` in `volume`; "" where no
    head stands at or before the first row that names an act, or the head names none and is no like."""
    seen = False
    for (text,) in conn.execute("SELECT entry_text FROM entries WHERE volume_id = ? AND entry_order < ? "
                                "ORDER BY entry_order DESC LIMIT ?", (volume, at, LIST_REACH)):
        text = text or ""
        heads = list(LIST_HEAD.finditer(text))
        if heads:
            before = text[:heads[-1].start()]
            starts = [m.end() for m in re.finditer(r"(?:^|\.\s+)(?=[A-Z])", before)]
            clause = " " + before[starts[-1] if starts else 0:]        # " ": no ACTS anchor reads a clause's start
            act = next((name for name, pat in ACTS if re.search(pat, clause, re.I)), "")
            if act:
                return act
            if not re.search(r"\blike\b", clause, re.I):
                return ""
            seen = True
        act = named_at_opening(text)
        if act:
            return act if seen else ""
    return ""


def _like_column(conn) -> str:
    """`entries.like_of_entry_id` where the corpus has it (etl.likelinks writes it), else NULL."""
    cols = {c[1] for c in conn.execute("PRAGMA table_info(entries)")}
    return "e.like_of_entry_id" if "like_of_entry_id" in cols else "NULL"


def hand_place(text: str, hand_row: dict):
    """(start, end, match) of the words a row the hand read is placed at: the ledger's `words` where they stand
    once, else the taking words, else the away word, else the sexual word; (0, 0, None) where none stands."""
    m = (hand_words_at(text, hand_row.get("words") or "") or TAKEN_AWAY.search(text) or away_hit(text)[0]
         or SEXUAL.search(text))
    return (m.start(), m.end(), m) if m else (0, 0, None)


def _act_of_row(conn, r, text: str, first: int) -> str:
    """`act_of` for a row of the corpus: the entry it repeats where it is a "The like" (`r["like_of"]`); and an
    inquisition's record (INQUISITION_ROLLS) is an inquisition, whatever writ, grant or licence stands before its
    mention."""
    if r["roll"] in INQUISITION_ROLLS:
        return "inquisition"
    keys = r.keys()
    like_of = r["like_of"] if "like_of" in keys else None
    base = base_text(conn, like_of) if conn is not None and like_of else None
    act = act_of(text, first, base=base)
    if act == "other" and conn is not None and "entry_order" in keys and r["entry_order"] is not None \
            and opens_as_a_member(text):
        act = list_act(conn, r["volume_id"], r["entry_order"]) or "other"
    return act


def _read_by_hand_only(r, decade: int | None, text: str, hand_row: dict, conn=None) -> dict:
    """A row the hand read as a case where no raptus word stands (`found_by` "hand"): a taking told in the away
    words, placed at the words it was read by, its sense and its woman the hand's: the ledger's `words` where they
    stand once, else the taking words where they stand (an entry the reader refuses whole, as an index page, still
    holds them), else the away word, else the sexual word ("Walter lay with her all night")."""
    first, end, m = hand_place(text, hand_row)
    window = text[max(0, first - 300):end + 400]
    sense, victim = hand_row["sense"], hand_row["victim"]
    will = WILL.search(window)
    return {
        "_woman": woman_of(victim, text, first),
        "slug": r["slug"], "canonical": int(bool(r["canon"])), "roll": r["roll"], "king": r["king"] or "",
        "year": r["year"] or "", "date": r["entry_date"] or "", "decade": decade or "",
        "volume": r["volume_code"] or "", "page": r["page_number"] or "", "language": r["language"] or "",
        "act": _act_of_row(conn, r, text, first), "sense": sense,
        "estate": status_of(victim) if sense in ("woman", "nun") else "",
        "families": "", "words": " ".join(m.group(0).split()).lower() if m else "", "approx": 0, "variants": "",
        "away": int(bool(AWAY.search(window))), "goods": int(bool(WITH_GOODS.search(window))),
        "sexual": int(bool(SEXUAL.search(window))), "will": will.group(0).lower() if will else "",
        "victim": victim, "accused": "; ".join(accused_of(text, first)), "found_by": "hand",
        "snippet": " ".join(text[max(0, first - 200):end + 300].split())[:700],
    }


def survey(conn, out: str | None = OUT, hand: str | None = HAND) -> dict:
    """Every entry read once. Returns the counts the document quotes; writes the CSV where `out` is given.
    A row read by hand takes the hand's sense (and her name, where the reader could not read it); a row the hand
    read as no case leaves the CSV and is counted under "no case, read by hand"."""
    canon = canonical_sql(conn, "e")
    by_hand = read_by_hand(hand) if hand else {}
    rows, tally = [], collections.Counter()
    den = collections.Counter()
    q = f"""SELECT e.slug, ({canon}) AS canon, rt.code AS roll, m.short_code AS king, e.year, e.entry_date,
                   v.volume_code, e.page_number, v.language, e.entry_text, {_like_column(conn)} AS like_of,
                   {_order_columns(conn)}
            FROM entries e JOIN roll_types rt ON rt.id = e.roll_type_id
            LEFT JOIN monarchs m ON m.id = e.monarch_id LEFT JOIN volumes v ON v.id = e.volume_id"""
    for r in conn.execute(q):
        decade = r["year"] // 10 * 10 if r["year"] else None
        den[(r["roll"], decade, bool(r["canon"]))] += 1
        text = r["entry_text"] or ""
        got = read(text)
        hand_row = by_hand.get(r["slug"])
        if got is not None:
            tally["mentioned"] += 1
        if got is None or not got["case"]:
            for s in (got["senses"] if got else ()):
                tally["no case: " + s] += 1
            if hand_row and hand_row["sense"] in CASES:
                tally["a case read by hand where no raptus word stands"] += 1
                if (hand_row.get("words") or "").strip():
                    tally["placed by hand at its words" if hand_words_at(text, hand_row["words"])
                          else "placed by hand as before: its words do not stand once"] += 1
                rows.append(_read_by_hand_only(r, decade, text, hand_row, conn))
            continue
        sense, victim = got["sense"], got["victim"]
        if hand_row:
            if hand_row["sense"] in NO_CASE_BY_HAND:
                tally["no case, read by hand: " + hand_row["sense"]] += 1
                continue
            sense, victim = hand_row["sense"], hand_row["victim"] or victim
            tally["read by hand"] += 1
        accused = accused_of(text, got["first"])
        rows.append({
            "_woman": woman_of(victim, text, got["first"]),
            "slug": r["slug"], "canonical": int(bool(r["canon"])), "roll": r["roll"], "king": r["king"] or "",
            "year": r["year"] or "", "date": r["entry_date"] or "", "decade": decade or "",
            "volume": r["volume_code"] or "", "page": r["page_number"] or "", "language": r["language"] or "",
            "act": _act_of_row(conn, r, text, got["first"]), "sense": sense,
            "estate": got["status"] if not hand_row else (status_of(victim) if sense in ("woman", "nun") else ""),
            "families": ";".join(got["families"]), "words": ";".join(got["words"]), "approx": int(got["approx"]),
            "variants": ";".join(got["variants"]), "away": int(got["away"]), "goods": int(got["goods"]),
            "sexual": int(got["sexual"]), "will": got["will"], "victim": victim, "accused": "; ".join(accused),
            "found_by": "reader", "snippet": got["snippet"][:700],
        })
    for row, case in zip(rows, join_cases(rows)):
        row["case"] = case
    if out:
        with open(out, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
            w.writeheader()
            w.writerows(sorted(rows, key=lambda d: (str(d["date"]) or "9999", d["slug"])))
    return {"rows": rows, "tally": tally, "den": den}


# The words a taking can be told in without any raptus word: "eloigned her", "enticed away", "detains her",
# and the complaint's "still withhold his wife from him". Asked of the full-text index, so every entry is reached.
AWAY_QUERY = ('eloign* OR eloyn* OR esloign* OR entic* OR "detain her" OR NEAR(detain* wife, 3) '
              'OR NEAR(withh* wife, 3)')
AWAY_WORD = re.compile(r"\b(?:e?s?loign\w*|eloyn\w*|entic\w*|detain\w*|withh[oe]ld\w*)\b", re.I)
AWAY_FIELDS = ("slug", "canonical", "roll", "year", "act", "word", "object", "read", "why", "snippet")


def object_of(text: str, start: int) -> str:
    """Who or what the away word takes: a woman, an heir, goods, or another thing, from the words after it."""
    after = text[start:start + 140]
    if SHIP.search(text[max(0, start - 400):start] + " " + after[:80]) and not re.search(r"\b(?:wife|daughter)\b", after[:60]):
        return "goods"                       # "boarded the ship ... and still detain her"
    word = re.match(r"\W*\w+", after)
    rest = after[word.end():] if word else after
    head = rest[:70]
    if re.match(r"^\W*(?:away\s+)?(?:the\s+said\s+)?(?:her|his\s+wife|his\s+daughter|[A-Z][a-z]+,?\s+(?:his|late\s+the|the)\s+"
                r"(?:wife|daughter|widow))\b", head) or (
            re.match(r"^\W*(?:away\s+)?(?:the\s+said\s+)?([A-Z][a-z]+)", head)
            and is_female_forename(re.match(r"^\W*(?:away\s+)?(?:the\s+said\s+)?([A-Z][a-z]+)", head).group(1))):
        return "woman"
    if WARD.search(head[:50]):
        return "ward"
    if GOODS.match(re.sub(r"^\W*(?:away\s+)?", "", head)) or re.search(r"\b(?:cattle|beasts|goods|chattels|distress|"
                                                                     r"animals|horses?|oxen|sheep)\b", head[:60], re.I):
        return "goods"
    return "other"


def away_hit(text: str):
    """(the away word an entry is read by, what it takes): the first that takes a woman, else a ward, else another
    thing, else goods; (None, "") where no away word stands. The away list and the hand's cases both place a row
    here, so a case read by hand is snipped where it was read."""
    hits = list(AWAY_WORD.finditer(text))
    if not hits:
        return None, ""
    objects = [object_of(text, m.start()) for m in hits]
    best = next((o for o in ("woman", "ward", "other", "goods") if o in objects), "other")
    return hits[objects.index(best)], best


def away_without_raptus(conn, by_hand: dict | None = None) -> list[dict]:
    """Every entry the away words reach that holds no raptus case: the takings a word search for raptus misses.
    `read` is the hand's reading where a row was read whole; empty where it was not."""
    canon = canonical_sql(conn, "e")
    by_hand = by_hand or {}
    q = f"""SELECT e.slug, ({canon}) AS canon, rt.code AS roll, e.year, e.entry_text, {_like_column(conn)} AS like_of,
                   {_order_columns(conn)}
            FROM entries_fts f JOIN entries e ON e.id = f.rowid JOIN roll_types rt ON rt.id = e.roll_type_id
            WHERE entries_fts MATCH ?"""
    out = []
    for r in conn.execute(q, (AWAY_QUERY,)):
        text = r["entry_text"] or ""
        got = read(text)
        if got and got["case"]:
            continue                         # a raptus word stands: the survey has it
        m, best = away_hit(text)
        if m is None:
            continue                         # the index's stem reached a word the pattern does not ("enticing" a sale)
        hand = by_hand.get(r["slug"], {})
        out.append({"slug": r["slug"], "canonical": int(bool(r["canon"])), "roll": r["roll"], "year": r["year"] or "",
                    "act": _act_of_row(conn, r, text, m.start()),
                    "word": m.group(0).lower(), "object": best,
                    "read": hand.get("sense", ""), "why": hand.get("why", ""),
                    "snippet": " ".join(text[max(0, m.start() - 250):m.end() + 250].split())[:600]})
    return sorted(out, key=lambda d: (str(d["year"]) or "9999", d["slug"]))


CASE_ORDER = ("woman", "nun", "ward", "man", "unnamed", "person")


def summarise(rows: list[dict]) -> dict:
    """The counts by case the document quotes. A case counts where one of its rows is canonical; its sense is the
    first of CASE_ORDER any row gives, its year the earliest year of its canonical rows."""
    cases = collections.defaultdict(list)
    for r in rows:
        cases[r["case"]].append(r)
    out = {"cases": {}, "decade": collections.Counter(), "decade_women": collections.Counter(), "sense": collections.Counter(),
           "found_by": collections.Counter()}
    for case, rs in cases.items():
        canon = [r for r in rs if int(r["canonical"])]
        if not canon:
            continue
        senses = {r["sense"] for r in rs}
        sense = next(s for s in CASE_ORDER if s in senses)
        years = sorted(int(r["year"]) for r in canon if str(r["year"]).isdigit())
        acts = collections.Counter(r["act"] for r in canon)
        com = sorted(int(r["year"]) for r in canon if r["act"] == "commission" and str(r["year"]).isdigit())
        par = sorted(int(r["year"]) for r in canon if r["act"] == "pardon" and str(r["year"]).isdigit())
        out["cases"][case] = {"sense": sense, "rows": len(canon), "year": years[0] if years else None,
                              "acts": acts, "lag": (par[0] - com[0]) if com and par else None,
                              "victim": collections.Counter(r["victim"] for r in rs if r["victim"]).most_common(1)}
        out["sense"][sense] += 1
        out["found_by"]["hand" if all(r.get("found_by") == "hand" for r in rs) else "reader"] += 1
        decade = years[0] // 10 * 10 if years else None
        out["decade"][decade] += 1
        if sense in ("woman", "nun"):
            out["decade_women"][decade] += 1
    got = out["cases"].values()
    out["commissions"] = sum(1 for c in got if c["acts"]["commission"])
    out["commission_and_pardon"] = sum(1 for c in got if c["acts"]["commission"] and c["acts"]["pardon"])
    out["pardons"] = sum(1 for c in got if c["acts"]["pardon"])
    out["lags"] = sorted(c["lag"] for c in got if c["lag"] is not None)
    out["rows"] = sum(c["rows"] for c in got)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True, help="the corpus to read (opened read-only)")
    ap.add_argument("--out", default=OUT, help="the CSV to write (default data/aalt/raptus_cases.csv)")
    ap.add_argument("--away-out", default=AWAY_OUT, help="the takings told without a raptus word "
                                                          "(default data/aalt/raptus_away_words.csv)")
    args = ap.parse_args(argv)
    conn = connect(args.db, readonly=True)
    away = away_without_raptus(conn, read_by_hand())
    with open(args.away_out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=AWAY_FIELDS)
        w.writeheader()
        w.writerows(away)
    canon_away = [r for r in away if r["canonical"]]
    print(f"away words with no raptus word: {len(away)} entries ({len(canon_away)} canonical); by object "
          f"{dict(collections.Counter(r['object'] for r in canon_away).most_common())}; read by hand "
          f"{dict(collections.Counter(r['read'] for r in canon_away if r['read']).most_common())}")
    got = survey(conn, args.out)
    rows = got["rows"]
    canon = [r for r in rows if r["canonical"]]
    print(f"entries read: {sum(got['den'].values()):,}; naming a raptus word: {got['tally']['mentioned']:,}")
    print(f"holding a case: {len(rows):,} ({len(canon):,} canonical); written to {args.out}")
    for k, v in sorted(got["tally"].items()):
        if k.startswith("no case"):
            print(f"  mentions that are no case, {k[9:]}: {v:,}")
    print(f"  rows the hand found, placed at their words: {got['tally']['placed by hand at its words']:,}; placed as "
          f"before, their words not standing once: "
          f"{got['tally']['placed by hand as before: its words do not stand once']:,}")
    for key in ("sense", "roll", "act", "estate", "found_by"):
        print(key, dict(collections.Counter(r[key] for r in canon).most_common()))
    s = summarise(rows)
    print(f"cases: {len(s['cases']):,} holding the {s['rows']:,} canonical rows; by sense {dict(s['sense'].most_common())}; "
          f"found by {dict(s['found_by'].most_common())}")
    print("cases by decade (women):", ", ".join(f"{d or 'no year'} {n} ({s['decade_women'][d]})"
                                              for d, n in sorted(s["decade"].items(), key=lambda kv: kv[0] or 9999)))
    lags = s["lags"]
    print(f"cases with a commission: {s['commissions']}; with a pardon: {s['pardons']}; with both: "
          f"{s['commission_and_pardon']}; years from commission to pardon: "
          f"{dict(collections.Counter(lags).most_common())}")
    for case, c in sorted(s["cases"].items(), key=lambda kv: -kv[1]["rows"])[:5]:
        print(f"  {c['rows']} canonical rows: {case} {c['victim']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
