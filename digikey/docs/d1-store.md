# digikey D1 store

digikey keeps one durable backend. `DIGIKEY_DATABASE_URL` selects it.

- `sqlite:////data/digikey.db` is the local default. Compose leaves it that way.
- `postgresql://` and `postgres://` stay on SQLAlchemy. They are rewritten to `postgresql+psycopg://`. That is not a cutover to D1.
- `d1://<database_id>` selects Cloudflare D1 over the REST query API. The database id is the part after `d1://`. `DIGIKEY_D1_ACCOUNT_ID` is the account id. Both are required for that URL. `database_url()` still raises when `DIGIKEY_DATABASE_URL` is unset.

The composition root reads `DIGIKEY_D1_API_TOKEN` only when the URL is `d1://`, and only that name. It does not fall back to `CLOUDFLARE_API_TOKEN`, `VECTORIZE_API_TOKEN`, or `D1_API_TOKEN`. The adapter receives the token as an argument and does not read the environment. The token is not logged, not placed in a URL, and not returned to a browser.

This change does not create a D1 database, does not deploy a Worker, and does not migrate live rows. `init_db()` on D1 applies `digikey/src/digikey/store/d1_schema.sql` (`CREATE TABLE IF NOT EXISTS`) as one HTTP batch. It does not send `BEGIN` or `COMMIT`. Each D1 call commits on its own, so a later call cannot roll back an earlier write.

Security-critical reads (exchange lookup, revoke enumeration, heartbeat lookup, the profile-pointer read on a BFF exchange) fail closed with HTTP 503 when `meta.served_by_primary` is false.

Key revoke and BFF revoke write the Redis blocklist first, then set `revoked_at`. If Redis fails, the response is 503 `auth_backend_unavailable` and `revoked_at` stays NULL. License revoke does not write the blocklist.

`profile_version` bumps stay a lost update: read the integer, add one in Python, write that value. Issued `jti` values are `uuid4().hex` (32 hex characters). `services` NULL stays NULL and is distinct from `[]`.

`wrangler d1 execute --local` is miniflare. It is not proof of cloud D1 batch rollback or foreign keys. The opt-in test is `tests/dk/test_store_d1_live.py`, and it runs only when `DIGIKEY_D1_LIVE=1`.
