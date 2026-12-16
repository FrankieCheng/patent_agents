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

-- Switch the API to this build (schema_v1.md rule 7): one statement on build_log; the old live row becomes retired.
-- Roll back: run again with the previous build id. Views for direct BigQuery queries are replaced by the next step.
UPDATE `your-gcp-project.patents_data.build_log`
SET status = IF(build_id = '{build}', 'live', 'retired')
WHERE build_id = '{build}' OR status = 'live';
