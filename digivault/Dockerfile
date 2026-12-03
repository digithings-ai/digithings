# digivault – Obsidian-style markdown vault management for the Digi ecosystem
# Build from repo root: docker compose build digivault (context: .)
# See digivault/ARCHITECTURE.md. HTTP API + MCP tooling for digigraph.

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
RUN uv pip install --system --no-build -e "./digibase"

COPY digikey/pyproject.toml digikey/README.md ./digikey/
COPY digikey/src ./digikey/src
RUN uv pip install --system --no-build -e "./digikey"

COPY digivault/pyproject.toml digivault/ARCHITECTURE.md ./digivault/
COPY digivault/src ./digivault/src
WORKDIR /app/digivault
RUN uv pip install --system --no-build -e ".[service,supabase]"

WORKDIR /app
EXPOSE 8004
CMD ["uvicorn", "digivault.server:app", "--host", "0.0.0.0", "--port", "8004"]
