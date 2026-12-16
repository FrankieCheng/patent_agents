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

-- Case 9 US office actions (D17): one row per letter, with the full text. Source updated 2026-01-08 (13.5M letters).
TRUNCATE TABLE `your-gcp-project.{build}.us_office_actions`;
INSERT INTO `your-gcp-project.{build}.us_office_actions`
  (uspto_serial, office_action_id, submission_date, doc_code, rejections, body_text)
SELECT
  LPAD(CAST(patentApplicationNumber AS STRING), 8, '0'),
  id,
  SAFE_CAST(REPLACE(SUBSTR(submissionDate, 1, 10), '-', '') AS INT64),
  NULLIF(legacyDocumentCodeIdentifier, ''),
  ARRAY(SELECT AS STRUCT NULLIF(r.type, '') AS type, NULLIF(r.label, '') AS label, NULLIF(r.paragraph, '') AS paragraph
        FROM UNNEST(rejections) r),
  bodyText
FROM `patents-public-data.uspto_office_actions_text.office_actions`
WHERE patentApplicationNumber IS NOT NULL;

-- Case 9 references cited by US examiners, with passages. Source updated 2026-05-21 (40.4M rows). The USPTO writes
-- the cited document as "CC NUMBER KIND"; it is turned into Google's form (US pre-grant: year + 6 digits) and kept
-- only when that publication exists in this build.
TRUNCATE TABLE `your-gcp-project.{build}.us_examiner_citations`;
INSERT INTO `your-gcp-project.{build}.us_examiner_citations`
  (uspto_serial, office_action_date, cited_document, cited_publication, passage, category, examiner_cited)
WITH c AS (
  SELECT
    LPAD(CAST(patentApplicationNumber AS STRING), 8, '0') AS serial,
    SAFE_CAST(REPLACE(SUBSTR(officeActionDate, 1, 10), '-', '') AS INT64) AS oa_date,
    NULLIF(TRIM(citedDocumentIdentifier), '') AS doc,
    SPLIT(TRIM(citedDocumentIdentifier), ' ') AS p,
    NULLIF(passageLocationText, '') AS passage,
    NULLIF(citationCategoryCode, '') AS category,
    examinerCitedReferenceIndicator AS examiner_cited
  FROM `patents-public-data.uspto_office_actions_citations.enriched_citations`
  WHERE patentApplicationNumber IS NOT NULL
),
k AS (
  SELECT c.*,
    IF(ARRAY_LENGTH(p) = 3,
       CONCAT(p[OFFSET(0)], '-',
              IF(p[OFFSET(0)] = 'US' AND REGEXP_CONTAINS(REPLACE(p[OFFSET(1)], ',', ''), r'^(19|20)\d{9}$'),
                 CONCAT(SUBSTR(REPLACE(p[OFFSET(1)], ',', ''), 1, 4), SUBSTR(REPLACE(p[OFFSET(1)], ',', ''), 6)),
                 REPLACE(p[OFFSET(1)], ',', '')),
              '-', p[OFFSET(2)]),
       NULL) AS candidate
  FROM c
)
SELECT k.serial, k.oa_date, k.doc, m.publication_number, k.passage, k.category, k.examiner_cited
FROM k
LEFT JOIN `your-gcp-project.{build}.publications_meta` m ON m.publication_number = k.candidate;
