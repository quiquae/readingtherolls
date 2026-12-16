"""ETL pipeline for Patent Rolls: Visualized (Phase 0 data foundation).

Builds data/rolls.db (SQLite, schema db/schema_sqlite.sql) from the
REF .txt corpus. Run:

    python3 -m etl.build --source REF --out data/rolls.db
    python3 -m etl.verify data/rolls.db
"""

PIPELINE_VERSION = "0.1.0"
