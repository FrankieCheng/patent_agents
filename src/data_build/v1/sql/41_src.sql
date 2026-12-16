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

-- Working copy 1 of 3 (deleted at the end of the build): the columns of Google's publications table that the
-- build needs, cleaned once (schema rules 1-2: '' and '-1' -> NULL, date 0 -> NULL). Reading Google's big table
-- once here keeps every later step small. Full text is not read; only its language flags (has_desc / has_claims).
CREATE OR REPLACE TABLE `your-gcp-project.{build}._src`
CLUSTER BY publication_number
OPTIONS (expiration_timestamp = TIMESTAMP_ADD(CURRENT_TIMESTAMP(), INTERVAL 7 DAY))
AS
SELECT
  p.publication_number,
  NULLIF(p.application_number, '') AS application_number,
  REGEXP_REPLACE(NULLIF(p.application_number, ''), r'-[^-]*$', '') AS bare_application,
  p.country_code,
  p.kind_code,
  IF(p.family_id IN ('', '-1'), NULL, p.family_id) AS family_id,
  NULLIF(p.publication_date, 0) AS publication_date,
  NULLIF(p.filing_date, 0) AS filing_date,
  NULLIF(p.grant_date, 0) AS grant_date,
  NULLIF(p.priority_date, 0) AS priority_date,
  (SELECT t.text FROM UNNEST(p.title_localized) t WHERE t.language = 'en' LIMIT 1) AS title_en,
  (SELECT t.text FROM UNNEST(p.abstract_localized) t WHERE t.language = 'en' LIMIT 1) AS abstract_en,
  (SELECT t.text FROM UNNEST(p.title_localized) t WHERE t.language = 'zh' LIMIT 1) AS title_zh,
  (SELECT t.text FROM UNNEST(p.abstract_localized) t WHERE t.language = 'zh' LIMIT 1) AS abstract_zh,
  ARRAY(SELECT DISTINCT c.code FROM UNNEST(p.cpc) c WHERE c.code != '') AS cpc_codes,
  ARRAY(SELECT a FROM UNNEST(p.assignee) a WITH OFFSET o WHERE a != '' ORDER BY o) AS assignee_raw,
  ARRAY(SELECT AS STRUCT a.name, NULLIF(a.country_code, '') AS country
        FROM UNNEST(p.assignee_harmonized) a WITH OFFSET o WHERE a.name != '' ORDER BY o) AS assignee_harm,
  ARRAY(SELECT AS STRUCT i.name, NULLIF(i.country_code, '') AS country
        FROM UNNEST(p.inventor_harmonized) i WITH OFFSET o WHERE i.name != '' ORDER BY o) AS inventor_harm,
  ARRAY(SELECT i FROM UNNEST(p.inventor) i WITH OFFSET o WHERE i != '' ORDER BY o) AS inventor_raw,
  -- what this patent claims priority from; the self row (its own application) removed
  ARRAY(SELECT AS STRUCT c.application_number, NULLIF(c.filing_date, 0) AS filing_date
        FROM UNNEST(p.priority_claim) c WITH OFFSET o
        WHERE c.application_number != '' AND c.application_number != p.application_number ORDER BY o) AS priority_claims,
  -- US continuity parents (continuation, division, ...)
  ARRAY(SELECT AS STRUCT c.application_number, NULLIF(c.filing_date, 0) AS filing_date, NULLIF(c.type, '') AS type
        FROM UNNEST(p.parent) c WITH OFFSET o WHERE c.application_number != '' ORDER BY o) AS parents,
  ARRAY(SELECT AS STRUCT c.publication_number, NULLIF(c.application_number, '') AS application_number,
          NULLIF(c.type, '') AS type, NULLIF(c.category, '') AS category
        FROM UNNEST(p.citation) c WITH OFFSET o WHERE c.publication_number != '' ORDER BY o) AS pat_cit,
  ARRAY(SELECT c.npl_text FROM UNNEST(p.citation) c WITH OFFSET o WHERE c.npl_text != '' ORDER BY o) AS npl_cit,
  -- US text files hold the English description / claims (export of 21 Nov); only the language flag is read here
  p.country_code = 'US' AND EXISTS(SELECT 1 FROM UNNEST(p.description_localized) d WHERE d.language = 'en') AS has_desc,
  p.country_code = 'US' AND EXISTS(SELECT 1 FROM UNNEST(p.claims_localized) d WHERE d.language = 'en') AS has_claims
FROM `patents-public-data.patents.publications` p;
