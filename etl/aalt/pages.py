"""Registry of AALT reign pages (single source of truth for fetch + parse).

Each entry: (stem, reign_label, url). ``stem`` is the cache filename stem:
the crawler writes data/aalt/cache/<stem>.html; hand-saved extracts from the
initial survey live alongside as <stem>.md. The parser prefers .html when
both exist.
"""

from etl.net import user_agent

BASE = "http://aalt.law.uh.edu/"

# Note: John.html also covers Richard I. EdwardIII.html covers to 1348,
# EdwardIIIB.html from 1348. Mary.html covers Mary and Philip & Mary.
REIGN_PAGES = [
    ("John",        "John (and Richard I)",        BASE + "John.html"),
    ("HenryIII",    "Henry III",                   BASE + "HenryIII.html"),
    ("EdwardI",     "Edward I",                    BASE + "EdwardI.html"),
    ("EdwardII",    "Edward II",                   BASE + "EdwardII.html"),
    ("EdwardIII",   "Edward III",                  BASE + "EdwardIII.html"),
    ("EdwardIIIB",  "Edward III",                  BASE + "EdwardIIIB.html"),
    ("RichardII",   "Richard II",                  BASE + "RichardII.html"),
    ("HenryIV",     "Henry IV",                    BASE + "HenryIV.html"),
    ("HenryV",      "Henry V",                     BASE + "HenryV.html"),
    ("HenryVI",     "Henry VI",                    BASE + "HenryVI.html"),
    ("EdwardIV",    "Edward IV",                   BASE + "EdwardIV.html"),
    ("EdwardV",     "Edward V",                    BASE + "EdwardV.html"),
    ("RichardIII",  "Richard III",                 BASE + "RichardIII.html"),
    ("HenryVII",    "Henry VII",                   BASE + "HenryVII.html"),
    ("HenryVIIIa",  "Henry VIII",                  BASE + "Henry%20VIIIa.html"),
    ("HenryVIIIb",  "Henry VIII",                  BASE + "Henry%20VIIIb.html"),
    ("EdwardVI",    "Edward VI",                   BASE + "EdwardVI.html"),
    ("Mary",        "Mary; Philip and Mary",       BASE + "Mary.html"),
    ("Eliz",        "Elizabeth I",                 BASE + "Eliz.html"),
    ("James1",      "James I",                     BASE + "James1.html"),
    ("CharlesI",    "Charles I",                   BASE + "Charles%20I.html"),
    ("Commonwealth","Commonwealth",                BASE + "Commonwealth.html"),
    ("CharlesII",   "Charles II",                  BASE + "CharlesII.html"),
    ("JamesII",     "James II",                    BASE + "JamesII.html"),
    ("WM",          "William and Mary/William III",BASE + "WM.html"),
    ("Anne",        "Anne",                        BASE + "Anne.html"),
    ("GeorgeI",     "George I",                    BASE + "GeorgeI.html"),
    ("GeorgeII",    "George II",                   BASE + "GeorgeII.html"),
    ("GeorgeIII",   "George III",                  BASE + "GeorgeIII.html"),
    ("GeorgeIV",    "George IV",                   BASE + "GeorgeIV.html"),
    ("WilliamIV",   "William IV",                  BASE + "WilliamIV.html"),
    ("Victoria",    "Victoria",                    BASE + "Victoria.html"),
]

USER_AGENT = user_agent("pages")
