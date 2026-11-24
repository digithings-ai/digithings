# digikey — Spec

**Port:** 8005  
**Role:** Auth plane — RS256 JWT issuance, scoped API key management, JWKS endpoint.

## Capabilities

- RS256 JWT issuance via OAuth token endpoint
- Scoped API key creation and revocation (admin-only)
- JWKS endpoint for public key distribution (`/.well-known/jwks.json`)
- Token exchange: API key or BFF session → short-lived JWT
- DigiAuthMiddleware injected into all other services

## Invariants

- **Human gate**: any change to auth, JWT, or crypto code requires human review
- RS256 only — symmetric algorithms (HS256 etc.) are forbidden
- API keys are hashed before storage; plaintext never persists
- Scopes are always validated server-side — never trust client-supplied scope claims
- `/health`, `/healthz`, `/metrics`, `/docs`, `/redoc` and `/openapi.json` are auth-exempt (the `_PUBLIC_PATHS` set in `service_middleware.py`)

## Public API

Method and path are authoritative in [`docs/openapi/digikey.json`](../../../docs/openapi/digikey.json); this table is the readable index of it.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/.well-known/jwks.json` | Public key set |
| GET | `/health` | Legacy health check (auth-exempt) |
| GET | `/healthz` | Liveness probe (auth-exempt) |
| POST | `/v1/oauth/token` | Issue JWT (grant_type: api_key or bff_session) |
| POST | `/v1/admin/keys` | Create scoped API key (admin) |
| POST | `/v1/admin/keys/{key_id}/revoke` | Revoke API key (admin) |
| POST | `/v1/admin/bff-sessions/revoke` | Revoke BFF sessions for a subject (admin) |
| POST | `/v1/admin/licenses/{license_id}/revoke` | Revoke customer license (admin) |
| POST | `/v1/licenses/heartbeat` | Customer license heartbeat (four-state allowlist read) |

## Shared Middleware

`DigiAuthMiddleware` (from `digikey/src/digikey/integrations/service_middleware.py`) is the single auth layer for all services. Public paths are whitelisted; all other paths require a valid JWT with correct scope.
