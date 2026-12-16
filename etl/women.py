"""Recovering the women of the rolls: every name one woman is recorded under.

The site promises this in its own voice: "A woman is often recorded under
several names across her life: her father's surname, then her husband's
(sometimes more than one). The site links those forms so she can be found under
any of them." One entry shows why it was not being kept:

    Order to the escheator ... to deliver to John de Wheston and Amice his
    wife, daughter and heir of Margery le Venur, late the wife of John de
    Anesty, tenant in chief, and to Robert Cristofre and Agnes his wife, like
    daughter and heir, their several pourparties ...

Four people, three families, two marriages and an inheritance, in one sentence.
``etl.relations`` reads three of the relationships out of it and none of the
families: Amice is recorded only as "Amice de Wheston", her husband's name.
Neither "le Venur" nor "de Anesty" reaches her, so a reader looking for either
family never finds her, and the two halves of her life stay two records.

WHY. Every pattern in ``etl.relations`` needs a NAME immediately in front of the
relational word: ``(?P<subj>NAME),?\\s+(daughter and heir)\\s+of\\s+(?P<rel>NAME)``.
In this clause the words in front of "daughter and heir of" are "Amice his
wife" -- an APPOSITION, whose subject was named three words earlier and is
carried by the possessive. There is no name in the subject slot, so nothing
matches. And where a name IS in that slot it is the wrong one: in "Joan, late
the wife of John de Anesty, daughter of Robert le Venur" the token before
"daughter of" is the HUSBAND, which would file a man as somebody's daughter.
``etl.relations`` guards against that with an ``_overlaps`` test that drops any
match covering words an earlier match already used -- correct, and the reason
the true reading is lost with the false one. In a clause naming three people,
only the first pair survives.

WHAT THIS MODULE DOES. It reads the clause CHAIN instead of the clause: it
resolves an appositive subject to the person the apposition is about, then
records, for each woman, every name the entry entitles her to, each one graded
and each one quoting the words it was read from.

    stated     the entry writes the surname beside her forename
    inferred   the entry states a relationship, and the name follows from it
               ("Amice his wife" of John de Wheston -> Amice de Wheston)
    open       the clause supports more than one reading, and this module
               records ALL of them rather than choosing

An open reading is not a defect to be tidied away. "Amice, daughter of Margery
le Venur, late the wife of John de Anesty" leaves John de Anesty either her
father or her stepfather, and the entry does not say which. Recording "Amice de
Anesty" as a possible form with both readings named is the true answer;
choosing one would be a fabrication that reads like a fact.

Nothing here writes to the corpus. Machine rows land in
``data/aalt/women_names.csv`` as ``status=proposed`` for a human to dispose of,
and the grading uses this project's three words (possible / probable /
confirmed), with "confirmed" reserved for a human, exactly as ``etl.kinship``
does.

    python3 -m etl.women --db data/rolls_ocr_demo.db --audit
    python3 -m etl.women --db data/rolls_ocr_demo.db --entry <slug>
    python3 -m etl.women --db data/rolls_ocr_demo.db --propose
"""
from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
from collections import Counter, defaultdict

from etl.backmatter import (MIN_SEE, MIN_WORDS, is_back_matter, texture)
from etl.db import connect as db_connect
from etl.forenames import is_female_forename, is_forename
from etl.io import log
from etl.textnorm import fold_name

# Shared with the extractor rather than copied, so a clause this module reads
# and a clause etl.relations reads are the same words parsed the same way, and
# a name this module composes is byte-identical to one the extractor writes.
# (_antecedent and _compose are private only in the sense of being helpers; a
# second copy of either is how two passes end up disagreeing about a name.)
from etl.relations import (KIN_WORDS, NAME, TITLE_WORDS,
                           _ANAPHOR_SURNAME_ROLES,
                           _antecedent as nearest_full_name, _compose,
                           _noise_name, parse_name, relations_in)
# The one uncertainty scale in the project, taken from the module that defines
# it. MACHINE_TIERS is ("possible", "probable"): "confirmed" is a human's word.
from etl.kinship import MACHINE_TIERS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "aalt", "women_names.csv")
COLS = ["entry_slug", "entry_url", "woman", "person_url", "name", "basis",
        "tier", "relationship", "related_name", "alternatives", "source_text",
        "status", "decided_by", "note"]
PROPOSER = "etl.women"

POSSIBLE, PROBABLE = MACHINE_TIERS


# ---------------------------------------------------------------------------
# The relational vocabulary
# ---------------------------------------------------------------------------
# Seeded from etl.relations.KIN_WORDS -- the project's existing statement of
# which words name a relationship -- and extended with the heads the corpus
# writes that it does not carry. The extension is not typed from memory:
# `python3 -m etl.women --vocabulary` re-derives it, and the counts below are
# from that derivation over the whole corpus (536,214 entries), written as
# "<word> of a personal name" / "his or her <word>" / "a person named in
# apposition in front of it".
EXTRA_HEADS = frozenset({
    "uncle",            #     52 /   633 /  59   modelled by relations._KIN_RE
    "aunt",             #     11 /    77 /  13   but absent from KIN_WORDS
    "cousin",           #     23 /   167 /  17
    "grandson",         #     10 /    28 /   8
    "grandfather",      #    111 /   561 /  57   in neither, and clearly kin
    "grandmother",      #     22 /    73 /  11
    "kinswoman",        #     24 /   129 /   9
    "executrix",        #     92 /    58 /   2   a widow is often the executrix
    "executor",         #    252 /    29 /   0
    "relict",           #    232 /    31 /  15   a widow, in the older wording
    "consort",          #    121 /   718 / 111
    # Unattested in this corpus and kept only so this module reads exactly what
    # etl.relations._KIN_RE models: if a volume yet to be scanned uses it, the
    # two passes will not silently disagree.
    "granddaughter",    #      0 /     0 /   0
})
KIN_HEADS = frozenset(KIN_WORDS) | EXTRA_HEADS

# Surface forms that are one head wearing another ending. Every one of these is
# attested (the counts above); plurals are stripped by _base rather than listed.
# "widow of X" is startlingly rare -- 7 in the whole corpus against 31,515 for
# "wife of" -- because these calendars say "late the wife of". That is exactly
# why the phrasings here are counted rather than remembered.
_SURFACE = {"heiress": "heir", "heires": "heir", "executrix": "executor",
            "kinswoman": "kinsman", "widow": "wife", "relict": "wife",
            "consort": "wife", "spouse": "wife"}

# Which relationships carry a surname from one person to the other. Taken from
# etl.relations, which already decided this question for its own anaphora: a
# child or a sibling shares the family name, a wife takes her husband's, and a
# husband, parent or cousin does not reliably share one.
NAME_BEARING = frozenset(_ANAPHOR_SURNAME_ROLES)

_HEAD = r"[a-z][a-z'\-]{2,13}"
# "daughter", "daughter and heir", "daughters and heirs", "sister and co-heiress"
_HEAD_PHRASE = rf"{_HEAD}(?:\s+and\s+(?:co-)?{_HEAD})?"
# The qualifiers the rolls put in front of a relational head. Derived from the
# same pass as EXTRA_HEADS (the commonest by far is "late the", 16,298 times).
_MOD = (r"(?:one|two|three|each|either)\s+of\s+the\s+|the\s+|a\s+|late\s+|"
        r"sometime\s+|formerly\s+|then\s+|now\s+|being\s+|who\s+was\s+|"
        r"eldest\s+|elder\s+|younger\s+|youngest\s+|first\s+|second\s+|"
        r"third\s+|firstborn\s+|first-born\s+|only\s+|own\s+|lawful\s+|"
        r"reasonable\s+|other\s+|said\s+|his\s+|her\s+|their\s+|like\s+|"
        r"likewise\s+")
CLAUSE_RE = re.compile(
    rf"(?P<mods>(?:{_MOD}){{0,3}})(?P<head>{_HEAD_PHRASE})"
    rf"\s+of\s+(?:the\s+)?(?:said\s+)?(?P<who>{NAME})")
# "Robert Cristofre and Agnes his wife, LIKE DAUGHTER AND HEIR" -- the second
# co-heir, whose parent the clerk elides because he has just written it. No
# "of", so CLAUSE_RE cannot see it; the parent is inherited from the clause
# before, which is the only thing "like" can mean here.
ELIDED_RE = re.compile(
    rf"\b(?P<mods>(?:like|likewise|similarly)\s+)(?P<head>{_HEAD_PHRASE})"
    rf"(?!\s+of\b)")

# "Amice his wife", "Joan his daughter": a relationship stated by a possessive,
# whose other party is the nearest full name in front of it. This is both a
# relationship in its own right AND the thing that carries a subject into the
# apposition that follows it, so one pattern serves both readings.
POSS_RE = re.compile(
    rf"(?P<name>[A-Z][a-z]+)\s+(?P<poss>his|her|their)\s+"
    rf"(?P<pmods>(?:{_MOD}){{0,2}})(?P<kin>{_HEAD})\b")
# What sits in the subject slot in front of a relational clause.
_SUBJ_NAMED = re.compile(rf"(?P<name>{NAME})\s*,?\s*$")
_SUBJ_POSS = re.compile(POSS_RE.pattern + r"\s*,\s*$")
_WS = re.compile(r"\s+")

# Why a name follows from a relationship, in the reader's words. Only the
# relationships in NAME_BEARING appear here, because only those carry a name.
_BASIS = {
    "wife": "her husband's name, from the words naming her his wife",
    "daughter": "her parent's name, from the words naming her the daughter",
    "sister": "her family's name, from the words naming her the sister",
    "son": "his parent's name", "brother": "his family's name",
}


def _collapse(text: str) -> str:
    """The entry as one line. The printed texts hard-wrap, so a clause can
    straddle a line break and a quoted clause must not carry the break."""
    return _WS.sub(" ", text or "").strip()


def _base(word: str) -> str:
    """A head word reduced to the role it names: heiresses -> heir, widow ->
    wife, daughters -> daughter."""
    w = word.lower().strip(".,;:'’")
    if w.startswith("co-"):
        w = w[3:]
    for cand in (w, w[:-2] if w.endswith("es") else w,
                 w[:-1] if w.endswith("s") else w):
        c = _SURFACE.get(cand, cand)
        if c in KIN_HEADS or c in _SURFACE.values():
            return c
    return _SURFACE.get(w, w)


# Relationships only a man stands in. Half a test, and deliberately so: this
# project can recognise a woman's forename and not a man's, so a female subject
# in one of these roles is a mis-reading it can catch, and the reverse is a
# guess it cannot. "Amice his wife, son of Henry Knyght" is about her husband.
MALE_ROLES = frozenset({"son", "brother", "father", "husband", "uncle",
                        "nephew", "grandson", "grandfather"})


def head_roles(head: str) -> list:
    """Every relationship a head phrase names, in order.

    "daughter and heir" names ONE person twice over, a daughter who inherits.
    "the father and mother of Robert de Harton" names TWO, and reading it as
    the first would make a woman somebody's father. The difference is whether
    the second word is a kin role in its own right or a word for inheriting.
    "heir of X" on its own is still a relationship; it is only as a SECOND word
    that it describes the person the first word already named."""
    out = []
    for i, word in enumerate(head.split(" and ")):
        role = _base(word.strip())
        if role not in KIN_HEADS and role not in _SURFACE.values():
            continue
        if i and role == "heir":
            continue                # a status, not a second person
        out.append(role)
    return out


def head_role(head: str) -> str | None:
    """The relationship a head phrase states, or None if it states none.

    "daughter and heir of" states a daughter (and an inheritance, recorded
    separately); "manor of" and "death of" state no relationship at all."""
    roles = head_roles(head)
    return roles[0] if roles else None


def is_heir_phrase(head: str) -> bool:
    """True when the head phrase also says the person INHERITS ("daughter and
    heir", "one of the sisters and heirs"). Inheritance is why so many women
    are named in these rolls at all, so it is not thrown away."""
    return any(_base(w) == "heir" for w in head.split(" and "))


def _is_person(name: str) -> bool:
    """True when a name is a person and not a place, a mis-parse or OCR.

    Three tests the project already owns, reused rather than rewritten so that
    this pass and the extractor reject the same things:

    * a forename in front, which is how the rest of the project tells a person
      from a place;
    * etl.relations._noise_name, against a captured function word ("To John
      Wyardi ... Joan his wife" would otherwise marry Joan to "To John");
    * etl.persons.suspicious_surname, against a surname of a shape no printed
      surname takes. "20 Edward IIT" is a regnal year the scan has mangled, and
      it stood one word before a "Margery his wife", which would have named her
      Margery IIT.
    """
    from etl.persons import suspicious_surname
    toks = (name or "").split()
    if not toks or not is_forename(toks[0]) or _noise_name(name):
        return False
    return not suspicious_surname(parse_name(name)["surname"])


# ---------------------------------------------------------------------------
# Reading the clause chain
# ---------------------------------------------------------------------------

def _subject_before(text: str, pos: int) -> dict:
    """Who the clause ending at `pos` is about, read from the words in front.

    Three answers, and they are not the same kind of answer:

    * ``named``   a full name stands there -- "Margery le Venur, late the wife
                  of ..." -- which is the only shape etl.relations can read.
    * ``possessive`` the subject is carried by an apposition -- "Amice his
                  wife, daughter and heir of ..." -- so her forename is there
                  but her surname is the man's, three words back.
    * ``none``    nothing readable stands there.
    """
    tail = text[:pos].rstrip()
    m = _SUBJ_POSS.search(tail)
    if m and is_forename(m.group("name")):
        return {"kind": "possessive", "forename": m.group("name"),
                "surname": None, "anchor": m.start("name"),
                "via": m.group("poss") + " " + m.group("kin")}
    m = _SUBJ_NAMED.search(tail)
    if m and not _noise_name(m.group("name")):
        p = parse_name(m.group("name"))
        return {"kind": "named", "forename": p["forename"],
                "surname": _compose("", p["particle"], p["surname"]).strip()
                if p["surname"] else None,
                "anchor": m.start("name"), "via": None}
    return {"kind": "none", "forename": None, "surname": None,
            "anchor": None, "via": None}


def _fits(role: str, forename: str | None) -> bool:
    """Whether a person of this name can stand in this relationship."""
    return not (role in MALE_ROLES and is_female_forename(forename))


# Words that may stand between a person and the "his" or "her" that points back
# at them: a conjunction, an article, and a title with its place ("Guy de Bello
# Campo, EARL OF WARWICK, and Alice his wife"). Anything else means the entry
# has moved on and the nearest name is no longer who the possessive means. Three
# of the four bad readings found by reading a sample were this and nothing else:
# "at the request of queen Margaret his consort" is Edward I's queen, not the
# consort of whoever the sentence named last.
_GAP_WORDS = frozenset({"and", "or", "the", "a", "said", "of"}) | set(TITLE_WORDS)
_GAP_TOKEN = re.compile(r"[A-Za-z][A-Za-z']*")


def _points_at(text: str, ante: str, pos: int) -> bool:
    """Whether a possessive at `pos` still means the person named at `ante`."""
    at = text.rfind(ante, 0, pos)
    if at < 0:
        return False
    for tok in _GAP_TOKEN.findall(text[at + len(ante):pos]):
        if tok[:1].isupper() or tok.lower() in _GAP_WORDS:
            continue
        return False
    return True


def _referent(text: str, pos: int, poss: str) -> str | None:
    """Who "his" or "her" points at, or None when the entry does not say.

    "her" points at a WOMAN, and the nearest full name is often a man: in
    "Margaret, daughter of John de Crokedayk, and of Ellen and Alice her
    sisters" the nearest name is the father, and taking it would make his
    daughters his sisters. So "her" looks back for a woman.

    "his" cannot be narrowed the same way. This project recognises a woman's
    forename and not a man's, so "not female" is not "male", and the nearest
    full name is the best the words support.

    Either way the name has to be STANDING THERE. A referent the sentence left
    behind several clauses ago is a guess, and this returns None instead, which
    costs a few true readings and buys every false one back."""
    if poss == "her":
        ante = None
        for m in re.finditer(NAME, text[:pos]):
            who = m.group(0)
            if " " in who and _is_person(who) \
                    and is_female_forename(parse_name(who)["forename"]):
                ante = who
    else:
        ante = nearest_full_name(text, pos)
        if ante and not _is_person(ante):
            ante = None
    if ante and _points_at(text, ante, pos):
        return ante
    return None


def _one(head, mods, related, subj, start, end, text, elided=False):
    """One clause, quoting the words the SUBJECT stands in as well as the
    relationship, or None when the words are about somebody this pass cannot
    name.

    A quote that omits the subject ("daughter and heir of Margery le Venur")
    does not say WHOSE daughter, which is the one thing a reader checking the
    link needs, so the quote runs from the subject.

    Two readings are refused rather than guessed at. A head naming more than
    one relationship ("the father and mother of Robert de Harton") is resolved
    to the one its subject can stand in, and dropped when neither fits. And an
    apposition after "<man> and <woman> his wife" can belong to either spouse:
    "Amice his wife, son of Henry Knyght" is about the husband, so the clause
    is re-anchored on him, and dropped if he cannot be named."""
    roles = head_roles(head)
    if not roles:
        return None
    fit = [r for r in roles if _fits(r, subj["forename"])]
    if not fit:
        if subj["kind"] != "possessive":
            return None
        ante = _referent(text, subj["anchor"], "his")
        if not ante:
            return None
        p = parse_name(ante)
        if not _fits(roles[0], p["forename"]):
            return None
        at = text.rfind(ante, 0, subj["anchor"])
        subj = {"kind": "named", "forename": p["forename"],
                "surname": _compose("", p["particle"], p["surname"]).strip()
                if p["surname"] else None,
                "anchor": at if at >= 0 else subj["anchor"], "via": None}
        fit = roles
    at = subj["anchor"] if subj["anchor"] is not None else start
    return {"role": fit[0], "head": head, "mods": mods, "related_name": related,
            "heir": is_heir_phrase(head), "start": start, "end": end,
            "source_text": text[at:end], "subject": subj, "elided": elided}


def clauses_in(text: str) -> list[dict]:
    """Every relational clause in the entry, with the person it is ABOUT.

    One dict per clause: role, related_name, the subject and how the subject
    was found, the exact words, and whether etl.relations already reads them.
    Sorted by where they stand in the entry, because a chain only makes sense
    read in order."""
    t = _collapse(text)
    if not t:
        return []
    read = [r.get("source_text") or "" for r in relations_in(t)]
    out: list[dict] = []
    for m in CLAUSE_RE.finditer(t):
        if not head_roles(m.group("head")):
            continue
        who = _WS.sub(" ", m.group("who")).strip()
        if not _is_person(who):
            continue
        out.append(_one(m.group("head"), (m.group("mods") or "").strip(),
                        who, _subject_before(t, m.start()),
                        m.start(), m.end(), t))
    for m in POSS_RE.finditer(t):
        role = head_role(m.group("kin"))
        # "their daughter" belongs to a COUPLE, and naming one of them as the
        # parent would be half of what the entry says, so it states no link
        # here; it still carries a subject into the apposition after it.
        if role is None or m.group("poss") == "their":
            continue
        if not is_forename(m.group("name")):
            continue                    # "Malet his heirs" is not a person
        ante = _referent(t, m.start("name"), m.group("poss"))
        if not ante:
            continue
        # the guard etl.relations applies to these same words: a wife's
        # antecedent must be a man, or the antecedent is a mis-parse
        if role == "wife" and is_female_forename(parse_name(ante)["forename"]):
            continue
        subj = {"kind": "possessive", "forename": m.group("name"),
                "surname": None, "anchor": m.start("name"),
                "via": f"{m.group('poss')} {m.group('kin')}"}
        out.append(_one(m.group("kin"), "", _WS.sub(" ", ante).strip(),
                        subj, m.start(), m.end(), t))
    for m in ELIDED_RE.finditer(t):
        if not head_roles(m.group("head")):
            continue
        out.append(_one(m.group("head"), (m.group("mods") or "").strip(),
                        None, _subject_before(t, m.start()),
                        m.start(), m.end(), t, elided=True))
    out = [c for c in out if c is not None]
    out.sort(key=lambda c: (c["start"], c["end"]))
    # "like daughter and heir" takes the parent of the nearest clause before it
    # that states the same relationship. That is what the word "like" says, and
    # it is not an inference of ours.
    for i, c in enumerate(out):
        if not c["elided"]:
            continue
        for prev in reversed(out[:i]):
            if prev["role"] == c["role"] and prev["related_name"]:
                c["related_name"] = prev["related_name"]
                c["source_text"] = (f"{prev['source_text']} ... "
                                    f"{c['source_text']}")
                break
    for c in out:
        c["already_read"] = any(c["source_text"] in r for r in read)
    return [c for c in out if c["related_name"]]


# ---------------------------------------------------------------------------
# The names a woman is entitled to
# ---------------------------------------------------------------------------

def _claim(name, basis, tier, clause, relationship=None, related=None,
           alternatives="", note="", words=None, read=None) -> dict:
    """One thing the entry entitles a woman to, and the words that say so.

    `words`/`read` override the quote and the already-read test for a claim
    that rests on TWO clauses rather than one (the step reading below), where
    neither clause on its own carries the finding."""
    return {"name": name, "basis": basis, "tier": tier,
            "relationship": relationship, "related_name": related,
            "alternatives": alternatives, "note": note,
            "source_text": words or clause["source_text"],
            "already_read": clause["already_read"] if read is None else read}


def identities_in(text: str, clauses: list | None = None) -> list[dict]:
    """Every woman the entry names, with every name it entitles her to.

    Returns one dict per woman: her forename, the best full form of her name,
    and a list of claims. A claim is either a NAME she may be found under or a
    LINK to another person, and each carries the words it was read from, the
    basis it rests on, and how firmly this project will say it.

    Nothing is resolved that the entry leaves open: where a clause supports two
    readings both are recorded, tied together by ``alternatives``.

    `clauses` is the reading from ``clauses_in``, passed in by a caller that
    has already done it (a corpus pass does both, and reading twice doubles the
    slowest part of it)."""
    t = _collapse(text)
    clauses = clauses_in(t) if clauses is None else clauses
    if not clauses:
        return []
    # Group the clauses by the woman they are about. Two clauses share a
    # subject when they resolve to the same forename at the same place in the
    # entry, which is what an appositive chain looks like.
    people: dict = {}
    for c in clauses:
        s = c["subject"]
        if s["kind"] == "none" or not s["forename"]:
            continue
        key = (s["anchor"], s["forename"])
        d = people.setdefault(key, {"forename": s["forename"], "clauses": [],
                                    "stated": None, "anchor": s["anchor"]})
        d["clauses"].append(c)
        if s["surname"] and not d["stated"]:
            d["stated"] = f"{s['forename']} {s['surname']}"
    out: list[dict] = []
    # so a clause naming a woman ("daughter of Margery le Venur") can be tied
    # to what the entry says about HER elsewhere in the same sentence
    by_fold = {fold_name(d["stated"] or d["forename"]): d
               for d in people.values()}
    for key, d in sorted(people.items()):
        if not is_female_forename(d["forename"]):
            continue
        claims: list[dict] = []
        seen: set = set()

        def put(claim):
            k = (claim["name"], claim["basis"], claim["relationship"],
                 claim["related_name"])
            if k in seen:
                return
            seen.add(k)
            claims.append(claim)

        for c in d["clauses"]:
            rel = parse_name(c["related_name"])
            # 1. the link itself, whether or not it yields a name
            put(_claim(None, "the entry states it", PROBABLE, c,
                       relationship=c["role"], related=c["related_name"],
                       note="inherits" if c["heir"] else ""))
            # 2. the name that follows from the link
            if c["role"] in NAME_BEARING and rel["surname"]:
                put(_claim(_compose(d["forename"], rel["particle"], rel["surname"]),
                           _BASIS[c["role"]], POSSIBLE, c,
                           relationship=c["role"], related=c["related_name"],
                           note="the entry states the relationship, not this"
                                " form of her name"))
        # 3. her stated name, which rests on nothing but the words
        if d["stated"]:
            put(_claim(d["stated"], "stated: the entry writes this name",
                       PROBABLE, d["clauses"][0]))
        # 4. the reading the entry leaves open: her mother's husband may be her
        #    father or her stepfather, and the entry does not say which.
        for c in d["clauses"]:
            if c["role"] != "daughter":
                continue
            parent = parse_name(c["related_name"])
            if not is_female_forename(parent["forename"]):
                continue
            mother = by_fold.get(fold_name(c["related_name"]))
            if mother is None:
                continue
            for mc in mother["clauses"]:
                if mc["role"] != "wife" or not mc["related_name"]:
                    continue
                man = parse_name(mc["related_name"])
                if not man["surname"]:
                    continue
                note = (f"the entry calls her the daughter of"
                        f" {c['related_name']}, and {c['related_name']} the"
                        f" wife of {mc['related_name']}; it does not say"
                        f" whether {mc['related_name']} was her father or her"
                        f" stepfather, so BOTH readings stand")
                # the finding is in neither clause alone, so it quotes both and
                # is new however well each half is read on its own
                words = f"{c['source_text']} ... {mc['source_text']}"
                put(_claim(_compose(d["forename"], man["particle"], man["surname"]),
                           "her mother's husband's name", POSSIBLE, mc,
                           relationship="daughter or stepdaughter",
                           related=mc["related_name"],
                           alternatives="father or stepfather", note=note,
                           words=words, read=False))
                put(_claim(None, "her mother's husband", POSSIBLE, mc,
                           relationship="daughter or stepdaughter",
                           related=mc["related_name"],
                           alternatives="father or stepfather", note=note,
                           words=words, read=False))
        best = d["stated"]
        if not best:
            named = [c["name"] for c in claims if c["name"]]
            best = named[0] if named else d["forename"]
        out.append({"forename": d["forename"], "woman": best,
                    "anchor": d["anchor"], "claims": claims,
                    "new": [c for c in claims if not c["already_read"]]})
    return out


# ---------------------------------------------------------------------------
# Measurement: how big is the gap, over the whole corpus
# ---------------------------------------------------------------------------

def census(conn: sqlite3.Connection) -> dict:
    """What the built corpus holds about women, before any text is re-read."""
    conn.row_factory = sqlite3.Row
    women: set = set()
    surnames: dict = defaultdict(set)
    for r in conn.execute("SELECT id, forename, surname, canonical_name"
                          " FROM persons"):
        p = parse_name(r["canonical_name"] or "")
        fore = r["forename"] or p["forename"]
        if not is_female_forename(fore):
            continue
        women.add(r["id"])
        sur = r["surname"] or p["surname"]
        if sur:
            surnames[r["id"]].add(fold_name(sur))
    for r in conn.execute("SELECT person_id, variant_name FROM person_variants"):
        if r["person_id"] in women:
            sur = parse_name(r["variant_name"] or "")["surname"]
            if sur:
                surnames[r["person_id"]].add(fold_name(sur))
    rel_rows = rel_women = 0
    for r in conn.execute("SELECT person_id, related_name FROM"
                          " person_relationships"):
        rel_rows += 1
        if r["person_id"] in women or is_female_forename(
                parse_name(r["related_name"] or "")["forename"]):
            rel_women += 1
    return {
        "persons": conn.execute("SELECT COUNT(*) FROM persons").fetchone()[0],
        "women": len(women),
        "women_with_a_surname": sum(1 for v in surnames.values() if v),
        "women_with_more_than_one_surname": sum(1 for v in surnames.values()
                                                if len(v) > 1),
        "relationships": rel_rows,
        "relationships_naming_a_woman": rel_women,
    }


def read_corpus(conn: sqlite3.Connection, sample: int | None = None,
                collect: list | None = None) -> dict:
    """Read every entry once: the measurement, and the proposals if asked.

    One pass, because the reading is the slow part and measuring the gap and
    writing the review file ask the corpus the same question. `collect` is a
    list the proposal rows are appended to; `sample` is for a smoke test only,
    and the report says when one was used."""
    conn.row_factory = sqlite3.Row
    known = _known_forms(conn) if collect is not None else {}
    sql = "SELECT id, slug, entry_text FROM entries WHERE entry_text IS NOT NULL"
    if sample:
        sql += f" ORDER BY id LIMIT {int(sample)}"
    by_kind: Counter = Counter()
    by_kind_missed: Counter = Counter()
    by_role_missed: Counter = Counter()
    heads: Counter = Counter()
    n = clauses = missed = 0
    entries_with_missed = women_named = back_matter = 0
    new_names = new_links = new_links_forename_only = 0
    open_readings = index_like = 0
    examples: list = []
    for r in conn.execute(sql):
        n += 1
        # A general index is not an act of the king. "Gaisham, John de, 13, 15.
        # ... Matilda late the wife of John de, 111." reads as a marriage and is
        # a line of the printed index, so nothing is proposed from a page of
        # apparatus. The test is etl.backmatter's own, thresholds and all.
        tx = texture(r["entry_text"])
        if is_back_matter(tx):
            back_matter += 1
            continue
        cl = clauses_in(r["entry_text"])
        hit = False
        for c in cl:
            clauses += 1
            heads[c["head"]] += 1
            by_kind[c["subject"]["kind"]] += 1
            if not c["already_read"]:
                missed += 1
                hit = True
                by_kind_missed[c["subject"]["kind"]] += 1
                by_role_missed[c["role"]] += 1
        if hit:
            entries_with_missed += 1
        for w in identities_in(r["entry_text"], cl):
            women_named += 1
            slug = known.get(fold_name(w["woman"]))
            for claim in w["new"]:
                if claim["name"]:
                    new_names += 1
                else:
                    new_links += 1
                    if not parse_name(claim["related_name"] or "")["surname"]:
                        new_links_forename_only += 1
                if claim["alternatives"]:
                    open_readings += 1
                # An index page the shared test does not reach: it carries the
                # index's "See" apparatus in quantity and still falls under
                # etl.backmatter's citation rate. Counted, not acted on: this
                # module does not get to hold a second opinion about where a
                # volume's back matter starts.
                if tx["see"] >= MIN_SEE and tx["words"] >= MIN_WORDS:
                    index_like += 1
                if collect is None:
                    continue
                if claim["name"] and fold_name(claim["name"]) in known:
                    continue           # the site already offers this form
                if not claim["name"] and not parse_name(
                        claim["related_name"] or "")["surname"]:
                    # a link to "the said John" names nobody a curator can act
                    # on. It is counted above and left out of the queue, which
                    # is a list of things somebody can decide.
                    continue
                collect.append({
                    "entry_slug": r["slug"], "entry_url": f"/entry/{r['slug']}",
                    "woman": w["woman"],
                    "person_url": f"/person/{slug}" if slug else "",
                    "name": claim["name"] or "", "basis": claim["basis"],
                    "tier": claim["tier"],
                    "relationship": claim["relationship"] or "",
                    "related_name": claim["related_name"] or "",
                    "alternatives": claim["alternatives"],
                    "source_text": claim["source_text"],
                    "status": "proposed", "decided_by": PROPOSER,
                    "note": claim["note"]})
            fresh = [c["name"] for c in w["new"] if c["name"]]
            if fresh and len(examples) < 12:
                examples.append({"slug": r["slug"], "woman": w["woman"],
                                 "names": fresh})
        if n % 50000 == 0:
            log(f"  women: {n:,} entries")
    return {"entries": n, "sampled": bool(sample), "clauses": clauses,
            "back_matter_entries_skipped": back_matter,
            "claims_from_an_index_like_page": index_like,
            "clauses_unread": missed, "entries_with_an_unread_clause":
            entries_with_missed, "by_subject_kind": dict(by_kind),
            "by_subject_kind_unread": dict(by_kind_missed),
            "unread_by_role": dict(by_role_missed.most_common()),
            "heads": dict(heads.most_common(30)),
            "women_named_in_a_clause": women_named,
            "new_names_for_women": new_names, "new_links_for_women": new_links,
            "new_links_naming_only_a_forename": new_links_forename_only,
            "open_readings": open_readings, "examples": examples}


def scan(conn: sqlite3.Connection, sample: int | None = None) -> dict:
    """The measurement alone."""
    return read_corpus(conn, sample)


# The apposition -- "Amice his wife", a person named immediately in front of a
# relational word -- is the shape this module's whole reading rests on, so what
# it has to know is which words the rolls write there. That is a PROPORTION,
# not a count, the way etl.latinheads decides which Latin words open a
# compound: "his lands" and "his goods" follow a possessive 46,449 and 11,360
# times and almost never with a person in front, because land is not somebody's
# relative. Above this share of a word's possessive uses carrying a personal
# name, the word puts two people in a relationship.
APPOSED_SHARE = 0.05
# Under this many appositions the share is noise either way.
MIN_APPOSED = 10


def vocabulary(conn: sqlite3.Connection) -> list:
    """What the rolls write in the two relational shapes, by surface form.

    Reported on the words as WRITTEN ("widow", "heiress", "executrix"), with
    what each folds to, so the fold can be checked as well as the vocabulary.
    Two shapes, and they answer different questions:

      of a person     "<word> of <a personal name>" -- the word takes a person
      in apposition   "<Forename> his/her <word>"   -- the word names a person
                      in apposition, which is the shape this module reads

    A word can be strong on the first and weak on the second and still be a
    relationship ("heir of X" 30,342 times, "Joan his heir" 63): the rolls name
    heirs in the boilerplate "to him and his heirs", not in apposition. So this
    reports, and does not decide. KIN_HEADS is seeded from the project's own
    etl.relations.KIN_WORDS and extended by what this shows; a disagreement is
    flagged for a human rather than applied.

        python3 -m etl.women --db data/rolls.db --vocabulary
    """
    of_person: Counter = Counter()
    possessive: Counter = Counter()
    apposed: Counter = Counter()
    of_re = re.compile(rf"\b(?P<head>{_HEAD})\s+of\s+(?P<who>{NAME})")
    poss_re = re.compile(rf"\b(?:his|her|their)\s+(?:{_MOD}){{0,2}}"
                         rf"(?P<head>{_HEAD})\b")
    for (text,) in conn.execute("SELECT entry_text FROM entries"
                                " WHERE entry_text IS NOT NULL"):
        t = _collapse(text)
        for m in of_re.finditer(t):
            if _is_person(m.group("who")):
                of_person[m.group("head").lower()] += 1
        for m in poss_re.finditer(t):
            possessive[m.group("head").lower()] += 1
        for m in POSS_RE.finditer(t):
            if is_forename(m.group("name")):
                apposed[m.group("kin").lower()] += 1
    rows = []
    for w in set(possessive) | set(of_person):
        n, tot = apposed[w], possessive[w]
        share = n / tot if tot else 0.0
        rows.append({"head": w, "folds_to": _base(w), "of_a_person": of_person[w],
                     "possessive": tot, "apposed": n, "share": round(share, 3),
                     "apposed_shape": n >= MIN_APPOSED and share >= APPOSED_SHARE,
                     "in_KIN_HEADS": head_role(w) is not None})
    rows.sort(key=lambda r: (not r["apposed_shape"], -r["apposed"]))
    return rows


# ---------------------------------------------------------------------------
# Proposals: the machine says which, a human says whether
# ---------------------------------------------------------------------------

def _known_forms(conn: sqlite3.Connection) -> dict:
    """Every name form the corpus already holds for a person, folded, so a
    proposal is only made for a form the site does not already offer."""
    forms: dict = {}
    for r in conn.execute("SELECT id, slug, canonical_name FROM persons"):
        forms[fold_name(r["canonical_name"] or "")] = r["slug"]
    for r in conn.execute("SELECT p.slug, v.variant_name FROM person_variants v"
                          " JOIN persons p ON p.id = v.person_id"):
        forms.setdefault(fold_name(r["variant_name"] or ""), r["slug"])
    return forms


def proposals(conn: sqlite3.Connection, sample: int | None = None) -> list:
    """Every name and link this module recovers that the corpus does not hold.

    A row per claim, each quoting the clause it was read from and naming the
    entry it stands in, because a link without its evidence is an assertion a
    reader cannot check."""
    rows: list = []
    read_corpus(conn, sample, collect=rows)
    return rows


def write_proposals(rows: list, path: str = OUT) -> int:
    """Merge the proposals into the curator's file, never touching a row a
    human has already decided."""
    from etl.io import upsert_decision_csv
    return upsert_decision_csv(
        path, COLS, rows,
        ("entry_slug", "woman", "name", "basis", "related_name"))


def propose(conn: sqlite3.Connection, path: str = OUT,
            sample: int | None = None) -> int:
    return write_proposals(proposals(conn, sample), path)


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------

def _fmt_entry(slug: str, text: str) -> str:
    lines = [f"/entry/{slug}", ""]
    for w in identities_in(text):
        lines.append(f"  {w['woman']}")
        for c in w["claims"]:
            mark = "  " if c["already_read"] else "NEW"
            what = c["name"] or (f"{c['relationship']} of {c['related_name']}"
                                 if c["relationship"] else "")
            lines.append(f"    {mark}  {what}")
            lines.append(f"           {c['tier']}: {c['basis']}")
            if c["alternatives"]:
                lines.append(f"           open: {c['alternatives']}")
            lines.append(f"           “{c['source_text']}”")
            if c["note"]:
                lines.append(f"           {c['note']}")
        lines.append("")
    return "\n".join(lines)


def _fmt(c: dict, s: dict) -> str:
    def pct(a, b):
        return f"{a / b * 100:.1f}%" if b else "n/a"
    out = [
        f"{c['persons']:,} people, of whom {c['women']:,} are women"
        f" ({pct(c['women'], c['persons'])})",
        f"  {c['women_with_a_surname']:,} carry a surname at all",
        f"  {c['women_with_more_than_one_surname']:,} carry more than one"
        f" ({pct(c['women_with_more_than_one_surname'], c['women'])}), which is"
        f" what the site promises",
        f"{c['relationships']:,} relationship rows,"
        f" {c['relationships_naming_a_woman']:,} name a woman"
        f" ({pct(c['relationships_naming_a_woman'], c['relationships'])})",
        "",
        f"{s['entries']:,} entries re-read"
        + ("  (SAMPLE, not the corpus)" if s["sampled"] else ""),
        f"  {s['back_matter_entries_skipped']:,} of them are a volume's index"
        f" or catalogue, not an act, and are left alone",
        f"  {s['clauses']:,} relational clauses in them",
        f"  {s['clauses_unread']:,} are read by nothing"
        f" ({pct(s['clauses_unread'], s['clauses'])}), in"
        f" {s['entries_with_an_unread_clause']:,} entries",
        "",
        "by what stands in the subject slot:",
    ]
    for k, n in sorted(s["by_subject_kind"].items(), key=lambda kv: -kv[1]):
        miss = s["by_subject_kind_unread"].get(k, 0)
        out.append(f"  {k:<12} {n:>8,} clauses, {miss:>8,} unread"
                   f" ({pct(miss, n)})")
    out += ["", "unread clauses by relationship:"]
    for k, n in list(s["unread_by_role"].items())[:12]:
        out.append(f"  {k:<14} {n:>8,}")
    out += ["",
            f"{s['women_named_in_a_clause']:,} women named in a relational clause",
            f"  {s['new_names_for_women']:,} names for them the corpus does not read",
            f"  {s['new_links_for_women']:,} links for them the corpus does not"
            f" read, of which {s['new_links_naming_only_a_forename']:,} reach a"
            f" person the entry names only by forename ('the said John')",
            f"  {s['open_readings']:,} of all these rest on a clause that"
            f" supports more than one reading, and are recorded as all of them",
            f"  {s['claims_from_an_index_like_page']:,} come off a page that"
            f" carries the index's own apparatus and still falls under"
            f" etl.backmatter's threshold"]
    for e in s["examples"]:
        out.append(f"  /entry/{e['slug']}  {e['woman']}: "
                   + ", ".join(e["names"]))
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="etl.women", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/rolls_ocr_demo.db")
    ap.add_argument("--audit", action="store_true",
                    help="measure the gap over the whole corpus")
    ap.add_argument("--sample", type=int, default=None,
                    help="read only the first N entries (a smoke test; the"
                         " report says so)")
    ap.add_argument("--entry", default=None,
                    help="read one entry by slug and show every name it"
                         " entitles each woman to")
    ap.add_argument("--vocabulary", action="store_true",
                    help="re-derive the relational heads from the corpus")
    ap.add_argument("--propose", action="store_true",
                    help="append the recovered names to the review CSV as"
                         " status=proposed rows (never acts on them)")
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args(argv)
    conn = db_connect(args.db, readonly=True)
    try:
        if args.entry:
            row = conn.execute(
                "SELECT slug, entry_text FROM entries WHERE slug = ?",
                (args.entry,)).fetchone()
            if row is None:
                print(f"no entry {args.entry!r}", file=sys.stderr)
                return 1
            print(_fmt_entry(row["slug"], row["entry_text"]))
        elif args.vocabulary:
            print(f"{'as written':<16}{'reads as':<14}{'of a person':>12}"
                  f"{'possessive':>12}{'in apposition':>15}{'share':>8}"
                  f"  KIN_HEADS")
            for r in vocabulary(conn):
                if not (r["apposed_shape"] or r["in_KIN_HEADS"]):
                    continue
                mark = "yes" if r["in_KIN_HEADS"] else "NO"
                if r["apposed_shape"] != r["in_KIN_HEADS"]:
                    mark += ("  <- reads as a relationship and is missing"
                             if r["apposed_shape"] else
                             "  <- rare in this shape")
                print(f"{r['head']:<16}{r['folds_to']:<14}"
                      f"{r['of_a_person']:>12,}{r['possessive']:>12,}"
                      f"{r['apposed']:>15,}{r['share']:>8.3f}  {mark}")
        else:
            # one reading serves both: measuring the gap and writing the review
            # file ask the corpus the same question, and it is the slow part
            rows: list = [] if args.propose else None
            stats = read_corpus(conn, args.sample, collect=rows)
            if args.audit or not args.propose:
                print(_fmt(census(conn), stats))
            if args.propose:
                n = write_proposals(rows, args.out)
                log(f"women: {len(rows):,} claims recovered, {n:,} of them new"
                    f" -> {args.out}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
