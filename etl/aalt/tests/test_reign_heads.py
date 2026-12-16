"""A volume is not one reign, and its own running heads say which.

Reading a volume against a single reign maps every regnal number onto that
king's accession. It is a quiet failure: the dates come out well-formed and
wrong. Every Calendar of Charter Rolls volume came back spanning 1272 to 1371,
which is the shape of Edward I's accession plus a regnal number, not the shape
of the rolls.
"""
from etl.aalt.reigns import reign_switches, seed_reign

HEAD = "{n} {king} {rom}"


def _heads(king, rom, first, count):
    """A run of running heads, as a page stream prints them."""
    return " ".join("Grant to A. " + HEAD.format(n=first + i, king=king, rom=rom)
                    for i in range(count))


class TestTheSeed:
    def test_a_volume_opens_in_the_earliest_reign_its_heads_attest(self):
        """Not the commonest: a volume that opens in Henry III and runs deep
        into Edward I is mostly Edward I, and seeding it with Edward I would
        misdate every writ printed before the accession."""
        text = _heads("HENRY", "III", 50, 8) + _heads("EDWARD", "I", 1, 40)
        assert seed_reign(text) == "hen3"

    def test_a_single_stray_head_is_not_a_reign(self):
        text = _heads("EDWARD", "II", 1, 60) + _heads("EDWARD", "I", 30, 1)
        assert seed_reign(text) == "edw2"

    def test_a_volume_with_no_heads_names_no_reign(self):
        assert seed_reign("Grant to A. Grant to B.") is None


class TestTheSwitches:
    def test_the_reign_changes_where_the_new_king_starts(self):
        """At the first confirming head, not where the run became convincing:
        the writs in between belong to the new king."""
        opening = _heads("HENRY", "III", 54, 4)
        text = opening + _heads("EDWARD", "I", 1, 10)
        switches = reign_switches(text, "hen3")
        assert [code for _pos, code in switches] == ["hen3", "edw1"]
        assert switches[1][0] == len(opening) + len("Grant to A. ")

    def test_one_misread_head_does_not_move_a_volume(self):
        text = (_heads("EDWARD", "I", 1, 20) + _heads("EDWARD", "II", 9, 1)
                + _heads("EDWARD", "I", 21, 20))
        assert [c for _p, c in reign_switches(text, "edw1")] == ["edw1"]

    def test_a_head_naming_an_earlier_king_is_a_misread(self):
        """The rolls are chronological. Without this guard a stray Edward I
        head in an Edward III volume moves a page of writs seventy years."""
        text = _heads("EDWARD", "III", 20, 10) + _heads("EDWARD", "I", 5, 10)
        assert [c for _p, c in reign_switches(text, "edw3")] == ["edw3"]

    def test_a_volume_crosses_as_many_reigns_as_it_prints(self):
        """Charter Rolls vol 5 runs 1341 to 1417: Edward III, Richard II,
        Henry IV, Henry V, in one book."""
        text = (_heads("EDWARD", "III", 15, 8) + _heads("RICHARD", "II", 1, 8)
                + _heads("HENRY", "IV", 1, 8) + _heads("HENRY", "V", 1, 8))
        assert [c for _p, c in reign_switches(text, "edw3")] == \
            ["edw3", "ric2", "hen4", "hen5"]
