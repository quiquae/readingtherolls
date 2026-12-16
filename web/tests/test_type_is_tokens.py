"""Every font size is a token, the tokens are distinct, and no template sets
one inline.

"we keep still having messed up differences in font size, type, etc --
consistent problem." It was: 32 distinct sizes once, then a scale, then 70+
inline declarations quietly reintroducing drift beside it. A scale that can be
bypassed is a suggestion.

THIS TEST USED TO PASS OVER ITS OWN FAULT. It carried the scale as a literal
list of token names -- 14|16|18|21|26|34|52 -- and checked that a declaration
named one of them. It therefore could not see that `--fs-16` and `--fs-18`
were BOTH `1.125rem` and that the file ended with `--fs-21: var(--fs-18)`:
seven names, five values, and a lint reporting a clean scale. It counted
declarations, not distinct sizes.

So it now reads the scale OUT of the stylesheet and checks the thing that
actually matters: that a step is its own size. The allowed names are whatever
`:root` defines, so retiring a token needs no edit here, and adding an alias
fails immediately.
"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CSS = (REPO / "web" / "static" / "css" / "site.css").read_text()
# Comments out first, and not as a nicety: this file's own :root block carries
# a comment quoting `--fs-21: var(--fs-18)` as the bug it records, and a
# regex reading declarations out of the raw text reads the quotation as a
# declaration and fails on the note explaining the fix.
NAKED = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)


def _scale() -> dict:
    """{token: value} for every --fs-* defined in the :root block."""
    root = re.search(r":root\s*\{(.*?)\n\}", NAKED, re.S)
    assert root, "no :root token block in site.css"
    return {m.group(1): m.group(2).strip()
            for m in re.finditer(r"(--fs-[\w-]+)\s*:\s*([^;]+);", root.group(1))}


def test_every_step_of_the_scale_is_its_own_size():
    scale = _scale()
    assert scale, "no type scale defined"
    by_value: dict = {}
    for name, value in scale.items():
        by_value.setdefault(value, []).append(name)
    dupes = {v: n for v, n in by_value.items() if len(n) > 1}
    assert not dupes, f"two names for one size: {dupes}"
    aliases = {n: v for n, v in scale.items() if v.startswith("var(")}
    assert not aliases, f"a step that is another step: {aliases}"


def test_the_scale_is_five_steps():
    """Five, and the reason is in docs/DESIGN.md: metadata, interface,
    reading, section heading, page title. A sixth step is a decision, not a
    tweak, so it comes past this line rather than under it."""
    assert len(_scale()) == 5, sorted(_scale())


def test_the_stylesheet_speaks_only_the_scale():
    names = "|".join(re.escape(n) for n in _scale())
    allowed = re.compile(rf"font-size:\s*(?:var\((?:{names})\)|100%|inherit|1em)$")
    bad = [m.group(0) for m in re.finditer(r"font-size:[^;}]+", NAKED)
           if not allowed.match(m.group(0).rstrip())]
    assert not bad, f"sizes outside the scale: {bad[:6]}"


def test_no_rule_sets_a_font_size_the_scale_does_not_define():
    """The other half of the aliasing bug: a `var(--fs-21)` left behind after
    --fs-21 was retired resolves to nothing and the browser keeps the
    inherited size, so the page looks almost right and no test fires."""
    defined = set(re.findall(r"(--fs-[\w-]+)\s*:", NAKED))
    used = set(re.findall(r"var\((--fs-[\w-]+)\)", NAKED))
    assert not (used - defined), f"used but never defined: {sorted(used - defined)}"


def test_no_template_sets_a_font_size_inline():
    offenders = []
    for p in (REPO / "web" / "templates").rglob("*.html"):
        for m in re.finditer(r'style="[^"]*font-size[^"]*"', p.read_text()):
            offenders.append(f"{p.name}: {m.group(0)}")
    assert not offenders, offenders[:8]
