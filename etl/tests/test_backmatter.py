"""An index page is not an act of the king, and the difference is printed."""
import sqlite3

import pytest

from etl.backmatter import (NOT_AN_ACT, _turn, is_back_matter, survey,
                            texture)

# A real entry. It cites money, which is what the naive reading of "numbers
# with commas" mistook for an index.
ACT = ("Thomas de Doudeswelle acknowledges that he owes to John de la Heese, "
       "parson of the church of Hampton Meysy, 14l. 15s. 3d.; to be levied, "
       "in default of payment, of his lands and chattels in co. Gloucester. "
       "John son of Richard de Sutton, lord of Malepas, acknowledges that he "
       "owes to John de Cherlton, lord of Powys, 3,000l.; to be levied of his "
       "lands in co. Salop. Cancelled on payment, acknowledged by William de "
       "Hamelton. Order to pay 12,000 l. to the merchants of the Bardi, "
       "having viewed the king's letters obligatory for 62,000 l. ")

# The general index of the same volume.
INDEX = ("Penbrok, Penebrok, Pembrok, David de, 316, 354. Roger de, 353. "
         "Master Walter de, 135, 354. Pencorsen, Gwrin, 327. Penebrigg, "
         "Henry de, 190, 352, 360, 361, 404, 442. Penecestre, Stephen de, "
         "constable of Dover castle and warden of the Cinque Ports, 7, 10, "
         "12, 48, 50, 67, 85, 89, 92, 111, 116, 119, 121, 128, 139, 140. "
         "Penkridge, Penkriz, prebend of, 108. Penkriz. See Penkridge. "
         "Penllyn, Pentlin, 225. Penreth. See Penrith. Penrez, Robert, 317. "
         "Penrith, Penreth, 69. Pentecostes, Andrew, 197. Pentney, Penteney, "
         "prior and convent of, 30. Peny, Nicholas, 20, 21. Robert, 18, 67. "
         "Penyngton. See Penington. Percehay, John, 263. See Percy. ")


@pytest.fixture()
def conn():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
              " entry_text TEXT)")
    return c


def _write(conn, rows):
    conn.executemany("INSERT INTO entries (slug, entry_text) VALUES (?,?)",
                     rows)


def test_money_is_not_a_page_citation():
    """"1,000 marks" and "12,000 l." are how a recognisance is written, and
    counting the thousands separator made every one of them read as an
    index."""
    tx = texture(ACT * 4)
    assert tx["cites"] == 0
    assert not is_back_matter(tx)


def test_an_index_cites_in_every_line():
    tx = texture(INDEX * 12)
    assert tx["rate"] >= 2.0 and tx["see"] >= 5
    assert is_back_matter(tx)


def test_one_scholarly_reference_is_not_an_index():
    """The editors cite the Rotuli Parliamentorum on purpose, and in a short
    entry that single citation is a high rate. Length is why the rate can be
    believed."""
    short = ("Inspeximus and confirmation to John, duke of Norfolk, of letters "
             "patent dated 29 September, 21 Richard II. [Rotuli "
             "Parliamentorum, vol. ii., pp. 3-5.] By p.s. ")
    assert not is_back_matter(texture(short))


def test_an_entry_that_was_never_an_act_is_named_as_such(conn):
    _write(conn, [("index-page", INDEX * 12)])
    rows = survey(conn)
    assert len(rows) == 1
    assert rows[0]["verdict"] == "all-back-matter"
    # the apparatus starts in the first printed line, so there is no act here
    assert rows[0]["back_matter_from_word"] < NOT_AN_ACT


def test_an_act_that_runs_into_the_index_keeps_its_act(conn):
    """A page of the calendar ends and the index begins on the same scanned
    image. Deleting the row would delete a grant, so the turn is reported
    instead."""
    _write(conn, [("mixed", ACT * 3 + INDEX * 12)])
    rows = survey(conn)
    assert rows[0]["verdict"] == "runs-into-back-matter"
    assert rows[0]["back_matter_from_word"] > 0
    assert rows[0]["turns_at"]                       # a curator can see it
    assert rows[0]["opens_with"].startswith("Thomas de Doudeswelle")


def test_a_real_entry_is_left_alone(conn):
    _write(conn, [("act", ACT * 6)])
    assert survey(conn) == []


def test_the_turn_is_where_citing_becomes_continuous():
    """Not the first citation: an act may cite a statute once."""
    assert _turn(ACT * 3)[0] is None
    turn, _ = _turn(ACT * 3 + INDEX * 12)
    assert turn is not None and turn > 100


def test_nothing_is_deleted(conn):
    """The pass reports; a human disposes. The entries table is untouched."""
    _write(conn, [("index-page", INDEX * 12), ("act", ACT * 6)])
    survey(conn)
    assert conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0] == 2
    assert all(r["status"] == "proposed" for r in survey(conn))
