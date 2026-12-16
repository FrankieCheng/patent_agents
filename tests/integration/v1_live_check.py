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

"""Live check of the v1 API against a real build (BigQuery + Cloud Storage), in-process (no deploy).

Usage (requires gcloud ADC with access to your-gcp-project):
  PATENTS_BUILD_ID=patents_data_b20261203 .venv/bin/python tests/integration/v1_live_check.py [--out file.json]

Calls every endpoint for a few real patents (US, CN, EP, JP) and number forms, prints status, the main counts and
what each call billed / took. Nothing is faked: results are what the service returns.
"""

import argparse
import json
import time

from fastapi.testclient import TestClient
from google.cloud import bigquery, storage

from src.patents_api.main import build_app
from src.patents_api.service import PatentService
from src.patents_api.store import Config, PatentStore
from src.patents_api.v1.data import Data
from src.patents_api.v1.service import V1Service

PROJECT = "your-gcp-project"
CALLS = [
    ("/v1/meta", None),
    ("/v1/resolve/US 2017/0307297 A1", None),
    ("/v1/resolve/ZL201880047910.X", None),
    ("/v1/resolve/15/984,855", None),
    ("/v1/resolve/EP 3630761?match=all", None),
    ("/v1/patents/US-10519146-B2/timeline", "timeline"),
    ("/v1/patents/CN110997668B/timeline", "timeline"),
    ("/v1/patents/US-10519146-B2/holder?context=true", "holder"),
    ("/v1/patents/CN-110997668-B/holder?context=true", "holder"),
    ("/v1/patents/CN-110997668-B/family", "family"),
    ("/v1/patents/EP-3630761-B1/citations", "citations"),
    ("/v1/patents/CN-110997668-B/citations", "citations"),
    ("/v1/patents/US-10519146-B2/cited-by", "cited_by"),
    ("/v1/patents/US-10519146-B2/similar", "similar"),
    ("/v1/patents/US-10519146-B2/similar?method=vector", "similar"),
    ("/v1/patents/US-10519146-B2/text?part=claims", "text"),
    ("/v1/patents/CN-110997668-B/text?part=claims", "text"),
    ("/v1/patents/US-10519146-B2/examination?include_text=false", "examination"),
    ("/v1/patents/CN-110997668-B/examination", "examination"),
    ("/v1/patents/US-10519146-B2/xml", "xml"),
    ("/v1/patents/CN-110997668-C/timeline", "not_found_case"),
    ("/v1/resolve/CN-110997668-C", "not_found_case"),
    ("/v1/patents/hello/timeline", "bad_input"),
]


def summary(case: str | None, body: dict) -> dict:
    d = body.get("data") or {}
    if case == "timeline":
        return {
            "derived_events": len((d.get("application_events") or {}).get("derived", [])),
            "us_events_total": ((d.get("application_events") or {}).get("us_events") or {}).get("total"),
            "legal_events": len((d.get("legal_events") or {}).get("items", []) or []),
            "legal_status": (d.get("legal_events") or {}).get("status"),
            "priority": (d.get("priority_applications") or {}).get("total"),
            "claiming_total": (d.get("applications_claiming_priority") or {}).get("total"),
        }
    if case == "holder":
        ctx = d.get("assignee_context") or {}
        return {
            "inventors": len(d["inventors"]["names"]),
            "inventor_source": d["inventors"]["source"],
            "assignee": d["assignee_as_last_published"]["original"]["names"][:2],
            "family_owner_countries": sorted((ctx.get("family_owners") or {}).get("by_country", {}).keys()),
            "us_changes": len((ctx.get("us_ownership_changes") or {}).get("items", [])),
        }
    if case == "family":
        return {"total": d["members"]["total"], "countries": d.get("countries", [])[:5]}
    if case == "citations":
        return {
            "patent_total": d["patent_citations"]["total"],
            "patent_source": d["patent_citations"]["source"],
            "npl_total": d["non_patent_citations"]["total"],
            "npl_with_doi_on_page": sum(1 for c in d["non_patent_citations"]["items"] if c["doi"]),
        }
    if case == "cited_by":
        return {"summary": d.get("summary")}
    if case == "similar":
        return {
            "method": d.get("method"),
            "total": d.get("total"),
            "status": d.get("status"),
            "first": (d.get("items") or [None])[0],
        }
    if case == "text":
        return {
            k: {
                "chars": v.get("chars"),
                "source": v.get("source"),
                "from": v.get("from_publication"),
                "status": v.get("status"),
            }
            for k, v in d.items()
        }
    if case == "examination":

        def tot(k: str) -> object:
            v = d.get(k) or {}
            return v.get("total", v.get("status"))

        return {
            "events": tot("events"),
            "office_actions": tot("office_actions"),
            "examiner_citations": tot("examiner_citations"),
            "responses": len((d.get("responses") or {}).get("items", [])),
        }
    return {}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    a = ap.parse_args()
    bq, gcs = bigquery.Client(project=PROJECT), storage.Client(project=PROJECT)
    app = build_app(PatentService(PatentStore(bq, gcs, Config(project=PROJECT))), V1Service(Data(bq, gcs)))
    results = []
    with TestClient(app) as client:
        for path, case in CALLS:
            t0 = time.perf_counter()
            r = client.get(path)
            ms = round((time.perf_counter() - t0) * 1000)
            row: dict = {"path": path, "http": r.status_code, "wall_ms": ms}
            if case == "xml" and r.status_code == 200:
                row["xml_chars"] = len(r.text)
                row["xml_head"] = r.text[:160]
            else:
                body = r.json()
                if r.status_code == 200 and isinstance(body, dict) and "usage" in body:
                    u = body["usage"]["bigquery"]
                    row["queries"] = u["queries"]
                    row["mb_processed"] = round(u["bytes_processed"] / 1e6, 1)
                    row["resolved"] = body.get("resolved")
                    row["summary"] = summary(case, body)
                    row["as_of"] = body.get("as_of")
                else:
                    row["body"] = body if len(json.dumps(body)) < 600 else str(body)[:600]
            results.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(results, fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
