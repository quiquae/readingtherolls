"""What the acts in these rolls ARE, in a sentence each.

WHY THIS EXISTS, AND WHY IT IS DIFFERENT FROM EVERYTHING ELSE HERE.

Every other page on this site is generated. This one is WRITTEN, and that
has to be said out loud rather than discovered, because the site's whole
claim is that it does not assert what it has not measured. These are
standard definitions of standard terms, of the kind any editor's
introduction or archival research guide gives; they are not readings taken
off this corpus. What the corpus supplies is the other half of each page:
how many times the act appears, across what years, and which entries to
look at. That half is measured, as usual.

So the honest division on a term page is: the sentence is editorial and
should be checked by somebody who knows the records; the numbers are the
corpus's own and are true of it by construction.

WHAT IT IS FOR. Search Console, over three months: 117 distinct queries,
every single one a known-item lookup - a person hunted by name, or an exact
phrase from an entry. Not one informational query. "walter hackelutel", yes;
"what is a recognisance", never, because there was no page on this site that
answered it and so nothing to find. The corpus names an act 584,660 times
and could not say what the act was.

That is the gap, and it is the one gap on this site that CREATES demand
rather than capturing it. It is also the shape answer engines quote: a
direct definition in the opening sentence, a specific claim, and evidence
underneath. Current guidance across ChatGPT, Perplexity and AI Overviews
converges on the same mechanic - the engine reads the first sentence or two
of a section and moves on if it is context-setting rather than an answer.
So every `short` below opens with the definition and nothing else.

KEYED BY THE CODES THE CORPUS ALREADY USES. `etl.itemtypes.TYPE_LABELS` is
the one act vocabulary on this site - the extractor writes those codes into
`entries.primary_type` and the etype= filter reads them back. This module
adds a definition per code and NOTHING ELSE: no new vocabulary, no second
list of types to drift out of step with the first. A test asserts the two
sets of keys are identical, so an act type added to the ETL fails the suite
until somebody writes its sentence.

WHOSE ACT IT IS. The papal registers are in this corpus and a papal letter
is not a royal act (`etl.itemtypes.NON_CROWN_SERIES` makes the same
distinction for the same reason). A reader meeting "provision" or "indult"
needs to know it is the pope granting, not the king, so `authority` says
which and the page prints it.
"""
from __future__ import annotations

from etl.itemtypes import TYPE_LABELS

# authority: who performs the act.
#   crown   the English king, through chancery or exchequer
#   papal   the pope, in the registers of papal letters
#   record  neither: a clerk's note, or this project's own classification
CROWN, PAPAL, RECORD = "crown", "papal", "record"


def _t(short: str, long: str = "", authority: str = CROWN, see=()) -> dict:
    return {"short": short, "long": long, "authority": authority,
            "see": tuple(see)}


# One entry per key in TYPE_LABELS. `short` is the definition and must be a
# single sentence that starts with the definition. `long` is the paragraph a
# reader who wanted more would read next, and may be empty where there is
# nothing honest to add.
TERMS: dict[str, dict] = {
    "pardon": _t(
        "A pardon is the king remitting a penalty or an offence, so that the "
        "person named can no longer be pursued for it.",
        "The commonest pardons in these rolls are for homicide, for "
        "outlawry, and for debts and penalties owed to the crown. A pardon "
        "does not say the act was not done; it says the crown will not "
        "exact the penalty. Many were bought, and many were granted for "
        "service in war, which is why they cluster around campaigns.",
        see=("revocation", "respite")),
    "grant": _t(
        "A grant is the crown conveying something it holds - land, an "
        "office, a liberty, a market, a stream of revenue - to somebody "
        "else.",
        "The largest single class of act in the patent rolls. A grant may "
        "be in perpetuity, for a life or lives, or during pleasure, and the "
        "difference matters: 'during pleasure' means the crown can take it "
        "back without cause.",
        see=("confirmation", "licence", "restitution")),
    "licence": _t(
        "A licence is royal permission to do something that would otherwise "
        "be unlawful.",
        "The recurring kinds are licence to alienate land in mortmain (to "
        "give it to the church, which would otherwise put it beyond the "
        "reach of feudal dues forever), licence to crenellate (to fortify a "
        "house), and licence to travel or to ship goods.",
        see=("election", "exemption", "grant")),
    "election": _t(
        "A licence to elect is the crown's permission for a religious house "
        "to choose its own head - an abbot, prior or bishop - during a "
        "vacancy the crown is holding.",
        "Known as the conge d'elire. The sequence is usually visible across "
        "several entries: the licence to elect, then the signification of "
        "assent once a choice is made, then restitution of the "
        "temporalities the crown had been drawing meanwhile.",
        see=("signification", "restitution", "licence")),
    "protection": _t(
        "A protection puts a named person and their property under the "
        "king's protection for a fixed term, staying legal actions against "
        "them while it runs.",
        "Granted most often to someone going abroad on the king's service "
        "or on pilgrimage, who could not defend a suit in their absence. "
        "Some carry the clause 'volumus', which extends the protection to "
        "pleas already begun.",
        see=("safe_conduct", "letters", "respite")),
    "safe_conduct": _t(
        "A safe conduct is a grant of safe passage through the realm for a "
        "named person, for a stated period.",
        "Typically for merchants, envoys and pilgrims, including subjects "
        "of a crown England was at war with - which is why safe conducts "
        "are a good index of when diplomacy was happening.",
        see=("protection",)),
    "presentation": _t(
        "A presentation is the crown putting forward a clerk to a church "
        "living that is in its gift.",
        "The crown presented to livings it held permanently and to those it "
        "held temporarily, such as during a vacancy or a minority, so a "
        "presentation is often evidence that an estate was in the king's "
        "hands at that moment.",
        see=("provision", "commitment")),
    "commission": _t(
        "A commission is authority given to named people to act for the "
        "crown in a particular matter.",
        "The named kinds recur: oyer and terminer (to hear and determine a "
        "specific complaint), gaol delivery, array (to raise troops), and "
        "commissions to take an inquisition. The list of commissioners is "
        "often the most useful part, because it names who the crown trusted "
        "in a county at a date.",
        see=("association", "appointment", "inquisition")),
    "appointment": _t(
        "An appointment names a person to an office.",
        "Sheriff, escheator, keeper of a castle, justice, customs "
        "collector. Read alongside the office pages, a run of appointments "
        "is a succession.",
        see=("commission", "commitment")),
    "mandate": _t(
        "A mandate is a command to an official or a subject to do one "
        "specific thing.",
        "The characteristic act of the close rolls rather than the patent "
        "rolls: an instruction to a sheriff, escheator or bailiff, sent "
        "closed because it concerned one recipient rather than the world.",
        see=("order", "writ", "prohibition")),
    "provision": _t(
        "A provision is the pope conferring a benefice on a named clerk.",
        "Papal provision cut across the rights of local patrons, including "
        "the crown's, and was a standing source of friction in "
        "fourteenth-century England - the statutes of Provisors were passed "
        "against it.",
        authority=PAPAL, see=("presentation", "dispensation")),
    "dispensation": _t(
        "A dispensation is the pope relaxing a rule of canon law in a "
        "particular case.",
        "The common grounds are marriage within the prohibited degrees of "
        "kinship, defect of birth (illegitimacy, which barred ordination), "
        "and being under the canonical age for an office. Marriage "
        "dispensations are often the only surviving evidence of how two "
        "families were related.",
        authority=PAPAL, see=("faculty", "indult", "absolution")),
    "indult": _t(
        "An indult is a papal privilege granted to a person or a religious "
        "house, releasing them from a general obligation.",
        "Common indults: to choose one's own confessor, to have a portable "
        "altar, to be absolved at the hour of death, or to hold more than "
        "one benefice.",
        authority=PAPAL, see=("dispensation", "faculty")),
    "faculty": _t(
        "A faculty is licence to do something that needs authority beyond "
        "the person's own - to consecrate, to absolve in reserved cases, or "
        "to dispense.",
        authority=PAPAL, see=("dispensation", "indult")),
    "absolution": _t(
        "An absolution releases a person from excommunication or from sin.",
        "In the registers it is usually absolution from a sentence of "
        "excommunication already incurred, which means the entry is "
        "evidence that the offence and the sentence happened first.",
        authority=PAPAL, see=("dispensation",)),
    "order": _t(
        "An order is a command to an officer of the crown to do something "
        "specified.",
        "The close rolls are largely made of these: orders to the "
        "treasurer and barons of the exchequer, to sheriffs, to escheators. "
        "So many open on the same formula that the opening words are no help "
        "in telling two apart - the date, the place and the officer are.",
        see=("mandate", "writ")),
    "writ": _t(
        "A writ is a sealed written command that starts or directs a legal "
        "process.",
        see=("order", "mandate", "prohibition")),
    "letters": _t(
        "Letters of attorney let a named person act at law on another's "
        "behalf.",
        "Nearly always granted to someone about to leave the realm, and so "
        "usually found beside a protection for the same person on the same "
        "day: together they are the paperwork of going abroad.",
        see=("protection",)),
    "exemption": _t(
        "An exemption releases a person from a duty or liability others "
        "bear.",
        "From jury service, from being made sheriff or any other office "
        "against their will, from tallage or from tolls. Exemption for life "
        "was a reward, and is often the clearest sign that the crown owed "
        "somebody a favour.",
        see=("licence", "acquittance")),
    "inspeximus": _t(
        "An inspeximus is a confirmation that recites the earlier document "
        "in full, opening with the words 'we have inspected'.",
        "Because the earlier charter is copied out inside it, an "
        "inspeximus often preserves the text of a document that has "
        "otherwise been lost - which makes these entries worth more than "
        "their length suggests.",
        see=("confirmation", "exemplification")),
    "confirmation": _t(
        "A confirmation is the crown affirming an existing grant, usually "
        "one made by somebody else or by an earlier king.",
        "Confirmations cluster at the start of a reign, when holders of "
        "liberties came to have them affirmed by the new king.",
        see=("inspeximus", "grant", "ratification")),
    "notification": _t(
        "A notification announces a fact to everybody it concerns.",
        see=("signification", "memorandum")),
    "ratification": _t(
        "A ratification is formal approval that makes an act already done "
        "binding.",
        see=("confirmation", "acceptance")),
    "association": _t(
        "An association adds a person to a commission that already exists.",
        "Useful for dating: an association means the original commission "
        "was still running at that date, and often that somebody named on "
        "it had died or was not serving.",
        see=("commission",)),
    "signification": _t(
        "A signification of assent is notice that the crown accepts an "
        "election it had licensed.",
        see=("election", "restitution")),
    "restitution": _t(
        "A restitution returns lands, goods, or the temporalities of a "
        "church to the person entitled to them.",
        "Restitution of temporalities is the last step after a vacancy: "
        "the crown had been taking the revenues and now hands them to the "
        "new holder, which dates the end of the vacancy precisely.",
        see=("election", "signification", "commitment")),
    "commitment": _t(
        "A commitment puts something into somebody's keeping - a wardship, "
        "a vacant estate, a castle, an office - without granting it away.",
        see=("appointment", "restitution")),
    "exemplification": _t(
        "An exemplification is an official sealed copy of a record already "
        "enrolled, issued so it can be produced as evidence.",
        see=("inspeximus", "confirmation")),
    "prohibition": _t(
        "A prohibition forbids something - commonly a court from hearing a "
        "case that belongs elsewhere.",
        see=("mandate", "writ")),
    "acknowledgement": _t(
        "An acknowledgement is a party admitting on the record that they "
        "owe a debt or an obligation.",
        see=("recognisance", "acquittance")),
    "recognisance": _t(
        "A recognisance is a bond entered on the record, binding somebody "
        "to pay a sum or to keep to an undertaking, and forfeit if they do "
        "not.",
        "The close rolls carry thousands. A recognisance names the debtor, "
        "the creditor, the sum and the day, which makes these entries some "
        "of the most informative in the corpus about who dealt with whom - "
        "and, where a recognisance was later cancelled, the cancellation "
        "note says the debt was paid.",
        see=("acknowledgement", "acquittance", "respite")),
    "acquittance": _t(
        "An acquittance is a discharge: written acknowledgement that a debt "
        "or duty has been satisfied.",
        see=("recognisance", "acknowledgement")),
    "revocation": _t(
        "A revocation cancels an earlier act.",
        "Where the revoked act is also in this corpus the two entries can "
        "be read together, and the site links them where the earlier one "
        "was found.",
        see=("confirmation", "pardon")),
    "respite": _t(
        "A respite postpones a demand, a payment, or a legal process, "
        "without cancelling it.",
        see=("pardon", "recognisance")),
    "acceptance": _t(
        "An acceptance formally takes up something offered - a surrender, a "
        "resignation, or an obligation.",
        see=("ratification",)),
    "memorandum": _t(
        "A memorandum is a note entered on the roll for the record rather "
        "than an act granted to anybody.",
        authority=RECORD, see=("note", "notification")),
    "note": _t(
        "An administrative note is the clerk writing about the roll itself "
        "rather than enrolling an act.",
        "Cancellations, cross-references, and notes that an entry was "
        "vacated or enrolled elsewhere. Worth reading: a cancellation note "
        "is usually the reason the act stopped mattering.",
        authority=RECORD, see=("memorandum",)),
    "latin": _t(
        "A Latin act is an entry the printed calendar gives in Latin "
        "instead of summarising it in English.",
        "The Victorian editors printed in full, in the original, whatever "
        "they judged too formal or too important to paraphrase. So a Latin "
        "entry is a signal from the editor as much as a fact about the "
        "record.",
        authority=RECORD),
    "inquisition": _t(
        "An inquisition post mortem is an inquiry held after a tenant of "
        "the crown died, to establish what land they held, of whom, and who "
        "the heir was.",
        "The most genealogically useful class of record here, because "
        "establishing the heir meant stating an age and a relationship on "
        "oath - which is why these entries can date a birth.",
        see=("commission", "commitment")),
    "other": _t(
        "Unclassified means this project could not decide what act an "
        "entry records.",
        "Not a kind of act, and not a judgement about the entry: a "
        "statement about the classifier. The text is there to read and the "
        "entry is indexed, dated and placed like any other.",
        authority=RECORD),
}


def label(code: str) -> str:
    return TYPE_LABELS.get(code, code)


def term(code: str) -> dict | None:
    """One term, with its label folded in, or None for an unknown code."""
    t = TERMS.get(code)
    if not t:
        return None
    return {"code": code, "label": label(code), **t}


def all_terms() -> list[dict]:
    """Every term, alphabetically by the label a reader sees."""
    return sorted((term(c) for c in TERMS), key=lambda t: t["label"].lower())


def missing_definitions() -> set[str]:
    """Act types the ETL knows and this module has not defined.

    The suite asserts this is empty, so adding a type to
    etl.itemtypes.TYPE_LABELS without writing its sentence fails the tests
    rather than shipping a page with a blank on it.
    """
    return set(TYPE_LABELS) - set(TERMS)


def undefined_codes() -> set[str]:
    """...and the reverse: a definition for something the ETL never emits,
    which would be a page about an act this corpus does not contain."""
    return set(TERMS) - set(TYPE_LABELS)
