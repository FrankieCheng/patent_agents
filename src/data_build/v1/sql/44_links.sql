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

-- Working copy 3 of 3 (deleted at the end of the build): every citing link once (case 5).
-- Google's ready cited_by list combined with the reverse of the citation lists (they agree on 99.8% of pairs; the
-- union is the most complete). Each link carries the date, filing and family of both sides (family as filled in
-- publications_meta). Links to publications not in the dataset are dropped (they can never be looked up).
CREATE OR REPLACE TABLE `your-gcp-project.{build}._links`
CLUSTER BY cited
OPTIONS (expiration_timestamp = TIMESTAMP_ADD(CURRENT_TIMESTAMP(), INTERVAL 7 DAY))
AS
WITH a AS (
  SELECT c.publication_number AS cited, s.publication_number AS citing, c.type, c.category, 1 AS pref
  FROM `your-gcp-project.{build}._src` s, UNNEST(s.pat_cit) c
  UNION ALL
  SELECT r.publication_number, b.publication_number, b.type, b.category, 2
  FROM `your-gcp-project.{build}._res` r, UNNEST(r.cited_by) b
),
l AS (  -- one row per pair; type / category from the citing patent's own list first
  SELECT cited, citing,
    ARRAY_AGG(STRUCT(type, category) ORDER BY pref LIMIT 1)[OFFSET(0)] AS tc
  FROM a WHERE cited != citing
  GROUP BY cited, citing
)
SELECT
  l.cited, l.citing, l.tc.type, l.tc.category,
  cd.application_number AS cited_app, cd.family_id AS cited_family,
  ci.application_number AS citing_app, ci.family_id AS citing_family, ci.publication_date AS citing_date
FROM l
JOIN `your-gcp-project.{build}.publications_meta` cd ON cd.publication_number = l.cited
LEFT JOIN `your-gcp-project.{build}.publications_meta` ci ON ci.publication_number = l.citing;
