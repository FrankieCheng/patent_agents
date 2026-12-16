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

"""Public demo web app: one page + `POST /api/ask`. The track 2 agent answers; each answer comes back with a cost and
size card built from its run record. No login - spend is bounded by the guards (guards.py) and max instances.

Run locally:  .venv/bin/python -m uvicorn src.patents_ui.app:create_app --factory --port 18000
"""

import contextlib
import datetime as dt
import json
import logging
import os
import re
import sys
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from src.patents_agent import checks
from src.patents_agent.records import build_record
from src.patents_ui.card import build_card
from src.patents_ui.guards import Guards, question_error

STATIC = Path(__file__).parent / "static"
log = logging.getLogger("patents_ui")
Asker = Callable[[str, bool], Awaitable[tuple[list[Any], float]]]  # (question, skip_cache) -> (events, ms)
FactsFetcher = Callable[[], Awaitable[dict[str, Any]]]
# (path under /v1, query params) -> (HTTP status, body bytes, content type, passed-on headers) from the private API
DataFetcher = Callable[[str, dict[str, str]], Awaitable[tuple[int, bytes, str, dict[str, str]]]]
PASS_HEADERS = (
    "x-build-id",
    "x-data-as-of",
    "x-attribution",
    "x-bigquery-queries",
    "x-bigquery-bytes-processed",
    "x-bigquery-bytes-billed-estimate",
    "x-cost-usd-estimate",
    "x-text-files-read",
    "x-timing-ms",
)
# Data API explorer page: which API paths and options the public page may pass through (nothing else is forwarded)
DATA_PATH = re.compile(
    r"^(meta|resolve/[^?#]{1,64}|patents/[^?#]{1,64}/"
    r"(timeline|holder|family|citations|cited-by|similar|text|xml|examination))$"
)
DATA_PARAMS = {"match", "page_token", "page_size", "include_bookkeeping", "context", "type", "group", "method",
               "exclude_family", "top_k", "part", "include_text"}  # fmt: skip
DATA_DAILY_CAP = int(os.environ.get("UI_DATA_DAILY_CAP", "2000"))  # explorer calls per running instance per UTC day
VECTOR_DAILY_CAP = int(os.environ.get("UI_VECTOR_DAILY_CAP", "200"))  # vector searches (~$0.06 each) per day
FACTS_TTL_S = 3600  # sizes change only when the data is rebuilt
FACTS_RETRY_S = 60  # after a failed refresh, wait this long before calling the API again
MAX_BODY_BYTES = 4_096  # a 500-character question in JSON fits easily
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}

MESSAGES = {  # plain refusals; the page shows them in the chosen language when it knows the code
    "empty": "Please type a question.",
    "too_long": "The question is too long (500 characters at most).",
    "rate": "Too many questions from you in a short time. Please wait a few minutes.",
    "cap": "The demo has reached today's question limit. Please try again tomorrow.",
    "failed": "The agent could not answer this question. Please try again.",
}


class AskBody(BaseModel):
    question: str
    use_cache: bool = True  # False: BigQuery skips its 24 h result cache (first-time cost and speed)


def client_ip(request: Request) -> str:
    """Visitor IP: the LAST address in X-Forwarded-For. Cloud Run's front end appends the address it really sees;
    anything before it was sent by the visitor and can be forged (validation v3). Else the socket peer."""
    forwarded = [a.strip() for a in request.headers.get("x-forwarded-for", "").split(",") if a.strip()]
    return forwarded[-1] if forwarded else (request.client.host if request.client else "unknown")


def build_app(
    asker: Asker,
    *,
    model: str,
    run_info: dict[str, Any],
    guards: Guards | None = None,
    lifespan: Any = None,
    facts: FactsFetcher | None = None,
    clock: Callable[[], float] = time.monotonic,
    data_api: DataFetcher | None = None,
    wall_clock: Callable[[], float] = time.time,
) -> FastAPI:
    guards = guards or Guards()
    facts_cache: dict[str, Any] = {}
    data_count: dict[str, Any] = {"day": "", "calls": 0, "vector": 0}
    app = FastAPI(
        title="Patent Data Explorer Demo",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.get("/healthz")
    def healthz() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/api/config")
    def api_config() -> dict[str, Any]:
        return {"limits": guards.limits()}

    @app.get("/api/facts")
    async def api_facts() -> JSONResponse:
        """Data sizes + storage cost for the page panel, from the patents API (table metadata + one manifest read);
        cached 1 h. A failed refresh keeps serving the last good data; with none, 503. Failures are retried at most
        once a minute so a public page cannot hammer the API while it is down."""
        if facts is None:
            return JSONResponse({"error": "unavailable"}, status_code=503)
        now = clock()
        fresh = "data" in facts_cache and now - facts_cache["at"] <= FACTS_TTL_S
        retry_wait = "failed_at" in facts_cache and now - facts_cache["failed_at"] < FACTS_RETRY_S
        if not fresh and not retry_wait:
            try:
                facts_cache.update(data=await facts(), at=now)
                facts_cache.pop("failed_at", None)
            except Exception as exc:
                facts_cache["failed_at"] = now
                log.error(json.dumps({"severity": "ERROR", "message": "facts_failed", "error": type(exc).__name__,
                                      "detail": str(exc)[:300]}))  # fmt: skip
        if "data" not in facts_cache:
            return JSONResponse({"error": "unavailable"}, status_code=503)
        return JSONResponse(facts_cache["data"])

    @app.get("/api/v1/{path:path}")
    async def api_data(path: str, request: Request) -> Response:
        """Explorer page -> private patents API (allowed paths and options only), with daily call caps."""
        if data_api is None:
            return JSONResponse({"error": "unavailable"}, status_code=503)
        if not DATA_PATH.match(path):
            return JSONResponse({"error": "not_allowed"}, status_code=404)
        params = {k: v[:400] for k, v in request.query_params.items() if k in DATA_PARAMS}
        day = dt.datetime.fromtimestamp(wall_clock(), dt.UTC).date().isoformat()
        if day != data_count["day"]:
            data_count.update(day=day, calls=0, vector=0)
        vector = path.endswith("/similar") and params.get("method") == "vector"
        if data_count["calls"] >= DATA_DAILY_CAP or (vector and data_count["vector"] >= VECTOR_DAILY_CAP):
            return JSONResponse({"error": "cap", "message": MESSAGES["cap"]}, status_code=503)
        data_count["calls"] += 1
        data_count["vector"] += int(vector)
        try:
            status, body, ctype, headers = await data_api(path, params)
        except Exception as exc:
            log.error(json.dumps({"severity": "ERROR", "message": "data_api_failed", "error": type(exc).__name__}))
            return JSONResponse({"error": "failed"}, status_code=502)
        log.info(json.dumps({"severity": "INFO", "message": "data_api", "path": path, "status": status}))
        return Response(content=body, status_code=status, media_type=ctype, headers=headers)

    @app.post("/api/ask")
    async def api_ask(body: AskBody, request: Request) -> JSONResponse:
        received = time.perf_counter()
        error = question_error(body.question)
        if int(request.headers.get("content-length") or 0) > MAX_BODY_BYTES:
            error = "too_long"
        if error:
            return _refuse(400, error)
        refusal = guards.admit(client_ip(request))
        if refusal:
            status = 429 if refusal.kind == "rate" else 503
            return _refuse(status, refusal.kind, {"Retry-After": str(refusal.retry_after_s)})
        question = body.question.strip()
        started_at = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
        try:
            events, ms = await asker(question, not body.use_cache)
            run = {**run_info, "started_at": started_at, "use_cache": body.use_cache}
            record = build_record({"id": "ui", "text": question}, events, model=model, run=run, total_ms=ms)
            # Any question may hit a tool error (e.g. a malformed number) that the agent then explains; the check
            # here is about the numbers, so tool errors are allowed and stay visible in the record's tool_calls.
            record["checks"] = checks.check({"expect": {"tool_error": "allowed"}}, record)
            card = build_card(record)
        except Exception as exc:  # the visitor gets a plain message; the details go to the log
            log.error(json.dumps({"severity": "ERROR", "message": "ask_failed", "error": type(exc).__name__,
                                  "detail": str(exc)[:300], "started_at": started_at, **run_info}))  # fmt: skip
            return _refuse(500, "failed")
        guards.add_spend(card["data_usd"] + card["gemini_usd"])
        log.info(json.dumps({"severity": "INFO", "message": "ask", **record}, ensure_ascii=False, default=str))
        return JSONResponse(
            {
                "answer": record["answer"],
                "card": card,
                "tool_calls": [
                    {"name": c["name"], "args": c["args"], "error": c.get("error")} for c in record["tool_calls"]
                ],
                "checks": {
                    "pass": record["checks"]["pass"],
                    "unmatched_numbers": record["checks"]["unmatched_numbers"],
                },
                "error_code": record.get("error_code"),
                "total_ms": record["total_ms"],
                # whole server handling time; the page subtracts it from its round trip to show network time
                "server_ms": round((time.perf_counter() - received) * 1000),
            }
        )

    @app.middleware("http")
    async def headers(request: Request, call_next: Callable[[Request], Awaitable[Any]]) -> Any:
        length = int(request.headers.get("content-length") or 0)
        if length > MAX_BODY_BYTES:  # refuse big bodies before they are read
            return _refuse(413, "too_long")
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        if request.method == "GET" and not request.url.path.startswith("/api/") and request.url.path != "/healthz":
            response.headers.setdefault("Cache-Control", "public, max-age=300")
        return response

    app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
    return app


def _refuse(status: int, code: str, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse({"error": code, "message": MESSAGES[code]}, status_code=status, headers=headers)


def create_app() -> FastAPI:  # pragma: no cover - real agent, Vertex AI and the deployed patents API
    """Production entry point: the track 2 agent with the service account's (or local gcloud) identity."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    for name in ("patents_ui",):
        lg = logging.getLogger(name)
        lg.addHandler(handler)
        lg.setLevel(logging.INFO)
        lg.propagate = False

    from src.patents_agent import settings
    from src.patents_agent.agent import ask, make_runner

    model = settings.MODEL
    runner, toolset = make_runner(model, settings.SERVICE_URL, settings.identity_token_provider(), public=True)
    run_info = {
        "service_url": settings.SERVICE_URL,
        "ui_revision": os.environ.get("K_REVISION", "local"),
        "service_revision": os.environ.get("PATENTS_API_REVISION", "unknown"),  # set at deploy (runbook)
        "commit": os.environ.get("GIT_COMMIT", "local"),  # baked into the image by Cloud Build
        "project": settings.PROJECT,
        "location": os.environ.get("GOOGLE_CLOUD_LOCATION", settings.LOCATION),
    }

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await toolset.close()

    async def asker(question: str, skip_cache: bool) -> tuple[list[Any], float]:
        return await ask(runner, question, user_id="web", skip_cache=skip_cache)

    token = settings.identity_token_provider()

    async def fetch_facts() -> dict[str, Any]:
        import httpx

        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.get(
                f"{settings.SERVICE_URL}/v1/data-facts", headers={"Authorization": f"Bearer {token()}"}
            )
            r.raise_for_status()
            data: dict[str, Any] = r.json()
            return data

    async def fetch_data(path: str, params: dict[str, str]) -> tuple[int, bytes, str, dict[str, str]]:
        import httpx

        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.get(
                f"{settings.SERVICE_URL}/v1/{path}", params=params, headers={"Authorization": f"Bearer {token()}"}
            )
            passed = {k: r.headers[k] for k in PASS_HEADERS if k in r.headers}
            return r.status_code, r.content, r.headers.get("content-type", "application/json"), passed

    return build_app(asker, model=model, run_info=run_info, lifespan=lifespan, facts=fetch_facts, data_api=fetch_data)
