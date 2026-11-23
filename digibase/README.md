# digibase

Shared **digithings** building blocks for HTTP services:

- **HTTP** — outbound `X-Request-ID` header helper for service-to-service calls.
- **Errors** — consistent JSON error envelope for FastAPI (`code`, `message`, `request_id`).
- **Service auth** — exchange a service API key for a cached digikey JWT
  (`digibase.service_auth.get_service_jwt`), for headless service-to-service calls.
- **Audit** — shared redaction keys for audit payloads.
- **Art. 9** — shared special-category registry, text/body screening, and the
  admission middleware that refuses unscreened ingestion routes
  (`digibase.art9`, `digibase.art9_middleware`).
- **Identity** — normalise verified Cloudflare Access claims into an
  `AccessIdentity` and resolve a caller's workspace binding on first sight
  (`digibase.identity`).
- **CORS** — shared allowlist installer for FastAPI services
  (`digibase.cors.install_cors`), reading `<SERVICE>_CORS_ORIGINS` then
  `DIGI_CORS_ORIGINS`.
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
There is no separate API-compatibility/versioning section in this repo: digibase is
pre-1.0 (`0.1.0`), so the `ApiErrorEnvelope` shape is treated as the fleet-wide
contract while the package version itself makes no semver promise yet — a breaking
change to the envelope needs the versioning decision recorded first.

### digibase data plane (roadmap)

The **`digibase` package** stays a small **library**. A future **digibase HTTP service** would centralize managed **Postgres**, **cache (Redis)**, and optional **object/vector connection policy** for digichat, digigraph checkpoints, digikey, and other services — with digikey-scoped credentials instead of duplicating secrets in every container. **Today** each service uses direct URLs (`DIGICHAT_DATABASE_URL`, etc.); migration would be phased and optional.

**Full vision, scope, and phasing:** [ARCHITECTURE.md](ARCHITECTURE.md).
