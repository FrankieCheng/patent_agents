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

-- Turn the vector-search switch on for this build once its index covers 100% (check_vector_index). Without full
-- coverage BigQuery would fall back to a brute-force scan (about 90 GB, $0.56 per call), so the API only runs vector
-- search when this switch is on.
UPDATE `your-gcp-project.patents_data.build_log`
SET switches = TO_JSON_STRING(JSON_SET(PARSE_JSON(switches), '$.embeddings', TRUE)),
    vector_index_coverage = (
      SELECT coverage_percentage FROM `your-gcp-project.{build}.INFORMATION_SCHEMA.VECTOR_INDEXES`
      WHERE index_name = 'embeddings_ivf')
WHERE build_id = '{build}'
  AND (SELECT coverage_percentage FROM `your-gcp-project.{build}.INFORMATION_SCHEMA.VECTOR_INDEXES`
       WHERE index_name = 'embeddings_ivf') = 100;
