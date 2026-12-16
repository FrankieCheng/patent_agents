# Patents demo UI (public page + agent) for Cloud Run. Build context = repo root (see cloudbuild.yaml).
FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b

ARG GIT_COMMIT=unknown
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    GIT_COMMIT=${GIT_COMMIT}

WORKDIR /app
COPY deploy/patents_ui/requirements.txt /app/requirements.txt
RUN pip install --require-hashes --no-deps -r /app/requirements.txt

# The UI, the agent it runs, and the price table the agent's cost uses (src is a namespace package).
COPY src/patents_ui/ /app/src/patents_ui/
COPY src/patents_agent/ /app/src/patents_agent/
COPY src/patents_api/pricing.py /app/src/patents_api/pricing.py

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
USER 10001

CMD ["sh", "-c", "exec uvicorn src.patents_ui.app:create_app --factory --host 0.0.0.0 --port ${PORT:-8080} --no-access-log"]
