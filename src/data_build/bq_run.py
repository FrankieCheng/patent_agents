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

"""Minimal BigQuery REST runner using a gcloud access token (no client library, no ADC).

Usage:
  python3 src/data_build/bq_run.py --sql-file <file.sql> [--dry] [--project P] [--dest dataset.table] [--max-rows N]

Prints job stats (bytes processed / billed, cost at on-demand price, slot ms, wall time) and result rows as TSV.
Always dry-run first to see the bytes a query will bill.
"""

import argparse
import json
import os
import subprocess
import time
import urllib.error
import urllib.request

PRICE_PER_TIB = 6.25  # BigQuery on-demand, US multi-region, USD
DEFAULT_PROJECT = os.environ.get("PATENTS_PROJECT", "your-gcp-project")


def token() -> str:
    return subprocess.check_output(  # noqa: S603 - fixed command, no user input
        ["gcloud", "auth", "print-access-token"],  # noqa: S607 - gcloud from PATH by design
        text=True,
        stderr=subprocess.DEVNULL,
    ).strip()


def call(method: str, url: str, tok: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(  # noqa: S310 - fixed https BigQuery endpoint
        url, data=data, method=method, headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}
    )
    try:
        # Reason: url is always the fixed https://bigquery.googleapis.com base built in main(), never user input.
        # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected
        with urllib.request.urlopen(req) as r:  # noqa: S310 - fixed https BigQuery endpoint
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"HTTP {e.code}: {e.read().decode()[:2000]}") from e


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sql-file", required=True)
    ap.add_argument("--project", default=DEFAULT_PROJECT)
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--dest", help="dataset.table to write results (WRITE_TRUNCATE)")
    ap.add_argument("--max-rows", type=int, default=200)
    a = ap.parse_args()
    with open(a.sql_file, encoding="utf-8") as fh:
        sql = fh.read()
    tok = token()
    base = f"https://bigquery.googleapis.com/bigquery/v2/projects/{a.project}"
    cfg: dict = {"query": {"query": sql, "useLegacySql": False}, "dryRun": a.dry}
    if a.dest:
        ds, tb = a.dest.split(".")
        cfg["query"]["destinationTable"] = {"projectId": a.project, "datasetId": ds, "tableId": tb}
        cfg["query"]["writeDisposition"] = "WRITE_TRUNCATE"
    t0 = time.time()
    job = call("POST", f"{base}/jobs", tok, {"configuration": cfg, "jobReference": {"location": "US"}})
    if a.dry:
        b = int(job["statistics"]["totalBytesProcessed"])
        print(f"DRY RUN bytes={b:,} ({b / 1e9:.2f} GB) est_cost=${b / 2**40 * PRICE_PER_TIB:.4f}")
        return
    jid = job["jobReference"]["jobId"]
    while job["status"]["state"] != "DONE":
        time.sleep(2)
        job = call("GET", f"{base}/jobs/{jid}?location=US", tok)
    if "errorResult" in job["status"]:
        raise SystemExit(f"JOB ERROR: {job['status']['errorResult']}")
    q = job["statistics"].get("query", {})
    billed = int(q.get("totalBytesBilled", 0))
    proc = int(q.get("totalBytesProcessed", 0))
    print(
        f"job={jid} processed={proc:,} ({proc / 1e9:.2f} GB) billed={billed:,} ({billed / 1e9:.2f} GB) "
        f"cost=${billed / 2**40 * PRICE_PER_TIB:.4f} slot_ms={q.get('totalSlotMs')} wall={time.time() - t0:.1f}s"
    )
    export = q.get("exportDataStatistics")
    if export:
        print(f"export files={export.get('fileCount')} rows={export.get('rowCount')}")
    if a.dest or q.get("statementType") not in (None, "SELECT"):
        return
    res = call("GET", f"{base}/queries/{jid}?location=US&maxResults={a.max_rows}", tok)
    print("\t".join(f["name"] for f in res["schema"]["fields"]))
    for r in res.get("rows", []):
        print("\t".join("" if c["v"] is None else str(c["v"]) for c in r["f"]))


if __name__ == "__main__":
    main()
