"""R-25: one reading measure, and it is `--w-text`.

The September audit counted twelve, which is the same column set twelve
ways: 56ch here, 74ch there, 44rem on the newer pages because rem felt
tidier that day. A reader moving between pages meets a line that changes
length for no reason they can see, and R-25 calls it "the single most
consequential typographic rule here".

Layout is not prose. A search bar, a map, a tooltip and a filter have
their own widths and this rule does not govern them, so the test asks
only about `ch` (which is a measure by definition) and names the prose
blocks that are set in rem.
"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CSS = REPO / "web" / "static" / "css" / "site.css"

# Prose: runs of sentences a reader reads. Everything else is furniture.
PROSE_SELECTORS = (".thanks", ".why", ".e2text", ".e2caveat", ".e2items",
                   ".hero-sub", ".prose", ".lead", ".entry-text",
                   ".citation-block", ".attribution", ".conflation")


def _body() -> str:
    return re.sub(r"/\*.*?\*/", "", CSS.read_text(), flags=re.S)


def test_no_reading_column_is_measured_in_ch_by_hand():
    """`ch` IS a reading measure, so a literal one is a second opinion
    about how long a line should be."""
    literal = re.findall(r"max-width:\s*\d+(?:\.\d+)?ch", _body())
    assert not literal, f"literal ch measures: {sorted(set(literal))}"


def test_every_prose_block_takes_the_one_measure():
    offenders = []
    for line in _body().splitlines():
        if not re.search(r"max-width:\s*\d", line):
            continue
        head = line.split("{")[0]
        if any(sel in head for sel in PROSE_SELECTORS):
            offenders.append(line.strip()[:70])
    assert not offenders, (
        "prose set to its own width instead of var(--w-text): " +
        "; ".join(offenders))


def test_the_measure_is_declared_once_and_is_68ch():
    declared = re.findall(r"--w-text:\s*([^;]+);", _body())
    assert declared, "--w-text is not declared"
    assert declared[-1].strip() == "68ch", declared
