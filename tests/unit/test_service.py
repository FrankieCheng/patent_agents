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

import json
import logging

import pytest

from src.patents_api import validate
from src.patents_api.service import NO_FULLTEXT_NON_US, NO_FULLTEXT_US, PatentService
from src.patents_api.store import PatentStore
from tests.unit.fakes import FakeBigQuery, FakeStorage, gz_json

US = "US-11809674-B2"
CN = "CN-1203913-A"
PATENTS = {
    US: {"publication_number": US, "country_code": "US", "title_en": "A device"},
    CN: {"publication_number": CN, "country_code": "CN", "title_en": "A method", "title_zh": "一种方法"},
}
DOC = {
    "publication_number": US,
    "title": "A device",
    "abstract": "Short.",
    "claims": "1. A device.",
    "description": "x" * 50,
}
MANIFEST = b'{"objects": 22321846, "raw_bytes": 1305372000000, "gzip_bytes": 265080000000}'


def make(objects=None, raw_bytes=250_000_000_000):
    bq = FakeBigQuery(PATENTS, raw_bytes=raw_bytes)
    gcs = FakeStorage(objects if objects is not None else {f"perpatent/US/{US}.json.gz": gz_json(DOC)})
    return PatentService(PatentStore(bq, gcs)), bq


def test_lookup_returns_patent_and_metrics_with_raw_comparison():
    svc, bq = make()
    out = svc.lookup_patent(" us-11809674-b2 ")
    assert out["data"]["found"] is True and out["data"]["patent"]["title_en"] == "A device"
    m = out["metrics"]
    assert m["bigquery"]["bytes_billed"] == 13_631_488
    assert m["raw_table_comparison"]["bytes_billed_estimate"] == 250_000_000_000
    assert m["raw_table_comparison"]["times_more_than_this_answer"] == round(250_000_000_000 / 13_631_488)
    assert len(bq.queries) == 2  # lookup + dry run
    assert "abstract" not in bq.queries[0][0]


def test_lookup_with_abstract_and_without_comparison():
    svc, bq = make()
    out = svc.lookup_patent(US, include_abstract=True, compare_raw=False)
    assert out["metrics"]["raw_table_comparison"] is None
    assert len(bq.queries) == 1 and "abstract_en" in bq.queries[0][0]


def test_lookup_missing_patent_is_not_found():
    svc, _ = make()
    assert svc.lookup_patent("US-1-B2")["data"] == {"publication_number": "US-1-B2", "found": False, "patent": None}


def test_batch_reports_found_and_missing():
    svc, _ = make()
    data = svc.lookup_patents([US, CN, "EP-1-B1"])["data"]
    assert (data["requested"], data["found"], data["missing"]) == (3, 2, ["EP-1-B1"])


def test_full_text_reads_file_without_bigquery_job():
    svc, bq = make()
    out = svc.get_full_text(US, sections=["claims", "description"], max_chars=10)
    sec = out["data"]["sections"]
    assert sec["claims"] == {"text": "1. A devic", "chars": 12, "truncated": True}
    assert sec["description"]["chars"] == 50 and sec["description"]["truncated"] is True
    assert out["metrics"]["bigquery"] is None
    assert out["metrics"]["storage"]["objects_read"] == 1 and out["metrics"]["storage"]["gzip_bytes"] > 0
    assert all(cfg.dry_run for _, cfg in bq.queries)  # only the free comparison ran


def test_full_text_non_us_needs_no_file_read():
    svc, _ = make(objects={})
    out = svc.get_full_text(CN, compare_raw=False)
    assert out["data"]["message"] == NO_FULLTEXT_NON_US and out["metrics"]["storage"] is None


def test_full_text_us_without_file():
    svc, _ = make(objects={})
    out = svc.get_full_text(US, compare_raw=False)
    assert out["data"] == {"publication_number": US, "found": False, "message": NO_FULLTEXT_US}
    assert out["metrics"]["storage"]["objects_read"] == 1


def test_bulk_package_info_both_uses_real_sizes():
    svc, _ = make(objects={"manifest/perpatent_US.json": MANIFEST})
    data = svc.bulk_package_info("both")["data"]
    assert data["parts"]["lightweight_table"]["rows"] == 173_516_400
    assert data["parts"]["full_text"]["objects"] == 22_321_846
    assert data["total_package_bytes"] == 60_000_000_000 + 265_080_000_000
    assert data["transfer_to_china_cost_usd_per_copy"] > 0


def test_bulk_package_info_table_only_reads_no_storage():
    svc, _ = make(objects={})
    out = svc.bulk_package_info("lightweight_table")
    assert "full_text" not in out["data"]["parts"] and out["metrics"]["storage"] is None


@pytest.mark.parametrize(
    "call",
    [
        lambda s: s.lookup_patent("bad"),
        lambda s: s.lookup_patents(["US-1-B2"] * 101),
        lambda s: s.get_full_text(US, sections=["figures"]),
        lambda s: s.bulk_package_info("everything"),
    ],
)
def test_bad_input_raises_before_any_query(call):
    svc, bq = make()
    with pytest.raises(validate.InvalidInput):
        call(svc)
    assert bq.queries == []


def test_real_query_carries_labels_for_cost_by_tool():
    svc, bq = make()
    svc.lookup_patents([US, CN], include_abstract=True, compare_raw=False)
    cfg = bq.queries[0][1]
    assert cfg.labels == {"app": "patents-api", "tool": "lookup_patents", "abstract": "true"}


def test_each_tool_call_logs_one_json_line_with_cost(caplog):
    svc, _ = make()
    with caplog.at_level(logging.INFO, logger="patents_api"):
        out = svc.lookup_patent(US)
    lines = [json.loads(r.getMessage()) for r in caplog.records]
    assert len(lines) == 1
    line = lines[0]
    assert (line["message"], line["tool"]) == ("tool_call", "lookup_patent")
    assert line["request"] == {"patents": 1, "abstract": False}
    assert line["bigquery_bytes_billed"] == out["metrics"]["bigquery"]["bytes_billed"]
    assert line["raw_table_bytes_estimate"] == 250_000_000_000
    assert line["bigquery_job_ids"] == out["metrics"]["bigquery"]["job_ids"] == ["job-1"]
    assert line["response_bytes_json"] == out["metrics"]["response"]["data_bytes_json"]


def test_full_text_log_line_has_no_bigquery_bill(caplog):
    svc, _ = make()
    with caplog.at_level(logging.INFO, logger="patents_api"):
        svc.get_full_text(US, compare_raw=False)
    line = json.loads(caplog.records[-1].getMessage())
    assert (line["tool"], line["bigquery_bytes_billed"], line["storage_objects_read"]) == ("get_full_text", 0, 1)


def test_single_lookup_is_labelled_and_dry_runs_carry_no_labels():
    svc, bq = make()
    svc.lookup_patent(US)
    real = [cfg for _, cfg in bq.queries if not cfg.dry_run]
    dry = [cfg for _, cfg in bq.queries if cfg.dry_run]
    assert [cfg.labels for cfg in real] == [{"app": "patents-api", "tool": "lookup_patent", "abstract": "false"}]
    assert len(dry) == 1 and dry[0].labels == {}


def test_failed_tool_call_logs_an_error_line_and_re_raises(caplog):
    bq = FakeBigQuery(PATENTS, fail=RuntimeError("backend down"))
    svc = PatentService(PatentStore(bq, FakeStorage()))
    with caplog.at_level(logging.INFO, logger="patents_api"), pytest.raises(RuntimeError, match="backend down"):
        svc.lookup_patent(US, compare_raw=False)
    line = json.loads(caplog.records[-1].getMessage())
    assert line == {
        "severity": "ERROR",
        "message": "tool_call_failed",
        "tool": "lookup_patent",
        "error": "RuntimeError",
    }
    assert caplog.records[-1].levelno == logging.ERROR


def test_bad_input_logs_a_warning_line(caplog):
    svc, _ = make()
    with caplog.at_level(logging.INFO, logger="patents_api"), pytest.raises(validate.InvalidInput):
        svc.get_full_text("bad")
    line = json.loads(caplog.records[-1].getMessage())
    assert (line["severity"], line["tool"], line["error"]) == ("WARNING", "get_full_text", "InvalidInput")


def test_lookup_uses_the_cache_by_default_and_can_skip_it():
    service, bq = make()
    on = service.lookup_patent(US)
    real = [cfg for _, cfg in bq.queries if not cfg.dry_run]
    assert real[-1].use_query_cache is True and on["metrics"]["bigquery"]["cache_skipped"] is False
    off = service.lookup_patents([US, CN], use_cache=False)
    real = [cfg for _, cfg in bq.queries if not cfg.dry_run]
    assert real[-1].use_query_cache is False and off["metrics"]["bigquery"]["cache_skipped"] is True


def test_data_facts_from_metadata_and_manifest_with_storage_cost():
    service, bq = make({"manifest/perpatent_US.json": MANIFEST})
    f = service.data_facts()
    assert all(cfg.dry_run for _, cfg in bq.queries) and len(bq.queries) == 2  # two free dry runs, no real query
    assert f["public_table"]["lookup_bytes"] == f["public_table"]["lookup_with_abstract_bytes"] == 250_000_000_000
    assert f["public_table"]["lookup_usd"] == 1.42  # 250e9 B = 227.37 GiB = 0.2220 TiB x $6.25
    assert f["public_table"]["table"] == "patents-public-data.patents.publications"
    assert f["lightweight_table"]["logical_bytes"] == 189_488_848_256
    # 189,488,848,256 B = 176.48 GiB x $0.02; 265,080,000,000 B = 246.87 GiB x $0.020
    assert f["lightweight_table"]["storage_usd_per_month"] == 3.53
    assert f["full_text_files"] == {"objects": 22_321_846, "gzip_bytes": 265_080_000_000, "storage_usd_per_month": 4.94}
    assert f["per_request"] == {"lookup_min_bytes": 10_485_760, "lookup_min_usd": 0.00006, "file_read_usd": 4e-07}
    assert f["prices"]["sources"] and f["prices"]["as_of"]


def test_data_facts_missing_manifest_keys_are_none_not_zero():
    service, _ = make({"manifest/perpatent_US.json": b'{"run": "x"}'})
    f = service.data_facts()["full_text_files"]
    assert f == {"objects": None, "gzip_bytes": None, "storage_usd_per_month": None}
