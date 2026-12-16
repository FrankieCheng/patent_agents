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

-- List columns, one row per publication (cases 4, 5, 6).
--   patent / non-patent citations (D8): this publication's own list; if empty, the list of one other publication of
--     the same filing (the one with the longest list); if still empty, one family member's list. Labelled.
--   DOIs: only those written in the citation text here (doi_source in_citation_text); OpenAlex matching is a switch
--     step that updates this table later. Without a match doi and doi_source stay NULL.
--   cited_by (case 5, direct): every patent citing this publication, newest first.
--   similar_google (case 6): Google's similar list in Google's order, family members marked.
TRUNCATE TABLE `your-gcp-project.{build}.publication_lists`;

INSERT INTO `your-gcp-project.{build}.publication_lists`
  (publication_number, patent_citations, npl_citations, cited_by, similar_google)
WITH s AS (
  SELECT s.publication_number, s.application_number, m.family_id, s.publication_date, s.pat_cit, s.npl_cit
  FROM `your-gcp-project.{build}._src` s
  JOIN `your-gcp-project.{build}.publications_meta` m USING (publication_number)
),
app_best AS (
  SELECT application_number,
    ARRAY_AGG(IF(ARRAY_LENGTH(pat_cit) > 0, STRUCT(publication_number AS pub, pat_cit AS v), NULL) IGNORE NULLS
              ORDER BY ARRAY_LENGTH(pat_cit) DESC, publication_date DESC LIMIT 1)[SAFE_OFFSET(0)] AS pat,
    ARRAY_AGG(IF(ARRAY_LENGTH(npl_cit) > 0, STRUCT(publication_number AS pub, npl_cit AS v), NULL) IGNORE NULLS
              ORDER BY ARRAY_LENGTH(npl_cit) DESC, publication_date DESC LIMIT 1)[SAFE_OFFSET(0)] AS npl
  FROM s WHERE application_number IS NOT NULL
  GROUP BY application_number
),
fam_best AS (
  SELECT family_id,
    ARRAY_AGG(IF(ARRAY_LENGTH(pat_cit) > 0, STRUCT(publication_number AS pub, pat_cit AS v), NULL) IGNORE NULLS
              ORDER BY ARRAY_LENGTH(pat_cit) DESC, publication_date DESC LIMIT 1)[SAFE_OFFSET(0)] AS pat,
    ARRAY_AGG(IF(ARRAY_LENGTH(npl_cit) > 0, STRUCT(publication_number AS pub, npl_cit AS v), NULL) IGNORE NULLS
              ORDER BY ARRAY_LENGTH(npl_cit) DESC, publication_date DESC LIMIT 1)[SAFE_OFFSET(0)] AS npl
  FROM s WHERE family_id IS NOT NULL
  GROUP BY family_id
),
cb AS (
  SELECT cited AS publication_number,
    ARRAY_AGG(STRUCT(citing AS publication_number, citing_date AS publication_date, type, category,
                     IFNULL(citing_family = cited_family, FALSE) AS same_family)
              ORDER BY citing_date DESC, citing) AS cited_by
  FROM `your-gcp-project.{build}._links`
  GROUP BY cited
),
sim AS (
  SELECT r.publication_number,
    ARRAY_AGG(STRUCT(x AS publication_number, IFNULL(mx.family_id = mr.family_id, FALSE) AS same_family) ORDER BY o)
      AS similar_google
  FROM `your-gcp-project.{build}._res` r
  CROSS JOIN UNNEST(r.similar) x WITH OFFSET o
  LEFT JOIN `your-gcp-project.{build}.publications_meta` mx ON mx.publication_number = x
  LEFT JOIN `your-gcp-project.{build}.publications_meta` mr ON mr.publication_number = r.publication_number
  GROUP BY r.publication_number
),
pick AS (
  SELECT s.publication_number,
    CASE WHEN ARRAY_LENGTH(s.pat_cit) > 0 THEN STRUCT(s.pat_cit AS v, 'this_publication' AS source, s.publication_number AS pub)
         WHEN ab.pat IS NOT NULL THEN STRUCT(ab.pat.v, 'same_application', ab.pat.pub)
         WHEN fb.pat IS NOT NULL THEN STRUCT(fb.pat.v, 'family_member', fb.pat.pub)
    END AS pat,
    CASE WHEN ARRAY_LENGTH(s.npl_cit) > 0 THEN STRUCT(s.npl_cit AS v, 'this_publication' AS source, s.publication_number AS pub)
         WHEN ab.npl IS NOT NULL THEN STRUCT(ab.npl.v, 'same_application', ab.npl.pub)
         WHEN fb.npl IS NOT NULL THEN STRUCT(fb.npl.v, 'family_member', fb.npl.pub)
    END AS npl
  FROM s
  LEFT JOIN app_best ab USING (application_number)
  LEFT JOIN fam_best fb USING (family_id)
)
SELECT
  p.publication_number,
  STRUCT(IFNULL(p.pat.v, []) AS items, p.pat.source AS source, p.pat.pub AS from_publication) AS patent_citations,
  STRUCT(
    ARRAY(SELECT AS STRUCT t AS text,
            -- DOI written in the text: 10.<4-9 digits>/<suffix>, trailing punctuation removed, lower case
            LOWER(RTRIM(REGEXP_EXTRACT(t, r'(10\.\d{4,9}/[^\s"<>]+)'), '.,;:)]}')) AS doi,
            IF(REGEXP_CONTAINS(t, r'10\.\d{4,9}/[^\s"<>]+'), 'in_citation_text', CAST(NULL AS STRING)) AS doi_source,
            CAST(NULL AS FLOAT64) AS match_score
          FROM UNNEST(IFNULL(p.npl.v, [])) t WITH OFFSET o ORDER BY o) AS items,
    p.npl.source AS source, p.npl.pub AS from_publication) AS npl_citations,
  IFNULL(cb.cited_by, []) AS cited_by,
  IFNULL(sim.similar_google, []) AS similar_google
FROM pick p
LEFT JOIN cb USING (publication_number)
LEFT JOIN sim USING (publication_number);
