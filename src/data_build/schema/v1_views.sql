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

-- Schema v1: views for direct BigQuery queries in BigQuery (the API does not use them).
-- The API reads the live build id from patents_data.build_log and queries `{build}.<table>` directly, so a switch is
-- one statement on build_log (rule 7). These views are replaced after each switch; they are not switched
-- atomically, so a direct query running during the replacement can mix builds (minutes, after a rebuild only).
-- They live in their own dataset, patents_data_live, so today's patents_data.publications_meta table (used by the
-- current app) is not touched. Clustering still prunes through a view (checked 2 Dec: same bytes billed on the
-- table and on a view over it, schema_measure2.json). VECTOR_SEARCH rejects views ("Logical views are not supported
-- yet", checked 2 Dec), so there is no embeddings view.
-- {build} = the live build dataset; {static} = patents_data_static.

CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.publications_meta` AS SELECT * FROM `your-gcp-project.{build}.publications_meta`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.publication_lists` AS SELECT * FROM `your-gcp-project.{build}.publication_lists`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.by_number` AS SELECT * FROM `your-gcp-project.{build}.by_number`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.by_application` AS SELECT * FROM `your-gcp-project.{build}.by_application`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.by_serial` AS SELECT * FROM `your-gcp-project.{build}.by_serial`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.by_family` AS SELECT * FROM `your-gcp-project.{build}.by_family`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.by_extended_family` AS SELECT * FROM `your-gcp-project.{build}.by_extended_family`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.cited_by_filing` AS SELECT * FROM `your-gcp-project.{build}.cited_by_filing`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.cited_by_family` AS SELECT * FROM `your-gcp-project.{build}.cited_by_family`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.claimed_by` AS SELECT * FROM `your-gcp-project.{build}.claimed_by`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.us_office_actions` AS SELECT * FROM `your-gcp-project.{build}.us_office_actions`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.us_examiner_citations` AS SELECT * FROM `your-gcp-project.{build}.us_examiner_citations`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.us_events` AS SELECT * FROM `your-gcp-project.{static}.us_events`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.event_codes` AS SELECT * FROM `your-gcp-project.{static}.event_codes`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.us_transfers` AS SELECT * FROM `your-gcp-project.{static}.us_transfers`;
-- Switch table, only when switched on:
-- CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.openalex_works` AS SELECT * FROM `your-gcp-project.{build}.openalex_works`;

-- Switch (run by the build after its checks pass): exactly one live row.
-- UPDATE `your-gcp-project.patents_data.build_log`
--   SET status = IF(build_id = '{build}', 'live', 'retired')
--   WHERE build_id = '{build}' OR status = 'live';
-- Roll back: the same statement with the previous build id. The first v1 build has no earlier v1 build to roll back
-- to; today's patents_data.publications_meta stays in place for the current app until the app is tested on v1
-- (v1 stores NULL where today's table has family_id '-1' and dates 0).
