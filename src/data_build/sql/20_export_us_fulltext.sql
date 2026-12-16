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

-- Full build B: all US patents with full text -> gzip JSON lines in GCS (query is billed; the export itself is free).
EXPORT DATA OPTIONS (
  uri = 'gs://your-gcp-project-fulltext/export_full/us-*.json.gz',
  format = 'JSON',
  compression = 'GZIP',
  overwrite = true
) AS
SELECT
  publication_number,
  country_code,
  publication_date,
  (SELECT t.text FROM UNNEST(title_localized) t WHERE t.language = 'en' LIMIT 1) AS title,
  (SELECT t.text FROM UNNEST(abstract_localized) t WHERE t.language = 'en' LIMIT 1) AS abstract,
  (SELECT t.text FROM UNNEST(claims_localized) t WHERE t.language = 'en' LIMIT 1) AS claims,
  (SELECT t.text FROM UNNEST(description_localized) t WHERE t.language = 'en' LIMIT 1) AS description
FROM `patents-public-data.patents.publications`
WHERE country_code = 'US'
  AND (ARRAY_LENGTH(claims_localized) > 0 OR ARRAY_LENGTH(description_localized) > 0);
