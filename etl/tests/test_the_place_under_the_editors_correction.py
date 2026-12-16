"""`etl.collapsedday --places`: the place pass reading the page in printed
order with the editors' `[rectius ...]` as the correction it is
(`parse_djvu._parse_pages(..., corrections=True)`), its default since the
write of 2026-11-28; `--without-corrections` is a report of the survey as
it was.

Leaf 327 of CPR 1232-47 prints `July 5.` / `[rectius` / `June 5.]` /
`Pons.` beside `-03254`, which holds Saintes, the foot's place. Read in
printed order the parser took `June 5.]` for a date of its own and left
the act `[rectius` for its place, so the pass refused it as a reading the
corpus links nowhere (2026-11-23)."""
import sqlite3

from etl import collapsedday as cd
from etl.tests.test_the_collapsed_day import tsv
from etl.tests.test_the_place_carried_with_the_day import (  # noqa: F401
    cache_of, cells_of, corpus, days, the_day_repaired)


def bracketed() -> str:
    """The place carried with the day's page, with the editors' correction
    under the first act's date: 1340. / Dec. 22. [rectius Dec. 23.]
    Westminster. / 1341. / Jan. 3. Windsor. / Dec. 20. Thunderley., the
    margin read first."""
    return tsv([
        (1, 10, 100, "1340."), (1, 10, 140, "Dec. 22."),
        (1, 10, 172, "[rectius"), (1, 10, 204, "Dec. 23.]"),
        (1, 10, 236, "Westminster."),
        (1, 10, 440, "1341."), (1, 10, 480, "Jan. 3."), (1, 10, 512, "Windsor."),
        (1, 10, 740, "Dec. 20."), (1, 10, 772, "Thunderley."),
        (2, 500, 132, "Grant to William de Kelleseye of the custody"),
        (2, 500, 172, "of the hospital of Saint Leonard, York."),
        (2, 500, 472, "Pardon to Robert Aldeby of the king's suit for felony."),
        (2, 500, 732, "Presentation of John Graunger to the church of"),
        (2, 500, 772, "Crundale in the diocese of Canterbury."),
    ])


def proposed(db: str, cache: str, corrections: bool) -> tuple:
    conn = sqlite3.connect(db)
    got = cd.survey_places(conn, cache, workers=1, corrections=corrections)
    out = cd.place_proposals(conn, got)
    conn.close()
    return got, out


def test_with_the_corrections_the_act_takes_the_place_under_the_bracket(
        tmp_path, days):
    db = corpus(tmp_path, bracketed())
    cache = cache_of(tmp_path, bracketed())
    the_day_repaired(db, cache, days)
    got, (cells, left, same) = proposed(db, cache, True)
    assert got["corrections"] is True
    assert cells_of(cells) == {
        ("a", "raw_location_text"): ("Thunderley", "Westminster"),
        ("a", "location_id"): ("166", "14"),
        ("b", "raw_location_text"): ("Thunderley", "Windsor"),
        ("b", "location_id"): ("166", "30")}


def test_without_them_the_survey_is_what_it_was(tmp_path, days):
    """Without them the act reads `rectius`, a reading the corpus links
    nowhere, and is refused as it was."""
    db = corpus(tmp_path, bracketed())
    cache = cache_of(tmp_path, bracketed())
    the_day_repaired(db, cache, days)
    got, (cells, left, same) = proposed(db, cache, False)
    assert got["corrections"] is False
    assert {s for s, _ in cells_of(cells)} == {"b"}
    a = next(n for n in got["rows"] if n["slug"] == "a")
    assert a["position_place"] == "rectius"
    assert "a" in {s for slugs in left.values() for s in slugs}


def test_the_default_survey_reads_the_corrections(tmp_path, days):
    """What `etl.verify`'s place gate and `--places --apply` ask."""
    db = corpus(tmp_path, bracketed())
    cache = cache_of(tmp_path, bracketed())
    the_day_repaired(db, cache, days)
    conn = sqlite3.connect(db)
    got = cd.survey_places(conn, cache, workers=1)
    cells, left, same = cd.place_proposals(conn, got)
    conn.close()
    assert got["corrections"] is True
    assert ("a", "location_id") in cells_of(cells)


def test_without_corrections_is_a_report_beside_places(tmp_path, days,
                                                       capsys):
    """Refused by its own test: with the day ledger in place, nothing else
    would refuse a write (the review found the exit code alone held with
    the refusal's `--apply` and `--write-ledger` deleted)."""
    db = corpus(tmp_path, bracketed())
    cache = cache_of(tmp_path, bracketed())
    the_day_repaired(db, cache, days)
    capsys.readouterr()
    for argv in (["--without-corrections"],
                 ["--places", "--without-corrections", "--apply"],
                 ["--places", "--without-corrections", "--write-ledger"],
                 ["--places", "--without-corrections", "--revert"]):
        assert cd.main([db, "--cache", cache, "--workers", "1", *argv]) == 2
        assert "--without-corrections is a report" in capsys.readouterr().err


def test_the_report_without_corrections_is_the_survey_as_it_was(
        tmp_path, days, capsys):
    db = corpus(tmp_path, bracketed())
    cache = cache_of(tmp_path, bracketed())
    the_day_repaired(db, cache, days)
    capsys.readouterr()
    assert cd.main([db, "--places", "--cache", cache, "--workers", "1"]) == 0
    assert "this pass gives 2 acts" in capsys.readouterr().out
    assert cd.main([db, "--places", "--without-corrections", "--cache", cache,
                    "--workers", "1"]) == 0
    assert "this pass gives 1 act " in capsys.readouterr().out


def test_a_four_part_job_reads_as_it_always_did(tmp_path, days):
    """A caller handing `place_volume` the old four-part job reads no
    correction."""
    db = corpus(tmp_path, bracketed())
    cache = cache_of(tmp_path, bracketed())
    the_day_repaired(db, cache, days)
    conn = sqlite3.connect(db)
    got = cd.survey_places(conn, cache, workers=1)
    conn.close()
    rows = [{k: v for k, v in n.items()
             if k not in ("noted", "addressed", "as_read", "as_read_place",
                          "in_position", "position_date", "position_place")}
            for n in got["rows"]]
    four = cd.place_volume(("vol87", cache, [0], rows))
    five = cd.place_volume(("vol87", cache, [0], rows, True))
    place = {n["slug"]: n["position_place"] for n in four["rows"]}
    assert place["a"] == "rectius"
    assert {n["slug"]: n["position_place"] for n in five["rows"]}["a"] == (
        "Westminster")
