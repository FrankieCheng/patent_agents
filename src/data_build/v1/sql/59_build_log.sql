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

-- Build log row (schema rules 5 and 7): source versions for the as-of dates and the checks. Status 'passed'; the
-- switch to 'live' is a separate step (v1_views.sql) after the API is tested on this build.
DELETE FROM `your-gcp-project.patents_data.build_log` WHERE build_id = '{build}';

INSERT INTO `your-gcp-project.patents_data.build_log` (
  build_id, started_at, finished_at, status, google_version, google_rows, google_data_as_of, openalex_version,
  office_actions_version, examiner_citations_version, peds_snapshot, research_version, us_transfers_as_of,
  static_dataset, switches, vector_index_coverage, checks)
WITH v AS (
  SELECT
    (SELECT DATE(TIMESTAMP_MILLIS(last_modified_time)) FROM `patents-public-data.patents.__TABLES__`
     WHERE table_id = 'publications') AS google_version,
    (SELECT row_count FROM `patents-public-data.patents.__TABLES__` WHERE table_id = 'publications') AS google_rows,
    (SELECT DATE(TIMESTAMP_MILLIS(last_modified_time)) FROM `patents-public-data.google_patents_research.__TABLES__`
     WHERE table_id = 'publications') AS research_version,
    (SELECT DATE(TIMESTAMP_MILLIS(last_modified_time)) FROM `patents-public-data.uspto_office_actions_text.__TABLES__`
     WHERE table_id = 'office_actions') AS oa_version,
    (SELECT DATE(TIMESTAMP_MILLIS(last_modified_time))
     FROM `patents-public-data.uspto_office_actions_citations.__TABLES__`
     WHERE table_id = 'enriched_citations') AS cit_version,
    (SELECT MIN(creation_time) FROM `your-gcp-project.{build}.__TABLES__`) AS started_ms
)
SELECT
  '{build}',
  TIMESTAMP_MILLIS(v.started_ms),
  CURRENT_TIMESTAMP(),
  'passed',
  v.google_version,
  v.google_rows,
  (SELECT MAX(publication_date) FROM `your-gcp-project.{build}.publications_meta`),
  CAST(NULL AS DATE),
  v.oa_version,
  v.cit_version,
  'pairbulk-full-20250309',
  v.research_version,
  '2016',
  '{static}',
  '{"openalex": false, "embeddings": false}',
  CAST(NULL AS INT64),
  TO_JSON_STRING(STRUCT(
    (SELECT COUNT(*) FROM `your-gcp-project.{build}.publications_meta`) AS meta_rows,
    (SELECT COUNT(*) FROM `your-gcp-project.{build}.publication_lists`) AS lists_rows,
    (SELECT COUNT(*) FROM `your-gcp-project.{build}.by_application`) AS by_application_rows,
    (SELECT COUNT(*) FROM `your-gcp-project.{build}.by_family`) AS by_family_rows,
    (SELECT COUNT(*) FROM `your-gcp-project.{build}.cited_by_filing`) AS cited_by_filing_rows,
    (SELECT COUNT(*) FROM `your-gcp-project.{build}.cited_by_family`) AS cited_by_family_rows,
    (SELECT COUNT(*) FROM `your-gcp-project.{build}.claimed_by`) AS claimed_by_rows,
    (SELECT COUNT(*) FROM `your-gcp-project.{build}.us_office_actions`) AS office_action_rows,
    (SELECT COUNT(*) FROM `your-gcp-project.{build}.us_examiner_citations`) AS examiner_citation_rows,
    (SELECT COUNTIF(country_code = 'US' AND uspto_serial IS NOT NULL)
     FROM `your-gcp-project.{build}.publications_meta`) AS us_with_serial,
    (SELECT COUNT(DISTINCT m.uspto_serial) FROM `your-gcp-project.{build}.publications_meta` m
     JOIN `your-gcp-project.{static}.us_events` e USING (uspto_serial)) AS serials_in_us_events))
FROM v;
