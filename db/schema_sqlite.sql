-- Patent Rolls: Visualized — SQLite schema (local-first build)
-- This is the contract between the ETL pipeline (etl/) and the web app (web/).
-- The Postgres schema in scripts/001_create_ref_schema.sql remains the
-- production-deploy target; db/002_postgres_additions.sql adds the deltas.
--
-- DATE CONVENTION: entry_date is an ISO-8601 string in the JULIAN calendar,
-- exactly as dated in the source documents (standard practice for English
-- records before 1752). Julian leap days (e.g. 1300-02-29) are legal here,
-- so dates are TEXT and compared lexicographically, never via host date types.

PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS monarchs (
  id          INTEGER PRIMARY KEY,
  short_code  TEXT NOT NULL UNIQUE,   -- 'hen3','edw1','edw2','edw3'
  name        TEXT NOT NULL,          -- 'Henry III', ...
  reign_start TEXT,                   -- ISO date
  reign_end   TEXT
);

CREATE TABLE IF NOT EXISTS roll_types (
  id   INTEGER PRIMARY KEY,
  code TEXT NOT NULL UNIQUE,          -- 'patent','close'
  name TEXT NOT NULL                  -- 'Patent Rolls','Close Rolls'
);

CREATE TABLE IF NOT EXISTS volumes (
  id               INTEGER PRIMARY KEY,
  roll_type_id     INTEGER NOT NULL REFERENCES roll_types(id),
  monarch_id       INTEGER NOT NULL REFERENCES monarchs(id),
  volume_code      TEXT NOT NULL UNIQUE,  -- e.g. 'patent/edw1_vol1'
  title            TEXT,
  date_range_start TEXT,
  date_range_end   TEXT,
  entry_count      INTEGER DEFAULT 0,
  ord              INTEGER               -- one sort key (etl.config.volume_ord)
);

CREATE TABLE IF NOT EXISTS locations (
  id                   INTEGER PRIMARY KEY,
  slug                 TEXT UNIQUE,
  canonical_name       TEXT NOT NULL,
  county               TEXT,
  latitude             REAL,           -- WGS84
  longitude            REAL,           -- WGS84
  geocoding_source     TEXT,           -- 'os_gazetteer','manual','none'
  geocoding_confidence REAL,           -- 0..1
  entry_count          INTEGER DEFAULT 0
);

-- A location row that is another location row's name misread. Marked, and
-- collapsed at view time by etl.canonical; NEVER merged and never deleted,
-- because "Wostminster" is what a scanner read on a page the rolls really
-- carry and /place/wostminster has to keep resolving. Written by
-- etl.placefold from identical coordinates + one name + the editors' printed
-- index agreeing, or from one name once spaces and punctuation are gone with
-- no place given that a person or the editors did not give its head.
CREATE TABLE IF NOT EXISTS location_identity (
  location_id  INTEGER PRIMARY KEY REFERENCES locations(id) ON DELETE CASCADE,
  folded_into  INTEGER NOT NULL REFERENCES locations(id) ON DELETE CASCADE,
  verdict      TEXT NOT NULL,   -- same-word | index-silent | misreading
  basis        TEXT NOT NULL,   -- the coordinate, the score and the counts
  decided_by   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_location_identity_head
  ON location_identity(folded_into);

CREATE TABLE IF NOT EXISTS location_variants (
  id          INTEGER PRIMARY KEY,
  location_id INTEGER NOT NULL REFERENCES locations(id) ON DELETE CASCADE,
  variant_name TEXT NOT NULL,
  frequency   INTEGER DEFAULT 1,
  UNIQUE(location_id, variant_name)
);

CREATE TABLE IF NOT EXISTS entries (
  id              INTEGER PRIMARY KEY,
  slug            TEXT NOT NULL UNIQUE,  -- stable URL id, e.g. 'patent-edw1-vol1-114-3'
  volume_id       INTEGER NOT NULL REFERENCES volumes(id),
  roll_type_id    INTEGER NOT NULL REFERENCES roll_types(id),
  monarch_id      INTEGER NOT NULL REFERENCES monarchs(id),
  membrane        TEXT,
  source          TEXT NOT NULL DEFAULT 'ref'   -- where the text came from
                  CHECK (source IN ('ref','ia','uiowa','hathitrust')),
  source_url      TEXT NOT NULL,         -- CANONICAL public, citable URL for this source
                                         -- (ref: reference.example.org; ia: archive.org/details/...)
  source_ref      TEXT,                  -- human citation ref (volume + page/membrane), nullable
  source_proxy_url TEXT,                 -- internal provenance; never rendered
  source_file     TEXT,
  raw_date_text   TEXT,
  entry_date      TEXT,                  -- ISO (Julian), may be NULL
  date_confidence TEXT NOT NULL DEFAULT 'uncertain'
                  CHECK (date_confidence IN ('exact','inferred','uncertain')),
  year            INTEGER,
  month           INTEGER,
  regnal_year     INTEGER,
  regnal_year_from_date INTEGER,  -- 1: regnal_year counted from entry_date
                                  -- by etl.regnalfromdate, not read
  feast_day       TEXT,
  location_id     INTEGER REFERENCES locations(id),
  raw_location_text TEXT,
  entry_text      TEXT NOT NULL,
  entry_order     INTEGER,               -- order within source file
  text_hash       TEXT,                  -- sha1 of normalized text (dedupe)
  primary_type    TEXT,                  -- act type of the first item (etl/enrich.py)
  n_items         INTEGER                -- number of segmented items
);

CREATE INDEX IF NOT EXISTS idx_entries_date     ON entries(entry_date);
CREATE INDEX IF NOT EXISTS idx_entries_year     ON entries(year);
-- (location_id, entry_date, id), not location_id alone: /place/<slug> orders
-- its "recent entries" list by date and takes the first 500 (ORDER BY
-- entry_date IS NULL, entry_date, id LIMIT 500). With location_id alone,
-- SQLite must pull every matching row (183k for Westminster) into a sorter
-- before it can take the first 500 -- measured 900ms. The composite index
-- lets it walk straight in (location_id, entry_date) order and stop after
-- 500: measured 38ms for the same query against the same data (see
-- web/app.py's place_page). A strict superset of the old single-column
-- index (location_id is still the leading column, so every plain
-- "WHERE location_id = ?" query is served just as well), so this replaces
-- idx_entries_loc rather than sitting beside it.
--
-- ... and then `year, roll_type_id` on the end, to make it COVERING for the
-- rest of the place page. analytics.place_summary now answers "how many
-- entries, first and last date, entries per year, entries per roll series"
-- from one GROUP BY over (year, roll_type_id). Without those two columns
-- SQLite has the index but must still fetch each of Westminster's 183,000
-- table rows to read them, and an entries row carries its ~476 bytes of
-- entry_text with it. Measured on the served corpus, over the identical
-- 183k index entries: COUNT(*) alone (covering) 0.005s, the same COUNT(*)
-- reading e.year as well (not covering) 0.106s -- 21x, warm; on a box whose
-- page cache is being churned by a rebuild it is far worse, and that is the
-- state the live site is usually in. Two integers per entry buys it.
--
-- NOTE: this only takes effect on the NEXT FULL REBUILD. etl.build.run_write
-- creates a fresh file and runs this schema into it, so a rebuild gets it;
-- but IF NOT EXISTS matches on the index NAME, so an existing corpus keeps
-- whatever shape its idx_entries_loc already has. The served corpus was
-- built before even the (location_id, entry_date, id) widening above and
-- still has the bare single-column index.
CREATE INDEX IF NOT EXISTS idx_entries_loc      ON entries(location_id, entry_date, id, year, roll_type_id);
-- The place page's timebar counts entries per YEAR, and idx_entries_loc leads
-- with entry_date, so a GROUP BY year over it is covering but still needs a
-- temp b-tree (Westminster: 7.9s). A narrow (location_id, year) index groups by
-- year in index order -- a streaming scan, no sort -- and serves the year window
-- the timebar submits. Measured on the served corpus: the per-year histogram
-- drops from 7.9s to 0.12s warm, and a windowed page is instant.
CREATE INDEX IF NOT EXISTS idx_entries_loc_year ON entries(location_id, year);
CREATE INDEX IF NOT EXISTS idx_entries_vol      ON entries(volume_id);
CREATE INDEX IF NOT EXISTS idx_entries_monarch  ON entries(monarch_id);
CREATE INDEX IF NOT EXISTS idx_entries_rolltype ON entries(roll_type_id);
CREATE INDEX IF NOT EXISTS idx_entries_hash     ON entries(text_hash);
CREATE INDEX IF NOT EXISTS idx_entries_source   ON entries(source);
-- A SERIES IN DATE ORDER. idx_entries_rolltype finds one roll's entries and
-- then leaves 234,577 of them to be sorted in a temp B-tree to show the
-- earliest five: 609 ms of the 1,170 ms /series/patent spent. With the date
-- in the index the plan becomes
-- `SEARCH entries USING INDEX idx_entries_roll_date (roll_type_id=? AND
-- entry_date>?)` and nothing is sorted. It does not replace
-- idx_entries_rolltype, which is still the cheaper index for a bare
-- roll-type count. 139 s to build, which is the one expensive index here.
CREATE INDEX IF NOT EXISTS idx_entries_roll_date ON entries(roll_type_id, entry_date);
-- "The places the seal was most often", the location half of the
-- most-attested pattern that idx_persons_attested serves for people
-- (etl/people.py says why). Unindexed this was SCAN locations plus a temp
-- B-tree; 2,902 rows makes that cheap today and wrong in principle, and the
-- index costs nothing to build.
CREATE INDEX IF NOT EXISTS idx_locations_attested ON locations(entry_count DESC, canonical_name);

-- Ranked full-text search (porter stemming).
CREATE VIRTUAL TABLE IF NOT EXISTS entries_fts USING fts5(
  entry_text,
  content='entries', content_rowid='id',
  tokenize='porter unicode61'
);
-- Fuzzy / substring recall for medieval name variants (requires SQLite >= 3.34).
CREATE VIRTUAL TABLE IF NOT EXISTS entries_trgm USING fts5(
  entry_text,
  content='entries', content_rowid='id',
  tokenize='trigram'
);

CREATE TRIGGER IF NOT EXISTS entries_ai AFTER INSERT ON entries BEGIN
  INSERT INTO entries_fts(rowid, entry_text) VALUES (new.id, new.entry_text);
  INSERT INTO entries_trgm(rowid, entry_text) VALUES (new.id, new.entry_text);
END;
CREATE TRIGGER IF NOT EXISTS entries_ad AFTER DELETE ON entries BEGIN
  INSERT INTO entries_fts(entries_fts, rowid, entry_text) VALUES('delete', old.id, old.entry_text);
  INSERT INTO entries_trgm(entries_trgm, rowid, entry_text) VALUES('delete', old.id, old.entry_text);
END;
-- An UPDATE that moves an entry's text, or its id, moves both indexes with it.
-- Until 2026-12-15 there was no such trigger, and each pass that rewrote a
-- text kept the indexes itself or did not: 8,014 served rows of entries_trgm
-- held a text they no longer had (docs/review/2026-12-15-the-trigram-index-
-- out-of-step.md). Asked by values, not `UPDATE OF`, because `SET rowid` moves
-- the id without naming it. A pass that ALSO swaps an index by hand deletes
-- every token twice: ask etl.db.full_text_kept(conn, 'update') first. An
-- existing corpus takes it by `python3 -m etl.migrate_multisource <db>
-- --update-trigger`, which reads this statement from here.
CREATE TRIGGER IF NOT EXISTS entries_au AFTER UPDATE ON entries
WHEN old.id IS NOT new.id OR old.entry_text IS NOT new.entry_text BEGIN
  INSERT INTO entries_fts(entries_fts, rowid, entry_text) VALUES('delete', old.id, old.entry_text);
  INSERT INTO entries_trgm(entries_trgm, rowid, entry_text) VALUES('delete', old.id, old.entry_text);
  INSERT INTO entries_fts(rowid, entry_text) VALUES (new.id, new.entry_text);
  INSERT INTO entries_trgm(rowid, entry_text) VALUES (new.id, new.entry_text);
END;

-- People (MVP: conservative auto-extracted candidates, clearly labeled)
CREATE TABLE IF NOT EXISTS persons (
  id             INTEGER PRIMARY KEY,
  slug           TEXT UNIQUE,
  canonical_name TEXT NOT NULL,
  display_name   TEXT,
  status         TEXT NOT NULL DEFAULT 'candidate'
                 CHECK (status IN ('candidate','confirmed')),
  notes          TEXT,
  entry_count    INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS person_variants (
  id           INTEGER PRIMARY KEY,
  person_id    INTEGER NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
  variant_name TEXT NOT NULL,
  frequency    INTEGER DEFAULT 1,
  UNIQUE(person_id, variant_name)
);

CREATE TABLE IF NOT EXISTS entry_persons (
  id         INTEGER PRIMARY KEY,
  entry_id   INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
  person_id  INTEGER NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
  confidence REAL,                      -- 0..1
  method     TEXT,                      -- 'exact_string','manual'
  UNIQUE(entry_id, person_id)
);
-- person->entries lookups (profile pages, recounts) need their own index;
-- the UNIQUE above only covers the entry_id-first direction.
CREATE INDEX IF NOT EXISTS idx_entry_persons_person ON entry_persons(person_id);

-- Item-level segmentation: each entry is split into its discrete recorded
-- acts ("Pardon to X", "Mandate to Y", "The like to Z"). Populated by
-- etl/enrich.py (also invoked from etl.build finalize). item_type codes and
-- labels live in etl/itemtypes.py.
CREATE TABLE IF NOT EXISTS entry_items (
  id          INTEGER PRIMARY KEY,
  entry_id    INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
  item_order  INTEGER NOT NULL,        -- 1-based position within the entry
  item_type   TEXT NOT NULL,           -- taxonomy code, e.g. 'pardon','grant'
  type_source TEXT NOT NULL,           -- 'formula' | 'inherited' | 'default'
  char_start  INTEGER NOT NULL,        -- offsets into entries.entry_text
  char_end    INTEGER NOT NULL,
  item_text   TEXT NOT NULL,
  UNIQUE(entry_id, item_order)
);
CREATE INDEX IF NOT EXISTS idx_items_entry ON entry_items(entry_id);
CREATE INDEX IF NOT EXISTS idx_items_type  ON entry_items(item_type);

CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
  item_text,
  content='entry_items', content_rowid='id',
  tokenize='porter unicode61'
);

-- Corpus vocabulary for "also try" spelling suggestions. skeleton is a
-- normalized consonant key so medieval orthographic variants cluster
-- (Sakeville/Saukevill/Sackville share a skeleton). Built by etl/enrich.py.
CREATE TABLE IF NOT EXISTS word_vocab (
  word     TEXT PRIMARY KEY,
  freq     INTEGER NOT NULL,
  skeleton TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_vocab_skel ON word_vocab(skeleton);

-- Flag-an-issue (no accounts; rate-limited + honeypot at the app layer)
CREATE TABLE IF NOT EXISTS entry_flags (
  id         INTEGER PRIMARY KEY,
  entry_id   INTEGER NOT NULL REFERENCES entries(id),
  issue_type TEXT NOT NULL CHECK (issue_type IN
             ('wrong_date','wrong_location','text_error','broken_link','duplicate','other')),
  note       TEXT,
  contact    TEXT,
  status     TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','resolved','dismissed')),
  ip_hash    TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Build metadata for provenance display ("corpus built on …, N entries")
CREATE TABLE IF NOT EXISTS meta (
  key   TEXT PRIMARY KEY,
  value TEXT
);

-- Place MENTIONS: the printed indexes cite each place on specific pages;
-- entries on those pages whose text contains the spelling gain a mention
-- link (etl/aalt/index_ingest.link_place_refs). The single dating place
-- stays entries.location_id; this junction holds every OTHER place an
-- entry's text touches, per the editors.
CREATE TABLE IF NOT EXISTS entry_places (
  id          INTEGER PRIMARY KEY,
  entry_id    INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
  location_id INTEGER NOT NULL REFERENCES locations(id) ON DELETE CASCADE,
  confidence  REAL,
  method      TEXT,                    -- 'printed-index'
  UNIQUE(entry_id, location_id)
);
CREATE INDEX IF NOT EXISTS idx_entry_places_loc ON entry_places(location_id);

-- ONE report-a-problem table for every public entity (replaces entry_flags,
-- which is migrated on first run by etl.db.ensure_flags and left in place).
-- Keyed by kind + target_slug — the public URL identity, never a row id, so
-- reports survive rebuilds.
CREATE TABLE IF NOT EXISTS flags (
  id          INTEGER PRIMARY KEY,
  kind        TEXT NOT NULL CHECK (kind IN
              ('entry','person','place','family','office','volume')),
  target_slug TEXT NOT NULL,
  issue_type  TEXT NOT NULL,
  note        TEXT,
  contact     TEXT,
  status      TEXT NOT NULL DEFAULT 'open'
              CHECK (status IN ('open','resolved','dismissed')),
  ip_hash     TEXT,
  created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_flags_status ON flags(status, kind);
