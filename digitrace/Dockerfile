# digitrace – backend-neutral observability control plane (tracing helpers + status API)
# Build from repo root: docker compose build digitrace (context: .)
# See digitrace/ARCHITECTURE.md and root SECURITY.md. Bind to 127.0.0.1 in production via compose.

FROM python:3.12-alpine@sha256:c5ba3deef00c7758561a0f03c26f44f10589263d40e732b8748e0d1f38f6dd89

RUN apk add --no-cache curl ca-certificates

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    UV_NO_CACHE=1 \
    LANG=C.UTF-8

RUN pip install --upgrade pip && pip install uv

COPY digibase/pyproject.toml digibase/README.md ./digibase/
COPY digibase/src ./digibase/src
RUN uv pip install --system -e "./digibase"

COPY digitrace/pyproject.toml digitrace/ARCHITECTURE.md ./digitrace/
COPY digitrace/src ./digitrace/src
WORKDIR /app/digitrace
RUN uv pip install --system -e ".[tracing]"

EXPOSE 8003
CMD ["uvicorn", "digitrace.server:app", "--host", "0.0.0.0", "--port", "8003"]
