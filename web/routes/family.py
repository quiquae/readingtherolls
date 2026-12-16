"""The family pages: the families list (built once per worker off the request
path), one family's page, the /name alias that combines keys, and the family
network JSON. Handler bodies moved out of create_app unchanged.
"""
from __future__ import annotations

import collections
import difflib
import re
import sqlite3
import threading
import time
from typing import NamedTuple
from urllib.parse import urlencode

from fastapi import Request
from fastapi.exceptions import HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from etl import familymerge, surnamepairs
from etl.canonical import canonical_sql
from etl.db import table_exists
from etl.people import preferred_family_label
from etl.textnorm import fold_name

from .. import analytics, permalinks, searchlib, seo, spine, textfmt
from ..config import CONTACT_EMAIL, index_name
from ..offices import title_explains_name
from ..people import (_sum_years, dual_family_name, family_labels_for,
                      person_splits, resolve_surname_key)


def matches_index_name(surname: str, label: str) -> bool:
    """Is `surname` the name the printed index cross-referenced, or not?

    `label` is that name as the index printed it. Lives here, not inside
    the request, so the rule readers are served by is the one the tests
    can interrogate.

    BORROWING NEEDS A CLEARER CASE THAN LINKING DOES. Between 0.70 and
    0.80 the evidence runs about two in three: of sixteen sampled
    spellings in that band, Goushill/Goussull, Charleton/Cherletan and
    Munchensy/Monchansy are one name twice spelt, but Pulton/Pultney,
    Mareys/Matersey and Mortuo/Moret are two families, and no measure
    tried here parts them -- not the string, not the populations (Mortiio,
    3 people, is Mortuo misread; Moret, 5, is John Moret's own name), not
    etl.surnamepairs, which has evidence about none of them.

    So this line is drawn where the site already draws it: a name must be
    clearly the index's to be merged into another family silently. The
    rest keep their own page and a one-click "combine them on screen"
    link, which is what evidence of that strength is worth. The cost is
    named: Edmund and Agatha de Mortiio read under Mortuo, not Mortimer.
    """
    a, b = fold_name(surname), fold_name(label)
    if not a or not b:
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.80


def borrowed_reasons(members, base_key: str, pulled_why: dict):
    """Which printed spellings were borrowed, and in a few words why.

    THE CLAIM WAS BEING MADE SILENTLY. "/family/mortmr: Mortimer also
    holds Marche, Morte" was two complaints, and only one of them has
    been answered. The names the page imports are better now, but the
    page still printed them in the same breath as its own, so a reader
    could not tell which name the family owns, which it borrowed, or on
    what warrant. 6,380 strong bridges make that claim across this
    corpus and 1,247 rest on one uncorroborated test.

    `pulled_why` maps a surname_key the combine imported to the
    `(short, reason)` of the verdict that imported it, in the order
    `analytics.similar_families` offered them, so the strongest
    candidate names a surface first.

    KEYED ON SURFACE SPELLINGS, because that is what the sentence
    prints: `web.textfmt.spelling_exemplars` folds `Burton` and
    `Burton'` into one form and names the surface it chose, so a map
    keyed on anything else would not meet it.

    A SURFACE THE FAMILY'S OWN KEY ALSO USES IS NEVER ANNOTATED, or the
    page would tell a reader that its own name had been borrowed from
    somewhere. That happens: the same string is filed under two sound
    keys often enough that it cannot be left to chance.

    Returns `(short_by_surface, reason_by_surface)`. Display only;
    nothing here changes whose page anybody is read under.
    """
    own = {(m["surname"] or "").strip() for m in members
           if m["surname_key"] == base_key}
    short_by, reason_by = {}, {}
    for k, (short, reason) in (pulled_why or {}).items():
        for m in members:
            sur = (m["surname"] or "").strip()
            if m["surname_key"] != k or not sur or sur in own:
                continue
            short_by.setdefault(sur, short or "")
            reason_by.setdefault(sur, reason or "")
    return short_by, reason_by


_MEMBER_COLS = (
    "SELECT id, slug, canonical_name, display_name, forename,"
    " surname, surname_key, status, name_inferred, date_min,"
    " date_max, entry_count, titles FROM persons")


def fetch_members(conn, ks, labels=None):
    """The persons filed under the keys `ks`, in the order a family page
    lists them.

    `labels` maps a key the page imported to THE NAME THAT BROUGHT IT
    IN (`family_members`' comment on `pulled_labels` says why): an
    imported key's members are kept only where their surname resembles
    that name (`matches_index_name`). The base family's members are
    never filtered.
    """
    ph = ",".join("?" for _ in ks)
    rows = conn.execute(
        f"{_MEMBER_COLS}"
        f" WHERE surname_key IN ({ph}) ORDER BY name_inferred,"
        " entry_count DESC, canonical_name", ks).fetchall()
    labels = labels or {}
    if not labels:
        return rows
    return [r for r in rows
            if r["surname_key"] not in labels
            or matches_index_name(r["surname"],
                                  labels[r["surname_key"]])]


class FamilyMembers(NamedTuple):
    """Who a family page lists, and the decisions that made the list."""
    members: list
    keys: list
    base_label: str
    similar: list
    pulled_labels: dict
    pulled_why: dict


def family_members(conn, key, keys, *, family_index, combine=True,
                   drop_keys=()):
    """Who /family/{key} lists, and how the page came to list them.

    ONE SEQUENCE, CALLED BY THE PAGE AND BY ITS CHECK. This was the body
    of the route, and `scripts/family_membership_diff.py` "mirrors
    web/routes/family.py's own sequence deliberately rather than
    importing it". The mirror missed one step: an imported key's members
    are kept only where their surname matches the name the index printed
    (`fetch_members`' labels), so on 2026-11-08 the tool counted 193
    people on /family/sanktdmnd where the page, on the same file, lists
    160. Phase 1's "0 of 21,833 families moved" rests on that tool. So
    the sequence lives here, and both call it.

    `keys` is [key] and any keys the reader asked to combine (?with=); it
    is copied, never changed. `family_index` is called with `conn` only
    once a person is found, so a page that 404s never builds the index.
    Returns None when no person is filed under `keys`: the route then
    redirects a typed name, or 404s.
    """
    keys = list(keys)
    # THE NAME THE INDEX ACTUALLY CROSS-REFERENCED, not its whole
    # phonetic bucket. Owner-reported 2026-08-07 and open until
    # 2026-09-26: "/family/mortmr: Mortimer also holds Marche,
    # Morte".
    #
    # Measured. The printed General Index cross-references Mortimer
    # with "Mortuo" (the Latin de Mortuo Mari) and "Marchia" (Roger
    # Mortimer was Earl of March), and both cross-references are
    # sound. The fault is what the code did with them: it combined
    # by phonetic KEY, so pulling in Mortuo imported all 59 people
    # under `mort` -- Morte (15), Mort (8), Moret (5) -- names the
    # index never mentioned.
    #
    # `pulled_labels` maps an imported key to THE NAME THE INDEX
    # PRINTED (analytics.similar_families now carries it out of
    # name_xrefs, instead of leaving this route to guess it back
    # from the commonest surname in the bucket, which for `markh`
    # is Marche and not the March the index names). Members of the
    # base family are never filtered; members of an imported key
    # must resemble the name that brought them in.
    #
    # Nobody is deleted by this. A person filtered off Mortimer's
    # page is still whole on their own family's page; the question
    # here is only whose page they are read under.
    #
    # WHY EACH IMPORTED KEY WAS IMPORTED, recorded where the
    # decision is made rather than read back off `similar`
    # later: `similar` is filtered further down to the families
    # still OUTSIDE the view, so by the time the summary
    # sentence is built every merged candidate has been removed
    # from it and the warrant would be unrecoverable.
    pulled_labels: dict = {}
    pulled_why: dict = {}
    members = fetch_members(conn, keys)
    if not members:
        return None
    base_label = preferred_family_label(conn, members, keys)
    # ... but never half a Latin compound (whole_names): the printed
    # indexes name this family Mortimer, and "Mortuo" is not a name.
    base_label = family_labels_for(conn, keys).get(key) or base_label
    similar = analytics.similar_families(conn, key, base_label,
                                         index=family_index(conn))
    # Autocombine: pull in (a) families the printed General Index
    # strongly cross-references, and (b) very near spellings of the same
    # surname (Despenser ← Despense / Depenser / Despeuser). The 0.88
    # string bar (with a shared first letter, enforced by _name_match)
    # is well above the dissimilar over-merge cases (Ely/Eyville ≈ 0.4).
    # Display only, nothing saved.
    if combine:
        # ONE ORDERED LIST, in etl.familymerge. What stood here
        # was five thresholds and two refusals, and the order
        # they ran in was an accident of which file each had
        # been written in: the ledger's veto and the title test
        # here, three tests of the evidence in web.analytics,
        # and a sixth bar (0.88) on the line below them. Nothing
        # graded any of it, so a four-letter shared prefix
        # merged exactly as hard as a cross-reference the index
        # repeats fourteen times.
        #
        # Same verdicts as before, to the letter: phase 1 moves
        # the decision, it does not change it, and
        # scripts/family_membership_diff.py exists to prove that
        # over 21,833 families. The spec's WITHDRAWN section
        # says why the obvious reordering is not being done yet.
        def _refused(a, b):
            return (surnamepairs.why(a, b)
                    if surnamepairs.are_two_names(a, b) else None)

        for f in similar:
            v = familymerge.verdict(
                base_label, f, two_names=_refused,
                title=lambda name: title_explains_name(conn, key, name))
            f["action"], f["short"], f["reason"] = (
                v.action, v.short, v.reason)
            if v.action == "refuse":
                f["refused"] = v.reason
                continue
            if v.action == "merge" and f["key"] not in keys:
                keys.append(f["key"])
                pulled_labels[f["key"]] = (f.get("index_name")
                                           or f["label"])
                pulled_why[f["key"]] = (v.short, v.reason)
        members = fetch_members(conn, keys, pulled_labels)
    # apply the user's removals (?drop=); the base family is never dropped
    if drop_keys:
        keys = [k for k in keys if k == key or k not in drop_keys]
        members = fetch_members(conn, keys, pulled_labels)
    return FamilyMembers(members, keys, base_label, similar,
                         pulled_labels, pulled_why)


def register(app, ctx) -> None:
    """Attach the family routes."""
    get_conn = ctx.get_conn
    render = ctx.render
    _family_index = ctx.family_index
    settings = ctx.settings

    # The whole unfiltered family list, built once per worker off the
    # request path. 7.2s of GROUP BY per page view -- the page that drew the
    # crawler storm -- becomes a slice of this. A spelling search (q) still
    # asks the corpus live: its WHERE narrows the scan and it is rare.
    _families_cache: dict = {"rows": None, "building": False}
    _families_lock = threading.Lock()
    _FAMILIES_BASE = (
        "FROM (SELECT surname_key,"
        " RTRIM((SELECT surname FROM persons p2"
        "  WHERE p2.surname_key = p.surname_key AND surname IS NOT NULL"
        "  AND surname <> '' GROUP BY surname"
        "  ORDER BY (CASE WHEN surname LIKE '%' || CHAR(39) THEN 1 ELSE 0 END),"
        "  SUM(entry_count) DESC LIMIT 1), ' ' || CHAR(39) || '.,') AS label,"
        " COUNT(*) AS members, SUM(entry_count) AS entries,"
        " COUNT(DISTINCT surname) AS spellings,"
        " MIN(date_min) AS date_min, MAX(date_max) AS date_max"
        " FROM persons p WHERE surname_key IS NOT NULL AND surname_key <> ''"
        " GROUP BY surname_key HAVING label IS NOT NULL) f")

    def _curated_labels(conn) -> dict:
        """The name each family is called on its own page, by key.

        ONE FAMILY MUST NOT HAVE TWO NAMES. The index picks a label in SQL --
        the commonest surname by entries -- and the family PAGE calls
        `people.family_labels_for`, which prefers `family_labels`, "the
        printed indexes' choice where they have made one". The two disagree
        for **13,537 of 100,204 families**, so /families listed "Mortuo Mari",
        "Bello Campo" and "Monte Acuto" and clicking them opened pages titled
        Mortimer, Belcampo and Montacute. Nine of the top fifty were Latin
        heads the owner's standing instruction says to print in English.

        Read whole and once per worker rather than folded into
        `_FAMILIES_BASE`: that query is the expensive part of this file and
        its own docstring records /families/b failing to answer inside ninety
        seconds. 57,756 rows keyed by surname_key is a trivial scan beside it.
        """
        try:
            return {r["surname_key"]: r["label"] for r in conn.execute(
                "SELECT surname_key, label FROM family_labels"
                " WHERE label IS NOT NULL AND label <> ''")}
        except sqlite3.Error:
            return {}                    # corpus built before family_labels

    def _relabel(rows, conn) -> list:
        names = _curated_labels(conn)
        if not names:
            return rows
        for r in rows:
            got = names.get(r.get("surname_key"))
            if got:
                r["label"] = got
        return rows

    def _build_families():
        conn = get_conn()
        try:
            rows = _relabel([dict(r) for r in conn.execute(
                "SELECT * " + _FAMILIES_BASE +
                " ORDER BY entries DESC, members DESC, label")], conn)
            rows.sort(key=lambda r: (-(r["entries"] or 0),
                                     -(r["members"] or 0), r["label"] or ""))
            _families_cache["rows"] = rows
        except sqlite3.Error:
            _families_cache["building"] = False
        finally:
            conn.close()

    def _families_rows():
        rows = _families_cache["rows"]
        if rows is not None:
            return rows
        with _families_lock:
            if not _families_cache["building"]:
                _families_cache["building"] = True
                threading.Thread(target=_build_families, daemon=True).start()
        return None

    # ---------- the alphabet, because prominence does not reach the tail ----
    #
    # /families orders by prominence and pages at 60, and settings.max_page
    # stops every index here at 200 pages. 60 x 200 = 12,000, against 100,204
    # families: 88,204 of them were offered in sitemap-families and linked
    # from nowhere on the site. Search Console's answer to a URL advertised
    # and unlinked is "Discovered - currently not indexed", and it is holding
    # 971,054 of them.
    #
    # Deep pagination is not the fix. Page 1,670 of a prominence ranking is
    # both an OFFSET nobody should pay and a page no crawler will walk to.
    # An ALPHABET is the fix: a bounded tree, three clicks deep at most,
    # where every family sits under a heading a reader would have guessed.
    #
    # Measured on the served corpus: the largest first letter is B with
    # 11,273 families (57 pages at 200), and the largest two-letter bucket is
    # BR with 2,385 (12 pages). Both well inside max_page, so nothing here is
    # truncated - which is the trap this codebase has been caught by twice
    # and the reason the count and the window are stated separately below.
    SHARD_SIZE = 200
    _SHARD_RE = re.compile(r"^[a-z]{1,3}$")

    def _label_rows():
        """Every family as a dict, alphabetically by the name a reader sees.

        Reuses the list /families already builds once per worker, so a shard
        is a slice of memory rather than another 7.2s GROUP BY.

        SORTED ONCE PER WORKER, not once per request. The first version sorted
        here on the way out, which meant 100,204 dicts re-sorted on every
        shard view: measured at 645 ms of Python on /families/b against 4 ms
        of SQL, so the page that exists to be a cheap slice of memory was the
        most expensive Python on the site. The prominence list it slices is
        already built once and cached; the alphabetical order of that same
        list is just as fixed, so it is cached beside it and keyed off the
        same object.
        """
        rows = _families_rows()
        if rows is None:
            return None
        # `is not rows` rather than a flag: the cache holds the list object
        # /families built, so identity is the invalidation signal. A rebuild
        # (new corpus, or the thread finishing) hands back a different list
        # and the sorted copy is rebuilt from it.
        if _families_cache.get("alpha_of") is not rows:
            # FOLDED FIRST, then the raw label. Sorting on the raw label
            # alone put every apostrophe form ahead of its letter, because
            # "'" is 39 and "a" is 97: /families/d opened on D'cnom,
            # D'dioaes and six more before Daalun. The raw label stays as
            # the tie-break so this order and _shard_sql's agree exactly.
            _families_cache["alpha"] = sorted(
                rows, key=lambda r: (fold_name(r["label"] or ""),
                                     (r["label"] or "").lower(),
                                     r["surname_key"] or ""))
            _families_cache["alpha_of"] = rows
        return _families_cache["alpha"]

    def _shard_sql(conn, prefix: str, offset: int, limit: int):
        """One page of the slice, for a worker whose cache is still building.

        Returns (rows, total). BOUNDED, and that is the whole point of the
        signature: the first version fetched every matching row and sorted
        them, which for B is 11,272 rows dragged through the correlated
        label lookup in _FAMILIES_BASE. Measured on the live site in exactly
        the state that provokes it -- seconds after a restart, with the edge
        warmer running -- /families/b did not answer inside ninety seconds.
        It answers in 1.7s once the cache is warm, so the fault was entirely
        in this fallback.

        The count is asked separately because the pager needs the true total
        and must not be inferred from a windowed fetch: this codebase has
        shipped a count that lied about a truncated list twice.

        `_FAMILIES_BASE` is still the expensive part and bounding the output
        does not bound it. What keeps this rare is scripts/warm.py, which
        now asks for /families after a restart so the cache is built before
        a reader or a crawler arrives.
        """
        like = prefix + "%"
        total = conn.execute(
            "SELECT COUNT(*) " + _FAMILIES_BASE + " WHERE LOWER(f.label) LIKE ?",
            (like,)).fetchone()[0]
        rows = [dict(r) for r in conn.execute(
            "SELECT * " + _FAMILIES_BASE +
            " WHERE LOWER(f.label) LIKE ?"
            " ORDER BY fold_name(f.label), LOWER(f.label), f.surname_key"
            " LIMIT ? OFFSET ?",
            (like, limit, offset))]
        return rows, total

    @app.get("/families/{prefix}", response_class=HTMLResponse)
    def families_shard(request: Request, prefix: str, page: str = "1"):
        """Every family whose name begins with `prefix`, alphabetically.

        The whole point is that this page TRUNCATES NOTHING: the count is the
        bucket and the list is a window on it, and the pager reaches the end.
        """
        raw = (prefix or "").strip()
        prefix = raw.lower()
        if not _SHARD_RE.match(prefix):
            raise HTTPException(status_code=404, detail="Unknown name group.")
        # ONE ADDRESS PER LETTER. Lowercasing silently would answer
        # /families/S and /families/s with the same page under two canonicals,
        # which is the near-duplicate problem web/seo.py works to avoid
        # everywhere else. 301, so a crawler that found the capital learns
        # the address rather than indexing a second copy of it.
        if raw != prefix:
            return RedirectResponse(f"/families/{prefix}", status_code=301)
        try:
            pg = max(1, int(page))
        except (TypeError, ValueError):
            pg = 1
        conn = get_conn()
        try:
            rows = _label_rows()
            matching = None
            if rows is None:
                # Cold: one bounded page, and no second-level letters --
                # those need the whole slice in hand, and fetching the whole
                # slice is what made this path time out. The alphabet bar is
                # always there, so navigation does not depend on them.
                pg = max(1, pg)
                window, total = _shard_sql(
                    conn, prefix, (pg - 1) * SHARD_SIZE, SHARD_SIZE)
                if not total:
                    raise HTTPException(
                        status_code=404,
                        detail=f"No family name begins with “{prefix}”.")
                pages = max(1, (total + SHARD_SIZE - 1) // SHARD_SIZE)
                pg = min(pg, pages)
                if not window and pages:      # asked past the end
                    window, _ = _shard_sql(
                        conn, prefix, (pg - 1) * SHARD_SIZE, SHARD_SIZE)
                deeper = []
            else:
                matching = [r for r in rows
                            if (r["label"] or "").lower().startswith(prefix)]
                if not matching:
                    raise HTTPException(
                        status_code=404,
                        detail=f"No family name begins with “{prefix}”.")
                total = len(matching)
                pages = max(1, (total + SHARD_SIZE - 1) // SHARD_SIZE)
                pg = min(pg, pages)
                window = matching[(pg - 1) * SHARD_SIZE: pg * SHARD_SIZE]
                deeper = []

            # The next letter down, offered only where it would help. A
            # bucket that fits on one page needs no subdivision, and showing
            # one anyway would be a tree with nothing in its branches.
            if matching is not None and total > SHARD_SIZE and len(prefix) < 3:
                counts: dict = {}
                for r in matching:
                    lbl = (r["label"] or "").lower()
                    if len(lbl) > len(prefix) and lbl[len(prefix)].isalpha():
                        counts[lbl[:len(prefix) + 1]] = \
                            counts.get(lbl[:len(prefix) + 1], 0) + 1
                deeper = [{"prefix": k, "n": v}
                          for k, v in sorted(counts.items())]

            def shard_url(n):
                return f"/families/{prefix}" + (f"?page={n}" if n > 1 else "")

            return render(request, "dim_families_shard.html", {
                "_conn": conn, "corpus_span": analytics.reign_span(conn),
                "rows": window, "prefix": prefix, "total": total,
                "page": pg, "pages": pages, "page_url": shard_url,
                "deeper": deeper, "size": SHARD_SIZE,
                "alphabet": [chr(c) for c in range(ord("a"), ord("z") + 1)],
                "page_title": (
                    f"Families beginning “{prefix.upper()}”"
                    + (f", {(pg - 1) * SHARD_SIZE + 1:,}–"
                       f"{min(pg * SHARD_SIZE, total):,}" if pages > 1 else "")),
                "meta_description": (
                    f"{total:,} famil{'y' if total == 1 else 'ies'} whose name "
                    f"begins “{prefix.upper()}” in the calendared rolls of "
                    f"medieval England, with the spellings each is written "
                    f"under and the years it is attested."),
            })
        finally:
            conn.close()

    @app.get("/families", response_class=HTMLResponse)
    def families_page(request: Request, q: str = "", page: str = "1"):
        """Browse families (surname groups) by prominence; search by surname
        spelling, including variants the index links."""
        q = (q or "").strip()[:120]
        try:
            pg = max(1, int(page))
        except (TypeError, ValueError):
            pg = 1
        pg = min(pg, settings.max_page)
        size = 60
        conn = get_conn()
        try:
            where, args = ["surname_key IS NOT NULL AND surname_key <> ''"], []
            if q:
                # match any member spelling, or families the index links to
                # a matching spelling
                from etl.phonetic import skeleton as _sk
                like = f"%{q.lower()}%"
                qkey = _sk(q.split()[-1]) if q.split() else ""
                has_xrefs = table_exists(conn, 'name_xrefs')
                if has_xrefs:
                    where.append(
                        "(LOWER(surname) LIKE ? OR surname_key = ?"
                        " OR surname_key IN (SELECT target_key FROM name_xrefs"
                        "   WHERE LOWER(source_name) LIKE ?)"
                        " OR surname_key IN (SELECT source_key FROM name_xrefs"
                        "   WHERE LOWER(target_name) LIKE ?))")
                    args += [like, qkey, like, like]
                else:
                    where.append("(LOWER(surname) LIKE ? OR surname_key = ?)")
                    args += [like, qkey]
            if not q:
                cached = _families_rows()
                # A build in flight beats a third full scan of the same file:
                # the one measured contention (a request racing both workers'
                # startup builds) took 103s where waiting takes seconds. The
                # wait ends with the build, its failure, or twelve seconds.
                _waited = 0.0
                while (cached is None and _families_cache["building"]
                       and _waited < 12.0):
                    time.sleep(0.25)
                    _waited += 0.25
                    cached = _families_cache["rows"]
                if cached is not None:
                    total = len(cached)
                    # THE LAST PAGE THAT EXISTS, not the deepest a bot may
                    # ask for: `pg` was held to max_page alone, so ?page=2
                    # over one page of families served an empty table and
                    # the canonical called it page 2 (see /people).
                    pages = min(settings.max_page,
                                max(1, (total + size - 1) // size))
                    pg = min(pg, pages)
                    rows = cached[(pg - 1) * size: (pg - 1) * size + size]

                    def fam_page_url(n):
                        d = {"q": None, "page": n if n > 1 else None}
                        qs = urlencode({k: v for k, v in d.items() if v},
                                       doseq=True)
                        return "/families" + (("?" + qs) if qs else "")

                    return render(request, "dim_families.html", {
                        "corpus_span": analytics.reign_span(conn),
                        "_conn": conn, "rows": rows, "q": q, "total": total,
                        "page": pg, "pages": pages, "page_url": fam_page_url,
                        "page_title": index_name("families"),
                        "meta_description": "Browse the prominent families"
                                            " of the Patent and Close Rolls."})
            wsql = " WHERE " + " AND ".join(where)
            # one row per family: representative spelling, member + entry sums
            # label = most common spelling (by entries), abbreviation-apostrophe
            # forms deprioritized and the trailing ' trimmed for legibility
            base = (
                "FROM (SELECT surname_key,"
                " RTRIM((SELECT surname FROM persons p2"
                "  WHERE p2.surname_key = p.surname_key AND surname IS NOT NULL"
                "  AND surname <> '' GROUP BY surname"
                "  ORDER BY (CASE WHEN surname LIKE '%''' THEN 1 ELSE 0 END),"
                "  SUM(entry_count) DESC LIMIT 1), ' ''.,') AS label,"
                " COUNT(*) AS members, SUM(entry_count) AS entries,"
                " COUNT(DISTINCT surname) AS spellings,"
                " MIN(date_min) AS date_min, MAX(date_max) AS date_max"
                " FROM persons p" + wsql + " GROUP BY surname_key"
                " HAVING label IS NOT NULL) f")
            total = conn.execute("SELECT COUNT(*) " + base, args).fetchone()[0]
            pages = min(settings.max_page, max(1, (total + size - 1) // size))
            pg = min(pg, pages)          # the last page that exists
            rows = conn.execute(
                "SELECT * " + base +
                " ORDER BY entries DESC, members DESC, label"
                " LIMIT ? OFFSET ?", args + [size, (pg - 1) * size]).fetchall()

            def fam_page_url(n):
                d = {"q": q or None, "page": n if n > 1 else None}
                qs = urlencode({k: v for k, v in d.items() if v}, doseq=True)
                return "/families" + (("?" + qs) if qs else "")

            return render(request, "dim_families.html", {
                # The scale the Active column is drawn on, shared with the
                # family page and the person page so the three are comparable.
                "corpus_span": analytics.reign_span(conn),
                "_conn": conn, "rows": rows, "q": q, "total": total,
                "page": pg, "pages": pages, "page_url": fam_page_url,
                "page_title": index_name("families") + (f": {q}" if q else ""),
                "meta_description": "Browse the prominent families of the "
                                    "Patent and Close Rolls."})
        finally:
            conn.close()

    def _with_keys(request: Request, extra: list[str]) -> Request:
        """`request` as if the reader had asked to combine `extra` keys.

        family_page takes its merge list from the query string rather than
        from its argument, so widening a name group means widening the query
        string. Seven of the 57,749 groups need it; the rest are one key.
        """
        if not extra:
            return request
        qp = dict(request.query_params)
        qp["with"] = ",".join(extra)
        scope = dict(request.scope)
        scope["query_string"] = urlencode(qp, doseq=True).encode()
        return Request(scope, request.receive)

    @app.get("/family/{key}", response_class=HTMLResponse)
    def family_page(request: Request, key: str, with_: str = ""):
        # `with` (a comma-separated list of other family keys) previews a merge
        # read-only, combining members into one view without changing the data.
        with_param = request.query_params.get("with", "")
        if not searchlib.CODE_RE.match(key):
            raise HTTPException(status_code=404, detail="Unknown family.")
        keys = [key]
        for k in with_param.split(","):
            if len(keys) >= settings.max_query_items:   # cap merge-preview size
                break
            k = k.strip()
            if k and searchlib.CODE_RE.match(k) and k not in keys:
                keys.append(k)
        # `drop` removes families the user un-ticked; the base key is never dropped.
        drop_param = request.query_params.get("drop", "")
        drop_keys = {d.strip() for d in drop_param.split(",")
                     if d.strip() and searchlib.CODE_RE.match(d.strip())
                     and d.strip() != key}
        # Only an explicit ?with= set is a "merge preview" worth a banner;
        # the silent autocombine below is the normal reading view, not a preview.
        manual_preview = len(keys) > 1
        # high-combine is the default reading view; ?combine=0 shows every
        # extracted spelling separately
        combine = request.query_params.get("combine") != "0"
        conn = get_conn()
        try:
            # A typed ?add=<surname> resolves to a real key, folds into ?with=,
            # and we redirect to a clean shareable URL (no transient text left).
            if request.query_params.get("add", "").strip():
                manual_with = [k for k in keys if k != key]
                failed = []
                # cap the number of name→key resolutions (2 queries each)
                for chunk in request.query_params.get("add", "").split(
                        ",")[:settings.max_query_items]:
                    t = chunk.strip()
                    if not t:
                        continue
                    ak = resolve_surname_key(conn, t)
                    if ak and ak != key and ak not in manual_with:
                        manual_with.append(ak)
                    elif not ak:
                        failed.append(t)
                rparams = {}
                if manual_with:
                    rparams["with"] = ",".join(manual_with)
                if drop_param:
                    rparams["drop"] = drop_param
                if request.query_params.get("combine") == "0":
                    rparams["combine"] = "0"
                if request.query_params.get("all") == "1":
                    rparams["all"] = "1"
                if failed:
                    rparams["addfail"] = ",".join(failed)
                target = f"/family/{key}" + (
                    "?" + urlencode(rparams) if rparams else "")
                return RedirectResponse(target, status_code=303)

            fam = family_members(conn, key, keys,
                                 family_index=_family_index,
                                 combine=combine, drop_keys=drop_keys)
            if fam is None:
                # A human types the NAME: /family/wake, /family/percy. The
                # route speaks phonetic keys, so the obvious URL was a dead
                # end. Resolve the name to its key and redirect, keeping the
                # query string; 404 only when even that names nobody.
                from etl.phonetic import skeleton as _skel
                _k = _skel(key)
                if _k and _k != key and conn.execute(
                        "SELECT 1 FROM persons WHERE surname_key = ?"
                        " LIMIT 1", (_k,)).fetchone():
                    _qs = str(request.url.query)
                    return RedirectResponse(
                        f"/family/{_k}" + (f"?{_qs}" if _qs else ""),
                        status_code=301)
                raise HTTPException(status_code=404, detail="Unknown family.")
            members, keys, base_label = fam.members, fam.keys, fam.base_label
            similar, pulled_why = fam.similar, fam.pulled_why
            # BIGGEST FIRST, NOT ALPHABETICAL. The summary names the first
            # three and then says "and N other forms", and sorting the set by
            # string put the three least-used forms in the sentence and hid
            # the name the page is titled with: /family/sutn opened "filed
            # here by the sound of the surname: Ciotton, Foulesutton,
            # Foulsutton", none of which is Sutton, which 74 of its 177 people
            # are called. That is most of what "FAMILIES Marshall ...
            # Storministre -- insane!" was looking at.
            _n = collections.Counter((m["surname"] or "").strip()
                                     for m in members if m["surname"])
            spellings = [f for f, _c in sorted(_n.items(),
                                               key=lambda kv: (-kv[1], kv[0]))]
            total_entries = sum(m["entry_count"] or 0 for m in members)

            # Married-in women: a woman keeps her natal surname but belongs here
            # through marriage too (Maud de Lacy married into Genevre appears on
            # BOTH family pages). Pull women whose spouse is of this family but
            # whose own surname_key isn't, and show them with their dual name.
            ph = ",".join("?" for _ in keys)
            married_in = []
            for r in conn.execute(
                    "SELECT DISTINCT p.id, p.slug, p.canonical_name, p.forename,"
                    " p.surname, p.surname_key, p.entry_count, p.date_min,"
                    " p.date_max FROM persons p"
                    " JOIN person_relationships pr ON pr.person_id = p.id"
                    " JOIN persons sp ON sp.id = pr.related_person_id"
                    " WHERE pr.role IN ('wife','husband','spouse')"
                    f" AND sp.surname_key IN ({ph})"
                    f" AND p.surname_key NOT IN ({ph})"
                    " ORDER BY p.entry_count DESC", keys + keys):
                dn = dual_family_name(conn, r["id"], r["forename"], r["surname"],
                                      r["surname_key"])
                if dn:                      # only confident married-in women
                    married_in.append({"slug": r["slug"], "name": dn,
                                       "own": r["surname"],
                                       "date_min": r["date_min"],
                                       "date_max": r["date_max"],
                                       "entry_count": r["entry_count"]})
            # Members whose ONE record probably holds more than one person, from
            # the curated person_splits file. A family page is where a reader
            # compares generations, so it is the page where "these forty entries
            # are two men" changes what they are reading, and the only page that
            # never said it. Keyed by slug and carrying the
            # rows themselves so the template can say how many and on whose say
            # so without asking again.
            member_splits = {}
            for m in members:
                srows = person_splits().get(fold_name(m["canonical_name"]))
                if srows:
                    member_splits[m["slug"]] = list(srows)
            label = base_label
            preview = manual_preview

            # Large families need structure, not a flat table. Default to
            # hiding single-mention people above a size threshold (toggle),
            # then group by forename, medieval families recycle forenames, so
            # "the Johns in date order" is how generations separate, and
            # build timeline bars so overlaps/successions are visible.
            # SINGLE MENTIONS. A family of 146 people is mostly people named
            # once, and they are the least useful rows on the page, so above
            # thirty members they are folded away behind one link. The counts
            # are stated, never silently dropped.
            n_singles = sum(1 for m in members
                            if (m["entry_count"] or 0) <= 1)
            show_all = request.query_params.get("all") == "1"
            hide_singles = (len(members) > 30 and not show_all)
            visible = [m for m in members
                       if not (hide_singles and (m["entry_count"] or 0) <= 1)]

            groups: dict[str, list] = {}
            if combine:
                # one group per *name*, not per spelling: Bartholomew,
                # Bartholomeus, Bartholomeo and Bartholomeum file together,
                # labelled by the best-attested member's spelling
                from etl.forenames import forename_key as _fkey
                for m in visible:
                    groups.setdefault(_fkey(m["forename"]) or "No forename",
                                      []).append(m)
                relabel = {}
                for fk, g in groups.items():
                    top = max(g, key=lambda m: (m["entry_count"] or 0))
                    relabel[fk] = top["forename"] or "No forename"
                groups = {relabel[fk]: g for fk, g in groups.items()}
            else:
                for m in visible:
                    groups.setdefault(m["forename"] or "No forename", []).append(m)
            for g in groups.values():
                g.sort(key=lambda m: (m["date_min"] or "9999",
                                      -(m["entry_count"] or 0)))

            def ident_clusters(g):
                """Probable single identities within one forename group.

                Date-aware: members whose activity ranges sit within a
                generation (25y) of each other cluster together; a later
                same-named man (a son/grandson) starts a new cluster.
                Undated spelling variants attach when there is exactly one
                dated identity to attach to, else they stay their own
                'undated' cluster, never guessed across generations."""
                if not combine:
                    cls = [{"members": [m]} for m in g]
                else:
                    dated = [m for m in g if m["date_min"] and m["date_max"]]
                    undated = [m for m in g
                               if not (m["date_min"] and m["date_max"])]
                    dated.sort(key=lambda m: m["date_min"])
                    cls = []
                    for m in dated:
                        if cls and int(m["date_min"][:4]) <= \
                                int(cls[-1]["_max"][:4]) + 25:
                            cls[-1]["members"].append(m)
                            cls[-1]["_max"] = max(cls[-1]["_max"],
                                                  m["date_max"])
                        else:
                            cls.append({"members": [m], "_max": m["date_max"]})
                    if undated:
                        if len(cls) == 1:
                            cls[0]["members"].extend(undated)
                        else:
                            cls.append({"members": undated, "undated": True})
                for c in cls:
                    ms = c["members"]
                    c.pop("_max", None)
                    rep = max(ms, key=lambda m: (m["entry_count"] or 0))
                    dmins = [m["date_min"] for m in ms if m["date_min"]]
                    dmaxs = [m["date_max"] for m in ms if m["date_max"]]
                    c.update(rep=rep, entries=sum(m["entry_count"] or 0
                                                  for m in ms),
                             date_min=min(dmins) if dmins else None,
                             date_max=max(dmaxs) if dmaxs else None,
                             inferred=all(m["name_inferred"] for m in ms))
                    ms.sort(key=lambda m: (m["date_min"] or "9999",
                                           -(m["entry_count"] or 0)))
                return cls

            clusters_all = [c for g in groups.values() for c in ident_clusters(g)]

            years = [int(m["date_min"][:4]) for m in visible if m["date_min"]] \
                + [int(m["date_max"][:4]) for m in visible if m["date_max"]]
            y0, y1 = (min(years), max(years)) if years else (1216, 1377)

            # ── ONE TABLE, NOT TWO ────────────────────────────────────────
            #
            # This page listed the same people TWICE, in two groupings, with a
            # toggle: "Members in date order" and then "Members by forename",
            # the second emitting 89 headings on Mortimer with OCR damage
            # standing as peers -- "Jobn x1" beside John, "Petre" beside
            # Peter, and "Vavassur", which is a byname and not a forename.
            #
            # Date order survives as the DEFAULT SORT of the one table. The
            # forename grouping is gone; what it was for -- separating the
            # generations of a reused name -- is what the identity clustering
            # above already does, one row per identity, and what sorting by
            # Years does on demand.
            #
            # One row per IDENTITY cluster, so Miles de Hastinges and
            # Hasting' share a row, and EVERY visible member is in it: the
            # roster this replaces showed only dated people with two or more
            # entries, capped at sixty, which on a large family silently left
            # people off the only list of them.
            roster = []
            for c in clusters_all:
                rep = c["rep"]
                roster.append({
                    "m": rep, "slug": rep["slug"],
                    "name": (rep["display_name"] or rep["canonical_name"]),
                    "first_date": c.get("date_min"), "last_date": c.get("date_max"),
                    "from": int(c["date_min"][:4]) if c.get("date_min") else None,
                    "to": int(c["date_max"][:4]) if c.get("date_max") else None,
                    "n": c.get("entries") or 0,
                    "inferred": c.get("inferred"),
                    "undated": c.get("undated"),
                    "spellings": len(c["members"]),
                    "noted": [t.strip() for t in
                              ((rep["titles"] or "") if "titles" in rep.keys() else "").split(";")
                              if t.strip()],
                    "members": c["members"],
                    "series": []})

            # EVERY COLUMN SORTS, and the URL says which: "i like the sortable
            # list (by every column)". Server-side, so it works with scripting
            # off and a sorted view can be shared.
            # EVERY KEY SORTS ASCENDING, and `reverse` does the rest. The
            # first pass wrote the entries key as `-n` AND passed reverse,
            # which cancelled out: `?sort=entries&dir=desc` put the family's
            # one-entry people at the top and John de Rithre's 228 at the
            # bottom. A column's natural first direction is declared once, in
            # `fam_columns`, and read by the header macro.
            _SORTS = {
                "years": lambda r: (r["from"] is None, r["from"] or 0, r["name"]),
                "name": lambda r: r["name"].lower(),
                "entries": lambda r: (r["n"], r["name"]),
                "noted": lambda r: (not r["noted"],
                                    (r["noted"] or [""])[0].lower(), r["name"]),
            }
            fsort = request.query_params.get("sort") or "years"
            if fsort not in _SORTS:
                fsort = "years"
            fdir = "desc" if (request.query_params.get("dir") or "").startswith("d") else "asc"
            roster.sort(key=_SORTS[fsort], reverse=(fdir == "desc"))
            fam_sort_state = (fsort, fdir)

            # THE RAIL NARROWS THE WHOLE PAGE, not half of it. Taking a cluster
            # filtered the entry list and left all 246 people standing, so the
            # heading said one thing and the table said another. A member is in
            # the window if their attested years cross it; an undated member
            # cannot be placed in or out of it, so they stay and the note says
            # so rather than dropping them silently.
            _wf = (request.query_params.get("date_from") or "")[:4]
            _wt = (request.query_params.get("date_to") or "")[:4]
            windowed = _wf.isdigit() and _wt.isdigit()
            n_outside = 0
            if windowed:
                lo, hi = sorted((int(_wf), int(_wt)))
                keep = [r for r in roster
                        if r["from"] is None or (r["from"] <= hi and r["to"] >= lo)]
                n_outside = len(roster) - len(keep)
                roster = keep

            # The member strips, drawn on the corpus axis so two rows are
            # comparable. ONE query for the page, bounded by the rows it
            # draws; the owner asked for these twice ("i did actually like the
            # timeline thing for families", "i want to see the entry marks on
            # the timelines!") so they are kept, as ink inside a row whose
            # whole height is the link.
            per_member: dict = {}
            _strip_rows = [r for r in roster if r["from"]][:120]
            _pids = [m["id"] for r in _strip_rows for m in r["members"]]
            if _pids:
                _qm = ",".join("?" * len(_pids))
                for r in conn.execute(
                        f"SELECT ep.person_id AS pid, e.year AS key,"
                        f" COUNT(*) AS n FROM entry_persons ep"
                        f" JOIN entries e ON e.id = ep.entry_id"
                        f" WHERE ep.person_id IN ({_qm})"
                        f"   AND e.year IS NOT NULL"
                        f" GROUP BY pid, key ORDER BY key", _pids):
                    per_member.setdefault(r["pid"], []).append(
                        {"key": r["key"], "n": r["n"]})
            for r in _strip_rows:
                r["series"] = _sum_years(per_member, r["members"])

            # Two rows across the same years are the one thing an axis showed
            # that words did not, and the shared helper only marks them where
            # they are the exception (see analytics.mark_overlaps).
            roster_overlap = analytics.mark_overlaps(
                [r for r in roster if r["first_date"]]) if roster else None
            n_inferred = sum(1 for r in roster if r["inferred"])
            mark_inferred = analytics.worth_marking(n_inferred, len(roster))

            def fam_url(**over):
                params = {"all": "1" if show_all else None,
                          "with": with_param or None,
                          "drop": (",".join(sorted(drop_keys)) or None),
                          # combined is the default; only its absence is off
                          "combine": None if combine else "0"}
                params.update(over)
                qs = urlencode({k: v for k, v in params.items() if v})
                return f"/family/{key}" + (("?" + qs) if qs else "")

            # family-editor chips: every surname-sound currently counted, each
            # removable except the base family the page is keyed on
            key_label: dict = {}
            for m in members:
                kk = m["surname_key"]
                if kk and kk not in key_label:
                    key_label[kk] = m["surname"] or kk
            # The base chip carries the page's own name. It used to take the
            # first member's surname instead, so /family/hal put a chip reading
            # "Hall" under a heading reading "Hale" and left a reader deciding
            # which was the real one.
            counted = [{"key": k,
                        "label": label if k == key else key_label.get(k, k),
                        "removable": k != key,
                        "drop_url": fam_url(drop=",".join(sorted(drop_keys | {k})))}
                       for k in keys]

            # A family already counted on this page is not a suggestion to
            # combine it. /family/sutn listed Suthton and Stutton as chips of
            # "this family's name" AND under "possibly the same family, not
            # merged", and /family/mortmr said it of Marchia and Mortuo: the
            # page contradicted itself because `similar` was computed before
            # the autocombine and never told what the combine took. Only the
            # families still OUTSIDE the view can be offered.
            similar = [f for f in similar if f["key"] not in keys]

            # The spellings, split by what says they are one name. A flat list
            # of ninety-six forms under one heading is the "confusing and
            # seemingly contradictory" part: it puts Caetani and Foulsutton
            # beside Sutton with nothing to tell a reader which is which. So
            # each spelling is asked, and the three answers are kept apart:
            # the rolls SAID so (an alias line, quoted), the editors' indexes
            # say it is a different name (quoted, with the volumes), or
            # nothing but the sound connects it, which is most of them and is
            # what the heading has always silently meant.
            spelt_same, spelt_said, spelt_other = [], [], []
            for s in spellings:
                if surnamepairs.are_two_names(label, s):
                    spelt_other.append({"name": s,
                                        "why": surnamepairs.why(label, s)})
                elif surnamepairs.are_one_name(label, s):
                    spelt_said.append({"name": s,
                                       "why": surnamepairs.why(label, s)})
                else:
                    spelt_same.append(s)
            # THE SENTENCE THAT NAMES THE FAMILY. `_n` counts surface strings,
            # and a surface string is not a spelling: `Burton` and `Burton'`
            # are one name with the ending suspended, `Talbot` and `TALEBOT`
            # are one name and a scan error. Counting the strings made the
            # "and N other forms" beside the sentence too high on every page
            # that has either, and let damage lead a page -- /family/gifrd
            # opened "Giffard, Gift'ard, Giflfard", two thirds of it noise.
            _plain = spelt_same + [d["name"] for d in spelt_said]
            spelt_shown, spelt_others = textfmt.spelling_exemplars(
                {f: _n.get(f, 0) for f in _plain}, head=label)
            # AND WHICH OF THOSE NAMES THE PAGE BORROWED. A dropped key
            # has no members left by now, so it annotates nothing.
            borrowed, borrowed_why = borrowed_reasons(members, key, pulled_why)
            # WHICH CHIP HOLDS WHICH SPELLING. Four chips sat above a flat run
            # of twenty-five forms and nothing joined them, so a reader could
            # not tell whether "Idle" covered "Idel", "Idley" and "Iddeleye"
            # or only itself: "SO confusing. the chip spelling groups (should
            # at least show what they contain) vs all the other ones". The
            # mapping was already in hand -- a chip IS a surname_key and every
            # member carries one -- it was simply never passed through, so the
            # page explained in a sentence what it could have shown.
            _same = set(spelt_same)
            _by_key: dict = {}
            for m in members:
                if m["surname"]:
                    _by_key.setdefault(m["surname_key"], set()).add(
                        m["surname"].strip())
            for c in counted:
                c["forms"] = sorted(f for f in _by_key.get(c["key"], ())
                                    if f in _same)
            add_failed = [t for t in
                          request.query_params.get("addfail", "").split(",")
                          if t.strip()]
            # The summary graph the family page opens on: entries over time,
            # summed in memory from the per-member year series the timeline rows
            # already carry, so it costs no query on a family of four hundred.
            # And the offices two or more of them held -- the family's shared
            # standing, which is nowhere on the per-person rows.
            fam_titles = spine.family_titles(conn, key)
            n_split = sum(1 for v in member_splits.values() if v)

            # ── THE FAMILY'S OWN CLUSTER RAIL, and its entries ────────────
            #
            # The same component the person page draws, on the same rule: the
            # entries make their own buckets. A family is the person page's
            # question at a different scale -- when does this NAME appear, and
            # where are the gaps -- so it gets the same answer, which is also
            # the standing rule that one picture is drawn one way everywhere.
            _mids = [m["id"] for m in members]
            fam_clusters, fam_subjects, fam_entries = [], [], None
            if _mids:
                _qm = ",".join("?" * len(_mids))
                _scope = (f"e.id IN (SELECT entry_id FROM entry_persons"
                          f" WHERE person_id IN ({_qm}))"
                          f" AND {canonical_sql(conn, 'e')}")
                _yt = spine.year_type_series(conn, _scope, _mids)
                # Six, not ten: a family's shape is coarser than one
                # person's, and ten rows of rail pushed the table --
                # which is what the page is for -- below the fold.
                fam_clusters = analytics.year_clusters(_yt, cap=6)
                fam_subjects = spine.subject_counts(_yt)
                # THE PAGE LINKS TO ENTRIES. It did not link to a single one:
                # a page about a family with 474 entries in it, and no route
                # from it to any of them. Ten rows and a way to the rest,
                # windowed by the rail like the person page's list.
                _yf = (request.query_params.get("date_from") or "")[:4]
                _yt2 = (request.query_params.get("date_to") or "")[:4]
                fam_entries = spine.entries_where(
                    conn, _scope, _mids,
                    year_from=_yf if _yf.isdigit() else None,
                    year_to=_yt2 if _yt2.isdigit() else None,
                    sort="year", limit=10, offset=0)
                # `entries_where` composes the row; the collapse is the
                # caller's, because the place and county lists print every
                # reading and are not being changed tonight.
                fam_entries["entries"] = spine.collapse_readings(
                    fam_entries["entries"])
            return render(request, "dim_family.html", {
                "jsonld": [seo.breadcrumb_jsonld(settings.site_base_url, (
                    ("People", "/people"), ("Families", "/families"),
                    (label, f"/family/{key}")))],
                "report_slug": key,
                "fam_titles": fam_titles,
                "fam_clusters": fam_clusters, "fam_subjects": fam_subjects,
                # ONE AXIS ON ONE PAGE. The member strips used to be drawn on
                # the corpus span so a member's row here matched their own
                # page's bar; their own page's rail is now drawn on that
                # record's own years, so the corpus scale matched nothing and
                # left the strips squeezed into a fifth of their column. They
                # share the axis directly above them instead -- the rail's --
                # and the two years printed over it are the page's only scale.
                "fam_span": ((fam_clusters[0]["y0"], fam_clusters[-1]["y1"])
                             if fam_clusters else None),
                "fam_entries": fam_entries,
                "fam_sort_state": fam_sort_state,
                "windowed": windowed, "n_outside": n_outside,
                "fam_columns": (("name", "Name", "asc"), ("years", "Years", "asc"),
                                ("entries", "Entries", "desc"),
                                ("noted", "Noted as", "asc")),
                "n_split": n_split,
                "_conn": conn, "members": members, "visible": visible,
                "roster": roster,
                "roster_overlap": roster_overlap,
                "mark_inferred": mark_inferred, "n_inferred": n_inferred,
                "y0": y0, "y1": y1,
                "hide_singles": hide_singles, "n_singles": n_singles,
                "show_all_url": fam_url(all="1"),
                "collapse_url": fam_url(all=None),
                "combine": combine,
                "combine_url": fam_url(combine="0" if combine else None),
                # THE SENTENCE NAMES ONLY WHAT NOTHING REFUSES. The split
                # above has existed for weeks and the summary sentence went on
                # reading the FLAT list, so /family/ros opened "people named
                # Roce, Roes', Roger" and then said, one paragraph later, "the
                # printed indexes seat 'Roger' apart from Ros, under different
                # counties". Two contradictory statements about the same name,
                # adjacent, both from the same page.
                #
                # `spelt_said` is included: the rolls wrote "A alias B", which
                # is the strongest evidence there is that they are one name.
                # Only the refused ones come out, and they keep their own
                # sentence with the evidence in the title attribute.
                "spelt_plain": _plain,
                "spelt_shown": spelt_shown, "spelt_others": spelt_others,
                "borrowed": borrowed, "borrowed_why": borrowed_why,
                "spellings": spellings, "spelt_same": spelt_same,
                "spelt_said": spelt_said, "spelt_other": spelt_other,
                "counted": counted, "reset_url": f"/family/{key}",
                "add_failed": add_failed, "has_edits": bool(drop_keys or with_param),
                "with_value": with_param, "drop_value": ",".join(sorted(drop_keys)),
                "married_in": married_in,
                "member_splits": member_splits,
                "total_entries": total_entries, "label": label, "key": key,
                "preview": preview, "merge_keys": keys,
                "similar": similar,
                "contact_email": CONTACT_EMAIL,
                # Two real counts, not a bare word. `total_entries` and the
                # roster are already summed for the page; the members' stored
                # date span is NOT used, because it is a wider envelope than
                # the entries and its empty case falls back to the corpus
                # bounds, which would print a lifetime nobody measured.
                "page_title": f"{label} family",
                "meta_description": (
                    f"The {label} family in the calendared rolls of medieval "
                    f"England: {seo.count_of(len(members), 'person', 'people')}, "
                    f"{seo.count_of(total_entries, 'entry', 'entries')}, and the "
                    f"spellings the name is written under.")})
        finally:
            conn.close()

    @app.get("/name/{name_slug}", response_class=HTMLResponse)
    def name_page(request: Request, name_slug: str):
        """The printed-index headword, which replaced the phonetic family key.

        etl.identity groups spellings under the headword the volume editors
        filed them at. The family template renders it; what changes is which
        spellings are gathered, not how they are shown.

        THE CANONICAL IS THE FAMILY PAGE, and this comment used to say the
        opposite -- "/name/eure is the address a reader is given and
        /family/er redirects to it". Measured 2026-09-23: /family/er answers
        200 and redirects nowhere, the sitemap carries 45,000 /family/ URLs
        and not one /name/, and every template that links one of these links
        /family/. So the redirect described here was never built and the
        address a reader is actually given is the other one.

        Left as an alias rather than made to redirect, because the headword
        address is worth keeping and a 301 on 100,204 URLs is the owner's
        call. What it must not do is claim to be the original: the two serve
        the same page to the byte, and two self-canonical copies of 100,204
        pages is duplicate content at a scale that matters on a site
        indexing at 0.68%.
        """
        if not searchlib.CODE_RE.match(name_slug):
            raise HTTPException(status_code=404, detail="Unknown name.")
        conn = get_conn()
        try:
            keys = permalinks.name_group_keys(conn, name_slug)
        finally:
            conn.close()
        if not keys:
            raise HTTPException(status_code=404, detail="Unknown name.")
        # THROUGH THE SCOPE, because family_page is a route handler and an
        # extra keyword on it would become a query parameter. _with_keys
        # rebuilds the Request from a copy of the scope, so the scope is what
        # survives the hand-off; web.context.render reads it there.
        req = _with_keys(request, keys[1:])
        req.scope["canonical_path"] = f"/family/{keys[0]}"
        return family_page(req, keys[0])

    @app.get("/api/family/{key}/network")
    def api_family_network(key: str):
        if not searchlib.CODE_RE.match(key):
            raise HTTPException(status_code=404, detail="Unknown family.")
        conn = get_conn()
        try:
            return JSONResponse(analytics.family_network(conn, key))
        finally:
            conn.close()

    # robots.txt, the sitemaps and the API catalogue
