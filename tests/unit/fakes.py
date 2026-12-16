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

"""Small in-memory stand-ins for the BigQuery and Cloud Storage clients (tests only)."""

import gzip
import json
from dataclasses import dataclass, field
from typing import Any

from google.api_core.exceptions import NotFound


class Row(dict):
    def items(self):  # the BigQuery Row API the store uses
        return super().items()


@dataclass
class FakeJob:
    rows: list[dict] = field(default_factory=list)
    bytes_billed: int = 0
    bytes_processed: int = 0
    job_id: str = "job-1"

    @property
    def total_bytes_billed(self) -> int:
        return self.bytes_billed

    @property
    def total_bytes_processed(self) -> int:
        return self.bytes_processed

    def result(self):
        return [Row(r) for r in self.rows]


@dataclass
class FakeTable:
    num_rows: int
    num_bytes: int
    _properties: dict


class FakeBigQuery:
    """Answers lookups from `patents`, dry runs with `raw_bytes`; records every query."""

    def __init__(
        self,
        patents: dict[str, dict],
        raw_bytes: int = 250_000_000_000,
        billed: int = 13_631_488,
        own_estimate: int = 24_564_451,
        fail: Exception | None = None,
    ):
        self.patents = patents
        self.raw_bytes = raw_bytes  # dry run on the public table
        self.own_estimate = own_estimate  # dry run on our lightweight table
        self.billed = billed
        self.fail = fail  # raised by real (non-dry-run) queries
        self.queries: list[tuple[str, Any]] = []

    def query(self, query: str, job_config: Any = None) -> FakeJob:
        self.queries.append((query, job_config))
        ids = job_config.query_parameters[0].values
        if job_config.dry_run:
            own = "publications_meta" in query
            return FakeJob(bytes_processed=self.own_estimate if own else self.raw_bytes)
        if self.fail:
            raise self.fail
        rows = [self.patents[i] for i in ids if i in self.patents]
        return FakeJob(rows=rows, bytes_billed=self.billed, bytes_processed=self.billed - 100)

    def get_table(self, table: str) -> FakeTable:
        return FakeTable(173_516_400, 189_488_848_256, {"numTotalPhysicalBytes": "60000000000"})


class FakeBlob:
    def __init__(self, store: dict[str, bytes], name: str):
        self._store, self.name = store, name

    def download_as_bytes(self, raw_download: bool = False) -> bytes:
        if self.name not in self._store:
            raise NotFound(self.name)
        return self._store[self.name]


class FakeBucket:
    def __init__(self, store: dict[str, bytes]):
        self._store = store

    def blob(self, name: str) -> FakeBlob:
        return FakeBlob(self._store, name)


class FakeStorage:
    def __init__(self, objects: dict[str, bytes] | None = None):
        self.objects = objects or {}
        self.reads: list[str] = []

    def bucket(self, name: str) -> FakeBucket:
        return FakeBucket(self.objects)


def gz_json(doc: dict) -> bytes:
    return gzip.compress(json.dumps(doc).encode())
