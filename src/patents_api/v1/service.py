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

"""v1 answers: the response envelope around each case (api_design.md section 4).

{input, resolved, data, as_of, build_id, warnings, attribution, usage}. `as_of` and `attribution` list only the
sources the answer used (operations_design.md section 9 for the wording).
"""

from collections.abc import Callable
from typing import Any

from src.patents_api.v1 import cases, paging, xmlgen
from src.patents_api.v1.data import BuildInfo, Data, Usage, iso_date

ATTRIBUTION = {
    "google": (
        "Contains data from Google Patents Public Data (IFI CLAIMS Patent Services and Google) and Google Patents "
        "Research Data (Google, based on data provided by IFI CLAIMS Patent Services and OntoChem), licensed CC BY "
        "4.0 (https://creativecommons.org/licenses/by/4.0/). Values combined and filled by this service."
    ),
    "uspto": "Source: United States Patent and Trademark Office, www.uspto.gov.",
}
USPTO_SOURCES = {"uspto_peds", "uspto_assignment", "office_actions", "examiner_citations"}

CASES: dict[str, Callable[..., dict[str, Any]]] = {
    "timeline": cases.timeline,
    "holder": cases.holder,
    "family": cases.family,
    "citations": cases.citations,
    "cited_by": cases.cited_by,
    "similar": cases.similar,
    "text": cases.text,
    "examination": cases.examination,
}


def as_of(info: BuildInfo, sources: set[str]) -> dict[str, Any]:
    values = {
        "google": iso_date(info.google_data_as_of),
        "uspto_peds": "2025-03",
        "uspto_assignment": "2016",
        "office_actions": info.office_actions_version,
        "examiner_citations": info.examiner_citations_version,
        "openalex": info.openalex_version,
    }
    return {k: values[k] for k in sorted(sources) if k in values}


def attribution(sources: set[str]) -> str:
    parts = [ATTRIBUTION["google"]]
    if sources & USPTO_SOURCES:
        parts.append(ATTRIBUTION["uspto"])
    return " ".join(parts)


class V1Service:
    def __init__(self, data: Data) -> None:
        self.data = data

    def _context(
        self, case: str, raw: str, match: str, page_token: str | None, size: int | None, usage: Usage
    ) -> tuple[cases.Ctx | None, dict[str, Any]]:
        if match == "all":
            raise cases.OptionError("match=all is answered by /v1/resolve; call a case per publication")
        info = self.data.build()
        resolved = cases.resolve(self.data, raw, match, usage)
        candidates = resolved.pop("candidates")
        if match == "strict":
            resolved["candidates"] = candidates
            return None, resolved
        pub = resolved["publication_number"]
        page = paging.read_token(page_token, pub) if page_token else paging.Page(paging.page_size(size), 0)
        return cases.Ctx(self.data, usage, info, case, pub, page), resolved

    def answer(
        self,
        case: str,
        raw: str,
        match: str = "latest",
        page_token: str | None = None,
        page_size: int | None = None,
        **options: Any,
    ) -> dict[str, Any]:
        usage = Usage()
        ctx, resolved = self._context(case, raw, match, page_token, page_size, usage)
        if ctx is None:  # match=strict: candidates only
            return self._envelope(raw, resolved, None, {"google"}, [], usage)
        data = CASES[case](ctx, **options)
        return self._envelope(raw, resolved, data, ctx.sources, ctx.warnings, usage, ctx.build_id)

    def xml(self, raw: str, match: str = "latest") -> tuple[str, dict[str, Any]]:
        usage = Usage()
        ctx, resolved = self._context("xml", raw, match, None, None, usage)
        if ctx is None:
            raise cases.OptionError("match=strict returns candidates only; use /v1/resolve")
        body = xmlgen.xml(ctx)
        return body, self._envelope(raw, resolved, None, ctx.sources, ctx.warnings, usage, ctx.build_id)

    def resolve(self, raw: str, match: str = "latest") -> dict[str, Any]:
        usage = Usage()
        resolved = cases.resolve(self.data, raw, match, usage)
        if resolved["match"] == "exact":  # number with kind code: check it exists (case endpoints do this in round 1)
            info = self.data.build()
            ctx = cases.Ctx(self.data, usage, info, "resolve", resolved["publication_number"], paging.Page(1, 0))
            cases._meta(ctx, "publication_number")
        candidates = resolved.pop("candidates")
        if match in ("all", "strict"):
            resolved["candidates"] = candidates
        return self._envelope(raw, resolved, None, {"google"}, [], usage)

    def meta(self) -> dict[str, Any]:
        info = self.data.build()
        all_sources = {"google", "uspto_peds", "uspto_assignment", "office_actions", "examiner_citations"}
        if info.switches.get("openalex"):
            all_sources.add("openalex")
        return {
            "build_id": info.build_id,
            "status": info.status,
            "static_dataset": info.static_dataset,
            "as_of": as_of(info, all_sources),
            "switches": info.switches,
            "vector_index_coverage": info.vector_index_coverage,
            "attribution": attribution(all_sources),
        }

    def _envelope(
        self,
        raw: str,
        resolved: dict[str, Any],
        data: dict[str, Any] | None,
        sources: set[str],
        warnings: list[str],
        usage: Usage,
        build_id: str | None = None,
    ) -> dict[str, Any]:
        info = self.data.build()
        return {
            "input": raw,
            "resolved": resolved,
            "data": data,
            "as_of": as_of(info, sources),
            "build_id": build_id or info.build_id,
            "warnings": warnings,
            "attribution": attribution(sources),
            "usage": usage.to_dict(),
        }
