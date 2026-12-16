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

"""Sum the per-task stats files the per-patent job writes.

Usage: python3 src/data_build/job_stats.py <run-name> [--write-manifest]
       (reads gs://<bucket>/stats/<run-name>/*.json; --write-manifest saves the totals to gs://<bucket>/manifest/,
       which the API's bulk_package_info reads)
Compare `objects` with the export row count printed by bq_run.py for 20_export_us_fulltext.sql.
"""

import json
import os
import subprocess
import sys
import time

BUCKET = os.environ.get("PATENTS_FULLTEXT_BUCKET", "your-gcp-project-fulltext")
MANIFEST = "manifest/perpatent_US.json"


def main() -> None:
    run = sys.argv[1]
    write_manifest = "--write-manifest" in sys.argv[2:]
    out = subprocess.check_output(  # noqa: S603 - fixed command, run name from the operator
        ["gcloud", "storage", "cat", f"gs://{BUCKET}/stats/{run}/*.json"],  # noqa: S607 - gcloud from PATH
        text=True,
        stderr=subprocess.DEVNULL,
    )
    dec, i, rows = json.JSONDecoder(), 0, []
    while i < len(out):
        o, i = dec.raw_decode(out, i)
        rows.append(o)
        while i < len(out) and out[i].isspace():
            i += 1
    n = sum(r["objects"] for r in rows)
    raw = sum(r["raw_bytes"] for r in rows)
    gz = sum(r["gzip_bytes"] for r in rows)
    wall = max(r["end"] for r in rows) - min(r["start"] for r in rows)
    rates = sorted(r["objects_per_s"] for r in rows)
    print(
        f"tasks={len(rows)} threads/task={rows[0]['threads']} objects={n:,} retries={sum(r['retries'] for r in rows)}"
    )
    print(f"raw={raw / 1e9:.2f} GB gzip={gz / 1e9:.2f} GB (x{raw / gz:.2f}) avg gzip/object={gz / n / 1024:.1f} KB")
    print(
        f"wall (first start -> last end)={wall:.0f}s overall rate={n / wall:,.0f} objects/s; "
        f"per task median rate={rates[len(rates) // 2]} obj/s"
    )
    if write_manifest:
        manifest = {
            "objects": n,
            "raw_bytes": raw,
            "gzip_bytes": gz,
            "run": run,
            "built_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(max(r["end"] for r in rows))),
            "location": f"gs://{BUCKET}/perpatent/US/",
        }
        subprocess.run(  # noqa: S603 - fixed command
            ["gcloud", "storage", "cp", "-", f"gs://{BUCKET}/{MANIFEST}"],  # noqa: S607 - gcloud from PATH
            input=json.dumps(manifest, indent=1),
            text=True,
            check=True,
        )
        print(f"manifest written: gs://{BUCKET}/{MANIFEST}")


if __name__ == "__main__":
    main()
