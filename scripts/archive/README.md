# Spent one-shot scripts

These ran once, did their job, and are kept for provenance rather than reuse.
Re-running them is either a no-op or actively wrong.

| Script | What it did | Why it is here |
|---|---|---|
| `rules_tagger.py` | Built the `tags` table in `data/aalt/rules_tags.db` (214,576 rows, 99 tags, 15 facets) | Applied. Re-running rebuilds from scratch. |
| `proximity_fix.py` | Replaced 6 co-occurrence tags in place | Applied migration |
| `add_missing.py` | Added missing tag rows | Applied migration |
| `add_discovered.py` | Added tags found by n-gram discovery | Applied migration |
| `page_index.py` | Built `entry_pages` (108,390 rows) | Applied — and keyed to the **dead REF corpus**, not the current IA one |
| `easy_wins.py` | 74 candidate tags → CSV | Superseded by `rules_tagger.py`'s curated set |
| `ngram_discovery.py` | Collocation discovery → CSV | One-shot report |
| `wikidata_anchor.py` | First-pass Wikidata anchoring | **Known-wrong output** — naive first-hit matching mapped "arson" to a surname and "felony" to an actress. Superseded twice: by `authority_rest.py`, then `authority_refine.py`. |
| `authority_refine.py` | SPARQL-filtered third pass | Exploratory; `authority_rest.py` (still in `scripts/`) is the surviving version |
| `subject_ledger.py` | Routed index subjects → `subject_ledger.csv` | One-shot analysis |
| `thematic_probe.py` | Read-only probe | Report only |
| `untagged_review.py` | Read-only report | Report only |

## The bigger issue these represent

`data/aalt/rules_tags.db` holds 214,576 tags that **nothing reads**: no code in
`etl/` or `web/` references it, and its `entry_id` values key to the retired
108k-entry REF corpus rather than the 584k IA corpus the site serves. It is a
worked example of why derived data must key on stable identity — which is what
`etl/identity.py` now provides.

If that tagging work is revived, it must be re-keyed to `entry_identity.stable_id`
and land in the corpus through a pipeline stage, not a side database.
