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

-- patents_data_live: views on the live build for direct BigQuery queries (the API does not use them; schema v1_views.sql).
CREATE SCHEMA IF NOT EXISTS `your-gcp-project.patents_data_live`
OPTIONS (location = 'US', description = 'Patent data API v1: views on the live build, for direct queries');
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.publications_meta` AS SELECT * FROM `your-gcp-project.{build}.publications_meta`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.publication_lists` AS SELECT * FROM `your-gcp-project.{build}.publication_lists`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.by_number` AS SELECT * FROM `your-gcp-project.{build}.by_number`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.by_application` AS SELECT * FROM `your-gcp-project.{build}.by_application`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.by_serial` AS SELECT * FROM `your-gcp-project.{build}.by_serial`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.by_family` AS SELECT * FROM `your-gcp-project.{build}.by_family`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.by_extended_family` AS SELECT * FROM `your-gcp-project.{build}.by_extended_family`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.cited_by_filing` AS SELECT * FROM `your-gcp-project.{build}.cited_by_filing`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.cited_by_family` AS SELECT * FROM `your-gcp-project.{build}.cited_by_family`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.claimed_by` AS SELECT * FROM `your-gcp-project.{build}.claimed_by`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.us_office_actions` AS SELECT * FROM `your-gcp-project.{build}.us_office_actions`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.us_examiner_citations` AS SELECT * FROM `your-gcp-project.{build}.us_examiner_citations`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.us_events` AS SELECT * FROM `your-gcp-project.{static}.us_events`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.event_codes` AS SELECT * FROM `your-gcp-project.{static}.event_codes`;
CREATE OR REPLACE VIEW `your-gcp-project.patents_data_live.us_transfers` AS SELECT * FROM `your-gcp-project.{static}.us_transfers`;
