"""Module-level constants: labels, vocabularies, and the column lists that
templates and routes read.

Moved verbatim out of app.py. Nothing here computes; if a value needs a
connection or a request it does not belong in this module.
"""
from __future__ import annotations

import re

from etl import itemtypes

from . import searchlib

ISSUE_TYPES = ["wrong_date", "wrong_location", "wrong_identity",
               "text_error", "broken_link", "duplicate", "other"]
ISSUE_LABELS = {
    "wrong_date": "Wrong or misparsed date",
    "wrong_location": "Wrong location",
    "wrong_identity": "Wrong identity (wrongly combined or split)",
    "text_error": "Error in the text",
    "broken_link": "Broken link",
    "duplicate": "Duplicate record",
    "other": "Other",
}
# every reportable entity: kind -> (table, slug column, URL prefix). Kinds
# without a table (derived pages) accept the slug as-is, length-capped.
FLAG_LOOKUP = {
    "entry": ("entries", "slug", "/entry/"),
    "person": ("persons", "slug", "/person/"),
    "place": ("locations", "slug", "/place/"),
    "volume": ("volumes", "volume_code", "/volume/"),
    "family": (None, None, "/family/"),
    "office": (None, None, "/office/"),
}
CONFIDENCE_HELP = {
    "exact": "Date stated explicitly in the source and verified.",
    "inferred": "Date reconstructed from regnal year and/or feast day; "
                "believed correct but not stated verbatim in the source.",
    "uncertain": "Date could not be reliably determined; treat with caution.",
}
CONFIDENCE_ORDER = searchlib.CONF_CODES   # one confidence vocabulary (searchlib owns it)
# The same three words, of a LIFE rather than of a date. A band of a pooled
# record is anchored by a death the rolls state, by one they imply, or by
# nothing at all, and there is no fourth thing it can be.
LIFE_HELP = {
    "exact": "The rolls state it: a wife called late, or a widow taking her"
             " dower. A death is an upper bound, never a death date.",
    "inferred": "The rolls imply it: an heir named, or a widow's dower."
                " Either can be enrolled in a man's lifetime.",
    "uncertain": "Nothing anchors these years. They are separated from the"
                 " band above only by a death the rolls record before them.",
}
TYPE_LABELS = itemtypes.TYPE_LABELS
# Above this many other entries, 'also at this place' is noise rather
# than a finding: the chancery sat at Westminster for whole reigns.
SAME_PLACE_MAX = 40

# What a related enrolment IS, in the reader's words. etl.entrylinks builds two
# kinds of row and they are not the same claim: a repetition is the chancery
# enrolling one act twice, a citation is this entry naming the earlier act it
# acts on. Nine tenths of what used to sit here was neither, just one printed
# page scanned twice, and the judging pass throws that away.
REPETITION_LABELS = {
    "duplicate": "Enrolled again, same words",
    "rewrite": "Enrolled again, reworded",
    "reissue": "Issued again later",
}
# A citation reads one way round. These are etl.entrylinks.RELATION_WORDS, in
# its order: what the citing entry does to the cited one, then what the cited
# one had done to it. Keeping the same strings means the badge and the note the
# module wrote cannot disagree.
CITATION_LABELS = {
    "confirmation": ("Confirms", "Confirmed by"),
    "exemplification": ("An official copy of", "Copied out again by"),
    "revocation": ("Revokes or replaces", "Revoked or replaced by"),
    "recital": ("Recites", "Recited by"),
}
# Where a repetition sits is what makes it mean something different.
SCOPE_WORDS = {
    "same_roll": "on the same roll",
    "same_series": "in another volume of this series",
    "across_series": "on a different roll",
}
# How far a printed footnote could be followed, in words rather than in a code.
# etl.pagecites reads "[Calendar of Patent Rolls, 1232-1247, p. 374.]" and says
# where that lands; a reader is owed the difference between "we hold this and
# here it is" and "we do not hold this at all", so each outcome is named.
PAGE_CITE_WORDS = {
    "entry": "the act itself",
    "page": "the printed page",
    "volume": "the volume, not the page",
    "series": "the series, no volume identified",
    "not_held": "not held here",
}

# Why one record is thought to hold more than one person is not one answer, and
# the page used to give the editors' answer for all of them. Of the rows in
# person_splits.csv the volume editors wrote 46; the rest come from parentage
# and dates, from an authority match nobody has checked, or from two index
# headwords. Crediting a printed index for a reading taken from dates is a
# claim the file does not support, so each pass says its own piece.
SPLIT_REASONS = {
    "etl.kinship": "The entries name more than one parent for this person, and"
                   " the years each parentage is attested in fall too far apart"
                   " for one lifetime.",
    "etl.personsplit": "The printed index heads these spellings separately, so"
                       " they are two names being read as one.",
    "index": "The volume editors distinguish these people in their own indexes.",
    "lead": "An external authority record matches this name and these dates."
            " That is a lead to check, not a finding.",
    "etl.personsplit.deaths": "The rolls bury a man of this name and then name"
                              " one alive, with another wife.",
}
# The band proposer's rows are the Lifetimes roster, which prints them with the
# entry each death was read from. Listing them again as members would say the
# same thing twice in one panel, which is the thing this page keeps having to
# take back out; a curator who CONFIRMS one has made a different statement, and
# that one is listed.
ROSTER_PROPOSER = "etl.personsplit.deaths"
# The two Chancery enrolment series in this corpus, with the standard diplomatic
# distinction and their National Archives series codes (facts, not commentary).
RECORD_SERIES = {
    "patent": {"series": "C 66", "note": "The king's ‘open’ letters, sealed"
               " so the seal hangs free and the text can be shown to anyone:"
               " grants of land, office, liberty, protection and pardon."},
    "close": {"series": "C 54", "note": "Letters ‘closed’, folded and"
              " sealed shut, addressed to a named person: royal orders and writs,"
              " with private deeds enrolled for safe keeping."},
    # Six of the eight series were listed by name and entry count with nothing
    # said about what they ARE, so the page that exists to explain the record
    # classes explained a quarter of them. The manuscript class is the one The
    # National Archives uses, so a reader can walk from here to the original.
    "fine": {"series": "C 60", "note": "The money side of the same chancery:"
             " offerings and payments made to the king for a grant, a wardship,"
             " a marriage or a licence, and the orders to the escheators that"
             " followed from them."},
    "charter": {"series": "C 53", "note": "The most solemn grants, made in"
                " perpetuity and witnessed: liberties, markets and fairs, and"
                " confirmations of earlier charters."},
    "liberate": {"series": "C 62", "note": "Orders to the Exchequer to pay out:"
                 " wages, alms, building works and the king's household"
                 " expenses, so this is where the crown's spending is written"
                 " down."},
    "papal": {"series": "", "note": "Not an English series at all. Calendared"
              " from the papal registers at the Vatican, these are letters and"
              " petitions concerning England and Wales, dated by the pope's"
              " own regnal year and only placed beside an English reign to put"
              " them in time."},
    "ipm": {"series": "C 132 to C 142", "note": "Inquisitions taken on a"
            " tenant's death, before a jury, to establish what he held of the"
            " king, by what service, and who the heir was. The nearest thing"
            " these records have to a census of landholding."},
    "inq-misc": {"series": "C 145", "note": "Inquisitions ordered for every"
                 " other reason: trespasses, franchises, wrecks, the state of"
                 " a bridge or a gaol. A miscellany by definition, and the"
                 " smallest series here."},
}
# Authoritative reference guides (verified reachable), for the standard forms.
RECORD_GUIDES = [
    {"label": "The National Archives: research guides",
     "url": "https://www.nationalarchives.gov.uk/help-with-your-research/research-guides/"},
    {"label": "The National Archives: medieval political history (Chancery enrolments)",
     "url": "https://www.nationalarchives.gov.uk/help-with-your-research/research-guides/medieval-political-history/"},
]
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
MONTH_NAMES = ["", "January", "February", "March", "April", "May", "June",
               "July", "August", "September", "October", "November", "December"]
# Entry columns safe to render / serialize. source_proxy_url is deliberately absent.
ENTRY_COLS = ("e.id, e.slug, e.volume_id, e.location_id, e.membrane,"
              " e.source, e.source_url, e.source_ref,"
              " e.raw_date_text, e.entry_date, e.date_confidence, e.year, e.month,"
              " e.regnal_year, e.feast_day, e.raw_location_text, e.entry_text,"
              " e.entry_order, e.primary_type, e.n_items")

