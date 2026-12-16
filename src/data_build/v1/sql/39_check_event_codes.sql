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

-- Checks on event_codes after loading: counts per category, and how many US events each category covers.
WITH ev AS (
  SELECT e.code, COUNT(*) AS n
  FROM `your-gcp-project.{static}.us_events`, UNNEST(events) e
  GROUP BY e.code
)
SELECT IFNULL(c.category, '(code not in list)') AS category, COUNT(*) AS codes, SUM(ev.n) AS events
FROM ev LEFT JOIN `your-gcp-project.{static}.event_codes` c USING (code)
GROUP BY category ORDER BY events DESC;
