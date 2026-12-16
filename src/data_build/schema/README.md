# Schema v1 (frozen 2 Dec 2026)

Table definitions for the patent data API. Definitions only; the build SQL that fills them comes next.

- `v1_tables.sql` - every table, its columns, types, clustering and descriptions. `{build}` = one build's dataset
  (e.g. `patents_data_b20261202`); `{static}` = `patents_data_static` (tables built once: US events, US transfers, event
  codes); `build_log` lives in `patents_data`. All 18 statements pass a BigQuery dry run (2 Dec).
- `v1_views.sql` - views in `patents_data_live` for direct BigQuery queries, plus the one-statement switch on
  `build_log`. The API does not use the views: it reads the live build id from `build_log` and queries
  `{build}.<table>` directly, so every request uses one build.

Datasets: v1 creates new datasets (`patents_data_static`, `patents_data_b<YYYYMMDD>`, `patents_data_live`) and only adds
`build_log` to `patents_data`. Today's `patents_data.publications_meta` stays until the app runs on v1; the test datasets
`patents_fulltext_test` and `patents_schema_test` are deleted after the first v1 build passes.

Design, field map and the measurements behind each choice: the design notes (local notes folder,
`deliverables/2026-12-02_data_api_design/schema_v1.md`; not in this repo).

Key choices (measured on full-size test tables, 2 Dec, re-measured after a cold audit with stratified keys):
- List columns in a separate `publication_lists` table: same speed and storage as a wide entry table; keeps today's
  table and app unchanged and rebuilds on its own.
- Side tables with one row per publication or per link, clustered by the lookup key (smaller than one nested row
  per key, not slower). Every list is paged inside the query (50 + total): heavily cited patents and big families
  answer in about 0.6 s instead of 2-5 s.
- Two query rounds per case, round 2 in parallel (2-3 tables cost about one lookup).
- Office actions in BigQuery side tables (107 MB per lookup with text, 10 MB without). Citations join their letter
  by serial + date (84.5% match).
- `uspto_serial` is an 8-digit zero-padded string in every table (office actions store it as INT64).
- Vector search: IVF index storing family / country / date, `fraction_lists_to_search = 0.01` (recall@25 median
  1.00, min 0.84; about $0.036 and 2 s per call); batches use one exact search; VECTOR_SEARCH cannot read a view.
