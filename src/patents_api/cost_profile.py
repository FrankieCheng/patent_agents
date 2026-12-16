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

"""Cost profile: what different lookup shapes would bill, from free BigQuery dry runs (nothing is billed).

BigQuery's dry-run number is its pre-run estimate (an upper bound before billing rounding: whole MiB, 10 MB minimum
per table). Measured bills matched it on 21 Nov 2026: one patent 24,564,451 bytes estimated vs 25,165,824 billed
(= 24 MiB after rounding); 20 spread patents 336.4 MB vs 336.6 MB. Batches cost more when the patents are spread
out: each patent sits in a different block of the clustered table.

Run (needs gcloud ADC with BigQuery access to the project):
    .venv/bin/python -m src.patents_api.cost_profile \
        --spread tests/integration/data/spread_sample.txt --nearby tests/integration/data/nearby_sample.txt
"""

import argparse
from dataclasses import dataclass
from pathlib import Path

from src.patents_api import pricing
from src.patents_api.store import PatentStore

SIZES = (1, 20, 100)


@dataclass(frozen=True)
class Shape:
    patents: int
    layout: str  # "nearby" (close numbers, same table blocks) or "spread" (numbers across the whole table)
    abstract: bool


@dataclass(frozen=True)
class Estimate:
    shape: Shape
    our_bytes: int
    raw_bytes: int

    @property
    def our_cost_usd(self) -> float:
        return pricing.bigquery_cost_usd(self.our_bytes)

    @property
    def raw_cost_usd(self) -> float:
        return pricing.bigquery_cost_usd(self.raw_bytes)


def profile(store: PatentStore, spread: list[str], nearby: list[str]) -> list[Estimate]:
    """Dry runs for every shape: our lightweight table and Google's raw public table."""
    out = []
    for layout, ids in (("nearby", nearby), ("spread", spread)):
        for n in SIZES:
            if n > len(ids):
                raise ValueError(f"{layout} list has {len(ids)} numbers; {n} needed")
            for abstract in (False, True):
                numbers = ids[:n]
                out.append(
                    Estimate(
                        Shape(n, layout, abstract),
                        store.lookup_estimate(numbers, abstract),
                        store.raw_lookup_estimate(numbers, abstract),
                    )
                )
    return out


def to_markdown(rows: list[Estimate]) -> str:
    lines = [
        "| Patents | Layout | Abstract | Our table (estimate) | Cost | Raw public table | Cost |",
        "|---:|---|---|---:|---:|---:|---:|",
    ]
    for r in rows:
        s = r.shape
        lines.append(
            f"| {s.patents} | {s.layout} | {'yes' if s.abstract else 'no'} | {_size(r.our_bytes)} | "
            f"${r.our_cost_usd:.5f} | {_size(r.raw_bytes)} | ${r.raw_cost_usd:.2f} |"
        )
    return "\n".join(lines)


def _size(n: int) -> str:
    return f"{n / 1e9:.2f} GB" if n >= 1e9 else f"{n / 1e6:.1f} MB"


def _read_ids(path: str) -> list[str]:
    return [line.strip() for line in Path(path).read_text().splitlines() if line.strip()]


def main() -> None:  # pragma: no cover - needs real BigQuery; run by hand
    from google.cloud import bigquery, storage

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spread", required=True)
    parser.add_argument("--nearby", required=True)
    parser.add_argument(
        "--project", default="your-gcp-project", help="billing project only; table and bucket are fixed"
    )
    a = parser.parse_args()
    store = PatentStore(bigquery.Client(project=a.project), storage.Client(project=a.project))
    print(to_markdown(profile(store, _read_ids(a.spread), _read_ids(a.nearby))))


if __name__ == "__main__":  # pragma: no cover
    main()
