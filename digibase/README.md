# digibase

Shared **digithings** building blocks for HTTP services:

- **HTTP** — outbound `X-Request-ID` header helper for service-to-service calls.
- **Errors** — consistent JSON error envelope for FastAPI (`code`, `message`, `request_id`).
- **Service auth** — exchange a service API key for a cached digikey JWT
  (`digibase.service_auth.get_service_jwt`), for headless service-to-service calls.
- **Audit** — shared redaction keys for audit payloads.
- **OpenTelemetry** (optional extra `digibase[otel]`) — wire FastAPI + httpx when
  `DIGI_OTEL_ENDPOINT` or `OTEL_EXPORTER_OTLP_ENDPOINT` is set. No-op otherwise.
  OTLP auth headers via `DIGI_OTEL_HEADERS` or `OTEL_EXPORTER_OTLP_HEADERS`
  (comma-separated `key=value`, see `resolve_otel_headers`).

Install (from this repository):

```bash
pip install -e "./digibase"
pip install -e "./digibase[otel]"   # tracing
```

See [ARCHITECTURE.md § Cross-Reference](../ARCHITECTURE.md#cross-reference-per-component-architecture-docs)
for the shared error envelope every service depends on and the cross-service
compatibility rule (prefer the same git SHA across all services in production).
There is no separate API-compatibility/versioning section: digibase is pre-1.0
(`0.1.0`) and its `ApiErrorEnvelope` shape is the stable fleet-wide contract.

### digibase data plane (roadmap)

The **`digibase` package** stays a small **library**. A future **digibase HTTP service** would centralize managed **Postgres**, **cache (Redis)**, and optional **object/vector connection policy** for digichat, digigraph checkpoints, digikey, and other services — with digikey-scoped credentials instead of duplicating secrets in every container. **Today** each service uses direct URLs (`DIGICHAT_DATABASE_URL`, etc.); migration would be phased and optional.

**Full vision, scope, and phasing:** [ARCHITECTURE.md](ARCHITECTURE.md).
