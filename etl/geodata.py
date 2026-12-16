"""Convert downloaded medieval-geography datasets into compact, attributed
GeoJSON for the map overlays — replacing the hand-drawn road/river sketches
with real, citable data.

Sources (each layer carries its own ``attribution`` in the output):

* Gough Map routes — "The Routes and Roads of the Gough Map: GIS Database"
  (the Gough Map of Great Britain, c.1355-1360), Archaeology Data Service.
* Heads of navigation — "Inland Navigation in England and Wales before 1348:
  GIS Database" (J. Blair et al.), Archaeology Data Service.
* Bridges of Medieval England to c.1250 — Archaeology Data Service.
* Monastic houses — gazetteer of English & Welsh religious houses
  (compiled dataset).

These are external reference layers, NOT derived from the rolls. The Gough
Map and the dissolution-era monastic data postdate the 1216-1377 corpus by
up to two centuries; they are shown for geographic context only, clearly
dated in the UI. Shapefiles are reprojected from OSGB36 (British National
Grid) to WGS84 with etl.locations.osgb_to_wgs84.

Usage:
    python -m etl.geodata --src ~/Downloads --out web/static/geo
Reads raw shapefiles/CSVs from --src; writes one .geojson per layer to --out.
The raw sources are NOT committed (size + licensing); the derived GeoJSON is.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys

from .locations import osgb_to_wgs84

# round coordinates to ~11 m; plenty for context overlays and keeps files small
PREC = 4


def _rt(lat, lon):
    return [round(lon, PREC), round(lat, PREC)]   # GeoJSON is [lon, lat]


def _feature(geom_type, coords, props):
    return {"type": "Feature", "properties": props,
            "geometry": {"type": geom_type, "coordinates": coords}}


def _write(out_dir, name, features, attribution, quiet):
    fc = {"type": "FeatureCollection", "attribution": attribution,
          "features": features}
    path = os.path.join(out_dir, name + ".geojson")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(fc, f, separators=(",", ":"))
    if not quiet:
        kb = os.path.getsize(path) // 1024
        print(f"geodata: {name}: {len(features)} features ({kb} KB)",
              file=sys.stderr)


def _decimate(points, keep_every=1):
    """Drop consecutive duplicate rounded points; optionally thin long lines."""
    out = []
    for i, p in enumerate(points):
        if keep_every > 1 and i % keep_every and 0 < i < len(points) - 1:
            continue
        if not out or out[-1] != p:
            out.append(p)
    return out


def gough_routes(src, out, quiet):
    import shapefile
    path = os.path.join(src, "gough_routes", "gough_routes.shp")
    if not os.path.exists(path):
        path = os.path.join(src, "gough_routes.shp")
    r = shapefile.Reader(path)
    feats = []
    for sr in r.shapeRecords():
        rec = sr.record.as_dict()
        pts = [_rt(*osgb_to_wgs84(x, y)) for x, y in sr.shape.points]
        pts = _decimate(pts)
        if len(pts) < 2:
            continue
        feats.append(_feature("LineString", pts, {
            "margary": rec.get("margary_no") or None,
            "period": rec.get("period") or None,
            "category": rec.get("category") or None,
            "name": rec.get("place_name") or None}))
    _write(out, "gough_routes", feats,
           "Oksanen, E. & Brookes, S. (2024) The Routes and Roads of the "
           "Gough Map: GIS Database. Archaeology Data Service. "
           "doi:10.5284/1124312 (Gough Map, c.1355-1360).", quiet)


def rivers(src, out, quiet):
    """Navigable river courses (line geometries), direct + indirect evidence.
    Replaces the head-of-navigation points as the primary river layer: the
    actual reaches that carried traffic, reprojected from OSGB36."""
    import shapefile
    feats = []
    for kind, fname in (("direct", "direct_evidence"),
                        ("indirect", "indirect_evidence")):
        path = os.path.join(src, fname, fname + ".shp")
        if not os.path.exists(path):
            path = os.path.join(src, fname + ".shp")
        if not os.path.exists(path):
            if not quiet:
                print(f"geodata: skip rivers/{kind} (no {fname}.shp)", file=sys.stderr)
            continue
        r = shapefile.Reader(path)
        for sr in r.shapeRecords():
            rec = sr.record.as_dict()
            pts = sr.shape.points
            if not pts:
                continue
            bounds = list(sr.shape.parts) + [len(pts)]
            lines = []
            for i in range(len(bounds) - 1):
                seg = [_rt(*osgb_to_wgs84(x, y))
                       for x, y in pts[bounds[i]:bounds[i + 1]]]
                seg = _decimate(seg)
                if len(seg) >= 2:
                    lines.append(seg)
            if not lines:
                continue
            props = {"name": rec.get("Name") or None,
                     "head": rec.get("Head_N") or None, "evidence": kind}
            if len(lines) == 1:
                feats.append(_feature("LineString", lines[0], props))
            else:
                feats.append(_feature("MultiLineString", lines, props))
    _write(out, "rivers", feats,
           "Oksanen, E. (2019) Inland Navigation in England and Wales before "
           "1348: GIS Database. Archaeology Data Service. doi:10.5284/1057497 "
           "(navigable river courses, direct & indirect evidence).", quiet)


def heads_of_navigation(src, out, quiet):
    import shapefile
    path = os.path.join(src, "heads_of_navigation", "heads_of_navigation.shp")
    if not os.path.exists(path):
        path = os.path.join(src, "heads_of_navigation.shp")
    r = shapefile.Reader(path)
    feats = []
    for sr in r.shapeRecords():
        rec = sr.record.as_dict()
        if not sr.shape.points:
            continue
        x, y = sr.shape.points[0]
        feats.append(_feature("Point", _rt(*osgb_to_wgs84(x, y)), {
            "waterway": rec.get("Waterway") or None,
            "head": rec.get("Head_Navi") or None,
            "class": rec.get("Class") or None,
            "last_date": str(rec.get("Last_Date") or "") or None}))
    _write(out, "heads_of_navigation", feats,
           "Oksanen, E. (2019) Inland Navigation in England and Wales before "
           "1348: GIS Database. Archaeology Data Service. "
           "doi:10.5284/1057497.", quiet)


def _csv_points(src, fname, out, name, attribution, propmap, quiet,
                lat_col="Latitude", lon_col="Longitude"):
    path = os.path.join(src, fname)
    if not os.path.exists(path):
        if not quiet:
            print(f"geodata: skip {name} (no {fname})", file=sys.stderr)
        return
    feats = []
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                lat = float(row[lat_col])
                lon = float(row[lon_col])
            except (KeyError, ValueError, TypeError):
                continue
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                continue
            props = {k: (row.get(v) or "").strip() or None
                     for k, v in propmap.items()}
            feats.append(_feature("Point", _rt(lat, lon), props))
    _write(out, name, feats, attribution, quiet)


def bridges(src, out, quiet):
    _csv_points(
        src, "Bridges1250_converted.csv", out, "bridges_1250",
        "Brookes, S., Rye, E. & Oksanen, E. (2019) Bridges of Medieval "
        "England to c.1250. Archaeology Data Service. doi:10.5284/1053676. "
        "(c) UCL Institute of Archaeology, CC BY 4.0.",
        {"name": "Location", "county": "County", "river": "River",
         "attested": "Attested"}, quiet)


def monastic(src, out, quiet):
    _csv_points(
        src, "clean_monastic_all_2.csv", out, "monastic_houses",
        "After the MonasteryQuest mapping project "
        "(stainedglassattitudes.com, 2020); dissolution-era, for context.",
        {"name": "Place", "county": "County", "type": "Type",
         "order": "Order", "founded": "Founded", "dissolved": "Dissolved"},
        quiet)


LAYERS = {"gough_routes": gough_routes, "heads": heads_of_navigation,
          "rivers": rivers, "bridges": bridges, "monastic": monastic}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--src", default=os.path.expanduser("~/Downloads"),
                    help="directory holding the raw shapefiles/CSVs")
    ap.add_argument("--out", default="web/static/geo",
                    help="output directory for the GeoJSON")
    ap.add_argument("--only", nargs="*", choices=list(LAYERS),
                    help="convert only these layers")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    for key, fn in LAYERS.items():
        if args.only and key not in args.only:
            continue
        try:
            fn(args.src, args.out, args.quiet)
        except Exception as e:                     # noqa: BLE001
            print(f"geodata: {key} failed: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
