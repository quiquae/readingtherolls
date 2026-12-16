"""A recognisance binds its own debtor, creditor and sum -- not its neighbour's.

The failure this guards: an act registering several debts let the creditor of
one pair with the amount of the next. The walls are the debt verbs, because a
full stop is no boundary when the amount is "122l. 18s. 4d.".
"""
import sqlite3

from etl.debt import debt_facts, _amount, _walls


def _db(entry_text, people, sums):
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
      CREATE TABLE entries (id INTEGER PRIMARY KEY, year INT, entry_text TEXT);
      CREATE TABLE entry_items (id INTEGER PRIMARY KEY, entry_id INT,
        char_start INT, char_end INT);
      CREATE TABLE entry_mention (id INTEGER PRIMARY KEY, entry_id INT,
        char_start INT, char_end INT, kind TEXT, resolved_id INT, surface TEXT);
      CREATE TABLE act_quarantine (item_id INTEGER PRIMARY KEY);
    """)
    c.execute("INSERT INTO entries VALUES (1, 1300, ?)", (entry_text,))
    c.execute("INSERT INTO entry_items VALUES (1, 1, 0, ?)", (len(entry_text),))
    for pid, surf in people:
        i = entry_text.index(surf)
        c.execute("INSERT INTO entry_mention (entry_id,char_start,char_end,kind,"
                  "resolved_id,surface) VALUES (1,?,?,'person',?,?)",
                  (i, i + len(surf), pid, surf))
    for surf in sums:
        i = entry_text.index(surf)
        c.execute("INSERT INTO entry_mention (entry_id,char_start,char_end,kind,"
                  "resolved_id,surface) VALUES (1,?,?,'sum',NULL,?)",
                  (i, i + len(surf), surf))
    return c


def test_two_debts_in_one_act_do_not_cross():
    txt = ("Aymer acknowledges that he owes to Adam 40 marks; to be levied. "
           "William acknowledges that he owes to Robert 20s.; to be levied.")
    c = _db(txt, [(1, "Aymer"), (2, "Adam"), (3, "William"), (4, "Robert")],
            ["40 marks", "20s."])
    facts = debt_facts(c)
    pairs = {(f[3], f[8], f[6]) for f in facts}   # debtor, creditor, amount
    assert (1, 2, "40 marks") in pairs             # Aymer -> Adam, 40 marks
    assert (3, 4, "20s.") in pairs                 # William -> Robert, 20s.
    # crucially NOT Aymer -> Robert, or Adam's debt with William's sum
    assert (1, 4, "20s.") not in pairs


def test_a_compound_sum_is_kept_whole():
    txt = "A owes to B 122l. 18s. 4d.; to be levied."
    sums = [(txt.index(p), txt.index(p) + len(p), None, p)
            for p in ("122l.", "18s.", "4d.")]
    assert _amount(txt, sums, txt.index("122l."), len(txt)) == "122l. 18s. 4d."


def test_a_self_loan_is_dropped():
    txt = "John acknowledges that he owes to John 40 marks."
    c = _db(txt, [(7, "John")], ["40 marks"])   # both mentions resolve to id 7
    assert debt_facts(c) == []
