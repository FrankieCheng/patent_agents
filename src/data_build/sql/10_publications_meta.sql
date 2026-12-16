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

-- Full build A: lightweight table in the target project (same as the 20 Nov build + Chinese title/abstract).
CREATE OR REPLACE TABLE `your-gcp-project.patents_data.publications_meta`
CLUSTER BY publication_number
OPTIONS (description = 'Details of patents-public-data.patents.publications (source updated 2026-09-23), sorted by publication_number; built 21 Nov 2026')
AS SELECT publication_number, application_number, family_id, country_code, kind_code,
  publication_date, filing_date, grant_date, priority_date,
  (SELECT t.text FROM UNNEST(title_localized) t WHERE t.language = 'en' LIMIT 1) AS title_en,
  (SELECT t.text FROM UNNEST(abstract_localized) t WHERE t.language = 'en' LIMIT 1) AS abstract_en,
  (SELECT t.text FROM UNNEST(title_localized) t WHERE t.language = 'zh' LIMIT 1) AS title_zh,
  (SELECT t.text FROM UNNEST(abstract_localized) t WHERE t.language = 'zh' LIMIT 1) AS abstract_zh,
  ARRAY(SELECT DISTINCT c.code FROM UNNEST(cpc) c) AS cpc_codes,
  ARRAY(SELECT a.name FROM UNNEST(assignee_harmonized) a) AS assignees
FROM `patents-public-data.patents.publications`;
