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

-- Vector index status (coverage_percentage reaches 100 when the index is fully built).
SELECT index_name, index_status, coverage_percentage, total_logical_bytes, last_refresh_time
FROM `your-gcp-project.{build}.INFORMATION_SCHEMA.VECTOR_INDEXES`;
