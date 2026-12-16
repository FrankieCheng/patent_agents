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

"""Agent settings. Vertex AI environment variables must be set BEFORE google.adk is imported, so
agent.py calls configure_vertex() at import time, before its ADK imports."""

import os
import shutil
import subprocess  # noqa: S404 - runs gcloud for an identity token
import time
from collections.abc import Callable

PROJECT = os.environ.get("PATENTS_PROJECT", "your-gcp-project")
LOCATION = os.environ.get("AGENT_LOCATION", "global")
# Gemini Flash-class model; answered on `global` in your-gcp-project on 22 Nov 2026 (gemini-4-flash: 404). Override
# with AGENT_MODEL (its price must be in pricing.GEMINI_PRICES_PER_M).
MODEL = os.environ.get("AGENT_MODEL", "gemini-4-hydrogen")
SERVICE_URL = os.environ.get("PATENTS_API_URL", "https://patents-api-000000000000.us-central1.run.app").rstrip("/")
TOKEN_MAX_AGE_S = 45 * 60  # identity tokens live 1 h; refresh well before


def configure_vertex() -> None:
    os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "true")
    os.environ.setdefault("GOOGLE_CLOUD_PROJECT", PROJECT)
    os.environ.setdefault("GOOGLE_CLOUD_LOCATION", LOCATION)


def identity_token_provider() -> Callable[[], str]:
    """Returns a function giving a current identity token for the private service: PATENTS_API_TOKEN, else the
    metadata server on Cloud Run, else gcloud.
    The token is kept in memory only - never written to records or logs."""
    cache: dict[str, float | str] = {}

    def get() -> str:
        if os.environ.get("PATENTS_API_TOKEN"):
            return os.environ["PATENTS_API_TOKEN"]
        if cache and time.monotonic() - float(cache["at"]) <= TOKEN_MAX_AGE_S:
            return str(cache["token"])
        if os.environ.get("K_SERVICE"):  # on Cloud Run: the service account's token from the metadata server
            cache.update(token=_metadata_token(SERVICE_URL), at=time.monotonic())
            return str(cache["token"])
        gcloud = shutil.which("gcloud")
        if not gcloud:
            raise RuntimeError("gcloud not found and PATENTS_API_TOKEN not set")
        out = subprocess.run([gcloud, "auth", "print-identity-token"], capture_output=True, text=True, check=True)  # noqa: S603
        cache.update(token=out.stdout.strip(), at=time.monotonic())
        return str(cache["token"])

    return get


def _metadata_token(audience: str) -> str:  # pragma: no cover - needs the Cloud Run metadata server
    import google.auth.transport.requests
    import google.oauth2.id_token

    return str(google.oauth2.id_token.fetch_id_token(google.auth.transport.requests.Request(), audience))
