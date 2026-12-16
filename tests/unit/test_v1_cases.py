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

"""v1 cases and envelope with an in-memory fake of the data layer (synthetic rows shaped like the real tables).

The live behaviour is checked separately by tests/integration/v1_live_check.py against the real build.
"""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from src.patents_api.main import build_app
from src.patents_api.v1 import cases, paging
from src.patents_api.v1.data import BuildInfo, Usage, iso_date
from src.patents_api.v1.service import V1Service, as_of, attribution

BUILD = BuildInfo(
    build_id="patents_data_btest",
    static_dataset="patents_data_static",
    google_data_as_of=20260924,
    office_actions_version="2026-01-08",
    examiner_citations_version="2026-05-21",
    openalex_version=None,
    switches={"openalex": False, "embeddings": False},
    vector_index_coverage=None,
    status="live",
)

US_META = {
    "publication_number": "US-1-B2",
    "application_number": "US-201800000001-A",
    "uspto_serial": "00000001",
    "family_id": "F1",
    "family_source": "google_family_id",
    "country_code": "US",
    "kind_code": "B2",
    "publication_date": 20191231,
    "filing_date": 20180518,
    "grant_date": 20191231,
    "priority_date": 20170519,
    "priority_claims": [{"application_number": "US-201762508000-P", "filing_date": 20170519}],
    "us_parent": [{"application_number": "US-201715000000-A", "filing_date": 20170101, "type": "continuation"}],
    "inventors": {
        "names": [{"name": "A B", "country": "US"}],
        "source": "this_publication",
        "from_publication": "US-1-B2",
    },
    "assignee_original": {"names": ["Acme Inc."], "source": "this_publication", "from_publication": "US-1-B2"},
    "assignee_english": {
        "names": [{"name": "ACME INC", "country": "US"}],
        "source": "this_publication",
        "from_publication": "US-1-B2",
    },
    "has_text": True,
    "text_source": {"description": "this_publication", "claims": "this_publication"},
    "text_publication": {"description": "US-1-B2", "claims": "US-1-B2"},
    "title_en": "Widget",
    "title_zh": None,
    "abstract_en": "A widget.",
    "abstract_zh": None,
    "cpc_codes": ["A61K"],
}
CN_META = {
    **US_META,
    "publication_number": "CN-2-B",
    "application_number": "CN-201880000002-A",
    "uspto_serial": None,
    "country_code": "CN",
    "kind_code": "B",
    "priority_claims": [],
    "us_parent": [],
    "text_source": {"description": "family_member", "claims": None},
    "text_publication": {"description": "US-1-B2", "claims": None},
}
EVENTS = [
    {
        "status": {"category": "Patented Case", "date": 20191211},
        "date": 20180518,
        "code": "IFEE",
        "description": "fee",
        "category": "other",
        "legal_type": None,
        "o": 0,
    },
    {
        "status": None,
        "date": 20190101,
        "code": "A...",
        "description": "Response",
        "category": "response",
        "legal_type": None,
        "o": 1,
    },
    {
        "status": None,
        "date": 20191231,
        "code": "PGM/",
        "description": "Grant",
        "category": "legal",
        "legal_type": "grant",
        "o": 2,
    },
    {
        "status": None,
        "date": 20200101,
        "code": "PTAC",
        "description": "PTA",
        "category": "bookkeeping",
        "legal_type": "term_adjustment",
        "o": 3,
    },
]


class FakeData:
    """Answers queries by their name; records the parameters each query got."""

    def __init__(self, rows: dict[str, Any]) -> None:
        self.rows = rows
        self.calls: list[tuple[str, dict]] = []

    def build(self) -> BuildInfo:
        return BUILD

    def query(self, name: str, sql: str, params: dict, case: str, usage: Usage, build_id: str | None = None) -> list:
        self.calls.append((name, params))
        v = self.rows.get(name, [])
        return v(params) if callable(v) else v

    def parallel(self, calls: dict[str, Callable[[], Any]]) -> dict[str, Any]:
        return {k: fn() for k, fn in calls.items()}

    def read_text(self, pub: str, usage: Usage) -> dict | None:
        usage.files_read += 1
        return {"publication_number": pub, "description": "Long description.", "claims": "1. A widget."}


def meta_by_pub(params: dict) -> list:
    return [m for m in (US_META, CN_META) if m["publication_number"] == params["p"]]


def svc(**rows: Any) -> tuple[V1Service, FakeData]:
    d = FakeData({"meta": meta_by_pub, **rows})
    return V1Service(d), d  # type: ignore[arg-type]


def test_iso_date() -> None:
    assert iso_date(20260924) == "2026-09-24"
    assert iso_date(None) is None
    assert iso_date(0) is None


def test_as_of_and_attribution() -> None:
    assert as_of(BUILD, {"google", "uspto_peds"}) == {"google": "2026-09-24", "uspto_peds": "2025-03"}
    assert "United States Patent and Trademark Office" in attribution({"google", "office_actions"})
    assert "United States Patent" not in attribution({"google"})


def test_resolve_bare_number_picks_latest() -> None:
    s, _ = svc(resolve=[{"publication_number": "EP-3-B1"}, {"publication_number": "EP-3-A1"}])
    r = s.resolve("EP 3", "latest")["resolved"]
    assert r == {"publication_number": "EP-3-B1", "match": "number_without_kind", "other_matches": ["EP-3-A1"]}


def test_resolve_serial_prefers_grant() -> None:
    s, _ = svc(resolve=[{"publication_number": "US-2018334454-A1"}, {"publication_number": "US-1-B2"}])
    assert s.resolve("15/984,855")["resolved"]["publication_number"] == "US-1-B2"


def test_resolve_not_found_lists_candidates() -> None:
    s, _ = svc(candidates=[{"publication_number": "US-1-A1"}])
    with pytest.raises(cases.NotInDataset) as e:
        s.resolve("US-1-C")
    assert e.value.candidates == ["US-1-A1"]


def test_timeline_us() -> None:
    s, _ = svc(
        filing=[
            {"publication_number": "US-1-A1", "kind_code": "A1", "publication_date": 20181122, "country_code": "US"},
            {"publication_number": "US-1-B2", "kind_code": "B2", "publication_date": 20191231, "country_code": "US"},
        ],
        priority_publications=[
            {
                "bare_application": "US-201715000000",
                "publication_number": "US-9-B1",
                "kind_code": "B1",
                "publication_date": 20180101,
            }
        ],
        claimed_by=[
            {
                "claiming_publication": "US-5-B2",
                "claiming_application": "US-201900000005-A",
                "claiming_filing_date": 20190101,
                "source": "us_continuity",
                "same_family": True,
                "total": 1,
            }
        ],
        us_events=EVENTS,
    )
    env = s.answer("timeline", "US-1-B2")
    d = env["data"]
    assert [e["event"] for e in d["application_events"]["derived"]] == ["filed", "published", "granted"]
    assert d["application_events"]["us_events"]["total"] == 3  # bookkeeping hidden
    assert d["legal_events"]["items"][0]["code"] == "PGM/"
    assert d["legal_events"]["bookkeeping_hidden"] == 1
    assert d["priority_applications"]["items"][1]["publications"][0]["publication_number"] == "US-9-B1"
    assert d["applications_claiming_priority"]["total"] == 1
    assert env["as_of"] == {"google": "2026-09-24", "uspto_peds": "2025-03"}
    assert "United States Patent" in env["attribution"]


def test_timeline_non_us_has_no_legal_events() -> None:
    s, _ = svc(filing=[], claimed_by=[])
    d = s.answer("timeline", "CN-2-B")["data"]
    assert d["legal_events"]["status"] == "extension"


def test_holder_context() -> None:
    s, _ = svc(
        family_owners=[
            {
                "publication_number": "CN-2-B",
                "application_number": "CN-201880000002-A",
                "country_code": "CN",
                "publication_date": 20200101,
                "assignee_original": ["安进"],
                "assignee_english": [{"name": "AMGEN", "country": "US"}],
            },
            {
                "publication_number": "US-1-A1",
                "application_number": "US-201800000001-A",
                "country_code": "US",
                "publication_date": 20181122,
                "assignee_original": ["Acme Inc."],
                "assignee_english": [],
            },
        ],
        us_transfers=[
            {
                "recorded_date": 20180601,
                "execution_date": 20180501,
                "assignors": ["A B"],
                "assignees": ["Acme Inc."],
                "conveyance": "ASSIGNMENT OF ASSIGNORS INTEREST",
            },
            {
                "recorded_date": 20190601,
                "execution_date": None,
                "assignors": ["Acme Inc."],
                "assignees": ["Bank"],
                "conveyance": "SECURITY INTEREST",
            },
        ],
    )
    d = s.answer("holder", "US-1-B2", context=True)["data"]
    ctx = d["assignee_context"]
    assert list(ctx["family_owners"]["by_country"]) == ["CN"]  # own filing left out
    assert [t["type"] for t in ctx["us_ownership_changes"]["items"]] == ["ownership_change", "security_interest"]


def test_family_paging_token_round_trip() -> None:
    items = [
        {
            "publication_number": f"X-{i}-A",
            "application_number": None,
            "country_code": "X",
            "kind_code": "A",
            "publication_date": 20200101,
        }
        for i in range(2)
    ]
    s, d = svc(family=[{"total": 5, "countries": [{"country_code": "X", "n": 5}], "items": items}])
    env = s.answer("family", "US-1-B2", page_size=2)
    tok = env["data"]["members"]["next_page_token"]
    assert env["data"]["members"]["total"] == 5 and tok
    s.answer("family", "US-1-B2", page_token=tok)
    assert d.calls[-1][1]["o"] == 2  # second page starts at offset 2
    with pytest.raises(paging.BadToken):
        s.answer("family", "CN-2-B", page_token=tok)  # token of another patent


def test_citations_labels_and_doi_status() -> None:
    s, _ = svc(
        citations=[
            {
                "ps": "family_member",
                "pf": "EP-7-B1",
                "pt": 1,
                "pi": [{"publication_number": "US-8-A", "application_number": None, "type": "X", "category": "SEA"}],
                "ns": "this_publication",
                "nf": "US-1-B2",
                "nt": 1,
                "ni": [
                    {
                        "text": "J. Mol. Biol. doi 10.1/abc",
                        "doi": "10.1/abc",
                        "doi_source": "in_citation_text",
                        "match_score": None,
                    }
                ],
            }
        ]
    )
    d = s.answer("citations", "US-1-B2")["data"]
    assert d["patent_citations"]["items"][0]["type_label"] == "particularly relevant on its own"
    assert d["patent_citations"]["source"] == "family_member"
    assert d["non_patent_citations"]["doi_matching"]["status"] == "disabled"


def test_cited_by_groups() -> None:
    row = {
        "cited_publication": "US-1-A1",
        "citing_publication": "US-6-B1",
        "citing_publication_date": 20210101,
        "type": None,
        "category": "EXA",
        "total": 1,
    }
    s, _ = svc(cited_by_direct=[{"total": 0, "items": []}], cited_by_filing=[row], cited_by_family=[])
    d = s.answer("cited_by", "US-1-B2")["data"]
    assert d["summary"] == {"direct": 0, "filing": 1, "family": 0}
    assert d["summary_citing_publications"] == {"direct": 0, "filing": 1, "family": 0}  # links = publications here
    with pytest.raises(cases.OptionError):
        s.answer("cited_by", "US-1-B2", group="nope")


def test_similar_vector_disabled_and_google() -> None:
    s, _ = svc(similar_google=[{"similar_google": [{"publication_number": "US-9-B2", "same_family": True}]}])
    assert s.answer("similar", "US-1-B2", method="vector")["data"]["status"] == "disabled"
    assert s.answer("similar", "US-1-B2")["data"]["total"] == 1


def test_text_family_member_and_missing_part() -> None:
    s, _ = svc()
    d = s.answer("text", "CN-2-B", part="both")["data"]
    assert d["description"]["source"] == "family_member"
    assert d["claims"]["status"] == "not_found"


def test_examination_us_and_non_us() -> None:
    s, _ = svc(
        us_events=EVENTS,
        office_actions=[
            {
                "office_action_id": "x",
                "submission_date": 20181201,
                "doc_code": "CTNF",
                "rejections": [],
                "body_text": None,
                "total": 1,
            }
        ],
        examiner_citations=[],
    )
    d = s.answer("examination", "US-1-B2", include_text=False)["data"]
    assert d["office_actions"]["total"] == 1 and d["office_actions"]["text_included"] is False
    assert [e["code"] for e in d["responses"]["items"]] == ["A..."]
    assert s.answer("examination", "CN-2-B")["data"]["events"]["status"] == "extension"


def test_xml_generated() -> None:
    s, _ = svc(
        lists_for_xml=[{"pat": [], "ps": None, "npl": [], "ns": None}],
        family_for_xml=[{"publication_number": "CN-2-B", "publication_date": 20200101}],
    )
    body, env = s.xml("US-1-B2")
    assert body.startswith("<?xml") and 'generated="true"' in body and "<claims" in body
    assert env["build_id"] == "patents_data_btest"


def test_rest_errors() -> None:
    s, _ = svc(candidates=[])
    app = build_app(service=None, v1=s)  # type: ignore[arg-type]
    with TestClient(app) as c:
        assert c.get("/v1/patents/hello/timeline").json()["error"] == "invalid_number"
        r = c.get("/v1/patents/US-1-C/family")
        assert r.status_code == 404 and r.json()["error"] == "not_in_dataset"
        assert c.get("/v1/patents/US-1-B2/similar?method=x").status_code == 400
        assert c.get("/v1/meta").json()["build_id"] == "patents_data_btest"


def test_usage_estimate_cache_hit_is_free_and_minimum_applies() -> None:
    from src.patents_api.v1.data import MIN_BILLED_BYTES, QueryUse

    u = Usage()
    u.add(QueryUse("cached", "j1", 0, 5.0))  # served from BigQuery's result cache: billed 0
    u.add(QueryUse("small", "j2", 5_000_000, 5.0))  # below the 10 MB minimum
    u.add(QueryUse("big", "j3", 50_000_000, 5.0))
    bq = u.to_dict()["bigquery"]
    assert bq["queries"] == 3 and bq["served_from_cache"] == 1
    assert bq["bytes_processed"] == 55_000_000
    assert bq["bytes_billed_estimate"] == MIN_BILLED_BYTES + 50_000_000
    only_cached = Usage()
    only_cached.add(QueryUse("cached", "j4", 0, 1.0))
    assert only_cached.to_dict()["bigquery"]["cost_usd_estimate"] == 0


def test_xml_headers_carry_usage() -> None:
    from src.patents_api.v1.routes import xml_headers

    s, _ = svc(
        lists_for_xml=[{"pat": [], "ps": None, "npl": [], "ns": None}],
        family_for_xml=[],
    )
    _, env = s.xml("US-1-B2")
    h = xml_headers(env)
    assert h["X-BigQuery-Queries"] == str(env["usage"]["bigquery"]["queries"])
    assert {"X-Cost-USD-Estimate", "X-BigQuery-Bytes-Processed", "X-Timing-Ms", "X-Build-Id"} <= set(h)


def test_mcp_tools_listed_and_called() -> None:
    import anyio
    from mcp.server.mcpserver.exceptions import ToolError

    from src.patents_api.main import build_mcp

    items = [{"publication_number": "X-1-A", "application_number": None, "country_code": "X", "kind_code": "A",
              "publication_date": 20200101}]  # fmt: skip
    s, d = svc(family=[{"total": 1, "countries": [], "items": items}])
    mcp = build_mcp(service=None, v1=s)  # type: ignore[arg-type]
    names = {t.name for t in anyio.run(mcp.list_tools)}
    v1_tools = {"resolve_patent", "get_timeline", "get_holder", "get_family", "get_citations", "get_cited_by",
                "get_similar", "get_text", "get_xml", "get_examination", "get_meta"}  # fmt: skip
    assert v1_tools <= names
    anyio.run(mcp.call_tool, "get_family", {"number": "US-1-B2"})
    assert d.calls[-1][1]["n"] == 20  # agent default page size
    with pytest.raises(ToolError):
        anyio.run(mcp.call_tool, "get_timeline", {"number": "hello"})


def test_vector_marks_and_excludes_family(monkeypatch: Any) -> None:
    import dataclasses

    import src.patents_api.v1.service as service_mod

    on = dataclasses.replace(BUILD, switches={"embeddings": True})
    hits = [{"publication_number": "US-9-B2", "score": 0.99}, {"publication_number": "CN-8-A", "score": 0.98},
            {"publication_number": "EP-7-A1", "score": 0.97}]  # fmt: skip
    s, d = svc(vector_search=hits, vector_family_marks=[{"publication_number": "US-9-B2"}])
    monkeypatch.setattr(d, "build", lambda: on)
    data = s.answer("similar", "US-1-B2", method="vector")["data"]
    assert [(i["publication_number"], i["same_family"], i["country"]) for i in data["items"]] == [
        ("US-9-B2", True, "US"), ("CN-8-A", False, "CN"), ("EP-7-A1", False, "EP")]  # fmt: skip
    assert d.calls[-2][1]["k"] == 26 and d.calls[-1][1]["h"] == ["US-9-B2", "CN-8-A", "EP-7-A1"]
    calls_before = len(d.calls)
    env = s.answer("similar", "US-1-B2", method="vector", exclude_family=True, top_k=2)
    assert len(env["data"]["items"]) == 2 and not any(i["same_family"] for i in env["data"]["items"])
    assert d.calls[-1][0] == "vector_search" and d.calls[-1][1]["f"] == "F1"  # filtered inside the search
    assert len(d.calls) - calls_before == 2  # meta + vector search, no family lookup needed
    assert service_mod.CASES["similar"] is cases.similar


def test_cited_by_counts_distinct_citing_publications() -> None:
    """A patent citing two family members is two links but one citing publication (validation v2, finding 1)."""
    rows = [
        {"cited_publication": f"US-{i}-B2", "citing_publication": "EP-9-A1", "citing_publication_date": 20250101,
         "type": None, "category": "APP", "total": 2, "citing_publications": 1}
        for i in (5, 6)
    ]  # fmt: skip
    s, _ = svc(cited_by_direct=[{"total": 0, "items": []}], cited_by_filing=[], cited_by_family=rows)
    d = s.answer("cited_by", "US-1-B2")["data"]
    assert d["family"]["total"] == 2 and d["family"]["citing_publications"] == 1
    assert d["summary"]["family"] == 2 and d["summary_citing_publications"]["family"] == 1
