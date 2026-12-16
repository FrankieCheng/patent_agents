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

"""Export the v1 API reference (endpoints, parameters, descriptions) from the API's own OpenAPI document to the
explorer page, so the page never drifts from the API. tests/unit/test_api_reference.py fails when the file is stale.

Run from the repo root:  .venv/bin/python -m src.patents_ui.api_reference
"""

import json
from pathlib import Path
from typing import Any

OUT = Path(__file__).parent / "static" / "api_reference.json"


def build() -> dict[str, Any]:
    from src.patents_api.main import build_app
    from src.patents_api.v1.service import V1Service

    spec = build_app(service=None, v1=V1Service(data=None)).openapi()  # type: ignore[arg-type]
    endpoints: dict[str, Any] = {}
    for path, ops in spec["paths"].items():
        if not path.startswith("/v1/") or "get" not in ops:
            continue
        if "{publication_number}" in path or path in ("/v1/data-facts", "/v1/bulk-package-info"):
            continue  # older demo endpoints (agent page), not part of the 9-case API
        op = ops["get"]
        key = path.rstrip("/").split("/")[-1] if path.startswith("/v1/patents/") else path.split("/")[2]
        params = []
        for prm in op.get("parameters", []):
            sch = prm.get("schema", {})
            any_of = sch.get("anyOf", [])
            params.append(
                {
                    "name": prm["name"],
                    "in": prm["in"],
                    "required": prm.get("required", False),
                    "default": sch.get("default"),
                    "type": sch.get("type") or next((a.get("type") for a in any_of if a.get("type") != "null"), None),
                    "enum": sch.get("enum"),
                    "switch": bool(sch.get("x-switch")),
                    "description": prm.get("description") or sch.get("description", ""),
                }
            )
        endpoints[key] = {
            "method": "GET",
            "path": path,
            "summary": op.get("summary", ""),
            "description": op.get("description", ""),
            "params": params,
        }
    from src.patents_api.v1.routes import DOC_ZH, ERRORS, ERRORS_ZH, P_ZH, SUMMARY_ZH

    for key, ep in endpoints.items():  # Chinese texts for the panel's 中文 mode, next to the English ones
        ep["zh"] = {
            "summary": SUMMARY_ZH.get(key, ""),
            "description": DOC_ZH.get(key.replace("-", "_"), ""),
            "params": {prm["name"]: P_ZH.get(prm["name"], "") for prm in ep["params"]},
        }
    return {
        "source": "patents_api v1 OpenAPI document",
        "version": spec["info"]["version"],
        "endpoints": endpoints,
        "errors": ERRORS,
        "errors_zh": ERRORS_ZH,
    }


def main() -> None:
    OUT.write_text(json.dumps(build(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
