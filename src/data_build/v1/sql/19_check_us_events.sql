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

-- Checks on us_events after the build (reads only our table).
-- Expected (source note): about 15.1M applications minus the PCT-keyed rows; 58,417 or fewer from backfile.
SELECT
  COUNT(*) AS applications,
  COUNT(DISTINCT uspto_serial) AS distinct_serials,
  COUNTIF(peds_file = 'backfile_tmp') AS from_backfile_tmp,
  COUNTIF(peds_file = 'backfile') AS from_backfile,
  COUNTIF(application_number IS NOT NULL) AS with_google_application,
  COUNTIF(ARRAY_LENGTH(events) = 0) AS no_events,
  SUM(ARRAY_LENGTH(events)) AS events,
  SUM((SELECT COUNTIF(e.date IS NULL) FROM UNNEST(events) e)) AS events_without_date,
  SUM((SELECT COUNTIF(e.code IS NULL) FROM UNNEST(events) e)) AS events_without_code,
  COUNTIF(status.category IS NULL) AS no_status,
  MAX((SELECT MAX(e.date) FROM UNNEST(events) e)) AS latest_event
FROM `your-gcp-project.{static}.us_events`;
