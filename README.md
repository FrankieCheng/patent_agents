# Patent Data API (Reference Sample)

Sample integration layer for querying Google Cloud Public Patent Data (`patents-public-data`) via BigQuery, Cloud Storage, and Cloud Run.

> **Disclaimer:** This is non-production sample/demo code provided "AS IS" under the Apache 2.0 License, with no warranty or support.

## Structure

- `src/data_build/` — BigQuery build scripts (`v1/`) and full-text export job (`job/`)
- `src/patents_api/` — FastAPI + MCP service (`v1/` endpoints for all 9 data cases)
- `src/patents_ui/` — Web explorer UI (`/`, `/explorer.html`)
- `src/patents_agent/` — Optional ADK agent CLI for natural-language patent queries
- `deploy/` — Dockerfiles and Cloud Build configs for `patents_api` and `patents_ui`
- `infra/terraform/envs/dev/` — Terraform configuration (set `project_id`, `project_number`, `fulltext_bucket`, and `labels`)
- `tests/` — Unit and integration tests
- `scripts/check.sh` — Lint, format, type-check, and test runner

## Quick Start

1. Follow `DEPLOY.md` for step-by-step `gcloud` deployment (APIs, BigQuery build, GCS full-text export, and Cloud Run services).
2. Set your GCP project and bucket in environment variables (see `.env.example`, `src/patents_api/README.md`, and `src/patents_ui/README.md`).
3. Run unit tests:
   ```bash
   pytest tests/unit
   ```
4. Run quality checks:
   ```bash
   bash scripts/check.sh --push
   ```
