# Reading the Rolls — web app

Server-rendered FastAPI + Jinja2 site over a SQLite corpus
(`db/schema_sqlite.sql` is the contract with the ETL pipeline). No ORM, no
Node at runtime, no login system.

## Quick start

```bash
./run.sh          # from the repo root
# → http://127.0.0.1:8000
```

`run.sh` creates `.venv`, installs pinned deps from `requirements.txt`, builds
`data/fixture.db` if no corpus DB exists, vendors Chart.js + MapLibre GL into
`web/static/vendor/` (via npm, curl fallback), and serves on 127.0.0.1:8000.

## Environment variables (see `.env.example`)

| Var | Default | Purpose |
|---|---|---|
| `ROLLS_DB` | `data/rolls_current.db`, then `data/rolls.db`, else `data/fixture.db` | SQLite corpus path |
| `APP_SECRET` | random per process | signs the flag-form timestamp; salts IP hashes. Set it in production so tokens survive restarts. |
| `ADMIN_TOKEN` | unset | guards `/admin/flags`; when unset, admin only answers 127.0.0.1 |
| `SITE_BASE_URL` | `http://127.0.0.1:8000` | absolute URLs in sitemap + citations |

## Switching fixture → full corpus

The ETL pipeline writes `data/rolls.db` using the same schema. Once it exists
(or `ROLLS_DB` points at it), the app uses it automatically and the amber
"Development sample" banner disappears (the banner shows when the meta table
has `corpus=fixture` or the DB file is named `fixture.db`). To rebuild the
fixture: `python3 -m web.scripts.make_fixture_db`. With the source CSV, which is
not in this repository, it samples real entries; without it, it writes the
tests' five.

## Routes

HTML (server-rendered, indexable):

- `/` — simple-mode home: hero search, corpus stats from `meta`, example queries
- `/search` — simple (`?q=`) + advanced (`?advanced=1`) with combinable GET
  facets: `q, king (multi), roll, date_from, date_to, location, county, feast,
  person, volume, page`. FTS5 BM25 ranking; trigram close-match fallback is
  always labeled. `/search/export.csv` (advanced; ≤5,000 rows; rate-limited)
- `/entry/{slug}` — full text, date + confidence badge, REF button, citation
  block (copy + BibTeX), map pin, linked persons, prev/next, flag form
- `POST /entry/{slug}/flag` — honeypot field `website`, signed timestamp
  (≥2 s), ≤5/hour/IP, parameterized insert into `entry_flags`
- `/browse`, `/kings`, `/king/{code}`, `/places`, `/place/{slug}`, `/people`,
  `/person/{slug}`, `/volumes`, `/volume/{code}` — dimension pages
- `/viz` — Chart.js charts from server JSON; `<noscript>` tables included
- `/cite`, `/about` (incl. `#api` docs), `/privacy`
- `/admin/flags` — list/resolve/dismiss; `ADMIN_TOKEN` header/`?token=`,
  CSRF-protected POSTs; loopback-only if no token configured
- `/sitemap.xml` (dimension pages + 10k entry cap), `/robots.txt`, `/healthz`

JSON API (read-only, documented on `/about#api`): `/api/search`,
`/api/entry/{slug}`, `/api/stats`, `/api/places` (alias `/api/places.json`).

## Tests

```bash
source .venv/bin/activate
python -m pytest web/tests -q
```

Tests build a tiny deterministic DB from the schema contract — they do not
depend on the CSV.

## Security notes

- All SQL is parameterized; user terms enter FTS5 only as quoted tokens.
- CSP `default-src 'self'` (+ OSM tile allowances), nosniff, XFO DENY,
  Referrer-Policy; 64 KB request body cap; search 60/min/IP.
- `source_proxy_url` (provenance) is never selected for
  rendering or APIs; tests enforce this.
- Map tiles: OpenStreetMap raster via MapLibre GL with attribution.
