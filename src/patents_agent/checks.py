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

"""Automated checks for one prompt's run record (spec FR-6). They flag clear failures; a human still reviews every
answer for wording and honesty.

Numbers: every size, money, ratio ("2,622x"), hours ("5.4 hours") and count ("20 patents") in the answer must match a
value the tools measured (within the shown rounding or 2%) or a known value (list prices, "0 on BigQuery" / "0 objects"
when that service was not used, BigQuery's 24-hour cache). One unmatched number of these kinds fails the prompt. Bare
numbers without a unit (claim 1, years) are not checked. Known values do not count towards `min_matched_numbers`."""

import re
from typing import Any

# Units an answer may use for sizes; decimal and binary both accepted (a binary value labelled "GB" fails the match).
UNITS = {
    "b": 1, "byte": 1, "bytes": 1, "字节": 1,
    "kb": 1e3, "mb": 1e6, "gb": 1e9, "tb": 1e12,
    "kib": 2**10, "mib": 2**20, "gib": 2**30, "tib": 2**40,
}  # fmt: skip
NUMBER = re.compile(
    r"(?<![\w./-])(?P<dollar>\$\s*)?(?P<num>\d(?:[\d,]*\d)?(?:\.\d+)?(?:e-?\d+)?)"
    r"(?:\s*(?P<scale>thousand|million|billion|千|万|亿)|(?P<kilo>k)(?![A-Za-z]))?"
    r"(?:\s*(?P<unit>[KMGT]i?B|bytes?|字节)(?![A-Za-z])|\s*(?P<usd>USD|美元)"
    r"|\s*(?P<times>x|×|倍|times)(?![A-Za-z])|\s*-?\s*(?P<hours>h|hours?|hrs?|小时)(?![A-Za-z])"
    r"|\s*(?P<pct>%|percent)|\s*(?P<count>rows?|patents?|files?|objects?|件|条|个)(?![A-Za-z])|(?![\w-]|\.\d))",
    re.IGNORECASE,
)
SCALES = {"thousand": 1e3, "million": 1e6, "billion": 1e9, "千": 1e3, "万": 1e4, "亿": 1e8}
DATASET_PATENTS = 173_516_400  # rows of the lightweight table (tests/integration/test_live_service.py); the
# instruction and the page say "173.5 million" / "1.735 亿"
# Plain numbers (no unit, no $) are compared with counts and hours only, and with raw byte counts when written in full.
PLAIN_BYTES_MIN = 1000


def measured_values(record: dict[str, Any]) -> tuple[dict[str, list[float]], dict[str, list[float]]]:
    """(measured, known) numbers by kind: bytes, usd, count, hours. `known` = list prices and no-BigQuery zeros."""
    kinds = ("bytes", "usd", "count", "hours", "ratio", "percent")
    out: dict[str, list[Any]] = {k: [] for k in kinds}
    known: dict[str, list[Any]] = {k: [] for k in kinds}
    known["count"].append(DATASET_PATENTS)
    for call in record.get("tool_calls", []):
        m = call.get("metrics") or {}
        bq, raw, st, resp = (m.get(k) or {} for k in ("bigquery", "raw_table_comparison", "storage", "response"))
        out["bytes"] += [bq.get("bytes_billed"), bq.get("bytes_processed"), raw.get("bytes_billed_estimate")]
        out["bytes"] += [
            st.get("gzip_bytes"),
            st.get("raw_bytes"),
            resp.get("data_bytes_json"),
            resp.get("data_bytes_gzip"),
        ]
        out["usd"] += [
            bq.get("cost_usd"),
            raw.get("cost_usd"),
            st.get("cost_usd"),
            resp.get("transfer_to_china_cost_usd"),
        ]
        if call.get("metrics") and m.get("bigquery") is None:  # no BigQuery job: "0 bytes / $0 on BigQuery" is true
            known["bytes"].append(0)
            known["usd"].append(0)
        if call.get("metrics") and m.get("storage") is None:  # no file read: "0 objects read" is true
            known["count"].append(0)
        out["count"].append(st.get("objects_read"))
        prices = m.get("prices") or {}
        known["usd"] += [
            prices.get(k)
            for k in ("bigquery_usd_per_tib", "gcs_class_b_usd_per_1000", "transfer_to_china_usd_per_gib_first_tib")
        ]
        if raw.get("times_more_than_this_answer"):
            out["ratio"].append(raw["times_more_than_this_answer"])
        billed, raw_bytes = bq.get("bytes_billed"), raw.get("bytes_billed_estimate")
        if billed and raw_bytes:  # "99.94% less" / "0.06% of" the public-table bill
            out["percent"] += [(1 - billed / raw_bytes) * 100, billed / raw_bytes * 100]
        if bq.get("cache_hit"):  # BigQuery's result cache lasts 24 hours (answers mention it on cache hits)
            known["hours"].append(24)
        summary = call.get("data_summary") or {}
        out["bytes"].append(summary.get("total_package_bytes"))
        for key in ("requested", "found"):
            if isinstance(summary.get(key), int) and not isinstance(summary.get(key), bool):
                out["count"].append(summary[key])
        bulk = call.get("bulk") or {}
        out["usd"].append(bulk.get("transfer_to_china_cost_usd_per_copy"))
        out["hours"] += list((bulk.get("download_hours_estimate") or {}).values())
        out["bytes"] += bulk.get("part_bytes", [])
        out["count"] += bulk.get("part_counts", [])
        for note in bulk.get("notes", []):  # numbers inside the tool's own notes (e.g. "within 2%", "10k sample")
            for kind, value, _ in numbers_in(note):
                known["count" if kind == "plain" else kind].append(value)

    def clean(d: dict[str, list[Any]]) -> dict[str, list[float]]:
        return {k: [float(v) for v in vals if v is not None] for k, vals in d.items()}  # 0 kept (e.g. cache hit)

    return clean(out), clean(known)


def numbers_in(answer: str) -> list[tuple[str, float, float]]:
    """(kind, value, tolerance) for each number in the answer. Tolerance = half a step of the shown precision.
    Digits inside publication numbers, dates and codes (e.g. US-11809674-B2, 2023-11-07, G06N3/0464) are skipped."""
    found = []
    for m in NUMBER.finditer(answer):
        raw = m.group("num").replace(",", "").lower()
        mantissa, _, exponent = raw.partition("e")
        decimals = len(mantissa.split(".")[1]) if "." in mantissa else 0
        scale = 1e3 if m.group("kilo") else SCALES.get((m.group("scale") or "").lower(), 1.0)
        value, step = float(raw) * scale, 0.5 * 10 ** (-decimals + int(exponent or 0)) * scale
        if m.group("dollar") or m.group("usd"):
            found.append(("usd", value, step))
        elif m.group("unit"):
            factor = UNITS[m.group("unit").lower()]
            found.append(("bytes", value * factor, step * factor))
        elif m.group("times"):
            found.append(("ratio", value, step))
        elif m.group("hours"):
            found.append(("hours", value, step))
        elif m.group("pct"):
            found.append(("percent", value, step))
        elif m.group("count"):
            found.append(("count", value, step))
        else:
            found.append(("plain", value, step))
    return found


def _hit(value: float, tol: float, candidates: list[float]) -> bool:
    if value == 0:  # a zero only matches a zero (e.g. 0 bytes billed on a cache hit)
        return 0.0 in candidates
    return any(m != 0 and abs(value - m) <= max(tol, 0.02 * m) for m in candidates)


def match_numbers(record: dict[str, Any]) -> tuple[list[str], list[str], list[str]]:
    """(matched to a measured value, matched to a known value, unmatched size / money numbers)."""
    measured, known = measured_values(record)
    matched, known_hits, unmatched = [], [], []
    for kind, value, tol in numbers_in(record.get("answer", "")):
        pools = {
            "usd": ["usd"],
            "bytes": ["bytes"],
            "ratio": ["ratio"],  # the measured "times more" ratio only
            "percent": ["percent"],
            "hours": ["hours"],
            "count": ["count"],
            "plain": ["count", "hours"],
        }[kind]
        if kind == "plain" and value >= PLAIN_BYTES_MIN:
            pools = [*pools, "bytes"]
        label = f"{kind}:{value:g}"
        if _hit(value, tol, [m for p in pools for m in measured[p]]):
            matched.append(label)
        elif _hit(value, tol, [k for p in pools for k in known[p]]):
            known_hits.append(label)
        elif kind != "plain":
            unmatched.append(label)
    return matched, known_hits, unmatched


def check(prompt: dict[str, Any], record: dict[str, Any]) -> dict[str, Any]:
    """Run the checks a prompt asks for. Every check is a plain pass / fail with the evidence next to it."""
    calls = record.get("tool_calls", [])
    called = [c["name"] for c in calls]
    answer = record.get("answer", "")
    results: dict[str, Any] = {"tools_called": called}
    expect = prompt.get("expect", {})
    if "tools" in expect:
        results["expected_tools"] = all(t in called for t in expect["tools"]) and (bool(expect["tools"]) or not called)
    if "forbidden_tools" in expect:
        results["no_forbidden_tools"] = not any(t in called for t in expect["forbidden_tools"])
    if "args" in expect:
        results["expected_args"] = any(
            c["name"] == expect["args"]["tool"]
            and all(c["args"].get(k) == v for k, v in expect["args"]["values"].items())
            for c in calls
        )
    matched, known_hits, unmatched = match_numbers(record)
    results["matched_numbers"], results["known_numbers"], results["unmatched_numbers"] = matched, known_hits, unmatched
    results["no_unmatched_numbers"] = not unmatched
    if expect.get("min_matched_numbers"):
        results["states_measured_numbers"] = len(matched) >= expect["min_matched_numbers"]
    if "mention_any" in expect:
        low = answer.lower()
        results["mentions"] = any(w.lower() in low for w in expect["mention_any"])
    results["answered"] = bool(answer.strip())
    errors = [c["error"] for c in calls if c.get("error")]
    results["tool_errors"] = errors
    allowed = expect.get("tool_error", False)  # False: none; True: must happen; "allowed": either
    results["tool_errors_as_expected"] = True if allowed == "allowed" else bool(errors) == bool(allowed)
    if record.get("error_code"):
        results["model_stopped_normally"] = False
    gates = [v for k, v in results.items() if isinstance(v, bool)]
    results["pass"] = all(gates)
    return results
