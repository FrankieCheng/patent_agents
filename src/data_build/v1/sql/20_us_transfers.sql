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

-- US recorded ownership transfers, built once (design D20 owner context).
-- Source: patents-public-data.uspto_oce_assignment (USPTO assignment records, data to about 2016, loaded 2017-10-12).
-- One row per recorded transfer (reel/frame id) per US application. Checked 2 Dec: every US application number in
-- documentid is 8 digits.
TRUNCATE TABLE `your-gcp-project.{static}.us_transfers`;

INSERT INTO `your-gcp-project.{static}.us_transfers`
  (uspto_serial, recorded_date, execution_date, assignors, assignees, conveyance)
WITH docs AS (
  -- one recorded transfer can list many applications; one application can appear twice in a record
  SELECT DISTINCT rf_id, appno_doc_num AS serial
  FROM `patents-public-data.uspto_oce_assignment.documentid`
  WHERE appno_country = 'US' AND REGEXP_CONTAINS(appno_doc_num, r'^\d{8}$')
),
from_side AS (
  SELECT rf_id,
    ARRAY_AGG(DISTINCT or_name IGNORE NULLS ORDER BY or_name) AS assignors,
    -- signing date: the earliest one when several assignors signed
    MIN(SAFE_CAST(REPLACE(SUBSTR(exec_dt, 1, 10), '-', '') AS INT64)) AS execution_date
  FROM `patents-public-data.uspto_oce_assignment.assignor`
  GROUP BY rf_id
),
to_side AS (
  SELECT rf_id, ARRAY_AGG(DISTINCT ee_name IGNORE NULLS ORDER BY ee_name) AS assignees
  FROM `patents-public-data.uspto_oce_assignment.assignee`
  GROUP BY rf_id
)
SELECT
  docs.serial,
  SAFE_CAST(REPLACE(SUBSTR(a.record_dt, 1, 10), '-', '') AS INT64),
  f.execution_date,
  IFNULL(f.assignors, []),
  IFNULL(t.assignees, []),
  NULLIF(TRIM(a.convey_text), '')
FROM docs
JOIN `patents-public-data.uspto_oce_assignment.assignment` a USING (rf_id)
LEFT JOIN from_side f USING (rf_id)
LEFT JOIN to_side t USING (rf_id);
