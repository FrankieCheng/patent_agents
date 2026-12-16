# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

# Resources that exist in your-gcp-project (made by hand on 21 Nov 2026). PREPARED, NOT APPLIED - see README.md.
# Tables are built by SQL (src/data_build/sql/), not by Terraform.

locals {
  services = [
    "bigquery.googleapis.com",
    "bigquerystorage.googleapis.com",
    "storage.googleapis.com",
    "run.googleapis.com",
    "artifactregistry.googleapis.com",
    "cloudbuild.googleapis.com",
    "aiplatform.googleapis.com",
  ]
  compute_sa = "${var.project_number}-compute@developer.gserviceaccount.com"
}

resource "google_project_service" "enabled" {
  for_each           = toset(local.services)
  service            = each.value
  disable_on_destroy = false
}

# --- BigQuery: lightweight table lives here ---
resource "google_bigquery_dataset" "patents_data" {
  #checkov:skip=CKV_GCP_81:Demo dev project; tables hold only data derived from public patents-public-data, so Google-managed encryption is enough.
  dataset_id  = "patents_data"
  location    = var.bq_location
  description = "Patent serving tables built from patents-public-data.patents.publications."
  labels      = var.labels
}

# --- Cloud Storage: one gzip JSON per patent ---
resource "google_storage_bucket" "fulltext" {
  #checkov:skip=CKV_GCP_62:Demo dev project; objects are public patent text, so access logging adds cost without a need.
  #checkov:skip=CKV_GCP_78:Objects are rebuilt from public data by the perpatent job, so versioning is not needed.
  name                        = var.fulltext_bucket
  location                    = upper(var.region)
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  labels                      = var.labels
}

# --- Per-patent build job ---
resource "google_service_account" "fulltext_job" {
  account_id   = "fulltext-job"
  display_name = "Full-text build job"
}

resource "google_storage_bucket_iam_member" "fulltext_job_objects" {
  bucket = google_storage_bucket.fulltext.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.fulltext_job.email}"
}

resource "google_artifact_registry_repository" "jobs" {
  #checkov:skip=CKV_GCP_84:Demo dev project; images are built from this public-data code, so Google-managed encryption is enough.
  repository_id = "jobs"
  location      = var.region
  format        = "DOCKER"
  labels        = var.labels
}

# Cloud Build runs as the default compute service account in this project; it had no roles (21 Nov).
resource "google_project_iam_member" "compute_sa_cloudbuild" {
  #checkov:skip=CKV_GCP_46:Cloud Build runs as the default compute service account in this project and needs this role to build.
  #checkov:skip=CKV_GCP_49:Only roles/cloudbuild.builds.builder is granted; it is the minimum Cloud Build needs here.
  project = var.project_id
  role    = "roles/cloudbuild.builds.builder"
  member  = "serviceAccount:${local.compute_sa}"
}

resource "google_cloud_run_v2_job" "perpatent" {
  name                = "perpatent"
  location            = var.region
  deletion_protection = false
  labels              = var.labels

  template {
    task_count  = 100
    parallelism = 100
    template {
      service_account = google_service_account.fulltext_job.email
      timeout         = "14400s"
      max_retries     = 2
      containers {
        image = var.perpatent_image
        resources {
          limits = {
            cpu    = "1"
            memory = "2Gi"
          }
        }
        env {
          name  = "BUCKET"
          value = google_storage_bucket.fulltext.name
        }
        env {
          name  = "SRC_PREFIX"
          value = "export_full/us-"
        }
        env {
          name  = "DST_PREFIX"
          value = "perpatent/US/"
        }
        env {
          name  = "STATS_PREFIX"
          value = "stats/full/"
        }
        env {
          name  = "THREADS"
          value = "64"
        }
      }
    }
  }
}

# --- Patents API (REST + MCP) on Cloud Run - made by hand on 21 Nov 2026 (track patents_api_mcp_20261121) ---
resource "google_service_account" "patents_api" {
  account_id   = "patents-api"
  display_name = "Patents API (Cloud Run)"
}

resource "google_project_iam_member" "patents_api_bq_jobs" {
  project = var.project_id
  role    = "roles/bigquery.jobUser"
  member  = "serviceAccount:${google_service_account.patents_api.email}"
}

# Read every table in patents_data (dataset level; today the dataset holds only publications_meta). Made by hand with
# SQL GRANT ... ON SCHEMA; shows as dataset READER.
resource "google_bigquery_dataset_iam_member" "patents_api_read" {
  dataset_id = google_bigquery_dataset.patents_data.dataset_id
  role       = "roles/bigquery.dataViewer"
  member     = "serviceAccount:${google_service_account.patents_api.email}"
}

resource "google_storage_bucket_iam_member" "patents_api_objects" {
  bucket = google_storage_bucket.fulltext.name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_service_account.patents_api.email}"
}

resource "google_artifact_registry_repository" "services" {
  #checkov:skip=CKV_GCP_84:Demo dev project; images are built from this public-data code, so Google-managed encryption is enough.
  repository_id = "services"
  location      = var.region
  format        = "DOCKER"
  labels        = var.labels
}

# Private: no allUsers invoker binding, so only principals with roles/run.invoker can call it.
resource "google_cloud_run_v2_service" "patents_api" {
  name                = "patents-api"
  location            = var.region
  deletion_protection = false
  ingress             = "INGRESS_TRAFFIC_ALL"
  labels              = var.labels

  template {
    service_account                  = google_service_account.patents_api.email
    timeout                          = "60s"
    max_instance_request_concurrency = 40
    scaling {
      min_instance_count = 0
      max_instance_count = 3
    }
    containers {
      image = var.patents_api_image
      resources {
        limits = {
          cpu    = "1"
          memory = "1Gi"
        }
        startup_cpu_boost = true # gcloud run deploy turned it on by default (21 Nov)
      }
      env {
        name  = "PATENTS_PROJECT"
        value = var.project_id
      }
    }
  }
}

# --- Patents demo UI (public) on Cloud Run - made by hand on 22 Nov 2026 (track patents_ui_20261122) ---
resource "google_service_account" "patents_ui" {
  account_id   = "patents-ui"
  display_name = "Patents demo UI (Cloud Run)"
}

resource "google_project_iam_member" "patents_ui_vertex" {
  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = "serviceAccount:${google_service_account.patents_ui.email}"
}

# The UI calls the private patents API with its own identity token.
resource "google_cloud_run_v2_service_iam_member" "patents_ui_calls_api" {
  name     = google_cloud_run_v2_service.patents_api.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.patents_ui.email}"
}

# Public: invoker IAM check off (org policy blocks allUsers bindings; run.managed.requireInvokerIam not enforced).
resource "google_cloud_run_v2_service" "patents_ui" {
  name                 = "patents-ui"
  location             = var.region
  deletion_protection  = false
  ingress              = "INGRESS_TRAFFIC_ALL"
  invoker_iam_disabled = true
  labels               = merge(var.labels, { app = "patents-ui" })

  template {
    service_account                  = google_service_account.patents_ui.email
    timeout                          = "120s"
    max_instance_request_concurrency = 20
    scaling {
      min_instance_count = 0
      max_instance_count = 1
    }
    containers {
      image = var.patents_ui_image
      resources {
        limits = {
          cpu    = "1"
          memory = "1Gi"
        }
        startup_cpu_boost = true
      }
      env {
        name  = "PATENTS_API_URL"
        value = google_cloud_run_v2_service.patents_api.uri
      }
      env {
        name  = "PATENTS_API_REVISION"
        value = "unknown" # set at deploy time to the deployed patents-api revision
      }
      env {
        name  = "PATENTS_PROJECT"
        value = var.project_id
      }
      env {
        name  = "AGENT_LOCATION"
        value = "global"
      }
    }
  }
}
