"""A name borrowed onto a family page should say what brought it.

Owner, 2026-08-07: "/family/mortmr: Mortimer also holds Marche, Morte".
The complaint was two complaints. One was that the names were wrong, and
that half is measured and fixed: the page combined by phonetic KEY, so a
sound cross-reference to "Mortuo" imported all 59 people filed under
`mort` -- Morte (15), Mort (8), Moret (5) -- names the printed index
never mentioned. The other half was never answered at all. The page
still gave a reader no way to tell WHICH of the names in its opening
sentence the family owns and which it borrowed, or on what warrant.

Combining is a scholarly claim. 6,380 strong bridges make it across this
corpus and 1,247 of them rest on a single uncorroborated test (the two
names share four leading letters). A claim of that strength made
silently is the thing this file exists to stop.

Owner's instruction on how much to show, 26 September: inline, but
BRIEF. A few words, not a sentence. The sentence lives in the tooltip.
Twenty-four characters is the bar, which fits every `short` string
`etl.familymerge.verdict` can return ("same first letters" is 18, the
longest fixed one; "index x14" is 9).

Every assertion below reports how much it saw, because a selector that
has stopped matching must say so rather than pass quietly.
"""
from __future__ import annotations

import re
import sqlite3

#: the owner's bar, in characters, for what "brief" means inline
BRIEF = 24

HOOK = re.compile(r'class="borrowed-why"[^>]*>\(?([^<)]+)\)?<')
#: the surface spellings the opening sentence prints, in order
SENTENCE = re.compile(
    r"filed here by the sound of the surname:(.*?)(?:</p>|\bin <b>)",
    re.S)


def _member(surname: str, key: str) -> dict:
    return {"surname": surname, "surname_key": key}


def test_a_pulled_key_names_its_warrant():
    """The whole point, at the size a test can hold in one screen."""
    from web.routes.family import borrowed_reasons

    members = [_member("Mortimer", "mortmr"), _member("Mortuo", "mort"),
               _member("Moret", "mort")]
    short, why = borrowed_reasons(
        members, "mortmr",
        {"mort": ("index x14", "the printed index cross-references these"
                  " in 14 volumes")})
    assert short == {"Mortuo": "index x14", "Moret": "index x14"}, short
    assert why["Mortuo"].startswith("the printed index"), why


def test_the_familys_own_spellings_are_never_annotated():
    """A surface can sit under two sound keys at once. Annotating it
    would tell a reader the family's own name had been borrowed."""
    from web.routes.family import borrowed_reasons

    members = [_member("Burton", "brtn"), _member("Burton", "burtn"),
               _member("Burtone", "burtn")]
    short, _why = borrowed_reasons(
        members, "brtn", {"burtn": ("one spelling", "one name, spelt two"
                                    " ways")})
    assert "Burton" not in short, (
        "Burton belongs to the base key too, so the page would be saying"
        f" the family borrowed its own name: {short}")
    assert short == {"Burtone": "one spelling"}, short


def test_nothing_combined_annotates_nothing():
    from web.routes.family import borrowed_reasons

    members = [_member("Sackville", "sakvl")]
    assert borrowed_reasons(members, "sakvl", {}) == ({}, {})
    assert borrowed_reasons(members, "sakvl", None) == ({}, {})


def test_the_strongest_warrant_names_a_shared_surface_first():
    """`pulled_why` arrives in the order similar_families offered the
    candidates, so precedence is that order and is not accidental."""
    from web.routes.family import borrowed_reasons

    members = [_member("Base", "base"), _member("Shared", "strong"),
               _member("Shared", "weak")]
    short, _why = borrowed_reasons(
        members, "base", {"strong": ("index x9", "nine volumes"),
                          "weak": ("same first letters", "four letters")})
    assert short["Shared"] == "index x9", short


def test_every_merge_verdict_is_brief_enough_to_print_inline():
    """The bar is on the page, so it belongs on what the page prints.

    Driving `etl.familymerge.verdict` rather than reading its source:
    if a later hand lengthens a `short` string, the sentence goes
    cluttered and this fails before a reader sees it.
    """
    from etl import familymerge

    shapes = [
        {"label": "March", "index_name": "March", "via": "index",
         "n_seen": n} for n in range(1, 40)
    ] + [
        {"label": "Marche", "index_name": "Marche", "via": "index",
         "n_seen": 1},
        {"label": "Mortimer", "index_name": "Mortimer", "via": "index",
         "n_seen": 1},
        {"label": "Despense", "via": "spelling", "score": 0.95},
        {"label": "Ely", "via": "spelling", "score": 0.40},
    ]
    merges = 0
    for cand in shapes:
        v = familymerge.verdict("Mortimer", cand)
        if v.action != "merge":
            continue
        merges += 1
        assert len(v.short) <= BRIEF, (
            f"{v.source}: {v.short!r} is {len(v.short)} characters and the"
            f" inline bar is {BRIEF}")
    assert merges >= 3, (
        f"only {merges} of {len(shapes)} candidate shapes merged, so this"
        " check is no longer exercising the strings it claims to")


def _family_keys(db_path) -> list[str]:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        return [r["surname_key"] for r in conn.execute(
            "SELECT surname_key, COUNT(*) n FROM persons"
            " WHERE surname_key IS NOT NULL AND surname_key <> ''"
            " GROUP BY surname_key ORDER BY n DESC")]
    finally:
        conn.close()


def test_the_family_page_still_renders(client, db_path):
    keys = _family_keys(db_path)
    assert keys, "the fixture corpus has no families, so nothing below looks"
    r = client.get(f"/family/{keys[0]}")
    assert r.status_code == 200, f"/family/{keys[0]} answered {r.status_code}"


def test_a_borrowed_spelling_carries_a_short_reason(client, db_path):
    """Whatever this corpus combines, if it combines anything then at
    least one spelling must carry its warrant, and briefly."""
    keys = _family_keys(db_path)
    seen = 0
    for k in keys:
        html = client.get(f"/family/{k}").text
        if 'class="borrowed-why"' not in html:
            continue
        shown = HOOK.findall(html)
        assert shown, f"/family/{k}: the hook is there and empty"
        for s in shown:
            assert len(s.strip()) <= BRIEF, (
                f"/family/{k}: {s!r} is {len(s.strip())} characters, and the"
                f" owner asked for a few words (bar {BRIEF})")
        seen += 1
    if seen:
        return
    # Nothing in this fixture combines anything. That is a property of the
    # fixture, not a pass: assert instead that the machinery exists, so
    # this test cannot go green on a route that never builds the map.
    import inspect

    from web.routes import family as fam
    src = inspect.getsource(fam)
    assert "borrowed" in src and "borrowed_why" in src, (
        f"walked {len(keys)} families, none combined anything, AND the route"
        " builds no borrowed-name map, so this test could never fail on a"
        " real corpus")


def test_the_reason_is_not_shown_for_the_familys_own_name(client, db_path):
    """A page does not explain its own surname to itself.

    Stronger than counting hooks: the annotation must never land on a
    surface the page's OWN key uses. `spelling_exemplars` folds
    `Burton` and `Burton'` into one printed form, so a surface shared
    between the base key and a borrowed one would otherwise tell the
    reader that the family's own name had been borrowed.
    """
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        walked = annotated = 0
        for k in _family_keys(db_path):
            html = client.get(f"/family/{k}").text
            walked += 1
            hooks = HOOK.findall(html)
            if not hooks:
                continue
            annotated += 1
            own = {(r["surname"] or "").strip() for r in conn.execute(
                "SELECT surname FROM persons WHERE surname_key = ?", (k,))}
            body = SENTENCE.search(html)
            assert body, f"/family/{k}: annotated a sentence that is not there"
            for name in own:
                if not name:
                    continue
                bad = re.search(
                    re.escape(name)
                    + r'\s*<span class="borrowed-why"', body.group(1))
                assert not bad, (
                    f"/family/{k}: {name!r} belongs to this family's own key"
                    " and the page says it was borrowed")
        assert walked, "walked no families"
    finally:
        conn.close()
