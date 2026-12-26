# Reading the Rolls

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25670121.svg)](https://doi.org/10.5281/zenodo.25670121)

A free, public research website, **readingtherolls.com**, that makes the
printed calendars of medieval England's royal records (the Patent, Close and
Fine Rolls, Charter and Liberate Rolls, Papal Registers and Inquisitions,
1199–1509)
searchable, filterable, and visualizable. The earliest volumes are not
calendars but the full Latin editions, read by `etl/aalt/parse_latin.py`. The
public site is built from public-domain Internet Archive scans read by machine,
with every entry linking back to the scanned page it was read from for
citation. See `PRD_Patent_Rolls_Visualized.md` for the original product spec.

## Quick start

```bash
./run.sh
# → http://127.0.0.1:8000
```

That's it. The site serves whatever corpus it is pointed at: `ROLLS_DB` if set,
otherwise `data/rolls_current.db` (the canonical build — a symlink, described
by `data/BUILD_MANIFEST.json`), otherwise a small development fixture with a
banner saying so. `./run_demo.sh` serves the OCR corpus (`data/rolls_ocr_demo.db`).
The corpus describes itself: the entry count and date span in the footer are
counted from the data on the fly, and the build date comes from the `meta`
table that `etl.db.stamp_corpus` writes (`docs/REBUILD_ORDER.md`). Try:

- Search **Sackville**: modern spelling reaches medieval variants
  (Sakeville, Saukevill…) through the person index, clearly labeled.
- Search **pilgrimage**, then open Visualizations for frequency by year and
  liturgical month.
- Open any entry: full text, date with an explicit confidence badge
  (exact / inferred / uncertain), map pin, volume + membrane, a
  "View on the reference edition" button, and a copyable citation + BibTeX.

## Repository layout

| Path | What it is |
|---|---|
| `etl/` | Re-runnable pipeline: builds the clean SQLite corpus from the machine-read volumes. |
| `etl/aalt/` | The public-domain path: find a scan (`discover`), fetch it (`acquire`), read it (`parse_djvu`, `parse_calendar`, `parse_latin`), load it (`ingest`), and read the volume's printed General Index (`index_parser`, `index_ingest`). See `docs/REBUILD_ORDER.md` for the order. |
| `etl/enrich.py` | Segments entries into classified acts + builds the spelling vocab (`entry_items`, `word_vocab`). Auto-run by `etl.build`; standalone: `python3 -m etl.enrich data/rolls.db` |
| `etl/people.py` | Prosopography: family keys, per-person date ranges, relationship + inferred-women extraction, ODNB/Wikidata links. Auto-run by `etl.build`; standalone: `python3 -m etl.people data/rolls.db`. Curate via `data/person_overrides.json`. |
| `etl/verify.py` | Correctness gate (PRD §10): canonical URLs, reign-bound dates, column integrity, Sackville benchmark recall, FTS sanity. Run after every rebuild. |
| `web/` | FastAPI + Jinja2 server-rendered site and JSON API (see `web/README.md` for routes & env vars) |
| `db/schema_sqlite.sql` | The ETL ⇄ web contract |
| `db/002_postgres_additions.sql`, `etl/export_postgres.py` | Promote the corpus to Postgres/Supabase later |
| `data/` | Built artifacts: the corpus DBs, `DATA_QUALITY.md`, `spot_check_sample.md`, and the decision files under `data/aalt/` (DB files are gitignored: rebuild or copy) |
| `docs/` | `ARCHITECTURE.md` (where every shared concept lives, and the working rules), `REBUILD_ORDER.md` (what to re-run after an ingest, and why), `DEPLOYMENT.md` (local → VM → Supabase → AWS), `SECURITY.md`, `HANDOFF.md` (the June 2026 handoff) |

## Trust and correctness

- Every entry links to its own source: the **canonical** REF URL for reference
  text, the archive.org item for a machine-read one. Proxy hosts
  are scrubbed, and `etl.verify` checks the host per source.
- Dates are Julian-calendar ISO strings as the documents give them; nothing is
  silently guessed. An unreadable or impossible reading yields no date at all,
  badged uncertain and excluded from confident claims. Moveable feasts use the
  **Julian** computus.
- Person profiles are conservative auto-extractions, labeled
  "auto-extracted, unverified" until editorially confirmed.
- Machine judgments about identity (which places are one place, which record
  holds two men, what county a place is in, which subject terms are one) are
  written to reviewable CSVs under `data/aalt/` with `status` and `decided_by`,
  and act only once a human confirms them. See `docs/ARCHITECTURE.md` §0.1.
- Verification: `python3 -m etl.verify <db>` and the test suite must both pass
  before deploy.

## Tests

```bash
python3 -m pytest web/tests etl/tests etl/aalt/tests
```

## Deployment

See `docs/DEPLOYMENT.md`. Short version: a $5/mo VM + Caddy (auto-TLS) +
domain serves this comfortably inside the project's $250 ceiling; Supabase and
all-AWS paths are scripted/documented for later.

## Licence

The code in this repository is released under the GNU Affero General Public
License v3.0 (see `LICENSE`). If you run a modified version as a public
service, you must publish your source code under the same licence.

The corpus database, the OCR output and the source data are not part of this
repository and are not covered by this licence.

Reading the Rolls was built by Creagh Factor. If you use it, please cite it
with its DOI, [10.5281/zenodo.25670121](https://doi.org/10.5281/zenodo.25670121)
(see `CITATION.cff`).
