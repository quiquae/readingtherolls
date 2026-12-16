-- Patent Rolls: Visualized — Postgres schema additions (delta on top of
-- scripts/001_create_ref_schema.sql). Brings the production Postgres target
-- in line with the SQLite contract in db/schema_sqlite.sql.
--
-- Apply AFTER 001_create_ref_schema.sql:
--   psql "$DATABASE_URL" -f scripts/001_create_ref_schema.sql
--   psql "$DATABASE_URL" -f db/002_postgres_additions.sql
--
-- NOTE ON DATES: entry_date values produced by the ETL are JULIAN-calendar
-- dates. Julian century leap days (e.g. 1300-02-29) are NOT valid Postgres
-- DATE values (Postgres uses the proleptic Gregorian calendar), so we add a
-- TEXT column entry_date_julian as the authoritative value and keep
-- entries.entry_date (DATE) only as a best-effort sortable approximation
-- that the loader may leave NULL for the handful of Julian-only days.

BEGIN;

-- ---------------------------------------------------------------------------
-- entries: provenance, date confidence, denormalized facets, dedupe hash
-- ---------------------------------------------------------------------------
ALTER TABLE entries
  ADD COLUMN IF NOT EXISTS slug TEXT,
  ADD COLUMN IF NOT EXISTS roll_type_id UUID REFERENCES roll_types(id),
  ADD COLUMN IF NOT EXISTS monarch_id UUID REFERENCES monarchs(id),
  ADD COLUMN IF NOT EXISTS source_proxy_url TEXT,        -- internal provenance; NEVER rendered
  ADD COLUMN IF NOT EXISTS entry_date_julian TEXT,       -- authoritative Julian ISO string
  ADD COLUMN IF NOT EXISTS date_confidence TEXT NOT NULL DEFAULT 'uncertain',
  ADD COLUMN IF NOT EXISTS year INTEGER,
  ADD COLUMN IF NOT EXISTS month INTEGER,
  ADD COLUMN IF NOT EXISTS text_hash TEXT;               -- sha1 of normalized text (dedupe)

ALTER TABLE entries
  DROP CONSTRAINT IF EXISTS entries_date_confidence_check;
ALTER TABLE entries
  ADD CONSTRAINT entries_date_confidence_check
  CHECK (date_confidence IN ('exact', 'inferred', 'uncertain'));

-- canonical-URL guard: no internal proxy host may ever be stored as a public
-- source_url (per-source host correctness is enforced in etl.verify).
ALTER TABLE entries
  DROP CONSTRAINT IF EXISTS entries_ref_url_canonical_check;
ALTER TABLE entries
  DROP CONSTRAINT IF EXISTS entries_source_url_no_proxy_check;
ALTER TABLE entries
  ADD CONSTRAINT entries_source_url_no_proxy_check
  CHECK (source_url IS NULL OR source_url NOT LIKE '%proxy.example.org%');

CREATE UNIQUE INDEX IF NOT EXISTS idx_entries_slug ON entries (slug);
CREATE INDEX IF NOT EXISTS idx_entries_year ON entries (year);
CREATE INDEX IF NOT EXISTS idx_entries_text_hash ON entries (text_hash);
CREATE INDEX IF NOT EXISTS idx_entries_roll_type ON entries (roll_type_id);
CREATE INDEX IF NOT EXISTS idx_entries_monarch ON entries (monarch_id);
CREATE INDEX IF NOT EXISTS idx_entries_date_confidence ON entries (date_confidence);

-- ---------------------------------------------------------------------------
-- volumes / locations / persons deltas
-- ---------------------------------------------------------------------------
ALTER TABLE volumes
  ADD COLUMN IF NOT EXISTS entry_count INTEGER DEFAULT 0;

ALTER TABLE locations
  ADD COLUMN IF NOT EXISTS slug TEXT,
  ADD COLUMN IF NOT EXISTS entry_count INTEGER DEFAULT 0;
CREATE UNIQUE INDEX IF NOT EXISTS idx_locations_slug ON locations (slug);

ALTER TABLE location_variants
  ADD COLUMN IF NOT EXISTS frequency INTEGER DEFAULT 1;

ALTER TABLE persons
  ADD COLUMN IF NOT EXISTS slug TEXT,
  ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'candidate',
  ADD COLUMN IF NOT EXISTS entry_count INTEGER DEFAULT 0;
ALTER TABLE persons
  DROP CONSTRAINT IF EXISTS persons_status_check;
ALTER TABLE persons
  ADD CONSTRAINT persons_status_check CHECK (status IN ('candidate', 'confirmed'));
CREATE UNIQUE INDEX IF NOT EXISTS idx_persons_slug ON persons (slug);

ALTER TABLE person_variants
  ADD COLUMN IF NOT EXISTS frequency INTEGER DEFAULT 1;

ALTER TABLE entry_persons
  ADD COLUMN IF NOT EXISTS confidence REAL,
  ADD COLUMN IF NOT EXISTS method TEXT;                  -- 'exact_string','manual'

-- ---------------------------------------------------------------------------
-- entry_flags: flag-an-issue moderation queue (no accounts; §6.6 of the PRD)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS entry_flags (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  entry_id UUID NOT NULL REFERENCES entries(id),
  issue_type TEXT NOT NULL CHECK (issue_type IN
    ('wrong_date', 'wrong_location', 'text_error', 'broken_link', 'duplicate', 'other')),
  note TEXT,
  contact TEXT,
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved', 'dismissed')),
  ip_hash TEXT,
  created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_entry_flags_status ON entry_flags (status);
CREATE INDEX IF NOT EXISTS idx_entry_flags_entry ON entry_flags (entry_id);

ALTER TABLE entry_flags ENABLE ROW LEVEL SECURITY;
-- Public may INSERT flags (rate-limited at the app layer); only service role reads.
DROP POLICY IF EXISTS "Public insert flags" ON entry_flags;
CREATE POLICY "Public insert flags" ON entry_flags FOR INSERT WITH CHECK (true);

-- ---------------------------------------------------------------------------
-- meta: build provenance ("corpus built on …, N entries")
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT
);
ALTER TABLE meta ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "Public read access" ON meta;
CREATE POLICY "Public read access" ON meta FOR SELECT USING (true);

COMMIT;
