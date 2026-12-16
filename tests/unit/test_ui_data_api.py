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

"""Explorer pass-through on the demo page server: allowed paths and options only, daily caps, errors."""

from typing import Any

from fastapi.testclient import TestClient

from src.patents_ui import app as ui


async def _asker(question: str, skip_cache: bool) -> tuple[list[Any], float]:  # not used by these tests
    return [], 0.0


def make(calls: list, status: int = 200, fail: bool = False) -> TestClient:
    async def fetch(path: str, params: dict[str, str]) -> tuple[int, bytes, str, dict[str, str]]:
        if fail:
            raise RuntimeError("down")
        calls.append((path, params))
        return status, b'{"ok": true}', "application/json", {"x-cost-usd-estimate": "0.000700"}

    return TestClient(ui.build_app(_asker, model="m", run_info={}, data_api=fetch))


def test_forwards_allowed_path_and_options_only() -> None:
    calls: list = []
    c = make(calls)
    r = c.get("/api/v1/patents/CN110997668B/holder?context=true&evil=1&page_size=20")
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert r.headers["x-cost-usd-estimate"] == "0.000700"  # XML cost headers reach the page
    assert calls == [("patents/CN110997668B/holder", {"context": "true", "page_size": "20"})]


def test_refuses_other_paths() -> None:
    calls: list = []
    c = make(calls)
    for path in ("/api/v1/patents:batchGet", "/api/v1/data-facts", "/api/v1/patents/X/delete", "/api/v1/mcp"):
        assert c.get(path).status_code == 404
    assert calls == []


def test_status_passes_through_and_failure_is_502() -> None:
    assert make([], status=404).get("/api/v1/resolve/XX-1").status_code == 404
    assert make([], fail=True).get("/api/v1/meta").status_code == 502


def test_daily_caps(monkeypatch: Any) -> None:
    monkeypatch.setattr(ui, "DATA_DAILY_CAP", 3)
    monkeypatch.setattr(ui, "VECTOR_DAILY_CAP", 1)
    calls: list = []
    c = make(calls)
    assert c.get("/api/v1/patents/US-1-B2/similar?method=vector").status_code == 200
    assert c.get("/api/v1/patents/US-1-B2/similar?method=vector").status_code == 503  # vector cap
    assert c.get("/api/v1/meta").status_code == 200
    assert c.get("/api/v1/meta").status_code == 200
    assert c.get("/api/v1/meta").status_code == 503  # daily cap (3 calls counted)


def test_explorer_page_served() -> None:
    r = make([]).get("/explorer.html")
    assert r.status_code == 200 and "explorer.js" in r.text
