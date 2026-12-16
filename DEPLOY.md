# Deployment Guide (gcloud)

Simple step-by-step `gcloud` commands to deploy the Patent Data API, Explorer UI, and data layer into your own Google Cloud project.

## 1. Set Variables & Enable APIs

```bash
export PROJECT_ID="your-gcp-project"
export REGION="us-central1"
export BUCKET="${PROJECT_ID}-fulltext"
export PATENTS_PROJECT="$PROJECT_ID"
export PATENTS_FULLTEXT_BUCKET="$BUCKET"

gcloud auth login
gcloud auth application-default login
gcloud config set project "$PROJECT_ID"

gcloud services enable \
  bigquery.googleapis.com \
  storage.googleapis.com \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  aiplatform.googleapis.com
```

Replace the placeholder project/bucket defaults in the source files with your project ID before building:

```bash
# Linux (GNU sed); on macOS use `sed -i ''` instead of `sed -i`
find src deploy infra tests -type f \( -name '*.py' -o -name '*.sql' -o -name '*.yaml' -o -name '*.tf' \) \
  -exec sed -i "s/your-gcp-project/${PROJECT_ID}/g" {} +
```

## 2. Create Storage, Artifact Registry & Service Accounts

```bash
# Full-text GCS bucket (same region as Cloud Run)
gcloud storage buckets create "gs://${BUCKET}" --location="$REGION" --uniform-bucket-level-access

# Artifact Registry repos for container images
gcloud artifacts repositories create jobs --repository-format=docker --location="$REGION"
gcloud artifacts repositories create services --repository-format=docker --location="$REGION"

# Service accounts
gcloud iam service-accounts create fulltext-job --display-name="Full-text export job"
gcloud iam service-accounts create patents-api --display-name="Patents API"
gcloud iam service-accounts create patents-ui --display-name="Patents UI"

# IAM roles
gcloud storage buckets add-iam-policy-binding "gs://${BUCKET}" \
  --member="serviceAccount:fulltext-job@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/storage.objectAdmin"

gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:patents-api@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/bigquery.jobUser"
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:patents-api@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/bigquery.dataViewer"
gcloud storage buckets add-iam-policy-binding "gs://${BUCKET}" \
  --member="serviceAccount:patents-api@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/storage.objectViewer"

gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:patents-ui@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/aiplatform.user"
```

## 3. Build BigQuery Data & Full-Text Files

Install Python dependencies locally (or in a `.venv`) to run the BigQuery build script:

```bash
pip install google-cloud-bigquery google-cloud-storage
```

Run the control dataset, lightweight metadata table, and v1 BigQuery build (`--dry <step>` previews bytes billed first):

```bash
export BUILD_ID="patents_data_b$(date -u +%Y%m%d)"

# 1. Control dataset (`patents_data`, required before `build_log_table`) and lightweight table
#    (used by `/v1/data-facts`, `/v1/bulk-package-info`, and the chat agent's lookup tools)
python3 src/data_build/bq_run.py --sql-file src/data_build/sql/00_dataset.sql
python3 src/data_build/bq_run.py --sql-file src/data_build/sql/10_publications_meta.sql

# 2. Static tables (once)
for step in static_dataset static_tables us_events us_transfers event_codes; do
  python3 src/data_build/v1/build.py --run "$step"
done

# 3. Core v1 build dataset + tables
for step in build_dataset build_tables build_log_table \
  src res publications_meta links publication_lists lookup_tables \
  cited_by_groups claimed_by us_office_actions \
  check_build build_log drop_work_tables grant_api switch_live live_views; do
  python3 src/data_build/v1/build.py --build "$BUILD_ID" --run "$step"
done

# 4. Optional: enable vector search (case 6)
# for step in embeddings vector_index check_vector_index switch_embeddings_on; do
#   python3 src/data_build/v1/build.py --build "$BUILD_ID" --run "$step"
# done
```

Export US full text, split into per-patent `.json.gz` files in GCS, and write the build manifest:

```bash
python3 src/data_build/bq_run.py --sql-file src/data_build/sql/20_export_us_fulltext.sql

gcloud builds submit src/data_build/job \
  --region="$REGION" \
  --tag="${REGION}-docker.pkg.dev/${PROJECT_ID}/jobs/perpatent:v1"

gcloud run jobs create perpatent \
  --region="$REGION" \
  --image="${REGION}-docker.pkg.dev/${PROJECT_ID}/jobs/perpatent:v1" \
  --service-account="fulltext-job@${PROJECT_ID}.iam.gserviceaccount.com" \
  --tasks=100 --parallelism=100 --task-timeout=14400 --max-retries=2 \
  --set-env-vars="BUCKET=${BUCKET},SRC_PREFIX=export_full/us-,DST_PREFIX=perpatent/US/,STATS_PREFIX=stats/v1/"

gcloud run jobs execute perpatent --region="$REGION" --wait

# Verify per-patent object count and write gs://${BUCKET}/manifest/perpatent_US.json
# (required by `/v1/data-facts` and `/v1/bulk-package-info`)
python3 src/data_build/job_stats.py v1 --write-manifest

# Clean up temporary export shards after verifying job_stats
gcloud storage rm -r "gs://${BUCKET}/export_full/"
```

## 4. Deploy `patents-api` (Cloud Run, private)

```bash
gcloud builds submit . \
  --region="$REGION" \
  --config=deploy/patents_api/cloudbuild.yaml \
  --substitutions="_IMAGE=${REGION}-docker.pkg.dev/${PROJECT_ID}/services/patents-api,_TAG=v1"

gcloud run deploy patents-api \
  --region="$REGION" \
  --image="${REGION}-docker.pkg.dev/${PROJECT_ID}/services/patents-api:v1" \
  --service-account="patents-api@${PROJECT_ID}.iam.gserviceaccount.com" \
  --no-allow-unauthenticated \
  --memory=1Gi \
  --timeout=60 \
  --set-env-vars="PATENTS_PROJECT=${PROJECT_ID},PATENTS_FULLTEXT_BUCKET=${BUCKET}"

export API_URL=$(gcloud run services describe patents-api --region="$REGION" --format='value(status.url)')
```

## 5. Deploy `patents-ui` (Cloud Run)

Grant `patents-ui` permission to call `patents-api`, then build and deploy:

```bash
gcloud run services add-iam-policy-binding patents-api \
  --region="$REGION" \
  --member="serviceAccount:patents-ui@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/run.invoker"

gcloud builds submit . \
  --region="$REGION" \
  --config=deploy/patents_ui/cloudbuild.yaml \
  --substitutions="_IMAGE=${REGION}-docker.pkg.dev/${PROJECT_ID}/services/patents-ui,_TAG=v1"

# Use --no-allow-unauthenticated if you want IAM-protected access instead of public
gcloud run deploy patents-ui \
  --region="$REGION" \
  --image="${REGION}-docker.pkg.dev/${PROJECT_ID}/services/patents-ui:v1" \
  --service-account="patents-ui@${PROJECT_ID}.iam.gserviceaccount.com" \
  --allow-unauthenticated \
  --max-instances=1 \
  --memory=1Gi \
  --set-env-vars="PATENTS_PROJECT=${PROJECT_ID},PATENTS_API_URL=${API_URL}"

export UI_URL=$(gcloud run services describe patents-ui --region="$REGION" --format='value(status.url)')
```

## 6. Verify

```bash
TOKEN=$(gcloud auth print-identity-token)
# 1. Verify lightweight table + GCS manifest (agent / summary path)
curl -fsS -H "Authorization: Bearer $TOKEN" "${API_URL}/v1/data-facts" | head -c 300
echo ""
# 2. Verify live v1 build + sample timeline & US full-text endpoints
curl -fsS -H "Authorization: Bearer $TOKEN" "${API_URL}/v1/meta" | head -c 300
echo ""
curl -fsS -H "Authorization: Bearer $TOKEN" "${API_URL}/v1/patents/US-10519146-B2/text?part=claims" | head -c 300
echo ""
echo "Agent Demo UI: ${UI_URL}/"
echo "Explorer UI:   ${UI_URL}/explorer.html"
```
