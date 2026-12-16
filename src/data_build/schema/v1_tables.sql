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

-- Schema v1: table definitions for the patent data API (frozen 2 Dec 2026).
-- Design: deliverables/2026-12-02_data_api_design/schema_v1.md (rules, field map, measurements).
-- {build} = one build's dataset, e.g. patents_data_b20261202 (rebuilt on each Google update).
-- {static} = patents_data_static: tables built once and shared by every build (US events, US transfers, event codes).
-- The API reads the live build id from patents_data.build_log and queries `{build}.<table>` directly (rule 7);
-- views (v1_views.sql) are for direct BigQuery queries only. Dates: INT64 YYYYMMDD, NULL = unknown; Google's ''
-- and '-1' are stored as NULL. uspto_serial: 8-digit zero-padded STRING (rule 1).
-- Labelled values follow rule 3: STRUCT<..., source STRING, from_publication STRING>.
-- These are definitions only; the build SQL fills them.

-- Entry table: one row per publication (existing columns kept for the current app; new columns added).
CREATE TABLE IF NOT EXISTS `your-gcp-project.{build}.publications_meta` (
  publication_number STRING NOT NULL OPTIONS (description = 'CC-NUMBER-KIND, e.g. CN-110997668-B'),
  application_number STRING OPTIONS (description = 'Google form, e.g. CN-201880047910-A'),
  uspto_serial STRING OPTIONS (description = 'USPTO serial for US publications, 8-digit zero-padded (D18); key of the us_* tables'),
  family_id STRING OPTIONS (description = 'simple family; NULL if unknown after the D7 fill'),
  family_source STRING OPTIONS (description = 'google_family_id / same_application'),
  extended_family_id STRING OPTIONS (description = 'extended family (option, D7 note): families linked by any shared priority'),
  country_code STRING,
  kind_code STRING,
  publication_date INT64,
  filing_date INT64,
  grant_date INT64,
  priority_date INT64,
  title_en STRING,
  abstract_en STRING,
  title_zh STRING,
  abstract_zh STRING,
  cpc_codes ARRAY<STRING>,
  assignees ARRAY<STRING> OPTIONS (description = 'legacy column for the current app'),
  has_text BOOL OPTIONS (description = 'patent has text (vector search skips patents without)'),
  priority_claims ARRAY<STRUCT<application_number STRING, filing_date INT64>>
    OPTIONS (description = 'case 1: what this patent claims priority from (self row removed); Google leaves type and category empty'),
  us_parent ARRAY<STRUCT<application_number STRING, filing_date INT64, type STRING>>
    OPTIONS (description = 'case 1: US continuity parents; type = continuation / division / continuation-in-part / ...'),
  inventors STRUCT<names ARRAY<STRUCT<name STRING, country STRING>>, source STRING, from_publication STRING>
    OPTIONS (description = 'case 2: filled this publication -> same application -> family member (D4)'),
  assignee_original STRUCT<names ARRAY<STRING>, source STRING, from_publication STRING>
    OPTIONS (description = 'case 2: assignee as last published, original language; same filing only (D20)'),
  assignee_english STRUCT<names ARRAY<STRUCT<name STRING, country STRING>>, source STRING, from_publication STRING>
    OPTIONS (description = 'case 2: assignee as last published, English; same filing only (D20)'),
  text_source STRUCT<description STRING, claims STRING>
    OPTIONS (description = 'case 7: this_publication / family_member, per part'),
  text_publication STRUCT<description STRING, claims STRING>
    OPTIONS (description = 'case 7: publication whose text file is served, per part; the file holds the text with its language and truncated flag')
)
CLUSTER BY publication_number
OPTIONS (description = 'Entry table, one row per publication');

-- List columns (option B, section 4A): one row per publication.
CREATE TABLE IF NOT EXISTS `your-gcp-project.{build}.publication_lists` (
  publication_number STRING NOT NULL,
  patent_citations STRUCT<items ARRAY<STRUCT<publication_number STRING, application_number STRING, type STRING,
                                             category STRING>>,
                          source STRING, from_publication STRING>
    OPTIONS (description = 'case 4: filled to the first non-empty level (D8)'),
  npl_citations STRUCT<items ARRAY<STRUCT<text STRING, doi STRING, doi_source STRING, match_score FLOAT64>>,
                       source STRING, from_publication STRING>
    OPTIONS (description = 'case 4: doi_source = in_citation_text / openalex_match (switch, D9) / no_match'),
  cited_by ARRAY<STRUCT<publication_number STRING, publication_date INT64, type STRING, category STRING,
                        same_family BOOL>>
    OPTIONS (description = 'case 5: patents citing this publication directly'),
  similar_google ARRAY<STRUCT<publication_number STRING, same_family BOOL>>
    OPTIONS (description = 'case 6: Google similar list')
)
CLUSTER BY publication_number
OPTIONS (description = 'List columns, one row per publication');

-- Input without a kind code (D21): one row per publication, keyed by country + number.
CREATE TABLE IF NOT EXISTS `your-gcp-project.{build}.by_number` (
  bare_number STRING NOT NULL OPTIONS (description = 'CC-NUMBER without kind, e.g. CN-110997668'),
  publication_number STRING NOT NULL,
  kind_code STRING,
  publication_date INT64
)
CLUSTER BY bare_number
OPTIONS (description = 'Number without kind code -> publications (default answer: latest)');

-- Filing lookup (D1, grain section 4B): one row per publication, keyed by the bare application number so ZL and
-- application inputs match without knowing Google's kind suffix.
CREATE TABLE IF NOT EXISTS `your-gcp-project.{build}.by_application` (
  bare_application STRING NOT NULL OPTIONS (description = 'country + number, no suffix, e.g. CN-201880047910'),
  application_number STRING NOT NULL OPTIONS (description = 'Google form with suffix, e.g. CN-201880047910-A'),
  publication_number STRING NOT NULL,
  kind_code STRING,
  publication_date INT64,
  country_code STRING,
  family_id STRING
)
CLUSTER BY bare_application
OPTIONS (description = 'Application number -> its publications');

-- US serial input (D18, M7): one row per US publication with a serial, e.g. input US 15/984,855.
CREATE TABLE IF NOT EXISTS `your-gcp-project.{build}.by_serial` (
  uspto_serial STRING NOT NULL OPTIONS (description = '8-digit zero-padded'),
  publication_number STRING NOT NULL,
  application_number STRING
)
CLUSTER BY uspto_serial
OPTIONS (description = 'USPTO serial -> US publications');

-- Extended family (option, M6): one row per publication.
CREATE TABLE IF NOT EXISTS `your-gcp-project.{build}.by_extended_family` (
  extended_family_id STRING NOT NULL,
  publication_number STRING NOT NULL,
  family_id STRING,
  country_code STRING,
  kind_code STRING,
  publication_date INT64
)
CLUSTER BY extended_family_id
OPTIONS (description = 'Extended family -> member publications (option)');

-- Family lookup (D6): one row per publication, with each member's assignee for the owner context (D20).
CREATE TABLE IF NOT EXISTS `your-gcp-project.{build}.by_family` (
  family_id STRING NOT NULL,
  publication_number STRING NOT NULL,
  application_number STRING,
  country_code STRING,
  kind_code STRING,
  publication_date INT64,
  assignee_original ARRAY<STRING>,
  assignee_english ARRAY<STRUCT<name STRING, country STRING>>
)
CLUSTER BY family_id
OPTIONS (description = 'Family -> member publications (cases 2, 3, 8)');

-- Case 5 filing-level cited-by (D10): one row per citing link.
CREATE TABLE IF NOT EXISTS `your-gcp-project.{build}.cited_by_filing` (
  application_number STRING NOT NULL,
  cited_publication STRING NOT NULL OPTIONS (description = 'the publication of this filing that is cited'),
  citing_publication STRING NOT NULL,
  citing_publication_date INT64,
  type STRING,
  category STRING
)
CLUSTER BY application_number
OPTIONS (description = 'Patents citing any publication of a filing');

-- Case 5 family-level cited-by (D10): one row per citing link, citations from inside the family removed.
CREATE TABLE IF NOT EXISTS `your-gcp-project.{build}.cited_by_family` (
  family_id STRING NOT NULL,
  cited_publication STRING NOT NULL OPTIONS (description = 'the family member that is cited'),
  citing_publication STRING NOT NULL,
  citing_publication_date INT64,
  type STRING,
  category STRING
)
CLUSTER BY family_id
OPTIONS (description = 'Patents citing any member of a family');

-- Case 1 reverse priority (D2): one row per claim link; also holds US continuity children (source us_continuity),
-- so publications_meta has no separate child column (no double counting).
CREATE TABLE IF NOT EXISTS `your-gcp-project.{build}.claimed_by` (
  bare_claimed_application STRING NOT NULL OPTIONS (description = 'claimed application without kind suffix; the lookup key (4.1% of matchable claims differ only in the suffix, validator check 2 Dec)'),
  claimed_application STRING NOT NULL OPTIONS (description = 'as written in the claim'),
  claiming_publication STRING NOT NULL,
  claiming_application STRING,
  claiming_filing_date INT64,
  source STRING OPTIONS (description = 'priority / us_continuity'),
  same_family BOOL
)
CLUSTER BY bare_claimed_application
OPTIONS (description = 'Application -> publications claiming priority from it');

-- US examination events (D19, built once): one row per US application.
CREATE TABLE IF NOT EXISTS `your-gcp-project.{static}.us_events` (
  uspto_serial STRING NOT NULL,
  application_number STRING OPTIONS (description = 'Google form'),
  status STRUCT<category STRING, date INT64> OPTIONS (description = 'current status at the snapshot'),
  events ARRAY<STRUCT<date INT64, code STRING, description STRING>>,
  peds_file STRING OPTIONS (description = 'USPTO bulk file the row came from (backfile_tmp / backfile)')
)
CLUSTER BY uspto_serial
OPTIONS (description = 'US prosecution events from uspto_peds, as of Mar 2025; PEDS rows keyed by a PCT id (no US serial) are left out');

-- US event code mapping (built once, edited by hand): legal / response / other.
CREATE TABLE IF NOT EXISTS `your-gcp-project.{static}.event_codes` (
  code STRING NOT NULL,
  description STRING OPTIONS (description = 'USPTO text'),
  plain_english STRING,
  category STRING OPTIONS (description = 'legal / response / bookkeeping / other; bookkeeping (term adjustment, entity status) is hidden by default'),
  legal_type STRING OPTIONS (description = 'for legal and bookkeeping codes: grant / expiry / maintenance_fee / abandonment / terminal_disclaimer / reexamination / reissue / certificate_of_correction / withdrawal / term_extension; bookkeeping: term_adjustment / entity_status')
)
OPTIONS (description = 'USPTO event code -> plain English and category');

-- US ownership changes (D20 owner context, built once): one row per recorded transfer.
CREATE TABLE IF NOT EXISTS `your-gcp-project.{static}.us_transfers` (
  uspto_serial STRING NOT NULL,
  recorded_date INT64,
  execution_date INT64,
  assignors ARRAY<STRING>,
  assignees ARRAY<STRING>,
  conveyance STRING OPTIONS (description = 'type of transfer as recorded')
)
CLUSTER BY uspto_serial
OPTIONS (description = 'US recorded transfers from uspto_oce_assignment (data about 2016)');

-- US office actions (D17 settled, section 4D): one row per letter.
CREATE TABLE IF NOT EXISTS `your-gcp-project.{build}.us_office_actions` (
  uspto_serial STRING NOT NULL,
  office_action_id STRING,
  submission_date INT64,
  doc_code STRING OPTIONS (description = 'USPTO document code, e.g. CTNF non-final, CTFR final'),
  rejections ARRAY<STRUCT<type STRING, label STRING, paragraph STRING>>,
  body_text STRING
)
CLUSTER BY uspto_serial
OPTIONS (description = 'US office action letters with full text');

-- US examiner citations: one row per citation. The source has no letter id; citations are tied to a letter by
-- (uspto_serial, office_action_date = submission_date), match rate in schema_v1.md section 4D.
CREATE TABLE IF NOT EXISTS `your-gcp-project.{build}.us_examiner_citations` (
  uspto_serial STRING NOT NULL,
  office_action_date INT64,
  cited_document STRING OPTIONS (description = 'as written by the USPTO'),
  cited_publication STRING OPTIONS (description = 'Google publication number when mapped'),
  passage STRING,
  category STRING,
  examiner_cited BOOL
)
CLUSTER BY uspto_serial
OPTIONS (description = 'References cited in US office actions, with passages');

-- Switch: OpenAlex slim table (case 4 DOI matching, build only).
CREATE TABLE IF NOT EXISTS `your-gcp-project.{build}.openalex_works` (
  doi STRING NOT NULL,
  title_norm STRING,
  journal_norm STRING,
  year INT64,
  volume STRING,
  first_page STRING,
  first_author_norm STRING
)
CLUSTER BY doi
OPTIONS (description = 'OpenAlex works, columns needed for DOI matching (switch)');

-- Switch: embeddings for vector search (case 6, D12 settled, section 4E).
CREATE TABLE IF NOT EXISTS `your-gcp-project.{build}.embeddings` (
  publication_number STRING NOT NULL,
  family_id STRING,
  country_code STRING,
  publication_date INT64,
  embedding ARRAY<FLOAT64> OPTIONS (description = 'Google embedding_v1, 64 numbers')
)
CLUSTER BY publication_number
OPTIONS (description = 'Embeddings of patents with text (switch)');
-- After loading: CREATE VECTOR INDEX embeddings_ivf ON `your-gcp-project.{build}.embeddings`(embedding)
--   STORING (family_id, country_code, publication_date)
--   OPTIONS (index_type = 'IVF', distance_type = 'DOT_PRODUCT');
-- Queries use options => '{"fraction_lists_to_search": 0.01}' and name this table (VECTOR_SEARCH rejects views).
-- DOT_PRODUCT distance is the negative dot product; the API returns score = -distance.

-- Build log (rules 5 and 7): one row per build. Exactly one row has status 'live'; a switch changes the old and new
-- rows in one statement. Source versions give every answer its as-of dates. DATE / TIMESTAMP here are log
-- metadata, not patent data (rule 2 covers patent data).
CREATE TABLE IF NOT EXISTS `your-gcp-project.patents_data.build_log` (
  build_id STRING NOT NULL OPTIONS (description = 'staging dataset name, e.g. patents_data_b20261202'),
  started_at TIMESTAMP,
  finished_at TIMESTAMP,
  status STRING OPTIONS (description = 'running / passed / failed / live / retired'),
  google_version DATE OPTIONS (description = 'publications last-modified date'),
  google_rows INT64,
  google_data_as_of INT64 OPTIONS (description = 'newest publication_date'),
  openalex_version DATE OPTIONS (description = 'manifest date; NULL if switch off'),
  office_actions_version DATE,
  examiner_citations_version DATE,
  peds_snapshot STRING OPTIONS (description = 'e.g. pairbulk-full-20250309'),
  research_version DATE OPTIONS (description = 'google_patents_research.publications last-modified date'),
  us_transfers_as_of STRING OPTIONS (description = 'e.g. 2016 (uspto_oce_assignment)'),
  static_dataset STRING OPTIONS (description = 'dataset of the built-once tables, e.g. patents_data_static'),
  switches STRING OPTIONS (description = 'JSON: {"openalex": true/false, "embeddings": true/false}'),
  vector_index_coverage INT64 OPTIONS (description = 'percent, from INFORMATION_SCHEMA.VECTOR_INDEXES'),
  checks STRING OPTIONS (description = 'JSON: row counts, sample lookups, serial match counts meta <-> us_* tables')
)
OPTIONS (description = 'One row per build');
