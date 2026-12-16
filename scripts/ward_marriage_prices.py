#!/usr/bin/env python3
"""The price of a person: what the crown was paid for a ward's marriage and lands.

WHY THIS EXISTS

The owner's pick on 9 November 2026 ("person price"). 1,252 entries grant or
sell a ward's marriage, and 50 of them read by hand (seed 20261109) held a
price for the marriage alone in 13, one price for the wardship and the
marriage together in 6, a yearly render for the wardship in 5, no figure in
15, and no sale at all in 11. A price series needs a reader that tells those
apart. This is that reader: rules, not a model, and every row says which rule
spoke and keeps the words it read.

SEGMENTS, ASKED THE SAME NIGHT

"wardship, marriage, marriage + wardship, who is it being granted to?
mom/widow, king, other person", "make sure repeated entries aren't double
counted", "social status, rank", "how do we think about inflation", "are we
getting ALL the samples". So each row says:

  what      what the price buys: marriage, wardship (the lands), both, or a
            widow's licence to remarry (not a ward, kept apart)
  terms     lump (one sum, by instalments or not), yearly (a farm), debt
            (granted at a value in payment of what the king owed), gift (no
            price, words of grace), no_figure
  grantee   mother (the father's widow), ward (bought their own marriage),
            kin, widow (another widow), royal (queen, the king's children and
            kin), crown_servant (king's clerk, esquire, yeoman ...), king (the
            king buys), other, unknown
  rank      of the grantee and of the ward's family: royal, magnate, knight,
            esquire, clergy, merchant, yeoman, none_stated
  sale      one id per ward and deal. The same sale enrolled on the Fine,
            Patent and Close Rolls is one sale: `counted` is 1 on one row
  real      marks at 1300 prices, and years of a worker's earnings, from
            Gregory Clark's series on MeasuringWorth (--fetch-series)

THE WIDER SEARCH. The first search demanded "marriage of" and one of marks,
paying or "for which". It missed a price in pounds alone, "his marriage", a
licence to marry whom he will, every wardship sold without the marriage, and
the Latin rolls. QUERIES asks five questions and the rules decide.

    python3 scripts/ward_marriage_prices.py --fetch-series
    python3 scripts/ward_marriage_prices.py --db data/rolls_current.db
    python3 scripts/ward_marriage_prices.py --db data/rolls_current.db --check

Writes data/aalt/ward_marriage_prices.csv. `--check` scores the reader against
the entries read by hand. Read-only on the corpus.
"""
from __future__ import annotations

import argparse
import collections
import csv
import html
import json
import os
import random
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from etl.aalt.parse_latin import roman  # noqa: E402
from etl.db import connect  # noqa: E402
from etl.forenames import forename_key, is_female_forename, is_forename  # noqa: E402
from etl.phonetic import edit1, skeleton  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "aalt", "ward_marriage_prices.csv")
# Sums as the scans print them, read on crops of the pages. Of the 15 dearest sales on 18 November 2026, three sums were
# misread: the bold 3 read as 8 ("8300 marks" is printed "300 marks", "the 8,000" "the 3,000") and the pound's italic
# l read as a digit ("2138/." is "213l."). A row whose printed sum is its reading records that the scan was looked at.
SEEN = os.path.join(ROOT, "data", "aalt", "price_sums_seen.csv")
_SEEN: dict | None = None
# How many entries each search found, for the page.
SUMMARY = os.path.join(ROOT, "data", "aalt", "ward_marriage_prices_searches.json")
QUERY = '"marriage of" AND (ward OR heir OR heiress) AND (marks OR paying OR "for which")'
QUERIES = (
    QUERY,
    'marriage AND (ward OR heir OR heiress OR minor OR age)',
    '(wardship OR custody OR keeping) AND (heir OR heiress) AND age',
    '(licence OR pardon) AND marry',
    'maritagium OR maritagio OR maritagii OR maritag',
)
# Inquests, papal letters and writs of payment never sell a ward.
SALE_ROLLS = {"fine", "patent", "close", "charter"}

# Gregory Clark's yearly price index and average earnings. The terms allow
# use with credit but not republishing a run of years, so it is fetched to a
# cache git ignores, and only the values derived for each sale are written.
SERIES = os.path.join(ROOT, "data", "measuringworth_cache", "ukearncpi.csv")
SERIES_URL = ("https://www.measuringworth.com/datasets/ukearncpi/result2.php"
              "?use%5B%5D=CPI&use%5B%5D=WAGE&year_source=1209&year_result=1520")
SERIES_CREDIT = ('Gregory Clark, "What Were the British Earnings and Prices Then? '
                 '(New Series)", MeasuringWorth, https://www.measuringworth.com/ukearncpi/')
BASE_YEAR = 1300

# A sum as the calendars print it; "/." is the OCR's reading of "l.". A fraction ("5½ marks", "½d.") is read only
# where a sum is written as printed (SEEN): no entry's text holds ½, ¼ or ¾, the OCR having read each as a figure.
# The pound is the calendars' italic l, so "l." and "li." are read in that case only: a capital "L." apart from its
# figure is an index letter, a running head or the printer's imprint at a page's foot ("Wt. 28086, L. 10.", read as
# 28,086l.); "100L" is mended to "100l." before (OCR_L).
_UNIT = r"(marks?|(?-i:l\.|li\.)|/\.|pounds?|s\.|d\.)"
# A penny's parts as printed: halves and quarters, and in a share of a rent thirds and eighths ("31s. 9⅓d.", a third
# of 95s. 4d.; "27s. 2⅞d.").
FRACTION = {"½": 0.5, "¼": 0.25, "¾": 0.75, "⅓": 1 / 3, "⅔": 2 / 3, "⅛": 0.125, "⅜": 0.375, "⅝": 0.625, "⅞": 0.875}
FRACTION_CHARS = "".join(FRACTION)
_NUMBER = rf"(?:\d[\d,]*[{FRACTION_CHARS}]?|[{FRACTION_CHARS}])"
# No sum begins inside a figure, nor at a privy seal's file number: "By p.s. [2048 s. d. Chepstow, 26 Aug.]" was
# read as 2,048s., "By p.s. [27303 s.d." as 27,303s.
_START = r"(?<!\d)(?<!p\.s\. [\[(])(?<!ps\. [\[(])(?<!p\.s\.[\[(])"
MONEY = re.compile(rf"{_START}({_NUMBER})\s*{_UNIT}", re.I)
PENCE = {"mark": 160, "marks": 160, "l.": 240, "/.": 240, "li.": 240,
         "pound": 240, "pounds": 240, "s.": 12, "d.": 1}
_SUM = rf"{_START}{_NUMBER}\s*{_UNIT}(?:\s+{_NUMBER}\s*(?:s\.|d\.))*"
SUM = re.compile(_SUM, re.I)
# "paying for the marriage 40l.": the price is said to be the marriage's.
FOR_THE_MARRIAGE = re.compile(
    rf"(?:paying|pay|for)\s+(?:therefor\s+)?for\s+(?:the|such|his|her|the said)\s+marriage,?\s+(?P<sum>{_SUM})"
    rf"|(?:paying|for)\s+(?:the|such|his|her|the said)\s+marriage,?\s+(?P<sum2>{_SUM})", re.I)
# The OCR reads "40l." as "401."; only here, where the words make the figure a
# sum for the marriage, is a closing "1." read as pounds.
FOR_THE_MARRIAGE_L1 = re.compile(
    r"(?:paying|for)\s+(?:the|such|his|her|the said)\s+marriage,?\s+(?P<num>\d{1,4})1\.(?=\s)", re.I)
# "Grant, for 200 marks, ... of the marriage of": a sum before the grant of
# a marriage, with no custody granted between them.
SUM_THEN_MARRIAGE = re.compile(
    rf"for\s+(?:a\s+fine\s+of\s+)?(?P<sum>{_SUM})(?P<gap>[^;]{{0,160}}?)(?:of|to have)\s+the\s+marriage\s+of", re.I)
# "10 marks in all for the marriage", "350 marks which he was bound to pay
# for the marriage": a sum the next words give to the marriage.
SUM_FOR_MARRIAGE = re.compile(
    rf"(?P<sum>{_SUM})(?P<gap>[^;]{{0,40}}?)\bfor\s+(?:the|his|her|the said|such)\s+marriage", re.I)
# "of the marriage of the sons and heirs of John, for a fine of 200 marks".
MARRIAGE_THEN_FINE = re.compile(
    rf"marriage\s+of(?P<gap>[^;]{{0,160}}?)for\s+a\s+fine\s+of\s+(?P<sum>{_SUM})", re.I)
# "he paying for the same 20 marks".
FOR_THE_SAME = re.compile(rf"paying\s+for\s+the\s+same\s+(?P<sum>{_SUM})", re.I)
# "to have the marriage of Joan ... For 100 marks to be paid in hand" (1426).
MARRIAGE_THEN_FOR = re.compile(
    rf"marriage\s+of(?P<gap>[^;]{{0,220}}?)(?:;\s*)?\bfor\s+(?P<sum>{_SUM})\s*(?:to\s+be\s+paid|paid|payable|in\s+hand)", re.I)
# "the marriage of Thomas ... to the value of 1600 marks" (1318): a marriage
# granted at a valuation, often in payment of a debt; kept apart from sales.
MARRIAGE_VALUED = re.compile(
    rf"marriage\s+of(?P<gap>[^;]{{0,220}}?)to\s+the\s+value\s+of\s+(?P<sum>{_SUM})", re.I)
# "50 marks at Michaelmas next and 50 more at Easter": the price is both.
MORE = re.compile(r"^\D{0,60}?\band\s+(\d[\d,]*)\s+more\b", re.I)
# The sum is the first of two parts only where it runs straight into the second: a total given first and its parts
# after "to wit" or "viz." ("100 marks for the marriage, to wit, 50 marks in hand and 50 marks ...") is the price.
SECOND_PART = re.compile(r"^\s*paid\s+in\s+hand\s+and\s+(\d[\d,]*)\s*(marks?|(?-i:l\.|li\.))\s+to\s+be\s+paid\b", re.I)
# A sum these words lead into is a value, a fee or a debt, never a price.
NOT_A_PRICE_V1 = re.compile(
    r"(value of|worth|extent|fee of|yearly|a year|owes|bound in|satisfied in|repaid|has paid|in aid of|rent of)\s*$", re.I)
NOT_A_PRICE = re.compile(
    r"(value of|worth|extent|extended at|extended|fee of|yearly|a year|owes|bound in|satisfied in|repaid|has paid"
    r"|in aid of|rent of|penalty of|pain of|recogni[sz]ance of|wages of|deduction of|due to (?:him|her|them) of"
    r"|granted to (?:him|her|them) of|receiving|taking|not exceeding|dower of|membrane|exceeding|amounting to"
    r"|satisfied in the sum of|satisfied in|satisfied of|satisfied for|satisfy (?:him|her|them) in|satisfy (?:him|her|them) of"
    r"|remaining due|indebted to the king in|indebted in|arrears of|service of|by the service of|bound himself to [^;]{0,40} in"
    r"|for those|could be sold for|may be sold for|as much as|in place of"
    # Read 2026-11-11: "charged ... with a pension of 10 marks to be paid to the abbess" (1388),
    # "instead of the 240l. payable under the said letters patent" (1357), "Whereas the king
    # lately sold to Roland Daneys for 20l." (an earlier sale recited, 1352).
    r"|pension of|annuity of|instead of(?: the)?|lately sold to [^;]{0,30}? for"
    # "he shall be bound to the queen and her heirs in 550l." (a bond, 1280).
    r"|bound to [^;]{0,40}? in"
    r"|pay\s+to\s+the\s+said\s+(?!king)\w+(?:\s\w{1,4})?)\s*$", re.I)
# A sum these words follow is a wage, a foreign coin or a debt still owed.
NOT_A_PRICE_AFTER = re.compile(
    r"^\s*(?:daily|a\s+day|by\s+the\s+day|weekly|a\s+week|of\s+tours|tournois|of\s+paris|parisis|of\s+bordeaux"
    r"|bordelais|of\s+brabant|florins|of\s+florence|of\s+silver\s+of|of\s+the\s+money\s+of|due\s+from|due\s+to"
    r"|which\s+(?:he|she|they)\s+owes?|owed|in\s+which\s+the\s+king|of\s+gold|for\s+all\s+services?"
    r"|payable\s+(?:under|by)\s+(?:the\s+)?(?:said\s+|former\s+|later\s+)?letters"
    # "59l. of the fine for the wardship" (1312): a payment toward a fine, not the fine.
    r"|of\s+the\s+(?:said\s+)?fine\b)", re.I)
# An escheator's order on an inquest, or not to meddle: no sale, unless one is named.
ORDER_NOT_A_SALE = re.compile(
    r"^\W*(?:To\s+[^.]{0,120}\.\s*)?Order\s+[^.;]{0,200}?(?:pursuant\s+to\s+an?\s+inquisition|not\s+to\s+intermeddle"
    r"|to\s+take\s+into\s+the\s+king|to\s+cause\s+dower|to\s+assign\s+dower)", re.I)
# The word before a price: "for 700 marks", "by 100 marks", "paying 20l.".
PRICE_CUE = re.compile(r"\b(?:for(?!\s+(?:life|ever|his\s+life|her\s+life|their\s+lives|the\s+term|a\s+term|term))|by|paying"
                       r"|pay|paid|fine|fines|render|rendering|renders|price|of\s+which|amounting)\b[^;]{0,25}$", re.I)
# Money the king gives, not money paid to him: "2,000l. granted to him for the marriage" (1307).
GIVEN_TO = re.compile(r"\b(?:granted|given|assigned|lent|delivered)\s+to\s+(?:him|her|them)\b", re.I)
# Below a quarter of a mark (3s. 4d.) the figure is a fee, a rent or a misreading.
FLOOR_PENCE = 40
# Custody granted, not "a minor in the king's custody", which describes the ward.
CUSTODY = re.compile(r"(?<!king.s )\b(wardship|custod(?:y|ies)|keeping)\b", re.I)
CUSTODY_WIDE = re.compile(r"(?<!king.s )\b(wardship|custod(?:y|ies)|keeping|guardian(?:ship)?)\b", re.I)
YEARLY_V1 = re.compile(r"\b(yearly|a year|by the year|per annum|by equal portions)\b", re.I)
YEARLY = re.compile(r"\b(yearly|a year|by the year|per annum|by equal portions|from year to year)\b", re.I)
# A price paid over years is no yearly farm: "2000l. within the next 3 years, to wit, 1000 marks yearly" (1432).
OVER_YEARS = re.compile(r"\W{0,3}within\s+(?:the\s+)?(?:next\s+)?(?:\w+\s+)?years\b", re.I)
SALE_V1 = re.compile(r"\b(grant|granted|sold|sale|fine|paying|rendering|for which|committed|commitment|appointment"
                     r"|demise|bought)\b", re.I)
SALE = re.compile(r"\b(grants?|granted|sold|sale|fine|paying|rendering|for which|committed|commitment|appointment"
                  r"|demise|bought|licence)\b", re.I)
# A dowry prices a marriage too, but not a ward's: "bound to the said Eric in
# 14,000 marks sterling for the marriage of his daughter Margaret betrothed to
# him" (1292).
NOT_A_SALE = re.compile(r"free marriage|maritagi|frank marriage|saving to the king the marriage"
                        r"|in aid of the marriage|betroth", re.I)
FEMALE = set("""joan johanna agnes alice margaret margery matilda maud isabel isabella elizabeth katherine
cecily emma christiana petronilla lucy eleanor alianora mary beatrice sibyl avice amice felicia mabel
rose denise dionisia idonea lettice elena ellen helen eva edith constance philippa anne clemence hawise
muriel nichola juliana mariota marion annora alina agatha avelina ida isolda millicent rohesia sabina
eleanora""".split())
MALE = set("""john william thomas robert richard henry edmund roger walter hugh ralph nicholas peter
geoffrey simon gilbert adam edward philip stephen laurence james alan david andrew reynold alexander
bartholomew fulk baldwin brian guy humphrey maurice miles osbert payn ranulph warin""".split())

# --- the wider reader (9 November 2026) -------------------------------------
K = r"king(?:'|’)?\s?s"                       # king's, king s, kings
NAME = (r"(?:Master\s+|Sir\s+|Dame\s+)?[A-Z][a-z]{1,15}"
        r"(?:\s+(?:de\s+la|de|do|dc|le|la|del|atte|at|of|fitz|ap|son\s+of)\s+[A-Z][A-Za-z'’\-]{1,20}"
        r"|\s+[A-Z][A-Za-z'’\-]{2,20}){0,3}")
TITLE = r"(?:late\s+)?(?:earl|count|duke|countess|duchess|marquis|lord)\s+(?:of\s+)?(?:le\s+|de\s+)?[A-Z][A-Za-z]+"
WORD_MARRIAGE = re.compile(r"\bmarriages?\b", re.I)
# A marriage the king is not selling: a gift of land, a dowry, a match made,
# a husband's right, the king's own children, a lord's list of rights.
NOT_A_WARDS_MARRIAGE = re.compile(
    # "saving to the king knights fees and advowsons of churches, wards, reliefs and marriages" (an abbey's keeping, 1316).
    # The OCR splits a word ("with w ards, marriages etc.", a charter's rights, 1378).
    r"\bw\s?ards?,?\s+(?:and\s+)?(?:reliefs?,?\s+(?:and\s+)?)?(?:escheats?,?\s+(?:and\s+)?)?marriages\b|\breliefs?\s+and\s+marriages\b"
    r"|free\s+marriage|frank\s*-?\s*marriage|in\s+aid\s+of\s+the\s+marriage|aid\s+(?:for|to)\s+(?:the\s+)?marr"
    r"|marriage\s+(?:shall\s+|may\s+|to\s+|is\s+to\s+|was\s+)?(?:be\s+)?(?:take\s+place|had|contracted|solemni[sz]ed"
    r"|made)\s+between|marriage\s+between|betroth|marriage\s+portion"
    r"|by\s+reason\s+of\s+(?:his|her|their|the\s+said)\s+marriage|(?:before|after|since)\s+(?:the|their|his|her)\s+marriage"
    rf"|marriage\s+of\s+(?:the\s+)?{K}\s+(?:son|daughter|sister|brother)|marriage\s+of\s+the\s+lord\s+edward"
    r"|w\s?ards(?:hips)?\s*,\s*marriages|marriages\s*,\s*(?:reliefs|escheats|heriots|rents|services|courts|fees)"
    r"|w\s?ards(?:hips)?\s+and\s+marriages|marriages\s+and\s+(?:reliefs|escheats)|(?:reliefs|escheats)\s*,\s*marriages"
    r"|custodies\s+and\s+marriages|concerning\s+the\s+marriage|touching\s+the\s+marriage|covenant"
    r"|marriage\s+of\s+[A-Z][a-z]+(?:'|’|\s)s\s+(?:niece|daughter|sister|son|kinswoman)", re.I)
# A ward's marriage is sold with an heir, a minor or a tenant in chief in view.
WARD_CONTEXT = re.compile(r"\bheirs?\b|\bheiress\b|\bwards?\b|\bminor\b|\bminority\b|\bnonage\b|under\s+age|within\s+age"
                          r"|tenant\s+in\s+chief|\bunmarried\b", re.I)
# Two wards or more sold for one fine: "of the following wardships and marriages".
BUNDLE = re.compile(r"\b(?:following|said|these|several|two|three|four)\s+(?:wardships|custodies|marriages)\b"
                    r"|\bwardships\s+and\s+marriages\b|\bmarriages\s+of\s+the\s+(?:said\s+)?(?:two|three|four|five)\s+(?:heirs|daughters|sons|sisters|coheirs)\b"
                    r"|\(1\)[^()]{0,300}?\blate\s+of\b[^()]{0,300}?\(2\)[^()]{0,300}?\blate\s+of\b", re.I)
# The OCR's readings of "l.": "20].", "20J.", "40Z.", "100L", and "401." where
# a money word stands before it.
# Never inside a bracket: "[7384.]" is the editors' document number. Nor a range's second figure: "By p.s.
# [2979-80]" is two privy-seal files and "the Purification, 1330-1]" a year.
# Not after "c." or "cap.": "the statute of 14 Henry VI [c. 5]" is a chapter, not 5l. (95 in the corpus).
OCR_L = re.compile(r"(?<![\[\d,])(?<!\d-)(?<!\d -)(?<!\bc\. )(?<!\bcap\. )(\d[\d,]*)(?:\]|J|Z|L)\.?(?=[\s,;:)]|$)")
OCR_L1 = re.compile(r"(?<![\[\d,.])(\d{1,3})1\.(?=\s+(?:yearly|a\s+year|at|for|only|in|to|of|by|and|from|which|were|was|is|or)\b"
                    r"|\s+\d{1,2}\s*[sd]\.|[,;])")


OCR_L7 = re.compile(r"(?<![\[\d,.])(\d{1,3})7\.(?=\s+\d{1,2}\s*s\.|\s+in\s+hand\b|\s+to\s+be\s+paid\b)")
OCR_LOST = re.compile(r"(?<![\[\d,.])(\d{2,4})\.(?=\s+in\s+hand\b)")


def seen_sums(path: str = SEEN) -> dict:
    """{slug: [(read, printed), ...]} from the confirmed rows of data/aalt/price_sums_seen.csv."""
    out = collections.defaultdict(list)
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["status"] == "confirmed":
                out[r["slug"]].append((r["read"], r["printed"]))
    return dict(out)


def as_printed(slug: str, text: str, seen: dict | None = None) -> str:
    """An entry's words, spaces made single, each sum read on its scan put as the scan prints it."""
    global _SEEN
    if seen is None:
        if _SEEN is None:
            _SEEN = seen_sums()
        seen = _SEEN
    t = " ".join((text or "").split())
    for read, printed in seen.get(slug, ()):
        t = t.replace(read, printed, 1)
    return t


def ocr_money(t: str) -> str:
    """'20J. in hand' -> '20l. in hand', '1001. at the Exchequer' -> '100l. at the Exchequer',
    '187. 4s. 4d.' -> '18l. 4s. 4d.', 'paying 100. in hand' -> 'paying 100l. in hand'."""
    t = OCR_L.sub(lambda m: m.group(1) + "l.", t)
    t = OCR_L1.sub(lambda m: m.group(1) + "l.", t)
    t = OCR_L7.sub(lambda m: m.group(1) + "l.", t)
    return OCR_LOST.sub(lambda m: m.group(1) + "l.", t)
# A grant of the lands that keeps the marriage back.
MARRIAGE_KEPT_BACK = re.compile(
    r"saving\s+to\s+(?:the\s+king|us|him|himself)\s+the\s+marriage|except(?:ing)?\s+the\s+marriage"
    r"|without\s+the\s+marriage", re.I)
WORD_CUSTODY = re.compile(r"\b(?:wardship|custody|custodies|keeping|guardian(?:ship)?)\b", re.I)
# What a ward is IN: "a minor in the king's custody".
WARD_STATE = re.compile(rf"(?:\bin\s+(?:the\s+)?(?:{K}|his|her|their|our|whose)\s+(?:\w+\s+)?|being\s+in\s+(?:the\s+)?"
                        rf"|\bin\s+the\s+|under\s+the\s+|out\s+of\s+the\s+)$", re.I)
LANDS = re.compile(r"\b(?:lands?|manors?|tenements|two\s+parts|a\s+moiety|third\s+part|castles?|honou?rs?|knights?\s+fees"
                   r"|issues|inheritance|rents?|advowsons?|purparty)\b", re.I)
BODY = re.compile(r"\b(?:body|bodies|heirs?|heiress(?:es)?|sons?|daughters?)\b", re.I)
MINORITY = re.compile(r"lawful\s+age|full\s+age|minority|nonage|under\s+age|within\s+age|come\s+of\s+age|\bof\s+age\b"
                      r"|age\s+of\s+(?:the|his|her|their)\s+heirs?|until\s+the\s+age|ages\s+of", re.I)
NOT_A_WARD_CUSTODY = re.compile(r"temporalities|bishopric|archbishopric|\babbey\b|\bpriory\b|\bconvent\b|voidance|\bvoid\b"
                                r"|alien|idiot|lunatic"
                                r"|forfeit|rebel|enem(?:y|ies)|the\s+king'?s\s+(?:forest|castle|park|gaol|prison)", re.I)
# A sum said to be the custody's and the marriage's together.
BOTH_SUM = re.compile(
    rf"(?:for|paying\s+for|rendering\s+for)\s+(?:the\s+(?:said\s+)?)?(?:custody|keeping|wardship)s?\s+(?:and|with)\s+"
    rf"(?:the\s+)?marriages?\b(?P<gap>[^;]{{0,40}}?)(?P<sum>{_SUM})"
    rf"|(?P<sum2>{_SUM})(?P<gap2>[^;]{{0,60}}?)\bfor\s+(?:the\s+(?:said\s+)?)?(?:custody|keeping|wardship)s?\b[^;]{{0,60}}?\bmarriage",
    re.I)
# "Grant, for a fine of 120 marks, to John de Gatesden of the custody": the
# sum in the grant's own formula, before any other sum the entry recites.
CUSTODY_PRICE = re.compile(
    rf"\bfor\s+(?:a\s+fine\s+of\s+)?(?P<sum>{_SUM})(?P<gap>[^;]{{0,140}}?)\b(?:of|to\s+have)\s+the\s+"
    rf"(?:custody|wardship|keeping)"
    rf"|\b(?:custody|wardship|keeping)\b(?P<gap2>[^;]{{0,200}}?)\bfor\s+a\s+fine\s+of\s+(?P<sum2>{_SUM})", re.I)
# "rendering 100 marks for the same", "paying once": one sum, not a farm.
ONCE = re.compile(r"^\s*(?:only\b|once\b|in\s+all\b|in\s+hand\b|for\s+the\s+same\b|for\s+the\s+said\s+(?:custody|keeping|wardship"
                  r"|marriage)|at\s+once\b)", re.I)
# "rendering yearly ... the extent, or as much as may be agreed": a farm with no figure.
YEARLY_NO_FIGURE = re.compile(r"render(?:ing)?\s+(?:\w+\s+){0,9}?(?:yearly|the\s+extent)|as\s+the\s+lands\s+are\s+extended", re.I)
LICENCE = re.compile(
    # Not "5 marks for licence to agree, 6l. of the aid to marry the late king s daughter" (1300).
    r"\b(?:licence|license)\b(?!\s+to\s+(?:agree|elect|alienate|enter|assign|grant|give|crenellate|hunt|impark|found|retain|treat)\b)(?:[^.;]|(?<=\d[lsd])\.|(?<=\d\s[lsd])\.){0,260}?(?<!aid )\bto\s+marry\b|\bto\s+marry\s+whom(?:soever)?\s+(?:he|she|they)\s+will"
    rf"|\bmarr(?:ied|ying)\b[^.;]{{0,120}}?\bwithout\s+(?:the\s+)?(?:{K}\s+)?licence", re.I)
WIDOW = re.compile(r"late\s+the\s+wife\s+o[ft]\b|\bwidow\b|\brelict\b", re.I)
# The king's right over a widow's remarriage, sold to another: "of that which pertains to the king of the
# marriage of Margaret, late the wife of Edmund, sometime baron of Stafford" (1308). No ward is sold:
# 4 of the 835 counted sales read 2026-11-11, and a fifth sold one with an heir's custody.
WIDOWS_MARRIAGE = re.compile(r"marriage\s+of\s+(?:the\s+said\s+)?[A-Z][a-z]+(?:\s+(?:de|le|la)?\s*[A-Z]?[a-z]+){0,3}?,?\s+"
                             r"(?:late\s+the\s+wife|widow|relict)\s+o[ft]\b")
DEBT = re.compile(
    r"in\s+(?:part\s+)?satisfaction\s+of|in\s+(?:part\s+)?payment\s+of|in\s+recompense|in\s+discharge\s+of"
    r"|in\s+lieu\s+of\s+(?:his|her|their|a|the)\s+(?:yearly\s+)?(?:fee|wages|annuity|rent|pension)"
    r"|in\s+which\s+the\s+king\s+(?:is|was)\s+(?:bound|indebted)|which\s+the\s+king\s+owes"
    r"|owed\s+(?:to\s+)?(?:him|her|them)\s+by\s+the\s+king|in\s+(?:part\s+)?deduction\s+of"
    r"|until\s+(?:he|she|they)\s+(?:is|be|are|shall\s+be|have|has|shall\s+have)\s+(?:been\s+)?(?:fully\s+)?satisfied"
    r"|recompen[cs]e|compensation", re.I)
# Part of a larger debt: the sum named is the debt, not the grant's value.
PART_DEBT = re.compile(r"\bin\s+part\b|deduction|until\s+(?:he|she|they)|towards", re.I)
# "Pardon for marrying without licence": a penalty, kept apart from prices.
WITHOUT_LICENCE = re.compile(rf"\bmarr(?:ied|ying)\b[^.;]{{0,120}}?\bwithout\s+(?:the\s+)?(?:{K}\s+)?licence", re.I)
# "the marriage to the value of 100 marks", not "lands to the value of 40l. a year".
VALUED = re.compile(rf"(?:marriage|custody|wardship|keeping)s?\b[^;]{{0,40}}?\bto\s+the\s+value\s+of\s+(?P<sum>{_SUM})"
                    r"(?!\s*(?:a\s+year|yearly|by\s+the\s+year|per\s+annum))", re.I)
MAINTENANCE = re.compile(r"^[^;]{0,50}?\bfor\s+(?:the|his|her|their)\s+(?:maintenance|sustenance|support)", re.I)
GRACE = re.compile(
    rf"of\s+the\s+{K}\s+gift|by\s+way\s+of\s+gift|as\s+a\s+gift|in\s+consideration\s+of\s+(?:his|her|their|the)\b[^;]{{0,50}}?service"
    r"|for\s+(?:his|her|their)\s+(?:good\s+)?services?|for\s+good\s+service|without\s+(?:rendering|paying|making)\s+(?:anything|aught)"
    r"|free\s+of\s+rent|quit\s+of\s+(?:rent|the\s+farm)|nothing\s+(?:to\s+be\s+)?(?:paid|rendered)", re.I)
ANSWER_EXTENT = re.compile(r"answer(?:ing)?\s+at\s+the\s+exchequer\s+for\s+the\s+extent", re.I)
# A sale by someone other than the king: the second market.
RESALE = re.compile(
    r"(?:ratification|confirmation|inspeximus)(?:\s+and\s+confirmation)?\s+of\s+(?:a|an|the)\s+(?:grant|sale|demise|charter"
    r"|letters|agreement)"
    r"|(?<!with\s)licence\s+for\s+[^;]{0,90}?\s+to\s+(?:grant|sell|assign|demise)\b|has\s+(?:sold|granted|assigned)\s+to\s+[^;]{0,90}?\s+the\s+marriage"
    r"|grant\s+made\s+by\s+[A-Z]"
    r"|\bsale\s+(?:made\s+)?by\s+(?:her|edward\s+the\s+king.s\s+son|the\s+(?:queen|earl|duke|countess|bishop))\b"
    r"|\bindenture\b[^;]{0,80}?\bbetween\s+(?!the\s+king|us\b)"
    # "Peter de Courtenay knight to Richard de Ponyngge ... Receipt for 433l. 6s. 8d. in full payment
    # for the said Richard s marriage, which the king ... gave to the said Peter" (1380): a subject's receipt.
    r"|\bReceipt\s+for\s+[^;]{0,80}?\bin\s+(?:full\s+|part\s+)?payment\s+for\b"
    # "acknowledges that he owes to R. bishop of Bath and Wells 2,000 marks, for the marriage of Philip Burnel" (1283);
    # "Acquittance of 50 marks this day received in full of 350 marks which the said Adam was bound to pay" (1391);
    # "Letters patent inspecting and confirming ... half of the marriage of Avelina ... which half the said Isabel bought
    # from the said Edward" (1269); "the king ... having by letters patent granted to the said Alexander, for payment of
    # 125 marks" (a resale at 250, 1373).
    # Only a debt for the ward: a row can hold another enrolled recognisance ("owes to Benedict de Normanton 20l.").
    r"|\backnowledges?\s+that\s+(?:he|she|they)\s+owes?\s+to\s+(?!the\s+king)[^;]{0,120}?\bfor\s+the\s+(?:marriage|custody|wardship)"
    r"|\bAcquittance\s+of\s+\d[^;]{0,40}?\breceived\b|\binspecting\s+and\s+confirming\b"
    # "received from Fulk de Penbrug 220 marks, due to him for the custody and marriage" (1287); "whereas Walter sold to
    # William the marriage of John son and heir of Thomas de Saunton ... for 160 marks paid to him by William" (1290).
    r"|\breceived\s+from\s+(?-i:[A-Z])[^;]{0,80}?\bdue\s+to\s+(?:him|her|them)\s+for\s+the\s+(?:custody|marriage|wardship)"
    r"|\bwhereas\s+(?-i:[A-Z][a-z]+)(?:\s+(?:de|le|la)\s+(?-i:[A-Z])\w+)?\s+sold\s+to\b"
    r"|\bbought\s+from\s+(?:the\s+said\s+)?(?-i:[A-Z])"
    r"|\bthe\s+king\b[^;]{0,60}?\bhaving\s+(?:by\s+letters\s+patent\s+)?granted\s+to\s+the\s+said\s+(?-i:[A-Z])"
    r"|(?:inspeximus|confirmation)(?:\s+and\s+confirmation)?\b[^;]{0,120}?\bof\s+(?:an?\s+)?(?:indenture|writing|deed)\b", re.I)
# The closing "By p.s. and for 1 mark paid in the hanaper.": the fee for the letters,
# never the ward's price (5 of the 16 hanaper sums in the series, read 2026-11-10).
SEALING_FEE = re.compile(r"(?:\bBy\s+[^.;]{1,40}?\s+(?:and|&)\s+)?\b(?:[Ff]or|[Bb]y)\s+(?:a\s+)?(?:fine\s+of\s+)?[^.;]{1,25}?"
                         r"\s+paid\s+in\s+the\s+hanaper(?:\s+of\s+the\s+chancery)?\s*\.?(?=[^.]{0,60}$)")
# "Vacated because otherwise below": the act is enrolled again (3 of the series' 851, 2026-11-10).
VACATED = re.compile(r"\bVacated\b[^.]{0,30}?\b(?:otherwise|enrolled|elsewhere|below|above|on\s+the\s+(?:dorse|roll|close|patent|fine))",
                     re.I)
# The first word of an act: a row can hold the end of the act before it.
ACT_START = re.compile(r"(?:^|(?<=[.;:]\s)|(?<=,\s))(?:\d{1,4}\s+)?(?:Grant|Commitment|Licence|Appointment|Commission|Pardon|Order"
                       r"|Inspeximus|Ratification|Confirmation|Exemplification|Mandate|Notification)\b")
# A warrant closes an act. A row holding "... By K. &C. Whereas the king lately sold to Roland
# Daneys for 20l." holds a second act after it (1352), whose sums are not the first act's.
ACT_END = re.compile(r"\bBy\s+(?:K|C|p\.\s*s|the\s+king|the\s+council|bill|writ|petition)\b[^.;]{0,40}?\.[^A-Za-z]{0,8}"
                     r"(?:[A-Z][a-z]?\.\s*)?(?=(?:Whereas|Grant|Commitment|Licence|Appointment|Commission|Pardon|Order"
                     r"|Inspeximus|Mandate|Notification)\b)")
# "for 12l. 16s. 3d. wherein the king was held to William for his wages ..., and for 27l. 3s. 9d.
# which she will pay at the Exchequer" (1314): the price is both, a royal debt set off and cash.
DEBT_AND_CASH = re.compile(rf"(?:\bfor|\bin\s+(?:full\s+|part\s+)?satisfaction\s+of)\s+(?P<a>{_SUM})\s+(?:wherein|in\s+which|whereof)\s+the\s+king\s+(?:was|is|were|has\s+been)\s+"
                           rf"(?:held|bound|indebted)[^;]{{0,300}}?\band\s+(?:for\s+)?(?P<b>{_SUM})\s+which\s+(?:he|she|they|[A-Z][a-z]+)\s+"
                           r"(?:will|shall|is\s+to|are\s+to)\s+pay", re.I)
# The licence is the widow's own: "Licence ... for Margaret late the wife of Richard son and heir of".
WIDOW_LICENSEE = re.compile(r"\b(?:[Ff]or|[Bb]y|[Tt]o)\s*[A-Z][a-z]+(?:\s+(?:de|le|la|atte)\s+[A-Z][a-z]+)?,?\s*late\s+th[eo]\s+wife\s+of\b")
KING_BUYS = re.compile(r"(?:the\s+king|we)\s+(?:has\s+|have\s+|hath\s+|had\s+)?(?:bought|purchased)"
                       r"|(?:bought|purchased)\s+(?:it\s+)?by\s+the\s+king", re.I)
LANDS_YEARLY = re.compile(
    rf"(?:extended(?:\s+[^;]{{0,60}}?)?\s+at|of\s+the\s+(?:yearly\s+|clear\s+yearly\s+)?value\s+of|to\s+the\s+(?:yearly\s+)?value\s+of"
    rf"|worth)\s+(?P<sum>{_SUM})(?P<after>\s*(?:a\s+year|yearly|by\s+the\s+year|per\s+annum|beyond\s+reprises)?)", re.I)
# "of all custodies and marriages ... which shall first fall in": a promise of
# wards to come, not the sale of one.
BLANKET = re.compile(r"\b(?:all|such|the\s+first)\s+(?:the\s+)?(?:custodies|wardships)\s+and\s+marriages"
                     r"|\bcustodies\s+and\s+marriages\s+(?:on|in|to\s+the\s+amount|to\s+the\s+value|which\s+shall)"
                     r"|\bfirst\s+(?:fall|come)\s+in\b|\bshall\s+first\s+fall\b", re.I)

# The grantee: "Grant to X", "Commitment to X", "Licence for X", "X has made
# fine", "X, to whom the king has granted", "deliver to X", "Appointment of X to
# the custody". "To the king's yeoman, Richard de Cave" keeps the office.
GRANT_TO = re.compile(
    r"\b(?:Grant|Sale|sale|Commitment|Commission|Demise|Ratification|Confirmation|Appointment|Licence|License|Pardon|Acquittance"
    r"|Remission|Release|The\s+like|the\s+like|sold|sell|has\s+granted)\b[^;:]{0,140}?\b(?:to|for|unto)\s+(?:the\s+said\s+|the\s+same\s+)?"
    rf"(?P<who>(?:the\s+{K}\s+(?:\w+,?\s+){{1,3}}|the\s+queen\b[^;:]{{0,60}}|the\s+|his\s+|her\s+)?[A-Z][^;:]{{2,220}}"
    r"|the\s+queen\b[^;:]{0,120})")
APPOINT_OF = re.compile(rf"\b(?:Appointment|Commitment|Commission)\b[^;:]{{0,200}}?\bof\s+"
                        rf"(?P<who>(?:the\s+{K}\s+(?:\w+\s+){{0,2}}?\w+,?\s+)?{NAME}[^;:]{{0,80}}?)\s+"
                        r"to\s+(?:the\s+(?:custody|keeping|marriage|wardship)|be\s+guardian)")
# "Order to cause Thomas de Berkele to be discharged of the fine that he made".
CAUSE_FINE = re.compile(rf"\bOrder\s+to\s+(?:cause|permit|let)\s+(?P<who>{NAME}(?:,\s*[^,;]{{0,60}})?)\s+to\s+"
                        r"[^;]{0,120}?\b(?:fine|marks|owes)\b")
MADE_FINE = re.compile(rf"(?P<who>{NAME}(?:,\s*[^,;]{{0,80}})?)\s*,?\s+(?:has\s+|hath\s+|had\s+)?made\s+fine")
TO_WHOM = re.compile(rf"(?P<who>{NAME}(?:,\s*[^,;]{{0,80}})?)\s*,?\s+to\s+whom\s+(?:the\s+(?:late\s+)?king|he|we)\s+"
                     r"(?:has\s+|had\s+|lately\s+|of\s+late\s+)?(?:granted|sold|committed|demised)")
DELIVER_TO = re.compile(rf"\b(?:deliver|allow|restore)\s+to\s+(?P<who>{NAME}[^;:]{{0,120}})")
WHO_END = re.compile(
    r",?\s+(?:of\s+the\s+(?:marriage|custody|keeping|wardship|lands?|manors?|issues|farm|two|third|moiety|said)"
    r"|of\s+(?:his|her|their)\s+(?:own\s+)?marriage|of\s+all\s|of\s+two\s|of\s+a\s+moiety|for\s+a\s+fine|for\s+(?:the\s+)?(?:sum\s+of\s+)?\d"
    r"|for\s+\w+\s+marks|in\s+(?:part\s+)?satisfaction|in\s+consideration|by\s+mainprise|to\s+marry|that\s+(?:he|she|they)\b"
    r"|during\s|until\s|so\s+that|by\s+p\.\s*s|by\s+the\s+king|by\s+K\.|by\s+bill|whose\s+marriage|who\s+has|which\s+"
    r"|by\s+(?=[A-Z])|by\s+the\s+hands|-?\s*at\s+the\s+(?:request|instance)\s+of|on\s+the\s+information\s+of)", re.I)
ROYAL = re.compile(rf"\bqueen\b|{K}\s+(?:consort|mother|son|sons|daughter|daughters|brother|sister|uncle|aunt|kinsman|kinswoman"
                   r"|cousin|nephew|niece)\b|\bprince\s+of\s+wales\b|\bthe\s+king'?s\s+eldest", re.I)
CROWN = re.compile(
    rf"{K}\s+(?:\w+\s+)?(?:clerk|esquire|squire|yeoman|yoman|serjeant|sergeant|servant|knight|chamberlain|butler|steward"
    r"|chaplain|confessor|physician|surgeon|valet|carpenter|mason|tailor|taylor|minstrel|huntsman|falconer|marshal|almoner"
    r"|cook|baker|porter|usher|messenger|justice|secretary|treasurer|attorney|councillor|counsellor|purveyor|armourer|bowyer"
    r"|merchant|harper|nurse|liege\s+man|household|bachelor)|of\s+the\s+(?:king'?s\s+)?household|keeper\s+of\s+the\s+(?:wardrobe"
    r"|privy\s+seal|great\s+wardrobe|king'?s\s+wardrobe)|\bchancellor\b|\btreasurer\b|\bescheator\b|\bsheriff\b"
    r"|(?:barons?|clerks?|chamberlains?|remembrancers?|tellers?|auditors?)\s+of\s+the\s+(?:king'?s\s+)?(?:exchequer|receipt)"
    r"|steward\s+of\s+the\s+household|(?:yeoman|serjeant|esquire|knight)\s+of\s+the\s+crown"
    r"|clerks?\s+of\s+(?:the\s+)?(?:chancery|privy\s+seal|signet|wardrobe)", re.I)
KIN = re.compile(r"\b(?:uncle|grandfather|grandmother|brother|sister|kinsman|kinswoman|cousin|stepfather|step-father|aunt"
                 r"|nephew)\s+(?:and\s+\w+\s+)?of\s+the\s+(?:said\s+)?(?:heir|ward|minor|said)", re.I)
# Rank, highest first. The first that speaks wins.
RANKS = (
    ("royal", re.compile(rf"\bqueen\b|{K}\s+(?:consort|mother|son|sons|daughter|brother|sister|uncle|aunt|kinsman|kinswoman"
                         r"|cousin)\b|\bprince\b", re.I)),
    ("magnate", re.compile(r"\b(?:earl|countess|duke|duchess|marquis|marquess|viscount|baron|baroness)\b|\blady\s+of\b"
                           r"|\b[Ll]ord\s+(?:of\s+|le\s+|de\s+)?[A-Z]")),
    ("knight", re.compile(r"\b(?:knights?|knt|kt|chivalers?|chevaliers?|miles)\b|\bSir\s+[A-Z]", re.I)),
    ("esquire", re.compile(r"\b(?:esquire|armiger|gentleman|gentilman|squire)\b", re.I)),
    ("clergy", re.compile(r"\b(?:archbishop|bishop|abbot|abbess|prior|prioress|dean|archdeacon|canon|parson|rector|vicar"
                          r"|chaplain|clerk)\b|\bMaster\s+[A-Z]", re.I)),
    ("merchant", re.compile(r"\b(?:citizen|burgess|merchant|mercer|draper|goldsmith|grocer|vintner|fishmonger|skinner|pepperer"
                            r"|ironmonger|saddler|haberdasher|tailor|taylor|chandler|woolman|stapler)\b", re.I)),
    ("yeoman", re.compile(r"\b(?:yeoman|yoman|serjeant|sergeant|valet|franklin)\b", re.I)),
)
FAMILY_STOP = re.compile(r",?\s+(?:to|unto|for|by|rendering|paying|with|together\s+with|so\s+that|until|in\s+satisfaction"
                         r"|in\s+part|and\s+the\s+king|and\s+in\s+case|and\s+of|which|who|whose|whereas|that|a\s+minor|being"
                         r"|ordered|granted|committed|and\s+afterwards|and\s+so|and\s+the)\s", re.I)
_ART = r"the\s+said\s+|the\s+late\s+|the\s+"
HEIR_OF = re.compile(
    rf"(?:(?P<ward>[A-Z][a-z]{{1,15}})(?:\s*,)?\s+(?:the\s+)?)?"
    rf"(?:sons?|daughters?|kinsman|kinswoman|grandson|granddaughter|brother|sister|cousin|nephew|niece)\s+and\s+"
    rf"(?:one\s+of\s+the\s+|co-?)?heirs?\s+of\s+(?P<art>{_ART})?(?P<father>{NAME}|{TITLE})(?P<desc>[^;]{{0,160}})"
    rf"|\b(?:heirs?|heiress)\s+of\s+(?P<art2>{_ART})?(?P<father2>{NAME}|{TITLE})(?P<desc2>[^;]{{0,160}})")
LANDS_OF = re.compile(
    rf"(?:lands?|manors?|tenements|inheritance)\s+(?:and\s+tenements\s+)?(?:which\s+were\s+|which\s+belonged\s+to\s+|late\s+"
    rf"|sometime\s+|lately\s+)?(?:of\s+)?(?P<art>{_ART})?(?P<father>{NAME}|{TITLE})(?P<desc>[^;]{{0,160}})")
AGE_OF_WARD = re.compile(r"age\s+of\s+(?:the\s+said\s+)?(?P<ward>[A-Z][a-z]{1,15}),?\s+(?:his|her|their|the\s+said)\b[^,;]{0,30}?"
                         r"\b(?:son|daughter|kinsman|kinswoman|grandson|brother|sister)\s+and\s+heir")
TITLE_SURNAME = re.compile(r"^\W*(?:late\s+|sometime\s+)?(?:earl|count|duke|countess|duchess|marquis|lord)\s+(?:of\s+)?"
                           r"(?:le\s+|de\s+)?(?P<s>[A-Z][A-Za-z]+)")
NOT_A_FORENAME = {"The", "Said", "His", "Her", "Their", "Master", "Sir", "Dame"}

# --- Latin (the rolls of John and Henry III, printed in Latin) ---------------
LATIN_NUMBER = {"centum": 100, "ducent": 200, "trecent": 300, "quadringent": 400, "quingent": 500,
                "sexcent": 600, "septingent": 700, "octingent": 800, "nongent": 900, "mille": 1000,
                "decem": 10, "viginti": 20, "triginta": 30, "quadraginta": 40, "quinquaginta": 50,
                "sexaginta": 60, "septuaginta": 70, "octoginta": 80, "nonaginta": 90, "quinque": 5,
                "duodecim": 12, "quindecim": 15}
# Whole words, as `_LNUM` admits them ("duo milia"): read as a stem, "duo" would take "duodecim" for 2.
LATIN_WORDS = {"duo": 2, "tria": 3}
_LNUM = (r"(?:[mdclxvij]{1,9}\.?|centu\w*|ducent\w*|trecent\w*|quadringent\w*|quingent\w*|sexcent\w*|septingent\w*"
         r"|octingent\w*|nongent\w*|mille|duo\s+milia|tria\s+milia|viginti|triginta|quadraginta|quinquaginta|sexaginta"
         r"|septuaginta|octoginta|nonaginta|decem|quinque|duodecim|quindecim)")
_LSUM = rf"(?P<n>{_LNUM}(?:\s+(?:et\s+)?{_LNUM}){{0,2}})\s+(?P<u>marc\w*|libr\w*|li\.|lib\.|solid\w*)"
# Only a sum said to be for the marriage: "per quingentas libras pro habendo ...
# maritagio". Read 5 by hand on 10 November 2026, a looser rule was right on 1:
# it took fines "pro debitis" and a ransom "pro liberatione".
LATIN_FINE = re.compile(rf"\b(?:pro|per)\s+{_LSUM}\s+pro\s+(?:habend\w*\s+)?(?:[^.;]{{0,70}}?)?\bmaritagi", re.I)
LATIN_FINE2 = re.compile(rf"\bmaritag\w*[^.;]{{0,100}}?\b(?:pro|per)\s+{_LSUM}", re.I)
LATIN_CUSTODY = re.compile(r"\bcustod\w*\b[^.;]{0,80}?\bterr", re.I)
LATIN_YEARLY = re.compile(r"singulis\s+annis|per\s+annum|annuatim|de\s+anno\s+in\s+annum", re.I)


def pence(text: str) -> int | None:
    """'122l. 18s. 4d.' -> 29,500 pence; '5½ marks' -> 880, a part of a penny to the nearest penny ('½d.' -> 1);
    None where no sum is read."""
    total, seen = 0.0, False
    for n, unit in MONEY.findall(text):
        try:
            whole = n.rstrip(FRACTION_CHARS).replace(",", "")
            total += ((int(whole) if whole else 0) + FRACTION.get(n[-1], 0)) * PENCE[unit.lower()]
            seen = True
        except (KeyError, ValueError):
            continue
    return int(total + 0.5) if seen else None


def total(w: str, sum_text: str, end: int) -> int | None:
    """The sum, plus "and N more" in the same unit where an instalment follows, or the second of two parts where the
    sum is the first ("for 10 marks paid in hand and 5 marks to be paid at Easter next")."""
    p = pence(sum_text)
    after = w[end:end + 100]
    more = MORE.search(after)
    first = MONEY.search(sum_text)
    if p and more and first:
        p += int(more.group(1).replace(",", "")) * PENCE.get(first.group(2).lower(), 0)
    part = SECOND_PART.search(after)
    if p and part:
        p += int(part.group(1).replace(",", "")) * PENCE[part.group(2).lower()]
    return p


def ward_of(after: str) -> str:
    """Son or daughter, from the words after "marriage of"."""
    head = after[:160]
    if re.search(r"\bdaughters?\b|\bheiress", head, re.I):
        return "daughter"
    if re.search(r"\bsons?\s+and\s+heirs?\b", head, re.I):
        return "son"
    first = re.match(r"\s*(?:the\s+said\s+|the\s+)?([A-Za-z]+)", head)
    word = first.group(1).lower() if first else ""
    if word in FEMALE or is_female_forename(word):
        return "daughter"
    return "son" if word in MALE else "unknown"


# Who bought it: "Grant ... to the said William Inge", "Sale to the same Maud",
# "Appointment of Thomas Chaucer".
BUYER = re.compile(
    r"\b(?:Grant|Sale|Ratification of the grant)\b[^;]{0,120}?\bto\s+(?:the\s+said\s+|the\s+same\s+)?"
    r"(?P<name>[A-Z][a-z]+)(?P<after>[^;]{0,80})"
    r"|\b(?:Appointment|Commitment)\s+(?:of|to)\s+(?:the\s+said\s+)?(?P<name2>[A-Z][a-z]+)(?P<after2>[^;]{0,80})")


def buyer_of(before: str) -> str:
    """A woman, a man, or unknown, from the words before the marriage."""
    m = BUYER.search(before)
    if not m:
        return "unknown"
    name = (m.group("name") or m.group("name2") or "").lower()
    after = m.group("after") or m.group("after2") or ""
    if name in FEMALE or re.search(r"late the wife of|\bwidow\b", after, re.I):
        return "woman"
    return "man" if name in MALE or name in {"master", "sir"} else "unknown"


def marriage_price(w: str, not_a_price=NOT_A_PRICE, yearly=YEARLY, custody=None) -> dict | None:
    """A sum the words give to the marriage alone, by the first rule that speaks."""
    m = FOR_THE_MARRIAGE.search(w)
    if m:
        g = "sum" if m.group("sum") else "sum2"
        return {"kind": "marriage", "pence": total(w, m.group(g), m.end(g)),
                "rule": "for-the-marriage", "words": m.group(0)}
    m = FOR_THE_MARRIAGE_L1.search(w)
    if m:
        return {"kind": "marriage", "pence": int(m.group("num")) * 240,
                "rule": "for-the-marriage-ocr-l", "words": m.group(0)}
    # (rule, whether the sum follows the marriage, so a custody granted just
    # before it means the sum may cover both)
    for rx, rule, after in ((SUM_FOR_MARRIAGE, "sum-for-the-marriage", False),
                            (FOR_THE_SAME, "for-the-same", True),
                            (SUM_THEN_MARRIAGE, "sum-then-marriage", False),
                            (MARRIAGE_THEN_FINE, "marriage-then-fine", True),
                            (MARRIAGE_THEN_FOR, "marriage-then-for", True),
                            (MARRIAGE_VALUED, "valued-at", True)):
        for m in rx.finditer(w):
            gap = m.groupdict().get("gap") or ""
            pre = w[max(0, m.start() - 220):m.start()] if after else ""
            cu = custody or CUSTODY
            if cu.search(gap) or cu.search(pre) or yearly.search(w[m.end("sum"):m.end("sum") + 30]):
                continue
            if rule != "valued-at" and not_a_price.search(w[max(0, m.start("sum") - 40):m.start("sum")]):
                continue
            return {"kind": "marriage_valued" if rule == "valued-at" else "marriage",
                    "pence": total(w, m.group("sum"), m.end("sum")), "rule": rule, "words": m.group(0)}
    return None


def read_v1(text: str, roll: str) -> dict:
    """The first reader, kept whole: the first 50 hands are scored against it too."""
    t = " ".join(text.split())
    i = t.lower().find("marriage of")
    w = t[max(0, i - 300):i + 260]
    ward = ward_of(t[i + len("marriage of"):]) if i >= 0 else "unknown"
    out = {"ward": ward, "buyer": buyer_of(t[max(0, i - 300):max(i, 0)]),
           "pence": None, "kind": "", "rule": "", "words": ""}
    if roll == "ipm" or NOT_A_SALE.search(w):
        return {**out, "kind": "not_a_sale", "rule": "ipm-or-free-marriage"}
    hit = marriage_price(w, NOT_A_PRICE_V1, YEARLY_V1)
    if hit:
        return {**out, **hit}
    sums = [s for s in MONEY.finditer(w) if not NOT_A_PRICE_V1.search(w[max(0, s.start() - 40):s.start()])]
    if sums:
        yearly = all(YEARLY_V1.search(w[s.end():s.end() + 60]) for s in sums)
        if yearly:
            return {**out, "kind": "yearly_render", "rule": "sum-yearly", "words": w[sums[0].start():sums[0].end() + 60]}
        if CUSTODY.search(w):
            s = next(s for s in sums if not YEARLY_V1.search(w[s.end():s.end() + 60]))
            return {**out, "kind": "wardship_and_marriage", "pence": pence(s.group(0)), "rule": "sum-with-custody",
                    "words": w[max(0, s.start() - 60):s.end() + 20]}
    if SALE_V1.search(w):
        return {**out, "kind": "no_figure", "rule": "sale-no-sum"}
    return {**out, "kind": "not_a_sale", "rule": "no-sale-word"}


def first_marriage(t: str):
    """The first mention of a ward's marriage, not a dowry, a match or a list of rights."""
    for m in WORD_MARRIAGE.finditer(t):
        if not NOT_A_WARDS_MARRIAGE.search(t[max(0, m.start() - 60):m.end() + 60]) \
                and WARD_CONTEXT.search(t[max(0, m.start() - 250):m.end() + 250]):
            return m
    return None


def first_custody(t: str):
    """(match, of lands?) for the first custody GRANTED of a minor's lands or body."""
    for m in WORD_CUSTODY.finditer(t):
        if WARD_STATE.search(t[max(0, m.start() - 40):m.start()]):
            continue
        post = t[m.end():m.end() + 160]
        near = t[max(0, m.start() - 400):m.end() + 400]
        if NOT_A_WARD_CUSTODY.search(post[:120]) or not (MINORITY.search(near) or BODY.search(post[:100])
                                                         or re.search(r"\bheirs?\b", near, re.I)):
            continue
        # "the wardship and marriage of Eleanor, daughter and heir": the lands go with it.
        if LANDS.search(post) or re.match(r"\s+and\s+marriages?\s+of\b", post, re.I) and m.group(0).lower() != "keeping":
            return m, True
        if BODY.search(post[:80]):
            return m, False
    return None, False


def rank_of(phrase: str) -> str:
    for rank, rx in RANKS:
        if rx.search(phrase or ""):
            return rank
    return "none_stated"


# "Aubrey de Capeles, tenant by knight service of the inheritance of Gilbert de Clare, earl of
# Gloucester": the earl is the lord of whom the land was held, not the family. Read 2026-11-11:
# 5 of the 37 counted sales whose family was "magnate" were a tenant of an earl or a lord.
_OVERLORD = re.compile(r"\b(?:tenants?|who\s+held|held|holding)\b(?P<gap>[^;]{0,60}?)\bof\s+(?!the\s+(?:late\s+)?king\b"
                       r"|our\s+lord\s+the\s+king\b)", re.I)
# Not "tenant in chief, and all lands late of Marjory" (1409): the words before "of" are a tenure's.
_NOT_TENURE = re.compile(r"\b(?:lands?|manors?|tenements|messuages?|late|wardship|custody|keeping|marriage|and\s+all)\b", re.I)


def overlords(text: str) -> list:
    """Where text names the lord a tenant held of."""
    return [m for m in _OVERLORD.finditer(text or "") if not _NOT_TENURE.search(m.group("gap"))]


def own_words(phrase: str) -> str:
    """A family's own description, without the lord it held of."""
    m = overlords(phrase)
    return phrase[:m[0].start()] if m else phrase or ""


def surname_key(name: str, desc: str = "") -> str:
    """The surname's skeleton, or the title's place for "Edmund, late earl of March"."""
    title = TITLE_SURNAME.match(name or "") or TITLE_SURNAME.match(desc or "")
    if title:
        return "t:" + skeleton(title.group("s"))
    words = [w for w in re.findall(r"[A-Za-z'’]+", name or "") if w[0].isupper() and w not in NOT_A_FORENAME]
    if len(words) > 1:
        return skeleton(words[-1])
    # "Robert do Thurevill": the OCR broke the particle, so the name stopped early.
    tail = re.match(r"\s*,?\s*(?:de|do|dc|da|le|la|del|atte|of)\s+([A-Z][A-Za-z'’]{2,})", desc or "")
    return skeleton(tail.group(1)) if tail else ""


def family(after: str, t: str) -> dict:
    """The ward's name, the father's name and the family's rank, where the entry gives them."""
    out = {"ward_name": "", "father": "", "family_rank": "none_stated", "key": "", "said": False}
    window = after[:500]
    # Not the lord's: "tenant by knight service of the inheritance of Gilbert de Clare, earl of
    # Gloucester ... in the king s hand" (1318); "held ... of Laurence de Hastyng, kinsman and one
    # of the heirs of Aymer de Valencia, earl of Pembroke, ... to hold" (1332).
    spans = []
    for o in overlords(window):
        e = re.search(r";|\.\s|\bby\s+reason\s+of\b|\bin\s+the\s+king'?\s?s\s+hands?\b|\bto\s+hold\b|\buntil\b"
                      r"|\bduring\s+the\s+(?:minority|nonage)\b", window[o.end():])
        spans.append((o.start(), o.end() + (e.start() if e else len(window))))
    heir = next((m for m in HEIR_OF.finditer(window) if not any(a <= m.start() < b for a, b in spans)), None)
    lands = next((m for m in LANDS_OF.finditer(window) if not any(a <= m.start() < b for a, b in spans)), None)
    father, desc, art = "", "", ""
    if heir:
        out["ward_name"] = heir.group("ward") or ""
        father = heir.group("father") or heir.group("father2") or ""
        desc = heir.group("desc") or heir.group("desc2") or ""
        art = heir.group("art") or heir.group("art2") or ""
    elif lands:
        father, desc, art = lands.group("father"), lands.group("desc"), lands.group("art") or ""
    if not out["ward_name"]:
        a = AGE_OF_WARD.search(t)
        out["ward_name"] = a.group("ward") if a else ""
    # "Humphrey de Waleden, son and heir": a surname or a place is not a forename.
    if out["ward_name"] in NOT_A_FORENAME or not is_forename(out["ward_name"]):
        out["ward_name"] = ""
    out["said"] = art.lower().startswith("the said")
    desc = FAMILY_STOP.split(desc, maxsplit=1)[0]
    out["father"] = " ".join((father + desc).split())[:80]
    # The highest rank either phrase gives: "lands late of John Chamon, knight" and
    # "daughters and heirs of John, son of John" are one family.
    ranks = [rank_of(own_words(father + " " + desc))]
    if lands:
        ranks.append(rank_of(own_words(lands.group("father") + " " + FAMILY_STOP.split(lands.group("desc"), maxsplit=1)[0])))
    order = [r for r, _ in RANKS] + ["none_stated"]
    out["family_rank"] = min(ranks, key=order.index)
    sur = surname_key(father, desc)
    if sur:
        out["key"] = f"{forename_key(out['ward_name'])}|{forename_key(father.split()[0]) if father else ''}|{sur}"
    out["fore"] = father.split()[0] if father else ""
    return out


# How an act ties a widow's late husband to the ward, in its own words. Read 2026-11-11:
# 18 of the 21 counted sales then classed "another widow" were to the ward's mother, tied
# by "his son and heir", "her late husband's lands", "the heir of Henry" or "son of William
# de Byngham", where the family key asked for a repeated surname. Two had remarried.
# The scan's "tiie" for "the": "the heirs of tiie said Richard" (1280).
_THE = r"(?:t(?:h|ii)e\s+said\s+|t(?:h|ii)e\s+same\s+|t(?:h|ii)e\s+late\s+)?"
_KIN_HEIR = r"(?:kinsman|kinswoman|grandson|granddaughter|nephew|niece|brother|sister|cousin)\s+and\s+(?:one\s+of\s+the\s+|co-?)?heirs?"
_CHILD_HEIR = r"(?:sons?|daughters?)\s+and\s+(?:one\s+of\s+the\s+|co-?)?heirs?"
HIS_HEIR = re.compile(rf"\bhis\s+(?:eldest\s+|younger\s+|second\s+)?{_CHILD_HEIR}\b"
                      r"|\b(?:custody|keeping|wardship)\s+of\s+(?:all\s+)?(?:two\s+parts\s+of\s+|a\s+third\s+of\s+)?his\s+"
                      r"(?:lands|manors|heir)\b", re.I)
HER_HUSBAND = re.compile(r"\bher\s+(?:late\s+)?husband", re.I)
HUSBAND = re.compile(rf"(?:late\s+the\s+wife|widow|relict)\s+o[ft]\s+(?:the\s+said\s+)?(?P<h>{NAME}|{TITLE})(?P<rest>[^;]{{0,80}})")


def _him(act: str, end: int, sur: str) -> bool:
    """The man named at `end` is the husband: no surname follows, or his own does ("of John, knight", "of Peter in").

    "brother and heir of Edmund, son and heir of the said earl" and "of Edmund, the earl s son and heir" name
    the earl's son, not the earl (1332)."""
    if re.match(r"\s*,\s*(?:the\s+)?(?:[a-z]+(?:'|’)?\s?s\s+)?(?:son|daughter|brother|sister|kinsman|grandson)\b"
                r"|\s+(?:son|daughter|brother|sister|kinsman|grandson)\s+and\s+(?:one\s+of\s+the\s+)?heirs?\s+of\b", act[end:end + 60]):
        return False
    nxt = re.match(r"\s*,?\s*(?:(?:de\s+la|de|le|la|del|atte|of)\s+)?([A-Z][A-Za-z'’\-]{2,})", act[end:end + 40])
    return not nxt or not sur or skeleton(nxt.group(1)) == sur


def _nearest_man(seg: str) -> str:
    """The last man named in seg, skipping the heir named just before "his" ("Thomas, his son and heir")."""
    names = [m for m in re.finditer(NAME, seg) if is_forename(m.group(0).split()[0])]
    if names and not seg[names[-1].end():].strip(" ,"):
        names.pop()
    return names[-1].group(0) if names else ""


def widow_tie(act: str, at: int, husband: str, rest: str = "") -> tuple:
    """(relation, basis): how the act ties a widow's late husband to the ward.

    act is the act's text, at where its widow is named, husband her late husband,
    rest the words after his name ("the son and heir of John Darcy"). 'mother' where
    the heir is his son or daughter, or his lands or heir are the ones sold; 'kin'
    where the heir is his kinsman (she is then the grandmother, or an uncle's widow);
    '' where the act does not tie them."""
    words = husband.split()
    if not words:
        return "", ""
    f, sur = re.escape(words[0]), surname_key(husband)
    tail = act[at:]
    m = re.search(rf"\b{_KIN_HEIR}\s+of\s+{_THE}{f}\b", tail)
    if m and _him(tail, m.end(), sur):
        return "kin", "his kinsman and heir"
    for basis, rx in (("his son or daughter and heir", rf"\b{_CHILD_HEIR}\s+of\s+{_THE}{f}\b"),
                      ("the lands late of him", rf"\b(?:lands?|manors?|tenements|castles?|inheritance)\b[^;]{{0,60}}?\b"
                                                rf"(?:late\s+of|which\s+were(?:\s+of)?|which\s+belonged\s+to|belonged\s+to)\s+{_THE}{f}\b"
                                                rf"|\b(?:lands?|manors?|tenements|castles?|inheritance)\s+(?:late\s+)?of\s+{_THE}{f}\b"),
                      ("the heir of him", rf"(?<!kinsman\sand\s)\bheirs?\s+of\s+(?:t(?:h|ii)e\s+said\s+|t(?:h|ii)e\s+same\s+)?{f}\b")):
        for m in re.finditer(rx, tail):
            # "enfeoffed ... to them and to the heirs of Philip": a jointure's formula, not the heir sold (1343).
            if basis == "the heir of him" and re.search(r"\band\s+(?:to\s+)?(?:the\s+)?$", tail[max(0, m.start() - 16):m.start()]):
                continue
            if _him(tail, m.end(), sur):
                return "mother", basis
    if sur:
        for m in re.finditer(rf"\b(?:son|daughter)\s+of\s+(?:the\s+said\s+)?{f}\b", tail):
            nxt = re.match(r"\s*(?:(?:de\s+la|de|le|la|del|atte)\s+)?([A-Z][A-Za-z'’\-]{2,})", tail[m.end():m.end() + 40])
            if nxt and skeleton(nxt.group(1)) == sur:
                return "mother", "the heir his son"
    if HER_HUSBAND.search(tail):
        return "mother", "her late husband"
    for m in HIS_HEIR.finditer(tail):
        man = _nearest_man(tail[:m.start()])
        if man and (forename_key(man.split()[0]) == forename_key(words[0]) or (sur and surname_key(man) == sur)):
            return "mother", "his heir or lands"
    # "sometime ear] of Pembroke ... of the late earl" (1357): the scan reads l as ].
    if re.search(r"\b(?:ear[l\]1I]|count|duke|lord|marquis)(?=\W)", husband + " " + rest[:60], re.I) and re.search(
            r"\b(?:earl|count|duke|lord|marquis)'?\s?s\s+heir\b"
            r"|\b(?:late\s+of|heirs?\s+of|of)\s+the\s+(?:said|late)\s+(?:earl|count|duke|lord|marquis)\b", tail, re.I):
        return "mother", "the said earl's heir"
    # "late the wife of Richard the son and heir of John Darcy" ... "William Darcy the kinsman and heir of the
    # said John": the heir's father died before the tenant.
    p = re.match(r"\W*(?:the\s+)?(?:eldest\s+)?son\s+and\s+heir\s+of\s+(?:the\s+said\s+)?([A-Z][a-z]+)", rest)
    if p and re.search(rf"\b(?:kinsman|kinswoman|grandson|granddaughter)\s+and\s+heirs?\s+of\s+{_THE}{re.escape(p.group(1))}\b", tail):
        return "mother", "the heir his son's"
    if sur:
        for m in re.finditer(rf"\b[A-Z][a-z]+\s+(?:(?:de\s+la|de|le|la|del|atte)\s+)?([A-Z][A-Za-z'’\-]{{2,}})\s*,?\s+"
                             rf"(?:the\s+)?(?:{_CHILD_HEIR}|{_KIN_HEIR})\b", tail):
            if skeleton(m.group(1)) == sur:
                return "mother", "the heir's surname"
    return "", ""


# Never across the act's own word: the scan can print "by mainprise Commission, of John Fray ..." (1404).
_ACT_WORD = r"\b(?:Commission|Appointment|Grant|Commitment)\b"
MAINPRISE = re.compile(rf"\bby\s*(?:the\s*,?\s*)?mainprise\s+(?:of\s+)?(?!{_ACT_WORD})(?:(?!{_ACT_WORD})[^;]){{0,300}}?,"
                       r"(?=\W{0,4}(?:of|to)\s+(?:the\s+said\s+|the\s+)?(?:king'?\s?s\s+\w+,?\s+)?(?:Master\s+|Sir\s+)?[A-Z])")
SURETIES = re.compile(r",?\s*for\s+whom\s+[^;]{0,200}?\b(?:are|is)\s+(?:sureties|surety|mainpernors?)\s*,?", re.I)
# "Notification that Master Thomas de Levesham paid in the wardrobe" (1312); "and for 120l. which
# Katharine, late the wife of Hugh de Swynford, knight, will pay the king" (1372, the scan's "\\hich").
PAID_BY = re.compile(rf"\bNotification\s+that\s+(?P<who>{NAME}(?:,\s*[^,;]{{0,60}})?)\s+(?:has\s+)?paid\b"
                     rf"|\bfor\s+{_SUM}\s+\W{{0,2}}[wv]?hich\s+(?P<who2>{NAME}(?:,\s*[^,;]{{0,80}})*?)\s*,?\s+(?:will|shall)\s+pay\b")


def clean_sureties(x: str) -> str:
    """The words before the buyer, less the mainpernors and sureties, who are not the buyer."""
    return MAINPRISE.sub(" ", SURETIES.sub(", ", x))


def grantee_of(t: str, anchor: int, fam: dict, own: bool, a0: int = 0) -> dict:
    """Who got the grant, how they stood to the ward, and their rank.

    "Joan, late the wife of John de X" buying the marriage of "the heir of
    the said John" is the ward's mother (or stepmother), and lends the ward
    the surname the entry left out. a0 is where the act begins."""
    out = {"grantee": "unknown", "grantee_name": "", "grantee_rank": "none_stated", "grantee_sex": "unknown",
           "n_grantees": 0, "grantee_basis": ""}
    # The sureties are not the buyer: "Appointment, by mainprise of John, lord of Beaumond, and John, lord
    # of Cobham, of Richard Lescrope" (1388); "of Henry, earl of Northumberland, for whom Robert Ogle ...
    # and John Middilton ... are sureties, to the custody" (1431).
    head, full = clean_sureties(t[:max(anchor, 0) + 1]), clean_sureties(t[:900])
    who = ""
    for rx in (APPOINT_OF, GRANT_TO, MADE_FINE, TO_WHOM, CAUSE_FINE, DELIVER_TO, PAID_BY):
        m = rx.search(head) or (rx.search(full) if rx is not GRANT_TO else None)
        if m:
            who = m.group("who") or m.groupdict().get("who2") or ""
            break
    if KING_BUYS.search(t[:max(anchor, 0) + 300]):
        return {**out, "grantee": "king", "grantee_rank": "royal", "grantee_sex": "man", "n_grantees": 1}
    if not who:
        return {**out, "grantee": "ward" if own else "unknown"}
    end = WHO_END.search(who)
    who = who[:end.start()] if end else who[:160]
    who = re.sub(r"^(?:the\s+said\s+|the\s+same\s+)", "", who).strip(" ,")
    names = [n for n in re.findall(rf"(?:^|\band\s+|,\s+)({NAME})", who) if n.split()[0] not in NOT_A_FORENAME]
    out["grantee_name"] = " ".join(who.split())[:90]
    out["n_grantees"] = max(1, len(names) - len(re.findall(r"late\s+the\s+wife\s+of|son\s+of|daughter\s+of", who)))
    first = names[0].split()[0] if names else (who.split() or [""])[0]
    female = bool(WIDOW.search(who) or re.search(r"\b(?:countess|duchess|queen|lady|abbess|prioress)\b", who, re.I)
                  or is_female_forename(first))
    out["grantee_sex"] = "woman" if female else "man" if first[:1].isupper() else "unknown"
    out["grantee_rank"] = rank_of(who)
    late_wife = re.search(rf"late\s+the\s+wife\s+of\s+(?:the\s+said\s+)?(?P<h>{NAME}|{TITLE})", who)
    husband = late_wife.group("h") if late_wife else ""
    # "Maud late the wife of Robert de Sussex ... late of the said Robert, until the age of his heir".
    said_him = bool(husband) and bool(re.search(
        rf"\b(?:late\s+of|heirs?\s+of|of)\s+the\s+(?:said|same)\s+{re.escape(husband.split()[0])}\b",
        t[max(anchor, 0):max(anchor, 0) + 600]))
    same_man = bool(husband) and bool(
        (fam["key"] and surname_key(husband) == fam["key"].split("|")[2])
        or (fam["said"] and fam["fore"] and forename_key(husband.split()[0]) == forename_key(fam["fore"])) or said_him)
    basis = "called mother" if re.search(r"\bmother\b", who, re.I) else "" if not same_man else \
        "the family's surname" if fam["key"] and surname_key(husband) == fam["key"].split("|")[2] else "the said husband"
    tie = ("", "")
    if WIDOW.search(who) and not basis and not ROYAL.search(who):
        hm = HUSBAND.search(t, a0)
        if hm and hm.start() < max(anchor, 0) + 300:
            tie = widow_tie(t[a0:], hm.start() - a0, hm.group("h"), hm.group("rest"))
        if tie[0] == "mother":
            basis = tie[1]
            if not fam["key"] and hm and surname_key(hm.group("h")):
                fam["key"] = f"{forename_key(fam['ward_name'])}|{forename_key(hm.group('h').split()[0])}|{surname_key(hm.group('h'))}"
                fam["father"] = hm.group("h")
    if same_man and not fam["key"] and surname_key(husband):
        fam["key"] = f"{forename_key(fam['ward_name'])}|{forename_key(husband.split()[0])}|{surname_key(husband)}"
        fam["father"] = husband
    out["grantee_basis"] = basis or tie[1]
    if ROYAL.search(who):
        relation = "royal"
    elif basis:
        relation = "mother"
    elif tie[0] == "kin":
        relation = "kin"
    elif own or re.match(r"(?:the\s+)?(?:said\s+)?heir\b", who, re.I):
        relation = "ward"
    elif fam["ward_name"] and names and forename_key(first) == forename_key(fam["ward_name"]) \
            and fam["key"] and surname_key(names[0]) == fam["key"].split("|")[2]:
        relation = "ward"
    elif KIN.search(who):
        relation = "kin"
    elif WIDOW.search(who):
        relation = "widow"
    elif CROWN.search(who):
        relation = "crown_servant"
    else:
        relation = "other"
    out["grantee"] = relation
    return out


# "co. Southampton", "in the county of York": the lands' county. A mainpernor's
# county ("by mainprise of John Kirkeby of the county of Hertford") is not.
LAND_WORDS = re.compile(r"\b(?:lands?|manors?|tenements|messuages?|two\s+parts|a\s+moiety|third\s+part|castles?"
                        r"|knights?\s+fees|advowsons?|purparty)\b", re.I)
NOT_THE_LANDS = re.compile(r";|mainprise|suret(?:y|ies)|for\s+whom", re.I)
COUNTY_MENTION = re.compile(r"\b(?:co\.|county\s+of|counties\s+of)\s*([A-Z][a-z]+)|\bin\s+([A-Z][a-z]+)\b")
# Read by hand, 10 November 2026: 10 of 10 matches were the clause.
INSURED = re.compile(r"from\s+heir\s+to\s+heir|successive\s+heirs|if\s+(?:the\s+said\s+)?(?:\w+\s+){0,3}(?:heir|he|she|ward)\s+"
                     r"(?:happen\s+to\s+)?die\s+(?:before|under|within|a\s+minor)|second\s+(?:nearest\s+)?heir|next\s+heir", re.I)


def county_of_lands(t: str, anchor: int) -> str:
    """The county the ward's lands lay in: one named ("co. Devon", "in Kent and Sussex")
    within 160 characters after a word for land, in the same clause, from 300 characters
    before the grant on (further back is another act). A county after a buyer's or a
    surety's name ("Thomas Wakelyn, of the county of Northampton") is no witness. Only an
    exact county: the resolver also offers "London" as Londonderry and "Lent" as Kent."""
    from etl.counties import resolve
    hits = []
    for m in COUNTY_MENTION.finditer(t, max(0, anchor - 300)):
        before = t[max(0, m.start() - 160):m.start()]
        land = [x.end() for x in LAND_WORDS.finditer(before)]
        if not land or NOT_THE_LANDS.search(before[land[-1]:]):
            continue
        county, how = resolve(m.group(1) or m.group(2))
        if county and how == "exact":
            hits.append((m.start() < anchor - 50, county))
    return next((c for early, c in hits if not early), hits[0][1] if hits else "")


def lands_yearly(t: str) -> int | None:
    """A yearly value of the lands the entry gives, in pence."""
    for m in LANDS_YEARLY.finditer(t):
        if re.search(r"marriage[^;]{0,25}$", t[max(0, m.start() - 30):m.start()], re.I):
            continue
        if m.group("after").strip() or m.group(0).lower().startswith("extended"):
            return pence(m.group("sum"))
    return None


def latin_number(text: str) -> int | None:
    """'cc.' -> 200, 'ducentas' -> 200, 'quingentis' -> 500, 'c. et l.' -> 150."""
    n, seen = 0, False
    for tok in re.split(r"\s+(?:et\s+)?", text.strip().lower()):
        tok = tok.rstrip(".")
        if not tok:
            continue
        if tok.startswith("milia"):
            n, seen = max(n, 1) * 1000, True
            continue
        v = roman(tok)
        if v is None:
            v = LATIN_WORDS.get(tok)
        if v is None:
            v = next((val for stem, val in LATIN_NUMBER.items() if tok.startswith(stem)), None)
        if v is None:
            return None
        n, seen = n + v, True
    return n if seen else None


def read_latin(t: str) -> dict:
    out = {"what": "", "terms": "not_a_sale", "pence": None, "rule": "latin-no-price", "words": "", "lang": "latin"}
    for rx, rule in ((LATIN_FINE, "latin-sum-then-maritagium"), (LATIN_FINE2, "latin-maritagium-then-sum")):
        for m in rx.finditer(t):
            n = latin_number(m.group("n"))
            if not n or re.search(r"pro\s+debitis|liberation|in\s+auxilium", m.group(0), re.I):
                continue
            unit = m.group("u").lower()
            p = n * (160 if unit.startswith("marc") else 12 if unit.startswith("solid") else 240)
            near = t[max(0, m.start() - 200):m.end() + 200]
            what = "both" if LATIN_CUSTODY.search(near) else "marriage"
            # "pro xx. libris quas percipere consuevit de feodo": in lieu of his fee.
            fee = re.search(r"feod|percipere\s+consuevit", t[m.end():m.end() + 60], re.I)
            terms = "debt" if fee else "yearly" if LATIN_YEARLY.search(t[m.start():m.end() + 80]) else "lump"
            return {**out, "what": what, "terms": terms, "pence": p, "rule": rule, "words": m.group(0)}
    # Without a price, a Latin entry is not read: read by hand, 4 of 4 such were no sale.
    return out


EMPTY = {"what": "", "terms": "not_a_sale", "pence": None, "rule": "", "words": "", "lang": "english",
         "market": "crown", "ward": "unknown", "ward_name": "", "father": "", "family_rank": "none_stated", "key": "",
         "grantee": "unknown", "grantee_name": "", "grantee_rank": "none_stated", "grantee_sex": "unknown",
         "n_grantees": 0, "grantee_basis": "", "lands_yearly": None, "yearly_pence": None, "bundle": 0, "county": "", "insured": 0,
         "vacated": 0}


# The days a sum is paid on.
FEASTS = (r"(?:easter|michaelmas|christmas|midsummer|whitsun\w*|pentecost|"
          r"trinity|martinmas|candlemas|all\s+saints|all\s+souls|purification|nativity|hilary|lammas|ascension|annunciation|lady\s+day|st\.?\s+\w+)")


def read_entry(text: str, roll: str, lang: str = "english") -> dict:
    """What was sold, on what terms, at what price, to whom, and of what family."""
    raw = " ".join(text.split())
    out = {**EMPTY, "lang": lang}
    if roll not in SALE_ROLLS:
        return {**out, "rule": "not-a-grant-roll"}
    if lang == "latin" or (lang == "mixed" and re.search(r"\bmaritag", raw, re.I)):
        return {**out, **read_latin(raw)}
    t = ocr_money(raw)
    t = SEALING_FEE.sub(lambda m: " " * len(m.group(0)), t)
    mar = first_marriage(t)
    cus, of_lands = first_custody(t)
    lic = LICENCE.search(t)
    # "because she has married without licence": a story, unless pardoned or fined.
    if lic and WITHOUT_LICENCE.match(lic.group(0)) and not re.search(r"\bpardon|\bfine\b", t[max(0, lic.start() - 300):lic.end() + 200], re.I):
        lic = None
    if not (mar or cus or lic):
        return {**out, "rule": "no-ward"}
    anchors = [m.start() for m in (mar, cus, lic) if m]
    i0 = min(anchors)
    # A second act after a warrant is not this one's: only the first act with a ward is read.
    end = ACT_END.search(t, i0)
    cut = end.end() if end else len(t)
    if cut < len(t):
        mar = mar if mar and mar.start() < cut else None
        cus, of_lands = (cus, of_lands) if cus and cus.start() < cut else (None, False)
        lic = lic if lic and lic.start() < cut else None
        anchors = [m.start() for m in (mar, cus, lic) if m]
    widows = bool(mar) and bool(WIDOWS_MARRIAGE.match(t, mar.start()))
    has_marriage = bool(mar) and not MARRIAGE_KEPT_BACK.search(t)
    has_lands = bool(cus) and of_lands and (not mar or abs(cus.start() - mar.start()) < 600)
    i1 = max(a for a in anchors if a - i0 < 600)
    a0 = max([m.start() for m in ACT_START.finditer(t, 0, i0 + 1)], default=0)
    w = t[max(a0, i0 - 300):min(i1 + 320, cut)]
    after = t[(mar.end() if mar else cus.end() if cus else lic.end()):]
    # The father is named from the first thing granted on: "the custody of the
    # lands late of John Ask esquire ... with the marriage of the heir".
    fam = family(t[i0:], t)
    out["ward"] = ward_of(t[mar.end() + 3:]) if mar else ward_of(after)
    out["lands_yearly"] = lands_yearly(t)
    out["county"] = county_of_lands(t[:i1 + 400], i0)
    out["insured"] = int(bool(INSURED.search(t)))
    out["vacated"] = int(bool(VACATED.search(t)))
    out["bundle"] = int(bool(BUNDLE.search(w)))
    # Only the grant's own words: a sale may recite the blanket grant it came from.
    if BLANKET.search(t[:250]):
        return {**out, "rule": "wards-to-come"}
    if ORDER_NOT_A_SALE.search(t[:400]) and not re.search(r"\b(?:sold|committed|granted|sale|made\s+fine)\b", t[:600], re.I):
        return {**out, "rule": "order-not-a-sale"}
    resale = RESALE.search(t, a0, max(i0, 0) + 420)
    # An escheator, the treasurer or the king's steward sells for the king ("The like of a sale
    # by him": the escheator of the act before, 1304).
    if resale and not re.search(r"escheator|treasurer|barons\s+of\s+the\s+exchequer|steward",
                                t[resale.end():resale.end() + 120], re.I):
        out["market"] = "resale"
    near_lic = t[max(0, lic.start() - 220):lic.end()] if lic else ""
    widow_lic = bool(lic) and (bool(WIDOW_LICENSEE.search(near_lic)) or bool(WIDOW.search(near_lic))
                               and not re.search(r"\b(?:son|daughter)\s+and\s+heir", near_lic, re.I))
    own = (bool(lic) and not widow_lic) or bool(re.search(
        r"\b(?:his|her)\s+own\s+marriage\b|\bfor\s+(?:his|her)\s+marriage\b|\bof\s+(?:his|her)\s+(?:own\s+)?marriage\b"
        r"|\bgranted\s+to\s+(?:the\s+said\s+)?(?:\w+\s+){0,3}?(?:his|her)\s+(?:own\s+)?marriage\b", w, re.I))
    # "the fine to be made by her for her marriage": the widow's, when her marriage is what is sold.
    out.update(grantee_of(t, i0, fam, own and not widow_lic and not widows, a0))
    out.update({k: fam[k] for k in ("ward_name", "father", "family_rank", "key")})
    if widow_lic:
        out.update({"grantee": "widow", "grantee_sex": "woman"})

    def priceable(s, x=None) -> bool:
        x = w if x is None else x
        return not NOT_A_PRICE.search(x[max(0, s.start() - 40):s.start()]) \
            and not NOT_A_PRICE_AFTER.match(x[s.end():s.end() + 30]) \
            and not re.search(r"\d\.\s*$", x[max(0, s.start() - 6):s.start()]) \
            and not re.search(r"\brelief|\bextended\b[^;]{0,70}$|to\s+the\s+amount\s+of\s*$", x[max(0, s.start() - 80):s.start()],
                              re.I) \
            and not MAINTENANCE.search(x[s.end():s.end() + 60]) \
            and not re.match(r"\s*(?:of|in)\s+(?:yearly\s+)?(?:land|lands|rent)\b", x[s.end():s.end() + 25], re.I)

    def cued(s, x=None) -> bool:
        x = w if x is None else x
        return bool(PRICE_CUE.search(x[max(0, s.start() - 40):s.start()])
                    or re.match(r"\s*(?:paid|to\s+be\s+paid|in\s+hand|payable)", x[s.end():s.end() + 20], re.I))

    def is_yearly(s) -> bool:
        before = w[max(0, s.start() - 80):s.start()]
        # "rendering yearly at the Exchequer 8 marks 12s. for the said wardship": yearly, whatever follows.
        if re.search(r"\b(?:pay|paying|render(?:ing)?)\s+(?:\w+\s+){0,2}?(?:yearly|annually|every\s+year)\b[^;]{0,40}$", before, re.I):
            return True
        # "80 marks ... in instalments of 10 marks a year", "rendering the said 40l.": a price, not a farm.
        if ONCE.match(w[s.end():s.end() + 40]) or re.search(r"render(?:ing)?\s+the\s+said\s*$", before, re.I) \
                or OVER_YEARS.match(w[s.end():s.end() + 60]) \
                or re.search(r"instal?ments?|in\s+parcels|by\s+(?:equal\s+)?portions\s+of\b", w[s.end():s.end() + 60], re.I):
            return False
        if YEARLY.search(w[s.end():s.end() + 70]) or re.search(r"from\s+year\s+to\s+year|and\s+so\s+yearly",
                                                               w[s.end():s.end() + 130], re.I):
            return True
        if re.search(r"(?:yearly\s+(?:farm|ferm|rent|render)|farm|ferm)\s+(?:at\s+the\s+exchequer\s+)?of\s*$"
                     r"|at\s+the\s+yearly\s+rent\b[^;]{0,40}$", before, re.I):
            return True
        # "subject to the yearly payment for the manor of Brunne of ... and for that of Depyng of 306l.".
        # Not "yearly value": that is the lands' extent ("not exceed the yearly value of 27l. ... he shall pay 100l.").
        if re.search(r"\byearly\s+(?:payment|rent|farm|ferm|render)\b[^;]{0,120}$", w[max(0, s.start() - 150):s.start()], re.I):
            return True
        # Paid once on named days, with no "yearly" either side: "rendering 200 marks, viz. 100 marks
        # at Easter next", "rendering 100l. in moieties on the morrow of All Souls next".
        later = w[s.end():s.end() + 140]
        if not YEARLY.search(before) and not YEARLY.search(later) and (
                re.match(rf"[^;]{{0,25}}?\b(?:viz\.?|to\s+wit|that\s+is\s+to\s+say)\b[^;]{{0,80}}?\b(?:{FEASTS}|in\s+hand)\b",
                         later, re.I)
                or re.match(rf"[^;]{{0,90}}?\b{FEASTS}\b[^;.]{{0,30}}?\b(?:next|following)\b", later, re.I)
                or re.match(r"\W{0,3}in\s+hand\b", later, re.I)):
            return False
        return bool(re.search(r"\brender(?:ing)?\b[^;]{0,70}$", before, re.I)) \
            and not re.search(r"\b(?:only|once|in\s+all)\b", before[-30:], re.I)

    sums = [s for s in SUM.finditer(w) if priceable(s)]
    farm = next((s for s in sums if is_yearly(s) and cued(s)), None)
    out["yearly_pence"] = pence(farm.group(0)) if farm else None

    def done(what, terms, p, rule, words):
        if words and words not in raw:
            rule += "+ocr"
        if widows and what == "marriage":
            what = "widow_marriage"
        elif widows and what in ("both", "wardship"):
            out["bundle"] = 1
        # "for a fine of 4 mark": the scan reads ½ as 4 (counted in scripts/confirmation_prices.py).
        if p == 640 and re.search(r"\b4\s+mark\b(?!s)", words or "", re.I):
            p, rule = 80, rule + "+half-mark"
        if terms in ("lump", "debt", "penalty") and p and p < FLOOR_PENCE:
            terms, p, rule = "no_figure", None, rule + "+below-floor"
        # Confirming another's sale, "By fine of 10s. paid in the hanaper" is the fee for the letters.
        if terms == "lump" and out["market"] == "resale" and re.search(r"\bby\s+fine\s+of|\bhanaper", words or "", re.I):
            terms, p, rule = "no_figure", None, rule + "+confirmation-fee"
        market = out["market"]
        at = t.find(words) if words else -1
        paid = t[at:at + len(words) + 60] if at >= 0 else words or ""
        if market == "resale" and re.search(r"to\s+the\s+king|(?:at|into|in)\s+the\s+(?:exchequer|wardrobe|chamber|receipt)",
                                            paid, re.I):
            market = "crown"
        # "Pardon, for 200 marks paid in the hanaper ... of her trespass in marrying": a penalty.
        if terms == "lump" and re.match(r"\W*Pardon\b", t) and re.search(r"trespass\s+in\s+marrying", t[:600], re.I):
            terms, rule = "penalty", rule + "+pardon"
        return {**out, "market": market, "what": what, "terms": terms, "pence": p, "rule": rule, "words": words}

    if NOT_A_SALE.search(w) and not has_lands and not lic:
        return {**out, "rule": "free-marriage-or-dowry"}
    # 1. a licence: a widow's own remarriage, or an heir's own marriage.
    if lic:
        lw = t[max(0, lic.start() - 260):lic.end() + 200]
        s = next((s for s in SUM.finditer(lw) if priceable(s, lw) and cued(s, lw)), None)
        what = "widow_licence" if widow_lic else "marriage"
        if s:
            penalty = WITHOUT_LICENCE.search(lic.group(0))
            return done(what, "penalty" if penalty else "lump", total(lw, s.group(0), s.end()),
                        "married-without-licence" if penalty else "licence-to-marry", lw[max(0, s.start() - 80):s.end() + 40])
        if widow_lic or not (mar or cus):
            return done(what, "no_figure", None, "licence-no-sum", "")
    # Part a royal debt set off, part cash: the price is both.
    dc = DEBT_AND_CASH.search(w)
    thing = "both" if has_marriage and has_lands else "marriage" if has_marriage else "wardship" if has_lands else ""
    if dc and thing:
        return done(thing, "lump", (pence(dc.group("a")) or 0) + (pence(dc.group("b")) or 0), "debt-and-cash", dc.group(0))
    # 2. a sum the words give to the marriage alone.
    # "paying nothing for the marriage": the marriage is free, and a price beside it is an earlier grant's.
    free_marriage = bool(re.search(r"\bpaying\s+nothing\s+for\s+the\s+marriage", t, re.I))
    if has_marriage and not free_marriage:
        hit = marriage_price(w, custody=CUSTODY_WIDE)
        if hit and not GIVEN_TO.search(hit["words"]):
            # "the custody of the lands ... together with her marriage, paying for the same 4l.": both.
            thing = "both" if hit["rule"] == "for-the-same" and has_lands else "marriage"
            return done(thing, "debt" if hit["kind"] == "marriage_valued" else "lump", hit["pence"],
                        hit["rule"], hit["words"])
    what = "both" if has_marriage and has_lands else "marriage" if has_marriage else "wardship" if has_lands else ""
    if not what:
        return {**out, "rule": "no-ward-sold"}
    # 3. a sum said to be the custody's and the marriage's together.
    m = BOTH_SUM.search(w)
    if m and has_marriage and not free_marriage:
        g = "sum" if m.group("sum") else "sum2"
        yearly = YEARLY.search(w[m.end(g):m.end(g) + 130]) and not ONCE.match(w[m.end(g):m.end(g) + 40])
        return done("both", "yearly" if yearly else "lump", total(w, m.group(g), m.end(g)),
                    "for-custody-and-marriage", m.group(0))
    # 4. the sum in the grant's own formula: "for a fine of 120 marks ... of the custody".
    if has_lands:
        for m in CUSTODY_PRICE.finditer(w):
            g = "sum" if m.group("sum") else "sum2"
            gap = m.group("gap") or m.group("gap2") or ""
            s = SUM.match(w, m.start(g))
            if s and priceable(s) and not is_yearly(s) and ";" not in gap:
                return done(what, "lump", total(w, s.group(0), s.end()), "sum-in-the-custody-grant", m.group(0))
    # 5. granted in payment of what the king owed, at a value.
    valued = VALUED.search(w)
    if valued:
        thing = valued.group(0).lower()
        return done("marriage" if thing.startswith("marriage") else what, "debt", pence(valued.group("sum")),
                    "valued-at", valued.group(0))
    # "Grant to Walter de Teye, in place of 277l. 17s. 5d. in which the king is bound to him".
    m = re.search(rf"\bin\s+(?:place|lieu)\s+of\s+(?P<sum>{_SUM})", w, re.I)
    if m and DEBT.search(w[m.end():m.end() + 80]):
        return done(what, "debt", pence(m.group("sum")), "in-place-of-a-debt", m.group(0))
    debt = DEBT.search(w)
    if debt:
        if PART_DEBT.search(debt.group(0)):
            return done(what, "debt", None, "in-part-payment-of-a-debt", w[debt.start():debt.start() + 120])
        s = next((s for s in SUM.finditer(w, debt.start(), debt.start() + 260) if priceable(s) and not is_yearly(s)), None)
        if s:
            return done(what, "debt", pence(s.group(0)), "in-payment-of-a-debt", w[debt.start():s.end() + 10])
    # 6. the first other sum a price word leads into, a farm or a price.
    s = next((s for s in sums if cued(s) and (is_yearly(s) or (pence(s.group(0)) or 0) >= 24)), None)
    if s:
        if is_yearly(s):
            return done(what, "yearly", pence(s.group(0)), "sum-yearly", w[max(0, s.start() - 60):s.end() + 60])
        rule = ("sum-with-custody" if has_lands else "sum-in-the-grant") + ("+extent" if ANSWER_EXTENT.search(w) else "")
        return done(what, "lump", total(w, s.group(0), s.end()), rule, w[max(0, s.start() - 60):s.end() + 20])
    if YEARLY_NO_FIGURE.search(w):
        return done(what, "yearly", None, "farm-no-figure", YEARLY_NO_FIGURE.search(w).group(0))
    if GRACE.search(w):
        return done(what, "gift", None, "grace-no-sum", GRACE.search(w).group(0))
    if SALE.search(w):
        return done(what, "no_figure", None, "sale-no-sum", "")
    return {**out, "rule": "no-sale-word"}


def kind_of(r: dict) -> str:
    """The first reader's six kinds, from what and terms."""
    if not r["what"] or r["terms"] == "not_a_sale":
        return "not_a_sale"
    if r["what"] in ("widow_licence", "widow_marriage"):
        return r["what"]
    if r["terms"] == "penalty":
        return "penalty"
    if r["terms"] == "yearly":
        return "yearly_render"
    if r["terms"] in ("no_figure", "gift"):
        return "no_figure"
    if r["terms"] == "debt":
        return "marriage_valued" if r["what"] == "marriage" else "valued"
    return {"marriage": "marriage", "both": "wardship_and_marriage", "wardship": "wardship"}.get(r["what"], "not_a_sale")


# A buyer: "Hugh le Despenser, the younger" -> "hugh|dspnsr"; "W. bishop of Carlisle" -> "bishop of carlisle".
# The scan's spellings of one name share a skeleton; a description ("Elizabeth late the wife of ...") is no name.
BUYER_DESCRIBED = re.compile(r"\b(?:late|wife|widow|son|daughter|said|heirs?|executors|assigns?|mainpernors)\b", re.I)
BUYER_SEE = re.compile(r"(?:\b([A-Z])[a-z]*\.?,?\s+)?(?:the\s+)?\b(bishop|archbishop|abbot|prior|earl|duke|countess|queen|prince)"
                       r"\s+of\s+([A-Z][a-z]+)")


def buyer_key(name: str) -> str:
    """One holder of a see, not the see: 'W. bishop of Worcester' (1312) and 'A. bishop of Worcester' (1331)
    are two buyers."""
    see = BUYER_SEE.search(name or "")
    if see:
        return f"{(see.group(1) or '').lower()}|{see.group(2).lower()} of {see.group(3).lower()}"
    first = re.split(r",|\band\b|\bor\b|\bfor\b|\bby\b", name or "")[0]
    first = re.sub(r"\b(?:the|king'?s?|king’s|queen'?s|knight|chivaler|esquire|clerk|master|sir|brother|dame)\b", " ", first,
                   flags=re.I)
    words = [w for w in re.sub(r"[^A-Za-z ]", " ", first).split() if w[:1].isupper()]
    if len(words) < 2 or BUYER_DESCRIBED.search(first):
        return ""
    return words[0].lower() + "|" + skeleton(words[-1])


def in_series(r: dict) -> bool:
    """A price the series counts: one sum paid for one ward's marriage or lands,
    dated, in English (the Latin reader is too thin yet), not a bundle of wards,
    sold by the crown, not resold, and not a copy vacated because enrolled again."""
    return (r["terms"] == "lump" and bool(r["marks"]) and bool(r["year"]) and r["what"] in ("marriage", "both", "wardship")
            and r["lang"] != "latin" and not int(r["bundle"] or 0) and r.get("market", "crown") != "resale"
            and not int(r.get("vacated") or 0))


def rows(conn) -> list:
    """The first search, kept for the first 50 hands."""
    return conn.execute(
        "SELECT e.year, e.slug, e.entry_text, rt.code FROM entries_fts f JOIN entries e ON e.id = f.rowid"
        " JOIN roll_types rt ON rt.id = e.roll_type_id"
        " WHERE entries_fts MATCH ? AND e.is_canonical = 1", (QUERY,)).fetchall()


def rows_wide(conn, found: dict | None = None) -> list:
    """Every canonical entry any of QUERIES finds, once, with its volume's years.
    `found` gets how many each search finds, for the page to say."""
    ids: set[int] = set()
    for q in QUERIES:
        hit = {r[0] for r in conn.execute(
            "SELECT e.id FROM entries_fts f JOIN entries e ON e.id = f.rowid"
            " WHERE entries_fts MATCH ? AND e.is_canonical = 1", (q,))}
        if found is not None:
            found[q] = len(hit)
        ids |= hit
    out, ids_l = [], sorted(ids)
    for k in range(0, len(ids_l), 900):
        chunk = ids_l[k:k + 900]
        out += conn.execute(
            "SELECT e.id, e.year, e.slug, e.entry_text, rt.code, COALESCE(v.language, 'english'),"
            " v.date_range_start, v.date_range_end FROM entries e JOIN roll_types rt ON rt.id = e.roll_type_id"
            f" LEFT JOIN volumes v ON v.id = e.volume_id WHERE e.id IN ({','.join('?' * len(chunk))})", chunk).fetchall()
    return out


def year_of(y, start, end) -> tuple:
    """The entry's year, else the middle of a volume of twelve years or fewer."""
    if y:
        return int(y), "entry"
    try:
        a, b = int(str(start)[:4]), int(str(end)[:4])
    except (TypeError, ValueError):
        return None, ""
    return ((a + b) // 2, "volume") if 0 <= b - a <= 12 else (None, "")


GROUP = {"marriage": "m", "both": "m", "wardship": "w", "widow_licence": "l", "widow_marriage": "v"}
# (second scan, first scan) of one printed volume, by slug fragment.
SAME_BOOK = (("ia_iowa_h3v3", "ia_patentrollsreig01lytegoog"),)
ROLL_ORDER = {"fine": 0, "patent": 1, "close": 2, "charter": 3}


def collapse(out: list) -> None:
    """One sale enrolled on several rolls is one sale, counted once.

    Two priced rows are one sale when they give the same sum, within three
    years, for the same thing (the marriage, alone or with the lands, or the
    lands alone), and either name the same father's surname (its skeleton, or
    his title's place) or, lacking one, the same grantee's surname or the
    same words. Not when both name the ward and the names differ: two sisters
    sold apart. A row with no figure joins the nearest sale of that father
    within three years. The row counted is a priced one, the Fine Roll's first."""
    rows = [r for r in out if r["what"]]
    up = list(range(len(rows)))

    def find(i):
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i

    def join(i, j):
        up[find(i)] = find(j)

    def parts(r):
        k = (r["key"] or "||").split("|")
        return k[0], k[1], k[2]

    def grantee_sur(r):
        name = re.sub(r"^(?:the\s+king'?\s?s\s+\w+,?\s+)", "", r["grantee_name"] or "", flags=re.I)
        first = [w for w in name.split(",")[0].split() if w[:1].isupper()]
        return skeleton(first[-1]) if len(first) > 1 else ""

    buckets = collections.defaultdict(list)
    for i, r in enumerate(rows):
        # A widow's licence is never a ward's sale; the rest may be read as the
        # lands on one roll and the lands and marriage on another (Langeford, 1283).
        g = {"widow_licence": "l", "widow_marriage": "v"}.get(r["what"], "s")
        ward, _fore, sur = parts(r)
        if r["pence"]:
            if sur:
                buckets[("s", sur, r["pence"], g)].append(i)
            # One buyer, one large sum, within three years: one sale, however the
            # father was read (Monthermer's 6,000 marks, 1311, Fine and Close Rolls).
            if grantee_sur(r) and (not sur or r["pence"] >= 160_000):
                buckets[("g", grantee_sur(r), r["pence"], g)].append(i)
            # One buyer and one sum, the father's name a letter apart in the scan: one sale
            # (Cramniavill and Crammavill, Passelewe 1233; Muschaump and Muschaunp, 1281).
            if grantee_sur(r) and sur:
                buckets[("f", grantee_sur(r), r["pence"], g)].append(i)
            words = " ".join((r["words"] or "").lower().split())
            if len(words) > 40:
                buckets[("w", words, g)].append(i)
    for bucket, idx in buckets.items():
        idx.sort(key=lambda i: rows[i]["year"] or 0)
        for a in range(len(idx)):
            for b in range(a + 1, len(idx)):
                ra, rb = rows[idx[a]], rows[idx[b]]
                if abs((rb["year"] or 0) - (ra["year"] or 0)) > 3:
                    break
                fa, fb = parts(ra)[2], parts(rb)[2]
                if bucket[0] == "f" and not (fa == fb or edit1(fa, fb)):
                    continue
                wa, wb = parts(ra)[0], parts(rb)[0]
                # Two buyers at one price, a year apart, are two sales (Benetleye, 1280 and 1281).
                ga, gb = grantee_sur(ra), grantee_sur(rb)
                # "John Biron" and "John Byrun" (1283) are one buyer.
                if not (wa and wb and wa != wb) and not (ga and gb and ga != gb and not edit1(ga, gb)):
                    join(idx[a], idx[b])
    # Two scans of one book, not yet marked in the corpus (CPR 1232-1247, Iowa's and Google's): a sale
    # the second gives at the first's price within a year is the first's (4 of the second's 9, 2026-11-11).
    for second, first in SAME_BOOK:
        firsts = [j for j, r in enumerate(rows) if first in r["slug"] and r["pence"]]
        for i, r in enumerate(rows):
            if second in r["slug"] and r["pence"]:
                for j in firsts:
                    rj = rows[j]
                    if rj["pence"] == r["pence"] and abs((rj["year"] or 0) - (r["year"] or 0)) <= 1 \
                            and GROUP.get(rj["what"]) == GROUP.get(r["what"]) \
                            and not (parts(r)[0] and parts(rj)[0] and parts(r)[0] != parts(rj)[0]):
                        join(i, j)
                        break
    priced_by_sur = collections.defaultdict(list)
    for i, r in enumerate(rows):
        if r["pence"] and parts(r)[2]:
            priced_by_sur[(parts(r)[2], GROUP.get(r["what"], "?"))].append(i)
    loose = collections.defaultdict(list)
    for i, r in enumerate(rows):
        if r["pence"]:
            continue
        ward, fore, sur = parts(r)
        if not sur:
            continue
        g = GROUP.get(r["what"], "?")
        near = [j for j in priced_by_sur.get((sur, g), [])
                if abs((rows[j]["year"] or 0) - (r["year"] or 0)) <= 3
                and not (ward and parts(rows[j])[0] and ward != parts(rows[j])[0])]
        if near:
            join(i, min(near, key=lambda j: abs((rows[j]["year"] or 0) - (r["year"] or 0))))
        else:
            loose[(fore, sur, ward, g)].append(i)
    for idx in loose.values():
        idx.sort(key=lambda i: rows[i]["year"] or 0)
        for a, b in zip(idx, idx[1:]):
            if abs((rows[b]["year"] or 0) - (rows[a]["year"] or 0)) <= 3:
                join(a, b)
    deals = collections.defaultdict(list)
    for i, r in enumerate(rows):
        deals[find(i)].append(r)
    # A sale is named by the entry it is counted by: numbered in order of year, one entry newly dated renamed every
    # sale after it (10 December 2026: 5,871 of 5,910 rows for 3 that moved).
    fullest = {"both": 0, "marriage": 1, "wardship": 2}
    for d in deals.values():
        lead = min(d, key=lambda r: (int(r.get("vacated") or 0), not r["pence"], r["market"] != "crown", fullest.get(r["what"], 3),
                                     ROLL_ORDER.get(r["roll"], 9), r["year"] or 0))
        prices = {r["pence"] for r in d if r["pence"]}
        for r in d:
            r.update({"sale": lead["slug"], "copies": len(d), "counted": int(r is lead),
                      "prices_agree": "no" if len(prices) > 1 and r is lead else ""})
    for r in out:
        for k, v in (("sale", ""), ("copies", 0), ("counted", 0), ("prices_agree", "")):
            r.setdefault(k, v)


def load_series() -> dict:
    """{year: (price index, earnings in pounds)}, each the mean of the years
    within five either side that the series has: a harvest year is noise."""
    if not os.path.exists(SERIES):
        return {}
    raw = {}
    with open(SERIES, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            raw[int(r["year"])] = (float(r["cpi"]), float(r["earnings"]))
    out = {}
    for y in range(min(raw), max(raw) + 1):
        near = [raw[x] for x in range(y - 5, y + 6) if x in raw]
        if near:
            out[y] = (statistics.fmean(a for a, _ in near), statistics.fmean(b for _, b in near))
    return out


def fetch_series() -> None:
    from etl.net import curl_text
    body = curl_text(SERIES_URL, timeout=60, retries=2) or ""
    found = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.S):
        cells = [html.unescape(re.sub(r"<[^>]+>", "", c)).strip().replace(",", "")
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if len(cells) >= 3 and re.fullmatch(r"\d{4}", cells[0]) and all(re.fullmatch(r"[\d.]+", c) for c in cells[1:3]):
            found.append((int(cells[0]), float(cells[1]), float(cells[2])))
    if len(found) < 250:
        sys.exit(f"MeasuringWorth gave {len(found)} years; expected 312 (1209-1520). Nothing written.")
    os.makedirs(os.path.dirname(SERIES), exist_ok=True)
    with open(SERIES, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["year", "cpi", "earnings"])
        w.writerows(found)
    print(f"{len(found)} years -> {os.path.relpath(SERIES, ROOT)}  ({SERIES_CREDIT})")


# The 50 read by hand on 9 November 2026, by their place in the seeded sample.
# First read in 360-character excerpts; two corrected on reading the whole
# entry: #16 has no figure ("as much as may be agreed"), and #42 pays "50 marks
# for the marriage" after the excerpt ended.
HAND = {**{i: "marriage" for i in (1, 2, 4, 9, 17, 21, 22, 27, 36, 42, 43, 46, 49)},
        **{i: "wardship_and_marriage" for i in (15, 26, 37, 40, 44, 47)},
        **{i: "yearly_render" for i in (10, 32, 33, 39, 45)},
        **{i: "no_figure" for i in (5, 11, 12, 16, 18, 19, 23, 24, 28, 31, 35, 38, 41, 48, 50)},
        **{i: "not_a_sale" for i in (3, 6, 7, 8, 13, 14, 20, 25, 29, 30, 34)}}


# Read whole by hand on 10 November 2026: a seeded draw (20261110) from each kind
# the wider reader gives, the ones it calls no figure, and the ones it throws
# out. (what, terms, marks, grantee); "" for not a ward's sale, None where the
# entry does not say or the scan is too broken to say. Skipped: 6 cut off
# before the price, or a mix of debt and cash.
HAND2 = {
    "patent-ia_calendarpatentr05offigoog-03789": ("marriage", "lump", 20, "other"),
    "fine-ia_calendaroffinero02greauoft-03372": ("marriage", "lump", 30, "crown_servant"),
    "fine-ia_calendaroffiner07greauoft-01788": ("marriage", "lump", 80, "other"),
    "patent-ia_calendarpatentr01blacgoog-00866": ("marriage", "lump", 500, "other"),
    "patent-ia_calendarpatentr02blacgoog-01875": ("marriage", "lump", 50, "other"),
    "patent-ia_iowa_r2v6-02448": ("marriage", "lump", 500, "other"),
    "fine-ia_CalendarOfFineRolls_Vol6_1347-1356-03018": ("marriage", "lump", 30, "crown_servant"),
    "patent-ia_calendarpatentr02offigoog-03434": ("both", "lump", 6, "other"),
    "fine-ia_calendaroffinero03greauoft-00287": ("both", "lump", 9, "other"),
    "patent-ia_calendarpatentr00britgoog-00956": ("both", "lump", 60, "other"),
    "patent-ia_calendarofpatent02grea-02079": ("both", "lump", 11, "mother"),
    "patent-ia_calendarpatentr02offigoog-02596": ("both", "lump", 15, "crown_servant"),
    "fine-ia_calendaroffine15greauoft-01148": ("both", "lump", 60, "other"),
    "fine-ia_calendaroffiner07greauoft-00026": ("both", "lump", 30, "crown_servant"),
    "patent-ia_calendarpatentr01blacgoog-01859": ("both", "lump", 882.5, "other"),
    "fine-ia_calendaroffinero02greauoft-01670": ("wardship", "lump", 100, "other"),
    "fine-ia_calendaroffinero05lond-02640": ("wardship", "lump", 1300, "other"),
    "close-ia_calendarofcloser03grea-00684": ("wardship", "debt", 130.45, None),
    "patent-ia_iowa_e3v15-02892": ("wardship", "lump", 80, "other"),
    "close-ia_cu31924091767917-02864": ("wardship", "yearly", 12.97, "other"),
    "fine-ia_calendaroffiner07greauoft-02330": ("wardship", "yearly", 0.45, "mother"),
    "fine-ia_calendaroffinero04greauoft-02073": ("wardship", "yearly", 226.03, "other"),
    "fine-ia_calendaroffinero13greauoft-00159": ("both", "yearly", 9.5, None),
    "patent-ia_iowa_h4v4-02774": ("wardship", "yearly", 179.78, "widow"),
    "patent-ia_calendarpatentr08offigoog-05467": ("", None, None, None),
    "patent-ia_calendarpatentr00britgoog-02895": ("both", "debt", None, "royal"),
    "patent-ia_calendarpatentr00offigoog-01284": ("both", "no_figure", None, "crown_servant"),
    "fine-ia_calendaroffinero02greauoft-02226": ("widow_licence", "lump", 20, "widow"),
    "patent-ia_calendarpatentr16offigoog-05345": ("", None, None, None),
    "patent-ia_calendarpatentr00offigoog-02658": ("widow_licence", "no_figure", None, "widow"),
    "patent-ia_calendarofpatent16grea-01794": ("widow_licence", "no_figure", None, "widow"),
    "patent-ia_calendarofpaten04grea-03263": ("widow_licence", "no_figure", None, "widow"),
    "close-ia_rotuli-litterarum-clausarum-vol-2-01488": ("", None, None, None),
    "close-ia_closerollsofreig05grea-03492": ("both", "debt", 30, None),
    "close-ia_closerollsreign00stamgoog-02156": ("marriage", "lump", 750, None),
    "patent-ia_patentrollsreig03lytegoog-02362": ("", None, None, None),
    "patent-ia_patentrollsreig00sirgoog-02244": ("", None, None, None),
    "fine-ia_calendaroffinero11greauoft-00745": ("both", "yearly", None, "other"),
    "close-ia_calendarofcloser04grea-01693": ("", None, None, None),
    "patent-ia_calendarofpatent16grea-02668": ("both", "no_figure", None, "crown_servant"),
    "patent-ia_calendarpatentr14offigoog-01300": ("both", "no_figure", None, "other"),
    "patent-ia_iowa_e3v11-00957": ("", None, None, None),
    "close-ia_calendarclosero06offigoog-00267": ("", None, None, None),
    "close-ia_calendarofclose02grea-00130": ("", None, None, None),
    "patent-ia_iowa_e3v11-01683": ("", None, None, None),
    "close-ia_cu31924091767925-00623": ("", None, None, None),
    "patent-ia_calendarpatentr02blacgoog-01515": ("marriage", "lump", 8000, "ward"),
    "fine-ia_calendaroffiner07greauoft-00334": ("marriage", "lump", 200, "ward"),
}


# Held out: drawn (seed 20261111) from the series and the no-figure rows AFTER the
# rules were fitted to HAND2, and read whole. Before the fixes they then prompted,
# the reader had the deal right in 25 of 30 series rows, the price in 26, and the
# grantee in 15 of 27. Skipped: 6 cut off before the price or the marriage.
HELD_OUT = {
    "patent-ia_calendarpatentr06offigoog-03312": ("both", "lump", 800, "other"),
    "patent-ia_calendarpatentr12offigoog-01282": ("both", "lump", 100, "other"),
    "fine-ia_calendaroffinero03greauoft-00284": ("both", "lump", 30, "other"),
    "patent-ia_calendarpatentr05offigoog-02119": ("both", "lump", 150, None),
    "patent-ia_calendarpatentr03blacgoog-04137": ("marriage", "lump", 8, "other"),
    "close-ia_calendarclosero06offigoog-01667": ("marriage", "lump", 750, "other"),
    "patent-ia_calendarpatentr01blacgoog-00290": ("both", "lump", 100, "other"),
    "patent-ia_calendarpatentr02offigoog-04250": ("both", "lump", 600, "other"),
    "patent-ia_calendarofpatent00grea-00447": ("both", "lump", 30, "crown_servant"),
    "fine-ia_calendaroffiner07greauoft-02581": ("", None, None, None),
    "patent-ia_calendarpatentr07offigoog-04331": ("both", "lump", 20, "other"),
    "patent-ia_calendarpatentr00offigoog-04058": ("both", "lump", 15, "other"),
    "fine-ia_calendaroffinero01lond-00722": ("marriage", "lump", 15, "other"),
    "patent-ia_patentrollsreig00offigoog-02106": ("both", "no_figure", None, "other"),
    "patent-ia_calendarpatentr06offigoog-04549": ("both", "no_figure", None, "mother"),
    "close-ia_cu31924091767933-02178": ("marriage", "lump", 400, "other"),
    "fine-ia_calendaroffinero01lond-02724": ("both", "lump", 30, "other"),
    "fine-ia_calendaroffinero03greauoft-02350": ("marriage", "lump", 30, "other"),
    "fine-ia_calendaroffinero04greauoft-03363": ("marriage", "lump", 200, "other"),
    "close-ia_calendarofcloser02grea-01450": ("marriage", "lump", 2000, "other"),
    "patent-ia_calendarpatentr04blacgoog-00058": ("both", "lump", 150, "other"),
    "patent-ia_calendarofpatent06grea-03557": ("marriage", "lump", 80, "ward"),
    "fine-ia_calendaroffinero03greauoft-01141": ("both", "lump", 40, "crown_servant"),
    "fine-ia_calendaroffiner07greauoft-01711": ("marriage", "lump", 40, "crown_servant"),
    "fine-ia_calendaroffinero02greauoft-01111": ("wardship", "lump", 1200, "other"),
    "patent-ia_calendarpatentr07offigoog-01651": ("", None, None, None),
    "patent-ia_calendarpatentr04blacgoog-01003": ("marriage", "gift", None, "ward"),
    "patent-ia_calendarpatentr00offigoog-04193": ("marriage", "debt", 416.81, "other"),
    "patent-ia_patentrollsreig00offigoog-05239": ("both", "no_figure", None, "royal"),
    "patent-ia_patentrollsreig01lytegoog-04361": ("both", "no_figure", None, "other"),
    "close-ia_calendarofcloser11grea-00273": ("", None, None, None),
    "fine-ia_calendaroffinero11greauoft-00306": ("wardship", "yearly", 90, "other"),
}


def check2(conn, hand=None, label="HAND2") -> None:
    """The wider reader against a hand set: the deal (what, terms, price), the grantee, and the negatives."""
    deal = grantee = neg = 0
    deal_n = grantee_n = neg_n = 0
    for slug, (what, terms, marks, who) in (hand or HAND2).items():
        row = conn.execute("SELECT e.entry_text, rt.code, COALESCE(v.language, 'english') FROM entries e"
                           " JOIN roll_types rt ON rt.id = e.roll_type_id LEFT JOIN volumes v ON v.id = e.volume_id"
                           " WHERE e.slug = ?", (slug,)).fetchone()
        r = read_entry(*row)
        got = round(r["pence"] / 160, 2) if r["pence"] else None
        if not what:
            neg_n += 1
            ok = not r["what"] or r["terms"] == "not_a_sale"
            neg += ok
        else:
            deal_n += 1
            ok = r["what"] == what and r["terms"] == terms and (
                marks is None and got is None or marks is not None and got is not None and abs(got - marks) <= 0.01 * marks + 0.01)
            deal += ok
            if who:
                grantee_n += 1
                grantee += r["grantee"] == who
        if not ok or (what and who and r["grantee"] != who):
            print(f"  {slug}: hand {what or 'not a sale'} {terms} {marks} {who} | reader {r['what']} {r['terms']} {got}"
                  f" {r['grantee']} ({r['rule']})")
    print(f"wider reader on {label}: deal {deal} of {deal_n}, grantee {grantee} of {grantee_n}, not a sale {neg} of {neg_n}")


def check(conn) -> None:
    random.seed(20261109)
    sample = random.sample([tuple(r) for r in rows(conn)], 50)
    kinds = ["marriage", "wardship_and_marriage", "yearly_render", "no_figure", "not_a_sale"]
    for label, reader in (("first reader", lambda text, roll: read_v1(text, roll)["kind"]),
                          ("wider reader", lambda text, roll: kind_of(read_entry(text, roll)))):
        confusion = collections.Counter()
        for k, (y, slug, text, roll) in enumerate(sample, 1):
            got = reader(text, roll)
            confusion[(HAND[k], got if got in kinds + ["wardship"] else "not_a_sale")] += 1
        print(f"{label}: hand \\ reader " + " ".join(f"{k[:9]:>9s}" for k in kinds + ["wardship"]))
        for h in kinds:
            print(f"  {h:18s} " + " ".join(f"{confusion[(h, r)]:9d}" for r in kinds + ["wardship"]))
        said = sum(confusion[(h, "marriage")] for h in kinds)
        right = confusion[("marriage", "marriage")]
        print(f"  reader says marriage {said}, right {right}; hand says marriage 13, found {right}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--fetch-series", action="store_true")
    args = ap.parse_args()
    if args.fetch_series:
        fetch_series()
        return
    if not args.db:
        ap.error("--db is required")
    conn = connect(args.db, readonly=True)
    if args.check:
        check(conn)
        check2(conn)
        check2(conn, HELD_OUT, "HELD_OUT")
        return
    series = load_series()
    base = series.get(BASE_YEAR)
    out, by_query = [], {}
    for eid, y, slug, text, roll, lang, vs, ve in rows_wide(conn, by_query):
        r = read_entry(as_printed(slug, text), roll, lang)
        year, year_is = year_of(y, vs, ve)
        out.append({**r, "slug": slug, "year": year, "year_is": year_is, "roll": roll})
    found = len(out)
    with open(SUMMARY, "w", encoding="utf-8") as fh:
        json.dump({"found": found, "first_search": by_query[QUERY], "by_query": by_query}, fh, indent=1)
        fh.write("\n")
    out = [r for r in out if r["what"] or r["rule"] == "free-marriage-or-dowry"]
    collapse(out)
    for r in out:
        p = r["pence"]
        s = series.get(r["year"]) if r["year"] else None
        r.update({"marks": round(p / 160, 2) if p else "", "kind": kind_of(r),
                  "lands_yearly_marks": round(r["lands_yearly"] / 160, 2) if r["lands_yearly"] else "",
                  "yearly_marks": round(r["yearly_pence"] / 160, 2) if r["yearly_pence"] and r["terms"] != "yearly" else "",
                  "marks_1300": round(p / 160 * base[0] / s[0], 1) if p and s and base else "",
                  "worker_years": round(p / 240 / s[1], 2) if p and s else ""})
    out.sort(key=lambda r: (r["year"] or 0, r["slug"]))
    cols = ["slug", "year", "year_is", "roll", "lang", "what", "terms", "marks", "yearly_marks", "kind", "market", "bundle",
            "sale", "copies", "counted", "prices_agree", "ward", "ward_name", "father", "key", "family_rank", "grantee",
            "grantee_name", "grantee_rank", "grantee_sex", "n_grantees", "grantee_basis", "county", "insured", "vacated", "lands_yearly_marks", "marks_1300",
            "worker_years",
            "rule", "words"]
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        for r in out:
            w.writerow({**r, "words": " ".join((r["words"] or "").split())[:160]})
    print(f"{found} entries found, {len(out)} written -> {os.path.relpath(OUT, ROOT)}"
          + ("" if series else "  (no series: run --fetch-series)"))
    print("  what x terms:", dict(collections.Counter((r["what"], r["terms"]) for r in out).most_common()))
    priced = [r for r in out if in_series(r)]
    sold = [r for r in priced if r["counted"]]
    print(f"  lump-sum prices: {len(priced)} rows, {len(sold)} once a sale enrolled twice is counted once")
    for what in ("marriage", "both", "wardship"):
        for lo in range(1200, 1500, 50):
            v = [r["marks"] for r in sold if r["what"] == what and lo <= r["year"] < lo + 50]
            if v:
                print(f"  {what:9s} {lo}-{lo + 49} n={len(v):3d} median {statistics.median(v):7.1f} marks")


if __name__ == "__main__":
    main()
