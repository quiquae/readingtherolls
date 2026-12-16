"""AALT (Anglo-American Legal Tradition) calendar-inventory pipeline.

Crawls / parses the per-reign index pages at http://aalt.law.uh.edu/ to build
an inventory of links to published calendar volumes (Patent Rolls, Close
Rolls, Fine Rolls, Inquisitions Post Mortem, ...) and to acquire the
OCR-friendly (archive.org / U. Iowa) full texts.

Modules
-------
pages        shared registry of reign pages
fetch_index  re-runnable crawler  (python -m etl.aalt.fetch_index)
parse_index  cache -> inventory   (python -m etl.aalt.parse_index)
acquire      inventory -> texts   (python -m etl.aalt.acquire --dry-run)

Stdlib only; no third-party dependencies.
"""
