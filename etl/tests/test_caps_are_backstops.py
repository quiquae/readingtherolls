"""Every numeric cap in the code has to say what happens when it is reached.

WHY

A cap silently decided who exists. `etl.persons.MAX_PERSONS` was 150,000, with
a comment calling it "far above the expected ~100k". The corpus reached
177,273 people. Persons are sorted by how many entries name them and then
truncated at the cap, so it was cutting the BOTTOM of that order: exactly the
single-mention people the module promises to keep. William de Twamhull was
read correctly off the heading of his own inquisition and dropped for
appearing once, and so were two others in that entry.

Nothing failed. That is the whole difficulty. **A truncated list looks exactly
like a complete one**, so the loss is invisible from the outside and stays
invisible for as long as nobody counts. `etl.people.extract_relationships` had
the same fault and announced it plainly, reporting that it had created exactly
40000 people, and a round number is a cap being struck rather than a corpus
being read.

WHAT THIS ASKS

Not "is the number big enough", which nobody can answer in the abstract. It
asks the author to say which KIND of cap it is, because the two kinds have
opposite failure modes:

  drops     reaching it loses data, and the loss is silent. These must be
            absurd rather than merely large, and something must watch them.
  bounds    reaching it costs work, not data: a page shows fewer rows, a
            comparison gives up, a fetch stops. Reaching one is a decision,
            not a bug.

A cap this file does not know about fails, which is the point: the next one
cannot be added without answering the question.
"""
import ast
import os
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
SKIP = {".git", "node_modules", "__pycache__", ".claude", "REF", "work",
        ".venv", "venv", "site-packages", ".mypy_cache", ".pytest_cache"}
# Named like a limit, and big enough that somebody chose it.
CAPWORD = re.compile(r"(?i)(max|cap|limit|top|most|budget|backstop|ceiling)")
SELECT_RE = re.compile(r"(?is)\bselect\b")
SQL_LIMIT = re.compile(r"(?i)\blimit\s+(\d+)")
ORDER_BY = re.compile(r"(?is)\border\s+by\b")
FLOOR = 1000

# file:NAME -> (kind, why). `drops` means reaching it loses data.
KNOWN = {
    "scripts/shots.py:MAX_PX": (
        "bounds", "how tall a screenshot PNG is allowed to be. Nothing is"
        " measured from the image: the page's true scrollHeight is read"
        " BEFORE the capture and written into the report, so the one entry"
        " that renders 886,105px tall is reported at 886,105px and merely"
        " photographed down to 6,000. Raising it costs disk and nothing"
        " else; reaching it loses no fact, only a view of one"),
    "scripts/a_column_that_says_nothing.py:restatements(screen=)": (
        "bounds", "how many rows the RANDOM screen draws when proposing which"
        " column pairs might restate each other. It bounds the search and not"
        " the answer: every pair the screen proposes is then counted over every"
        " row of the table, so each share printed is exact. Reaching it can"
        " only leave a candidate unproposed, never print a wrong figure. It"
        " was `limit 3000` with no ORDER BY, which is the first 3,000 rows in"
        " insertion order rather than a sample, so a column restating another"
        " only in the volumes ingested first read as a corpus-wide"
        " restatement"),
    "scripts/archive/authority_refine.py:SQL LIMIT 2000": (
        "archived", "how many Wikidata items one SPARQL ask for a subclass tree"
        " returns. A tree with more than 2,000 members is silently cut, and"
        " the query says nothing about having been cut, so this is a drop and"
        " not a bound. It reaches nothing today: the script is under"
        " `scripts/archive/` and nothing in the project calls it but that"
        " directory's own README (checked 25 November). Classified rather"
        " than exempted, because a cap that would lose data is a fact about"
        " the code whether or not anything runs it, and an audit that skips a"
        " directory is an audit with a blind spot of that shape. `archived`"
        " is the honest third kind: it WOULD drop, and it is out of reach only"
        " while nothing calls the file, which"
        " `test_an_archived_cap_is_only_safe_while_nothing_calls_it` asks"),
    "scripts/ocr_failure_kinds.py:english_vocab(limit=)": (
        "bounds", "how many of the corpus's commonest words count as its"
        " English vocabulary when scoring how badly a volume reads. Reaching"
        " it means a rarer real word is not recognised, so the volume's"
        " `english` share reads as a FLOOR and it can only be classified"
        " more pessimistically -- 'poor characters' rather than 'ordinary"
        " noise'. No volume is dropped from the report and no entry is"
        " touched; the pass only reads"),
    "mem_chunk.py:DEFAULT_MAX": (
        "bounds", "how many bytes of memory files go in one paste. pack()"
        " reads `if cur and cur_len + n > max_bytes`, so a file larger than"
        " the cap still gets a chunk to itself rather than being skipped:"
        " reaching it makes more chunks, never fewer files"),
    "web/facsimile.py:_FACS_MAX_W": (
        "bounds", "how wide a web-sized leaf JPEG is downscaled to. The"
        " source scan is untouched and the deep-zoom proxy still serves full"
        " resolution, so nothing about the page image is lost, only its"
        " delivered size"),
    # `web/spine.py:entries_index(cap=)` used to belong here and is gone. It
    # sampled one dated entry in N above 1,500, which is below what real
    # people hold, and returned a `capped` flag that no page ever rendered.
    # Nothing called it: the client-side timeline brush it fed was replaced
    # by the timebar, which re-queries the route instead. Deleted rather
    # than classified, because the honest classification was "drops, set
    # near a plausible figure", which is the fault this file exists to catch.
    "etl/headrefusal.py:MAX_REDATED": (
        "bounds", "how many entries one run of the head refusal may re-date."
        " NOTHING is truncated at it: `proposals` raises TooManyToRedate and"
        " the run processes zero rows, so exceeding it is an error and not a"
        " shorter list. It is a tripwire on the predicate rather than a"
        " limit on the work -- 789 measured on the served corpus of"
        " 2026-09-29, and it was 877 the hour before"
        " `parse_calendar.head_prints_a_range` stopped a page spread being"
        " read as a contradiction. A move of that size is exactly what this"
        " number exists to make somebody look at"),
    "etl/regnalturnover.py:MAX_REDATED": (
        "bounds", "how many entries one run of the regnal-turnover repair may"
        " re-date. NOTHING is truncated at it: `proposals` raises"
        " TooManyToRedate and the run processes zero rows, so exceeding it is"
        " an error and not a shorter list. It is a tripwire on the predicate"
        " rather than a limit on the work -- 17,032 measured on the served"
        " corpus of 2026-09-29, against 17,344 that `etl.aalt.reigns`"
        " measured for the same fault before any of it was repaired. Set a"
        " little above the largest figure anybody has measured rather than at"
        " a round number, because the point is to make somebody look when"
        " `settle_regnal_years`, `_in_turnover` or `regnal_start` changes"
        " meaning"),
    "etl/regnalturnover.py:MAX_REACHED": (
        "bounds", "how many entries one run of the turnover reach may re-date."
        " NOTHING is truncated at it: `reach_proposals` raises TooManyToReach"
        " and the run processes zero rows, so exceeding it is an error and not"
        " a shorter list. Set, like regnalmisread's MAX_HELD, AT the size of"
        " the class the reach is drawn from -- the 606 entries of the served"
        " corpus of 2026-10-02 a year early at a turnover the first repair"
        " could not act on, against 242 their own pages settle. Every reached"
        " entry is one of those rows, so a breach means the class itself has"
        " changed meaning"),
    "etl/regnalturnover.py:MAX_MISREAD": (
        "bounds", "how many rows one run of the reign pass may weigh. NOTHING"
        " is truncated at it: `misread_proposals` raises TooManyMisread and"
        " the run processes zero rows, so exceeding it is an error and not a"
        " shorter list. Set AT the size of the class -- the 1,124 rows of the"
        " served corpus of 2026-10-03 filed under the predecessor of their"
        " volume's reign after the volume had printed its own and not claimed"
        " by the reach, against 686 their own pages settle -- so a breach"
        " means the reign guard or the successor table has changed meaning"),
    "etl/regnalturnover.py:MAX_RANGED": (
        "bounds", "how many acts one run of the range pass may re-date."
        " NOTHING is truncated at it: `range_proposals` raises TooManyRanged"
        " and the run processes zero rows, so exceeding it is an error and not"
        " a shorter list. Set AT the size of the class -- the 472 dated acts"
        " of the served corpus of 2026-11-18 under a printed range head that"
        " still carry the date its second number gives them, against 199"
        " their own page re-dates -- so a breach means the range reading or"
        " the page witness has changed meaning"),
    "etl/regnalturnover.py:MAX_IOWA": (
        "bounds", "how many dated Iowa rows one run of the --iowa pass may"
        " re-date. NOTHING is truncated at it: `iowa_proposals` raises"
        " TooManyIowa and the run processes zero rows, so exceeding it is an"
        " error and not a shorter list. Set AT the size of the class -- the"
        " 109 dated Iowa rows outside their book's printed years on the"
        " served corpus of 2026-11-19, all read on their scans, against 88"
        " their pages read on the PDFs re-date on 2026-11-21 -- so a breach"
        " means the seen ledger or the page reader has changed meaning"),
    "etl/regnalmisread.py:MAX_CORRECTED": (
        "bounds", "how many entries one run of the misread-numeral repair may"
        " correct. NOTHING is truncated at it: `proposals` raises"
        " TooManyToCorrect and the run processes zero rows, so exceeding it"
        " is an error and not a shorter list. Unusually, this one is not set"
        " above the figure measured but AT the size of the class the"
        " proposals are drawn from -- 6,704, every row"
        " `etl.aalt.reader.settle_regnal_years` calls `refused` on the served"
        " corpus of 2026-09-29, against 4,833 acted on. No run can"
        " legitimately exceed it, because every proposal is one of those"
        " rows, so a breach means `regnal_of_date`, `reign_year_exact` or"
        " `regnal_start` has changed meaning"),
    "etl/regnalmisread.py:MAX_REDATED": (
        "bounds", "how many entries one run of the margin-year re-dating may"
        " move. NOTHING is truncated at it: `redate_proposals` raises"
        " TooManyToRedate and the run processes zero rows, so exceeding it is"
        " an error and not a shorter list. Set, like MAX_CORRECTED beside it,"
        " AT the size of the class the proposals are drawn from -- the 123"
        " rows `_settled_by_its_run` outvotes on the served corpus of"
        " 2026-09-30, against 121 re-dated. Every re-dating is one of those"
        " rows, so a breach means `reign_year_exact`, `_same_head` or the"
        " vote has changed meaning"),
    "etl/regnalmisread.py:MAX_UNITS": (
        "bounds", "how many entries one run of the units-digit re-dating may"
        " move. NOTHING is truncated at it: `units_proposals` raises"
        " TooManyUnitsToRedate and the run processes zero rows, so exceeding"
        " it is an error and not a shorter list. Set, like MAX_REDATED beside"
        " it, AT the size of the class the proposals are drawn from -- the 258"
        " rows too far from their own date for the number repair, in a run"
        " that settles, whose margin year differs from the run's year in the"
        " units digit alone, on the served corpus of 2026-10-01, against 124"
        " re-dated. Every re-dating is one of those rows, so a breach means"
        " the class itself has changed meaning"),
    "etl/regnalmisread.py:MAX_HELD": (
        "bounds", "how many undated entries one run of the held-back dating"
        " may date. NOTHING is truncated at it: `held_proposals` raises"
        " TooManyToDate and the run processes zero rows, so exceeding it is an"
        " error and not a shorter list. Set, like MAX_REDATED beside it, AT"
        " the size of the class the proposals are drawn from -- the 1,832"
        " undated rows `survey` puts in `undated` on the served corpus of"
        " 2026-09-30, against 235 dated. Every dating is one of those rows,"
        " so a breach means the class itself has changed meaning"),
    "etl/regnalmisread.py:MAX_HEADS": (
        "bounds", "how many entries one run of the head re-dating (`--heads`)"
        " may move. NOTHING is truncated at it: `head_proposals` raises"
        " TooManyHeads and nothing is written, so exceeding it is an error and"
        " not a shorter list. Set, like MAX_HELD beside it, AT the size of the"
        " class the proposals are drawn from -- the 24,230 rows `_bracketed`"
        " admits on the served corpus of 2026-10-03, against 9,778 their own"
        " pages settle. Every re-dating is one of those rows, so a breach"
        " means the bracket, `reign_year_exact` or `real_date` has changed"
        " meaning"),
    "etl/collapsedday.py:MAX_DAYS": (
        "bounds", "how many acts one run of the collapsed day's repair may"
        " give the day printed beside them. NOTHING is truncated at it:"
        " `proposals` raises TooManyDays and nothing is written, so exceeding"
        " it is an error and not a shorter list. Set AT the size of the class"
        " the proposals are drawn from -- the 24,971 acts the reader placed on"
        " their own leaf carrying another act's day on the served corpus of"
        " 2026-10-04, against 16,310 the three readings settle. Every"
        " proposal is one of them, so a breach means the reader or the parser"
        " has changed meaning"),
    "etl/collapsedday.py:MAX_PLACES": (
        "bounds", "how many acts one run of `etl.collapsedday --places` may"
        " give the place printed beside them. NOTHING is truncated at it:"
        " `place_proposals` raises TooManyPlaces and nothing is written. Set"
        " AT the class: the 7,004 acts the day ledger holds whose own margin,"
        " read in printed order, names another place than the one they carry,"
        " on the served corpus of 2026-10-05. Every proposal is one of them,"
        " so a breach means the class has changed meaning"),
    "etl/persons.py:MAX_PERSONS": (
        "drops", "people are sorted by how many entries name them and cut"
        " here, so the cap silences the single-mention ones first. Watched by"
        " etl.verify.check_the_person_cap_is_not_binding"),
    "etl/people.py:extract_relationships(max_new=)": (
        "drops", "a woman named only as somebody's wife exists only if this"
        " pass creates her"),
    "web/facsimile.py:_FACS_MAX_W": (
        "bounds", "the width a scanned leaf is downscaled to for the web."
        " The cached source bytes and the full-resolution scan at the"
        " Internet Archive are untouched, so nothing is lost by reaching it"),
    "web/spine.py:entries_index(cap=)": (
        "bounds", "the timeline brush's client-side preview. Over the cap it"
        " samples EVENLY across the year span rather than taking the first N,"
        " so no part of a life goes dark, and person_entries still serves"
        " every entry. This is the shape MAX_PERSONS lacked: a reachable"
        " source of truth behind the sample"),
    "etl/aalt/discover.py:wayback_index(limit=)": (
        "bounds", "how much of a Wayback index to read before giving up"),
    "etl/iiif.py:MAX_LEAF": (
        "bounds", "a page number this high is a malformed request, not a book"),
    "etl/soldiers.py:CAP": (
        "bounds", "how many rows of an external roll to fetch at once"),
    "etl/aalt/index_parser.py:_extract_refs(max_page=)": (
        "bounds", "a printed index page number above this is an OCR misread,"
        " not a page"),
    "etl/aalt/index_parser.py:parse_index(max_page=)": (
        "bounds", "the same guard, at the entry point"),
    "web/searchlib.py:SIMILAR_MAX_DF": (
        "bounds", "a word in this many entries tells you nothing about which"
        " entries are alike"),
    "etl/duplicates.py:CMP_CAP": (
        "bounds", "how many candidate pairs to compare in one group"),
    "etl/aalt/compare_ref.py:CMP_CAP": (
        "bounds", "the same, for the REF comparison"),
    "etl/aalt/parse_escheat.py:MAX_ENTRY_CHARS": (
        "bounds", "a Calendarium row runs to a line or two; this much text"
        " means the columns were misread and the row is refused, not cut"),
    "etl/aalt/parse_papal.py:MAX_ENTRY_CHARS": (
        "bounds", "a papal letter's summary runs from about 60 to under 1,000"
        " characters in every volume measured; this much text means the"
        " queue that pairs a date with its paragraph (see the module"
        " docstring) folded far more continuation clauses into one entry"
        " than a real one ever carries, which is a parsing failure to cap,"
        " not routine content to keep cutting off"),
    "etl/aalt/parse_diplomatic.py:HEAD_ADVANCE_LIMIT": (
        "bounds", "how far past the introduction's last running head the roll's"
        " own head may sit before body_span refuses to skip to it. Reaching it"
        " means the advance is NOT made, so the cost is a page of preface left"
        " at the head of the volume's first entry — never a writ. Refusing is"
        " the safe direction and the number exists to make it refuse: Rotuli de"
        " Oblatis prints its first 'ROTULI DE FINIBUS.' head 321,519 characters"
        " in, because that head belongs to the volume's second half, and"
        " advancing to it would have thrown away 321,519 characters of real"
        " roll"),
    "etl/aalt/parse_inq_misc.py:MAX_ENTRY_CHARS": (
        "bounds", "measured over volume I's 2,330 kept headings: the median"
        " entry runs 704 characters and the 99th percentile 5,211; text past"
        " this cap means a heading between two real entries went"
        " unrecognised and their text ran together, not that one inquisition"
        " is genuinely this long. The row still exists, dated from its own"
        " heading - only the tail of its stored text is cut"),
    # The September route extraction moved this out of web/app.py, and the key
    # here still named the old home, so the cap read as unclassified while its
    # classification sat right here. The answer was never in doubt: it is the
    # widest facsimile image to serve, in pixels.
    "web/facsimile.py:_FACS_MAX_W": (
        "bounds", "the widest facsimile image to serve, in pixels"),
    "web/spine.py:entries_index(cap=)": (
        "bounds", "the timeline brush's client-side preview of a person's"
        " dated entries. Past the cap the index is sampled EVENLY across the"
        " year span rather than cut at the first N, it returns capped=True so"
        " the page knows it is a sample, and web.spine's own docstring names"
        " person_entries as the reachable source of truth for what the"
        " preview skipped. So reaching it costs resolution in a preview and"
        " never an entry: Hugh le Despenser's 3,188 are all still on his"
        " entries page"),
    "web/searchlib.py:CURSOR_MAX_TOTAL": (
        "bounds", "a sanity ceiling on the two numbers the result cursor"
        " reads off a record's own address, where a reader can edit them."
        " Nothing is stored behind it and no list is cut by it: a position"
        " above it is simply not treated as a cursor, and a total above it is"
        " shown as unknown, so the line gives the position alone. The one"
        " direction it can fail is toward saying less"),
}


# the walk and its SKIP set moved to etl/tests/projectfiles.py, so the next
# source-scanning test gets the pruning instead of rediscovering it.
from .projectfiles import project_py as _project_py          # noqa: E402


def _caps():
    out = []
    for path in sorted(_project_py()):
        rel = path.relative_to(ROOT)
        if "test" in path.name:
            continue
        try:
            tree = ast.parse(path.read_text(errors="ignore"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if (isinstance(node, ast.Assign)
                    and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, int)
                    and node.value.value >= FLOOR
                    and isinstance(node.targets[0], ast.Name)
                    and CAPWORD.search(node.targets[0].id)):
                out.append((f"{rel}:{node.targets[0].id}", node.value.value))
            if isinstance(node, ast.FunctionDef):
                defaults = list(node.args.defaults)
                names = [a.arg for a in node.args.args][
                    len(node.args.args) - len(defaults):]
                for nm, d in zip(names, defaults):
                    if (isinstance(d, ast.Constant)
                            and isinstance(d.value, int) and d.value >= FLOOR
                            and CAPWORD.search(nm)):
                        out.append(
                            (f"{rel}:{node.name}({nm}=)", d.value))
            # A cap written in SQL is a cap. `english_vocab(limit=40000)` was
            # found and classified while the `LIMIT 60000` two lines below it
            # went unseen for as long as both existed, and it was the one that
            # mattered: it built the vocabulary judging all 186 volumes from
            # the first 42. Python concatenates adjacent string literals at
            # parse time, so a multi-line query is one Constant here.
            if (isinstance(node, ast.Constant)
                    and isinstance(node.value, str)
                    and SELECT_RE.search(node.value)):
                for m in SQL_LIMIT.finditer(node.value):
                    n = int(m.group(1))
                    if n < FLOOR or ORDER_BY.search(node.value):
                        continue        # an ordered page is a page, not a cap
                    out.append((f"{rel}:SQL LIMIT {n}", n))
    return out


def test_every_cap_says_whether_reaching_it_loses_anything():
    unknown = [f"{k} = {v:,}" for k, v in _caps() if k not in KNOWN]
    assert not unknown, (
        "numeric caps nobody has classified:\n  " + "\n  ".join(unknown)
        + "\n\nAdd each to KNOWN in this file as 'drops' or 'bounds'."
          " 'drops' means reaching it loses data silently, so the number must"
          " be absurd rather than large and a check in etl.verify must watch"
          " it. MAX_PERSONS was 150,000 against a corpus of 177,273 people,"
          " and nothing failed.")


def test_an_archived_cap_is_only_safe_while_nothing_calls_it():
    """`archived` says a cap would lose data but cannot be reached.

    That is a claim about the rest of the project, not about the number, so it
    is asked rather than trusted: nothing may import or invoke the file. The
    day something does, this fails and the cap needs a real classification --
    the alternative was to exempt a directory, which is an audit with a blind
    spot exactly that shape.
    """
    import re as _re
    for key, (kind, _why) in KNOWN.items():
        if kind != "archived":
            continue
        rel = key.split(":")[0]
        stem = os.path.basename(rel)[:-3]
        callers = []
        for path in _project_py():
            if str(path).endswith(rel) or "test" in path.name:
                continue
            try:
                src = path.read_text(errors="ignore")
            except OSError:
                continue
            if _re.search(rf"\b{_re.escape(stem)}\b", src):
                callers.append(str(path.relative_to(ROOT)))
        assert not callers, (
            f"{rel} is classified `archived`, but these call or name it:\n  "
            + "\n  ".join(callers)
            + f"\n\nIts cap ({key}) would lose data silently. Now that the"
              " file is reachable it needs classifying as `drops` with a"
              " number out of reach, or the cap removed.")


def test_a_cap_that_drops_data_is_far_from_any_real_figure():
    """A dropping cap has to be out of reach, not comfortably above today.

    150,000 was chosen when 100,000 people looked like a lot. The number was
    not wrong when it was written; it was wrong two years later, which is the
    failure this is really about.
    """
    caps = dict(_caps())
    small = [f"{k} = {caps[k]:,}" for k, (kind, _) in KNOWN.items()
             if kind == "drops" and caps.get(k, 10 ** 9) < 250_000]
    assert not small, (
        "caps that lose data silently, set too near a plausible corpus:\n  "
        + "\n  ".join(small))
