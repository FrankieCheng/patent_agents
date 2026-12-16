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

-- Case 1 "applications claiming priority" (D2): one row per claim link, keyed by the claimed application without
-- its kind suffix (4.1% of matchable claims differ only in the suffix). Holds priority claims and US continuity
-- parents (continuation, division, ...), so the API reads one table. Claims from the same filing are dropped.
TRUNCATE TABLE `your-gcp-project.{build}.claimed_by`;

INSERT INTO `your-gcp-project.{build}.claimed_by`
  (bare_claimed_application, claimed_application, claiming_publication, claiming_application, claiming_filing_date,
   source, same_family)
WITH links AS (
  SELECT c.application_number AS claimed, s.publication_number AS claiming, s.application_number AS claiming_app,
    s.bare_application AS claiming_bare, s.filing_date, 'priority' AS source
  FROM `your-gcp-project.{build}._src` s, UNNEST(s.priority_claims) c
  UNION ALL
  SELECT c.application_number, s.publication_number, s.application_number, s.bare_application, s.filing_date,
    'us_continuity'
  FROM `your-gcp-project.{build}._src` s, UNNEST(s.parents) c
  WHERE s.country_code = 'US'
),
l AS (
  SELECT DISTINCT REGEXP_REPLACE(claimed, r'-[^-]*$', '') AS bare_claimed, claimed, claiming, claiming_app,
    filing_date, source
  FROM links
  WHERE REGEXP_REPLACE(claimed, r'-[^-]*$', '') != IFNULL(claiming_bare, '')
),
claimed_fams AS (
  SELECT bare_application, ARRAY_AGG(DISTINCT family_id IGNORE NULLS) AS fams
  FROM `your-gcp-project.{build}.by_application`
  GROUP BY bare_application
)
SELECT l.bare_claimed, l.claimed, l.claiming, l.claiming_app, l.filing_date, l.source,
  IFNULL(m.family_id IN UNNEST(cf.fams), FALSE) AS same_family
FROM l
LEFT JOIN claimed_fams cf ON cf.bare_application = l.bare_claimed
LEFT JOIN `your-gcp-project.{build}.publications_meta` m ON m.publication_number = l.claiming;
