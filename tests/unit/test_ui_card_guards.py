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

import pytest

from src.patents_agent import settings
from src.patents_ui import guards as g
from src.patents_ui.card import build_card, usd_text

LOOKUP = {
    "name": "lookup_patent",
    "metrics": {
        "bigquery": {"bytes_billed": 98_566_144, "cost_usd": 0.00056028, "cache_hit": False},
        "raw_table_comparison": {"bytes_billed_estimate": 258_415_759_363, "cost_usd": 1.468924},
        "storage": None,
        "response": {"data_bytes_json": 2541, "data_bytes_gzip": 1293, "transfer_to_china_cost_usd": 2.8e-07},
    },
}
FULLTEXT = {
    "name": "get_full_text",
    "metrics": {
        "bigquery": None,
        "raw_table_comparison": {"bytes_billed_estimate": 1_513_890_069_149, "cost_usd": 8.605469},
        "storage": {"objects_read": 1, "gzip_bytes": 16_126, "cost_usd": 4e-07},
        "response": {"data_bytes_json": 9428, "data_bytes_gzip": 2170, "transfer_to_china_cost_usd": 4.6e-07},
    },
}
GEMINI = {"input_tokens": 5111, "output_tokens": 600, "thinking_tokens": 1008, "cost_usd": 0.019727}


@pytest.mark.parametrize(
    ("x", "text"),
    [
        (0, "0.00"),
        (1.468924, "1.47"),
        (8.605469, "8.61"),
        (0.019727, "0.0197"),
        (0.00056028, "0.00056"),
        (4e-07, "0.0000004"),
    ],
)
def test_usd_text(x, text):
    assert usd_text(x) == text


def test_card_for_an_uncached_lookup_matches_the_record():
    card = build_card({"tool_calls": [LOOKUP], "gemini": GEMINI, "total_ms": 13609})
    assert card["bigquery"] == {
        "bytes": 98_566_144,
        "size": "98.6 MB",
        "usd": "0.00056",
        "cache_hit": False,
        "cache_skipped": False,
    }
    assert card["public_table"] == {"bytes": 258_415_759_363, "size": "258.4 GB", "usd": "1.47", "times_more": "2,622"}
    assert card["storage"] is None
    assert card["answer"] == {"size": "2.5 KB", "gzip": "1.3 KB", "china_usd": "0.00000028", "china_usd_per_gib": None}
    assert card["gemini"] == {"input_tokens": "5,111", "output_tokens": "1,608", "usd": "0.0197"}
    assert card["time_s"] == "13.6"


def test_card_for_full_text_and_for_a_cache_hit():
    card = build_card({"tool_calls": [FULLTEXT], "gemini": GEMINI, "total_ms": 7551})
    assert card["bigquery"] is None and card["storage"] == {"files": 1, "size": "16.1 KB", "usd": "0.0000004"}
    assert card["public_table"]["times_more"] is None and card["public_table"]["size"] == "1,513.9 GB"
    cached = {
        **LOOKUP,
        "metrics": {**LOOKUP["metrics"], "bigquery": {"bytes_billed": 0, "cost_usd": 0.0, "cache_hit": True}},
    }
    c2 = build_card({"tool_calls": [cached], "gemini": GEMINI, "total_ms": 1})
    assert (
        c2["bigquery"]["cache_hit"] is True
        and c2["bigquery"]["usd"] == "0.00"
        and c2["public_table"]["times_more"] is None
    )


def test_card_without_tools_has_only_agent_cost_and_time():
    card = build_card({"tool_calls": [], "gemini": GEMINI, "total_ms": 2400})
    assert (card["bigquery"], card["public_table"], card["storage"], card["answer"]) == (None, None, None, None)
    assert card["data_usd"] == 0 and card["gemini_usd"] == 0.019727 and card["time_s"] == "2.4"


class Clock:
    def __init__(self, t=1_795_300_000.0):
        self.t = t

    def __call__(self):
        return self.t


def test_per_visitor_limit_then_window_frees_up():
    clock = Clock()
    guards = g.Guards(per_visitor=10, window_s=600, daily_cap=1000, clock=clock)
    assert all(guards.admit("1.2.3.4") is None for _ in range(10))
    refusal = guards.admit("1.2.3.4")
    assert refusal is not None and refusal.kind == "rate" and 0 < refusal.retry_after_s <= 601
    assert guards.admit("5.6.7.8") is None  # another visitor is not affected
    clock.t += 601
    assert guards.admit("1.2.3.4") is None


def test_daily_cap_resets_at_utc_midnight():
    clock = Clock(1_795_305_600.0)  # 2026-11-22 00:00 UTC
    guards = g.Guards(per_visitor=1000, window_s=600, daily_cap=3, clock=clock)
    assert [guards.admit(f"10.0.0.{i}") for i in range(3)] == [None, None, None]
    refusal = guards.admit("10.0.0.9")
    assert refusal is not None and refusal.kind == "cap" and refusal.retry_after_s == 86_400
    clock.t += 86_400
    assert guards.admit("10.0.0.9") is None


def test_visitor_key_hides_the_ip():
    guards = g.Guards()
    key = guards.visitor_key("1.2.3.4")
    assert "1.2.3.4" not in key and len(key) == 16 and key == guards.visitor_key("1.2.3.4")


@pytest.mark.parametrize(("q", "err"), [("", "empty"), ("   ", "empty"), ("x" * 501, "too_long"), ("x" * 500, None)])
def test_question_checks(q, err):
    assert g.question_error(q) == err


def test_identity_token_from_metadata_server_on_cloud_run(monkeypatch):
    monkeypatch.delenv("PATENTS_API_TOKEN", raising=False)
    monkeypatch.setenv("K_SERVICE", "patents-ui")
    calls = []
    monkeypatch.setattr(settings, "_metadata_token", lambda aud: calls.append(aud) or "tok-1")
    get = settings.identity_token_provider()
    assert get() == "tok-1" and get() == "tok-1" and calls == [settings.SERVICE_URL]  # cached


def test_daily_dollar_cap_refuses_once_spend_reaches_it():
    clock = Clock(1_795_305_600.0)
    guards = g.Guards(per_visitor=1000, window_s=600, daily_cap=1000, daily_usd=0.05, clock=clock)
    assert guards.admit("1.1.1.1") is None
    guards.add_spend(0.03)
    assert guards.admit("1.1.1.1") is None
    guards.add_spend(0.03)  # 0.06 >= 0.05
    refusal = guards.admit("2.2.2.2")
    assert refusal is not None and refusal.kind == "cap"
    clock.t += 86_400  # a new UTC day resets the spend
    assert guards.admit("2.2.2.2") is None


def test_card_uses_the_measured_ratio_for_one_call_and_totals_for_several():
    one = {
        **LOOKUP,
        "metrics": {
            **LOOKUP["metrics"],
            "raw_table_comparison": {
                "bytes_billed_estimate": 258_415_759_363,
                "cost_usd": 1.468924,
                "times_more_than_this_answer": 2622,
            },
        },
    }
    assert build_card({"tool_calls": [one], "gemini": GEMINI, "total_ms": 1})["public_table"]["times_more"] == "2,622"
    two = build_card({"tool_calls": [one, one], "gemini": GEMINI, "total_ms": 1})
    assert two["public_table"]["times_more"] == f"{round(2 * 258_415_759_363 / (2 * 98_566_144)):,}"


def test_per_visitor_limit_default_is_off_when_the_env_is_unset(monkeypatch):
    import importlib

    monkeypatch.delenv("UI_PER_VISITOR", raising=False)
    fresh = importlib.reload(g)
    try:
        assert fresh.Guards().per_visitor == 0 and fresh.Guards().limits()["per_visitor"] == 0
    finally:
        importlib.reload(g)


def test_per_visitor_limit_is_off_by_default_daily_cap_still_applies():
    guards = g.Guards(per_visitor=0, daily_cap=50, clock=Clock())
    assert all(guards.admit("1.2.3.4") is None for _ in range(50))
    refusal = guards.admit("1.2.3.4")
    assert refusal is not None and refusal.kind == "cap"
    assert guards.limits()["per_visitor"] == 0 and guards.limits()["daily_questions"] == 50


def _call(start, end, timing):
    return {"name": "t", "started_ts": start, "ended_ts": end, "metrics": {"timing_ms": timing}}


def test_time_split_uses_measured_parts_and_overlapping_calls():
    from src.patents_ui.card import time_split

    one = {"total_ms": 5000, "tool_calls": [_call(10.0, 12.0, {"total": 1500, "bigquery": 1200})]}
    assert time_split(one) == {"total": "5.0", "agent": "3.0", "tools": "2.0", "bigquery": "1.2", "api_network": "0.8"}
    # two parallel calls 10-12 s and 11-13 s: tool time is 3 s (union), not 4 s
    par = {
        "total_ms": 6000,
        "tool_calls": [_call(10.0, 12.0, {"storage": 1900}), _call(11.0, 13.0, {"storage": 1900})],
    }
    # no negative rest; parts are sums over calls, flagged as parallel
    assert time_split(par) == {"total": "6.0", "agent": "3.0", "tools": "3.0", "storage": "3.8", "parallel": "1"}
    assert time_split({"total_ms": 1900, "tool_calls": []}) == {"total": "1.9"}


def test_card_shows_cache_skipped_and_transfer_price_basis():
    rec = {
        "total_ms": 1000,
        "gemini": {},
        "tool_calls": [{"metrics": {
            "bigquery": {"bytes_billed": 10_485_760, "cost_usd": 5.96e-05, "cache_hit": False, "cache_skipped": True},
            "response": {"data_bytes_json": 400, "data_bytes_gzip": 300, "transfer_to_china_cost_usd": 6e-08},
            "prices": {"transfer_to_china_usd_per_gib_first_tib": 0.23},
        }}],
    }  # fmt: skip
    card = build_card(rec)
    assert card["bigquery"]["cache_skipped"] is True and card["answer"]["china_usd_per_gib"] == 0.23
