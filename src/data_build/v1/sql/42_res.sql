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

-- Working copy 2 of 3 (deleted at the end of the build): Google Patents research data - cited-by list (case 5),
-- similar list (case 6) and whether the patent has text (top terms exist; vector search skips patents without).
CREATE OR REPLACE TABLE `your-gcp-project.{build}._res`
CLUSTER BY publication_number
OPTIONS (expiration_timestamp = TIMESTAMP_ADD(CURRENT_TIMESTAMP(), INTERVAL 7 DAY))
AS
SELECT
  r.publication_number,
  ARRAY(SELECT AS STRUCT b.publication_number, NULLIF(b.type, '') AS type, NULLIF(b.category, '') AS category
        FROM UNNEST(r.cited_by) b WHERE b.publication_number != '') AS cited_by,
  ARRAY(SELECT s.publication_number FROM UNNEST(r.similar) s WITH OFFSET o
        WHERE s.publication_number != '' ORDER BY o) AS similar,
  ARRAY_LENGTH(r.top_terms) > 0 AS has_text
FROM `patents-public-data.google_patents_research.publications` r;
