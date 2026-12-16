"""The card the home page shows for one entry, built in ONE place.

The home page renders this card server-side; `/api/random` returns the same
card as JSON so "Show another" can replace it without a page load. Those are
two callers and they must not drift, which on this project is not a
hypothetical: the recurring fault all week has been one concept with several
implementations (`canonical_sql` across three lists, the holder roster in
three queries, the warm list in two tools).

So the shaping lives here and both callers import it. `random_readable_entry`
-- which decides WHICH entry -- is already shared through the route context
for the same reason.
"""
from __future__ import annotations

from .constants import TYPE_LABELS


def card(rr) -> dict | None:
    """A picked entry row shaped for the featured slot, or None.

    `rr` is whatever `random_readable_entry` returns: slug, entry_date,
    place, primary_type, preview.
    """
    if not rr:
        return None
    note = (rr["preview"] or "").strip()
    if rr["preview"] and len(rr["preview"]) >= 280:
        note = note + "…"
    yr = (rr["entry_date"] or "")[:4]
    # Name the genre ("A presentation from 1340") from the classified act
    # type; a plain fallback where nothing is classified, because "An entry
    # from 1340" is true and "An other from 1340" is not English.
    ptype = rr["primary_type"] or ""
    label = TYPE_LABELS.get(ptype, "")
    if ptype in ("", "other") or not label:
        title = f"An entry from {yr}" if yr else "An entry from the rolls"
    elif ptype == "letters":
        title = (f"Letters of attorney from {yr}" if yr
                 else "Letters of attorney")
    else:
        g = label.lower()
        art = "An" if g[:1] in "aeiou" else "A"
        title = f"{art} {g} from {yr}" if yr else f"{art} {g}"
    return {"random": True, "slug": rr["slug"], "note": note, "title": title,
            "entry_date": rr["entry_date"], "place": rr["place"],
            "date": None, "byline": None}
