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
import logging
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from src.patents_api import pricing
from src.patents_ui import guards as g
from src.patents_ui.app import build_app, client_ip

PAYLOAD = {
    "data": {"publication_number": "CN-107534768-B", "found": True},
    "metrics": {
        "bigquery": {"bytes_billed": 10_485_760, "cost_usd": 5.96e-05, "cache_hit": False},
        "raw_table_comparison": {
            "bytes_billed_estimate": 44_432_585_145,
            "cost_usd": 0.25257,
            "times_more_than_this_answer": 4237,
        },
        "storage": None,
        "response": {"data_bytes_json": 400, "data_bytes_gzip": 300, "transfer_to_china_cost_usd": 6e-08},
    },
}
ANSWER = (
    "The title is X.\n\nCost: 10.5 MB read on BigQuery ($0.0000596) - the public table would read 44.4 GB ($0.25257),"
    " 4,237x more."
)


def events(answer=ANSWER):
    usage = NS(
        prompt_token_count=4794, candidates_token_count=376, thoughts_token_count=0, cached_content_token_count=0
    )
    call = NS(
        function_call=NS(name="lookup_patent", args={"publication_number": "CN-107534768-B"}, id="c1"),
        function_response=None,
        text=None,
    )
    resp = NS(
        function_call=None,
        function_response=NS(name="lookup_patent", response={"structuredContent": PAYLOAD}, id="c1"),
        text=None,
    )
    txt = NS(function_call=None, function_response=None, text=answer)
    return [
        NS(content=NS(parts=[call]), usage_metadata=usage, timestamp=1.0, is_final_response=lambda: False),
        NS(content=NS(parts=[resp]), usage_metadata=None, timestamp=2.0, is_final_response=lambda: False),
        NS(content=NS(parts=[txt]), usage_metadata=usage, timestamp=3.0, is_final_response=lambda: True),
    ]


@pytest.fixture
def make_client(monkeypatch):
    monkeypatch.setitem(pricing.GEMINI_PRICES_PER_M, "test-flash", (1.5, 7.5))

    def make(asker=None, guards=None):
        async def default_asker(question, skip_cache=False):
            return events(), 5000.0

        app = build_app(
            asker or default_asker,
            model="test-flash",
            run_info={"ui_revision": "r1", "commit": "c1"},
            guards=guards or g.Guards(per_visitor=10, window_s=600, daily_cap=100),
        )
        return TestClient(app)

    return make


def test_page_and_health_are_served(make_client):
    c = make_client()
    assert c.get("/healthz").json() == {"ok": True}
    page = c.get("/")
    assert page.status_code == 200 and 'id="lang"' in page.text and "app.js" in page.text
    assert c.get("/i18n.js").status_code == 200 and c.get("/app.js").status_code == 200


def test_ask_returns_answer_card_and_tool_calls_from_the_record(make_client, caplog):
    c = make_client()
    with caplog.at_level(logging.INFO, logger="patents_ui"):
        r = c.post(
            "/api/ask", json={"question": " What is CN-107534768-B? "}, headers={"X-Forwarded-For": "203.0.113.7"}
        )
    assert r.status_code == 200
    body = r.json()
    assert body["answer"] == ANSWER
    assert body["card"]["bigquery"] == {
        "bytes": 10_485_760,
        "size": "10.5 MB",
        "usd": "0.00006",
        "cache_hit": False,
        "cache_skipped": False,
    }
    assert body["card"]["public_table"]["times_more"] == "4,237" and body["card"]["public_table"]["size"] == "44.4 GB"
    assert body["tool_calls"] == [
        {"name": "lookup_patent", "args": {"publication_number": "CN-107534768-B"}, "error": None}
    ]
    assert body["checks"] == {"pass": True, "unmatched_numbers": []}
    line = json.loads(caplog.records[-1].getMessage())
    assert line["message"] == "ask" and line["prompt"] == "What is CN-107534768-B?" and line["ui_revision"] == "r1"
    assert "203.0.113.7" not in caplog.text  # the visitor's address is never logged


def test_wrong_number_in_an_answer_is_flagged(make_client):
    async def asker(q, skip_cache=False):
        return events("Cost: 10.5 MB - the public table would read 9,999x more."), 1.0

    body = make_client(asker).post("/api/ask", json={"question": "q"}).json()
    assert body["checks"] == {"pass": False, "unmatched_numbers": ["ratio:9999"]}


@pytest.mark.parametrize(("q", "code"), [("", "empty"), ("x" * 501, "too_long")])
def test_bad_questions_are_refused_without_calling_the_agent(make_client, q, code):
    called = []

    async def asker(question, skip_cache=False):
        called.append(question)
        return events(), 1.0

    r = make_client(asker).post("/api/ask", json={"question": q})
    assert r.status_code == 400 and r.json()["error"] == code and called == []


def test_rate_limit_and_daily_cap_answer_429_and_503(make_client):
    c = make_client(guards=g.Guards(per_visitor=2, window_s=600, daily_cap=100))
    codes = [
        c.post("/api/ask", json={"question": "q"}, headers={"X-Forwarded-For": "9.9.9.9, 10.0.0.1"}).status_code
        for _ in range(3)
    ]
    assert codes == [200, 200, 429]
    r = c.post("/api/ask", json={"question": "q"}, headers={"X-Forwarded-For": "8.8.8.8, 10.0.0.1"})
    assert r.json()["error"] == "rate" and int(r.headers["Retry-After"]) > 0
    capped = make_client(guards=g.Guards(per_visitor=100, window_s=600, daily_cap=1))
    assert capped.post("/api/ask", json={"question": "q"}).status_code == 200
    r2 = capped.post("/api/ask", json={"question": "q"})
    assert r2.status_code == 503 and r2.json()["error"] == "cap"


def test_agent_failure_gives_a_plain_500_and_an_ask_failed_log(make_client, caplog):
    async def asker(q, skip_cache=False):
        raise RuntimeError("model unavailable")

    with caplog.at_level(logging.INFO, logger="patents_ui"):
        r = make_client(asker).post("/api/ask", json={"question": "q"})
    assert r.status_code == 500 and r.json() == {
        "error": "failed",
        "message": "The agent could not answer this question. Please try again.",
    }
    line = json.loads(caplog.records[-1].getMessage())
    assert line["message"] == "ask_failed" and line["error"] == "RuntimeError"


def test_client_ip_uses_the_address_cloud_run_appended():
    # validation v3: the visitor can forge everything before the last address
    req = NS(headers={"x-forwarded-for": "6.6.6.6, 1.2.3.4"}, client=NS(host="10.0.0.1"))
    assert client_ip(req) == "1.2.3.4"
    assert client_ip(NS(headers={"x-forwarded-for": " 1.2.3.4 "}, client=None)) == "1.2.3.4"
    assert client_ip(NS(headers={}, client=NS(host="5.6.7.8"))) == "5.6.7.8"


def test_forged_forwarded_addresses_do_not_dodge_the_limit(make_client):
    c = make_client(guards=g.Guards(per_visitor=2, window_s=600, daily_cap=100))
    codes = [
        c.post("/api/ask", json={"question": "q"}, headers={"X-Forwarded-For": f"10.0.0.{i}, 9.9.9.9"}).status_code
        for i in range(3)
    ]
    assert codes == [200, 200, 429]


def test_honest_tool_error_is_not_a_failed_check_and_record_has_time_and_revisions(make_client, caplog):
    async def asker(q, skip_cache=False):
        evs = events("12345 is not a valid publication number; use a format like US-11809674-B2.")
        evs[1].content.parts[0].function_response.response = {
            "content": [{"type": "text", "text": "not a publication number"}],
            "isError": True,
        }
        return evs, 1.0

    with caplog.at_level(logging.INFO, logger="patents_ui"):
        body = make_client(asker).post("/api/ask", json={"question": "Look up patent 12345."}).json()
    assert body["checks"]["pass"] is True and body["tool_calls"][0]["error"] == "not a publication number"
    line = json.loads(caplog.records[-1].getMessage())
    assert line["started_at"].endswith("+00:00") and line["checks"]["tool_errors"] == ["not a publication number"]


def test_static_files_are_cached_and_openapi_is_off(make_client):
    c = make_client()
    assert c.get("/app.js").headers["cache-control"] == "public, max-age=300"
    assert "cache-control" not in c.get("/healthz").headers
    assert c.get("/openapi.json").status_code == 404


def test_security_headers_and_body_limit(make_client):
    c = make_client()
    page = c.get("/")
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert page.headers["x-content-type-options"] == "nosniff" and page.headers["referrer-policy"] == "no-referrer"
    big = c.post(
        "/api/ask", content=b'{"question": "' + b"x" * 5000 + b'"}', headers={"Content-Type": "application/json"}
    )
    assert big.status_code == 413 and big.json()["error"] == "too_long"


def test_error_after_the_agent_answered_is_a_plain_500_with_ask_failed(make_client, caplog, monkeypatch):
    from src.patents_ui import app as app_module

    monkeypatch.setattr(app_module, "build_card", lambda record: (_ for _ in ()).throw(KeyError("card")))
    with caplog.at_level(logging.INFO, logger="patents_ui"):
        r = make_client().post("/api/ask", json={"question": "q"})
    assert r.status_code == 500 and r.json()["error"] == "failed"
    line = json.loads(caplog.records[-1].getMessage())
    assert line["message"] == "ask_failed" and line["error"] == "KeyError" and "started_at" in line


def test_answered_questions_add_their_cost_to_the_daily_spend(make_client):
    guards = g.Guards(per_visitor=100, window_s=600, daily_cap=100, daily_usd=0.03)
    c = make_client(guards=guards)
    assert c.post("/api/ask", json={"question": "q"}).status_code == 200  # ~ $0.02 Gemini + data
    assert c.post("/api/ask", json={"question": "q"}).status_code == 200  # spend now >= $0.03
    r = c.post("/api/ask", json={"question": "q"})
    assert r.status_code == 503 and r.json()["error"] == "cap"


def test_use_cache_flag_reaches_the_asker_and_server_time_is_returned(make_client):
    seen = []

    async def asker(q, skip_cache=False):
        seen.append(skip_cache)
        return events(), 5000.0

    c = make_client(asker)
    c.post("/api/ask", json={"question": "q"})
    body = c.post("/api/ask", json={"question": "q", "use_cache": False}).json()
    assert seen == [False, True]
    assert isinstance(body["server_ms"], int) and body["card"]["time"]["tools"] == "1.0"


def test_the_ask_log_record_keeps_the_cache_choice(make_client, caplog):
    caplog.set_level(logging.INFO, logger="patents_ui")
    make_client().post("/api/ask", json={"question": "q", "use_cache": False})
    asks = [json.loads(r.getMessage()) for r in caplog.records if '"message": "ask"' in r.getMessage()]
    assert asks and asks[-1]["use_cache"] is False


def test_config_shows_the_limits_in_force(make_client):
    limits = make_client(guards=g.Guards(per_visitor=0, daily_cap=300, daily_usd=5)).get("/api/config").json()["limits"]
    assert limits["per_visitor"] == 0 and limits["daily_questions"] == 300 and limits["daily_usd"] == 5


def test_facts_are_fetched_once_per_hour_and_failures_are_503(monkeypatch):
    monkeypatch.setitem(pricing.GEMINI_PRICES_PER_M, "test-flash", (1.5, 7.5))
    calls, now = [], [0.0]

    async def facts():
        calls.append(1)
        if len(calls) == 3:
            raise RuntimeError("api down")
        return {"lightweight_table": {"rows": len(calls)}}

    async def asker(q, skip_cache=False):
        return events(), 1.0

    c = TestClient(build_app(asker, model="test-flash", run_info={}, facts=facts, clock=lambda: now[0]))
    assert c.get("/api/facts").json() == {"lightweight_table": {"rows": 1}}
    now[0] = 3599
    assert c.get("/api/facts").json() == {"lightweight_table": {"rows": 1}}  # cached
    now[0] = 3601
    assert c.get("/api/facts").json() == {"lightweight_table": {"rows": 2}}
    now[0] = 7300  # refresh fails: the last good data is kept, and no new call for 60 s
    assert c.get("/api/facts").json() == {"lightweight_table": {"rows": 2}}
    assert c.get("/api/facts").json() == {"lightweight_table": {"rows": 2}} and len(calls) == 3
    now[0] = 7361
    assert c.get("/api/facts").json() == {"lightweight_table": {"rows": 4}}

    async def down():
        raise RuntimeError("api down")

    never = TestClient(build_app(asker, model="test-flash", run_info={}, facts=down, clock=lambda: now[0]))
    assert never.get("/api/facts").status_code == 503
    no_facts = TestClient(build_app(asker, model="test-flash", run_info={}))
    assert no_facts.get("/api/facts").status_code == 503
