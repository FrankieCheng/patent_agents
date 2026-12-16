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

-- US examination events, built once (design D19; source retired 14 Mar 2025).
-- Source: patents-public-data.uspto_peds. backfile_tmp = last full USPTO snapshot (2025-03-09);
-- backfile (2024-10-13) adds the applications missing from it (the "1900-1919" file).
-- One row per US application. Rows keyed by a PCT id (no 8-digit serial) are left out (schema rule 1).
TRUNCATE TABLE `your-gcp-project.{static}.us_events`;

INSERT INTO `your-gcp-project.{static}.us_events` (uspto_serial, application_number, status, events, peds_file)
WITH src AS (
  SELECT JSON_VALUE(applicationNumberText, '$.value') AS serial, 1 AS pref, 'backfile_tmp' AS peds_file,
    NULLIF(publication_number, '') AS publication_number,
    NULLIF(applicationStatusCategory, '') AS status_category, applicationStatusDate AS status_date,
    prosecutionHistoryData AS history
  FROM `patents-public-data.uspto_peds.backfile_tmp`
  UNION ALL
  SELECT JSON_VALUE(applicationNumberText, '$.value'), 2, 'backfile',
    NULLIF(publication_number, ''), NULLIF(applicationStatusCategory, ''), applicationStatusDate,
    prosecutionHistoryData
  FROM `patents-public-data.uspto_peds.backfile`
),
-- One row per serial: the newer snapshot wins; inside a snapshot, the latest status date.
one AS (
  SELECT * FROM src
  WHERE REGEXP_CONTAINS(serial, r'^\d{8}$')
  QUALIFY ROW_NUMBER() OVER (PARTITION BY serial ORDER BY pref, status_date DESC) = 1
),
-- Google's application number, via the publication number Google added to PEDS.
app AS (
  SELECT publication_number, ANY_VALUE(application_number) AS application_number
  FROM `patents-public-data.patents.publications`
  WHERE country_code = 'US'
  GROUP BY publication_number
)
SELECT
  one.serial,
  app.application_number,
  STRUCT(one.status_category AS category,
         SAFE_CAST(REPLACE(SUBSTR(one.status_date, 1, 10), '-', '') AS INT64) AS date) AS status,
  ARRAY(
    SELECT AS STRUCT
      SAFE_CAST(REPLACE(SUBSTR(JSON_VALUE(e, '$.eventDate'), 1, 10), '-', '') AS INT64) AS date,
      JSON_VALUE(e, '$.eventCode') AS code,
      JSON_VALUE(e, '$.eventDescriptionText') AS description
    FROM UNNEST(JSON_QUERY_ARRAY(one.history)) e WITH OFFSET o
    ORDER BY date, o
  ) AS events,
  one.peds_file
FROM one
LEFT JOIN app USING (publication_number);
