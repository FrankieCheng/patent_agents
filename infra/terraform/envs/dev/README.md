# Terraform - dev (your-gcp-project)

**Prepared, NOT applied.** Every resource here already exists (made by hand on 21 Nov 2026). Do not run
`terraform apply` (or `plan` against the project) unless someone asks for infrastructure as code.

What it describes: enabled APIs, dataset `patents_data`, bucket `your-gcp-project-fulltext`, service account
`fulltext-job` + its bucket role, Artifact Registry `jobs`, the Cloud Build role on the default compute service
account, the Cloud Run job `perpatent`, and the Patents API (service account `patents-api` + its 3 roles,
Artifact Registry `services`, Cloud Run service `patents-api`), and the public demo UI (service account
`patents-ui` + Vertex AI user + run.invoker on the API, Cloud Run service `patents-ui` with the invoker IAM check off). Tables come from SQL in `src/data_build/sql/`.

If it is ever adopted:
1. Add a backend (GCS bucket for state).
2. `terraform import` each resource (or `import` blocks), then `terraform plan` and expect diffs where the hand-made
   resources differ: labels (none today; the hand-deployed `patents-api` service has only `app=patents-api`),
   `public_access_prevention` on the bucket (not set by hand).
3. Only then `apply`.

Not in here: the test dataset `patents_fulltext_test` (1% sample from 21 Nov) and future services (front end).

Checks: `terraform fmt` runs at commit; `terraform validate` runs in the full `scripts/check.sh`.
