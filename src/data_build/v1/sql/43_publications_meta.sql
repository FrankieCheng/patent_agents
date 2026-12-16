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

-- Entry table: one row per publication (schema v1). Fill rules applied at build time (D4):
--   family (D7): Google family, else the family of another publication of the same filing;
--   inventors (D4): this publication -> same filing (latest with names) -> family member (latest with names);
--   assignee (D20): as last published for this filing (latest publication of the filing with names); same filing only;
--   text (case 7, D14): this US publication's own text, else a US family member with that part (grant first, then
--     latest), per part (description, claims);
--   uspto_serial (D18): USPTO serial from us_events (via Google's PEDS publication number), else the serial inside
--     Google's US application number (US-YYYY + 8-digit serial).
TRUNCATE TABLE `your-gcp-project.{build}.publications_meta`;

INSERT INTO `your-gcp-project.{build}.publications_meta` (
  publication_number, application_number, uspto_serial, family_id, family_source, extended_family_id, country_code,
  kind_code, publication_date, filing_date, grant_date, priority_date, title_en, abstract_en, title_zh, abstract_zh,
  cpc_codes, assignees, has_text, priority_claims, us_parent, inventors, assignee_original, assignee_english,
  text_source, text_publication)
WITH s AS (
  SELECT s.*,
    IF(ARRAY_LENGTH(s.inventor_harm) > 0, s.inventor_harm,
       ARRAY(SELECT AS STRUCT n AS name, CAST(NULL AS STRING) AS country FROM UNNEST(s.inventor_raw) n)) AS inv
  FROM `your-gcp-project.{build}._src` s
),
fam_of_app AS (  -- D7
  SELECT application_number, MIN(family_id) AS family_id
  FROM s WHERE family_id IS NOT NULL AND application_number IS NOT NULL
  GROUP BY application_number
),
f AS (
  SELECT s.*,
    COALESCE(s.family_id, fa.family_id) AS family_filled,
    CASE WHEN s.family_id IS NOT NULL THEN 'google_family_id'
         WHEN fa.family_id IS NOT NULL THEN 'same_application' END AS family_source
  FROM s LEFT JOIN fam_of_app fa USING (application_number)
),
app AS (  -- per filing: latest publication holding each value
  SELECT application_number,
    ARRAY_AGG(IF(ARRAY_LENGTH(inv) > 0, STRUCT(publication_number AS pub, inv AS v), NULL) IGNORE NULLS
              ORDER BY publication_date DESC, publication_number DESC LIMIT 1)[SAFE_OFFSET(0)] AS inv,
    ARRAY_AGG(IF(ARRAY_LENGTH(assignee_raw) > 0, STRUCT(publication_number AS pub, assignee_raw AS v), NULL)
              IGNORE NULLS ORDER BY publication_date DESC, publication_number DESC LIMIT 1)[SAFE_OFFSET(0)] AS asg_o,
    ARRAY_AGG(IF(ARRAY_LENGTH(assignee_harm) > 0, STRUCT(publication_number AS pub, assignee_harm AS v), NULL)
              IGNORE NULLS ORDER BY publication_date DESC, publication_number DESC LIMIT 1)[SAFE_OFFSET(0)] AS asg_e
  FROM s WHERE application_number IS NOT NULL
  GROUP BY application_number
),
fam AS (  -- per family: latest publication with inventors; US publication with text, grant first
  SELECT family_filled AS family_id,
    ARRAY_AGG(IF(ARRAY_LENGTH(inv) > 0, STRUCT(publication_number AS pub, inv AS v), NULL) IGNORE NULLS
              ORDER BY publication_date DESC, publication_number DESC LIMIT 1)[SAFE_OFFSET(0)] AS inv,
    ARRAY_AGG(IF(has_desc, STRUCT(publication_number AS pub, application_number AS app), NULL) IGNORE NULLS
              ORDER BY STARTS_WITH(kind_code, 'B') DESC, publication_date DESC LIMIT 1)[SAFE_OFFSET(0)] AS desc_pub,
    ARRAY_AGG(IF(has_claims, STRUCT(publication_number AS pub, application_number AS app), NULL) IGNORE NULLS
              ORDER BY STARTS_WITH(kind_code, 'B') DESC, publication_date DESC LIMIT 1)[SAFE_OFFSET(0)] AS claims_pub
  FROM f WHERE family_filled IS NOT NULL
  GROUP BY family_filled
),
serial AS (
  SELECT application_number, MIN(uspto_serial) AS uspto_serial
  FROM `your-gcp-project.{static}.us_events` WHERE application_number IS NOT NULL
  GROUP BY application_number
)
SELECT
  f.publication_number,
  f.application_number,
  IF(f.country_code = 'US',
     COALESCE(se.uspto_serial, REGEXP_EXTRACT(f.application_number, r'^US-\d{4}(\d{8})-')), NULL) AS uspto_serial,
  f.family_filled,
  f.family_source,
  CAST(NULL AS STRING) AS extended_family_id,
  f.country_code, f.kind_code, f.publication_date, f.filing_date, f.grant_date, f.priority_date,
  f.title_en, f.abstract_en, f.title_zh, f.abstract_zh, f.cpc_codes,
  ARRAY(SELECT a.name FROM UNNEST(f.assignee_harm) a) AS assignees,
  r.has_text,
  f.priority_claims,
  IF(f.country_code = 'US', f.parents, []) AS us_parent,
  CASE
    WHEN ARRAY_LENGTH(f.inv) > 0 THEN STRUCT(f.inv AS names, 'this_publication' AS source, f.publication_number AS from_publication)
    WHEN a.inv IS NOT NULL THEN STRUCT(a.inv.v, 'same_application', a.inv.pub)
    WHEN fm.inv IS NOT NULL THEN STRUCT(fm.inv.v, 'family_member', fm.inv.pub)
    ELSE STRUCT([], CAST(NULL AS STRING), CAST(NULL AS STRING))
  END AS inventors,
  CASE
    WHEN a.asg_o IS NOT NULL THEN STRUCT(a.asg_o.v AS names,
           IF(a.asg_o.pub = f.publication_number, 'this_publication', 'same_application') AS source,
           a.asg_o.pub AS from_publication)
    WHEN ARRAY_LENGTH(f.assignee_raw) > 0 THEN STRUCT(f.assignee_raw, 'this_publication', f.publication_number)
    ELSE STRUCT([], CAST(NULL AS STRING), CAST(NULL AS STRING))
  END AS assignee_original,
  CASE
    WHEN a.asg_e IS NOT NULL THEN STRUCT(a.asg_e.v AS names,
           IF(a.asg_e.pub = f.publication_number, 'this_publication', 'same_application') AS source,
           a.asg_e.pub AS from_publication)
    WHEN ARRAY_LENGTH(f.assignee_harm) > 0 THEN STRUCT(f.assignee_harm, 'this_publication', f.publication_number)
    ELSE STRUCT([], CAST(NULL AS STRING), CAST(NULL AS STRING))
  END AS assignee_english,
  STRUCT(
    CASE WHEN f.has_desc THEN 'this_publication'
         WHEN fm.desc_pub IS NOT NULL AND fm.desc_pub.app = f.application_number THEN 'same_application'
         WHEN fm.desc_pub IS NOT NULL THEN 'family_member' END AS description,
    CASE WHEN f.has_claims THEN 'this_publication'
         WHEN fm.claims_pub IS NOT NULL AND fm.claims_pub.app = f.application_number THEN 'same_application'
         WHEN fm.claims_pub IS NOT NULL THEN 'family_member' END AS claims) AS text_source,
  STRUCT(
    IF(f.has_desc, f.publication_number, fm.desc_pub.pub) AS description,
    IF(f.has_claims, f.publication_number, fm.claims_pub.pub) AS claims) AS text_publication
FROM f
LEFT JOIN app a USING (application_number)
LEFT JOIN fam fm ON fm.family_id = f.family_filled
LEFT JOIN serial se ON se.application_number = f.application_number AND f.country_code = 'US'
LEFT JOIN `your-gcp-project.{build}._res` r ON r.publication_number = f.publication_number;
