"""Membranes from frames, each saying how it is known (web/aalt/concord.py).

The sides are rebuilt from what was read on AALT on 2026-11-03: CP40/647's
fronts (cards 20, 40, 50, 60, 80; squares at frames 21-182) and KB27/477's
dorses (cards 10, 20, 40, 50, 60, Fines, Rex, 20, Atts.), where the Chaumpaigne
quitclaim, cited as m. 58d, is the first entry on IMG_0299."""
from web.aalt.concord import (Anchor, build_face_map, last_membrane, locate,
                              membrane_of)
from web.aalt.markers import CardLabel
from web.aalt.rollindex import Frame, Side


def side(key, first, last, cards_after=None, skip=(), ranges=()):
    frames = []
    for n in range(first, last + 1):
        if n in skip:
            continue
        frames.append(Frame(f"IMG_{n:04d}", f"IMG_{n:04d}.JPG", "", "", "photo"))
        for name in (cards_after or {}).get(n, []):
            frames.append(Frame(name, name + ".jpg", "", "", "card"))
    return Side(key, frames, list(ranges))


def num(fr):
    return int(fr[4:8])


C = CardLabel.of
CP647 = side("f", 1, 197, {40: ["IMG_0040a"], 80: ["IMG_0080a"], 100: ["IMG_0100_1"],
                           121: ["IMG_0121a"], 161: ["IMG_0161a"]}, skip=(2,))
CP647_CARDS = {"IMG_0040a": C("20", "blue"), "IMG_0080a": C("40", "blue"),
               "IMG_0100_1": C("50", "red"), "IMG_0121a": C("60", "blue"),
               "IMG_0161a": C("80", "blue")}
CP647_SQUARES = {f"IMG_{n:04d}": "blue" for n in (21, 41, 61, 81, 122, 142, 162, 182)}
CP647_SQUARES["IMG_0101"] = "red"

KB477 = side("d", 190, 369, {206: ["IMG_0206_1"], 226: ["IMG_0226_2"], 267: ["IMG_0267_3"],
                             284: ["IMG_0284_4"], 300: ["IMG_0300_5"], 308: ["IMG_0308_2"],
                             311: ["IMG_0311_3"], 351: ["IMG_0351_4"], 366: ["IMG_0366_7"]})
KB477_CARDS = {"IMG_0206_1": C("10", "blue"), "IMG_0226_2": C("20", "blue"),
               "IMG_0267_3": C("40", "blue"), "IMG_0284_4": C("50", "red"),
               "IMG_0300_5": C("60", "blue"), "IMG_0308_2": C("Fines", "red"),
               "IMG_0311_3": C("Rex", "red"), "IMG_0351_4": C("20", "blue"),
               "IMG_0366_7": C("Atts.", "red")}
KB477_SQUARES = {f"IMG_{n:04d}": "blue" for n in (207, 227, 247, 268, 301, 331, 352)}
KB477_SQUARES["IMG_0285"] = "red"
CHAUMPAIGNE = Anchor(None, 58, "IMG_0299", "proposed")


def test_cp40_647_fronts():
    fm = build_face_map(CP647, CP647_CARDS, CP647_SQUARES, [])
    assert locate(fm, None, 10).frames[0] == "IMG_0021"
    assert locate(fm, None, 10).how == "square"
    assert locate(fm, None, 20).frames[0] == "IMG_0041"
    assert locate(fm, None, 20).how == "card+square"
    assert locate(fm, None, 50).frames[0] == "IMG_0101"
    assert [locate(fm, None, m).frames[0] for m in (30, 40, 60, 70, 80, 90)] == [
        "IMG_0061", "IMG_0081", "IMG_0122", "IMG_0142", "IMG_0162", "IMG_0182"]
    m13 = locate(fm, None, 13)
    assert m13.frames == ("IMG_0027", "IMG_0028") and m13.how == "even-split"
    assert m13.certainty == "estimated"
    assert locate(fm, None, 20).certainty == "exact"
    assert not fm.flags


def test_kb27_477_dorses_estimate_is_near_but_says_so():
    fm = build_face_map(KB477, KB477_CARDS, KB477_SQUARES, [])
    loc = locate(fm, None, 58)
    assert loc.certainty == "estimated" and abs(num(loc.frames[0]) - 299) <= 2
    assert locate(fm, None, 50).frames[0] == "IMG_0285"
    assert locate(fm, None, 60).frames[0] == "IMG_0301"


def test_kb27_477_rex_runs_separately():
    fm = build_face_map(KB477, KB477_CARDS, KB477_SQUARES, [])
    assert locate(fm, "Rex", 20).frames[0] == "IMG_0352"
    assert locate(fm, "Rex", 10).frames[0] == "IMG_0331"
    assert locate(fm, None, 20).frames[0] == "IMG_0227"
    assert locate(fm, "Rex", 1).frames[0] == "IMG_0312"


def test_other_sections_are_bands_without_numbers():
    fm = build_face_map(KB477, KB477_CARDS, KB477_SQUARES, [])
    assert membrane_of(fm, "IMG_0309") == ("Fines", None, "band")
    assert membrane_of(fm, "IMG_0368") == ("Atts.", None, "band")
    assert locate(fm, "Fines", 1) is None


def test_the_chaumpaigne_reading_anchors_as_proposed():
    fm = build_face_map(KB477, KB477_CARDS, KB477_SQUARES, [CHAUMPAIGNE])
    loc = locate(fm, None, 58)
    assert loc.frames[0] == "IMG_0299" and loc.certainty == "proposed"
    assert membrane_of(fm, "IMG_0299") == (None, 58, "proposed")
    assert locate(fm, None, 59).frames == ("IMG_0300",)


def test_a_confirmation_outranks_a_card():
    fm = build_face_map(KB477, KB477_CARDS, KB477_SQUARES,
                        [Anchor(None, 50, "IMG_0286", "confirmed", "confirmed")])
    assert locate(fm, None, 50).frames[0] == "IMG_0286"
    assert any("disagrees with confirmed" in f for f in fm.flags)


def test_a_rejected_reading_does_nothing():
    gone = Anchor(None, 58, "IMG_0299", "proposed", "rejected")
    fm = build_face_map(KB477, KB477_CARDS, KB477_SQUARES, [gone])
    assert locate(fm, None, 58).certainty == "estimated"


def test_unread_card_is_flagged_not_fatal():
    cards = dict(KB477_CARDS)
    del cards["IMG_0226_2"]
    fm = build_face_map(KB477, cards, KB477_SQUARES, [])
    assert "unread card IMG_0226_2" in fm.flags
    assert locate(fm, None, 20).frames[0] == "IMG_0227"     # the square still counts


def test_a_missing_marker_is_assumed_and_marked():
    squares = {f"IMG_{n:04d}": "blue" for n in (21, 41, 81, 101)}
    fm = build_face_map(side("f", 1, 120), {}, squares, [])
    assert locate(fm, None, 40).frames[0] == "IMG_0081"
    assert locate(fm, None, 40).certainty == "estimated"
    assert any("marker gap" in f for f in fm.flags)


def test_no_markers_is_estimates_only():
    fm = build_face_map(side("d", 1, 40), {}, {}, [])
    certs = {m["certainty"] for r in fm.to_dict()["runs"] for m in r["membranes"]}
    assert certs == {"estimated"} and locate(fm, None, 1).frames[0] == "IMG_0001"


def test_folder_names_anchor():
    fm = build_face_map(side("d", 1, 120, ranges=[("IMG_0061", 31)]), {}, {}, [])
    assert locate(fm, None, 31).frames[0] == "IMG_0061"
    assert locate(fm, None, 31).certainty == "exact"


def test_mixed_folders_are_not_numbered():
    fm = build_face_map(side("x", 1, 30), {}, {}, [])
    assert locate(fm, None, 1) is None and fm.flags
    assert membrane_of(fm, "IMG_0005") == (None, None, "band")


def test_last_membrane_and_frames_belong_to_one_membrane():
    fm = build_face_map(CP647, CP647_CARDS, CP647_SQUARES, [])
    assert last_membrane(fm, None) >= 90
    seen = [f for m in fm.to_dict()["runs"][0]["membranes"] for f in m["frames"]]
    assert len(seen) == len(set(seen))
