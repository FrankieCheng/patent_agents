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

"""The four tools. REST and MCP both call these, so both return the same data and the same metrics block."""

import functools
import json
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any, TypeVar

from src.patents_api import pricing, validate
from src.patents_api.metrics import Metrics, RawTableComparison
from src.patents_api.store import RAW_TABLE, PatentStore

# Download throughput benchmark measured from Singapore reading Cloud Storage in the US (20 Nov 2026).
# Represents a well-connected overseas benchmark (best case); mainland China routes were not measured.
MEASURED_MIB_PER_S = {"one_stream": 15.4, "parallel": 62.0}
NO_FULLTEXT_NON_US = (
    "Google's public patent table has claims and description for US patents only. "
    "Use lookup_patent(include_abstract=true) for the title and abstract."
)
NO_FULLTEXT_US = "No claims or description for this US patent in Google's public patent table."
log = logging.getLogger("patents_api")
F = TypeVar("F", bound=Callable[..., Any])


def logged(tool: str) -> Callable[[F], F]:
    """Log one ERROR line when a tool call fails (success lines come from _answer), then re-raise. BigQuery jobs that
    failed after billing still show in INFORMATION_SCHEMA.JOBS through their labels."""

    def wrap(fn: F) -> F:
        @functools.wraps(fn)
        def inner(*args: Any, **kwargs: Any) -> Any:
            try:
                return fn(*args, **kwargs)
            except Exception as exc:
                bad_input = isinstance(exc, validate.InvalidInput)
                severity = "WARNING" if bad_input else "ERROR"
                line = {"severity": severity, "message": "tool_call_failed", "tool": tool, "error": type(exc).__name__}
                log.log(logging.WARNING if bad_input else logging.ERROR, json.dumps(line))
                raise

        return inner  # type: ignore[return-value]

    return wrap


FACTS_SAMPLE = "US-10519146-B2"  # any number gives the same dry-run bill on the unclustered public table


class PatentService:
    def __init__(self, store: PatentStore) -> None:
        self._store = store

    @logged("lookup_patent")
    def lookup_patent(
        self, publication_number: str, include_abstract: bool = False, compare_raw: bool = True, use_cache: bool = True
    ) -> dict:
        """One patent's details from the lightweight table."""
        number = validate.publication_number(publication_number)
        rows, metrics = self._lookup([number], include_abstract, compare_raw, "lookup_patent", use_cache)
        data: dict[str, Any] = {"publication_number": number, "found": bool(rows), "patent": rows[0] if rows else None}
        return _answer("lookup_patent", {"patents": 1, "abstract": include_abstract}, data, metrics)

    @logged("lookup_patents")
    def lookup_patents(
        self,
        publication_numbers: list[str],
        include_abstract: bool = False,
        compare_raw: bool = True,
        use_cache: bool = True,
    ) -> dict:
        """Up to 100 patents in one query."""
        numbers = validate.publication_numbers(publication_numbers)
        rows, metrics = self._lookup(numbers, include_abstract, compare_raw, "lookup_patents", use_cache)
        found = {r["publication_number"] for r in rows}
        data = {"requested": len(numbers), "found": len(rows), "missing": [n for n in numbers if n not in found]}
        data["patents"] = rows  # type: ignore[assignment]
        return _answer("lookup_patents", {"patents": len(numbers), "abstract": include_abstract}, data, metrics)

    @logged("get_full_text")
    def get_full_text(
        self,
        publication_number: str,
        sections: list[str] | None = None,
        max_chars: int | None = None,
        compare_raw: bool = True,
    ) -> dict:
        """One patent's text from its file in Cloud Storage - no BigQuery job."""
        number = validate.publication_number(publication_number)
        wanted = validate.sections(sections)
        limit = validate.max_chars(max_chars)
        metrics = Metrics()
        with ThreadPoolExecutor(max_workers=2) as pool:
            raw = pool.submit(self._store.raw_fulltext_estimate, number) if compare_raw else None
            data = self._full_text_data(number, wanted, limit, metrics)
            if raw is not None:
                metrics.raw_table = RawTableComparison(raw.result())
        return _answer("get_full_text", {"patents": 1, "sections": wanted, "max_chars": limit}, data, metrics)

    def _full_text_data(self, number: str, wanted: list[str], limit: int, metrics: Metrics) -> dict[str, Any]:
        if not number.startswith("US-"):
            return {"publication_number": number, "found": False, "message": NO_FULLTEXT_NON_US}
        doc, metrics.storage = self._store.read_fulltext(number)
        if doc is None:
            return {"publication_number": number, "found": False, "message": NO_FULLTEXT_US}
        return {"publication_number": number, "found": True, "sections": _cut(doc, wanted, limit)}

    @logged("bulk_package_info")
    def bulk_package_info(self, scope: str = "both") -> dict:
        """Size and US -> China transfer cost / time of a bulk copy (sizes are real; nothing is exported)."""
        if scope not in ("lightweight_table", "full_text", "both"):
            raise validate.InvalidInput("scope must be lightweight_table, full_text or both")
        metrics = Metrics()
        parts: dict[str, Any] = {}
        if scope in ("lightweight_table", "both"):
            t = self._store.table_info()
            parts["lightweight_table"] = {
                **t,
                "package_bytes_estimate": t["physical_bytes"],
                "basis": (
                    "BigQuery compressed (physical) size; on a 10k US full-text sample (20 Nov) Parquet ZSTD came"
                    " within 2% of BigQuery's compressed size - not measured for this table"
                ),
            }
        if scope in ("full_text", "both"):
            m, metrics.storage = self._store.fulltext_manifest()
            parts["full_text"] = {**m, "package_bytes_estimate": m["gzip_bytes"], "basis": "measured gzip bytes"}
        total = sum(p["package_bytes_estimate"] for p in parts.values())
        data = {
            "scope": scope,
            "parts": parts,
            "total_package_bytes": total,
            "transfer_to_china_cost_usd_per_copy": round(pricing.transfer_to_china_cost_usd(total), 2),
            "download_hours_estimate": {
                k: round(pricing.transfer_hours(total, v), 1) for k, v in MEASURED_MIB_PER_S.items()
            },
            "throughput_note": "Measured from Singapore over a high-speed overseas link (best case); China not measured.",
            "repeat_note": "Paid again for each refresh copy.",
        }
        return _answer("bulk_package_info", {"scope": scope}, data, metrics)

    def data_facts(self) -> dict[str, Any]:
        """Sizes behind the demo (Google's public table, our lightweight table, the full-text files) with storage cost
        per month and the smallest lookup bill. Sizes from table metadata (free) and the build manifest (one Cloud
        Storage read); no query cost."""
        raw = self._store.table_info(RAW_TABLE)
        ours = self._store.table_info()
        # What ONE lookup bills on the public table (free dry runs; the bill is the same for any number).
        raw_lookup = self._store.raw_lookup_estimate([FACTS_SAMPLE], False)
        raw_lookup_abstract = self._store.raw_lookup_estimate([FACTS_SAMPLE], True)
        files, _ = self._store.fulltext_manifest()
        bq_price, gcs_price = pricing.BIGQUERY_ACTIVE_LOGICAL_STORAGE, pricing.GCS_STANDARD_STORAGE
        return {
            "public_table": {
                **raw,
                "table": RAW_TABLE,
                "note": "Google's public table; you pay per query, not for storage",
                "lookup_bytes": raw_lookup,
                "lookup_usd": round(pricing.bigquery_cost_usd(raw_lookup), 2),
                "lookup_with_abstract_bytes": raw_lookup_abstract,
                "lookup_with_abstract_usd": round(pricing.bigquery_cost_usd(raw_lookup_abstract), 2),
                "how": "free dry run of one lookup (same columns as our lookup)",
            },
            "lightweight_table": {
                **ours,
                "table": self._store.config.table,
                "storage_usd_per_month": round(pricing.storage_month_usd(ours["logical_bytes"], bq_price), 2),
            },
            "full_text_files": {  # a missing manifest key stays None ("not available"), never 0
                "objects": files.get("objects"),
                "gzip_bytes": files.get("gzip_bytes"),
                "storage_usd_per_month": (
                    round(pricing.storage_month_usd(files["gzip_bytes"], gcs_price), 2)
                    if files.get("gzip_bytes")
                    else None
                ),
            },
            "per_request": {
                "lookup_min_bytes": pricing.BIGQUERY_MIN_BILLED_BYTES,
                "lookup_min_usd": round(pricing.bigquery_cost_usd(pricing.BIGQUERY_MIN_BILLED_BYTES), 6),
                "file_read_usd": round(pricing.gcs_read_cost_usd(1), 8),
            },
            "prices": {
                "as_of": pricing.STORAGE_PRICES_AS_OF,
                "bigquery_storage": f"${bq_price.value_usd} {bq_price.unit}",
                "gcs_storage": f"${gcs_price.value_usd} {gcs_price.unit}",
                "bigquery_query": f"${pricing.BIGQUERY_ON_DEMAND.value_usd} {pricing.BIGQUERY_ON_DEMAND.unit}",
                "sources": [bq_price.source, gcs_price.source],
                "note": "List prices; free tiers not deducted. Cloud Run scales to zero: no cost when idle.",
            },
        }

    def _lookup(
        self, numbers: list[str], include_abstract: bool, compare_raw: bool, tool: str, use_cache: bool = True
    ) -> tuple[list[dict], Metrics]:
        metrics = Metrics()
        # The free dry run runs beside the real query so the comparison adds no waiting time.
        with ThreadPoolExecutor(max_workers=2) as pool:
            raw = pool.submit(self._store.raw_lookup_estimate, numbers, include_abstract) if compare_raw else None
            rows, use = self._store.lookup(numbers, include_abstract, tool, use_cache)
            metrics.bigquery.append(use)
            if raw is not None:
                metrics.raw_table = RawTableComparison(raw.result())
        return rows, metrics


def _cut(doc: dict[str, Any], wanted: list[str], limit: int) -> dict[str, Any]:
    out = {}
    for name in wanted:
        text = doc.get(name) or ""
        out[name] = {"text": text[:limit], "chars": len(text), "truncated": len(text) > limit}
    return out


def _answer(tool: str, request: dict[str, Any], data: dict[str, Any], metrics: Metrics) -> dict:
    """The answer every tool returns, plus one structured log line (Cloud Logging reads JSON lines) so the size
    and cost of real requests can be followed over time."""
    m = metrics.to_dict(data)
    bq: dict[str, Any] = m["bigquery"] or {}  # type: ignore[assignment]
    st: dict[str, Any] = m["storage"] or {}  # type: ignore[assignment]
    raw: dict[str, Any] = m["raw_table_comparison"] or {}  # type: ignore[assignment]
    resp: dict[str, Any] = m["response"]  # type: ignore[assignment]
    line = {
        "severity": "INFO",
        "message": "tool_call",
        "tool": tool,
        "request": request,
        "bigquery_job_ids": bq.get("job_ids", []),
        "bigquery_bytes_billed": bq.get("bytes_billed", 0),
        "bigquery_cost_usd": bq.get("cost_usd", 0),
        "bigquery_cache_hit": bq.get("cache_hit", False),
        "bigquery_cache_skipped": bq.get("cache_skipped", False),
        "raw_table_bytes_estimate": raw.get("bytes_billed_estimate"),
        "storage_objects_read": st.get("objects_read", 0),
        "response_bytes_json": resp.get("data_bytes_json"),
        "timing_ms": m["timing_ms"],
    }
    log.info(json.dumps(line))
    return {"data": data, "metrics": m}
