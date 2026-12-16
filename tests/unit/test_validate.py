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

from src.patents_api import validate


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("US-11809674-B2", "US-11809674-B2"),
        (" us-2016319007-a1 ", "US-2016319007-A1"),
        ("CN-113412345-A", "CN-113412345-A"),
        ("US-RE45678-E", "US-RE45678-E"),
        ("JP-H0812345-A", "JP-H0812345-A"),
    ],
)
def test_publication_number_normalises_valid_numbers(given, expected):
    assert validate.publication_number(given) == expected


@pytest.mark.parametrize("bad", ["", "11809674", "US11809674B2", "US-11809674", "US-1' OR '1'='1-B2", "USA-1-B2"])
def test_publication_number_rejects_bad_input(bad):
    with pytest.raises(validate.InvalidInput):
        validate.publication_number(bad)


def test_batch_drops_duplicates_and_keeps_order():
    assert validate.publication_numbers(["US-1-B2", "CN-2-A", "us-1-b2"]) == ["US-1-B2", "CN-2-A"]


@pytest.mark.parametrize("values", [[], ["US-1-B2"] * 101])
def test_batch_size_limits(values):
    with pytest.raises(validate.InvalidInput):
        validate.publication_numbers(values)


def test_sections_default_and_unknown():
    assert validate.sections(None) == list(validate.SECTIONS)
    assert validate.sections(["claims", "claims"]) == ["claims"]
    with pytest.raises(validate.InvalidInput):
        validate.sections(["figures"])


@pytest.mark.parametrize(("given", "expected"), [(None, validate.DEFAULT_MAX_CHARS), (1, 1), (200_000, 200_000)])
def test_max_chars_accepts_range(given, expected):
    assert validate.max_chars(given) == expected


@pytest.mark.parametrize("bad", [0, 200_001])
def test_max_chars_rejects_out_of_range(bad):
    with pytest.raises(validate.InvalidInput):
        validate.max_chars(bad)
