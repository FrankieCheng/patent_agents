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

from src.patents_api import pricing


@pytest.mark.parametrize(
    ("bytes_billed", "expected"),
    [(0, 0.0), (2**40, 6.25), (10 * 2**20, 10 * 2**20 / 2**40 * 6.25)],
)
def test_bigquery_cost_is_list_price_per_tib(bytes_billed, expected):
    assert pricing.bigquery_cost_usd(bytes_billed) == pytest.approx(expected)


def test_gcs_read_cost_is_class_b_per_thousand():
    assert pricing.gcs_read_cost_usd(1000) == pytest.approx(0.0004)


@pytest.mark.parametrize(
    ("num_bytes", "expected"),
    [
        (2**30, 0.23),  # 1 GiB, first tier
        (2 * 2**40, 1024 * 0.23 + 1024 * 0.22),  # crosses into the 1-10 TiB tier
        (11 * 2**40, 1024 * 0.23 + 9 * 1024 * 0.22 + 1024 * 0.20),  # all three tiers
    ],
)
def test_transfer_to_china_applies_volume_tiers(num_bytes, expected):
    assert pricing.transfer_to_china_cost_usd(num_bytes) == pytest.approx(expected)


def test_transfer_hours_and_bad_throughput():
    assert pricing.transfer_hours(3600 * 2**20, 1) == pytest.approx(1.0)
    with pytest.raises(ValueError):
        pricing.transfer_hours(1, 0)


def test_price_sources_carry_date_and_urls():
    p = pricing.price_sources()
    assert p["as_of"] == pricing.AS_OF
    assert all(str(u).startswith("https://cloud.google.com/") for u in p["sources"])  # type: ignore[union-attr]
