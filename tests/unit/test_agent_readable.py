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

from src.patents_agent.readable import add_readable_sizes, readable_sizes, size_text


@pytest.mark.parametrize(
    ("num", "text"),
    [
        (532, "532 bytes"),
        (16_126, "16.1 KB"),
        (98_566_144, "98.6 MB"),
        (258_415_759_363, "258.4 GB"),
        (1_513_890_069_149, "1,513.9 GB"),
        (44_432_585_145, "44.4 GB"),
        (999_999, "1,000.0 KB"),
    ],
)
def test_size_text_uses_decimal_units(num, text):
    assert size_text(num) == text


def test_readable_sizes_for_lookup_cache_hit_and_full_text():
    lookup = {
        "metrics": {
            "bigquery": {"bytes_billed": 0, "cache_hit": True},
            "raw_table_comparison": {"bytes_billed_estimate": 258_415_759_363},
        }
    }
    assert readable_sizes(lookup) == {
        "bigquery_billed": "0 bytes (24-hour cache hit)",
        "public_table_would_bill": "258.4 GB",
    }
    fulltext = {
        "metrics": {
            "bigquery": None,
            "storage": {"gzip_bytes": 16_126},
            "raw_table_comparison": {"bytes_billed_estimate": 1_513_890_069_149},
        }
    }
    assert readable_sizes(fulltext) == {"storage_read": "16.1 KB compressed", "public_table_would_bill": "1,513.9 GB"}


def test_readable_sizes_for_bulk_parts():
    bulk = {
        "data": {
            "total_package_bytes": 315_608_283_982,
            "parts": {
                "lightweight_table": {"package_bytes_estimate": 50_524_853_829},
                "full_text": {"package_bytes_estimate": 265_083_430_153},
            },
        },
        "metrics": {},
    }
    assert readable_sizes(bulk) == {
        "bulk_total": "315.6 GB",
        "bulk_lightweight_table": "50.5 GB",
        "bulk_full_text": "265.1 GB",
    }


def test_callback_adds_block_and_leaves_tool_numbers_unchanged():
    payload = {"data": {}, "metrics": {"bigquery": {"bytes_billed": 98_566_144, "cache_hit": False}}}
    resp = {"content": [{"type": "text", "text": "{}"}], "structuredContent": payload}
    out = add_readable_sizes(tool=None, args={}, tool_context=None, tool_response=resp)  # ADK calls by keyword
    assert out["readable_sizes"] == {"bigquery_billed": "98.6 MB"} and out["structuredContent"] is payload


@pytest.mark.parametrize("resp", ["text", {"error": "x"}, {"structuredContent": {"data": {}, "metrics": {}}}])
def test_callback_leaves_other_responses_alone(resp):
    assert add_readable_sizes(tool=None, args={}, tool_context=None, tool_response=resp) is None
