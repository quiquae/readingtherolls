"""Every column a pass writes to entry_tag is in entry_tag's own schema.

THE FAULT THIS GENERALISES

`confidence` was added by an ALTER at the END of the tagging chain, in
etl.tagconfidence. etl.foldheads runs BEFORE that and carries the column
through a merge, so on any corpus that had not already been through
tagconfidence once it died with

    sqlite3.OperationalError: table entry_tag has no column named confidence

The served corpus had been through it, so every run on the live database
passed and the fault only appeared on the 693,224-entry rebuild, five weeks
and one accident later. A column that exists because a pass happened to run
is not part of a schema; it is a fact about last Tuesday.

So this reads the column names out of the SQL every module writes and asks
that entry_tag's CREATE TABLE knows them. A pass may still ALTER the column
into an older corpus -- both tagconfidence and foldheads do -- but it may not
be the only place the column is written down.
"""
import re

from .projectfiles import ROOT, project_py

SCHEMA_OWNER = ROOT / "etl" / "entrytags.py"


def _declared() -> set[str]:
    src = SCHEMA_OWNER.read_text()
    body = re.search(r"CREATE TABLE IF NOT EXISTS entry_tag \((.*?)\n\);",
                     src, re.S)
    assert body, "etl/entrytags.py no longer declares entry_tag"
    cols = set()
    for line in body.group(1).splitlines():
        line = line.strip()
        if not line or line.startswith("--") or line.upper().startswith(
                ("PRIMARY KEY", "UNIQUE", "FOREIGN KEY", "CHECK")):
            continue
        cols.add(line.split()[0].strip(","))
    return cols


def _written() -> dict[str, set[str]]:
    """module -> the columns it names in an INSERT INTO entry_tag (...)."""
    out: dict[str, set[str]] = {}
    for py in sorted(project_py()):
        if "tests" in py.parts:
            continue
        src = py.read_text(errors="replace")
        if "entry_tag" not in src:
            continue
        # the column list of an INSERT, however the string is split across
        # source lines: join the literal pieces first.
        flat = re.sub(r'"\s*\n\s*"', "", src)
        flat = re.sub(r"'\s*\n\s*'", "", flat)
        cols: set[str] = set()
        for m in re.finditer(r"INSERT(?: OR \w+)? INTO entry_tag\s*\(([^)]*)\)",
                             flat, re.I):
            cols |= {c.strip() for c in m.group(1).split(",") if c.strip()}
        for m in re.finditer(r"UPDATE(?: OR \w+)? entry_tag SET ([a-z_]+)\s*=",
                             flat, re.I):
            cols.add(m.group(1))
        if cols:
            out[str(py.relative_to(ROOT))] = cols
    return out


def test_the_schema_declares_confidence():
    """The column whose absence broke the rebuild."""
    assert "confidence" in _declared()


def test_no_pass_writes_a_column_the_schema_does_not_know():
    declared = _declared()
    bad = []
    for mod, cols in _written().items():
        for c in sorted(cols - declared):
            bad.append(f"{mod} writes entry_tag.{c}, which is in no"
                       f" CREATE TABLE")
    assert not bad, (
        "columns written but not declared:\n  " + "\n  ".join(bad)
        + "\n\nAdd them to the CREATE TABLE in etl/entrytags.py. A column"
          " that exists only because some pass ALTERed it in is not part of"
          " the schema, and the next corpus built from scratch will not have"
          " it.")


def test_something_was_actually_checked():
    """A regex that matches nothing reports a pass."""
    w = _written()
    assert len(w) >= 3, f"only {len(w)} modules matched: the scan is broken"
    assert len(_declared()) >= 6, _declared()
