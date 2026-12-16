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

-- Lookup side tables, one row per publication, each sorted by its lookup key (D1, D6, D18, D21).
TRUNCATE TABLE `your-gcp-project.{build}.by_number`;
INSERT INTO `your-gcp-project.{build}.by_number` (bare_number, publication_number, kind_code, publication_date)
SELECT REGEXP_REPLACE(publication_number, r'-[^-]*$', ''), publication_number, kind_code, publication_date
FROM `your-gcp-project.{build}.publications_meta`;

TRUNCATE TABLE `your-gcp-project.{build}.by_application`;
INSERT INTO `your-gcp-project.{build}.by_application`
  (bare_application, application_number, publication_number, kind_code, publication_date, country_code, family_id)
SELECT REGEXP_REPLACE(application_number, r'-[^-]*$', ''), application_number, publication_number, kind_code,
  publication_date, country_code, family_id
FROM `your-gcp-project.{build}.publications_meta`
WHERE application_number IS NOT NULL;

TRUNCATE TABLE `your-gcp-project.{build}.by_serial`;
INSERT INTO `your-gcp-project.{build}.by_serial` (uspto_serial, publication_number, application_number)
SELECT uspto_serial, publication_number, application_number
FROM `your-gcp-project.{build}.publications_meta`
WHERE uspto_serial IS NOT NULL;

-- family members with each member's assignee as last published (case 2 owner context, case 3)
TRUNCATE TABLE `your-gcp-project.{build}.by_family`;
INSERT INTO `your-gcp-project.{build}.by_family`
  (family_id, publication_number, application_number, country_code, kind_code, publication_date, assignee_original,
   assignee_english)
SELECT family_id, publication_number, application_number, country_code, kind_code, publication_date,
  assignee_original.names, assignee_english.names
FROM `your-gcp-project.{build}.publications_meta`
WHERE family_id IS NOT NULL;
