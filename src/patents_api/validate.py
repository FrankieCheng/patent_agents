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

"""Input checks. Bad input is rejected here, before any BigQuery job or Cloud Storage read runs."""

import re

PUBLICATION_NUMBER = re.compile(r"^[A-Z]{2}-[A-Z0-9]{1,20}-[A-Z][A-Z0-9]{0,2}$")
SECTIONS = ("title", "abstract", "claims", "description")
MAX_BATCH = 100
MAX_CHARS_LIMIT = 200_000
DEFAULT_MAX_CHARS = 20_000


class InvalidInput(ValueError):
    """Raised for input the service refuses; the message is safe to show the caller."""


def publication_number(value: str) -> str:
    """Normalise and check one publication number, e.g. 'us-10519146-b2' -> 'US-10519146-B2'."""
    n = (value or "").strip().upper()
    if not PUBLICATION_NUMBER.match(n):
        raise InvalidInput(f"not a publication number (expected like US-10519146-B2): {value!r}")
    return n


def publication_numbers(values: list[str]) -> list[str]:
    """Check a batch: 1..MAX_BATCH numbers, duplicates dropped, order kept."""
    if not values:
        raise InvalidInput("give at least one publication number")
    if len(values) > MAX_BATCH:
        raise InvalidInput(f"at most {MAX_BATCH} publication numbers per call (got {len(values)})")
    return list(dict.fromkeys(publication_number(v) for v in values))


def sections(values: list[str] | None) -> list[str]:
    """Check the requested full-text sections; default is all of them."""
    if not values:
        return list(SECTIONS)
    unknown = [v for v in values if v not in SECTIONS]
    if unknown:
        raise InvalidInput(f"unknown section(s) {unknown}; allowed: {list(SECTIONS)}")
    return list(dict.fromkeys(values))


def max_chars(value: int | None) -> int:
    """Characters returned per section (the full sizes are always reported)."""
    if value is None:
        return DEFAULT_MAX_CHARS
    if not 1 <= value <= MAX_CHARS_LIMIT:
        raise InvalidInput(f"max_chars must be between 1 and {MAX_CHARS_LIMIT}")
    return value
