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

from src.patents_api import pricing
from src.patents_api.metrics import BigQueryUse, Metrics, RawTableComparison, StorageUse


def test_empty_metrics_report_only_response_timing_and_prices():
    out = Metrics().to_dict({"a": 1})
    assert out["bigquery"] is None and out["raw_table_comparison"] is None and out["storage"] is None
    assert out["response"]["data_bytes_json"] == len(b'{"a": 1}')  # type: ignore[index]
    assert out["prices"]["as_of"] == pricing.AS_OF  # type: ignore[index]
    assert out["timing_ms"]["total"] >= 0  # type: ignore[index]


def test_bigquery_and_raw_table_comparison():
    m = Metrics()
    m.bigquery.append(BigQueryUse("job1", 11_000_000, 10_485_760, 400.0))
    m.raw_table = RawTableComparison(251_000_000_000)
    out = m.to_dict({})
    bq = out["bigquery"]
    assert bq["bytes_billed"] == 10_485_760  # type: ignore[index]
    assert bq["cost_usd"] == round(pricing.bigquery_cost_usd(10_485_760), 8)  # type: ignore[index]
    raw = out["raw_table_comparison"]
    assert raw["times_more_than_this_answer"] == round(251_000_000_000 / 10_485_760)  # type: ignore[index]
    assert out["timing_ms"]["bigquery"] == 400.0  # type: ignore[index]


def test_raw_comparison_without_billed_bytes_has_no_ratio():
    m = Metrics()
    m.raw_table = RawTableComparison(5)
    assert m.to_dict({})["raw_table_comparison"]["times_more_than_this_answer"] is None  # type: ignore[index]


def test_cache_hit_is_reported():
    m = Metrics()
    m.bigquery.append(BigQueryUse("job2", 0, 0, 300.0, cache_hit=True))
    bq = m.to_dict({})["bigquery"]
    assert bq["cache_hit"] is True and bq["bytes_billed"] == 0  # type: ignore[index]


def test_storage_block():
    m = Metrics()
    m.storage = StorageUse(1, 13_000, 70_000, 120.0)
    out = m.to_dict({})
    assert out["storage"] == {
        "objects_read": 1,
        "gzip_bytes": 13_000,
        "raw_bytes": 70_000,
        "cost_usd": round(pricing.gcs_read_cost_usd(1), 8),
    }
    assert out["timing_ms"]["storage"] == 120.0  # type: ignore[index]
