"""The built people network, opened where it lies and never rebuilt here.

``etl.network`` measures the whole corpus once and writes its edge set to a
SEPARATE small database (``data/rolls_network.db``, 53 MB against the corpus's
4.9 GB). Separate on purpose: the corpus is replaced wholesale on every deploy,
so a derived graph stored inside it would be rebuilt with it or lost with it.
This module is the only place the website opens that file, so no page has to
know where it sits, and every page behaves the same on a deploy that has not
shipped it (the network is simply absent and the pages fall back).

Four rules hold everywhere below, and they are why this is a module rather
than a few queries in ``web/app.py``.

READ ONLY, ALWAYS. Opened ``mode=ro``, and the corpus is ATTACHed ``mode=ro``
too. Nothing here writes to either file. The attach is what lets one query ask
the network and the corpus together, which is the only way a count over edges
can be honest (see below).

THE NUMBER BESIDE A NAME IS COUNTED IN THE CORPUS THE READER IS BROWSING, not
read off the edge row. The edge set was built against one build of the corpus
and the site may serve a slimmed one: 28,966 of the 77,121 people in the edge
set are not in the public build, so 30,351 of its 123,259 edges point at
somebody this reader cannot open. An edge row's own ``entries`` count would
therefore disagree with the list it links to. The network chooses, orders and
characterises the companions; the corpus counts them.

A SCORE IS NEVER PRINTED. The pass's mass, its Chung-Lu expectation and its
per-band threshold decide one WORD, exact / inferred / uncertain, which is the
project's confidence vocabulary everywhere else. That word is what a reader
sees. No lift, no p-value, no percentage.

AN EDGE IS A PROPOSAL. Nothing here was confirmed by a person. The wording the
pages use says so, and ``etl.network``'s own review file
(``data/aalt/network_edge_review.csv``) is where a human disposes of them.
"""
from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path

from etl.db import connect as db_connect
from etl.nameparts import MATCH_STOP_TOKENS
from etl.parallel_text import edit_distance
from etl.phonetic import normalize_token, skeleton

REPO_ROOT = Path(__file__).resolve().parent.parent

# What each confidence word means for an EDGE, which is not what it means for a
# date. The page shows the word and hangs this off it, so the two vocabularies
# cannot drift into meaning the same thing.
EDGE_CONFIDENCE_HELP = {
    "exact": "The editors' own prose names this relationship. Not measured,"
             " stated.",
    "inferred": "They stand together far more often than two people this"
                " busy reach by chance, in shuffles of the whole corpus.",
    "uncertain": "They stand together more often than chance, but not so far"
                 " above it that the shuffles rule coincidence out.",
}
# Strongest first, so a list mixing bases sorts the same way everywhere.
CONFIDENCE_RANK = {"exact": 0, "inferred": 1, "uncertain": 2}


def resolve_path(corpus_path: Path | str | None = None) -> Path:
    """Where the edge set lives.

    NETWORK_DB wins; then beside the corpus being served (how a deploy ships
    it, the same rule ``reports_db`` follows); then the repository's own
    ``data/``, which is where ``etl.network --out`` puts it and where a
    developer running against a corpus elsewhere will have it.
    """
    env = os.environ.get("NETWORK_DB", "").strip()
    if env:
        p = Path(env)
        return p if p.is_absolute() else (REPO_ROOT / p)
    if corpus_path:
        beside = Path(corpus_path).parent / "rolls_network.db"
        if beside.exists():
            return beside
    return REPO_ROOT / "data" / "rolls_network.db"


# Counts that cost half a second to take, remembered against the two files
# they were taken from, so replacing either (which is how this site deploys)
# retires them. Keyed by path and mtime rather than by connection, because the
# connection is per request: opening one and attaching the corpus is 3 ms.
_COUNT_MEMO: dict[tuple, dict[str, int]] = {}
# The same, for the one pass that decides which edges are one person twice.
_SAME_MEMO: dict[tuple, tuple] = {}


def _key(net_path, corpus_path) -> tuple | None:
    try:
        return (str(net_path), os.path.getmtime(net_path),
                str(corpus_path), os.path.getmtime(corpus_path))
    except OSError:
        return None


def open_network(corpus_path: Path | str) -> sqlite3.Connection | None:
    """The edge set with the corpus attached as ``corpus``, or None.

    A fresh connection per call, closed by the caller, which is how every page
    on this site opens the corpus too. None is a normal answer, not an error: a
    fixture corpus and a deploy that has not shipped the file both land here,
    and every caller falls back.
    """
    net_path = resolve_path(corpus_path)
    if _key(net_path, corpus_path) is None:
        return None
    try:
        # The shared opener, which gives the Row factory and the busy_timeout
        # every other database read on this site has. readonly=True opens it
        # through a file: URI, and that is also what makes a read-only ATTACH
        # expressible: URI filenames are a per-connection permission.
        conn = db_connect(str(net_path), readonly=True)
        conn.execute("ATTACH DATABASE ? AS corpus",
                     (f"file:{corpus_path}?mode=ro",))
        conn.execute("SELECT 1 FROM person_edges LIMIT 1").fetchone()
        conn.execute("SELECT 1 FROM corpus.persons LIMIT 1").fetchone()
        if not _built_for(conn):
            conn.close()
            return None
    except sqlite3.Error:
        return None                    # wrong shape, missing table, locked file
    return conn


# How many stored edge endpoints to test. 2,000 rows is one index read.
_PROOF_SAMPLE = 2000
# ...and how much of that sample has to be a person this corpus holds. A build
# slimmed for the public still resolves most of them (100% of the first 2,000
# on the current pair); an edge set from another corpus entirely resolves a
# handful by coincidence of numbering, which is exactly the case to refuse.
_PROOF_SHARE = 0.2


def _built_for(conn: sqlite3.Connection) -> bool:
    """Was this edge set built against the corpus now attached?

    Edges are stored by person id AND by slug. The id is what every join here
    uses and the slug is what the reader sees, so if the two disagree the
    network is pointing at people from another build: every name on every page
    would be wrong while every query still ran. That failure is silent, which
    is the only kind worth a guard, so this asks the question rather than
    assuming the answer, and one disagreement is enough to refuse.
    """
    row = conn.execute(
        "SELECT (SELECT COUNT(*) FROM"
        "   (SELECT a_id FROM person_edges LIMIT ?)) AS sampled,"
        " COUNT(*) AS resolvable, SUM(p.slug = e.a_slug) AS agreeing FROM"
        " (SELECT a_id, a_slug FROM person_edges LIMIT ?) e"
        " JOIN corpus.persons p ON p.id = e.a_id",
        (_PROOF_SAMPLE, _PROOF_SAMPLE)).fetchone()
    if not row or not row["sampled"] or not row["resolvable"]:
        return False
    return (row["agreeing"] == row["resolvable"]
            and row["resolvable"] >= _PROOF_SHARE * row["sampled"])


# The two directions of an undirected edge, written once. person_edges stores
# each pair once with a_id < b_id, so every read has to look both ways.
_EGO = (
    "SELECT CASE WHEN e.a_id = :pid THEN e.b_id ELSE e.a_id END AS other_id,"
    " e.confidence, e.basis, e.narrowed, e.entries AS built_entries,"
    " e.window_first, e.window_last, e.mass"
    " FROM person_edges e WHERE e.a_id = :pid OR e.b_id = :pid"
)


def ego_edges(net: sqlite3.Connection, person_id: int,
              limit: int | None = None) -> list[dict]:
    """This person's edges, strongest first, endpoints resolved in the corpus.

    Rows whose other end is not in the corpus being served are dropped here
    rather than by the caller: a name the reader cannot open is not a way in.
    """
    sql = (f"SELECT x.*, p.slug, p.display_name, p.canonical_name,"
           f" p.entry_count FROM ({_EGO}) x"
           f" JOIN corpus.persons p ON p.id = x.other_id"
           f" ORDER BY x.mass DESC")
    if limit:
        sql += f" LIMIT {int(limit)}"
    return [dict(r) for r in net.execute(sql, {"pid": person_id})]


def edge_between(net: sqlite3.Connection, a_id: int, b_id: int) -> dict | None:
    """The one edge for a pair, whichever way round it was stored."""
    lo, hi = (a_id, b_id) if a_id < b_id else (b_id, a_id)
    row = net.execute(
        "SELECT confidence, basis, narrowed, entries AS built_entries,"
        " window_first, window_last FROM person_edges"
        " WHERE a_id = ? AND b_id = ?", (lo, hi)).fetchone()
    return dict(row) if row else None


def degree(net: sqlite3.Connection, person_id: int) -> int:
    """How many people this one is connected to, in the served corpus.

    A real count, so a page that shows twelve of them can say so.
    """
    return net.execute(
        f"SELECT COUNT(*) AS n FROM ({_EGO}) x"
        f" JOIN corpus.persons p ON p.id = x.other_id",
        {"pid": person_id}).fetchone()["n"]


def _name_parts(name: str) -> tuple[str | None, str | None]:
    """A name split into forename and the rest, with the scribal particles
    dropped: "William de Cusantia" -> ("William", "Cusantia").

    The particles come from etl.nameparts, which is the one lexicon for them:
    a private list here would be the sixth, and the ones this needs (atte, la,
    fitz) are exactly the ones the private lists kept getting wrong.
    """
    toks = [t for t in re.split(r"[^A-Za-z']+", name or "") if t]
    core = [t for t in toks
            if t.lower().strip("'") not in MATCH_STOP_TOKENS]
    if not core:
        return None, None
    return core[0], (" ".join(core[1:]) or None)


def one_person_twice(a_name: str, b_name: str) -> bool:
    """Is this "connection" one man under two spellings?

    THE MEASUREMENT BEHIND THIS. The corpus-wide list is ordered by mass, and
    two spellings of one person co-occur in every entry that names him, so they
    float to the very top: 6 of the first 25 rows, against 467 of all 91,783
    edges (0.5%). The defect is concentrated exactly where a reader meets it,
    which is why the owner read the page as "half of the connections stuff
    looks like the same person being named". They were reading page one.

    The test is deliberately asymmetric between the two halves of a name,
    because the two halves carry different evidence. The FORENAME must agree
    once normalised: John and Joan are different people, and "John Wake and
    Joan Wake" is a husband and wife, which is a real connection and the kind
    this page exists to show. The SURNAME is allowed to wander, because that is
    where the scribes and the OCR do their damage: Cusantia/Cusancia,
    Coo/Cok, Malvayn/Malewayn, Cranthorn/Crauthorn.

    Both halves reuse the machinery the rest of the site already matches names
    with (etl.phonetic for the sound of a surname, etl.parallel_text for the
    cheap capped edit distance), so a spelling this site folds together
    anywhere else folds together here too.

    It errs toward saying no. Hand-checked against 19 pairs off the top of the
    live list it agreed on all 19, and the pairs it misses (Harley/Herle before
    the skeleton test was added, Belcampo/Campo still) are ones it leaves in
    the list. A false yes hides a real connection; a false no shows a dull row.
    """
    fa, sa = _name_parts(a_name)
    fb, sb = _name_parts(b_name)
    if not fa or not fb or normalize_token(fa) != normalize_token(fb):
        return False
    if not sa or not sb:
        return sa == sb
    ka = "".join(skeleton(w) for w in sa.split())
    kb = "".join(skeleton(w) for w in sb.split())
    if ka and (ka == kb or edit_distance(ka, kb, 1) <= 1):
        return True
    na = "".join(normalize_token(w) for w in sa.split())
    nb = "".join(normalize_token(w) for w in sb.split())
    return bool(na) and edit_distance(na, nb, 2) <= 2


def same_person_edges(net: sqlite3.Connection,
                      corpus_path: Path | str | None = None) -> set[tuple]:
    """Every edge whose two ends are one person spelled twice, as (a_id, b_id).

    One pass over the join, remembered against the two files it was taken from,
    exactly as `edge_counts` is: the whole edge set is 91,783 rows and the pass
    is well under a second, and it has to be complete rather than sampled
    because the page pages through it and both its count and its pagination
    have to be right.
    """
    return _same_person_scan(net, corpus_path)[0]


def _same_person_scan(net: sqlite3.Connection,
                      corpus_path: Path | str | None = None):
    """(the pairs, how many of them per confidence word). One pass, memoized."""
    key = _key(resolve_path(corpus_path), corpus_path) if corpus_path else None
    memo = _SAME_MEMO.get(key) if key else None
    if memo is None:
        pairs, counts = set(), {"exact": 0, "inferred": 0, "uncertain": 0}
        for r in net.execute(
                "SELECT e.a_id, e.b_id, e.confidence,"
                " COALESCE(pa.display_name, pa.canonical_name) AS a_name,"
                " COALESCE(pb.display_name, pb.canonical_name) AS b_name"
                " FROM person_edges e"
                " JOIN corpus.persons pa ON pa.id = e.a_id"
                " JOIN corpus.persons pb ON pb.id = e.b_id"):
            if one_person_twice(r["a_name"], r["b_name"]):
                pairs.add((r["a_id"], r["b_id"]))
                counts[r["confidence"]] = counts.get(r["confidence"], 0) + 1
        counts[""] = len(pairs)
        memo = (pairs, counts)
        if key:
            _SAME_MEMO.clear()         # only ever one live pair of files
            _SAME_MEMO[key] = memo
    return memo


def _same_person_temp(net: sqlite3.Connection, pairs: set[tuple]) -> bool:
    """Put `pairs` in a TEMP table so one query can filter on them.

    A TEMP table is legal on a read-only database (it lives in the connection's
    own temp space, not in either file), and it keeps the filtering in SQL,
    which is the only way LIMIT/OFFSET paging and a COUNT can agree.
    """
    if not pairs:
        return False
    net.execute("CREATE TEMP TABLE IF NOT EXISTS same_person"
                " (a_id INTEGER, b_id INTEGER, PRIMARY KEY (a_id, b_id))")
    if not net.execute("SELECT 1 FROM temp.same_person LIMIT 1").fetchone():
        net.executemany("INSERT OR IGNORE INTO temp.same_person VALUES (?, ?)",
                        sorted(pairs))
    return True


def strongest(net: sqlite3.Connection, confidence: str = "",
              offset: int = 0, limit: int = 40,
              same_person: str = "exclude",
              corpus_path: Path | str | None = None) -> list[dict]:
    """The corpus's strongest connections, for browsing the whole edge set.

    `same_person` is "exclude" (the default list, which is the one a reader
    meets), "only" (the door out of it) or "" (everything, which is what one
    person's own page still shows: on an ego list the other spelling of a man's
    own name is a fact about HIM and belongs in front of the reader).
    """
    where = ["e.confidence = ?"] if confidence else []
    args: list = [confidence] if confidence else []
    if same_person in ("exclude", "only") and \
            _same_person_temp(net, same_person_edges(net, corpus_path)):
        where.append(
            ("NOT " if same_person == "exclude" else "")
            + "EXISTS (SELECT 1 FROM temp.same_person s"
              " WHERE s.a_id = e.a_id AND s.b_id = e.b_id)")
    elif same_person == "only":
        return []
    sql = " WHERE " + " AND ".join(where) if where else ""
    return [dict(r) for r in net.execute(
        "SELECT e.a_id, e.b_id, e.confidence, e.basis, e.narrowed,"
        " e.window_first, e.window_last,"
        " pa.slug AS a_slug, COALESCE(pa.display_name, pa.canonical_name) AS a_name,"
        " pb.slug AS b_slug, COALESCE(pb.display_name, pb.canonical_name) AS b_name"
        " FROM person_edges e"
        " JOIN corpus.persons pa ON pa.id = e.a_id"
        " JOIN corpus.persons pb ON pb.id = e.b_id"
        + sql + " ORDER BY e.mass DESC LIMIT ? OFFSET ?",
        (*args, int(limit), int(offset)))]


def edge_counts(net: sqlite3.Connection,
                corpus_path: Path | str | None = None) -> dict[str, int]:
    """How many connections there are to browse, by confidence and in total.

    Counted over the join with the corpus, so the number a page prints and the
    list it introduces cannot disagree: 30,351 of the 123,259 stored edges name
    somebody the public build does not carry.

    One pass for all four numbers, and remembered against the two files it was
    taken from: asking separately, per request, was 1.7 of the 3 seconds this
    page took.
    """
    key = _key(resolve_path(corpus_path), corpus_path) if corpus_path else None
    memo = _COUNT_MEMO.get(key) if key else None
    if memo is None:
        memo = {r["confidence"]: r["n"] for r in net.execute(
            "SELECT e.confidence, COUNT(*) AS n FROM person_edges e"
            " JOIN corpus.persons pa ON pa.id = e.a_id"
            " JOIN corpus.persons pb ON pb.id = e.b_id"
            " GROUP BY e.confidence")}
        memo[""] = sum(memo.values())
        if key:
            _COUNT_MEMO.clear()        # only ever one live pair of files
            _COUNT_MEMO[key] = memo
    return memo


def shared_entry_facts(conn: sqlite3.Connection, person_id: int,
                       other_ids: list[int]) -> dict[int, dict]:
    """For each of `other_ids`, the entries they and `person_id` are both
    named in: how many, and the years they run between.

    Counted in the corpus the reader is browsing, in one grouped query, so the
    "34 times" beside a name is the length of the list that name links to.
    """
    if not other_ids:
        return {}
    qm = ",".join("?" * len(other_ids))
    return {r["pid"]: {"n": r["n"], "y0": r["y0"], "y1": r["y1"]}
            for r in conn.execute(
                f"SELECT ep2.person_id AS pid, COUNT(DISTINCT ep.entry_id) AS n,"
                f" MIN(e.year) AS y0, MAX(e.year) AS y1"
                f" FROM entry_persons ep"
                f" JOIN entry_persons ep2 ON ep2.entry_id = ep.entry_id"
                f" JOIN entries e ON e.id = ep.entry_id"
                f" WHERE ep.person_id = ? AND ep2.person_id IN ({qm})"
                f" GROUP BY ep2.person_id",
                [person_id, *other_ids])}


def pair_counts(conn: sqlite3.Connection,
                pairs: list[tuple[int, int]]) -> dict[tuple[int, int], int]:
    """How many entries name both of each pair, in the corpus being served.

    One query for a whole page of pairs. The edge row carries a count of its
    own and it is NOT used: it was counted against the build the network was
    measured on, and on the public build of this corpus the two differ (127
    against 95 for the first pair tried). A number beside a link has to be the
    length of the list the link opens.
    """
    if not pairs:
        return {}
    ors = " OR ".join("(a.person_id = ? AND b.person_id = ?)" for _ in pairs)
    args = [x for p in pairs for x in p]
    got = {(r[0], r[1]): r[2] for r in conn.execute(
        f"SELECT a.person_id, b.person_id, COUNT(DISTINCT a.entry_id)"
        f" FROM entry_persons a JOIN entry_persons b"
        f" ON b.entry_id = a.entry_id WHERE {ors} GROUP BY 1, 2", args)}
    return {p: got.get(p, 0) for p in pairs}


def stated_roles(conn: sqlite3.Connection, person_id: int,
                 other_ids: list[int]) -> dict[int, dict]:
    """What the editors' prose calls the relationship, per counterpart.

    Only the role as written FROM this person ("husband of", "son of"), which
    is how the rest of the site words a kin claim, plus the entry it was read
    out of so the claim stays checkable. Where the clause was only recorded the
    other way round, it is turned about by naming the counterpart's role
    instead, which the template prints as "named as X's ...".
    """
    if not other_ids:
        return {}
    qm = ",".join("?" * len(other_ids))
    out: dict[int, dict] = {}
    for row in conn.execute(
            f"SELECT pr.related_person_id AS pid, pr.role, pr.event_type,"
            f" pr.uncertain, COUNT(*) AS n, 1 AS forward,"
            f" MIN(e.slug) AS src_slug FROM person_relationships pr"
            f" LEFT JOIN entries e ON e.id = pr.entry_id"
            f" WHERE pr.person_id = ? AND pr.related_person_id IN ({qm})"
            f" GROUP BY pr.related_person_id, pr.role"
            f" UNION ALL"
            f" SELECT pr.person_id AS pid, pr.role, pr.event_type,"
            f" pr.uncertain, COUNT(*) AS n, 0 AS forward,"
            f" MIN(e.slug) AS src_slug FROM person_relationships pr"
            f" LEFT JOIN entries e ON e.id = pr.entry_id"
            f" WHERE pr.related_person_id = ? AND pr.person_id IN ({qm})"
            f" GROUP BY pr.person_id, pr.role",
            [person_id, *other_ids, person_id, *other_ids]):
        got = out.get(row["pid"])
        # A pair may carry several clauses. Prefer one written from this
        # person, then a certain reading, then the one attested most often.
        rank = (0 if row["forward"] else 1, row["uncertain"] or 0, -row["n"])
        if got is None or rank < got["_rank"]:
            out[row["pid"]] = {"role": row["role"], "event": row["event_type"],
                               "uncertain": bool(row["uncertain"]),
                               "forward": bool(row["forward"]),
                               "src_slug": row["src_slug"], "n": row["n"],
                               "_rank": rank}
    for v in out.values():
        v.pop("_rank", None)
    return out


def associates(conn: sqlite3.Connection, net: sqlite3.Connection | None,
               person_id: int, limit: int = 12,
               drop_empty: bool = True) -> list[dict]:
    """Who this person stands beside: the built network's answer, counted here.

    The one function every surface uses, so the person page, the entries page,
    the pair view and the JSON API cannot rank the same people three ways.
    Each row carries what a reader needs to judge it: the name, how many
    entries name them both, the years those entries run between, the word for
    how sure we are, and, where the editors said it themselves, the kin role
    and the entry it was read from.
    """
    if net is None:
        return []
    rows = ego_edges(net, person_id, limit=max(limit * 2, 24))
    ids = [r["other_id"] for r in rows]
    facts = shared_entry_facts(conn, person_id, ids)
    roles = stated_roles(conn, person_id, ids)
    out = []
    for r in rows:
        f = facts.get(r["other_id"]) or {"n": 0, "y0": None, "y1": None}
        if drop_empty and not f["n"]:
            # An edge can outlive the entries it was measured from (the public
            # build carries fewer). A short list offering a name whose evidence
            # the reader would not find is worse than one name shorter; the
            # full list keeps the row and says what happened to it, so its
            # length still answers "how many connections".
            continue
        role = roles.get(r["other_id"])
        out.append({
            "slug": r["slug"],
            "name": r["display_name"] or r["canonical_name"],
            "n": f["n"], "y0": f["y0"], "y1": f["y1"],
            "confidence": r["confidence"], "basis": r["basis"],
            "narrowed": bool(r["narrowed"]),
            "window_first": r["window_first"], "window_last": r["window_last"],
            "role": (role or {}).get("role"),
            "role_forward": (role or {}).get("forward", True),
            "role_uncertain": (role or {}).get("uncertain", False),
            "role_src": (role or {}).get("src_slug"),
        })
    # Stated kin first, then the measured associations, then the merely
    # suggestive ones; within a band the pair seen together most often.
    out.sort(key=lambda d: (CONFIDENCE_RANK.get(d["confidence"], 9), -d["n"]))
    return out[:limit]
