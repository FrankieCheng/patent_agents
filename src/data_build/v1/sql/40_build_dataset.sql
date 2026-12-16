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

-- Build dataset (one per Google update), US region. Tables are defined from schema/v1_tables.sql by the next step.
CREATE SCHEMA IF NOT EXISTS `your-gcp-project.{build}`
OPTIONS (location = 'US', description = 'Patent data API v1: one build from Google Patents Public Data');
