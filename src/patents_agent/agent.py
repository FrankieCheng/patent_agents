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

"""The console agent: one ADK LlmAgent on Gemini (Vertex AI) with the patents MCP tools over streamable HTTP."""

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from src.patents_agent import limits, settings
from src.patents_agent.readable import add_readable_sizes

settings.configure_vertex()  # before any google.adk import

from google.adk.agents import LlmAgent  # noqa: E402
from google.adk.agents.run_config import RunConfig  # noqa: E402
from google.adk.runners import InMemoryRunner  # noqa: E402
from google.adk.tools.mcp_tool import McpToolset, StreamableHTTPConnectionParams  # noqa: E402
from google.genai import types  # noqa: E402

INSTRUCTION = (Path(__file__).parent / "instruction.md").read_text()
APP_NAME = "patent_agents_console"


SKIP_CACHE_STATE = "skip_cache"  # session state key set by the caller (demo page toggle), never by the model


def tool_headers(ctx: Any, token: Callable[[], str]) -> dict[str, str]:
    """Headers for each MCP request: the identity token, plus X-Skip-Cache: 1 when the question's session asks for a
    first-time (uncached) BigQuery run."""
    headers = {"Authorization": f"Bearer {token()}"}
    if ctx is not None and ctx.state.get(SKIP_CACHE_STATE):
        headers["X-Skip-Cache"] = "1"
    return headers


def build_toolset(url: str, token: Callable[[], str]) -> McpToolset:
    """MCP tools of the private service; headers are added per request (header_provider)."""
    return McpToolset(
        connection_params=StreamableHTTPConnectionParams(url=f"{url}/mcp", timeout=30),
        header_provider=lambda ctx: tool_headers(ctx, token),
    )


def build_agent(model: str, toolset: McpToolset, public: bool = False) -> LlmAgent:
    """public=True (demo page): tool-argument caps and an output-token cap per model call (limits.py)."""
    return LlmAgent(
        name="patents_agent",
        model=model,
        instruction=INSTRUCTION,
        tools=[toolset],
        before_tool_callback=limits.cap_tool_args if public else None,
        after_tool_callback=add_readable_sizes,  # ready-written sizes: no byte arithmetic by the model
        # LOW thinking: the first run spent 57% of output tokens on thinking for a tool-routing job (22 Nov review).
        generate_content_config=types.GenerateContentConfig(
            temperature=0,
            thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
            max_output_tokens=limits.MAX_OUTPUT_TOKENS if public else None,
        ),
    )


MAX_LLM_CALLS = 6  # per question; stops a runaway tool loop (public page guard)


async def ask(
    runner: InMemoryRunner,
    text: str,
    user_id: str = "console",
    max_llm_calls: int = MAX_LLM_CALLS,
    skip_cache: bool = False,
) -> tuple[list[Any], float]:
    """Run one prompt in a fresh session; returns every ADK event and the elapsed ms. skip_cache=True makes every
    BigQuery lookup of this question skip the 24 h result cache (header set from session state, not by the model)."""
    session = await runner.session_service.create_session(
        app_name=runner.app_name, user_id=user_id, state={SKIP_CACHE_STATE: skip_cache}
    )
    message = types.Content(role="user", parts=[types.Part(text=text)])
    started = time.perf_counter()
    config = RunConfig(max_llm_calls=max_llm_calls)
    try:
        events = [
            ev
            async for ev in runner.run_async(
                user_id=user_id, session_id=session.id, new_message=message, run_config=config
            )
        ]
    finally:  # one session per question: drop it so tool results do not pile up in memory (track 3 audit)
        await runner.session_service.delete_session(app_name=runner.app_name, user_id=user_id, session_id=session.id)
    return events, (time.perf_counter() - started) * 1000


def make_runner(
    model: str, url: str, token: Callable[[], str], public: bool = False
) -> tuple[InMemoryRunner, McpToolset]:
    toolset = build_toolset(url, token)
    return InMemoryRunner(agent=build_agent(model, toolset, public), app_name=APP_NAME), toolset
