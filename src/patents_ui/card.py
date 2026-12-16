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

"""The cost-and-size card shown under each answer, built from the agent's run record (track 2 record format).

Sums over all tool calls of one question. Sizes in decimal units (readable.size_text); money as plain decimals with
two significant digits for small amounts. Wording ("not used", "more") is left to the page so it can be translated."""

import math
from typing import Any

from src.patents_agent.readable import size_text


def usd_text(x: float) -> str:
    """$ amount for the card: 1.47, 0.0197, 0.00056, 0.0000004."""
    if x <= 0:
        return "0.00"
    if x >= 1:
        return f"{x:.2f}"
    if x >= 0.01:
        return f"{x:.4f}".rstrip("0")
    digits = -math.floor(math.log10(x)) + 1  # two significant digits
    return f"{x:.{digits}f}".rstrip("0")


def build_card(record: dict[str, Any]) -> dict[str, Any]:
    calls = record.get("tool_calls", [])
    bq_calls, raws, sts, resps = (_part(calls, k) for k in ("bigquery", "raw_table_comparison", "storage", "response"))

    card: dict[str, Any] = {"bigquery": None, "public_table": None, "storage": None, "answer": None}
    if bq_calls:
        billed = sum(b.get("bytes_billed", 0) for b in bq_calls)
        card["bigquery"] = {
            "bytes": billed,
            "size": size_text(billed),
            "usd": usd_text(sum(b.get("cost_usd", 0) for b in bq_calls)),
            "cache_hit": billed == 0 and any(b.get("cache_hit") for b in bq_calls),
            "cache_skipped": any(b.get("cache_skipped") for b in bq_calls),
        }
    if raws:
        raw_bytes = sum(r.get("bytes_billed_estimate", 0) for r in raws)
        billed = card["bigquery"]["bytes"] if card["bigquery"] else 0
        card["public_table"] = {
            "bytes": raw_bytes,
            "size": size_text(raw_bytes),
            "usd": usd_text(sum(r.get("cost_usd", 0) for r in raws)),
            # one call: the measured ratio the answer quotes; several calls: the ratio of the totals
            "times_more": (
                f"{raws[0]['times_more_than_this_answer']:,}"
                if len(raws) == 1 and raws[0].get("times_more_than_this_answer")
                else (f"{round(raw_bytes / billed):,}" if billed else None)
            ),
        }
    if sts:
        gz = sum(s.get("gzip_bytes", 0) for s in sts)
        card["storage"] = {
            "files": sum(s.get("objects_read", 0) for s in sts),
            "size": size_text(gz),
            "usd": usd_text(sum(s.get("cost_usd", 0) for s in sts)),
        }
    if resps:
        price = next(((c.get("metrics") or {}).get("prices") or {} for c in calls if c.get("metrics")), {})
        card["answer"] = {
            "china_usd_per_gib": price.get("transfer_to_china_usd_per_gib_first_tib"),
            "size": size_text(sum(r.get("data_bytes_json", 0) for r in resps)),
            "gzip": size_text(sum(r.get("data_bytes_gzip", 0) for r in resps)),
            "china_usd": usd_text(sum(r.get("transfer_to_china_cost_usd", 0) for r in resps)),
        }
    g = record.get("gemini", {})
    card["gemini"] = {
        "input_tokens": f"{g.get('input_tokens', 0):,}",
        "output_tokens": f"{g.get('output_tokens', 0) + g.get('thinking_tokens', 0):,}",
        "usd": usd_text(g.get("cost_usd", 0)),
    }
    card["time_s"] = f"{record.get('total_ms', 0) / 1000:.1f}"
    card["time"] = time_split(record)
    card["data_usd"] = sum(b.get("cost_usd", 0) for b in bq_calls) + sum(s.get("cost_usd", 0) for s in sts)
    card["gemini_usd"] = g.get("cost_usd", 0)
    return card


def time_split(record: dict[str, Any]) -> dict[str, str]:
    """Where the time went, from measured values only (seconds, one decimal).

    Tool calls can run in parallel, so tool time is the union of their intervals; agent = total minus that.
    BigQuery and Cloud Storage times are what the API measured inside each call (summed). "API + network" = tool
    time minus those two, shown only when not negative. When calls overlap, the summed parts can exceed the tool
    time, so the card flags it ("parallel") instead of hiding measured parts. A part with no measurement is left
    out; a call with no response (cut off) has no end time, so its time stays inside the agent part.
    """
    total = record.get("total_ms", 0) / 1000
    calls = record.get("tool_calls", [])
    spans = sorted((c["started_ts"], c["ended_ts"]) for c in calls if c.get("started_ts") and c.get("ended_ts"))
    tools = 0.0
    end = None
    for a, b in spans:
        if end is None or a > end:
            tools += b - a
            end = b
        elif b > end:
            tools += b - end
            end = b
    out = {"total": f"{total:.1f}"}
    if not spans:
        return out
    out["agent"] = f"{max(total - tools, 0):.1f}"
    out["tools"] = f"{tools:.1f}"
    if sum(b - a for a, b in spans) > tools + 1e-9:
        out["parallel"] = "1"
    timings = [(c.get("metrics") or {}).get("timing_ms") or {} for c in calls]
    bq = sum(t.get("bigquery", 0) for t in timings) / 1000
    st = sum(t.get("storage", 0) for t in timings) / 1000
    if any("bigquery" in t for t in timings):
        out["bigquery"] = f"{bq:.1f}"
    if any("storage" in t for t in timings):
        out["storage"] = f"{st:.1f}"
    if tools - bq - st >= 0:
        out["api_network"] = f"{tools - bq - st:.1f}"
    return out


def _part(calls: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    """One metrics section (e.g. "bigquery") from every tool call that has it."""
    return [section for c in calls if (section := (c.get("metrics") or {}).get(key))]
