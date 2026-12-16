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

-- Case 5 grouped cited-by lists (D10), one row per citing link, stored once per filing / family.
-- Filing: patents citing any publication of the filing, citations from the same filing removed.
TRUNCATE TABLE `your-gcp-project.{build}.cited_by_filing`;
INSERT INTO `your-gcp-project.{build}.cited_by_filing`
  (application_number, cited_publication, citing_publication, citing_publication_date, type, category)
SELECT cited_app, cited, citing, citing_date, type, category
FROM `your-gcp-project.{build}._links`
WHERE cited_app IS NOT NULL AND (citing_app IS NULL OR citing_app != cited_app);

-- Family: patents citing any member of the family, citations from inside the family removed.
TRUNCATE TABLE `your-gcp-project.{build}.cited_by_family`;
INSERT INTO `your-gcp-project.{build}.cited_by_family`
  (family_id, cited_publication, citing_publication, citing_publication_date, type, category)
SELECT cited_family, cited, citing, citing_date, type, category
FROM `your-gcp-project.{build}._links`
WHERE cited_family IS NOT NULL AND (citing_family IS NULL OR citing_family != cited_family);
