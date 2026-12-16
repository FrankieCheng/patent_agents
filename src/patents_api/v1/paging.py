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

"""Page tokens (api_design.md section 5): signed (HMAC-SHA256), carry the build id, the list name and the offset.

A token works while its build exists, so a switch to a new build does not break paging. The key comes from
DP_PAGE_TOKEN_KEY (set from Secret Manager in Cloud Run); without it a random per-process key is used, so tokens
only work on the instance that issued them (fine for local runs, not for production).
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
from dataclasses import dataclass

DEFAULT_SIZE = 50
MAX_SIZE = 200
_KEY = (os.environ.get("DP_PAGE_TOKEN_KEY") or secrets.token_hex(32)).encode()


class BadToken(ValueError):
    """The page token is not valid (tampered, wrong list or wrong patent)."""


@dataclass(frozen=True)
class Page:
    size: int
    offset: int
    list_name: str | None = None  # set when a token asks for the next page of one list
    build_id: str | None = None


def page_size(value: int | None, default: int = DEFAULT_SIZE) -> int:
    if value is None:
        return default
    if not 1 <= value <= MAX_SIZE:
        raise BadToken(f"page_size must be 1-{MAX_SIZE}")
    return value


def make_token(build_id: str, publication: str, list_name: str, offset: int, size: int) -> str:
    body = json.dumps({"b": build_id, "p": publication, "l": list_name, "o": offset, "s": size}, separators=(",", ":"))
    raw = base64.urlsafe_b64encode(body.encode()).decode().rstrip("=")
    sig = hmac.new(_KEY, raw.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{raw}.{sig}"


def read_token(token: str, publication: str) -> Page:
    try:
        raw, sig = token.split(".", 1)
    except ValueError as exc:
        raise BadToken("malformed page_token") from exc
    good = hmac.new(_KEY, raw.encode(), hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(sig, good):
        raise BadToken("page_token signature does not match")
    body = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
    if body["p"] != publication:
        raise BadToken("page_token belongs to another patent")
    return Page(size=int(body["s"]), offset=int(body["o"]), list_name=body["l"], build_id=body["b"])


def list_block(
    items: list, total: int, offset: int, size: int, build_id: str, publication: str, list_name: str
) -> dict:
    """One paged list as returned: items, total and the token for the next page (None at the end)."""
    nxt = offset + len(items)
    token = make_token(build_id, publication, list_name, nxt, size) if nxt < total and items else None
    return {"items": items, "total": total, "offset": offset, "next_page_token": token}
