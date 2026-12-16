"""Build web/static/geo/historic_counties.geojson from the Historic County
Borders Project KMZ.

Source: Historic County Borders Project, https://www.county-borders.co.uk/
File:   UKDefinitionA_WG84_Simplified.kmz  (Definition A = the traditional /
        ancient counties; WGS84; simplified resolution)
Licence: "provided free of charge for all personal, educational, non-commercial
        and commercial use. No specific permission is required." Attribution
        requested, and carried in the output FeatureCollection's `attribution`.

These are the historic (pre-1974) counties, the closest readily-available proxy
for the medieval shires, NOT a medieval reconstruction. Which counties exist is
etl.counties' business, not this file's; we keep the British ones it names (see
etl.geofill.normalize_county for how a modern label like "North Yorkshire"
reaches a historic county).

Two things it cannot draw, both worth knowing before trusting a dot test:

* The file shipped in web/static/geo was built before etl.counties existed,
  from a shorter KEEP list, and holds 56 of the 86 British counties: all 39 of
  England, 8 of the 13 Welsh and 9 of the 34 Scottish. Every "is the dot inside
  its county" test is simply SILENT for the other 30. KEEP now asks for all 86
  and main() prints any the KML does not carry, so rerunning this with the KMZ
  would settle which are the source's gaps and which were ours.
* Definition A draws each county as it stood after the detached parts were
  abolished, so the medieval exclaves are gone: Worcestershire is one polygon,
  and Blockley, a detached part of Worcestershire until 1931, falls 3.4 km
  outside it inside Gloucestershire. Thirteen volumes of the printed index say
  co. Worcester for Blockley and they are right; the polygon is right too, for
  its own date. etl.countyaudit uses the 10 km distance to tell that case from
  a plain wrong match, and reports it rather than resolving it.

Usage:
    python -m etl.county_boundaries /path/to/UKDefinitionA_WG84_Simplified.kmz
"""
from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from .cli import wants_help
from pathlib import Path

from etl import counties

ATTRIBUTION = ("Historic county borders: Historic County Borders Project "
               "(county-borders.co.uk), Definition A (traditional counties), "
               "simplified; free for all use, attribution requested. These are "
               "the historic (pre-1974) counties, a proxy for the medieval "
               "shires, not a medieval reconstruction.")

# The counties whose ground we draw: England, Wales and Scotland, straight from
# etl.counties. It used to be a hand-kept list of "the ones our gazetteer
# currently uses", which is a list that silently goes stale every time a new
# volume brings a new shire. A name the KML does not carry is reported by
# main(), never guessed at.
KEEP = set(counties.BRITISH_COUNTIES)


def _local(tag: str) -> str:
    return tag.split("}")[-1]


def _iter_local(el, name):
    return [e for e in el.iter() if _local(e.tag) == name]


def _coords(text: str):
    pts = []
    for tok in (text or "").replace("\n", " ").split():
        c = tok.split(",")
        if len(c) >= 2:
            try:
                pts.append([round(float(c[0]), 4), round(float(c[1]), 4)])
            except ValueError:
                pass
    return pts


def _ring(poly, which):
    b = [e for e in poly if _local(e.tag) == which]
    if not b:
        return None
    lr = _iter_local(b[0], "LinearRing")
    if not lr:
        return None
    co = _iter_local(lr[0], "coordinates")
    return _coords(co[0].text) if co and co[0].text else None


def kml_to_features(kml_bytes: bytes):
    root = ET.fromstring(kml_bytes)
    feats = []
    for pm in _iter_local(root, "Placemark"):
        name = None
        for c in pm:
            if _local(c.tag) == "name":
                name = (c.text or "").strip()
        if not name or name not in KEEP:
            continue
        rings = []
        for p in _iter_local(pm, "Polygon"):
            outer = _ring(p, "outerBoundaryIs")
            if not outer or len(outer) < 4:
                continue
            poly = [outer]
            for inner in [e for e in p if _local(e.tag) == "innerBoundaryIs"]:
                lr = _iter_local(inner, "LinearRing")
                if lr:
                    co = _iter_local(lr[0], "coordinates")
                    if co and co[0].text:
                        h = _coords(co[0].text)
                        if len(h) >= 4:
                            poly.append(h)
            rings.append(poly)
        if not rings:
            continue
        geom = ({"type": "Polygon", "coordinates": rings[0]} if len(rings) == 1
                else {"type": "MultiPolygon", "coordinates": rings})
        feats.append({"type": "Feature", "properties": {"name": name},
                      "geometry": geom})
    return feats


def main(argv=None) -> int:
    # RESOLVE argv BEFORE ASKING IT ANYTHING. It takes a SHAPEFILE ZIP, not
    # a corpus, and `--help` used to reach zipfile.ZipFile and die with
    #   FileNotFoundError: No such file or directory: '--help'
    # -- the taxonomy accident's class with a different victim: a help flag
    # read as a path. The first version of this guard asked `wants_help`
    # before the line below, while argv was still None, so it saw nothing
    # and the flag went through anyway.
    argv = argv or sys.argv[1:]
    if wants_help(argv):
        print(__doc__.strip() if __doc__ else "usage: <shapefile.zip>")
        return 0
    if not argv:
        print(__doc__)
        return 2
    kmz = Path(argv[0])
    out = (Path(__file__).resolve().parent.parent / "web" / "static" / "geo"
           / "historic_counties.geojson")
    with zipfile.ZipFile(kmz) as z:
        kml = next(n for n in z.namelist() if n.lower().endswith(".kml"))
        feats = kml_to_features(z.read(kml))
    gj = {"type": "FeatureCollection", "attribution": ATTRIBUTION,
          "features": sorted(feats, key=lambda f: f["properties"]["name"])}
    out.write_text(json.dumps(gj, separators=(",", ":")))
    got = {f["properties"]["name"] for f in feats}
    print(f"wrote {len(feats)} county polygons -> {out} "
          f"({out.stat().st_size // 1024} KB)")
    missing = sorted(KEEP - got)
    if missing:
        print("  (not found in KML:", missing, ")")
    return 0


if __name__ == "__main__":
    sys.exit(main())
