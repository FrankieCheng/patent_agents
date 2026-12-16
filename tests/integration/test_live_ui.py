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

"""Live checks for the public demo UI. Skipped unless
PATENTS_UI_URL is set.

    PATENTS_UI_URL=https://patents-ui-....run.app PATENTS_API_URL=https://patents-api-....run.app \
        .venv/bin/python -m pytest tests/integration/test_live_ui.py -q --no-cov -s

Every question costs Gemini (~$0.004-0.02): the 8 samples (EN + 中文) + 3 cache runs ~ $0.13. The per-visitor limit
is off by default; its forged X-Forwarded-For test runs only when the page reports a limit and
PATENTS_UI_RATE_TEST=1. Results go to reports/live_ui_results.json (git-ignored).
"""

import json
import os
import re
import shutil
import subprocess  # noqa: S404 - gcloud for an identity token and Cloud Logging
import time
from pathlib import Path
from typing import Any

import httpx
import pytest

URL = os.environ.get("PATENTS_UI_URL", "").rstrip("/")
API_URL = os.environ.get("PATENTS_API_URL", "").rstrip("/")
pytestmark = pytest.mark.skipif(not URL, reason="PATENTS_UI_URL not set (live tests)")
PER_VISITOR = int(os.environ.get("UI_PER_VISITOR", "10"))
AUTH = os.environ.get("PATENTS_UI_AUTH") == "1"
RESULTS: dict[str, Any] = {"asked": 0}
# The page's sample questions (src/patents_ui/static/i18n.js), life-science patents chosen 23 Nov 2026.
SAMPLES = {
    "en_lookup": "What is patent US-10519146-B2 about, and what did the lookup cost?",
    "en_zh_title": "Show the Chinese title and abstract of CN-110997668-B and the cost of the lookup.",
    "en_claims": "Show the first claim of US-8946235-B2, and say how the text was read and what it cost.",
    "en_batch": "Look up US-8354509-B2, CN-102131828-B and CN-103702990-B and tell me the total BigQuery cost.",
    "zh_lookup": "专利 US-10519146-B2 讲的是什么？这次查询花了多少钱？",
    "zh_zh_title": "请查询专利 CN-110997668-B 的中文标题和摘要，并说明这次查询的费用。",
    "zh_claims": "显示 US-8946235-B2 的第一项权利要求，并说明文本如何读取、花了多少钱。",
    "zh_batch": "查询 US-8354509-B2、CN-102131828-B 和 CN-103702990-B，并告诉我 BigQuery 总费用。",
}
CACHE_QUESTION = "Look up patent US-8354509-B2 and give its title and the lookup cost."
LOOKUP_TOOLS = {"lookup_patent", "lookup_patents"}


def _gcloud(*args: str) -> str:
    gcloud = shutil.which("gcloud")
    assert gcloud, "gcloud not found"
    return subprocess.run([gcloud, *args], capture_output=True, text=True, check=True).stdout  # noqa: S603


@pytest.fixture(scope="module")
def http():
    # Public page: no Authorization header. PATENTS_UI_AUTH=1 adds an identity token, for re-tests while the page is
    # closed (invoker IAM check on).
    headers = {"Authorization": f"Bearer {_gcloud('auth', 'print-identity-token').strip()}"} if AUTH else {}
    with httpx.Client(base_url=URL, timeout=120, headers=headers) as c:
        yield c
    report = Path(__file__).resolve().parents[2] / "reports" / "live_ui_results.json"
    report.parent.mkdir(exist_ok=True)
    report.write_text(json.dumps(RESULTS, indent=2, ensure_ascii=False))


def _ask(http: httpx.Client, question: str, use_cache: bool = True) -> httpx.Response:
    forged = f"10.9.9.{RESULTS['asked'] % 250}"  # a different forged leading address on every request
    body = {"question": question, "use_cache": use_cache}
    r = http.post("/api/ask", json=body, headers={"X-Forwarded-For": forged})
    if r.status_code == 200:
        RESULTS["asked"] += 1
    return r


def test_page_opens_without_login_in_both_languages(http):
    page = http.get("/")
    assert page.status_code == 200 and 'id="lang"' in page.text and "i18n.js" in page.text
    i18n = http.get("/i18n.js")
    assert i18n.status_code == 200 and "专利数据服务" in i18n.text and "Patent data service" in i18n.text
    assert page.headers.get("cache-control") == "public, max-age=300"
    assert "frame-ancestors 'none'" in page.headers.get("content-security-policy", "")
    assert page.headers.get("x-content-type-options") == "nosniff"
    assert http.get("/openapi.json").status_code == 404


def test_long_question_is_refused_before_the_agent(http):
    r = http.post("/api/ask", json={"question": "x" * 501})
    assert r.status_code == 400 and r.json()["error"] == "too_long"


def test_oversized_request_body_is_refused(http):
    r = http.post(
        "/api/ask", content=b'{"question": "' + b"x" * 5000 + b'"}', headers={"Content-Type": "application/json"}
    )
    assert r.status_code == 413


def test_patents_api_stays_private():
    if not API_URL:
        pytest.skip("PATENTS_API_URL not set")
    assert httpx.get(f"{API_URL}/v1/patents/US-10519146-B2", timeout=30).status_code in (401, 403)


def test_config_shows_the_limits_and_facts_show_real_sizes(http):
    limits = http.get("/api/config").json()["limits"]
    RESULTS["limits"] = limits
    assert limits["daily_questions"] > 0 and limits["daily_usd"] > 0
    facts = http.get("/api/facts")
    assert facts.status_code == 200, facts.text
    f = facts.json()
    RESULTS["facts"] = f
    # compare with a live metadata read (free) and the manifest, made now with the tester's credentials
    from google.cloud import bigquery, storage

    bq = bigquery.Client(project="your-gcp-project")
    for key, table in (("public_table", "patents-public-data.patents.publications"),
                       ("lightweight_table", "your-gcp-project.patents_data.publications_meta")):  # fmt: skip
        t = bq.get_table(table)
        assert f[key]["rows"] == t.num_rows and f[key]["logical_bytes"] == t.num_bytes, key
        assert f[key]["physical_bytes"] == int(t._properties.get("numTotalPhysicalBytes") or 0), key
    blob = (
        storage.Client(project="your-gcp-project")
        .bucket("your-gcp-project-fulltext")
        .blob("manifest/perpatent_US.json")
    )
    manifest = json.loads(blob.download_as_bytes())
    assert f["full_text_files"]["objects"] == manifest["objects"]
    assert f["full_text_files"]["gzip_bytes"] == manifest["gzip_bytes"]
    assert f["lightweight_table"]["storage_usd_per_month"] > 0 and f["full_text_files"]["storage_usd_per_month"] > 0


@pytest.mark.parametrize("name", list(SAMPLES))
def test_sample_question_returns_answer_and_a_card_that_matches(http, name):
    r = _ask(http, SAMPLES[name])
    assert r.status_code == 200, r.text
    body = r.json()
    RESULTS[name] = {k: body[k] for k in ("card", "tool_calls", "checks", "total_ms", "error_code")}
    RESULTS[name]["answer"] = body["answer"]
    assert body["answer"].strip() and body["error_code"] is None
    assert body["checks"] == {"pass": True, "unmatched_numbers": []}
    card = body["card"]
    assert card["gemini"]["usd"] != "0.00" and float(card["time_s"]) > 0
    names = [t["name"] for t in body["tool_calls"]]
    kind = name.split("_", 1)[1]
    asked = set(re.findall(r"(?:US|CN)-\d+-[A-Z]\d?", SAMPLES[name]))
    args_text = json.dumps([t["args"] for t in body["tool_calls"]])
    assert all(n in args_text for n in asked), (asked, args_text)  # the agent looked up the patents that were asked
    if kind == "claims":
        calls = body["tool_calls"]
        assert names == ["get_full_text"] and calls[0]["args"].get("max_chars", 5000) <= 5000
        assert card["bigquery"] is None and card["storage"]["files"] == 1
    else:
        assert names and set(names) <= LOOKUP_TOOLS
        assert card["bigquery"] is not None and card["public_table"]["size"].endswith("GB")
    assert "time" in card and card["time"]["total"] == card["time_s"]


def test_cache_off_bills_then_cache_on_twice_hits():
    """AC-2 (revised 23 Nov): cache off -> billed and "cache skipped"; then cache on twice -> the second is a cache hit.
    Per cloud.google.com/bigquery/docs/cached-results ("Disabling retrieval of cached results"), a cache-off run
    overwrites (fills) the cached result, so the first cache-on run should already hit. Only the second is asserted,
    to allow for other cache misses (corrected 26 Nov; an earlier note said cache-off does not fill the cache)."""
    with httpx.Client(base_url=URL, timeout=120) as http:
        runs = [_ask(http, CACHE_QUESTION, use_cache=c) for c in (False, True, True)]
    assert all(r.status_code == 200 for r in runs), [r.text for r in runs]
    off, on1, on2 = (r.json()["card"]["bigquery"] for r in runs)
    RESULTS["cache_runs"] = {"off": off, "on1": on1, "on2": on2}
    assert off["cache_skipped"] is True and off["bytes"] > 0 and off["cache_hit"] is False
    assert on1["cache_skipped"] is False and on2["cache_skipped"] is False
    assert on2["cache_hit"] is True and on2["bytes"] == 0


def test_forged_forwarded_address_does_not_dodge_the_per_visitor_limit(http):
    if os.environ.get("PATENTS_UI_RATE_TEST") != "1":
        pytest.skip("set PATENTS_UI_RATE_TEST=1 (asks up to 10 paid questions)")
    if http.get("/api/config").json()["limits"]["per_visitor"] <= 0:
        pytest.skip("per-visitor limit is off by default")
    refused = None
    while RESULTS["asked"] < PER_VISITOR + 1:
        r = _ask(http, "Look up patent 12345.")  # cheapest question: one tool error, short answer
        if r.status_code != 200:
            refused = r
            break
    status = refused.status_code if refused else None
    RESULTS["rate_test"] = {"answered_before_refusal": RESULTS["asked"], "status": status}
    assert refused is not None and refused.status_code == 429 and refused.json()["error"] == "rate"
    assert RESULTS["asked"] == PER_VISITOR  # exactly the limit, although every request forged a new address
    assert int(refused.headers["Retry-After"]) > 0


def test_cards_equal_the_cards_rebuilt_from_the_logged_records():
    """AC-2: the card the page got = build_card(the `ask` record in Cloud Logging) for every question asked above."""
    from src.patents_ui.card import build_card

    asked = {k: v for k, v in RESULTS.items() if isinstance(v, dict) and "card" in v}
    if not asked or not shutil.which("gcloud"):
        pytest.skip("no answered sample questions in this run, or no gcloud")
    flt = ('resource.type="cloud_run_revision" AND resource.labels.service_name="patents-ui" '
           'AND jsonPayload.message="ask"')  # fmt: skip
    for _ in range(6):  # log lines can take a few seconds to arrive
        lines = json.loads(_gcloud("logging", "read", flt, "--project", "your-gcp-project", "--freshness", "15m",
                                   "--limit", "50", "--format", "json"))  # fmt: skip
        by_prompt = {ln["jsonPayload"]["prompt"]: ln["jsonPayload"] for ln in reversed(lines)}
        if all(SAMPLES[k] in by_prompt for k in asked):
            break
        time.sleep(10)
    for name, result in asked.items():
        record = by_prompt[SAMPLES[name]]
        assert build_card(record) == result["card"], name
