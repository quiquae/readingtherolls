"""Reading the printed General Index: subject lines, note repair, fragment
detection and the grouping shown on /person/{slug}/index. Moved out of
web/app.py unchanged.
"""
from __future__ import annotations

import json
import re

from etl.db import table_exists
from etl.relations import KIN_WORDS, TITLE_WORDS
from etl.textnorm import misreading_of

from .db import row_get
from .textfmt import plain_dashes


def _index_subjects(conn, entry_id: int) -> list:
    """The headings the volume's editors filed this entry's PAGE under, each
    with the one evidence word it earned.

    The editors indexed a page and the median scanned page carries six
    entries, so a heading normally reaches a neighbour too, and that is
    `inferred`. Where the cited page holds exactly ONE entry the heading can
    only be about this one, and that is `exact`. Rows written before the
    build recorded a confidence read as `inferred`, which is the weaker of
    the two and therefore the safe reading of a missing value."""
    if not table_exists(conn, "entry_subjects"):
        return []
    has_conf = "confidence" in {r[1] for r in conn.execute(
        "PRAGMA table_info(entry_subjects)")}
    col = "confidence" if has_conf else "NULL AS confidence"

    # TWO DIFFERENT QUESTIONS, BOTH WORTH ANSWERING.
    #
    # `confidence` above says how the EDITORS cited it: a page (inferred,
    # 249,694 rows) or a single entry (exact, 1,923). `verdict` says what this
    # entry's own TEXT does about it, which etl.tagconfidence measured across
    # the corpus. They disagree usefully. A licence to crenellate a manor was
    # filed under "Murage" because the murage grant is printed on the same
    # page; the citation is real, and this is not the entry it is about.
    #
    # Joined on the slug because every one of the 4,000 distinct subjects
    # sampled resolves to a taxonomy tag_id that way.
    tag_conf = {}
    if table_exists(conn, "entry_tag") and "confidence" in {
            r[1] for r in conn.execute("PRAGMA table_info(entry_tag)")}:
        tag_conf = {r[0]: r[1] for r in conn.execute(
            "SELECT tag_id, confidence FROM entry_tag WHERE entry_id = ?",
            (entry_id,))}

    # The subject's own page, where it has one: a search link is refused to
    # crawlers by robots.txt, so 120,465 counted entries linked their
    # headings to nowhere a search engine may go.
    has_tax = table_exists(conn, "taxonomy")
    # and only where the page holds a counted entry: a heading filed against
    # second readings alone has no page (3,407 links on 3,221 of them)
    from .spine import tag_entry_counts
    counted = tag_entry_counts(conn) if has_tax else {}
    out = []
    for r in conn.execute(
            f"SELECT DISTINCT subject, {col} FROM entry_subjects"
            " WHERE entry_id = ? ORDER BY subject LIMIT 8", (entry_id,)):
        subject = r["subject"]
        slug = re.sub(r"[^a-z0-9]+", "-", subject.lower()).strip("-")
        page = has_tax and (counted.get(slug) or not counted) and conn.execute(
            "SELECT 1 FROM taxonomy WHERE tag_id = ?", (slug,)).fetchone()
        out.append({"subject": subject,
                    "confidence": (row_get(r, "confidence") or "inferred"),
                    "verdict": tag_conf.get(slug),
                    "tag_id": slug if page else None})
    return out


# A continuation head ("Despenser, Hugh le, the elder-cont.") repeats an index
# entry at the top of the next column. It is the same man, not another one.
_INDEX_CONT_RE = re.compile("\\s*[-\u2013\u2014,]?\\s*\\bcont\\b\\.?.*$", re.I)


_INDEX_TRIM_RE = re.compile("[\\s,.;:\\-\u2013\u2014]+$")


def _index_note(text: str | None) -> str:
    """One of the editors' own distinguishers, cleaned of index machinery.

    The dashes come from the printed page and the OCR of it; the site sets a
    break as a comma, so they are rewritten rather than passed through.
    """
    s = _INDEX_CONT_RE.sub("", (text or "").strip())
    return _INDEX_TRIM_RE.sub("", plain_dashes(s)).strip()


# A word cut by a line break, and the text the harvest glued on after it. The
# next line of a printed index column is very often the next HEADWORD.
_INDEX_BREAK_RE = re.compile(r"(?<=\w)-\s+\S.*$")


# "<capacity> of <somebody or somewhere>", the shape most distinguishers take.
_INDEX_CAPACITY_RE = re.compile(r"^(?P<title>[A-Za-z']+)\s+of\s+(?P<of>.+)$")


def _repair_index_note(text: str, office) -> str:
    """The editors' distinguisher as they printed it, or "" if it cannot be read.

    What arrives here is OCR of a printed index column, and it arrives damaged
    in three ways this can settle and one it cannot:

      "carl of Pembroke. lord of"   c read for e, and a capacity whose place
                                    never made it onto the line
      "earl of Pem- Haughley"       a word broken at the column edge with the
                                    NEXT HEADWORD glued to it

    Nothing here is guessed from the string alone. A damaged capacity word is
    repaired only where exactly one title word it could be
    (`etl.relations.TITLE_WORDS`, one or two letters out) names a dignity THE
    CORPUS ITSELF HOLDS -- "carl" reads equally as earl or vicar, and only the
    earl of Pembroke exists. A break is cut only where the cut leaves a
    dignity the corpus holds, so "Newcastle-on- Tyne" is left whole. A
    fragment that survives neither test is dropped rather than printed: a
    reader must not be shown scan damage as though the editors had written it.

    `office(name)` is the corpus's answer to "is this a dignity, and what is it
    called": the fasti, folded, so "earl of Pem" comes back "Earl of Pembroke".
    """
    out: list = []
    for frag in re.split(r"\s*[.;]\s*", text or ""):
        frag = frag.strip().strip(",")
        if not frag:
            continue
        cut = _INDEX_BREAK_RE.sub("", frag).strip()
        if cut != frag and office(cut):
            frag = cut                     # the break was the column's, not a name's
        if re.search(r"\bof$", frag):
            continue                       # a capacity the line never finished
        m = _INDEX_CAPACITY_RE.match(frag)
        if not m:
            out.append(frag)
            continue
        title, rest = m.group("title"), m.group("of")
        if title.lower() in KIN_WORDS:
            out.append(frag)               # "son of John de": kin, not a dignity
            continue
        if title.lower() not in TITLE_WORDS:
            named = {office(f"{t} of {rest}") for t in TITLE_WORDS
                     if misreading_of(title.lower(), t)}
            named.discard(None)
            if len(named) != 1:
                continue                   # unreadable, and not ours to guess
            out.append(next(iter(named))[:1].lower() + next(iter(named))[1:])
            continue
        known = office(frag)
        out.append(known[:1].lower() + known[1:] if known else frag)
    return ", ".join(dict.fromkeys(out))


_A_FRAGMENT = re.compile(
    r"\b(?:to|of|in|on|at|by|for|with|and|the|an?|from|as|his|her|their"
    # the name particles, which break a description in the same place: an
    # index line reading "son of John de" was cut before the surname.
    r"|de|del|le|la|du|van|atte)$", re.I)


# How many distinguishers to print before the rest go to the citations page.
# Measured over the served corpus: of the 131,409 names carrying at least one
# complete distinguisher, 97.11% carry three or fewer, so three prints the
# whole of it for all but 3,799 names. Hugh le Despenser has seventeen and
# they ran on as a paragraph -- "earl of Winchester, his son, justice of the
# forest this side, lord, the elder, ..." -- which is the "SO MUCH RANDOM
# TEXT" the owner meant. The remainder is counted, never dropped silently.
INDEX_NOTES_SHOWN = 3


def _is_a_fragment(note: str) -> bool:
    """A printed-index description cut off before it said anything.

    "They call this person gift to" is on a live person page, and the owner's
    verdict on the paragraph holding it was "SO MUCH RANDOM TEXT THAT DOESN'T
    MAKE SENSE!!!!!!". It is not a description; it is the head of one, sheared
    off where the column broke or the scan gave out.

    Measured over the 200,000 descriptions in the served corpus, 47,420 of
    them (23.7%) end in a function word, and the pattern is unmistakable in
    the frequency list: "wife of" 2,527, "son of" 2,221, "abbot of" 989,
    "parson of" 901, "earl of" 567. Every one of those is a real distinguisher
    with its object missing, so none of them can be printed as a description
    of anybody. A closed grammatical class does the test, so it needs no
    vocabulary file and cannot go stale with the corpus.
    """
    return bool(_A_FRAGMENT.search((note or "").strip().rstrip(".,;:").strip()))


_OPENS_ON_A_PARTICLE = re.compile(
    # NOT "the" or "and". "the elder" and "the younger" are the editors'
    # own distinguishers, the very thing this page exists to show, and
    # dropping them cost test_a_head_cut_off_by_a_column_break_is_not_a
    # _second_person its evidence. Only the NAME particles are cuts.
    r"^(?:de|del|le|la|du|van|atte)\s+\w", re.I)

# "his wife", "his brother", "her son": the index is describing somebody
# ELSE'S relation to this person, so printing it as what the editors call
# THIS person says the wrong thing about the wrong man. Only 112 of 60,000
# descriptions open this way, so nothing much is lost and what is lost was
# wrong.
_SOMEBODY_ELSES_RELATION = re.compile(r"^(?:his|her|their)\s+\w", re.I)


def _drop_cut_pieces(note: str) -> str:
    """Keep the parts of a note that are not sheared, drop the parts that are.

    _is_a_fragment tests the END of a string, and the index column runs two
    lines together often enough that the shear lands in the MIDDLE:
    "son of Henry de, Petfeld" is "son of Henry de" with the head of the next
    entry stuck on, and "Henry de, earl" is the same fault the other way up.
    Tested at the end, neither looks cut, so /person/henry-de-percy printed
    both and told the reader the editors call this person "Henry de".

    Each comma-separated piece is tested on its own and the survivors are
    rejoined, so "son of Henry de, Petfeld" keeps Petfeld and loses the
    shear, while "knight, Elizabeth, late Petrisham" is untouched. A trailing
    bracket is index machinery ("third earl [") and goes with it.

    A piece that OPENS on a name particle is the other half of the same
    shear: "de Osgodby", "le the younger". Measured over 60,000 index
    descriptions, 1,990 of them (3.3%) begin that way and they are surname
    tails. A piece opening on "of" is NOT dropped, because 6,934 of them
    (11.6%) are the editors' ordinary place qualifier -- "of Southampton,
    merchant", "of Yarmouth" -- and throwing those away would lose real
    evidence to catch a few cuts.
    """
    pieces = [x.strip().rstrip("[").strip() for x in (note or "").split(",")]
    keep = [x for x in pieces
            if x and not _is_a_fragment(x)
            and not _OPENS_ON_A_PARTICLE.match(x)
            and not _SOMEBODY_ELSES_RELATION.match(x)]
    return ", ".join(keep)


def _index_summary(groups: list, rows, office) -> dict:
    """What a person's printed-index citations amount to, in one line's worth.

    Seven rows of near-identical apparatus above the entries a reader came for
    is not evidence they can use. The counts, the spellings, the editors' own
    distinguishers, and the one question the apparatus actually answers, which
    is whether the editors separated two men of this name: a volume's General
    Index that prints the SAME headword twice with two different capacities is
    its editor saying there were two. Counted, not guessed, and said about the
    index rather than about the person, because who this record holds is the
    conflation panel's question and it is answered there.
    """
    by_volume: dict = {}
    unreadable = 0
    for r in rows:
        note = _index_note(r["description"])
        if not note:
            continue
        fixed = _repair_index_note(note, office)
        if not fixed:
            unreadable += 1
            continue
        by_volume.setdefault(r["volume_ia_id"], set()).add(fixed)
    notes: dict = {}
    for g in groups:
        for n in g.get("notes") or []:
            if _is_a_fragment(n):
                continue
            notes[n] = notes.get(n, 0) + g["citations"]
    return {
        "citations": sum(g["citations"] for g in groups),
        "volumes": len({r["volume_ia_id"] for r in rows}),
        "headwords": len(groups),
        "notes": sorted(notes, key=lambda n: (-notes[n], n))[:INDEX_NOTES_SHOWN],
        "notes_more": max(0, len(notes) - INDEX_NOTES_SHOWN),
        "separating": sum(1 for v in by_volume.values() if len(v) > 1),
        "unreadable": unreadable,
    }


def _printed_index_groups(rows, office=None) -> list[dict]:
    """The printed-index rows for one person, folded into the forms the
    editors filed the name under.

    Fifty five rows all reading "Despenser, Hugh le", one per volume, each
    with its own run of page numbers, is a wall nobody reads: it looks like
    fifty five people. One line per headword, carrying a real count over every
    row it folds and the distinguishers the editors themselves used, is the
    same evidence in a shape that can be read. Page numbers stay as hover
    provenance, wanted on demand and not while scanning.
    """
    groups: dict = {}
    for r in rows:
        try:
            pages = json.loads(r["page_refs"] or "[]")
        except ValueError:
            pages = []
        key = (r["headword"], r["forename"] or "", r["county"] or "")
        g = groups.setdefault(key, {
            # A HEADWORD CAN BE CUT TOO. _is_a_fragment was written for the
            # description and applied only there, so a head sheared at the
            # column break was still printed as a name the editors used:
            # /person/henry-de-percy said they call this person "Henry de",
            # and another line read "John son of, of Long Petreston". 11,812
            # distinct heads end in a dangling particle, over 50,336 index
            # rows, led by "John de" at 4,134 and "William de" at 3,315.
            #
            # The citation underneath is real and is kept; what is dropped is
            # the claim that the fragment is what anybody was called. The same
            # closed grammatical class does the test, so it stays in step with
            # the description side and needs no list to maintain.
            "head_is_cut": _is_a_fragment(r["headword"] or ""),
            "headword": r["headword"], "forename": r["forename"],
            "county": r["county"], "citations": 0, "volumes": set(),
            "pages": {}, "note_counts": {}})
        g["citations"] += len(pages)
        g["volumes"].add(r["volume_ia_id"])
        if pages:
            g["pages"].setdefault(r["volume_ia_id"], []).extend(pages)
        note = _index_note(r["description"])
        if note and office is not None:
            note = _repair_index_note(note, office)
        if note:
            g["note_counts"][note] = g["note_counts"].get(note, 0) + len(pages)
    out = []
    for g in groups.values():
        # A head cut short by a column break ("the elder, earl of Win-") is the
        # same head as its longer twin, so it lends the twin its citations
        # rather than standing beside it as a second person.
        kept: list = []
        for text, n in sorted(g["note_counts"].items(),
                              key=lambda kv: (-len(kv[0]), -kv[1])):
            low = text.lower()
            host = next((k for k in kept if k[0].lower().startswith(low)), None)
            if host:
                host[1] += n
            else:
                kept.append([text, n])
        # THE SAME TEST THE SUMMARY ALREADY USES. _is_a_fragment was applied
        # when counting notes for the one-line summary and not here, so the
        # per-spelling list still printed the sheared ones and
        # /person/henry-de-percy said the editors call this person "Henry
        # de", "John son of" and "lord de". One test, both places.
        g["notes"] = [c for c in
                      (_drop_cut_pieces(t)
                       for t, _ in sorted(kept, key=lambda kv: -kv[1]))
                      if c]
        g["pages"] = " · ".join(
            f"{v}: {', '.join(str(p) for p in sorted(set(pp)))}"
            for v, pp in sorted(g["pages"].items()))
        g["n_volumes"] = len(g.pop("volumes"))
        g.pop("note_counts")
        out.append(g)
    out.sort(key=lambda g: (-g["citations"], g["headword"]))
    return out
