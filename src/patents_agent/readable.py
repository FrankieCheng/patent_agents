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

"""Adds ready-written sizes to each tool result before the model sees it, so the agent copies "98.6 MB" instead of
doing byte arithmetic (the 22 Nov re-run wrote GiB values labelled GB in 3 of 9 answers). Decimal units only:
1 KB = 10^3, 1 MB = 10^6, 1 GB = 10^9 bytes. The tool's own numbers are left unchanged."""

from typing import Any


def size_text(num_bytes: float) -> str:
    if num_bytes < 1e3:
        return f"{int(num_bytes)} bytes"
    for unit, factor in (("KB", 1e3), ("MB", 1e6), ("GB", 1e9)):
        if num_bytes < factor * 1e3 or unit == "GB":
            return f"{num_bytes / factor:,.1f} {unit}"
    raise AssertionError("unreachable")  # pragma: no cover


def readable_sizes(payload: dict[str, Any]) -> dict[str, str]:
    """Plain size texts for the numbers an answer quotes."""
    m = payload.get("metrics") or {}
    out: dict[str, str] = {}
    bq = m.get("bigquery")
    if bq:
        billed = bq.get("bytes_billed", 0)
        out["bigquery_billed"] = (
            "0 bytes (24-hour cache hit)" if bq.get("cache_hit") and not billed else size_text(billed)
        )
    raw = m.get("raw_table_comparison")
    if raw:
        out["public_table_would_bill"] = size_text(raw.get("bytes_billed_estimate", 0))
    st = m.get("storage")
    if st:
        out["storage_read"] = size_text(st.get("gzip_bytes", 0)) + " compressed"
    data = payload.get("data") or {}
    if isinstance(data, dict) and "total_package_bytes" in data:
        out["bulk_total"] = size_text(data["total_package_bytes"])
        for name, part in (data.get("parts") or {}).items():
            out[f"bulk_{name}"] = size_text(part.get("package_bytes_estimate", 0))
    return out


def add_readable_sizes(tool: Any, args: dict[str, Any], tool_context: Any, tool_response: Any) -> dict[str, Any] | None:
    """ADK after_tool_callback: returns the tool response with a `readable_sizes` block added (None = unchanged)."""
    if not isinstance(tool_response, dict):
        return None
    payload = tool_response.get("structuredContent")
    if not isinstance(payload, dict):
        return None
    sizes = readable_sizes(payload)
    return {**tool_response, "readable_sizes": sizes} if sizes else None
