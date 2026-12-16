# Patents API (REST + MCP)

Private Cloud Run service over the patent data layer: the lightweight BigQuery table
`your-gcp-project.patents_data.publications_meta` (173,516,400 patents) and one gzip JSON file per US patent in
`gs://your-gcp-project-fulltext/perpatent/US/`. Every answer has a `metrics` block with the measured cost.

- URL (dev): https://patents-api-000000000000.us-central1.run.app (us-central1, login required)
- Deployment: see `DEPLOY.md`.

## Tools

| Tool (MCP) | REST | What it reads |
|---|---|---|
| `lookup_patent(publication_number, include_abstract=false, compare_raw=true)` | `GET /v1/patents/{n}` | BigQuery, one parameterised query |
| `lookup_patents(publication_numbers <= 100, include_abstract=false, compare_raw=true)` | `POST /v1/patents:batchGet` | BigQuery, one query |
| `get_full_text(publication_number, sections, max_chars, compare_raw=true)` | `GET /v1/patents/{n}/fulltext` | one Cloud Storage file, no BigQuery job (US only) |
| `bulk_package_info(scope = lightweight_table, full_text or both)` | `GET /v1/bulk-package-info` | table metadata + build manifest (nothing exported) |

MCP: streamable HTTP at `/mcp` (stateless, JSON responses). Health: `GET /healthz`. Bad input -> HTTP 400 / MCP tool
error, and no BigQuery job runs. Note: `/healthz` exists in the app but Cloud Run reserves that path on its front end
(returning 404); use `GET /v1/bulk-package-info` with an identity token as the cheap live check.

## Metrics block

`bigquery` (job ids, bytes processed / billed, cost, cache hit), `raw_table_comparison` (free dry run of the same
columns and filter on `patents-public-data.patents.publications`), `storage` (objects read, gzip / raw bytes, cost),
`response` (JSON and gzip bytes, cost if sent to China), `timing_ms`, `prices` (list prices with as-of date and
source). Prices live in `pricing.py`.

## How to call

```bash
TOKEN=$(gcloud auth print-identity-token)   # caller needs roles/run.invoker on the service
URL=https://patents-api-000000000000.us-central1.run.app
curl -H "Authorization: Bearer $TOKEN" "$URL/v1/patents/US-10519146-B2"
curl -H "Authorization: Bearer $TOKEN" "$URL/v1/patents/US-10519146-B2/fulltext?sections=claims&max_chars=2000"
curl -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"publication_numbers": ["US-10519146-B2", "CN-110997668-B"]}' "$URL/v1/patents:batchGet"
```

MCP clients: point them at `$URL/mcp` with the same `Authorization` header (see `tests/integration/test_live_service.py`).

## Cost

No per-query bytes cap (decision 21 Nov 2026): BigQuery checks a cap against its pre-run estimate, which for spread
batches is high enough that a tight cap would refuse valid requests. Cost is monitored instead.

**Request shapes** (free dry runs, `python -m src.patents_api.cost_profile`, 21 Nov 2026). The estimate is BigQuery's
pre-run upper bound before billing rounding (whole MiB, 10 MB minimum). Measured bills matched it: 1 patent
24,564,451 bytes estimated vs 25,165,824 billed (= 24 MiB); 20 spread 336.4 MB vs 336.6 MB.

| Patents | Layout | Abstract | Our table | Cost | Raw public table | Cost |
|---:|---|---|---:|---:|---:|---:|
| 1 | nearby | no | 10.4 MB | $0.00006 | 44.43 GB | $0.25 |
| 1 | nearby | yes | 98.4 MB | $0.00056 | 258.42 GB | $1.47 |
| 20 | nearby | no | 10.4 MB | $0.00006 | 44.43 GB | $0.25 |
| 20 | nearby | yes | 98.4 MB | $0.00056 | 258.42 GB | $1.47 |
| 100 | nearby | no | 10.4 MB | $0.00006 | 44.43 GB | $0.25 |
| 100 | nearby | yes | 98.4 MB | $0.00056 | 258.42 GB | $1.47 |
| 1 | spread | no | 58.6 MB | $0.00033 | 44.43 GB | $0.25 |
| 1 | spread | yes | 60.6 MB | $0.00034 | 258.42 GB | $1.47 |
| 20 | spread | no | 336.4 MB | $0.00191 | 44.43 GB | $0.25 |
| 20 | spread | yes | 1.89 GB | $0.01073 | 258.42 GB | $1.47 |
| 100 | spread | no | 1.88 GB | $0.01070 | 44.43 GB | $0.25 |
| 100 | spread | yes | 8.35 GB | $0.04744 | 258.42 GB | $1.47 |

"Nearby" = numbers close together (same table blocks); "spread" = numbers across the whole table (each adds its own
blocks). The raw table has no clustering, so it bills the same for 1 or 100 patents. Full text: one file read
(~16 KB gzip), no BigQuery cost. Lists used: `tests/integration/data/` (real patent numbers).

**Monitoring.** Each real query carries job labels `app=patents-api`, `tool`, `abstract`; each tool call writes one
JSON log line (`jsonPayload.message="tool_call"`, with `bigquery_job_ids` to join to INFORMATION_SCHEMA.JOBS); a failed
call writes `tool_call_failed` (ERROR, or WARNING for bad input).
