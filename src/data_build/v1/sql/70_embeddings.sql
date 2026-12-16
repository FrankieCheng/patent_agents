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

-- Switch: embeddings for vector search (case 6, D12). Google's 64-number embedding of each patent with text;
-- patents without text are left out (their embeddings are meaningless). Family / country / date are stored with each
-- vector so the vector index can filter inside the index.
CREATE TABLE IF NOT EXISTS `your-gcp-project.{build}.embeddings` (
  publication_number STRING NOT NULL,
  family_id STRING,
  country_code STRING,
  publication_date INT64,
  embedding ARRAY<FLOAT64> OPTIONS (description = 'Google embedding_v1, 64 numbers')
)
CLUSTER BY publication_number
OPTIONS (description = 'Embeddings of patents with text (switch)');

TRUNCATE TABLE `your-gcp-project.{build}.embeddings`;

INSERT INTO `your-gcp-project.{build}.embeddings` (publication_number, family_id, country_code, publication_date, embedding)
SELECT r.publication_number, m.family_id, m.country_code, m.publication_date, r.embedding_v1
FROM `patents-public-data.google_patents_research.publications` r
JOIN `your-gcp-project.{build}.publications_meta` m USING (publication_number)
WHERE ARRAY_LENGTH(r.embedding_v1) = 64 AND m.has_text;
