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

import pytest

from src.patents_api.cost_profile import SIZES, profile, to_markdown
from src.patents_api.store import PatentStore
from tests.unit.fakes import FakeBigQuery, FakeStorage

IDS = [f"US-{1000000 + i}-B2" for i in range(100)]


def test_profile_covers_every_shape_with_dry_runs_only():
    bq = FakeBigQuery({}, raw_bytes=5_000_000_000)
    rows = profile(PatentStore(bq, FakeStorage()), spread=IDS, nearby=IDS)
    assert len(rows) == 2 * len(SIZES) * 2  # layouts x sizes x abstract on/off
    assert all(cfg.dry_run for _, cfg in bq.queries)  # nothing billed
    assert {(r.shape.layout, r.shape.patents, r.shape.abstract) for r in rows} == {
        (lay, n, ab) for lay in ("nearby", "spread") for n in SIZES for ab in (False, True)
    }
    our_table_queries = [q for q, _ in bq.queries if "publications_meta" in q]
    assert len(our_table_queries) == len(rows)
    assert all((r.our_bytes, r.raw_bytes) == (24_564_451, 5_000_000_000) for r in rows)  # each column its own table


def test_profile_needs_enough_numbers():
    with pytest.raises(ValueError, match="100 needed"):
        profile(PatentStore(FakeBigQuery({}), FakeStorage()), spread=IDS[:20], nearby=IDS)


def test_markdown_table_shows_sizes_and_costs():
    rows = profile(PatentStore(FakeBigQuery({}, raw_bytes=44_400_000_000), FakeStorage()), IDS, IDS)
    md = to_markdown(rows)
    assert md.splitlines()[0].startswith("| Patents | Layout |")
    assert "44.40 GB" in md and "$0.25" in md  # raw table: 44.4 GB at $6.25 / TiB
    first = md.splitlines()[2]
    assert first.startswith("| 1 | nearby | no | 24.6 MB | $0.00014 | 44.40 GB |")  # our table: 24.6 MB
    assert len(md.splitlines()) == 2 + len(rows)
