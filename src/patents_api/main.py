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

"""HTTP app: REST routes and an MCP endpoint over the same PatentService.

Cloud Run (IAM) handles who may call; this app has no auth of its own.
"""

import contextlib
import os
from collections.abc import AsyncIterator, Callable
from typing import Annotated, Any

import anyio
from fastapi import Body, FastAPI, Query
from fastapi.responses import JSONResponse
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings

from src.patents_api.service import PatentService
from src.patents_api.v1 import routes as v1_routes
from src.patents_api.v1.service import V1Service
from src.patents_api.validate import InvalidInput

MCP_INSTRUCTIONS = (
    "Google's public patent data (173.5M patents) served at low, known cost. Every result has a `metrics` block: "
    "bytes BigQuery billed and its cost, what the same request would bill on Google's raw public table (free dry "
    "run), Cloud Storage reads, answer size and its cost if sent to China, and timing. Report these numbers when "
    "asked about cost. Full text (claims, description) exists for US patents only."
)


SKIP_CACHE_HEADER = "x-skip-cache"  # "1": BigQuery runs without its 24 h result cache (demo page toggle)


def use_cache(ctx: Context | None) -> bool:
    """False when the MCP request carries X-Skip-Cache: 1. Set by the caller (the demo page), never by the model."""
    try:
        headers = ctx.headers if ctx is not None else None
    except ValueError:  # no request (e.g. a direct call in tests): normal cached run
        headers = None
    return not (headers is not None and headers.get(SKIP_CACHE_HEADER, "") == "1")


def build_mcp(service: PatentService, v1: V1Service | None = None) -> MCPServer:
    mcp = MCPServer("patent-agents", instructions=MCP_INSTRUCTIONS)
    if v1 is not None:
        v1_routes.add_tools(mcp, v1)

    async def _call(fn: Callable[..., dict], *args: Any) -> dict:
        # Service calls block on BigQuery / Cloud Storage, so they run in a worker thread. Bad input becomes a
        # ToolError so the caller sees the reason (other exceptions are hidden by the MCP server).
        try:
            return await anyio.to_thread.run_sync(fn, *args)
        except InvalidInput as exc:
            raise ToolError(str(exc)) from exc

    @mcp.tool(structured_output=True)
    async def lookup_patent(
        publication_number: str, include_abstract: bool = False, compare_raw: bool = True, ctx: Context | None = None
    ) -> dict[str, Any]:
        """Details of one patent (number, family, country, kind, date, English + Chinese title, CPC codes, owners)
        from the lightweight BigQuery table. include_abstract adds English + Chinese abstracts (bills more).
        compare_raw adds a free dry run showing what the raw public table would bill. Example number:
        US-10519146-B2."""
        return await _call(service.lookup_patent, publication_number, include_abstract, compare_raw, use_cache(ctx))

    @mcp.tool(structured_output=True)
    async def lookup_patents(
        publication_numbers: list[str],
        include_abstract: bool = False,
        compare_raw: bool = True,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        """Details of up to 100 patents in one BigQuery query; reports found and missing numbers."""
        return await _call(service.lookup_patents, publication_numbers, include_abstract, compare_raw, use_cache(ctx))

    @mcp.tool(structured_output=True)
    async def get_full_text(
        publication_number: str,
        sections: list[str] | None = None,
        max_chars: int | None = None,
        compare_raw: bool = True,
    ) -> dict[str, Any]:
        """One US patent's text (sections: title, abstract, claims, description) read from its compressed file in
        Cloud Storage - no BigQuery cost. Text is cut to max_chars per section (default 20,000); full lengths are
        always reported. Non-US patents have no claims / description in the source data."""
        return await _call(service.get_full_text, publication_number, sections, max_chars, compare_raw)

    @mcp.tool(structured_output=True)
    async def bulk_package_info(scope: str = "both") -> dict[str, Any]:
        """Size of a bulk copy (scope: lightweight_table, full_text or both) and the cost and time to transfer one
        copy from Google Cloud US to China. Sizes are real; nothing is exported."""
        return await _call(service.bulk_package_info, scope)

    return mcp


def build_app(service: PatentService, v1: V1Service | None = None) -> FastAPI:
    mcp = build_mcp(service, v1)
    mcp_app = mcp.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        # Host checks are for local servers; on Cloud Run, IAM decides who reaches the service.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async with mcp.session_manager.run():
            yield

    app = FastAPI(title="Patent Data API", version="0.1.0", lifespan=lifespan)

    @app.exception_handler(InvalidInput)
    async def invalid_input(_: Any, exc: InvalidInput) -> JSONResponse:
        return JSONResponse(status_code=400, content={"error": str(exc)})

    @app.get("/healthz")
    def healthz() -> dict:
        return {"ok": True}

    @app.get("/v1/patents/{publication_number}")
    def get_patent(
        publication_number: str, include_abstract: bool = False, compare_raw: bool = True, use_cache: bool = True
    ) -> dict[str, Any]:
        return service.lookup_patent(publication_number, include_abstract, compare_raw, use_cache)

    @app.get("/v1/patents/{publication_number}/fulltext")
    def get_fulltext(
        publication_number: str,
        sections: Annotated[list[str] | None, Query()] = None,
        max_chars: int | None = None,
        compare_raw: bool = True,
    ) -> dict[str, Any]:
        return service.get_full_text(publication_number, sections, max_chars, compare_raw)

    @app.post("/v1/patents:batchGet")
    def batch_get(
        publication_numbers: Annotated[list[str], Body(embed=True)],
        include_abstract: Annotated[bool, Body(embed=True)] = False,
        compare_raw: Annotated[bool, Body(embed=True)] = True,
        use_cache: Annotated[bool, Body(embed=True)] = True,
    ) -> dict[str, Any]:
        return service.lookup_patents(publication_numbers, include_abstract, compare_raw, use_cache)

    @app.get("/v1/data-facts")
    def data_facts() -> dict:
        return service.data_facts()

    @app.get("/v1/bulk-package-info")
    def bulk(scope: str = "both") -> dict:
        return service.bulk_package_info(scope)

    if v1 is not None:
        v1_routes.add_routes(app, v1)
    app.mount("/", mcp_app)  # serves /mcp; mounted last so the REST routes above match first
    return app


def create_app() -> FastAPI:
    """Production entry point: real clients with the service account's credentials."""
    import logging
    import sys

    from google.cloud import bigquery, storage

    from src.patents_api.store import Config, PatentStore

    # One JSON line per tool call on stdout; Cloud Run sends it to Cloud Logging as a structured entry. Own handler so
    # library INFO logs (mcp, google, httpx) stay at the root default (WARNING) and do not mix with the JSON lines.
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    app_log = logging.getLogger("patents_api")
    app_log.addHandler(handler)
    app_log.setLevel(logging.INFO)
    app_log.propagate = False
    project = os.environ.get("PATENTS_PROJECT", "your-gcp-project")
    bucket = os.environ.get("PATENTS_FULLTEXT_BUCKET", f"{project}-fulltext")
    table = os.environ.get("PATENTS_META_TABLE", f"{project}.patents_data.publications_meta")
    from src.patents_api.v1.data import Data

    bq, gcs = bigquery.Client(project=project), storage.Client(project=project)
    store = PatentStore(bq, gcs, Config(project=project, table=table, bucket=bucket))
    return build_app(PatentService(store), V1Service(Data(bq, gcs, project=project, text_bucket=bucket)))
