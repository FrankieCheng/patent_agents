# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Data access: the lightweight BigQuery table, dry runs on Google's public table, and the per-patent files.

Clients are passed in, so tests can use small in-memory fakes and the service decides credentials.
"""

import gzip
import json
import time
from dataclasses import dataclass
from typing import Any, Protocol

from google.api_core.exceptions import NotFound
from google.cloud import bigquery

from src.patents_api.metrics import BigQueryUse, StorageUse

RAW_TABLE = "patents-public-data.patents.publications"
LOOKUP_COLUMNS = (
    "publication_number, family_id, country_code, kind_code, publication_date, title_en, title_zh, cpc_codes, assignees"
)
ABSTRACT_COLUMNS = "abstract_en, abstract_zh"
# The public table's columns that hold the same data (used only for the free dry-run comparison).
RAW_LOOKUP_COLUMNS = (
    "publication_number, family_id, country_code, kind_code, publication_date, "
    "title_localized, cpc, assignee_harmonized"
)
RAW_ABSTRACT_COLUMNS = "abstract_localized"
RAW_FULLTEXT_COLUMNS = "title_localized, abstract_localized, claims_localized, description_localized"


class BigQueryClient(Protocol):
    def query(self, query: str, job_config: Any = ...) -> Any: ...
    def get_table(self, table: str) -> Any: ...


class StorageClient(Protocol):
    def bucket(self, name: str) -> Any: ...


@dataclass(frozen=True)
class Config:
    project: str = "your-gcp-project"
    table: str = "your-gcp-project.patents_data.publications_meta"
    bucket: str = "your-gcp-project-fulltext"
    fulltext_prefix: str = "perpatent/US/"
    manifest_path: str = "manifest/perpatent_US.json"


class PatentStore:
    def __init__(self, bq: BigQueryClient, gcs: StorageClient, config: Config | None = None) -> None:
        self._bq = bq
        self._gcs = gcs
        self.config = config or Config()

    def lookup(
        self, numbers: list[str], include_abstract: bool, tool: str, use_cache: bool = True
    ) -> tuple[list[dict[str, Any]], BigQueryUse]:
        """Rows for the given numbers from the clustered lightweight table (block pruning keeps the bill small).

        No per-query bytes-billed cap is enforced here; cost is monitored via job labels instead. Job labels let
        INFORMATION_SCHEMA.JOBS group the bill by tool. use_cache=False skips BigQuery's 24 h result cache so the
        demo can show first-time cost and speed.
        """
        labels = {"app": "patents-api", "tool": tool, "abstract": str(include_abstract).lower()}
        started = time.perf_counter()
        config = _params(numbers, labels=labels, use_cache=use_cache)
        job = self._bq.query(self._lookup_sql(numbers, include_abstract), job_config=config)
        rows = [dict(r.items()) for r in job.result()]
        use = BigQueryUse(
            job_id=job.job_id,
            bytes_processed=int(job.total_bytes_processed or 0),
            bytes_billed=int(job.total_bytes_billed or 0),
            elapsed_ms=(time.perf_counter() - started) * 1000,
            cache_hit=bool(getattr(job, "cache_hit", False)),
            cache_skipped=not use_cache,
        )
        return rows, use

    def lookup_estimate(self, numbers: list[str], include_abstract: bool) -> int:
        """BigQuery's pre-run estimate (upper bound) for the same lookup on our table (dry run, free)."""
        job = self._bq.query(self._lookup_sql(numbers, include_abstract), job_config=_params(numbers, dry_run=True))
        return int(job.total_bytes_processed or 0)

    def _lookup_sql(self, numbers: list[str], include_abstract: bool) -> str:
        cols = LOOKUP_COLUMNS + (", " + ABSTRACT_COLUMNS if include_abstract else "")
        return f"SELECT {cols} FROM `{self.config.table}` WHERE publication_number IN UNNEST(@ids)"  # noqa: S608 - fixed columns/table; ids are a query parameter

    def raw_lookup_estimate(self, numbers: list[str], include_abstract: bool) -> int:
        """Bytes the same lookup would bill on the public table (dry run, free)."""
        cols = RAW_LOOKUP_COLUMNS + (", " + RAW_ABSTRACT_COLUMNS if include_abstract else "")
        return self._dry_run(cols, numbers)

    def raw_fulltext_estimate(self, number: str) -> int:
        """Bytes reading one patent's text from the public table would bill (dry run, free)."""
        return self._dry_run(RAW_FULLTEXT_COLUMNS, [number])

    def read_fulltext(self, number: str) -> tuple[dict[str, Any] | None, StorageUse]:
        """One patent's file (gzip JSON as stored). None when the file does not exist."""
        started = time.perf_counter()
        blob = self._gcs.bucket(self.config.bucket).blob(f"{self.config.fulltext_prefix}{number}.json.gz")
        try:
            data = blob.download_as_bytes(raw_download=True)
        except NotFound:
            return None, StorageUse(1, 0, 0, (time.perf_counter() - started) * 1000)
        raw = gzip.decompress(data)
        use = StorageUse(1, len(data), len(raw), (time.perf_counter() - started) * 1000)
        return json.loads(raw), use

    def table_info(self, table: str | None = None) -> dict[str, Any]:
        """Table size from BigQuery metadata (no query, no cost). Default: our lightweight table."""
        t = self._bq.get_table(table or self.config.table)
        props = getattr(t, "_properties", {}) or {}
        return {
            "rows": int(t.num_rows),
            "logical_bytes": int(t.num_bytes),
            "physical_bytes": int(props.get("numTotalPhysicalBytes") or 0),
        }

    def fulltext_manifest(self) -> tuple[dict[str, Any], StorageUse]:
        """Totals written from the build job's stats (objects, raw and gzip bytes)."""
        started = time.perf_counter()
        data = self._gcs.bucket(self.config.bucket).blob(self.config.manifest_path).download_as_bytes()
        return json.loads(data), StorageUse(1, len(data), len(data), (time.perf_counter() - started) * 1000)

    def _dry_run(self, columns: str, numbers: list[str]) -> int:
        sql = f"SELECT {columns} FROM `{RAW_TABLE}` WHERE publication_number IN UNNEST(@ids)"  # noqa: S608 - fixed columns/table; ids are a query parameter
        job = self._bq.query(sql, job_config=_params(numbers, dry_run=True))
        return int(job.total_bytes_processed or 0)


def _params(
    numbers: list[str], dry_run: bool = False, labels: dict[str, str] | None = None, use_cache: bool = True
) -> bigquery.QueryJobConfig:
    return bigquery.QueryJobConfig(
        dry_run=dry_run,
        use_query_cache=use_cache,
        labels=labels or {},
        query_parameters=[bigquery.ArrayQueryParameter("ids", "STRING", numbers)],
    )
