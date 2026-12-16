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

"""v1 data access: the live build, parameterised BigQuery queries on it, and the per-patent text files.

Rules (api_design.md section 8): read the live build_log row (cached 5 minutes) and query `<build>.<table>` directly;
every lookup filters on the table's clustering key with a query parameter; queries go through jobs.query
(`query_and_wait`, one request); jobs carry labels app / case / build. Clients are passed in, so tests use fakes.
"""

import datetime
import gzip
import json
import os
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Protocol

from google.api_core.exceptions import NotFound
from google.cloud import bigquery

PROJECT = "your-gcp-project"
CONTROL_DATASET = "patents_data"  # holds build_log (schema_v1.md rule 7)
TEXT_BUCKET = "your-gcp-project-fulltext"
TEXT_PREFIX = "perpatent/US/"
QUERY_TIMEOUT_S = 10.0  # api_design.md section 7
BUILD_CACHE_S = 300.0
MIN_BILLED_BYTES = 10 * 1024 * 1024  # BigQuery bills at least 10 MB per query on demand


class BuildMissing(RuntimeError):
    """No live build (and no override) - the service cannot answer."""


class BuildGone(RuntimeError):
    """A page token names a build whose dataset no longer exists (api_design.md section 5: 409 restart_paging)."""


@dataclass(frozen=True)
class BuildInfo:
    build_id: str
    static_dataset: str
    google_data_as_of: int | None
    office_actions_version: str | None
    examiner_citations_version: str | None
    openalex_version: str | None
    switches: dict[str, bool]
    vector_index_coverage: int | None
    status: str


@dataclass
class QueryUse:
    name: str
    job_id: str | None
    bytes_processed: int
    elapsed_ms: float


@dataclass
class Usage:
    """What one API answer used: BigQuery queries and text files read."""

    started: float = field(default_factory=time.perf_counter)
    queries: list[QueryUse] = field(default_factory=list)
    files_read: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def add(self, use: QueryUse) -> None:
        with self._lock:
            self.queries.append(use)

    def to_dict(self) -> dict[str, Any]:
        processed = sum(q.bytes_processed for q in self.queries)
        # A query that reads data bills at least 10 MB; one that reads nothing (served from BigQuery's result cache)
        # bills 0. The exact bill is in INFORMATION_SCHEMA.JOBS (job labels).
        billed_est = sum(max(q.bytes_processed, MIN_BILLED_BYTES) for q in self.queries if q.bytes_processed > 0)
        return {
            "bigquery": {
                "queries": len(self.queries),
                "served_from_cache": sum(1 for q in self.queries if q.bytes_processed == 0),
                "job_ids": [q.job_id for q in self.queries if q.job_id],
                "bytes_processed": processed,
                "bytes_billed_estimate": billed_est,
                "cost_usd_estimate": round(billed_est / 2**40 * 6.25, 6),
                "by_query": [
                    {"name": q.name, "bytes": q.bytes_processed, "ms": round(q.elapsed_ms)} for q in self.queries
                ],
            },
            "text_files_read": self.files_read,
            "timing_ms": round((time.perf_counter() - self.started) * 1000),
        }


class BigQueryClient(Protocol):
    # only the keywords Data passes; a bare **kwargs here does not match the real client's keyword-only signature
    def query_and_wait(
        self, query: str, *, job_config: Any = ..., location: str | None = ..., wait_timeout: Any = ...
    ) -> Any: ...


class StorageClient(Protocol):
    def bucket(self, name: str) -> Any: ...


def _param(name: str, value: Any) -> Any:
    if isinstance(value, bool):
        return bigquery.ScalarQueryParameter(name, "BOOL", value)
    if isinstance(value, int):
        return bigquery.ScalarQueryParameter(name, "INT64", value)
    if isinstance(value, list):
        return bigquery.ArrayQueryParameter(name, "STRING", value)
    return bigquery.ScalarQueryParameter(name, "STRING", value)


class Data:
    def __init__(
        self,
        bq: BigQueryClient,
        gcs: StorageClient | None = None,
        project: str = PROJECT,
        build_override: str | None = None,
        text_bucket: str | None = None,
    ) -> None:
        self._bq = bq
        self._gcs = gcs
        self.project = project
        self._text_bucket = text_bucket or os.environ.get("PATENTS_FULLTEXT_BUCKET") or TEXT_BUCKET
        self._override = build_override if build_override is not None else os.environ.get("PATENTS_BUILD_ID") or None
        self._build: BuildInfo | None = None
        self._build_at = 0.0
        self._lock = threading.Lock()

    # ---- build ----
    def build(self) -> BuildInfo:
        """The live build (cached 5 minutes). PATENTS_BUILD_ID pins a build for testing before the switch."""
        with self._lock:
            if self._build is not None and time.monotonic() - self._build_at < BUILD_CACHE_S:
                return self._build
        where = "build_id = @b" if self._override else "status = 'live'"
        params = {"b": self._override} if self._override else {}
        cols = (
            "build_id, static_dataset, google_data_as_of, CAST(office_actions_version AS STRING) AS oa, "
            "CAST(examiner_citations_version AS STRING) AS ec, CAST(openalex_version AS STRING) AS ox, switches, "
            "vector_index_coverage, status"
        )
        table = f"`{self.project}.{CONTROL_DATASET}.build_log`"
        sql = f"SELECT {cols} FROM {table} WHERE {where} ORDER BY finished_at DESC LIMIT 1"  # noqa: S608 - fixed text
        rows = self._run("build_log", sql, params, labels={"app": "patents-api", "case": "build_log"}, usage=None)
        if not rows:
            raise BuildMissing("no live build in build_log")
        r = rows[0]
        info = BuildInfo(
            build_id=r["build_id"],
            static_dataset=r["static_dataset"],
            google_data_as_of=r["google_data_as_of"],
            office_actions_version=r["oa"],
            examiner_citations_version=r["ec"],
            openalex_version=r["ox"],
            switches=json.loads(r["switches"] or "{}"),
            vector_index_coverage=r["vector_index_coverage"],
            status=r["status"],
        )
        with self._lock:
            self._build, self._build_at = info, time.monotonic()
        return info

    # ---- queries ----
    def query(
        self, name: str, sql: str, params: dict[str, Any], case: str, usage: Usage, build_id: str | None = None
    ) -> list[dict[str, Any]]:
        """Run one query on a build. `{b}` = the build dataset, `{s}` = the static dataset (fully qualified)."""
        info = self.build()
        bid = build_id or info.build_id
        text = sql.replace("{b}", f"`{self.project}.{bid}").replace("{s}", f"`{self.project}.{info.static_dataset}")
        labels = {"app": "patents-api", "case": case, "build": bid.lower()}
        try:
            return self._run(name, text, params, labels, usage)
        except NotFound as exc:
            if build_id and build_id != info.build_id:
                raise BuildGone(build_id) from exc
            raise

    def parallel(self, calls: dict[str, Callable[[], Any]]) -> dict[str, Any]:
        """Round-2 queries in parallel (2-3 tables cost about one lookup, measured)."""
        if not calls:
            return {}
        with ThreadPoolExecutor(max_workers=len(calls)) as pool:
            futures = {k: pool.submit(fn) for k, fn in calls.items()}
            return {k: f.result() for k, f in futures.items()}

    def _run(
        self, name: str, sql: str, params: dict[str, Any], labels: dict[str, str], usage: Usage | None
    ) -> list[dict[str, Any]]:
        config = bigquery.QueryJobConfig(labels=labels, query_parameters=[_param(k, v) for k, v in params.items()])
        started = time.perf_counter()
        it = self._bq.query_and_wait(sql, job_config=config, location="US", wait_timeout=QUERY_TIMEOUT_S)
        rows = [dict(r.items()) for r in it]
        if usage is not None:
            usage.add(
                QueryUse(
                    name=name,
                    job_id=getattr(it, "job_id", None),
                    bytes_processed=int(getattr(it, "total_bytes_processed", 0) or 0),
                    elapsed_ms=(time.perf_counter() - started) * 1000,
                )
            )
        return rows

    # ---- text files (case 7) ----
    def read_text(self, publication_number: str, usage: Usage) -> dict[str, Any] | None:
        """One US patent's text file (gzip JSON). None if it does not exist."""
        if self._gcs is None:
            return None
        blob = self._gcs.bucket(self._text_bucket).blob(f"{TEXT_PREFIX}{publication_number}.json.gz")
        with usage._lock:
            usage.files_read += 1
        try:
            data = blob.download_as_bytes(raw_download=True)
        except NotFound:
            return None
        return json.loads(gzip.decompress(data))


def iso_date(yyyymmdd: int | None) -> str | None:
    """20260924 -> '2026-09-24' (schema rule 2: the API returns dates as YYYY-MM-DD)."""
    if not yyyymmdd:
        return None
    s = str(yyyymmdd)
    try:
        return datetime.date(int(s[:4]), int(s[4:6]), int(s[6:8])).isoformat()
    except ValueError:
        return s
