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

-- Vector index on the embeddings (D12, schema_v1.md section 4E): IVF, dot product, storing family / country / date.
-- BigQuery builds it in the background; coverage is read from INFORMATION_SCHEMA.VECTOR_INDEXES (next step).
-- Queries use options => '{"fraction_lists_to_search": 0.01}' (recall@25 median 1.00, min 0.84, measured 2 Dec).
CREATE VECTOR INDEX IF NOT EXISTS embeddings_ivf
ON `your-gcp-project.{build}.embeddings`(embedding)
STORING (family_id, country_code, publication_date)
OPTIONS (index_type = 'IVF', distance_type = 'DOT_PRODUCT');
