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

import asyncio
from types import SimpleNamespace as NS

import pytest

from src.patents_agent import limits


@pytest.mark.parametrize(
    ("asked", "capped"), [(None, 5_000), (200_000, 5_000), (1_000, 1_000), (0, 5_000), ("x", 5_000)]
)
def test_full_text_max_chars_is_capped_in_place(asked, capped):
    args = {"publication_number": "US-1-B2"} | ({} if asked is None else {"max_chars": asked})
    assert limits.cap_tool_args(NS(name="get_full_text"), args, None) is None
    assert args["max_chars"] == capped


def test_oversized_batch_is_refused_with_a_reason_and_normal_calls_pass():
    big = {"publication_numbers": [f"US-{i}-B2" for i in range(21)]}
    assert "at most 20" in limits.cap_tool_args(NS(name="lookup_patents"), big, None)["error"]
    ok = {"publication_numbers": [f"US-{i}-B2" for i in range(20)]}
    assert limits.cap_tool_args(NS(name="lookup_patents"), ok, None) is None
    assert limits.cap_tool_args(NS(name="lookup_patent"), {"publication_number": "US-1-B2"}, None) is None


def test_public_agent_has_the_caps_and_the_console_agent_does_not(monkeypatch):
    from src.patents_agent import agent

    toolset = agent.build_toolset("https://example.invalid", lambda: "t")
    public = agent.build_agent("m", toolset, public=True)
    console = agent.build_agent("m", toolset)
    assert public.before_tool_callback is limits.cap_tool_args and console.before_tool_callback is None
    assert public.generate_content_config.max_output_tokens == 2_048
    assert console.generate_content_config.max_output_tokens is None


def test_ask_deletes_the_session_even_when_the_run_fails():
    from src.patents_agent import agent

    deleted = []

    class Sessions:
        async def create_session(self, app_name, user_id, state=None):
            return NS(id="s1")

        async def delete_session(self, app_name, user_id, session_id):
            deleted.append(session_id)

    class Runner:
        app_name, session_service = "app", Sessions()

        def run_async(self, **kw):
            async def gen():
                yield NS(kind="event")
                raise RuntimeError("model down")

            return gen()

    with pytest.raises(RuntimeError, match="model down"):
        asyncio.run(agent.ask(Runner(), "q"))
    assert deleted == ["s1"]


def test_tool_headers_add_skip_cache_only_when_the_session_asks():
    from src.patents_agent.agent import tool_headers

    token = lambda: "tok"  # noqa: E731
    assert tool_headers(NS(state={"skip_cache": True}), token) == {"Authorization": "Bearer tok", "X-Skip-Cache": "1"}
    for state in ({"skip_cache": False}, {}):
        assert tool_headers(NS(state=state), token) == {"Authorization": "Bearer tok"}
    assert tool_headers(None, token) == {"Authorization": "Bearer tok"}


@pytest.mark.parametrize("skip", [True, False])
def test_ask_puts_the_cache_choice_in_the_session_state(skip):
    from src.patents_agent import agent

    created = []

    class Sessions:
        async def create_session(self, app_name, user_id, state=None):
            created.append(state)
            return NS(id="s1")

        async def delete_session(self, app_name, user_id, session_id):
            pass

    class Runner:
        app_name, session_service = "app", Sessions()

        def run_async(self, **kw):
            async def gen():
                yield NS(kind="event")

            return gen()

    asyncio.run(agent.ask(Runner(), "q", skip_cache=skip))
    assert created == [{"skip_cache": skip}]
