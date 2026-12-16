"""The AALT reader: a password-only way through the plea rolls photographed by
the Anglo-American Legal Tradition (aalt.law.uh.edu).

WHY THIS EXISTS. On 2026-11-03 the owner could not find an entry in a KB 27
roll: reaching the membrane, and then the entry on it, was "really, really
difficult". Done by hand for Cecily Chaumpaigne's quitclaim, cited as KB 27/477,
m. 58d, it took 8 page loads, a scan of 189 thumbnails for coloured number
cards, and reading 3 frames of 3000x4000 px; the entry, the first on dorse
IMG_0299, could be recognised only by knowing the names in it. AALT keeps every
front in one folder and every dorse in another, hundreds of frames apart, and
marks every tenth membrane with a blue square and every fiftieth with a red one.

`cite` reads a citation, `catalogue` finds the roll, `rollindex` walks its
folders, `markers` reads the cards and squares, `concord` turns them into
membranes and says how each is known, `store` keeps what was read and what the
owner confirmed. Design: docs/superpowers/specs/2026-11-03-aalt-reader-design.md.
"""
