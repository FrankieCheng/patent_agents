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

from types import SimpleNamespace as NS

import pytest

from src.patents_agent import records
from src.patents_api import pricing

METRICS = {
    "bigquery": {"job_ids": ["j1"], "bytes_billed": 25_165_824, "cost_usd": 0.00014305, "cache_hit": False},
    "raw_table_comparison": {"bytes_billed_estimate": 44_432_585_145, "cost_usd": 0.252567},
    "storage": None,
    "response": {"data_bytes_json": 532, "data_bytes_gzip": 300, "transfer_to_china_cost_usd": 6e-08},
}
PAYLOAD = {
    "data": {"publication_number": "US-11809674-B2", "found": True, "patent": {"title_en": "x"}},
    "metrics": METRICS,
}


def ev(parts=None, usage=None, ts=0.0, final=False):
    return NS(content=NS(parts=parts or []), usage_metadata=usage, timestamp=ts, is_final_response=lambda: final)


def call(name, args, cid="c1"):
    return NS(function_call=NS(name=name, args=args, id=cid), function_response=None, text=None)


def resp(name, response, cid="c1"):
    return NS(function_call=None, function_response=NS(name=name, response=response, id=cid), text=None)


def text(t):
    return NS(function_call=None, function_response=None, text=t)


def usage(i, o, th=0):
    return NS(prompt_token_count=i, candidates_token_count=o, thoughts_token_count=th, cached_content_token_count=0)


EVENTS = [
    ev([call("lookup_patent", {"publication_number": "US-11809674-B2"})], usage(1000, 20), ts=10.0),
    ev([resp("lookup_patent", {"content": [{"type": "text", "text": "{}"}], "structuredContent": PAYLOAD})], ts=11.2),
    ev([text("It billed 25.2 MB ($0.00014).")], usage(2500, 60, 15), ts=12.0, final=True),
]


@pytest.fixture
def priced(monkeypatch):
    monkeypatch.setitem(pricing.GEMINI_PRICES_PER_M, "test-flash", (1.5, 7.5))


def test_collect_pairs_calls_with_responses_and_sums_tokens():
    c = records.collect(EVENTS)
    assert [x.name for x in c.calls] == ["lookup_patent"]
    assert c.calls[0].payload == PAYLOAD and c.calls[0].error is None
    assert c.calls[0].to_dict()["ms"] == 1200
    assert c.answer == "It billed 25.2 MB ($0.00014)."
    assert (c.tokens.input, c.tokens.output, c.tokens.thinking, c.tokens.model_calls) == (3500, 80, 15, 2)


def test_build_record_has_every_field_and_costs(priced):
    rec = records.build_record(
        {"id": "p1", "text": "q"},
        EVENTS,
        model="test-flash",
        run={"service_revision": "r2", "commit": "abc"},
        total_ms=2100,
    )
    assert {
        "prompt_id",
        "prompt",
        "model",
        "service_revision",
        "commit",
        "tool_calls",
        "answer",
        "data_cost",
        "gemini",
    } <= rec.keys()
    assert rec["data_cost"]["bigquery_bytes_billed"] == 25_165_824
    assert rec["tool_calls"][0]["metrics"] == METRICS
    assert rec["tool_calls"][0]["data_summary"] == {"publication_number": "US-11809674-B2", "found": True}
    assert rec["gemini"]["cost_usd"] == pytest.approx(
        3500 / 1e6 * 1.5 + 95 / 1e6 * 7.5, abs=1e-6
    )  # thinking billed as output


@pytest.mark.parametrize(
    ("response", "payload", "error"),
    [
        ({"structuredContent": {"data": 1}}, {"data": 1}, None),
        ({"result": {"structuredContent": {"data": 2}}}, {"data": 2}, None),
        ({"content": [{"type": "text", "text": '{"data": 3}'}]}, {"data": 3}, None),
        (
            {"content": [{"type": "text", "text": "not a publication number"}], "isError": True},
            None,
            "not a publication number",
        ),
        ({"error": "connection closed"}, None, "connection closed"),
        ("oops", None, "unexpected tool response type str"),
    ],
)
def test_tool_payload_shapes(response, payload, error):
    assert records.tool_payload(response) == (payload, error)


def test_full_text_is_not_kept_in_the_record():
    data = {
        "publication_number": "US-1-B2",
        "found": True,
        "sections": {"claims": {"text": "x" * 500, "chars": 500, "truncated": False}},
    }
    summary = records._data_summary(data)
    assert summary["sections"] == {"claims": {"chars": 500, "truncated": False}}


def test_bulk_call_keeps_sizes_cost_and_hours():
    data = {
        "parts": {
            "lightweight_table": {"rows": 173_516_400, "logical_bytes": 189_488_848_256, "package_bytes_estimate": 5e10}
        },
        "total_package_bytes": 5e10,
        "transfer_to_china_cost_usd_per_copy": 10.71,
        "download_hours_estimate": {"one_stream": 0.9, "parallel": 0.2},
    }
    out = records.ToolCall("bulk_package_info", {}, payload={"data": data, "metrics": {}}).to_dict()
    assert out["bulk"]["transfer_to_china_cost_usd_per_copy"] == 10.71
    assert 173_516_400 in out["bulk"]["part_counts"] and 189_488_848_256 in out["bulk"]["part_bytes"]


def test_unknown_model_price_raises_instead_of_guessing():
    with pytest.raises(ValueError, match="no checked price"):
        pricing.gemini_cost_usd("never-priced-model", 10, 10)


def test_checked_model_prices_are_listed_with_their_date():
    assert pricing.GEMINI_PRICES_PER_M["gemini-4-hydrogen"] == (1.50, 7.50)
    assert pricing.GEMINI_PRICES_AS_OF == "2026-11-22"
    assert pricing.gemini_cost_usd("gemini-4-hydrogen", 1_000_000, 100_000) == pytest.approx(1.50 + 0.75)


def test_thought_parts_are_not_part_of_the_answer_and_model_stop_is_kept(priced):
    thought = NS(function_call=None, function_response=None, text="let me think", thought=True)
    events = [
        *EVENTS[:2],
        NS(
            content=NS(parts=[thought, text("Answer.")]),
            usage_metadata=usage(10, 5),
            timestamp=12.0,
            is_final_response=lambda: True,
            error_code="MAX_TOKENS",
        ),
    ]
    rec = records.build_record({"id": "p", "text": "q"}, events, model="test-flash", run={}, total_ms=3000)
    assert rec["answer"] == "Answer." and rec["error_code"] == "MAX_TOKENS"
    assert (rec["tool_ms"], rec["model_and_overhead_ms"]) == (1200, 1800)


def test_non_global_price_and_expired_intro_price():
    assert pricing.gemini_cost_usd("gemini-4-hydrogen", 1_000_000, 0, location="us-central1") == pytest.approx(1.65)
    with pytest.raises(ValueError, match="at 'us-central1'"):
        pricing.gemini_cost_usd("gemini-3.8-flash", 1, 1, location="us-central1")
    assert pricing.gemini_cost_usd("gemini-3.8-flash", 1_000_000, 0, today="2026-12-31") == pytest.approx(0.75)
    with pytest.raises(ValueError, match="expired on 2026-12-31"):
        pricing.gemini_cost_usd("gemini-3.8-flash", 1, 1, today="2027-01-01")
