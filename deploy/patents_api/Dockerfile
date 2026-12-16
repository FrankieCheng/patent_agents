# Patents API (REST + MCP) for Cloud Run. Build context = repo root (see cloudbuild.yaml).
# Base pinned by digest (python:3.12-slim as pulled by Cloud Build on 21 Nov 2026).
FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY deploy/patents_api/requirements.txt /app/requirements.txt
RUN pip install --require-hashes --no-deps -r /app/requirements.txt

# Only the service code (src is a namespace package: no __init__.py needed).
COPY src/patents_api/ /app/src/patents_api/

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
USER 10001

# Cloud Run sets PORT (8080). One JSON log line per tool call goes to stdout -> Cloud Logging.
CMD ["sh", "-c", "exec uvicorn src.patents_api.main:create_app --factory --host 0.0.0.0 --port ${PORT:-8080} --no-access-log"]
