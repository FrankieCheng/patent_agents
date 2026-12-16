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

"""Cloud Run job: export shards (gzip JSON lines from BigQuery) -> one gzip JSON object per patent.

Env:
  BUCKET       target bucket (also holds the export shards)
  SRC_PREFIX   prefix of export shards, e.g. export/us_sample_1pct-
  DST_PREFIX   prefix for per-patent objects, e.g. perpatent/US/
  STATS_PREFIX prefix for per-task stats JSON, e.g. stats/run1/
  THREADS      upload threads per task (default 64)
Cloud Run sets CLOUD_RUN_TASK_INDEX / CLOUD_RUN_TASK_COUNT; shards are split round-robin over tasks.
"""

import concurrent.futures as cf
import gzip
import io
import json
import os
import time

from google.cloud import storage

BUCKET = os.environ["BUCKET"]
SRC_PREFIX = os.environ["SRC_PREFIX"]
DST_PREFIX = os.environ["DST_PREFIX"]
STATS_PREFIX = os.environ["STATS_PREFIX"]
THREADS = int(os.environ.get("THREADS", "64"))
TASK = int(os.environ.get("CLOUD_RUN_TASK_INDEX", "0"))
NTASKS = int(os.environ.get("CLOUD_RUN_TASK_COUNT", "1"))

client = storage.Client()
bucket = client.bucket(BUCKET)


def put(line):
    doc = json.loads(line)
    raw = json.dumps(doc, ensure_ascii=False).encode()
    gz = gzip.compress(raw)
    blob = bucket.blob(f"{DST_PREFIX}{doc['publication_number']}.json.gz")
    blob.content_encoding = "gzip"
    for attempt in range(10):
        try:
            blob.upload_from_string(gz, content_type="application/json")
            return len(raw), len(gz), attempt
        except Exception:  # retry 429 / 5xx with capped backoff (GCS write ramp-up at scale)
            if attempt == 9:
                raise
            time.sleep(min(30, 0.5 * 2**attempt))


def main():
    shards = sorted(b.name for b in client.list_blobs(BUCKET, prefix=SRC_PREFIX))
    mine = shards[TASK::NTASKS]
    t0 = time.time()
    n = raw = gz = retries = 0
    # Stream: keep only the compressed shard in memory, read one line at a time,
    # and cap in-flight uploads (v1 ran out of memory loading whole unzipped shards).
    max_inflight = THREADS * 4
    with cf.ThreadPoolExecutor(THREADS) as ex:
        inflight = set()

        def drain(until):
            nonlocal n, raw, gz, retries
            while len(inflight) > until:
                done, _ = cf.wait(inflight, return_when=cf.FIRST_COMPLETED)
                for f in done:
                    inflight.discard(f)
                    r, g, a = f.result()
                    n += 1
                    raw += r
                    gz += g
                    retries += a

        for i, name in enumerate(mine):
            # full-scale export shards are ~7 MB gzip each: read whole shard, gunzip line by line
            data = bucket.blob(name).download_as_bytes(raw_download=True)
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as fh:
                for line in fh:
                    inflight.add(ex.submit(put, line))
                    if len(inflight) >= max_inflight:
                        drain(max_inflight // 2)
            del data
            if (i + 1) % 10 == 0 or i + 1 == len(mine):
                print(
                    json.dumps(
                        dict(task=TASK, shard_done=i + 1, of=len(mine), objects=n, elapsed_s=round(time.time() - t0))
                    ),
                    flush=True,
                )
        drain(0)
    wall = time.time() - t0
    stats = dict(
        task=TASK,
        ntasks=NTASKS,
        threads=THREADS,
        shards=len(mine),
        objects=n,
        raw_bytes=raw,
        gzip_bytes=gz,
        retries=retries,
        start=t0,
        end=t0 + wall,
        wall_s=round(wall, 1),
        objects_per_s=round(n / wall, 1) if wall else None,
    )
    bucket.blob(f"{STATS_PREFIX}task-{TASK:03d}.json").upload_from_string(json.dumps(stats))
    print(json.dumps(stats), flush=True)


if __name__ == "__main__":
    main()
