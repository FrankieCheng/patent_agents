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

-- Checks on us_transfers after the build (reads only our tables).
SELECT
  COUNT(*) AS transfers,
  COUNT(DISTINCT uspto_serial) AS applications,
  COUNTIF(recorded_date IS NULL) AS no_recorded_date,
  COUNTIF(ARRAY_LENGTH(assignees) = 0) AS no_assignee,
  COUNTIF(ARRAY_LENGTH(assignors) = 0) AS no_assignor,
  COUNTIF(conveyance IS NULL) AS no_conveyance,
  MIN(recorded_date) AS first_recorded,
  MAX(recorded_date) AS last_recorded,
  -- how many transfer rows link to an application in us_events
  COUNTIF(uspto_serial IN (SELECT uspto_serial FROM `your-gcp-project.{static}.us_events`)) AS in_us_events
FROM `your-gcp-project.{static}.us_transfers`;
