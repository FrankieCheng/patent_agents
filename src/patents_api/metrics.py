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

"""The metrics block every answer carries: what it billed, what the raw public table would bill, what it read,
how big the answer is and how long it took."""

import gzip
import json
import time
from dataclasses import dataclass, field

from src.patents_api import pricing


@dataclass
class BigQueryUse:
    job_id: str
    bytes_processed: int
    bytes_billed: int
    elapsed_ms: float
    cache_hit: bool = False  # BigQuery answered from its 24 h result cache: nothing billed
    cache_skipped: bool = False  # the caller asked BigQuery not to use its result cache (first-time cost)


@dataclass
class RawTableComparison:
    """Dry run of the same request on patents-public-data.patents.publications (free)."""

    bytes_estimated: int


@dataclass
class StorageUse:
    objects_read: int
    gzip_bytes: int
    raw_bytes: int
    elapsed_ms: float


@dataclass
class Metrics:
    started: float = field(default_factory=time.perf_counter)
    bigquery: list[BigQueryUse] = field(default_factory=list)
    raw_table: RawTableComparison | None = None
    storage: StorageUse | None = None

    def to_dict(self, data: object) -> dict[str, object]:
        """Build the block; `data` is the answer payload whose size is reported."""
        billed = sum(b.bytes_billed for b in self.bigquery)
        out: dict[str, object] = {
            "bigquery": None,
            "raw_table_comparison": None,
            "storage": None,
            "response": _response_size(data),
            "timing_ms": {"total": round((time.perf_counter() - self.started) * 1000, 1)},
            "prices": pricing.price_sources(),
        }
        if self.bigquery:
            out["bigquery"] = {
                "job_ids": [b.job_id for b in self.bigquery],
                "bytes_processed": sum(b.bytes_processed for b in self.bigquery),
                "bytes_billed": billed,
                "cost_usd": round(pricing.bigquery_cost_usd(billed), 8),
                "cache_hit": any(b.cache_hit for b in self.bigquery),
                "cache_skipped": any(b.cache_skipped for b in self.bigquery),
            }
            out["timing_ms"]["bigquery"] = round(sum(b.elapsed_ms for b in self.bigquery), 1)  # type: ignore[index]
        if self.raw_table:
            raw = self.raw_table.bytes_estimated
            out["raw_table_comparison"] = {
                "table": "patents-public-data.patents.publications",
                "bytes_billed_estimate": raw,
                "cost_usd": round(pricing.bigquery_cost_usd(raw), 6),
                "times_more_than_this_answer": round(raw / billed) if billed else None,
                "how": "dry run of the same columns and filter (free)",
            }
        if self.storage:
            s = self.storage
            out["storage"] = {
                "objects_read": s.objects_read,
                "gzip_bytes": s.gzip_bytes,
                "raw_bytes": s.raw_bytes,
                "cost_usd": round(pricing.gcs_read_cost_usd(s.objects_read), 8),
            }
            out["timing_ms"]["storage"] = round(s.elapsed_ms, 1)  # type: ignore[index]
        return out


def _response_size(data: object) -> dict[str, object]:
    raw = json.dumps(data, ensure_ascii=False, default=str).encode()
    gz = len(gzip.compress(raw))
    return {
        "data_bytes_json": len(raw),
        "data_bytes_gzip": gz,
        "transfer_to_china_cost_usd": round(pricing.transfer_to_china_cost_usd(gz), 8),
    }
