"""A measure called `english` must not be built from Latin.

Two faults in opposite directions, both in `scripts/ocr_failure_kinds.py`.

`english_vocab` built the corpus's "own English" with a SQL `LIMIT 60000` and
no ORDER BY: the first 60,000 rows in insertion order, 42 of 186 volumes. That
vocabulary (8,387 words, measured 25 November) is a strict subset of the
corpus-wide one (36,637), so it could only withhold a real word.

Reading the whole corpus instead was WORSE, and #301 shipped it. The corpus
holds 21 Latin volumes and 2 mixed, so their words entered the vocabulary and
a Latin volume scored high on `english`. `classify` reads
`latin_words >= 0.02 and english < <threshold>`, so "abbreviated latin" fell
from 16 volumes to 6: five Close Rolls, two more Close and three Patent Rolls
Latin editions were told to "re-read it with a better crop" rather than to use
"a Latin/MUFI model" -- the opposite of the truth for them. Every one of those
ten has `latin_marks` of 0.000, so the first clause never held them. The cap
had been protecting the measure by accident, the first 60,000 rows being
mostly English calendars.

The vocabulary now comes from the volumes `data/aalt/volume_language.csv`
calls English (163 of 186), uncapped, and the threshold is chosen on a tuning
split rather than by hand.

What these pin is the CAUSE, not the count. A test asserting "16 volumes" would
pass if a wrong vocabulary happened to land on 16; a test asserting that words
peculiar to the Latin volumes are absent fails for the right reason.
"""
from __future__ import annotations

import csv
import importlib.util
import os
import sqlite3

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "scripts", "ocr_failure_kinds.py")
LANGS = os.path.join(ROOT, "data", "aalt", "volume_language.csv")


def _mod():
    spec = importlib.util.spec_from_file_location("ocr_failure_kinds", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _served():
    """The served corpus by this suite's convention, never the cwd."""
    for p in (os.environ.get("ROLLS_DB") or "",
              os.path.join(ROOT, "data", "db.nosync", "rolls_public_demo.db"),
              os.path.join(ROOT, "data", "rolls_current.db")):
        if p and os.path.exists(p) and os.path.getsize(p) > 1_000_000:
            return p
    return None


def _queries_of(fn_name: str) -> list[str]:
    """The SQL a function runs, excluding its docstring.

    The docstring QUOTES the old `LIMIT 60000` while explaining the fault, so
    a check over the whole source fails on prose. Read what the function
    executes, which is what the fault was in.
    """
    import ast
    tree = ast.parse(open(SCRIPT, encoding="utf-8").read())
    for n in ast.walk(tree):
        if not (isinstance(n, ast.FunctionDef) and n.name == fn_name):
            continue
        # The docstring is the first statement. Skip it BY IDENTITY:
        # `ast.get_docstring` returns it cleaned of indentation, so comparing
        # its text against the raw Constant never matches and lets it through.
        body = list(n.body)
        if (body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            body = body[1:]
        out = []
        for stmt in body:
            for k in ast.walk(stmt):
                if isinstance(k, ast.Constant) and isinstance(k.value, str):
                    out.append(k.value)
                elif isinstance(k, ast.JoinedStr):           # an f-string
                    out.append("".join(
                        p.value for p in k.values
                        if isinstance(p, ast.Constant)
                        and isinstance(p.value, str)))
        return out
    raise AssertionError(f"{fn_name} is gone from {SCRIPT}")


def test_the_vocabulary_asks_the_language_list():
    """It must read `volume_language.csv`, not every volume."""
    src = open(SCRIPT, encoding="utf-8").read()
    body = src[src.index("def english_vocab("):]
    body = body[:body.index("\ndef ", 1)]
    assert "volume_language.csv" in body, (
        "english_vocab does not consult the English volume list, so Latin"
        " volumes' words can enter a vocabulary called English")
    sql = " ".join(_queries_of("english_vocab"))
    assert "volume_code IN" in sql or "volume_code in" in sql, (
        f"english_vocab runs no query restricted by volume. Its SQL: {sql!r}")
    assert "60000" not in sql, (
        f"the insertion-order cap is back in the SQL it runs: {sql!r}."
        " The first 60,000 rows are 42 of 186 volumes.")


def test_the_latin_threshold_is_a_named_constant_with_its_tuning_recorded():
    m = _mod()
    assert hasattr(m, "LATIN_ENGLISH_MAX"), (
        "the threshold is inline again; it must be named so its tuning can be"
        " read beside it")
    assert 0.0 < m.LATIN_ENGLISH_MAX < 1.0
    src = open(SCRIPT, encoding="utf-8").read()
    around = src[max(0, src.index("LATIN_ENGLISH_MAX") - 1200):
                 src.index("LATIN_ENGLISH_MAX") + 200]
    assert "tuning split" in around.lower() or "held" in around.lower(), (
        "no tuning recorded beside the threshold: this project chooses a"
        " threshold on a split, never by hand")


def test_classify_reads_the_named_threshold():
    """A constant nothing reads is no fix."""
    src = open(SCRIPT, encoding="utf-8").read()
    body = src[src.index("def classify("):]
    body = body[:body.index("\ndef ", 1)]
    assert "LATIN_ENGLISH_MAX" in body, (
        "classify still carries its own number instead of the named one")


def test_a_latin_volume_is_not_called_english(tmp_path):
    """The whole point, on a fixture: Latin words must not be in the vocabulary.

    Two volumes, one English and one Latin. The Latin one's distinctive words
    appear nowhere in the English one. A vocabulary built from both contains
    them; a vocabulary built from the English volume alone does not.
    """
    m = _mod()
    db = tmp_path / "corpus.db"
    conn = sqlite3.connect(db)
    conn.executescript("""
        CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);
        CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INTEGER,
            entry_text TEXT, is_canonical INTEGER DEFAULT 1);
    """)
    conn.execute("INSERT INTO volumes VALUES (1, 'eng/vol')")
    conn.execute("INSERT INTO volumes VALUES (2, 'lat/vol')")
    eng = ("The king grants licence to the abbot and convent of the house "
           "that they may hold the manor with all appurtenances for ever, "
           "rendering yearly to the exchequer the accustomed farm. ") * 4
    lat = ("Rex concessit abbati et conventui quod habeant manerium cum "
           "pertinenciis suis imperpetuum reddendo annuatim scaccario "
           "firmam consuetam sicut carta testatur. ") * 4
    for i in range(40):
        conn.execute("INSERT INTO entries (volume_id, entry_text) VALUES (1, ?)", (eng,))
        conn.execute("INSERT INTO entries (volume_id, entry_text) VALUES (2, ?)", (lat,))
    conn.commit()

    langs = tmp_path / "volume_language.csv"
    with open(langs, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["volume_code", "language"])
        w.writerow(["eng/vol", "english"])
        w.writerow(["lat/vol", "latin"])

    got = m.english_vocab(conn, langs_csv=str(langs))
    latin_only = {"concessit", "abbati", "conventui", "pertinenciis",
                  "imperpetuum", "annuatim", "scaccario", "consuetam",
                  "testatur"}
    leaked = latin_only & got
    assert not leaked, (
        f"Latin words are in the English vocabulary: {sorted(leaked)}."
        " A volume of Latin will score high on `english` and lose its"
        " 'abbreviated latin' diagnosis, which is what #301 did to ten"
        " Latin editions.")
    assert "licence" in got and "exchequer" in got, (
        "the English volume's own words are missing: the restriction took"
        " the wrong volumes")


def test_without_the_language_list_it_says_so(tmp_path, capsys):
    """A silently wider vocabulary is what caused both faults."""
    m = _mod()
    db = tmp_path / "c.db"
    conn = sqlite3.connect(db)
    conn.executescript("""
        CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);
        CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INTEGER,
            entry_text TEXT, is_canonical INTEGER DEFAULT 1);
    """)
    conn.execute("INSERT INTO volumes VALUES (1, 'v')")
    for _ in range(30):
        conn.execute("INSERT INTO entries (volume_id, entry_text) VALUES (1, ?)",
                     ("the king grants licence to the abbot of the house " * 8,))
    conn.commit()
    m.english_vocab(conn, langs_csv=str(tmp_path / "absent.csv"))
    said = capsys.readouterr().err
    assert "no English volume list" in said or "every volume" in said, (
        "it read every volume without saying so")


def test_the_latin_volumes_are_still_caught_on_the_served_corpus():
    """Measured 25 November: 16 of 23, 0 English wrongly called Latin."""
    db = _served()
    if not db:
        pytest.skip("the served corpus is not on this machine")
    if not os.path.exists(LANGS):
        pytest.skip("no volume_language.csv")
    m = _mod()
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    with open(LANGS, encoding="utf-8-sig", newline="") as fh:
        langs = {r["volume_code"]: r["language"] for r in csv.DictReader(fh)}
    voc = m.english_vocab(conn, langs_csv=LANGS)
    tp = fp = fn = 0
    for row in conn.execute("SELECT volume_code FROM volumes ORDER BY volume_code"):
        v = row["volume_code"]
        if v not in langs:
            continue
        rows = [r[0] or "" for r in conn.execute(
            "SELECT e.entry_text FROM entries e JOIN volumes v ON v.id=e.volume_id"
            " WHERE v.volume_code=? AND e.entry_text IS NOT NULL"
            " ORDER BY e.id LIMIT ?", (v, m.SAMPLE))]
        if not rows:
            continue
        kind = m.classify(m.measure_texts(rows, voc, v))[0]
        is_latin = langs[v] in ("latin", "mixed")
        says = kind == "abbreviated latin"
        tp += is_latin and says
        fp += (not is_latin) and says
        fn += is_latin and not says
    assert fp == 0, f"{fp} English volumes called 'abbreviated latin'"
    assert tp >= 14, (
        f"only {tp} of {tp + fn} Latin volumes diagnosed 'abbreviated latin'."
        " 16 were caught on 25 November; #301's corpus-wide vocabulary caught"
        " 6, and each one it loses is a Latin edition told to re-crop instead"
        " of to use a Latin model.")
