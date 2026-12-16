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

"""Live checks AC-1..AC-6 against the deployed service (track patents_api_mcp_20261121).

Skipped unless PATENTS_API_URL is set, so scripts/check.sh stays offline. Each run bills a few hundred MB of
BigQuery at most (batch of 20 spread patents ~336 MB on the first run; repeats hit BigQuery's 24 h result cache).

    PATENTS_API_URL=https://patents-api-....run.app .venv/bin/python -m pytest tests/integration -q --no-cov -s

The identity token comes from PATENTS_API_TOKEN, or else `gcloud auth print-identity-token`. Measured numbers are
written to reports/live_results.json (git-ignored) for the session log.
"""

import json
import os
import shutil
import subprocess  # noqa: S404 - runs gcloud for an identity token
import time
from pathlib import Path
from typing import Any

import anyio
import httpx
import pytest

from src.patents_api import pricing

URL = os.environ.get("PATENTS_API_URL", "").rstrip("/")
pytestmark = pytest.mark.skipif(not URL, reason="PATENTS_API_URL not set (live tests)")

US = "US-11809674-B2"
DATA = Path(__file__).parent / "data"
CN = (DATA / "nearby_sample.txt").read_text().split()[0]
SPREAD = (DATA / "spread_sample.txt").read_text().split()
RESULTS: dict[str, Any] = {}

# Known sizes (BigQuery table metadata and the build manifest, 21 Nov 2026).
TABLE_ROWS = 173_516_400
TABLE_LOGICAL_BYTES = 189_488_848_256
FULLTEXT_OBJECTS = 22_321_846
FULLTEXT_GZIP_BYTES = 265_083_430_153


@pytest.fixture(scope="module")
def token() -> str:
    if os.environ.get("PATENTS_API_TOKEN"):
        return os.environ["PATENTS_API_TOKEN"]
    gcloud = shutil.which("gcloud")
    assert gcloud, "gcloud not found and PATENTS_API_TOKEN not set"
    out = subprocess.run([gcloud, "auth", "print-identity-token"], capture_output=True, text=True, check=True)  # noqa: S603
    return out.stdout.strip()


@pytest.fixture(scope="module")
def http(token: str):
    with httpx.Client(base_url=URL, headers={"Authorization": f"Bearer {token}"}, timeout=60) as c:
        yield c
    report = Path(__file__).resolve().parents[2] / "reports" / "live_results.json"
    report.parent.mkdir(exist_ok=True)
    report.write_text(json.dumps(RESULTS, indent=2))


def _get(http: httpx.Client, name: str, path: str, **params: Any) -> dict[str, Any]:
    started = time.perf_counter()
    r = http.get(path, params=params)
    assert r.status_code == 200, r.text
    body = r.json()
    _record(name, body, started)
    return body


def _assert_real_bill(bq: dict[str, Any], at_least: float = 10e6) -> None:
    """One BigQuery job; 0 bytes only when BigQuery answered from its 24 h result cache, else a real bill of at least
    the 10 MB minimum (or `at_least`) and below 1 GB."""
    assert len(bq["job_ids"]) == 1
    assert bq["cache_hit"] == (bq["bytes_billed"] == 0)
    if not bq["cache_hit"]:
        assert at_least <= bq["bytes_billed"] < 1e9


def _record(name: str, body: dict[str, Any], started: float) -> None:
    m = body["metrics"]
    RESULTS[name] = {
        "client_ms": round((time.perf_counter() - started) * 1000),
        "bigquery": m["bigquery"],
        "raw_table_bytes_estimate": (m["raw_table_comparison"] or {}).get("bytes_billed_estimate"),
        "storage": m["storage"],
        "response": m["response"],
        "timing_ms": m["timing_ms"],
    }


@pytest.mark.parametrize("number", [US, CN])
def test_ac1_lookup_bills_megabytes_not_the_raw_table(http, number):
    body = _get(http, f"ac1_lookup_{number}", f"/v1/patents/{number}")
    patent = body["data"]["patent"]
    assert body["data"]["found"] is True and patent["publication_number"] == number
    assert {"title_en", "title_zh", "cpc_codes", "assignees", "publication_date"} <= patent.keys()
    m = body["metrics"]
    _assert_real_bill(m["bigquery"])
    assert m["raw_table_comparison"]["bytes_billed_estimate"] > 40e9  # raw columns without abstract: ~44 GB


def test_ac1_lookup_with_abstract_compares_to_the_250_gb_raw_scan(http):
    body = _get(http, "ac1_lookup_abstract", f"/v1/patents/{US}", include_abstract="true")
    assert body["data"]["patent"]["abstract_en"]
    m = body["metrics"]
    _assert_real_bill(m["bigquery"])
    assert m["raw_table_comparison"]["bytes_billed_estimate"] > 200e9


def test_ac2_full_text_us_reads_one_file_and_no_bigquery(http):
    body = _get(http, "ac2_fulltext_us", f"/v1/patents/{US}/fulltext")
    sections = body["data"]["sections"]
    assert sections["claims"]["chars"] > 0 and sections["description"]["chars"] > 0
    assert body["metrics"]["bigquery"] is None
    assert body["metrics"]["storage"]["objects_read"] == 1


def test_ac2_full_text_cn_says_no_text_in_source(http):
    body = _get(http, "ac2_fulltext_cn", f"/v1/patents/{CN}/fulltext", compare_raw="false")
    assert body["data"]["found"] is False and "US patents only" in body["data"]["message"]
    assert body["metrics"]["storage"] is None


def test_ac3_batch_of_20_spread_patents(http):
    numbers = SPREAD[:20]
    started = time.perf_counter()
    r = http.post("/v1/patents:batchGet", json={"publication_numbers": numbers})
    assert r.status_code == 200, r.text
    body = r.json()
    _record("ac3_batch_20_spread", body, started)
    assert body["data"]["requested"] == 20 and body["data"]["found"] == 20 and body["data"]["missing"] == []
    _assert_real_bill(body["metrics"]["bigquery"], at_least=100e6)  # 20 spread patents: ~336 MB uncached


def test_ac4_bulk_package_sizes_match_metadata_and_manifest(http):
    body = _get(http, "ac4_bulk_both", "/v1/bulk-package-info", scope="both")
    d = body["data"]
    table, text = d["parts"]["lightweight_table"], d["parts"]["full_text"]
    assert (table["rows"], table["logical_bytes"]) == (TABLE_ROWS, TABLE_LOGICAL_BYTES)
    assert (text["objects"], text["gzip_bytes"]) == (FULLTEXT_OBJECTS, FULLTEXT_GZIP_BYTES)
    assert d["total_package_bytes"] == table["physical_bytes"] + FULLTEXT_GZIP_BYTES
    expected = round(pricing.transfer_to_china_cost_usd(d["total_package_bytes"]), 2)
    assert d["transfer_to_china_cost_usd_per_copy"] == expected


def test_ac5_mcp_lists_tools_and_call_matches_rest(http, token):
    async def run() -> tuple[list[Any], dict[str, Any]]:
        from mcp import Client
        from mcp.client.streamable_http import streamable_http_client

        async with httpx2_client(token) as hc:
            async with Client(streamable_http_client(f"{URL}/mcp", http_client=hc)) as client:
                tools = (await client.list_tools()).tools
                result = await client.call_tool("bulk_package_info", {"scope": "lightweight_table"})
                return tools, result.structured_content

    tools, mcp_body = anyio.run(run)
    legacy = {"lookup_patent", "lookup_patents", "get_full_text", "bulk_package_info"}  # 21 Nov tools, kept
    v1 = {
        "resolve_patent",
        "get_timeline",
        "get_holder",
        "get_family",
        "get_citations",
        "get_cited_by",
        "get_similar",
        "get_text",
        "get_xml",
        "get_examination",
        "get_meta",
    }  # 3 Dec: the 9-case API (src/patents_api/v1/routes.py)
    assert {t.name for t in tools} == legacy | v1
    assert all(t.description for t in tools)
    rest_body = _get(http, "ac5_rest_bulk_table", "/v1/bulk-package-info", scope="lightweight_table")
    assert mcp_body["data"] == rest_body["data"]


def httpx2_client(token: str):
    import httpx2

    return httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=60)


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer not-a-token"}])
def test_ac6_requests_without_a_valid_token_are_rejected(headers):
    r = httpx.get(f"{URL}/v1/patents/{US}", headers=headers, timeout=30)
    assert r.status_code in (401, 403)
