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

"""v1 data layer with a fake BigQuery client: live-build lookup and cache, placeholders, labels, usage, errors,
text-file reads. (Real BigQuery is covered by tests/integration/v1_live_check.py.)"""

import gzip
import json
from typing import Any

import pytest
from google.api_core.exceptions import NotFound

from src.patents_api.v1.data import BuildGone, BuildMissing, Data, Usage, iso_date

BUILD_ROW = {"build_id": "patents_data_b1", "static_dataset": "patents_data_static", "google_data_as_of": 20260924,
             "oa": "2026-01-08", "ec": "2026-05-21", "ox": None, "switches": '{"embeddings": true}',
             "vector_index_coverage": 100, "status": "live"}  # fmt: skip


class Rows(list):
    def __init__(self, rows: list, job_id: str = "job", processed: int = 0) -> None:
        super().__init__(rows)
        self.job_id = job_id
        self.total_bytes_processed = processed


class Row(dict):
    def items(self) -> Any:  # BigQuery Row.items()
        return super().items()


class FakeBQ:
    def __init__(self, fail_on: str | None = None) -> None:
        self.sql: list[tuple[str, dict, dict]] = []
        self.fail_on = fail_on

    def query_and_wait(self, query: str, **kwargs: Any) -> Rows:
        cfg = kwargs["job_config"]
        params = {p.name: getattr(p, "value", getattr(p, "values", None)) for p in cfg.query_parameters}
        self.sql.append((query, params, dict(cfg.labels)))
        if "build_log" in query:
            return Rows([Row(BUILD_ROW)], "jb", 1000)
        if self.fail_on and self.fail_on in query:
            raise NotFound("gone")
        return Rows([Row({"x": 1})], "j1", 12_000_000)


def test_build_is_read_once_and_cached() -> None:
    bq = FakeBQ()
    d = Data(bq, build_override="")
    info = d.build()
    d.build()
    assert info.build_id == "patents_data_b1" and info.switches == {"embeddings": True}
    assert sum("build_log" in s for s, _, _ in bq.sql) == 1
    assert "status = 'live'" in bq.sql[0][0]


def test_build_override_pins_build() -> None:
    bq = FakeBQ()
    Data(bq, build_override="patents_data_b1").build()
    assert bq.sql[0][1] == {"b": "patents_data_b1"}


def test_no_live_build() -> None:
    class Empty(FakeBQ):
        def query_and_wait(self, query: str, **kwargs: Any) -> Rows:
            return Rows([])

    with pytest.raises(BuildMissing):
        Data(Empty(), build_override="").build()


def test_query_fills_datasets_labels_and_usage() -> None:
    bq = FakeBQ()
    d, u = Data(bq, build_override=""), Usage()
    rows = d.query(
        "meta", "SELECT * FROM {b}.publications_meta` JOIN {s}.us_events`", {"p": "US-1-B2", "n": 5}, "timeline", u
    )
    sql, params, labels = bq.sql[-1]
    assert rows == [{"x": 1}]
    assert (
        "`your-gcp-project.patents_data_b1.publications_meta`" in sql
        and "`your-gcp-project.patents_data_static.us_events`" in sql
    )
    assert params == {"p": "US-1-B2", "n": 5}
    assert labels == {"app": "patents-api", "case": "timeline", "build": "patents_data_b1"}
    assert u.queries[0].job_id == "j1" and u.queries[0].bytes_processed == 12_000_000


def test_page_token_for_deleted_build_is_build_gone() -> None:
    d = Data(FakeBQ(fail_on="patents_data_b0"), build_override="")
    with pytest.raises(BuildGone):
        d.query("meta", "SELECT 1 FROM {b}.t`", {}, "family", Usage(), build_id="patents_data_b0")


def test_parallel_runs_all() -> None:
    d = Data(FakeBQ(), build_override="")
    assert d.parallel({"a": lambda: 1, "b": lambda: 2}) == {"a": 1, "b": 2}
    assert d.parallel({}) == {}


def test_read_text() -> None:
    doc = {"claims": "1. A widget."}

    class Blob:
        def __init__(self, name: str) -> None:
            self.name = name

        def download_as_bytes(self, raw_download: bool = False) -> bytes:
            if "missing" in self.name:
                raise NotFound("no file")
            return gzip.compress(json.dumps(doc).encode())

    class Bucket:
        def blob(self, name: str) -> Blob:
            return Blob(name)

    class GCS:
        def bucket(self, name: str) -> Bucket:
            return Bucket()

    d, u = Data(FakeBQ(), GCS(), build_override=""), Usage()
    assert d.read_text("US-1-B2", u) == doc
    assert d.read_text("US-missing-B2", u) is None
    assert u.files_read == 2
    assert Data(FakeBQ(), None, build_override="").read_text("US-1-B2", u) is None


def test_iso_date_bad_value_kept() -> None:
    assert iso_date(20261399) == "20261399"
