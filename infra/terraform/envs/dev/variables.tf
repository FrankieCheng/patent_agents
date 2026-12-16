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

variable "project_id" {
  description = "Google Cloud project for the patent data build."
  type        = string
  default     = "your-gcp-project"
}

variable "project_number" {
  description = "Project number (used for the default compute service account that Cloud Build runs as)."
  type        = string
  default     = "000000000000"
}

variable "region" {
  description = "Region for the bucket, Artifact Registry and Cloud Run (same region as the full-text files)."
  type        = string
  default     = "us-central1"
}

variable "bq_location" {
  description = "BigQuery location; must match the public patents dataset (US multi-region)."
  type        = string
  default     = "US"
}

variable "fulltext_bucket" {
  description = "Bucket holding one gzip JSON file per patent."
  type        = string
  default     = "your-gcp-project-fulltext"
}

variable "perpatent_image" {
  description = "Container image of the per-patent build job."
  type        = string
  default     = "us-central1-docker.pkg.dev/your-gcp-project/jobs/perpatent:v3"
}

variable "labels" {
  description = "Labels applied to every resource."
  type        = map(string)
  default = {
    app   = "patent-agents"
    env   = "dev"
    owner = "your-name"
  }
}

variable "patents_api_image" {
  description = "Container image of the Patents API (deploy/patents_api/cloudbuild.yaml)."
  type        = string
  default     = "us-central1-docker.pkg.dev/your-gcp-project/services/patents-api:v1"
}

variable "patents_ui_image" {
  description = "Container image of the patents demo UI (deploy/patents_ui/cloudbuild.yaml)."
  type        = string
  default     = "us-central1-docker.pkg.dev/your-gcp-project/services/patents-ui:v1"
}
