-- Copyright 2026 Google LLC
--
-- Licensed under the Apache License, Version 2.0 (the "License");
-- you may not use this file except in compliance with the License.
-- You may obtain a copy of the License at
--
--     http://www.apache.org/licenses/LICENSE-2.0
--
-- Unless required by applicable law or agreed to in writing, software
-- distributed under the License is distributed on an "AS IS" BASIS,
-- WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
-- See the License for the specific language governing permissions and
-- limitations under the License.

-- Grant the API's service account read access to this build and the static tables (operations_design.md refresh
-- step 6: grant before the switch). build_log in patents_data is already readable by it.
GRANT `roles/bigquery.dataViewer` ON SCHEMA `your-gcp-project.{build}`
TO "serviceAccount:patents-api@your-gcp-project.iam.gserviceaccount.com";
GRANT `roles/bigquery.dataViewer` ON SCHEMA `your-gcp-project.{static}`
TO "serviceAccount:patents-api@your-gcp-project.iam.gserviceaccount.com";
