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

import anyio
import pytest
from fastapi.testclient import TestClient
from mcp.server.mcpserver.exceptions import ToolError

from src.patents_api.main import build_app, build_mcp
from src.patents_api.service import PatentService
from src.patents_api.store import PatentStore
from tests.unit.fakes import FakeBigQuery, FakeStorage, gz_json

US = "US-11809674-B2"
PATENTS = {US: {"publication_number": US, "country_code": "US", "title_en": "A device"}}
OBJECTS = {
    f"perpatent/US/{US}.json.gz": gz_json({"title": "A device", "claims": "1. A device.", "description": "Text."}),
    "manifest/perpatent_US.json": b'{"objects": 1, "raw_bytes": 10, "gzip_bytes": 5}',
}
MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


@pytest.fixture
def service():
    return PatentService(PatentStore(FakeBigQuery(PATENTS), FakeStorage(dict(OBJECTS))))


@pytest.fixture
def client(service):
    with TestClient(build_app(service)) as c:
        yield c


def test_healthz(client):
    assert client.get("/healthz").json() == {"ok": True}


def test_rest_lookup_returns_data_and_metrics(client):
    body = client.get(f"/v1/patents/{US}", params={"include_abstract": "false"}).json()
    assert body["data"]["found"] is True
    assert body["metrics"]["bigquery"]["bytes_billed"] > 0


def test_rest_fulltext_sections_query(client):
    body = client.get(f"/v1/patents/{US}/fulltext", params=[("sections", "claims"), ("compare_raw", "false")]).json()
    assert list(body["data"]["sections"]) == ["claims"]


def test_rest_batch_and_bulk(client):
    batch = client.post("/v1/patents:batchGet", json={"publication_numbers": [US, "EP-1-B1"]}).json()
    assert batch["data"]["missing"] == ["EP-1-B1"]
    bulk = client.get("/v1/bulk-package-info", params={"scope": "full_text"}).json()
    assert bulk["data"]["parts"]["full_text"]["objects"] == 1


@pytest.mark.parametrize(
    ("method", "path", "kwargs"),
    [
        ("get", "/v1/patents/bad-number", {}),
        ("get", f"/v1/patents/{US}/fulltext", {"params": {"sections": "figures"}}),
        ("post", "/v1/patents:batchGet", {"json": {"publication_numbers": [US] * 101}}),
        ("get", "/v1/bulk-package-info", {"params": {"scope": "all"}}),
    ],
)
def test_rest_bad_input_is_400(client, method, path, kwargs):
    r = getattr(client, method)(path, **kwargs)
    assert r.status_code == 400 and "error" in r.json()


def test_mcp_lists_the_four_tools(service):
    tools = anyio.run(build_mcp(service).list_tools)
    assert sorted(t.name for t in tools) == ["bulk_package_info", "get_full_text", "lookup_patent", "lookup_patents"]
    assert all(t.description for t in tools)


def test_mcp_call_matches_rest(service, client):
    result = anyio.run(build_mcp(service).call_tool, "lookup_patent", {"publication_number": US, "compare_raw": False})
    payload = result.structured_content
    rest = client.get(f"/v1/patents/{US}", params={"compare_raw": "false"}).json()
    assert payload["data"] == rest["data"]
    assert payload["metrics"]["bigquery"]["bytes_billed"] == rest["metrics"]["bigquery"]["bytes_billed"]


def test_mcp_over_http_endpoint(client):
    init = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}},
    }
    r = client.post("/mcp", headers=MCP_HEADERS, content=json.dumps(init))
    assert r.status_code == 200, r.text
    listed = client.post(
        "/mcp", headers=MCP_HEADERS, content=json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    )
    assert listed.status_code == 200, listed.text
    assert len(listed.json()["result"]["tools"]) == 4


def test_mcp_bad_input_is_tool_error_with_reason(service):
    with pytest.raises(ToolError, match="not a publication number"):
        anyio.run(build_mcp(service).call_tool, "lookup_patent", {"publication_number": "bad"})


def test_mcp_bad_input_over_http_is_error_result(client):
    call = {
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {"name": "lookup_patent", "arguments": {"publication_number": "bad"}},
    }
    r = client.post("/mcp", headers=MCP_HEADERS, content=json.dumps(call))
    result = r.json()["result"]
    assert result["isError"] is True and "not a publication number" in result["content"][0]["text"]


def _mcp_call(client, headers, arguments):
    init = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}},
    }
    client.post("/mcp", headers=headers, content=json.dumps(init))
    params = {"name": "lookup_patent", "arguments": arguments}
    call = {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": params}
    r = client.post("/mcp", headers=headers, content=json.dumps(call))
    assert r.status_code == 200, r.text
    return r.json()["result"]["structuredContent"]


@pytest.mark.parametrize(
    ("extra", "cached"), [({}, True), ({"X-Skip-Cache": "1"}, False), ({"X-Skip-Cache": "0"}, True)]
)
def test_mcp_skip_cache_header_sets_use_query_cache(service, client, extra, cached):
    out = _mcp_call(client, {**MCP_HEADERS, **extra}, {"publication_number": US})
    real = [cfg for _, cfg in service._store._bq.queries if not cfg.dry_run]
    assert real[-1].use_query_cache is cached
    assert out["metrics"]["bigquery"]["cache_skipped"] is (not cached)


def test_rest_use_cache_param_and_data_facts(service, client):
    client.get(f"/v1/patents/{US}", params={"use_cache": "false"})
    real = [cfg for _, cfg in service._store._bq.queries if not cfg.dry_run]
    assert real[-1].use_query_cache is False
    facts = client.get("/v1/data-facts").json()
    assert facts["full_text_files"]["objects"] == 1 and facts["lightweight_table"]["rows"] == 173_516_400


def test_mcp_context_parameter_is_not_in_the_tool_schemas(service):
    tools = anyio.run(build_mcp(service).list_tools)
    for t in tools:
        assert "ctx" not in t.input_schema.get("properties", {}), t.name


def test_mcp_skip_cache_header_applies_to_batch_lookups(service, client):
    init = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}},
    }
    headers = {**MCP_HEADERS, "X-Skip-Cache": "1"}
    client.post("/mcp", headers=headers, content=json.dumps(init))
    params = {"name": "lookup_patents", "arguments": {"publication_numbers": [US]}}
    r = client.post("/mcp", headers=headers, content=json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                                                  "params": params}))  # fmt: skip
    assert r.json()["result"]["structuredContent"]["metrics"]["bigquery"]["cache_skipped"] is True
    real = [cfg for _, cfg in service._store._bq.queries if not cfg.dry_run]
    assert real[-1].use_query_cache is False
