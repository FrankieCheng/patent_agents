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

"""Results doc for a prompt-list run (spec FR-7): per prompt - tools + args, numbers, answer, checks, Gemini cost;
totals at the top."""

import json
import statistics
from typing import Any

from src.patents_api import pricing


def to_markdown(
    rows: list[tuple[dict[str, Any], dict[str, Any], dict[str, Any]]],
    run: dict[str, Any],
    notes: dict[str, str] | None = None,
) -> str:
    """rows = (prompt, record, check result) in prompt order; notes = human review note per prompt id."""
    notes = notes or {}
    passed = sum(1 for _, _, c in rows if c["pass"])
    bq_bytes = sum(r["data_cost"]["bigquery_bytes_billed"] for _, r, _ in rows)
    bq_cost = sum(r["data_cost"]["bigquery_cost_usd"] for _, r, _ in rows)
    st_objects = sum(r["data_cost"]["storage_objects_read"] for _, r, _ in rows)
    st_cost = sum(r["data_cost"].get("storage_cost_usd", 0) for _, r, _ in rows)
    runs = sorted({(r.get("started_at", ""), r.get("commit", ""), r.get("service_revision", "")) for _, r, _ in rows})
    gem_cost = sum(r["gemini"]["cost_usd"] for _, r, _ in rows)
    tokens_in = sum(r["gemini"]["input_tokens"] for _, r, _ in rows)
    tokens_out = sum(r["gemini"]["output_tokens"] + r["gemini"]["thinking_tokens"] for _, r, _ in rows)
    times = [r["total_ms"] for _, r, _ in rows] or [0]
    models = sorted({(r.get("model", ""), r.get("location", "global")) for _, r, _ in rows})
    price_lines = [_price_line(model, location) for model, location in models]
    lines = [
        "# Console agent check results",
        "",
        *[f"- Run: {t} · repo commit `{c}` · service revision `{v}`" for t, c, v in runs],
        f"- Model: `{', '.join(sorted({r.get('model', '') for _, r, _ in rows}))}`"
        + (f" · built from: {', '.join(run['sources'])}" if run.get("sources") else ""),
        f"- Automated checks passed: {passed} of {len(rows)} (a human still reviews every answer below)",
        f"- Data cost (all prompts): BigQuery {bq_bytes / 1e6:.1f} MB billed, ${bq_cost:.5f}; Cloud Storage "
        f"{st_objects} objects read (${st_cost:.7f})",
        f"- Agent cost (Gemini, separate): {tokens_in:,} input + {tokens_out:,} output tokens, ${gem_cost:.4f}",
        *price_lines,
        f"- Time: {sum(times) / 1000:.1f} s for all prompts; median {statistics.median(times) / 1000:.1f} s, "
        f"max {max(times) / 1000:.1f} s per prompt",
        "",
    ]
    for prompt, rec, chk in rows:
        lines += _prompt_section(prompt, rec, chk, notes.get(prompt["id"]))
    return "\n".join(lines) + "\n"


def _price_line(model: str, location: str) -> str:
    p = pricing.gemini_price_info(model, location)
    expires = f", introductory until {p['expires']}" if p.get("expires") else ""
    return (
        f"- Gemini price used: `{model}` ({location}) ${p['usd_per_1m_input']} input / ${p['usd_per_1m_output']} "
        f"output per 1M tokens (thinking billed as output; cached tokens at full rate){expires} - as of "
        f"{p['as_of']}, {p['source']}"
    )


def _prompt_section(
    prompt: dict[str, Any], rec: dict[str, Any], chk: dict[str, Any], note: str | None = None
) -> list[str]:
    status = "PASS" if chk["pass"] else "FAIL"
    out = [
        f"## {prompt['id']} - {status}",
        "",
        f"Concern: {prompt.get('concern', '')}",
        "",
        f"Prompt: {prompt['text']}",
        "",
        f"Run: {rec.get('started_at', '')} · commit `{rec.get('commit', '')}`"
        + (f" · MODEL STOP: {rec['error_code']}" if rec.get("error_code") else ""),
        "",
        "Tool calls:",
    ]
    if not rec["tool_calls"]:
        out.append("- none")
    for call in rec["tool_calls"]:
        m = call.get("metrics") or {}
        bq = m.get("bigquery") or {}
        raw = m.get("raw_table_comparison") or {}
        st = m.get("storage") or {}
        bits = [f"`{call['name']}({json.dumps(call['args'], ensure_ascii=False)})`", f"{call.get('ms')} ms"]
        if bq:
            bits.append(f"BigQuery {bq.get('bytes_billed', 0) / 1e6:.1f} MB ${bq.get('cost_usd', 0):.5f}")
            bits.append(f"cache {bq.get('cache_hit')}")
        if raw:
            bits.append(f"raw table {raw.get('bytes_billed_estimate', 0) / 1e9:.1f} GB")
        if st:
            bits.append(f"storage {st.get('objects_read')} object(s), {st.get('gzip_bytes')} B gzip")
        if call.get("error"):
            bits.append(f"ERROR: {call['error']}")
        out.append("- " + " · ".join(bits))
    g = rec["gemini"]
    checks = {k: v for k, v in chk.items() if k not in ("tools_called", "pass")}
    out += [
        "",
        "Answer:",
        "",
        *[f"> {line}" if line else ">" for line in rec["answer"].splitlines()],
        "",
        f"Checks: {json.dumps(checks, ensure_ascii=False)}",
        "",
        f"Agent cost: {g['input_tokens']:,} in + {g['output_tokens'] + g['thinking_tokens']:,} out tokens "
        f"({g['model_calls']} model calls), ${g['cost_usd']:.5f} · total {rec['total_ms'] / 1000:.1f} s",
        "",
        f"Review note: {note}" if note else "Review note: none yet",
        "",
    ]
    return out
