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

"""Turn the ADK events of one prompt into a run record: tool calls with their metrics, the answer, Gemini tokens and
cost, times. Works on ADK `Event` objects (read by attribute), so tests can pass small stand-ins."""

import json
from dataclasses import dataclass, field
from typing import Any

from src.patents_api import pricing


@dataclass
class ToolCall:
    name: str
    args: dict[str, Any]
    call_id: str | None = None
    started: float | None = None
    ended: float | None = None
    payload: dict[str, Any] | None = None  # the tool's structured answer: {"data": ..., "metrics": ...}
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        ms = round((self.ended - self.started) * 1000) if self.started and self.ended else None
        data = (self.payload or {}).get("data")
        out = {
            "name": self.name,
            "args": self.args,
            "ms": ms,
            "started_ts": self.started,  # event timestamps (s): lets the card measure overlapping (parallel) calls
            "ended_ts": self.ended,
            "error": self.error,
            "metrics": (self.payload or {}).get("metrics"),
            "data_summary": _data_summary(data),
        }
        if self.name == "bulk_package_info" and isinstance(data, dict):
            out["bulk"] = _bulk_numbers(data)
        return out


@dataclass
class Tokens:
    input: int = 0
    output: int = 0
    thinking: int = 0
    cached: int = 0
    model_calls: int = 0

    def add(self, usage: Any) -> None:
        self.model_calls += 1
        self.input += int(getattr(usage, "prompt_token_count", 0) or 0)
        self.output += int(getattr(usage, "candidates_token_count", 0) or 0)
        self.thinking += int(getattr(usage, "thoughts_token_count", 0) or 0)
        self.cached += int(getattr(usage, "cached_content_token_count", 0) or 0)


@dataclass
class Collected:
    calls: list[ToolCall] = field(default_factory=list)
    answer: str = ""
    tokens: Tokens = field(default_factory=Tokens)
    error_code: str | None = None  # model stop other than normal (e.g. MAX_TOKENS, SAFETY), from the ADK event


def collect(events: list[Any]) -> Collected:
    """Tool calls (in order, matched to their responses), the final answer and summed token use."""
    out = Collected()
    by_id: dict[str, ToolCall] = {}
    for ev in events:
        usage = getattr(ev, "usage_metadata", None)
        if usage is not None:
            out.tokens.add(usage)
        if getattr(ev, "error_code", None):
            out.error_code = str(ev.error_code)
        ts = getattr(ev, "timestamp", None)
        content = getattr(ev, "content", None)
        for part in getattr(content, "parts", None) or []:
            fc = getattr(part, "function_call", None)
            fr = getattr(part, "function_response", None)
            if fc is not None:
                call = ToolCall(fc.name, dict(fc.args or {}), getattr(fc, "id", None), started=ts)
                out.calls.append(call)
                if call.call_id:
                    by_id[call.call_id] = call
            elif fr is not None:
                match = by_id.get(getattr(fr, "id", None) or "") or _last_open(out.calls, fr.name)
                if match is None:  # a response with no matching call: keep it visible
                    match = ToolCall(fr.name, {}, getattr(fr, "id", None))
                    out.calls.append(match)
                match.ended = ts
                match.payload, match.error = tool_payload(fr.response)
            elif getattr(part, "text", None) and not getattr(part, "thought", False) and _is_final(ev):
                out.answer += part.text
    return out


def tool_payload(response: Any) -> tuple[dict[str, Any] | None, str | None]:
    """The MCP tool result as ADK hands it over -> (structured payload, error text)."""
    if not isinstance(response, dict):
        return None, f"unexpected tool response type {type(response).__name__}"
    if set(response) == {"result"} and isinstance(response["result"], dict):
        response = response["result"]
    if "error" in response and len(response) == 1:  # ADK's own wrapper for a failed call
        return None, str(response["error"])
    text = " ".join(c.get("text", "") for c in response.get("content") or [] if isinstance(c, dict)).strip()
    if response.get("isError"):
        return None, text or "tool error"
    structured = response.get("structuredContent")
    if isinstance(structured, dict):
        return structured, None
    try:
        parsed = json.loads(text)
    except ValueError:
        return None, f"no structured result: {text[:200]}"
    return (parsed, None) if isinstance(parsed, dict) else (None, f"no structured result: {text[:200]}")


def build_record(
    prompt: dict[str, Any], events: list[Any], *, model: str, run: dict[str, Any], total_ms: float
) -> dict[str, Any]:
    """One run record (spec FR-4). `run` holds service URL, revision and repo commit."""
    c = collect(events)
    calls = [call.to_dict() for call in c.calls]
    tool_ms = sum(call["ms"] or 0 for call in calls)
    location = run.get("location", "global")
    return {
        "prompt_id": prompt["id"],
        "prompt": prompt["text"],
        "model": model,
        **run,
        "tool_calls": calls,
        "answer": c.answer,
        "data_cost": data_cost(calls),
        "gemini": {
            "input_tokens": c.tokens.input,
            "output_tokens": c.tokens.output,
            "thinking_tokens": c.tokens.thinking,
            "cached_tokens": c.tokens.cached,
            "model_calls": c.tokens.model_calls,
            "cost_usd": round(
                pricing.gemini_cost_usd(model, c.tokens.input, c.tokens.output + c.tokens.thinking, location), 6
            ),
        },
        "gemini_price": pricing.gemini_price_info(model, location),
        "error_code": c.error_code,
        "total_ms": round(total_ms),
        "tool_ms": tool_ms,
        "model_and_overhead_ms": round(total_ms) - tool_ms,  # model time plus MCP / network overhead
    }


def data_cost(calls: list[dict[str, Any]]) -> dict[str, Any]:
    """Sum of what the tools billed: BigQuery bytes + cost, Cloud Storage reads + cost."""
    billed = cost = st_cost = 0.0
    objects = 0
    for call in calls:
        m = call.get("metrics") or {}
        bq = m.get("bigquery") or {}
        st = m.get("storage") or {}
        billed += bq.get("bytes_billed", 0)
        cost += bq.get("cost_usd", 0)
        objects += st.get("objects_read", 0)
        st_cost += st.get("cost_usd", 0)
    return {
        "bigquery_bytes_billed": int(billed),
        "bigquery_cost_usd": round(cost, 8),
        "storage_objects_read": objects,
        "storage_cost_usd": round(st_cost, 8),
    }


def _last_open(calls: list[ToolCall], name: str) -> ToolCall | None:
    for call in reversed(calls):
        if call.name == name and call.payload is None and call.error is None:
            return call
    return None


def _is_final(ev: Any) -> bool:
    fn = getattr(ev, "is_final_response", None)
    return bool(fn()) if callable(fn) else True


def _data_summary(data: Any) -> Any:
    """Small view of the tool data for the record (the full text itself is not kept)."""
    if not isinstance(data, dict):
        return data
    keep = ("publication_number", "found", "requested", "missing", "scope", "total_package_bytes", "message")
    out = {k: data[k] for k in keep if k in data}
    if isinstance(data.get("found"), int) and not isinstance(data.get("found"), bool):
        out["found"] = data["found"]
    if "sections" in data:
        out["sections"] = {
            k: {"chars": v.get("chars"), "truncated": v.get("truncated")} for k, v in data["sections"].items()
        }
    return out


def _bulk_numbers(data: dict[str, Any]) -> dict[str, Any]:
    """The bulk answer's sizes, counts, transfer cost and hours (what an answer about a bulk copy should quote)."""
    parts = data.get("parts") or {}
    sizes = ("logical_bytes", "physical_bytes", "package_bytes_estimate", "raw_bytes", "gzip_bytes")
    return {
        "transfer_to_china_cost_usd_per_copy": data.get("transfer_to_china_cost_usd_per_copy"),
        "download_hours_estimate": data.get("download_hours_estimate") or {},
        "part_bytes": [p[k] for p in parts.values() for k in sizes if p.get(k)],
        "part_counts": [p[k] for p in parts.values() for k in ("rows", "objects") if p.get(k)],
        "notes": [str(t) for t in [*(p.get("basis") for p in parts.values()), data.get("throughput_note")] if t],
    }
