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

"""Limits for the PUBLIC page's agent (track 3 audit, 22 Nov): cap what one question can make the tools return, so a
visitor cannot make one question expensive. The console agent (track 2) does not use these.

Worst case per question with these caps (6 model calls, full text <= 4 sections x 5,000 chars, <= 2,048 output
tokens per call): roughly 150k input + 12k output tokens ~= $0.30 at gemini-4-hydrogen list price (estimate, not
measured)."""

from typing import Any

FULLTEXT_MAX_CHARS = 5_000  # per section (the service default is 20,000; its hard limit 200,000)
BATCH_MAX = 20  # patents per lookup_patents call (the service allows 100)
MAX_OUTPUT_TOKENS = 2_048  # per model call


def cap_tool_args(tool: Any, args: dict[str, Any], tool_context: Any) -> dict[str, Any] | None:
    """ADK before_tool_callback. Lowers max_chars in place; refuses oversized batches (the returned dict becomes the
    tool's answer, so the agent can explain it). None = run the tool."""
    name = getattr(tool, "name", "")
    if name == "get_full_text":
        asked = args.get("max_chars")
        args["max_chars"] = (
            min(int(asked), FULLTEXT_MAX_CHARS) if isinstance(asked, int | float) and asked > 0 else FULLTEXT_MAX_CHARS
        )
    if name == "lookup_patents" and len(args.get("publication_numbers") or []) > BATCH_MAX:
        return {"error": f"This demo page looks up at most {BATCH_MAX} patents per question."}
    return None
