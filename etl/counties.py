"""THE historic counties, and the honest label for everywhere else.

One authoritative table, in the style of etl/config.py's MONARCHS: other code
imports it instead of restating a county list. Before this module there were
three partial lists (county_boundaries.KEEP, geofill._KNOWN_COUNTIES, the
polygon file) and they disagreed; the index-county pass silently refused to
write eleven real English counties because one of those lists had never
listed them.

What a county is here
---------------------
The 39 historic (ancient) counties of England, the 13 of Wales, the 34 of
Scotland (the usual figure of 33 unites Ross and Cromarty, which sat in
alternating detached parcels and are kept apart here) and the 32 of Ireland.
These are the pre-1974/1975/1898 shires, the
closest readily-available proxy for the medieval shire, NOT a medieval
reconstruction: the shire boundaries moved, Wales was shired in stages (six
counties in 1284, the rest only in 1536, everything between being marcher
lordship and not shire ground at all), and most Irish counties were formed
after our period and are applied backwards by the editors. A modern
administrative area ("Greater London", "Highland", "Powys") is not a historic
county and never belongs in the county field.

What a county is NOT
--------------------
A county for a place abroad is a category error. Saintes is in Saintonge, in
the duchy of Aquitaine; it has no shire and never had one. The honest field
for it is a country or a region, so this table carries those too, each marked
with its `kind`, and callers ask `kind_of()` rather than assuming.

The printed forms
-----------------
Each county carries the forms the printed General Indexes actually use for it
("co. Salop" for Shropshire, "co. Southampton" for Hampshire, "co. York" for
Yorkshire, "N'hamp" for Northamptonshire). Those are facts about the record
vocabulary, not a spelling-correction list: `resolve()` derives every
truncation and scan misreading from them, so 'Linc', 'Line', 'Lino' and
'Lince' all reach Lincolnshire without any of them being written down.

Whether it was a shire AT THE TIME
----------------------------------
The counties above are the pre-1974 shires, and this corpus runs from Henry
III to Henry VII. For England that gap costs nothing: all 39 were shire ground
throughout. For Wales and Ireland it costs a great deal, because most of those
shires did not exist yet and the editors apply them backwards. So each county
says which it is, in three words and no numbers: `throughout` (shire ground
for the whole corpus), `part` (it became shire ground during it, and the note
says when) or `after` (it was not shire ground in our period at all, so the
label is the editors' judgment projected back, never the rolls' own word).
Callers ask `shire_ground()`; nothing here silently presents an anachronism as
a contemporary fact.
"""

from __future__ import annotations

from dataclasses import dataclass

from etl.textnorm import ascii_fold, misreading_of


@dataclass(frozen=True)
class Region:
    """One value the `county` field is allowed to hold, and what it really is.

    `kind` is the whole point: a caller that treats 'Gascony' and 'Kent' alike
    is making the mistake this module exists to stop.
    """
    name: str                    # display form, the one the site shows
    kind: str                    # county | country | region | institution
    realm: str                   # England, Wales, Scotland, Ireland, France...
    printed: tuple[str, ...] = ()  # forms the printed indexes use
    note: str = ""
    shire: str = ""              # throughout | part | after (counties only)


KINDS = ("county", "country", "region", "institution")
# Was this a shire while the rolls were being written? Words, not dates: the
# note carries the date where one is safe to state.
SHIRE_GROUND = ("throughout", "part", "after")


def _counties(realm: str, table: dict[str, tuple[str, ...]],
              default: tuple[str, str] = ("throughout", ""),
              when: dict[str, tuple[str, str]] | None = None) -> dict[str, Region]:
    """`default` and `when` are both (throughout|part|after, why); `when`
    overrides the realm's default for the counties that differ."""
    out = {}
    for n, forms in table.items():
        s, note = (when or {}).get(n, default)
        out[n] = Region(n, "county", realm, forms, note, s)
    return out


# --- England: the 39 historic counties -------------------------------------
# Printed forms are the editors' own: many shires are named in the records by
# their shire town ("co. Southampton" IS Hampshire, "co. Chester" IS Cheshire),
# and the indexes abbreviate with a mark of contraction the scan drops
# ("N'hamp" -> "Nhamp").
#
# Every one of them was shire ground for the whole corpus, so England needs no
# per-county date. Three carry a note because their SHAPE or their government
# is not what the modern name suggests.
_ENGLISH_NOTES = {
    "Yorkshire": ("throughout", "one shire, but governed in three Ridings the"
                  " boundary file draws as a single county: this data cannot"
                  " say which Riding a place was in"),
    "Durham": ("throughout", "the bishop's palatinate, outside ordinary shire"
               " government, with detached parts in Northumberland"),
    "Cheshire": ("throughout", "a county palatine; its writs are not always the"
                 " chancery's"),
}
ENGLAND: dict[str, Region] = _counties("England", {
    "Bedfordshire": ("Bedford", "Beds"),
    "Berkshire": ("Berks",),
    "Buckinghamshire": ("Buckingham", "Bucks"),
    "Cambridgeshire": ("Cambridge", "Cambs"),
    "Cheshire": ("Chester",),
    "Cornwall": (),
    "Cumberland": (),
    "Derbyshire": ("Derby",),
    "Devon": ("Devonshire",),
    "Dorset": ("Dorsetshire",),
    "Durham": (),
    "Essex": (),
    "Gloucestershire": ("Gloucester", "Glos"),
    "Hampshire": ("Southampton", "Hants", "Southants"),
    "Herefordshire": ("Hereford",),
    "Hertfordshire": ("Hertford", "Herts"),
    "Huntingdonshire": ("Huntingdon", "Hunts"),
    "Kent": (),
    "Lancashire": ("Lancaster", "Lancs"),
    "Leicestershire": ("Leicester", "Leics"),
    "Lincolnshire": ("Lincoln", "Lincs"),
    "Middlesex": ("Middx",),
    "Norfolk": (),
    "Northamptonshire": ("Northampton", "Northants", "Nhamp"),
    "Northumberland": ("Northumb", "Nhumb"),
    "Nottinghamshire": ("Nottingham", "Notts"),
    "Oxfordshire": ("Oxford", "Oxon"),
    "Rutland": ("Rutlandshire",),
    "Shropshire": ("Salop",),
    "Somerset": ("Somersetshire",),
    "Staffordshire": ("Stafford", "Staffs"),
    "Suffolk": (),
    "Surrey": (),
    "Sussex": (),
    "Warwickshire": ("Warwick",),
    "Westmorland": ("Westmoreland",),
    "Wiltshire": ("Wilts",),
    "Worcestershire": ("Worcester", "Worcs"),
    "Yorkshire": ("York", "Yorks"),
}, when=_ENGLISH_NOTES)

# --- Wales: the 13 historic counties ---------------------------------------
# Only Anglesey, Caernarfonshire, Merionethshire, Flintshire, Cardiganshire
# and Carmarthenshire existed in our period (Rhuddlan, 1284); Glamorgan and
# Pembrokeshire were shire-like marcher lordships, and the other five are
# 1536 creations out of the March. A Welsh place in these rolls may honestly
# have no county at all, only a lordship, which is why "Wales" is a legal
# value below.
_RHUDDLAN = ("part", "shired by the Statute of Rhuddlan, 1284; a place named"
             " before that was in no shire")
_ACT_1536 = ("after", "created out of the March by the 1536 Act, after this"
             " corpus ends: the shire is the editors' label, not the rolls'")
_MARCHER = ("throughout", "a marcher lordship, held palatine and named like a"
            " shire long before the 1536 Act made it one in law")
_WELSH_NOTES = {
    "Anglesey": _RHUDDLAN, "Caernarfonshire": _RHUDDLAN,
    "Merionethshire": _RHUDDLAN, "Flintshire": _RHUDDLAN,
    "Cardiganshire": _RHUDDLAN, "Carmarthenshire": _RHUDDLAN,
    "Glamorgan": _MARCHER, "Pembrokeshire": _MARCHER,
    "Brecknockshire": _ACT_1536, "Denbighshire": _ACT_1536,
    "Monmouthshire": _ACT_1536, "Montgomeryshire": _ACT_1536,
    "Radnorshire": _ACT_1536,
}
WALES: dict[str, Region] = _counties("Wales", {
    # Mon (Welsh Mon/Mona) is deliberately NOT listed: "co. Mon" in an English
    # printed index is Monmouth, and the token is ambiguous anyway.
    "Anglesey": ("Anglesea",),
    "Brecknockshire": ("Brecon", "Brecknock"),
    "Caernarfonshire": ("Caernarvon", "Carnarvon", "Caernarvonshire"),
    "Cardiganshire": ("Cardigan",),
    "Carmarthenshire": ("Carmarthen", "Caermarthen"),
    "Denbighshire": ("Denbigh",),
    "Flintshire": ("Flint",),
    "Glamorgan": ("Glamorganshire",),
    "Merionethshire": ("Merioneth",),
    "Monmouthshire": ("Monmouth",),
    "Montgomeryshire": ("Montgomery",),
    "Pembrokeshire": ("Pembroke",),
    "Radnorshire": ("Radnor",),
}, when=_WELSH_NOTES)

# --- Scotland: the historic counties, Ross and Cromarty counted apart ------
# A separate kingdom in our period, at war with England for most of it. Its
# shires are real sheriffdoms, but an English chancery clerk naming Berwick or
# Roxburgh is not assigning a county, so a Scottish place may honestly carry
# only "Scotland".
_NORSE = ("part", "Norwegian earldom until the 1460s, so for most of this"
          " corpus it was not in Scotland at all")
SCOTLAND: dict[str, Region] = _counties("Scotland", {
    "Aberdeenshire": ("Aberdeen",),
    "Angus": ("Forfarshire", "Forfar"),
    "Argyllshire": ("Argyll",),
    "Ayrshire": ("Ayr",),
    "Banffshire": ("Banff",),
    "Berwickshire": ("Berwick",),
    "Buteshire": ("Bute",),
    "Caithness": (),
    "Clackmannanshire": ("Clackmannan",),
    "Cromartyshire": ("Cromarty",),
    "Dumfriesshire": ("Dumfries",),
    "Dunbartonshire": ("Dunbarton", "Dumbarton"),
    "East Lothian": ("Haddingtonshire", "Haddington"),
    "Fife": ("Fifeshire",),
    "Inverness-shire": ("Inverness",),
    "Kincardineshire": ("Kincardine",),
    "Kinross-shire": ("Kinross",),
    "Kirkcudbrightshire": ("Kirkcudbright",),
    "Lanarkshire": ("Lanark",),
    "Midlothian": ("Edinburghshire", "Edinburgh"),
    "Morayshire": ("Moray", "Elginshire", "Elgin"),
    "Nairnshire": ("Nairn",),
    "Orkney": (),
    "Peeblesshire": ("Peebles",),
    "Perthshire": ("Perth",),
    "Renfrewshire": ("Renfrew",),
    "Ross-shire": ("Ross",),
    "Roxburghshire": ("Roxburgh",),
    "Selkirkshire": ("Selkirk",),
    "Shetland": ("Zetland",),
    "Stirlingshire": ("Stirling",),
    "Sutherland": (),
    "West Lothian": ("Linlithgowshire", "Linlithgow"),
    "Wigtownshire": ("Wigtown",),
}, when={"Orkney": _NORSE, "Shetland": _NORSE})

# --- Ireland: the 32 traditional counties -----------------------------------
# Held as a lordship of the English crown, so Irish business is genuinely in
# these rolls; but only the eastern shires (Dublin, Louth, Meath, Kildare,
# Waterford, Cork, Limerick, Tipperary, Kerry, Carlow, Kilkenny, Wexford)
# existed in our period. The rest were shired in the sixteenth and
# seventeenth centuries and the printed indexes apply them backwards, which is
# the indexes' judgment and not the rolls'. Twelve is the default here and the
# other twenty say so, because for Ireland the anachronism is the rule.
_LORDSHIP = ("throughout", "a county or liberty of the lordship of Ireland"
             " from the thirteenth century")
_TUDOR = ("after", "shired in the sixteenth or seventeenth century, after this"
          " corpus ends: the shire is the editors' label, not the rolls'")
_IRISH_MEDIEVAL = ("Dublin", "Louth", "Meath", "Kildare", "Waterford", "Cork",
                   "Limerick", "Tipperary", "Kerry", "Carlow", "Kilkenny",
                   "Wexford")
IRELAND: dict[str, Region] = _counties("Ireland", {
    "Antrim": (), "Armagh": (), "Carlow": ("Catherlogh",), "Cavan": (),
    "Clare": (), "Cork": (), "Donegal": (), "Down": (), "Dublin": (),
    "Fermanagh": (), "Galway": (), "Kerry": (), "Kildare": (), "Kilkenny": (),
    "Laois": ("Queen's County", "Leix"), "Leitrim": (), "Limerick": (),
    "Londonderry": ("Derry",), "Longford": (), "Louth": (), "Mayo": (),
    "Meath": (), "Monaghan": (), "Offaly": ("King's County",),
    "Roscommon": (), "Sligo": (), "Tipperary": (), "Tyrone": (),
    "Waterford": (), "Westmeath": (), "Wexford": (), "Wicklow": (),
}, default=_TUDOR, when={n: _LORDSHIP for n in _IRISH_MEDIEVAL})


def _elsewhere(rows: list[tuple[str, str, str, str]]) -> dict[str, Region]:
    return {n: Region(n, k, realm, (), note) for n, k, realm, note in rows}


# --- Everywhere else: what the field honestly holds for a place abroad ------
# Kept to what this corpus actually contains or the indexes actually say.
# Several of these ARE counties in the continental sense (Flanders and
# Ponthieu were comtes) but none of them is an English shire, so none of them
# is a `county` here.
ELSEWHERE: dict[str, Region] = _elsewhere([
    ("England", "country", "England",
     "last resort for an English place whose shire is unknown"),
    ("Wales", "country", "Wales",
     "honest for a place in the March, which was not shire ground"),
    ("Scotland", "country", "Scotland", "a separate kingdom in our period"),
    ("Ireland", "country", "Ireland", "held as a lordship of the English crown"),
    ("France", "country", "France", ""),
    ("Gascony", "region", "France",
     "the English kings' duchy in the south west, ruled from Bordeaux;"
     " the rolls' own word for it"),
    ("Aquitaine", "region", "France", "the wider duchy Gascony was the core of"),
    ("Normandy", "region", "France", "lost to the crown in 1204"),
    ("Ponthieu", "region", "France",
     "a county the English crown held by marriage from 1279"),
    ("Artois", "region", "France", ""),
    ("Provence", "region", "France",
     "not French crown land in our period; the popes sat at Avignon in it"),
    ("Flanders", "region", "Low Countries", "a county, a fief of France"),
    ("Brabant", "region", "Low Countries", "a duchy of the Empire"),
    ("Hainault", "region", "Low Countries", ""),
    ("Holland", "region", "Low Countries", ""),
    ("Zeeland", "region", "Low Countries", ""),
    ("Low Countries", "region", "Low Countries",
     "use only where the source will not say which of them"),
    ("Rhineland", "region", "Empire", ""),
    ("Germany", "country", "Empire", ""),
    ("Savoy", "region", "Empire", ""),
    ("Italy", "country", "Italy", ""),
    ("Sicily", "region", "Italy", ""),
    ("Spain", "country", "Iberia", ""),
    ("Portugal", "country", "Iberia", ""),
    ("Norway", "country", "Scandinavia", ""),
    ("Denmark", "country", "Scandinavia", ""),
    ("Isle of Man", "region", "Isle of Man", ""),
    ("Papal court", "institution", "Italy",
     "NOT a territory: the curia is wherever the pope is (Rome, Anagni,"
     " Viterbo, Orvieto, Avignon). Kept because the corpus holds it; the"
     " audit proposes the real region place by place"),
])


REGIONS: dict[str, Region] = {**ENGLAND, **WALES, **SCOTLAND, **IRELAND,
                              **ELSEWHERE}

# Every county, any realm. The one set to test "is this a real county".
COUNTY_NAMES: tuple[str, ...] = tuple(
    n for n, r in REGIONS.items() if r.kind == "county")
ENGLISH_COUNTIES: tuple[str, ...] = tuple(ENGLAND)
# Counties whose ground the map can draw (etl.county_boundaries filters the
# Historic County Borders KML to these). Ireland is absent from that source.
BRITISH_COUNTIES: tuple[str, ...] = tuple(ENGLAND) + tuple(WALES) + tuple(SCOTLAND)

_BY_LOWER: dict[str, Region] = {n.lower(): r for n, r in REGIONS.items()}
# (form, county) pairs, home realms first: see _resolve_in().
_FORMS_HOME: list[tuple[str, str]] = []
_FORMS_ALL: list[tuple[str, str]] = []
for _name, _reg in REGIONS.items():
    if _reg.kind != "county":
        continue
    _pairs = [(_name.lower(), _name)] + [(f.lower(), _name) for f in _reg.printed]
    _FORMS_ALL += _pairs
    if _reg.realm in ("England", "Wales"):
        _FORMS_HOME += _pairs


def classify(label: str | None) -> Region | None:
    """The Region a stored county value names, or None if it names nothing we
    recognise. Case-insensitive on the display name only: an abbreviation is
    not a value the field may hold, it is something resolve() must expand."""
    return _BY_LOWER.get((label or "").strip().lower())


def kind_of(label: str | None) -> str:
    """'county', 'country', 'region', 'institution', or '' for unrecognised."""
    r = classify(label)
    return r.kind if r else ""


def realm_of(label: str | None) -> str:
    r = classify(label)
    return r.realm if r else ""


def is_county(label: str | None) -> bool:
    return kind_of(label) == "county"


def is_english_county(label: str | None) -> bool:
    r = classify(label)
    return bool(r) and r.kind == "county" and r.realm == "England"


def shire_ground(label: str | None) -> tuple[str, str]:
    """Was this a shire while the rolls were written? -> (word, why).

    ('throughout', ''), ('part', 'shired by the Statute of Rhuddlan, 1284...'),
    ('after', 'shired in the sixteenth or seventeenth century...') or ('', '')
    for anything that is not a county. A caller showing a county to a reader
    should show the second half of this too, because 'co. Fermanagh' on a
    fourteenth-century entry is the index's back-projection, not the record."""
    r = classify(label)
    if not r or r.kind != "county":
        return "", ""
    return r.shire, r.note


def shire_town_of(name: str | None) -> str | None:
    """The county a PLACE NAME is the printed form of, or None.

    The reason the index can be silent about a place without that meaning the
    place is abroad. The editors write "co. York" for the shire and plain
    "York" for the city; they never write "York, co. York". So a headword that
    is itself a county's printed form is expected to carry no county, and a
    caller reading silence as evidence has to subtract these first.

    Home realms only, and no misreadings: 'London' is not a shire town, and
    letting it reach Londonderry by prefix would answer the question by
    accident. A three-letter fragment is not a town either."""
    tok = ascii_fold((name or "").strip()).rstrip(". ").replace("'", "")
    if len(tok) < 4:
        return None
    county, basis = _resolve_in(tok, _FORMS_HOME)
    return county if basis in ("exact", "prefix") else None


def _shared_prefix(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def _resolve_in(tok: str, forms: list[tuple[str, str]]) -> tuple[str | None, str]:
    hits = {c for f, c in forms if f == tok}
    if len(hits) == 1:
        return hits.pop(), "exact"
    if len(tok) >= 2:
        hits = {c for f, c in forms if f.startswith(tok)}
        if len(hits) == 1:
            return hits.pop(), "prefix"
    if len(tok) >= 4:
        # A scan misreading of a TRUNCATION: 'Line' is 'Linc' with one letter
        # misread, so compare against each form cut to the token's length.
        cand = [(f, c) for f, c in forms if misreading_of(tok, f[:len(tok)], 1)]
        if cand:
            best = max(_shared_prefix(tok, f) for f, _ in cand)
            hits = {c for f, c in cand if _shared_prefix(tok, f) == best}
            if len(hits) == 1:
                return hits.pop(), "misread"
    return None, "unresolved"


def resolve(token: str | None) -> tuple[str | None, str]:
    """A printed-index county token -> (county name, basis), or (None, basis).

    Basis is part of the answer, because 'Kent' and 'Lino' are not equally
    good evidence: exact < prefix < misread, and a '-elsewhere' suffix means
    the token only resolved once Scotland and Ireland were allowed in.

    Ambiguity returns None on purpose. 'North' is Northamptonshire or
    Northumberland and the token cannot say which; guessing would put real
    places in the wrong shire, which is the failure this whole module is
    about. England and Wales are tried first because these are the calendars
    of the English chancery: Irish and Scottish counties together are under
    2% of the indexes' county tokens, so an equally-close reading of 'Leie'
    is Leicestershire, not Leitrim.
    """
    tok = ascii_fold((token or "").strip()).rstrip(". ").replace("'", "")
    if not tok:
        return None, "unresolved"
    name, basis = _resolve_in(tok, _FORMS_HOME)
    if name:
        return name, basis
    name, basis = _resolve_in(tok, _FORMS_ALL)
    return (name, basis + "-elsewhere") if name else (None, "unresolved")
