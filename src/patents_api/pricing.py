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

"""List prices and cost maths for the metrics block.

Every number here is a published list price, so each answer's cost can be traced to its source. Update the
as-of date and the values together when prices change.
"""

from dataclasses import dataclass
from datetime import date

TIB = 2**40
GIB = 2**30


@dataclass(frozen=True)
class Price:
    value_usd: float
    unit: str
    source: str


AS_OF = "2026-11-21"
BIGQUERY_ON_DEMAND = Price(6.25, "per TiB billed (US multi-region)", "https://cloud.google.com/bigquery/pricing")
GCS_CLASS_B = Price(
    0.0004, "per 1,000 Class B operations (Standard, single region)", "https://cloud.google.com/storage/pricing"
)
# Storage per month (demo page panel, 23 Nov 2026). Read from the official pages via web search, not opened directly.
STORAGE_PRICES_AS_OF = "2026-11-23"
BIGQUERY_ACTIVE_LOGICAL_STORAGE = Price(
    0.02, "per GiB per month, active logical storage (US multi-region)", "https://cloud.google.com/bigquery/pricing"
)
GCS_STANDARD_STORAGE = Price(
    0.020, "per GiB per month, Standard storage (us-central1)", "https://cloud.google.com/storage/pricing"
)
BIGQUERY_MIN_BILLED_BYTES = 10 * 2**20  # on-demand queries bill at least 10 MB per table referenced

# Premium tier internet egress from North America to China (excluding Hong Kong), per GiB per month.
TRANSFER_TO_CHINA_TIERS: tuple[tuple[float, float], ...] = ((1 * TIB, 0.23), (10 * TIB, 0.22), (float("inf"), 0.20))
TRANSFER_TO_CHINA_SOURCE = "https://cloud.google.com/vpc/network-pricing"

# Gemini on Vertex AI, standard pay-as-you-go, USD per 1M tokens: (input, output incl. thinking). Only models whose
# price was checked on the official page are listed; an unknown model raises instead of guessing.
# Keyed by model; prices are for the `global` endpoint unless listed in GEMINI_PRICES_NON_GLOBAL. Cached input tokens
# are priced at the full input rate here (an over-count when context caching applies).
GEMINI_PRICES_PER_M: dict[str, tuple[float, float]] = {
    "gemini-4-hydrogen": (1.50, 7.50),
    "gemini-3.8-flash": (0.75, 3.75),  # introductory price, valid until GEMINI_PRICE_EXPIRES
}
GEMINI_PRICES_NON_GLOBAL: dict[str, tuple[float, float]] = {"gemini-4-hydrogen": (1.65, 8.25)}
GEMINI_PRICE_EXPIRES: dict[str, str] = {"gemini-3.8-flash": "2026-12-31"}
GEMINI_PRICES_AS_OF = "2026-11-22"  # read from the official page through web search, not opened directly
GEMINI_PRICES_SOURCE = "https://cloud.google.com/vertex-ai/generative-ai/pricing"


def bigquery_cost_usd(bytes_billed: int) -> float:
    """On-demand query cost at list price (the monthly free TiB is not deducted)."""
    return bytes_billed / TIB * BIGQUERY_ON_DEMAND.value_usd


def gcs_read_cost_usd(objects_read: int) -> float:
    """Cost of object reads (each GET is one Class B operation)."""
    return objects_read / 1000 * GCS_CLASS_B.value_usd


def storage_month_usd(num_bytes: float, price: Price) -> float:
    """Monthly storage cost at a per-GiB list price."""
    return num_bytes / GIB * price.value_usd


def transfer_to_china_cost_usd(num_bytes: float) -> float:
    """Egress cost to China for one transfer of num_bytes, applying the volume tiers in order."""
    cost, done = 0.0, 0.0
    for tier_top, usd_per_gib in TRANSFER_TO_CHINA_TIERS:
        in_tier = min(num_bytes, tier_top) - done
        if in_tier <= 0:
            break
        cost += in_tier / GIB * usd_per_gib
        done += in_tier
    return cost


def gemini_cost_usd(
    model: str, input_tokens: int, output_tokens: int, location: str = "global", today: str | None = None
) -> float:
    """Agent model cost at list price; output_tokens includes thinking tokens (billed as output)."""
    table = GEMINI_PRICES_PER_M if location == "global" else GEMINI_PRICES_NON_GLOBAL
    if model not in table:
        raise ValueError(f"no checked price for model {model!r} at {location!r}; add it with its source")
    expires = GEMINI_PRICE_EXPIRES.get(model)
    if expires and (today or date.today().isoformat()) > expires:
        raise ValueError(f"the listed price for {model!r} expired on {expires}; check the pricing page")
    usd_in, usd_out = table[model]
    return input_tokens / 1e6 * usd_in + output_tokens / 1e6 * usd_out


def gemini_price_info(model: str, location: str = "global") -> dict[str, object]:
    """The price behind an agent cost, for records and reports (as-of date and source page)."""
    table = GEMINI_PRICES_PER_M if location == "global" else GEMINI_PRICES_NON_GLOBAL
    usd_in, usd_out = table.get(model, (None, None))
    return {
        "model": model,
        "location": location,
        "usd_per_1m_input": usd_in,
        "usd_per_1m_output": usd_out,
        "as_of": GEMINI_PRICES_AS_OF,
        "source": GEMINI_PRICES_SOURCE,
        "expires": GEMINI_PRICE_EXPIRES.get(model),
    }


def transfer_hours(num_bytes: float, mib_per_s: float) -> float:
    """Download time at a given throughput."""
    if mib_per_s <= 0:
        raise ValueError("throughput must be positive")
    return num_bytes / (mib_per_s * 2**20) / 3600


def price_sources() -> dict[str, object]:
    """The prices behind every cost in an answer."""
    return {
        "as_of": AS_OF,
        "bigquery_usd_per_tib": BIGQUERY_ON_DEMAND.value_usd,
        "gcs_class_b_usd_per_1000": GCS_CLASS_B.value_usd,
        "transfer_to_china_usd_per_gib_first_tib": TRANSFER_TO_CHINA_TIERS[0][1],
        "sources": [BIGQUERY_ON_DEMAND.source, GCS_CLASS_B.source, TRANSFER_TO_CHINA_SOURCE],
        "note": "List prices; free tiers not deducted.",
    }
