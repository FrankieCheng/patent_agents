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

"""v1 REST routes and MCP tools (api_design.md sections 2, 7 and 9). Same JSON from both."""

from collections.abc import Callable
from typing import Annotated, Any

import anyio
from fastapi import FastAPI, Path, Query
from fastapi.responses import JSONResponse, Response
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from src.patents_api.v1 import cases, paging
from src.patents_api.v1.data import BuildGone, BuildMissing, iso_date
from src.patents_api.v1.numbers import InvalidNumber
from src.patents_api.v1.service import V1Service

AGENT_PAGE_SIZE = 20  # agent context is the scarce resource (api_design.md section 9)


def _error(exc: Exception, svc: V1Service) -> JSONResponse:
    if isinstance(exc, InvalidNumber):
        return JSONResponse(status_code=400, content={"error": "invalid_number", "hint": str(exc)})
    if isinstance(exc, (cases.OptionError, paging.BadToken)):
        return JSONResponse(status_code=400, content={"error": "invalid_option", "hint": str(exc)})
    if isinstance(exc, cases.NotInDataset):
        as_of = iso_date(svc.data.build().google_data_as_of)
        return JSONResponse(
            status_code=404, content={"error": "not_in_dataset", "as_of": as_of, "candidates": exc.candidates}
        )
    if isinstance(exc, BuildGone):
        return JSONResponse(status_code=409, content={"error": "restart_paging"})
    if isinstance(exc, BuildMissing):
        return JSONResponse(status_code=503, content={"error": "no_live_build"}, headers={"Retry-After": "60"})
    raise exc


def xml_headers(env: dict[str, Any]) -> dict[str, str]:
    """Case 8 answers XML, so the envelope's facts travel as headers: build, data date, attribution and what the
    call used (same figures as the JSON `usage` block)."""
    bq = env["usage"]["bigquery"]
    return {
        "X-Build-Id": env["build_id"],
        "X-Data-As-Of": str(env["as_of"].get("google")),
        "X-Attribution": env["attribution"][:900],
        "X-BigQuery-Queries": str(bq["queries"]),
        "X-BigQuery-Bytes-Processed": str(bq["bytes_processed"]),
        "X-BigQuery-Bytes-Billed-Estimate": str(bq["bytes_billed_estimate"]),
        "X-Cost-USD-Estimate": f"{bq['cost_usd_estimate']:.6f}",
        "X-Text-Files-Read": str(env["usage"]["text_files_read"]),
        "X-Timing-Ms": str(env["usage"]["timing_ms"]),
    }


# ---- API reference text (shown in the API's OpenAPI document and exported to the explorer page) ----
P = {
    "number": "Patent number in any common form: CN110997668B, CN-110997668-B, US 2017/0307297 A1, EP 3630761, "
    "ZL201880047910.X (CN application), 15/984,855 or 15984855 (US serial), JPH10-205411A.",
    "match": "Number without kind code or application number: latest = answer for the latest publication (usually "
    "the grant) and list the others; all = list every match (resolve only); strict = candidates only.",
    "page_token": "Token from a list's next_page_token; returns the next page of that list only.",
    "page_size": "Items per list page, 1-200 (default 50).",
    "include_bookkeeping": "Switch. Also show US bookkeeping events (fee-size class changes, patent term adjustment "
    "records), hidden by default.",
    "context": "Switch. Add owner context: the assignees of family members by country, and US recorded ownership "
    "transfers (to about 2016). Never merged into the assignee itself.",
    "type": "simple = Google's simple family (same priority claims). extended: an extension option, switched off in "
    "this build.",
    "group": "all = three groups; direct = cites this publication; filing = cites another publication of the same "
    "filing; family = cites a family member (citations from inside the family removed).",
    "method": "Switch. google = Google Patents' similar list (no score). vector = nearest patents by Google's "
    "64-number embedding, with a score (about 5.8 GB, $0.04 and 3 s per call).",
    "exclude_family": "Switch (vector only). Leave out the patent's own family members (about 7.5 GB, $0.04 and 4 s "
    "per call).",
    "top_k": "Vector results, 1-25.",
    "part": "claims | description | both. English text; non-US patents get a US family member's text when one exists.",
    "include_text": "Switch. Include the full text of each US office action letter (larger, costlier answer).",
}
ERRORS = {  # error answers of every v1 endpoint (_error above); exported to the explorer page's API panel
    "400": "invalid_number / invalid_option: the number or an option could not be read; hint says why.",
    "404": "not_in_dataset: no publication matches; candidates lists close numbers, as_of gives the data date.",
    "409": "restart_paging: the page token belongs to a build that has since been replaced; call again without it.",
    "503": "no_live_build: no build is live (only during a switch); retry after the Retry-After seconds.",
}
SWITCH = {"x-switch": True}  # marks an option that adds or changes content (the explorer page highlights it)
DOC = {
    "meta": "The live build, the data date of each source, the switches of this build and the attribution text.",
    "resolve": "Normalises the input number and finds its publication(s). Returns publication_number, the kind of "
    "match and other matching publications.",
    "timeline": "Returns: application (number, filing date); application_events.derived (filed / published / granted "
    "from publication dates, all countries); application_events.us_events (USPTO prosecution events, US only); "
    "legal_events (US legal-status events and status at the Mar 2025 snapshot; other countries: extension); "
    "priority_applications (what this patent claims priority from, with their publications); "
    "applications_claiming_priority (later filings claiming this one).",
    "holder": "Returns: inventors (with source: this publication / same filing / family member); "
    "assignee_as_last_published in original language and English (same filing only). With context=true also "
    "assignee_context.",
    "family": "Returns: family_id, countries (publications per country) and members (paged, newest first).",
    "citations": "Returns: patent_citations (with relevance type and category labels) and non_patent_citations (text "
    "and DOI where written in the text). If the patent has none, the list of another publication of the same filing "
    "or a family member is given, labelled with source and from_publication.",
    "cited_by": "Returns the selected groups (direct, filing, family), each paged newest first. total counts citation "
    "links; citing_publications counts distinct citing publications (a patent citing several family members counts "
    "once). summary and summary_citing_publications give both per group.",
    "similar": "Returns items: publication_number, same_family and, for vector, score and country.",
    "text": "Returns description and/or claims: text, length, language, source (this_publication / same_application "
    "/ family_member) and from_publication.",
    "xml": "Returns application/xml: bibliographic data, priorities, parties, citations, family, abstract and text "
    "where available, WIPO ST.36-style tags, marked generated. Cost and data date in X- headers.",
    "examination": "US only. Returns status_at_snapshot, events (all USPTO events, paged), responses (dates of "
    "applicant replies), office_actions (letters, text optional) and examiner_citations (references with passages).",
}
# Chinese texts for the explorer's API panel (exported by src/patents_ui/api_reference.py; the API itself answers in
# English). Keep each entry in step with its English text above; tests/unit/test_api_reference.py checks coverage.
SUMMARY_ZH = {
    "meta": "当前数据版本、各来源数据日期和开关",
    "resolve": "将任意格式的专利号转换为公开号",
    "timeline": "需求 1：专利时间线与法律信息",
    "holder": "需求 2：发明人与权利人",
    "family": "需求 3：同族专利",
    "citations": "需求 4：引用文献与 DOI",
    "cited-by": "需求 5：被引用情况",
    "similar": "需求 6：相似专利",
    "text": "需求 7：说明书与权利要求",
    "xml": "需求 8：生成的 XML 文档",
    "examination": "需求 9：美国审查记录",
}
DOC_ZH = {
    "meta": "当前生效的数据版本、各数据来源的日期、本版本的开关设置以及数据来源声明。",
    "resolve": "规范化输入的专利号并找到对应的公开文献，返回公开号、匹配方式以及其他匹配的公开文献。",
    "timeline": "返回：申请（申请号、申请日）；由公开日期得出的申请、公开、授权事件（所有国家）；美国审查事件"
    "（USPTO 数据）；法律事件（美国法律状态事件及 2025 年 3 月快照时的状态，其他专利局可作为扩展接入）；本专利"
    "要求的优先权申请及其公开；要求本申请优先权的后续申请。",
    "holder": "返回：发明人（标注来源：本公开 / 同一申请 / 同族成员）；最近公开的权利人，含原文和英文（仅取自"
    "同一申请）。context=true 时另返回权利人背景。",
    "family": "返回：同族 ID、按国家统计的公开数量，以及同族成员列表（分页，按时间倒序）。",
    "citations": "返回：专利引用（含相关性类型和类别标签）及非专利引用（原文及文中给出的 DOI）。若本专利没有引"
    "用，则给出同一申请的其他公开或同族成员的引用，并标注来源。",
    "cited_by": "返回所选分组（直接引用、同一申请、同族），每组分页并按时间倒序。total 为引用关系数；citing_pu"
    "blications 为不重复的施引公开数（一件专利引用多个同族成员只计一次）。summary 和 summary_citing_publicatio"
    "ns 分别给出各组两种计数。",
    "similar": "返回结果列表：公开号、是否同族；向量检索另返回相似度分数和国家。",
    "text": "返回说明书和/或权利要求：全文、长度、语言、来源（本公开 / 同一申请 / 同族成员）及来源公开号。",
    "xml": "返回 application/xml：著录项目、优先权、当事人、引用、同族、摘要及可用全文，采用 WIPO ST.36 风格标"
    "签，并标明为生成文档。费用和数据日期在 X- 响应头中。",
    "examination": "美国专利。返回快照时的状态、全部 USPTO 事件（分页）、申请人答复日期、审查意见通知书（全文"
    "可选）以及审查员引用文献（含引用段落）。",
}
P_ZH = {
    "number": "任意常见格式的专利号：CN110997668B、CN-110997668-B、US 2017/0307297 A1、EP 3630761、ZL201880047"
    "910.X（中国申请号）、15/984,855 或 15984855（美国申请序列号）、JPH10-205411A。",
    "match": "不带类型代码的号码或申请号：latest = 按最新公开（通常为授权）回答并列出其他公开；all = 列出全部"
    "匹配（仅用于 resolve）；strict = 只返回候选。",
    "page_token": "来自列表 next_page_token 的令牌，只返回该列表的下一页。",
    "page_size": "每页条数，1-200（默认 50）。",
    "include_bookkeeping": "开关。同时显示美国记账类事件（费用等级变更、专利期限调整记录），默认隐藏。",
    "context": "开关。增加权利人背景：各国同族成员的权利人，以及美国权利转移记录（至约 2016 年）。不会合并到权"
    "利人字段中。",
    "type": "simple = Google 简单同族（相同优先权）。extended：扩展选项，本版本关闭。",
    "group": "all = 三组全部；direct = 直接引用本公开；filing = 引用同一申请的其他公开；family = 引用同族成员"
    "（已去除同族内部引用）。",
    "method": "开关。google = Google Patents 相似列表（无分数）。vector = 基于 Google 64 维专利向量的最近邻，"
    "带分数（每次约 5.8 GB、0.04 美元、3 秒）。",
    "exclude_family": "开关（仅向量检索）。结果中排除本专利的同族成员（每次约 7.5 GB、0.04 美元、4 秒）。",
    "top_k": "向量检索结果数，1-25。",
    "part": "claims | description | both。英文全文；非美国专利在有美国同族时使用其全文。",
    "include_text": "开关。包含每份美国审查意见通知书的全文（结果更大、费用更高）。",
}
ERRORS_ZH = {
    "400": "invalid_number / invalid_option：无法识别号码或参数，hint 给出原因。",
    "404": "not_in_dataset：没有匹配的公开；candidates 列出相近号码，as_of 给出数据日期。",
    "409": "restart_paging：分页令牌所属的数据版本已被替换，请去掉令牌重新调用。",
    "503": "no_live_build：当前没有生效的数据版本（仅在切换期间），请在 Retry-After 秒后重试。",
}


Number = Annotated[str, Path(description=P["number"], examples=["CN110997668B"])]
Match = Annotated[str, Query(description=P["match"], json_schema_extra={"enum": ["latest", "all", "strict"]})]
PageToken = Annotated[str | None, Query(description=P["page_token"])]
PageSize = Annotated[int | None, Query(description=P["page_size"])]


def add_routes(app: FastAPI, svc: V1Service) -> None:
    for exc_type in (InvalidNumber, cases.OptionError, paging.BadToken, cases.NotInDataset, BuildGone, BuildMissing):
        app.add_exception_handler(exc_type, lambda _req, exc: _error(exc, svc))  # type: ignore[arg-type, return-value]

    @app.get("/v1/meta", tags=["meta"], summary="Live build, data dates, switches", description=DOC["meta"])
    def meta() -> dict[str, Any]:
        return svc.meta()

    @app.get("/v1/resolve/{number:path}", tags=["input"], summary="Turn any number form into a publication number",
             description=DOC["resolve"])  # fmt: skip
    def resolve(number: Number, match: Match = "latest") -> dict[str, Any]:
        return svc.resolve(number, match)

    @app.get("/v1/patents/{number:path}/timeline", tags=["1 timeline and legal"],
             summary="Case 1: timeline and legal events", description=DOC["timeline"])  # fmt: skip
    def timeline(
        number: Number,
        match: Match = "latest",
        page_token: PageToken = None,
        page_size: PageSize = None,
        include_bookkeeping: Annotated[
            bool, Query(description=P["include_bookkeeping"], json_schema_extra=SWITCH)
        ] = False,
    ) -> dict[str, Any]:
        return svc.answer("timeline", number, match, page_token, page_size, include_bookkeeping=include_bookkeeping)

    @app.get("/v1/patents/{number:path}/holder", tags=["2 holder"], summary="Case 2: inventors and assignee",
             description=DOC["holder"])  # fmt: skip
    def holder(
        number: Number,
        match: Match = "latest",
        context: Annotated[bool, Query(description=P["context"], json_schema_extra=SWITCH)] = False,
    ) -> dict[str, Any]:
        return svc.answer("holder", number, match, context=context)

    @app.get("/v1/patents/{number:path}/family", tags=["3 family"], summary="Case 3: family members",
             description=DOC["family"])  # fmt: skip
    def family(
        number: Number,
        match: Match = "latest",
        page_token: PageToken = None,
        page_size: PageSize = None,
        family_type: Annotated[
            str, Query(alias="type", description=P["type"], json_schema_extra={"enum": ["simple", "extended"]})
        ] = "simple",  # fmt: skip
    ) -> dict[str, Any]:
        return svc.answer("family", number, match, page_token, page_size, family_type=family_type)

    @app.get("/v1/patents/{number:path}/citations", tags=["4 citations"], summary="Case 4: citations and DOIs",
             description=DOC["citations"])  # fmt: skip
    def citations(
        number: Number, match: Match = "latest", page_token: PageToken = None, page_size: PageSize = None
    ) -> dict[str, Any]:
        return svc.answer("citations", number, match, page_token, page_size)

    @app.get("/v1/patents/{number:path}/cited-by", tags=["5 cited by"], summary="Case 5: patents citing this one",
             description=DOC["cited_by"])  # fmt: skip
    def cited_by(
        number: Number,
        match: Match = "latest",
        page_token: PageToken = None,
        page_size: PageSize = None,
        group: Annotated[
            str, Query(description=P["group"], json_schema_extra={"enum": ["all", "direct", "filing", "family"]})
        ] = "all",  # fmt: skip
    ) -> dict[str, Any]:
        return svc.answer("cited_by", number, match, page_token, page_size, group=group)

    @app.get("/v1/patents/{number:path}/similar", tags=["6 similar"], summary="Case 6: similar patents",
             description=DOC["similar"])  # fmt: skip
    def similar(
        number: Number,
        match: Match = "latest",
        method: Annotated[
            str, Query(description=P["method"], json_schema_extra={"enum": ["google", "vector"], **SWITCH})
        ] = "google",  # fmt: skip
        exclude_family: Annotated[bool, Query(description=P["exclude_family"], json_schema_extra=SWITCH)] = False,
        top_k: Annotated[int, Query(description=P["top_k"], ge=1, le=25)] = 25,
    ) -> dict[str, Any]:
        return svc.answer("similar", number, match, method=method, exclude_family=exclude_family, top_k=top_k)

    @app.get("/v1/patents/{number:path}/text", tags=["7 description and claims"],
             summary="Case 7: description and claims", description=DOC["text"])  # fmt: skip
    def text(
        number: Number,
        match: Match = "latest",
        part: Annotated[
            str, Query(description=P["part"], json_schema_extra={"enum": ["claims", "description", "both"]})
        ] = "claims",  # fmt: skip
    ) -> dict[str, Any]:
        return svc.answer("text", number, match, part=part)

    @app.get("/v1/patents/{number:path}/xml", tags=["8 XML"], summary="Case 8: generated XML document",
             description=DOC["xml"], response_class=Response)  # fmt: skip
    def xml(number: Number, match: Match = "latest") -> Response:
        body, env = svc.xml(number, match)
        return Response(content=body, media_type="application/xml", headers=xml_headers(env))

    @app.get("/v1/patents/{number:path}/examination", tags=["9 examination"], summary="Case 9: US examination history",
             description=DOC["examination"])  # fmt: skip
    def examination(
        number: Number,
        match: Match = "latest",
        page_token: PageToken = None,
        page_size: PageSize = None,
        include_text: Annotated[bool, Query(description=P["include_text"], json_schema_extra=SWITCH)] = False,
    ) -> dict[str, Any]:
        return svc.answer("examination", number, match, page_token, page_size, include_text=include_text)


def add_tools(mcp: MCPServer, svc: V1Service) -> None:
    async def call(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        try:
            return await anyio.to_thread.run_sync(lambda: fn(*args, **kwargs))
        except (InvalidNumber, cases.OptionError, paging.BadToken) as exc:
            raise ToolError(str(exc)) from exc
        except cases.NotInDataset as exc:
            raise ToolError(f"not in dataset; candidates: {exc.candidates}") from exc
        except BuildGone as exc:
            raise ToolError("page token expired (build replaced); start paging again") from exc

    @mcp.tool(structured_output=True)
    async def resolve_patent(number: str, match: str = "latest") -> dict[str, Any]:
        """Turn any patent number form (CN110997668B, US 2017/0307297 A1, ZL201880047910.X, 15/984,855) into
        Google's publication number. match=latest (default) | all | strict."""
        return await call(svc.resolve, number, match)

    @mcp.tool(structured_output=True)
    async def get_timeline(
        number: str, page_size: int = AGENT_PAGE_SIZE, page_token: str | None = None, include_bookkeeping: bool = False
    ) -> dict[str, Any]:
        """Case 1: filing / publication / grant events, US prosecution and legal events (expiry, fees, abandonment),
        priority applications and applications claiming priority. US only for prosecution and legal events:
        non-US legal events are not in Google's public data."""
        return await call(
            svc.answer, "timeline", number, "latest", page_token, page_size, include_bookkeeping=include_bookkeeping
        )

    @mcp.tool(structured_output=True)
    async def get_holder(number: str, context: bool = False) -> dict[str, Any]:
        """Case 2: inventors and assignee as last published (original language and English), each with its source.
        context=true adds family members' owners by country and US recorded ownership changes (to about 2016)."""
        return await call(svc.answer, "holder", number, context=context)

    @mcp.tool(structured_output=True)
    async def get_family(
        number: str, page_size: int = AGENT_PAGE_SIZE, page_token: str | None = None
    ) -> dict[str, Any]:
        """Case 3: simple-family members (same invention in other countries) with a country summary."""
        return await call(svc.answer, "family", number, "latest", page_token, page_size)

    @mcp.tool(structured_output=True)
    async def get_citations(
        number: str, page_size: int = AGENT_PAGE_SIZE, page_token: str | None = None
    ) -> dict[str, Any]:
        """Case 4: patents and non-patent literature this patent cites, with DOIs where written in the citation text.
        If the patent has no citations, those of its other publication or a family member are given (labelled)."""
        return await call(svc.answer, "citations", number, "latest", page_token, page_size)

    @mcp.tool(structured_output=True)
    async def get_cited_by(
        number: str, group: str = "all", page_size: int = AGENT_PAGE_SIZE, page_token: str | None = None
    ) -> dict[str, Any]:
        """Case 5: later patents citing this one: direct, via its other publication (filing), via family members."""
        return await call(svc.answer, "cited_by", number, "latest", page_token, page_size, group=group)

    @mcp.tool(structured_output=True)
    async def get_similar(
        number: str, method: str = "google", exclude_family: bool = False, top_k: int = 25
    ) -> dict[str, Any]:
        """Case 6: similar patents. method=google (Google Patents' list) or vector (embedding search, if switched
        on; returns a score)."""
        return await call(svc.answer, "similar", number, method=method, exclude_family=exclude_family, top_k=top_k)

    @mcp.tool(structured_output=True)
    async def get_text(number: str, part: str = "claims") -> dict[str, Any]:
        """Case 7: description and/or claims (part=claims | description | both), English. Non-US patents get the
        text of a US family member when one exists (labelled)."""
        return await call(svc.answer, "text", number, part=part)

    @mcp.tool(structured_output=False)
    async def get_xml(number: str) -> str:
        """Case 8: the patent as one generated XML document (WIPO ST.36-style tags)."""
        body, _ = await call(svc.xml, number)
        return body

    @mcp.tool(structured_output=True)
    async def get_examination(
        number: str, include_text: bool = False, page_size: int = AGENT_PAGE_SIZE, page_token: str | None = None
    ) -> dict[str, Any]:
        """Case 9: US examination history: events, applicant response dates, office actions (text optional) and
        references cited by the examiner. US only: non-US examination history is not in Google's public data."""
        return await call(svc.answer, "examination", number, "latest", page_token, page_size, include_text=include_text)

    @mcp.tool(structured_output=True)
    async def get_meta() -> dict[str, Any]:
        """Live build, data as-of dates per source, switches and attribution text."""
        return await call(svc.meta)
