# digikey – JWT + API key control plane. Build from repo root.
FROM python:3.12-alpine@sha256:c5ba3deef00c7758561a0f03c26f44f10589263d40e732b8748e0d1f38f6dd89

RUN apk add --no-cache curl ca-certificates

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    UV_NO_CACHE=1 \
    LANG=C.UTF-8

RUN pip install --upgrade pip && pip install uv

COPY digibase/pyproject.toml digibase/README.md ./digibase/
COPY digibase/src ./digibase/src
RUN uv pip install --system -e "./digibase"

COPY digikey/pyproject.toml digikey/README.md ./digikey/
COPY digikey/src ./digikey/src
WORKDIR /app/digikey
RUN uv pip install --system -e "."

EXPOSE 8005
CMD ["uvicorn", "digikey.server:app", "--host", "0.0.0.0", "--port", "8005"]
