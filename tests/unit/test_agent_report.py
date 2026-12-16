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

import json

from src.patents_agent import report
from src.patents_agent.cli import summary_lines

CALL = {
    "name": "lookup_patent",
    "args": {"publication_number": "US-11809674-B2"},
    "ms": 1200,
    "error": None,
    "metrics": {
        "bigquery": {"bytes_billed": 25_165_824, "cost_usd": 0.00014305, "cache_hit": False},
        "raw_table_comparison": {"bytes_billed_estimate": 44_432_585_145},
        "storage": None,
    },
}
RECORD = {
    "tool_calls": [CALL],
    "answer": "Billed 25.2 MB.\nRaw table 44.4 GB.",
    "data_cost": {"bigquery_bytes_billed": 25_165_824, "bigquery_cost_usd": 0.00014305, "storage_objects_read": 0},
    "gemini": {"input_tokens": 3500, "output_tokens": 80, "thinking_tokens": 15, "model_calls": 2, "cost_usd": 0.006},
    "total_ms": 2100,
}
PROMPT = {"id": "lookup_us", "concern": "1 / 2", "text": "What is US-11809674-B2?"}


def test_report_has_totals_and_one_section_per_prompt():
    md = report.to_markdown(
        [(PROMPT, RECORD, {"pass": True, "tools_called": ["lookup_patent"], "answered": True})],
        {"model": "m", "service_revision": "r2", "commit": "abc", "started_at": "t"},
    )
    assert "Automated checks passed: 1 of 1" in md
    assert "BigQuery 25.2 MB billed" in md and "3,500 input + 95 output tokens, $0.0060" in md
    assert "## lookup_us - PASS" in md and "> Billed 25.2 MB." in md and "> Raw table 44.4 GB." in md
    assert "raw table 44.4 GB" in md and "cache False" in md


def test_failed_tool_call_and_no_tools_are_visible():
    rec = {**RECORD, "tool_calls": [{**CALL, "error": "not a publication number", "metrics": None}]}
    md = report.to_markdown([(PROMPT, rec, {"pass": False, "tools_called": []})], {})
    assert "ERROR: not a publication number" in md and "- FAIL" in md
    md2 = report.to_markdown([(PROMPT, {**RECORD, "tool_calls": []}, {"pass": True, "tools_called": []})], {})
    assert "- none" in md2


def test_console_summary_shows_data_and_agent_cost_separately():
    lines = summary_lines(RECORD)
    assert lines[0].startswith("  tool lookup_patent") and "billed=25.2 MB" in lines[0]
    assert lines[1].startswith("  data cost: BigQuery 25.2 MB") and lines[2].startswith(
        "  agent cost: 3,500 in + 95 out"
    )


def test_rows_from_records_takes_the_latest_record_per_prompt(tmp_path):
    from src.patents_agent.cli import failed_record, rows_from_records

    old = {**RECORD, "prompt_id": "lookup_us", "answer": "old", "started_at": "1"}
    new = {**RECORD, "prompt_id": "lookup_us", "answer": "Billed 25.2 MB.", "started_at": "2"}
    a, b = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    a.write_text(json.dumps(old) + "\n")
    b.write_text(json.dumps(new) + "\n")
    rows = rows_from_records([PROMPT, {"id": "other", "text": "x"}], [str(a), str(b)])
    assert len(rows) == 1 and rows[0][1]["answer"] == "Billed 25.2 MB." and rows[0][2]["pass"] is True
    failed = failed_record(PROMPT, {"commit": "c"}, RuntimeError("quota"))
    assert failed["error_code"] == "RuntimeError: quota" and failed["answer"] == ""


def test_report_has_time_price_source_and_review_notes():
    rec = {**RECORD, "model": "gemini-4-hydrogen", "location": "global", "total_ms": 3000}
    md = report.to_markdown([(PROMPT, rec, {"pass": True, "tools_called": []})], {}, {"lookup_us": "Checked by hand."})
    assert "- Time: 3.0 s for all prompts; median 3.0 s, max 3.0 s per prompt" in md
    assert "`gemini-4-hydrogen` (global) $1.5 input / $7.5 output per 1M tokens" in md
    assert "as of 2026-11-22, https://cloud.google.com/vertex-ai/generative-ai/pricing" in md
    assert "Review note: Checked by hand." in md
    assert "Review note: none yet" in report.to_markdown([(PROMPT, rec, {"pass": True, "tools_called": []})], {})


def test_new_records_carry_the_price_they_were_costed_with():
    from src.patents_agent import records

    rec = records.build_record({"id": "p", "text": "q"}, [], model="gemini-4-hydrogen", run={}, total_ms=1)
    assert rec["gemini_price"]["usd_per_1m_input"] == 1.5 and rec["gemini_price"]["as_of"] == "2026-11-22"
