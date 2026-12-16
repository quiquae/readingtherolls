#!/usr/bin/env python3
"""Prices in the Patent Rolls: every priced act in the calendars, both ways, sorted by kind.

The owner, 11 November 2026: "i want to make this a massive project generally:
called prices in the patent rolls", "like a publication", "let's look at price
data on EVERYTHING", "king giving money to stuff? other kinds of grants?". The
ward and confirmation series have readers of their own, read against their
entries; this is the map of everything else, a FIRST SORT by rules: the kind
from the words an entry opens with, the sum from the money words, the unit
(once, a day, a year). Nothing here is read by hand yet. Each kind is a
candidate for a reader of its own.

Money the king TAKES (fines and fees for grants, licences, pardons, wards,
farms) uses scripts/what_the_rolls_price.py's kinds and price rule; money he
GIVES (annuities, wages, gifts, purchases, works, debts, orders to pay) is
new here. An entry that copies another (a second scan of one book, the act on
another roll) is marked with what it copies and counted once
(scripts/price_copies.py). Read-only on the corpus.

    python3 scripts/prices_everything.py --db data/rolls_current.db

Writes every priced entry to data/prices.nosync/everything.csv (git-ignored:
large and derived) and the kinds' summary to data/aalt/prices_everything.json.
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import os
import random
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

import confirmation_prices as cp  # noqa: E402
import price_copies as pc  # noqa: E402
import ward_marriage_prices as wmp  # noqa: E402
import what_the_rolls_price as first  # noqa: E402
from etl.db import connect  # noqa: E402

ROLLS = ("patent", "close", "fine", "charter", "liberate")
CSV_OUT = os.path.join(ROOT, "data", "prices.nosync", "everything.csv")
SUMMARY = os.path.join(ROOT, "data", "aalt", "prices_everything.json")
_M = rf"{wmp._NUMBER}\s*(?:marks?|l\.|li\.|s\.|d\.)"     # the readers' number: "1½d. a day" is a wage
# Money the king gives, in the order they are tried after the kinds he takes.
GIVES = [(k, re.compile(p, re.I)) for k, p in (
    ("an annuity or pension", rf"\bfor\s+li(?:fe|ves)\b[^;]{{0,160}}?\bof\s+{_M}\s+(?:yearly|a\s+year)"
                              rf"|{_M}\s+(?:yearly|a\s+year)\s+(?:at|from|out\s+of)\s+the\s+(?:exchequer|issues|customs|farm|receipt"
                              r"|hanaper|wardrobe)|\bannuity\b"),
    ("wages, by the day", rf"{_M}\s+(?:a\s+day|daily|by\s+the\s+day)\b|\bwages\b"),
    ("the king's purchases", r"\b(?:bought|purchased|price\s+of|for\s+the\s+purchase\s+of|to\s+buy)\b[^.;]{0,120}?\b(?:wine|tuns?"
                             r"|cloth|wax|robes?|horses?|oxen|cattle|sheep|wheat|corn|oats|malt|barley|armour|bows|arrows|quarrels"
                             r"|lead|timber|stone|victuals|spices|silk|furs?|jewels?|plate|cups?|salt|fish|herrings?|cheese|candles)\b"),
    ("the king's works", r"\b(?:works?|building|repair\w*)\b[^.;]{0,80}?\b(?:castle|houses?|walls?|bridge|tower|palace|hall"
                         r"|chapel|gaol|mills?)\b"),
    ("a gift or alms", r"\bof\s+the\s+king'?s\s+gift\b|\bas\s+a\s+gift\b|\bby\s+way\s+of\s+gift\b|\balms\b|\boblations?\b"),
    ("a debt or loan repaid", r"\blent\s+(?:to\s+)?the\s+king\b|\bloans?\b|\bin\s+which\s+the\s+king\s+is\s+(?:bound|indebted)\b"
                              r"|\bdebts?\s+of\s+the\s+king\b|\bin\s+part\s+payment\b"),
    ("an order to pay", r"^\W*(?:to\s+[^.]{0,160}\.\s*)?(?:order\s+to\s+(?:pay|deliver|allow)|liberate\b|allocate\b|computate\b"
                        r"|mandate\s+to\s+pay)"),
)]
# Kinds the first pass lacks, money the king takes.
TAKES_TOO = [(k, re.compile(p, re.I)) for k, p in (
    ("custody of a house in vacancy", r"\bvoidance\b|\bvacan\w*\b[^.;]{0,80}?\b(?:abbey|priory|bishopric|see)\b"),
    ("a fine for a trespass", r"\bfine\b[^.;]{0,80}?\b(?:trespass|contempt|venison|forest)\b"),
    ("a debt to the king (recognisance)", r"\backnowledges?\s+that\s+(?:he|she|they)\s+owes?\s+to\s+the\s+king\b"),
)]
# Money between subjects, enrolled: the Close Rolls' recognisances.
BETWEEN = [(k, re.compile(p, re.I)) for k, p in (
    ("a private debt (recognisance)", r"\backnowledges?\s+that\s+(?:he|she|they|it)\s+owes?\s+to\b(?!\s+the\s+king)"
                                      r"|\bcancelled\s+on\s+payment\b|\bowes?\s+to\s+[A-Z][a-z]+\s+(?:de\s+)?[A-Z]"),
)]
# What is left, named by the act's first word: a sum, but no kind yet.
REST = [(w, k, re.compile(p, re.I)) for w, k, p in (
    ("takes", "a commission (its fee)", r"^\W*commission\s+(?:of|to)\b"),
    ("takes", "a licence, other", r"^\W*licence\b"),
    ("takes", "a commitment, other", r"^\W*commitment\b"),
    ("?", "a grant, other", r"^\W*grants?\b"),
    ("?", "an order, other", r"^\W*(?:to\s+[^.]{0,160}\.\s*)?(?:like\s+)?(?:order|contrabreve|mandate|writ)\b"),
    ("?", "a memorandum or acquittance", r"^\W*(?:memorandum|acquittance|notification|whereas)\b"),
)]
LIKE = re.compile(r"^\W*(?:the\s+like|like\s+(?:order|grant|licence|commission|pardon|letters)|the\s+same)\b", re.I)
FARM = "custody or farm of lands"


def kind_of(t: str) -> tuple:
    """(way, kind): 'takes' or 'gives', from the entry's opening words."""
    head = t[:420]
    for k, rx in first.KINDS:
        if k != FARM and rx.search(head):
            return "takes", k
    for k, rx in TAKES_TOO:
        if rx.search(head):
            return "takes", k
    for k, rx in BETWEEN:
        if rx.search(head):
            return "between", k
    for k, rx in GIVES:
        if rx.search(head):
            return "gives", k
    if dict(first.KINDS)[FARM].search(head):
        return "takes", FARM
    for w, k, rx in REST:
        if rx.search(head):
            return w, k
    return "", "other"


def amount(t: str, way: str) -> tuple:
    """(pence, unit). What the king takes needs a price word before it; what he gives is the
    first sum that is no value or extent. The unit: 'a day', 'a year' or 'once'."""
    if way not in ("gives", "between"):
        p, yearly = first.price(t)
        return (p, "a year" if yearly else "once") if p else (None, "")
    for s in wmp.SUM.finditer(t):
        before, after = t[max(0, s.start() - 40):s.start()], t[s.end():s.end() + 40]
        # Only a value or a rent is refused: "taking 3d. a day" is the wage the king pays.
        if re.search(r"(?:value\s+of|worth|extent|extended(?:\s+at)?|rent\s+of)\s*$", before, re.I) \
                or re.match(r"\s*(?:of\s+)?(?:rent|land)\b", after, re.I):
            continue
        p = wmp.pence(s.group(0))
        if not p:
            continue
        if re.match(r"\s*(?:a\s+day|daily|by\s+the\s+day)\b", after, re.I):
            return p, "a day"
        if re.match(r"\s*(?:yearly|a\s+year|by\s+the\s+year|per\s+annum)\b", after, re.I) or re.search(r"\byearly\s*$", before, re.I):
            return p, "a year"
        return p, "once"
    return None, ""


def why_not(t: str) -> str:
    """Why an entry's first sum is read as no price or payment (the owner: "what's the gap here")."""
    s = wmp.SUM.search(t)
    if not s:
        return "no sum"
    before, after = t[max(0, s.start() - 60):s.start()], t[s.end():s.end() + 40]
    pen = wmp.pence(s.group(0)) or 0
    if re.search(r"value|worth|extent|extended", before, re.I) or re.match(r"\s*(?:yearly\s+)?(?:of\s+)?(?:rent|land)", after, re.I):
        return "the value or rent of land"
    if wmp.NOT_A_PRICE_AFTER.match(after):
        return "a wage by the day, foreign money or a debt still owed"
    if pen and pen < wmp.FLOOR_PENCE:
        return "under 3s. 4d."
    if wmp.NOT_A_PRICE.search(before):
        return "a fee, wage, debt or penalty word before it"
    return "no price word before it"


# Every sum has a role. The owner, 11 November 2026: "how are we deciding what is "priced"?". A sum is
# PRICED when the act itself pays, owes or charges it; the other roles are money the act only mentions;
# and some "sums" are no money at all. Read in 40 entries whose sum had no price word before it: payments
# by the king ("Liberate to John de Avennes ... 100l."), sums sued for ("touching a plea of debt of 105s."),
# farms, loans, debts, fines for an offence, rates ("the subsidy of 9s. a tun"), rents, and the editors'
# page references the scan read as pounds ("[p. 361l.]").
PRICE_TO_KING, FINE, RENDER, DEBT_KING, PAYMENT, LOAN, DEBT_SUBJECTS = (
    "a price paid to the king", "a fine for an offence", "a farm or yearly render", "a debt to the king",
    "a payment by the king", "a loan", "a debt between subjects")
PRICED_ROLES = (PRICE_TO_KING, FINE, RENDER, DEBT_KING, PAYMENT, LOAN, DEBT_SUBJECTS)
VALUE, RATE, LAW, PENALTY, MOVED = ("a value or a rent", "a tax, custom or aid", "a sum sued for", "a penalty",
                                    "money paid in or moved")
NOT_MONEY, UNREAD = "not money (a reference, a membrane or a weight)", "no role read"
# A confirmation has one reader, scripts/confirmation_prices.py: its price is its fee in the hanaper. Read by the rules
# here, on 10 December 2026, 889 of the 2,853 entries sorted as confirmations and priced took another sum than their
# fee (746 print none: "granting to him for life 6d. daily"; 1 was gratis), and 1,578 confirmations sat in other
# kinds, their fee counted as a market's or a mortmain licence's price (markets' median 3 marks, 7.5 without them).
# An act filed here as a confirmation that the reader's search did not reach (166 on 10 December 2026, 157 of them
# "The like" after one) is asked of that reader: the rules here had priced 109, most by a sum the letters grant.
CONFIRMATION = "confirmation of a charter"
RECITED = "a sum the confirmed act names"
NOT_A_CONFIRMATION = "not read as a confirmation"
_LAWSUIT = re.compile(r"\b(?:touching|concerning|plea|answer|appearing|appear|sued|sue|recover|outlaw\w*|obligation)\b", re.I)
# (role, words just before the sum, words just after it); the first that speaks gives the role.
ROLE_RULES = [(r, re.compile(b, re.I) if b else None, re.compile(a, re.I) if a else None) for r, b, a in (
    (NOT_MONEY, r"(?:\[\s*|\b)(?:p|pp|No|vol|m|cap)\.\s*$|\b(?:above|below|see)\s*\[?\s*$|\bMEM\w{3,8}\s*[,(]?\s*$|\bsacks?\s*,?\s*$"
                r"|\bCalendar\b[^\]]{0,30}$|\bpp?\.\s*[\d,\s]+(?:and\s+)?$",
                r"^\s*\]|^\s*of\s+(?:silver|wax|wool|pepper|lead|tin)\b"),
    (LAW, r"\b(?:debts?|trespass|account|covenant|obligation|detinue|damages?)\s+(?:of|for|to\s+the\s+value\s+of)\s*$"
          r"|\balleged\s+debt\s+of\s*$|\bto\s+the\s+damage\s+of\s*$|\bcondemned\b[^;]{0,60}?\bin\s*$|\brecovery\s+of\s*$"
          r"|\bplea\s+that\s+(?:he|she|they)\s+render\s*$", r"^\s*(?:and\s+[^;]{0,20}?\s)?damages\b|^\s*(?:principal|costs)\b"),
    (RATE, r"\b(?:subsidy|custom|customs|tenth|fifteenth|tallage|scutage|aid|poundage|tonnage|toll|murage|pavage|pontage)\s+(?:of|at)\s*$"
           r"|\b(?:on|of|for)\s+(?:every|each)\s+(?:pound|sack|tun|mark|last)\b[^;]{0,20}$|\bquota\s+of\s+(?:that|the)\s+subsidy\s*$",
           r"^\s*(?:a|the|of\s+the|on\s+(?:each|every|the)|for\s+(?:each|every)|of\s+every|per)\s+(?:tun|sack|pound|last|cloth|quarter"
           r"|bushel|dozen|fee|hide|carucate|knight'?s\s+fee|wey|piece|ton)s?\b"
           r"|^\s*(?:arising\s+from|of|for)\s+the\s+(?:arrears\s+of\s+the\s+)?(?:fifteenth|tenth|subsidy|tallage|aid|customs?|scutage"
           r"|fortieth|thirtieth|twentieth|thirteenth|twelfth|eleventh|ninth|seventh|sixth)\b|^\s*in\s+the\s+(?:tun|pipe|pound|sack|last)\b"),
    (LOAN, r"\b(?:lent|advanced|loan(?:\s+of)?|as\s+a\s+loan|credit)\b[^;]{0,40}$",
           r"^[^;]{0,30}?\b(?:as\s+a\s+loan|(?:to\s+(?:him|them|the\s+king)\s+)?lent\b|advanced\s+to|by\s+way\s+of\s+(?:a\s+)?loan)"
           r"|^[^;]{0,20}?\bpaid\s+by\s+(?:him|her|them)\s+for\s+the\s+king\b"),
    (DEBT_KING, r"\bowes?\s+to\s+the\s+king\s*$|\b(?:indebted|bound)\s+to\s+the\s+king\s+in\s*$|\bpardoned\s+(?:to\s+)?[^;]{0,60}$"
                r"|\bdischarge\b[^;]{0,60}?\bof\s*$|\bcharged\b[^;]{0,40}?\bwith\s*$|\b[Pp]ardon\s+(?:to\s+)?[^;]{0,60}?\bof\s*$",
                r"^\s*,?\s*(?:which\s+(?:is|was|are|were)\s+)?(?:exacted|required|demanded)\s+(?:from|of)\b|^\s*from\s+the\s+sums\s+with\s+which|^\s*arrears\s+(?:of\s+the\s+(?:said\s+)?(?:farm|rent|debts?|tallage|account|issues|fifteenth|tenth|subsidy)\b|due\b|now\s+required)"
                r"|^\s*of\s+the\s+[^;]{0,25}?\s+in\s+which\s+(?:he|she|they)\s+(?:is|are|was|were)\s+(?:held|bound|indebted)"),
    (DEBT_KING, None, r"^[^;]{0,40}?\bmade\s+to\s+the\s+king\b"),
    (DEBT_SUBJECTS, r"\bowes?\s+to\s+(?!the\s+king)[^;]{0,60}$|\b[Bb]ond\s+to\s+[^;]{0,60}?\bin\s*$|recogni[sz]ances?\s+(?:for|of|in)\s*$"
                    r"|\bindebted\s+to\s+(?!the\s+king)[^;]{0,40}?\bin\s*$", r"^\s*,?\s*which\s+(?:he|she|they)\s+owed\s+to\s+(?!the\s+king)"),
    (FINE, r"\b(?:were|was|is|be|been)\s+fined\b[^;]{0,40}?(?:at|in)\s*$|\bamerced\b[^;]{0,20}?(?:at|in)\s*$|\bfined\s+(?:at|in)\s*$",
           r"^\s*for\s+(?:each|every|the)\s+escapes?\b|^[^;]{0,40}?\bamerced\b|^[^;]{0,30}?\bfine\s+for\s+(?:their|his|her)\s+trespass"),
    (VALUE, r"(?:value\s+of(?:\s*\d[\d.,]*)?|\bvalue|worth|extent\s+of|extended(?:\s+[^;]{0,30}?)?\s+at|\brent\s+of|\bpension\s+of"
            r"|\bservice\s+of)\s*$",
            r"^\s*(?:yearly\s+|a\s+year\s+)?(?:of\s+)?(?:rent|land)\b|^\s*worth\b|^[^;]{0,30}?\byearly\s+of\s+(?:land|rent)\b"),
    (PENALTY, r"\b(?:pain|penalty|forfeiture)\s+of\s*$|\bunder\s+(?:a\s+)?(?:pain|penalty)\s+of\s*$",
              r"^[^;]{0,40}?\bby\s+way\s+of\s+penalt"),
    (MOVED, r"\breceipt\s+from\s+(?!the\s+king\b)[^;]{0,60}?\bof\s*$",
            r"^[^;]{0,20}?\b(?:delivered|paid)\s+(?:by\s+[^;]{0,30}\s)?(?:in|into|at)\s+the\s+(?:wardrobe|exchequer|chamber|receipt)\b"),
    (RENDER, r"\barented\s+at\s*$|\b(?:render(?:ing)?|at\s+(?:a|the)\s+(?:yearly\s+)?(?:farm|ferm)\s+of(?:\s+the)?|(?:yearly|annual)\s+(?:farm|ferm)\s+of"
           r"(?:\s+the)?|paying\s+(?:yearly|therefor|to\s+the\s+king))\b[^;]{0,45}$", None),
    (PAYMENT, r"\b(?:(?:to\s+)?have|(?:li|in|ln|il)berate\s+to\b[^;]{0,60}|computate\s+to\b[^;]{0,60}|allowance\s+of|granting\s+to\s+(?:him|her|them)"
              r"|deliver(?:ing)?\s+to\b[^;]{0,60}|pay(?:ing)?\s+to\b[^;]{0,60}|the\s+payment\s+to\b[^;]{0,40}\s+of|allocate\s+to\b[^;]{0,80}"
              r"|grant(?:ed)?\s+to\s+[^;]{0,80}?\bof|taking|(?:cause|let)\s+(?:to\s+)?(?:be\s+)?(?:paid|delivered|allowed)\s+(?:to\s+)?[^;]{0,40}?|"
              r"[Cc]ontrabreve\s+to\s+pay|to\s+pay|order\s+to\s+cause|receipt\s+from\s+the\s+king\b[^;]{0,30})\s*$",
              r"^\s*(?:to\s+be\s+(?:paid|delivered|allowed)\s+to\b|without\s+delay\s+to\b|to\s+buy\b)"
              r"|^[^;]{0,20}?\b(?:of\s+the\s+king'?s\s+gift|of\s+the\s+gift\s+of\s+the\s+king|expended|for\s+(?:the\s+)?(?:purchase|liveries"
              r"|livery)\b|for\s+(?:his|their|her)\s+(?:wages|expenses"
              r"|fee|costs|maintenance|sustenance)|towards\s+(?:his|her|their)\s+(?:fee|expenses|costs)|for\s+\d+\s+(?:tuns|quarters|sacks|oxen"
              r"|horses)|a\s+day\b|daily\b)"),
)]


ANNUITY_AFTER = re.compile(r"\s*(?:[A-Z][a-z]+\.\s+)?(?:yearly|a\s+year|by\s+the\s+year|a\s*day|daily)(?:\s|(?=out|from|at|of)|$)"
                           r"(?P<source>[^;]{0,50}?\b(?:at|from|out\s+of|of)\s+the\s+(?:exchequer|issues|farm|rent|customs?|custom|hanaper"
                           r"|receipt|wardrobe|fee\s+farm|tribute|treasury))?", re.I)
MADE_FINE_AFTER = re.compile(r"[^;]{0,25}?\b(?:by\s+which|whereby|which)\s+(?:he|she|they|the\w*)\s+(?:made\s+|make\s+)?fines?\b"
                             r"|\s*,?\s*fine\s+which\s+(?:he|she|they)\s+made\b", re.I)
ANNUITY_BEFORE = re.compile(r"\bgrant(?:ing|ed|s)?\b|\bfor\s+life\b|\bof\s+the\s+gift\b|\breceive\b|\bdelivered\s+to\b", re.I)


STRONG_BEFORE = re.compile(r"(?:\b(?:by|for|of)\s+(?:a\s+)?fines?\s+(?:of|in)|\bmade\s+(?:a\s+)?fine\b[^;]{0,40}?|\bfined?\s+(?:at|in)"
                           r"|\bpaying\s+(?:therefor\s+)?(?:to\s+the\s+king\s+)?)\s*$", re.I)
STRONG_AFTER = re.compile(r"[^;]{0,30}?\b(?:paid|to\s+be\s+paid|payable)\s+(?:in|into|at|to)\s+(?:the\s+)?(?:hanaper|king|exchequer|receipt"
                          r"|wardrobe|chamber)\b|[^;]{0,30}?\bto\s+the\s+king\b", re.I)


def strong(t: str, s) -> bool:
    """A price word no other reading shares: a fine, or a sum paid to the king or in the hanaper."""
    return bool(STRONG_BEFORE.search(t[max(0, s.start() - 60):s.start()]) or STRONG_AFTER.match(t[s.end():s.end() + 60]))


def role_of(t: str, s, way: str = "") -> str:
    """The role of one sum (a SUM match in t), from the words just before and after it."""
    before, after = t[max(0, s.start() - 80):s.start()], t[s.end():s.end() + 50]
    if way == "gives" and re.search(r"\brent\s+of\s*$", before, re.I) and re.match(
            r"[^;]{0,25}?\b(?:from|out\s+of|at)\s+the\s+(?:issues|farm|exchequer)\b", after, re.I):
        return PAYMENT
    for role, b, a in ROLE_RULES:
        if role == LAW and not _LAWSUIT.search(t[max(0, s.start() - 160):s.start()]) and not (a and a.match(after)):
            continue
        if (b and b.search(before)) or (a and a.match(after)):
            if role == MOVED and wmp.PRICE_CUE.search(before[-40:]):
                break
            return role
    m = ANNUITY_AFTER.match(after)
    if m and (m.group("source") or ANNUITY_BEFORE.search(t[max(0, s.start() - 120):s.start()]) or way == "gives"):
        return PAYMENT
    if MADE_FINE_AFTER.match(after):
        return FINE if re.search(r"\btrespass|\bescape|\boffence", after, re.I) else PRICE_TO_KING
    if wmp.PRICE_CUE.search(before[-40:]):
        if way == "gives":
            return PAYMENT
        if way in ("?", "") and not strong(t, s):
            return UNREAD
        return PRICE_TO_KING
    return UNREAD


def unit_of(t: str, s, role: str) -> str:
    """Once, a day or a year, from the words around a sum."""
    before, after = t[max(0, s.start() - 40):s.start()], t[s.end():s.end() + 40]
    if re.match(r"\s*(?:[A-Z][a-z]+\.\s+)?(?:a\s*day|daily|by\s+the\s+day)(?:\b|(?=at|out|from|of))", after, re.I):
        return "a day"
    if role == RENDER or re.match(r"\s*(?:[A-Z][a-z]+\.\s+)?(?:yearly|a\s+year|by\s+the\s+year|per\s+annum|annually)\b", after, re.I) \
            or re.search(r"\b(?:yearly|annual)\s*$|\bannuity\s+of\s*$|\byearly\s+rent\s+of\s*$", before, re.I):
        return "a year"
    return "once"


def priced_role(way: str, kind: str, unit: str) -> str:
    """The role of a sum amount() read as the act's price or payment."""
    if way == "between":
        return DEBT_SUBJECTS
    if way == "gives":
        return PAYMENT
    if kind.startswith("a fine for a trespass") or kind.startswith("pardon"):
        return FINE if kind.startswith("a fine") else PRICE_TO_KING
    if kind.startswith("a debt to the king"):
        return DEBT_KING
    return RENDER if unit == "a year" else PRICE_TO_KING


def half_mark(m, p: int) -> int:
    """'4 mark', singular, is the scan's ½ mark: 80 pence, not 640."""
    return 80 if m is not None and p == 640 and re.match(r"4\s+mark\b(?!s)", m.group(0)) else p


def by_roles(t: str, way: str) -> tuple:
    """(pence, unit, role) of the first sum whose role is priced. Else (None, "", role): the first role
    that says what the money is, NOT_MONEY where every sum is an editor's reference, or UNREAD."""
    seen, other = [], None
    for i, s in enumerate(wmp.SUM.finditer(t)):
        if i >= 15:
            break
        role = role_of(t, s, way)
        p = wmp.pence(s.group(0))
        if role in PRICED_ROLES and p and not (role in (PRICE_TO_KING, FINE) and p < wmp.FLOOR_PENCE):
            return half_mark(s, p), unit_of(t, s, role), role
        if role not in PRICED_ROLES and role not in (UNREAD, NOT_MONEY) and other is None and p:
            other = (role, half_mark(s, p), unit_of(t, s, role))
        seen.append(role)
    if other:
        return None, "", other
    return None, "", NOT_MONEY if seen and set(seen) == {NOT_MONEY} else UNREAD


def priced(t: str, way: str, kind: str) -> tuple:
    """(pence, unit, role) for one entry: the sum amount() reads, asked its own role, else the first priced role."""
    p, unit = amount(t, way)
    # A pardon is bought once; a "yearly" near its sum is the rent of the lands it names.
    if kind.startswith("pardon") and unit == "a year":
        unit = "once"
    role = priced_role(way, kind, unit) if p else ""
    if p:
        # "Contrabreve to pay 30 marks ... to the king's knight" is a payment, "for 60l. paid into the wardrobe" money
        # moved, "a recognisance for 30 marks made to him" a debt (read 11 November 2026).
        m = next((m for m in wmp.SUM.finditer(t) if wmp.pence(m.group(0)) == p), None)
        own = role_of(t, m, way) if m else UNREAD
        p = half_mark(m, p)
        if own in PRICED_ROLES and own != PRICE_TO_KING:
            role, unit = own, unit_of(t, m, own) if own in (PAYMENT, RENDER) else unit
        elif own not in PRICED_ROLES and own != UNREAD:
            p = None
        elif way in ("?", "") and not (m is not None and strong(t, m)):
            p = None
        # Below 3s. 4d. a price is a rent, a fee or a misreading (the ward and confirmation readers' floor).
        if p and role in (PRICE_TO_KING, FINE) and p < wmp.FLOOR_PENCE:
            p = None
    if p:
        return p, unit, role, None
    p, unit, role = by_roles(t, way)
    if isinstance(role, tuple):
        return None, "", role[0], role
    return p, unit, role, None


def around(t: str, p: int) -> list:
    """The letters around each sum in an entry worth p, the scan's half mark read as such: what price_copies compares."""
    return [pc.letters(t, m) for m in wmp.SUM.finditer(t) if half_mark(m, wmp.pence(m.group(0)) or 0) == p]


def once(r: dict) -> bool:
    """A priced row that is no copy of another (scripts/price_copies.py)."""
    return bool(r["pence"]) and not r.get("copy_of")


def summarise(rows: list, seed: int = 20261111) -> dict:
    by = collections.defaultdict(list)
    for r in rows:
        by[(r["way"], r["kind"])].append(r)
    out = []
    rng = random.Random(seed)
    for (way, kind), rs in by.items():
        priced = [r for r in rs if once(r)]
        units = collections.Counter(r["unit"] for r in priced)
        unit = units.most_common(1)[0][0] if units else ""
        vals = [int(r["pence"]) / 160 for r in priced if r["unit"] == unit]
        q = statistics.quantiles(vals, n=4) if len(vals) >= 4 else [0, 0, 0]
        halves = {}
        for h in range(1200, 1500, 50):
            v = [int(r["pence"]) / 160 for r in priced if r["unit"] == unit and r["year"] and h <= int(r["year"]) < h + 50]
            if len(v) >= 5:
                halves[h] = round(statistics.median(v), 3)
        sample = rng.sample(priced, min(3, len(priced)))
        out.append({"way": way, "kind": kind, "entries": len(rs), "priced": len(priced),
                    "copies": sum(1 for r in rs if r.get("copy_of")), "unit": unit,
                    "units": dict(units), "n": len(vals), "median": round(statistics.median(vals), 3) if vals else None,
                    "q1": round(q[0], 3), "q3": round(q[2], 3), "by_50_years": halves,
                    "sample": [{"slug": r["slug"], "year": r["year"], "marks": round(int(r["pence"]) / 160, 3),
                                "unit": r["unit"]} for r in sample]})
    out.sort(key=lambda d: (["takes", "gives", "between", "?"].index(d["way"]) if d["way"] in ("takes", "gives", "between", "?") else 4,
                            -d["priced"]))
    money = [r for r in rows if r["role"] != NOT_MONEY]
    roles = []
    for role, rs in sorted(collections.defaultdict(list, {k: [r for r in rows if r["role"] == k]
                                                          for k in {r["role"] for r in rows}}).items(),
                           key=lambda kv: -len(kv[1])):
        priced = [r for r in rs if once(r)]
        units = collections.Counter(r["unit"] for r in priced)
        unit = units.most_common(1)[0][0] if units else ""
        vals = [int(r["pence"]) / 160 for r in priced if r["unit"] == unit]
        roles.append({"role": role, "priced": role in PRICED_ROLES, "entries": len(rs), "unit": unit,
                      "median": round(statistics.median(vals), 3) if vals else None,
                      "kinds": dict(collections.Counter(r["kind"] for r in rs).most_common(4)),
                      "sample": [{"slug": r["slug"], "year": r["year"], "words": r["words"][:120]}
                                 for r in rng.sample(rs, min(4, len(rs)))]})
    return {"kinds": out, "entries": len(money), "not_money": len(rows) - len(money),
            "priced": sum(1 for r in money if once(r)), "roles": roles,
            "copies": dict(collections.Counter(r["copy_how"] for r in money if r.get("copy_of")).most_common()),
            "not_priced": dict(collections.Counter(r["role"] for r in money if not r["pence"]).most_common())}


def confirmations(path: str = cp.OUT) -> dict:
    """{slug: the fee in pence, or None where none is printed} of every act the confirmation reader reads; run it first."""
    with open(path, encoding="utf-8") as fh:
        return {r["slug"]: (round(float(r["marks"]) * 160) if r["terms"] == "fine" and r["marks"] else None)
                for r in csv.DictReader(fh)}


def reader_fee(slug: str, text: str, table: list) -> int | None:
    """The fee in pence the confirmation reader reads in an act its search did not reach, or None where it reads none;
    the text given to it as its own builder gives it."""
    r = cp.read(wmp.as_printed(slug, text), table)
    return r["pence"] if r["terms"] == "fine" else None


def kind_and_price(t: str, way: str, kind: str, fee) -> tuple | None:
    """(way, kind, pence, unit, role, other) for one entry, or None where it names no money. `fee` is the confirmation
    reader's fee for the act, None where it reads no fee, NOT_A_CONFIRMATION where it does not read the act at all."""
    if fee != NOT_A_CONFIRMATION:
        if fee:
            return "takes", CONFIRMATION, fee, "once", PRICE_TO_KING, None
        if not wmp.SUM.search(t):
            return None
        # An editor's page reference the scan read as pounds is no sum at all ("[Calendar, 1401-1405, p. 167l.]").
        role = NOT_MONEY if priced(t, "takes", CONFIRMATION)[2] == NOT_MONEY else RECITED
        return "takes", CONFIRMATION, None, "", role, None
    if not wmp.SUM.search(t):
        return None
    return (way, kind, *priced(t, way, kind))


def collect(conn) -> tuple[list, dict, dict]:
    """Every canonical entry naming money, what price_copies asks of each priced one, and the scan pairs."""
    q = ("SELECT e.slug, e.year, rt.code, e.entry_text, e.volume_id, e.id, v.volume_code FROM entries e"
         " JOIN roll_types rt ON rt.id = e.roll_type_id JOIN volumes v ON v.id = e.volume_id"
         f" WHERE e.is_canonical = 1 AND rt.code IN ({','.join('?' * len(ROLLS))}) ORDER BY e.volume_id, e.entry_order")
    pairs = pc.scan_pairs()
    twice = set(pairs) | set(pairs.values())
    spot = pc.places(conn, twice)
    persons = pc.rare_persons(conn)
    fees, table = confirmations(), cp.reigns(conn)
    rows, above, where = [], {}, {}
    for slug, year, roll, text, vol, eid, code in conn.execute(q, ROLLS):
        t = wmp.ocr_money(wmp.as_printed(slug, text))
        way, kind = kind_of(t)
        fee = fees.get(slug, NOT_A_CONFIRMATION)
        if fee != NOT_A_CONFIRMATION:
            way, kind = "takes", CONFIRMATION
        # "The like to John de Grey": the act above's kind, in the same volume.
        elif kind == "other" and LIKE.match(t) and vol in above:
            way, kind = above[vol]
        if kind != "other":
            above[vol] = (way, kind)
        if kind == CONFIRMATION and fee == NOT_A_CONFIRMATION:
            fee = reader_fee(slug, text, table)
        got = kind_and_price(t, way, kind, fee)
        if got is None:
            continue
        way, kind, p, unit, role, other = got
        rows.append({"slug": slug, "year": year or "", "roll": roll, "way": way or "?", "kind": kind,
                     "pence": p or "", "unit": unit, "role": role, "other_pence": other[1] if other else "",
                     "other_unit": other[2] if other else "", "words": t[:160]})
        if p:
            page, place = spot.get(slug, (None, None))
            where[slug] = pc.Where(code, page, place, around(t, p) if code in twice else [], persons.get(eid, frozenset()))
    return rows, where, pairs


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True)
    rows, where, pairs = collect(connect(ap.parse_args().db, readonly=True))
    made = pc.count_once(rows, where, pairs)
    os.makedirs(os.path.dirname(CSV_OUT), exist_ok=True)
    with open(CSV_OUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["slug", "year", "roll", "way", "kind", "pence", "unit", "role", "other_pence",
                                           "other_unit", "copy_of", "copy_how", "words"],
                           lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    s = summarise(rows)
    with open(SUMMARY, "w", encoding="utf-8") as fh:
        json.dump(s, fh, indent=1)
        fh.write("\n")
    print(f"{s['entries']:,} entries name money ({s['not_money']:,} more only an editor's reference); {s['priced']:,} priced, "
          f"each once ({', '.join(f'{n:,} {how}' for how, n in made.most_common())} set aside as copies) -> "
          f"{os.path.relpath(SUMMARY, ROOT)}, {os.path.relpath(CSV_OUT, ROOT)}")
    print(f"{'way':6} {'kind':40} {'entries':>8} {'priced':>7} {'unit':>7} {'median':>9} {'middle half':>14}")
    for d in s["kinds"]:
        if d["priced"]:
            print(f"{d['way']:6} {d['kind']:40} {d['entries']:8,d} {d['priced']:7,d} {d['unit']:>7} {d['median']:9.2f}"
                  f" {d['q1']:6.2f}-{d['q3']:<7.2f}")


if __name__ == "__main__":
    main()
