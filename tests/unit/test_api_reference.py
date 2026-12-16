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

"""The explorer page's API reference file must match the API's own OpenAPI document (re-export when it fails)."""

import json

from src.patents_ui import api_reference


def test_api_reference_file_is_current() -> None:
    on_disk = json.loads(api_reference.OUT.read_text(encoding="utf-8"))
    assert on_disk == api_reference.build(), "run: .venv/bin/python -m src.patents_ui.api_reference"


def test_reference_covers_all_cases_and_switches() -> None:
    ref = api_reference.build()["endpoints"]
    assert {"timeline", "holder", "family", "citations", "cited-by", "similar", "text", "xml", "examination",
            "resolve", "meta"} <= set(ref)  # fmt: skip
    switches = {(k, p["name"]) for k, e in ref.items() for p in e["params"] if p["switch"]}
    assert {("timeline", "include_bookkeeping"), ("holder", "context"), ("similar", "method"),
            ("similar", "exclude_family"), ("examination", "include_text")} == switches  # fmt: skip
    assert all(p["description"] for e in ref.values() for p in e["params"])


def test_reference_defaults_and_errors() -> None:
    """The page starts with the API's defaults (3 Dec decision), so the panel's default column matches what it sends."""
    full = api_reference.build()
    defaults = {(k, p["name"]): p["default"] for k, e in full["endpoints"].items() for p in e["params"]}
    assert defaults[("holder", "context")] is False
    assert defaults[("examination", "include_text")] is False
    assert defaults[("text", "part")] == "claims"
    assert set(full["errors"]) == {"400", "404", "409", "503"}


def test_reference_has_chinese_for_every_endpoint_and_parameter() -> None:
    full = api_reference.build()
    for key, ep in full["endpoints"].items():
        assert ep["zh"]["summary"] and ep["zh"]["description"], key
        assert all(ep["zh"]["params"][prm["name"]] for prm in ep["params"]), key
    assert set(full["errors_zh"]) == set(full["errors"])
