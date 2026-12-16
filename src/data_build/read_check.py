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

"""Spot check: read N random per-patent full-text files from this machine and time each read.

Usage: python3 src/data_build/read_check.py <n> [prefix]

Reads use one kept-alive HTTPS connection (as an API server would) and download the gzip bytes as stored.
Names are sampled from the first 20,000 objects of the listing.
"""

import gzip
import http.client
import json
import os
import random
import statistics
import subprocess
import sys
import time
import urllib.parse

BUCKET = os.environ.get("PATENTS_FULLTEXT_BUCKET", "your-gcp-project-fulltext")
HOST = "storage.googleapis.com"


def gcloud_token() -> str:
    return subprocess.check_output(  # noqa: S603 - fixed command, no user input
        ["gcloud", "auth", "print-access-token"],  # noqa: S607 - gcloud from PATH by design
        text=True,
        stderr=subprocess.DEVNULL,
    ).strip()


def get_json(conn: http.client.HTTPSConnection, path: str, headers: dict[str, str]) -> dict:
    conn.request("GET", path, headers=headers)
    resp = conn.getresponse()
    body = resp.read()
    if resp.status != 200:
        raise SystemExit(f"HTTP {resp.status} for {path}: {body[:300]!r}")
    return json.loads(body)


def list_names(conn: http.client.HTTPSConnection, headers: dict[str, str], prefix: str, limit: int) -> list[str]:
    names: list[str] = []
    page = None
    while len(names) < limit:
        q = {"prefix": prefix, "maxResults": 1000, "fields": "items(name),nextPageToken"}
        if page:
            q["pageToken"] = page
        r = get_json(conn, f"/storage/v1/b/{BUCKET}/o?" + urllib.parse.urlencode(q), headers)
        names += [i["name"] for i in r.get("items", [])]
        page = r.get("nextPageToken")
        if not page:
            break
    return names


def main() -> None:
    n = int(sys.argv[1])
    prefix = sys.argv[2] if len(sys.argv) > 2 else "perpatent/US/"
    headers = {"Authorization": f"Bearer {gcloud_token()}"}
    # Reason: HTTPS to the fixed host storage.googleapis.com with default certificate checks.
    # nosemgrep: python.lang.security.audit.httpsconnection-detected.httpsconnection-detected
    conn = http.client.HTTPSConnection(HOST)
    names = list_names(conn, headers, prefix, 20000)  # also warms up the connection (TLS handshake)
    random.seed(7)
    picks = random.sample(names, n)  # noqa: S311 - sampling for a timing check, not security
    lat, sizes = [], []
    for name in picks:
        t = time.time()
        conn.request("GET", f"/{BUCKET}/{urllib.parse.quote(name)}", headers={**headers, "Accept-Encoding": "gzip"})
        resp = conn.getresponse()
        data = resp.read()
        if resp.status != 200:
            raise SystemExit(f"HTTP {resp.status} for {name}")
        json.loads(gzip.decompress(data))
        lat.append(time.time() - t)
        sizes.append(len(data))
    lat.sort()
    print(
        f"read {n} patents: median {statistics.median(lat) * 1000:.0f} ms, "
        f"p90 {lat[int(n * 0.9) - 1] * 1000:.0f} ms, min {lat[0] * 1000:.0f} ms; "
        f"median size {statistics.median(sizes) / 1024:.1f} KB gzip"
    )


if __name__ == "__main__":
    main()
