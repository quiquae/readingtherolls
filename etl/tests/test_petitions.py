"""The readers of `scripts/petitions.py`, on catalogue descriptions that once misled them
(docs/OLD_GRANTS_2026-11-17.md, "The petitions")."""
from scripts import petitions as p


def test_a_citation_gives_its_series_years_and_page():
    assert [c[:4] for c in p.citations("CPR 1374-7 p.358 is dated 16 October 1376")] == [("CPR", 1374, 1377, 358)]
    assert [c[:4] for c in p.citations("See CPR 1399-1401, p. 329.")] == [("CPR", 1399, 1401, 329)]
    assert [c[:4] for c in p.citations("CFR 1307-19 pp.100")] == [("CFR", 1307, 1319, 100)]
    assert [c[:4] for c in p.citations("CChR 1341-1417, pp.277")] == [("CChR", 1341, 1417, 277)]


def test_a_two_figure_year_crosses_the_century_and_a_page_may_be_missing():
    assert p.citations("CPR 1399-01, p.5")[0][1:3] == (1399, 1401)
    assert p.citations("CCR 1327-30")[0][3] is None


def test_the_document_lost_and_not_what_was_lost_beside_it():
    assert p.lost_document("two letters of the privy seal were burnt in Yarmouth by accident")
    assert p.lost_document("he came by night and stole all their deeds, charters and muniments")
    assert p.lost_document("took and carried off their goods and chattels, and their muniments concerning the college")
    assert p.lost_document("These evidences, after the death of the petitioner's father, were taken away by many "
                           "unknown people")
    # the loss falls on something else
    assert not p.lost_document("ordering him to view these letters and enquire diligently who have carried away the "
                               "tithes")
    assert not p.lost_document("granted to him by the king's letters patent for the lands which he has lost in Scotland")
    assert not p.lost_document("requests writs to rebuild a grange destroyed by the wind")


def test_the_kinds_of_request():
    assert p.kinds("The prior and convent request confirmation of the deeds of the king's father.") == ["confirm"]
    assert p.kinds("asks that they be exempted from the Act of Resumption passed during the present parliament") == [
        "resumption"]
    assert "revoked" in p.kinds("They request that this letter be repealed as contrary to the Great Charter")
    assert p.searched("Let the rolls of Chancery be searched for his assignment")


def test_the_rarest_shared_name_decides_and_a_tie_decides_nothing():
    weight = {"lincoln": 2.9, "adam": 3.3, "badelesmere": 6.3, "giles": 5.0}
    entries = [(1, 1328, "a", {"adam", "lincoln"}), (1, 1328, "b", {"badelesmere", "giles"})]
    assert p.best(entries, {"adam", "lincoln", "badelesmere", "giles"}, weight) == ("b", 11.3, 6.3)
    tied = [(1, 1328, "a", {"adam"}), (1, 1328, "b", {"adam"})]
    assert p.best(tied, {"adam"}, weight)[0] is None


def test_the_reading_is_split_the_same_way_every_time():
    assert p.half("SC 8/10/489") == p.half("SC 8/10/489")
    assert {p.half(f"SC 8/{i}/{i}") for i in range(40)} == {"tune", "test"}
