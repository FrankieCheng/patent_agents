# Data build: lightweight table + per-patent full text

Builds the two stores the service reads, from Google's public table `patents-public-data.patents.publications`
(US multi-region). First built 21 Nov 2026 in project `your-gcp-project`.

| Store | Where | What |
|---|---|---|
| Lightweight table | `your-gcp-project.patents_data.publications_meta` | All patents (173,516,400 rows on 21 Nov): numbers, family, country, kind, dates, English + Chinese title and abstract, CPC codes, owners. Clustered by `publication_number`, so a lookup bills ~10 MB instead of ~250 GB. |
| Full text | `gs://your-gcp-project-fulltext/perpatent/US/<publication_number>.json.gz` | One gzip JSON per patent: number, country, date, title, abstract, claims, description. Only US patents have claims / description in the source (22,321,846 files on 21 Nov). |

## Files
- `sql/00_dataset.sql` - creates dataset `patents_data` (US).
- `sql/10_publications_meta.sql` - builds the lightweight table (reads ~262 GB, ~$1.49, ~20 s).
- `sql/20_export_us_fulltext.sql` - exports US full text as gzip JSON lines to `export_full/` (reads ~1.5 TB, ~$8.61,
  ~40 s; the export itself is free).
- `sql/90_check_counts.sql` - exact row counts (total / US / CN), reads ~0.7 GB.
- `job/` - Cloud Run job: export files -> one object per patent (`main.py`, `Dockerfile`).
- `bq_run.py` - runs a SQL file over REST with your gcloud token; `--dry` shows the bytes it will bill.
- `job_stats.py` - sums the job's per-task stats (objects, sizes, rate, retries).
- `read_check.py` - times N random reads of per-patent files.

## Re-run (e.g. after Google's quarterly update)
Dry-run every query first. Commands require active `gcloud` credentials with access to the target project.

```bash
python3 src/data_build/bq_run.py --sql-file src/data_build/sql/10_publications_meta.sql --dry
python3 src/data_build/bq_run.py --sql-file src/data_build/sql/10_publications_meta.sql
python3 src/data_build/bq_run.py --sql-file src/data_build/sql/20_export_us_fulltext.sql --dry
python3 src/data_build/bq_run.py --sql-file src/data_build/sql/20_export_us_fulltext.sql   # prints export rows

# build the job image and run it (100 tasks took 38.5 min for 22.3M files on 21 Nov)
gcloud builds submit src/data_build/job --project your-gcp-project --region us-central1 \
  --tag us-central1-docker.pkg.dev/your-gcp-project/jobs/perpatent:<tag>
gcloud run jobs update perpatent --project your-gcp-project --region us-central1 \
  --image us-central1-docker.pkg.dev/your-gcp-project/jobs/perpatent:<tag> \
  --tasks 100 --parallelism 100 --task-timeout 14400 --max-retries 2 \
  --update-env-vars SRC_PREFIX=export_full/us-,DST_PREFIX=perpatent/US/,STATS_PREFIX=stats/<run>/
gcloud run jobs execute perpatent --project your-gcp-project --region us-central1 --async

# check: objects must equal the export row count; then delete the export files
python3 src/data_build/job_stats.py <run>
python3 src/data_build/read_check.py 30
gcloud storage rm -r gs://your-gcp-project-fulltext/export_full/
```

## Cost (21 Nov 2026, list prices)
- One full build ~$125-130: file writes ~$112 (22.3M x $0.005 per 1,000, us-central1), BigQuery ~$10, Cloud Run ~$4-5.
- A full re-run rewrites every file (same write cost). Writing only changed patents is not built yet.
- Storage: ~265 GB of files (~$5/month) + the lightweight table.

## Known limits
- GCS rate-limits writes at this speed: 54,278 retries (0.24%) on 21 Nov, all recovered by the job's backoff.
- Job logs: Cloud Run turns JSON stdout lines into `jsonPayload` - filter logs on `jsonPayload.shard_done`.
- Not built: search index, quarterly change-only refresh.
