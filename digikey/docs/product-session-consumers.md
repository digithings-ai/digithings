# Product session consumers

A presented product session (`aud=digikey-product`) is rejected by:

- `jwt_verify.decode_token` and `decode_token_local`.
- `service_middleware`; digigraph `mcp_server`; digisearch `tenant_index_scope`;
  digivault `mcp_tenant` (all call `decode_token`).
- `license_verify` and `apps/digichat` license state (audience `digichat-license`).
- digithings-stack `mcp-edge-auth.ts` (`DIGIKEY_AUDIENCE` default `digi-ecosystem`).

digibase `identity_from_claims` has no production caller. digikey `server.py`
`_minted_exp` only reads `exp` from a token this process just minted.
digiquant-stack app-api `access.ts` does not verify JWTs. digiquant-web uses
`supabase.auth`. twelve-x has no digikey JWT verify. nomadis `origin/develop`
has no JWT verifier.

None of these should accept a product session. Do not widen the machine audience.
Later opt-in is digithings-stack#43, digiquant-web#20, and digithings#36, which are
not started.
