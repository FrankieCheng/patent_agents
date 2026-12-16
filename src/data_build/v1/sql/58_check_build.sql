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

-- Build checks (read only our tables): row counts, keys, fill coverage and link counts. Printed by the runner and
-- stored as JSON in build_log.checks by the next step.
SELECT
  (SELECT COUNT(*) FROM `your-gcp-project.{build}._src`) AS src_rows,
  (SELECT COUNT(*) FROM `your-gcp-project.{build}.publications_meta`) AS meta_rows,
  (SELECT COUNT(DISTINCT publication_number) FROM `your-gcp-project.{build}.publications_meta`) AS meta_distinct,
  (SELECT COUNT(*) FROM `your-gcp-project.{build}.publication_lists`) AS lists_rows,
  (SELECT COUNTIF(family_id IS NULL) FROM `your-gcp-project.{build}.publications_meta`) AS meta_no_family,
  (SELECT COUNTIF(family_source = 'same_application') FROM `your-gcp-project.{build}.publications_meta`) AS family_from_same_app,
  (SELECT COUNTIF(country_code = 'US') FROM `your-gcp-project.{build}.publications_meta`) AS us_pubs,
  (SELECT COUNTIF(country_code = 'US' AND uspto_serial IS NOT NULL) FROM `your-gcp-project.{build}.publications_meta`) AS us_with_serial,
  (SELECT COUNT(DISTINCT m.uspto_serial) FROM `your-gcp-project.{build}.publications_meta` m
   JOIN `your-gcp-project.{static}.us_events` e USING (uspto_serial)) AS serials_in_us_events,
  (SELECT TO_JSON_STRING(ARRAY_AGG(STRUCT(src, n))) FROM (
     SELECT IFNULL(inventors.source, 'none') AS src, COUNT(*) AS n
     FROM `your-gcp-project.{build}.publications_meta` GROUP BY 1)) AS inventor_sources,
  (SELECT TO_JSON_STRING(ARRAY_AGG(STRUCT(src, n))) FROM (
     SELECT IFNULL(assignee_original.source, 'none') AS src, COUNT(*) AS n
     FROM `your-gcp-project.{build}.publications_meta` GROUP BY 1)) AS assignee_sources,
  (SELECT TO_JSON_STRING(ARRAY_AGG(STRUCT(src, n))) FROM (
     SELECT IFNULL(text_source.description, 'none') AS src, COUNT(*) AS n
     FROM `your-gcp-project.{build}.publications_meta` GROUP BY 1)) AS description_sources,
  (SELECT TO_JSON_STRING(ARRAY_AGG(STRUCT(src, n))) FROM (
     SELECT IFNULL(patent_citations.source, 'none') AS src, COUNT(*) AS n
     FROM `your-gcp-project.{build}.publication_lists` GROUP BY 1)) AS citation_sources,
  (SELECT COUNT(*) FROM `your-gcp-project.{build}._links`) AS citing_links,
  (SELECT SUM(ARRAY_LENGTH(cited_by)) FROM `your-gcp-project.{build}.publication_lists`) AS cited_by_entries,
  (SELECT SUM((SELECT COUNTIF(c.doi IS NOT NULL) FROM UNNEST(npl_citations.items) c))
   FROM `your-gcp-project.{build}.publication_lists`) AS npl_with_doi,
  (SELECT SUM(ARRAY_LENGTH(npl_citations.items)) FROM `your-gcp-project.{build}.publication_lists`) AS npl_items,
  (SELECT COUNT(*) FROM `your-gcp-project.{build}.by_number`) AS by_number_rows,
  (SELECT COUNT(*) FROM `your-gcp-project.{build}.by_application`) AS by_application_rows,
  (SELECT COUNT(*) FROM `your-gcp-project.{build}.by_serial`) AS by_serial_rows,
  (SELECT COUNT(*) FROM `your-gcp-project.{build}.by_family`) AS by_family_rows,
  (SELECT COUNT(*) FROM `your-gcp-project.{build}.cited_by_filing`) AS cited_by_filing_rows,
  (SELECT COUNT(*) FROM `your-gcp-project.{build}.cited_by_family`) AS cited_by_family_rows,
  (SELECT COUNT(*) FROM `your-gcp-project.{build}.claimed_by`) AS claimed_by_rows,
  (SELECT COUNTIF(source = 'us_continuity') FROM `your-gcp-project.{build}.claimed_by`) AS claimed_by_us_continuity,
  (SELECT COUNT(*) FROM `your-gcp-project.{build}.us_office_actions`) AS office_action_rows,
  (SELECT COUNT(*) FROM `your-gcp-project.{build}.us_examiner_citations`) AS examiner_citation_rows,
  (SELECT COUNTIF(cited_publication IS NOT NULL) FROM `your-gcp-project.{build}.us_examiner_citations`) AS examiner_citations_mapped,
  (SELECT MAX(publication_date) FROM `your-gcp-project.{build}.publications_meta`) AS newest_publication_date;
