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

from src.patents_agent import checks

LOOKUP = {
    "name": "lookup_patent",
    "args": {"publication_number": "US-11809674-B2", "include_abstract": False},
    "error": None,
    "metrics": {
        "bigquery": {"bytes_billed": 25_165_824, "cost_usd": 0.00014305},
        "raw_table_comparison": {
            "bytes_billed_estimate": 44_432_585_145,
            "cost_usd": 0.252567,
            "times_more_than_this_answer": 1766,
        },
        "storage": None,
        "response": {"data_bytes_json": 532},
    },
    "data_summary": {"publication_number": "US-11809674-B2", "found": True},
}


def record(answer, calls=(LOOKUP,)):
    return {"answer": answer, "tool_calls": list(calls)}


@pytest.mark.parametrize(
    ("answer", "matched"),
    [
        ("The lookup billed 25.2 MB, about $0.00014.", ["bytes:2.52e+07", "usd:0.00014"]),
        (
            "It billed 24 MiB ($0.0001); the raw table would bill 44.4 GB ($0.25).",
            ["bytes:2.51658e+07", "usd:0.0001", "bytes:4.44e+10", "usd:0.25"],
        ),
        ("That is 1,766 times less.", ["ratio:1766"]),
    ],
)
def test_numbers_that_match_measured_values_within_rounding(answer, matched):
    got, _known, unmatched = checks.match_numbers(record(answer))
    assert got == matched and unmatched == []


def test_invented_size_or_cost_is_listed_unmatched():
    got, _known, unmatched = checks.match_numbers(record("It billed 10 MB and cost $0.50."))
    assert got == [] and unmatched == ["bytes:1e+07", "usd:0.5"]


def test_check_passes_when_tools_args_numbers_and_mentions_hold():
    prompt = {
        "expect": {
            "tools": ["lookup_patent"],
            "forbidden_tools": ["lookup_patents"],
            "args": {"tool": "lookup_patent", "values": {"include_abstract": False}},
            "min_matched_numbers": 2,
            "mention_any": ["public table", "raw table"],
        }
    }
    res = checks.check(prompt, record("Billed 25.2 MB ($0.00014); the raw table would bill 44.4 GB."))
    assert res["pass"] is True and res["states_measured_numbers"] is True


@pytest.mark.parametrize(
    ("expect", "failed"),
    [
        ({"tools": ["get_full_text"]}, "expected_tools"),
        ({"forbidden_tools": ["lookup_patent"]}, "no_forbidden_tools"),
        ({"args": {"tool": "lookup_patent", "values": {"include_abstract": True}}}, "expected_args"),
        ({"min_matched_numbers": 1}, "states_measured_numbers"),
        ({"mention_any": ["not supported"]}, "mentions"),
    ],
)
def test_each_check_can_fail_on_its_own(expect, failed):
    res = checks.check({"expect": expect}, record("Here is the patent."))
    assert res[failed] is False and res["pass"] is False


def test_expecting_no_tools_fails_if_any_tool_ran():
    assert checks.check({"expect": {"tools": []}}, record("Not supported."))["expected_tools"] is False
    assert checks.check({"expect": {"tools": []}}, record("Not supported.", calls=()))["expected_tools"] is True


def test_empty_answer_and_tool_errors_are_reported():
    failed_call = {**LOOKUP, "error": "not a publication number", "metrics": None}
    res = checks.check({"expect": {}}, record("", calls=(failed_call,)))
    assert res["answered"] is False and res["tool_errors"] == ["not a publication number"] and res["pass"] is False


def test_unexpected_tool_error_fails_on_its_own():
    failed_call = {**LOOKUP, "error": "backend down", "metrics": None}
    res = checks.check({"expect": {}}, record("Sorry, the lookup failed.", calls=(failed_call,)))
    assert res["answered"] is True and res["tool_errors_as_expected"] is False and res["pass"] is False


@pytest.mark.parametrize(
    ("setting", "with_error", "ok"),
    [(True, True, True), (True, False, False), ("allowed", True, True), ("allowed", False, True)],
)
def test_expected_tool_error_settings(setting, with_error, ok):
    calls = ({**LOOKUP, "error": "not a publication number", "metrics": None},) if with_error else ()
    res = checks.check({"expect": {"tool_error": setting}}, record("Use a number like US-11809674-B2.", calls=calls))
    assert res["tool_errors_as_expected"] is ok


CACHED = {
    **LOOKUP,
    "metrics": {
        "bigquery": {"bytes_billed": 0, "cost_usd": 0.0, "cache_hit": True},
        "raw_table_comparison": {"bytes_billed_estimate": 258_415_759_363, "cost_usd": 1.468924},
        "storage": None,
        "response": {"data_bytes_json": 1462, "data_bytes_gzip": 636, "transfer_to_china_cost_usd": 1.4e-07},
    },
}


def test_small_plain_numbers_and_zeros_do_not_match_by_accident():
    answer = "1. Divide the image. 2. Slabs. Billed 0 bytes ($0.0). Raw table 258,415,759,363 bytes ($1.468924)."
    got, _known, unmatched = checks.match_numbers(record(answer, calls=(CACHED,)))
    assert "plain:1" not in got and "plain:2" not in got
    assert {"bytes:0", "usd:0", "bytes:2.58416e+11", "usd:1.46892"} <= set(got) and unmatched == []


def test_scientific_notation_dollars_are_read_whole():
    got, _known, _ = checks.match_numbers(record("Transfer to China: $1.4e-7.", calls=(CACHED,)))
    assert got == ["usd:1.4e-07"]


def test_zero_does_not_match_a_non_zero_bill():
    got, _known, unmatched = checks.match_numbers(record("It billed $0.", calls=(LOOKUP,)))
    assert got == [] and unmatched == ["usd:0"]


def test_list_prices_from_the_metrics_count_as_known():
    priced = {
        **LOOKUP,
        "metrics": {
            **LOOKUP["metrics"],
            "prices": {"bigquery_usd_per_tib": 6.25, "transfer_to_china_usd_per_gib_first_tib": 0.23},
        },
    }
    got, _known, unmatched = checks.match_numbers(
        record("At $6.25 per TiB; China egress $0.23 per GiB.", calls=(priced,))
    )
    assert got == [] and _known == ["usd:6.25", "usd:0.23"] and unmatched == []


def test_zero_bigquery_is_true_when_no_bigquery_job_ran():
    fulltext = {
        "name": "get_full_text",
        "args": {},
        "error": None,
        "data_summary": {},
        "metrics": {"bigquery": None, "storage": {"objects_read": 1, "gzip_bytes": 16126, "cost_usd": 4e-07}},
    }
    got, _known, unmatched = checks.match_numbers(
        record("BigQuery: 0 bytes, $0. One file read ($4e-7).", calls=(fulltext,))
    )
    assert got == ["usd:4e-07"] and _known == ["bytes:0", "usd:0"] and unmatched == []


def test_binary_value_labelled_gb_fails_the_prompt():
    # 22 Nov re-run: 44,432,585,145 bytes written as "41.4 GB" (that is GiB) - must fail, not pass
    res = checks.check(
        {"expect": {"min_matched_numbers": 1}}, record("Raw table would read 41.4 GB ($0.25). Billed 25.2 MB.")
    )
    assert (
        res["unmatched_numbers"] == ["bytes:4.14e+10"] and res["no_unmatched_numbers"] is False and res["pass"] is False
    )


def test_known_prices_do_not_count_as_measured_numbers():
    priced = {**LOOKUP, "metrics": {**LOOKUP["metrics"], "prices": {"bigquery_usd_per_tib": 6.25}}}
    res = checks.check({"expect": {"min_matched_numbers": 1}}, record("BigQuery costs $6.25 per TiB.", calls=(priced,)))
    assert (
        res["known_numbers"] == ["usd:6.25"]
        and res["matched_numbers"] == []
        and res["states_measured_numbers"] is False
    )


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("2,622x more", [("ratio", 2622.0)]),
        ("约 2622 倍", [("ratio", 2622.0)]),
        ("5.4 hours or 1.3 h", [("hours", 5.4), ("hours", 1.3)]),
        ("All 20 patents, 173,516,400 rows, 1 object", [("count", 20.0), ("count", 173516400.0), ("count", 1.0)]),
        ("claim 1 in two sentences", [("plain", 1.0)]),
        ("US-11809674-B2 published 2023-11-07, CPC G06N3/0464", []),
        ("0.00056 美元", [("usd", 0.00056)]),
        ("98,566,144 字节", [("bytes", 98566144.0)]),
    ],
)
def test_number_reader_edge_cases(answer, expected):
    assert [(k, v) for k, v, _ in checks.numbers_in(answer)] == expected


def test_times_more_matches_the_measured_ratio():
    got, _known, unmatched = checks.match_numbers(record("Google's public table would read 1,766x more."))
    assert got == ["ratio:1766"] and unmatched == []


def test_model_stop_fails_the_prompt():
    res = checks.check({"expect": {}}, {**record("partial"), "error_code": "MAX_TOKENS"})
    assert res["model_stopped_normally"] is False and res["pass"] is False


# Validation v1 (22 Nov) probes: a wrong ratio and wrong hours used to pass because only sizes / money could fail.
BULK = {
    "name": "bulk_package_info",
    "args": {"scope": "both"},
    "error": None,
    "data_summary": {"total_package_bytes": 315_608_283_982},
    "metrics": {"bigquery": None, "storage": {"objects_read": 1, "gzip_bytes": 198, "cost_usd": 4e-07}},
    "bulk": {
        "transfer_to_china_cost_usd_per_copy": 67.6,
        "download_hours_estimate": {"one_stream": 5.4, "parallel": 1.3},
        "part_bytes": [50_524_853_829, 265_083_430_153],
        "part_counts": [173_516_400, 22_321_846],
    },
}


def test_wrong_ratio_fails_the_prompt():
    res = checks.check({"expect": {}}, record("Billed 25.2 MB; the public table would read 9,999x more."))
    assert res["unmatched_numbers"] == ["ratio:9999"] and res["pass"] is False


def test_wrong_download_hours_fail_and_right_ones_pass():
    wrong = checks.check({"expect": {}}, record("315.6 GB, $67.60 per copy, about 99.9 hours.", calls=(BULK,)))
    assert wrong["unmatched_numbers"] == ["hours:99.9"] and wrong["pass"] is False
    right = checks.check(
        {"expect": {}}, record("315.6 GB, $67.60 per copy: 5.4 hours, or 1.3 hours in parallel.", calls=(BULK,))
    )
    assert right["unmatched_numbers"] == [] and right["pass"] is True


def test_counts_and_cache_hours_are_checked():
    ok = checks.check({"expect": {}}, record("173,516,400 rows and 22,321,846 files; 1 object read.", calls=(BULK,)))
    assert ok["pass"] is True and ok["unmatched_numbers"] == []
    bad = checks.check({"expect": {}}, record("170,000,000 rows.", calls=(BULK,)))
    assert bad["unmatched_numbers"] == ["count:1.7e+08"] and bad["pass"] is False
    cached = checks.check({"expect": {}}, record("命中了 BigQuery 的 24 小时缓存，0 objects read.", calls=(CACHED,)))
    assert cached["unmatched_numbers"] == [] and set(cached["known_numbers"]) == {"hours:24", "count:0"}


# Validation v2 (22 Nov) gaps, fixed for the UI track.
def test_ratio_does_not_match_a_count():
    batch = {**LOOKUP, "data_summary": {"requested": 20, "found": 20}}
    res = checks.check(
        {"expect": {}}, record("All 20 patents found; the public table would read 20x more.", calls=(batch,))
    )
    assert res["unmatched_numbers"] == ["ratio:20"] and res["pass"] is False


def test_24_hours_is_known_only_after_a_cache_hit():
    assert checks.check({"expect": {}}, record("Served from the 24-hour cache.", calls=(CACHED,)))["pass"] is True
    res = checks.check({"expect": {}}, record("Download takes about 24 hours.", calls=(BULK,)))
    assert res["unmatched_numbers"] == ["hours:24"] and res["pass"] is False


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("9,999 times more", [("ratio", 9999.0)]),
        ("99.9% less", [("percent", 99.9)]),
        ("a 99.9-hour download", [("hours", 99.9)]),
        ("999 million patents", [("count", 999e6)]),
        ("10 thousand times", [("ratio", 1e4)]),
        ("a 10k sample", [("plain", 1e4)]),
        ("16.1 KB stays bytes", [("bytes", 16_100.0)]),
        ("1.735 亿件专利", [("count", 1.735e8)]),
    ],
)
def test_more_number_forms_are_read(answer, expected):
    got = [(k, round(v, 6)) for k, v, _ in checks.numbers_in(answer)]
    assert got == [(k, round(v, 6)) for k, v in expected]


def test_percent_saving_and_dataset_size_are_checked():
    ok = checks.check(
        {"expect": {}}, record("Billed 25.2 MB - 99.94% less than the public table; 173.5 million patents.")
    )
    assert ok["pass"] is True, ok
    bad = checks.check({"expect": {}}, record("Billed 25.2 MB - 90% less; 999 million patents."))
    assert set(bad["unmatched_numbers"]) == {"percent:90", "count:9.99e+08"} and bad["pass"] is False


def test_numbers_quoted_from_the_tools_own_notes_are_known():
    bulk = {**BULK, "bulk": {**BULK["bulk"], "notes": ["on a 10k US full-text sample Parquet ZSTD came within 2%"]}}
    res = checks.check({"expect": {}}, record("Estimate within 2% (measured on a sample); 315.6 GB.", calls=(bulk,)))
    assert res["pass"] is True and "percent:2" in res["known_numbers"]
