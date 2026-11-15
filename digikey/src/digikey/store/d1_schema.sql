-- Digikey durable store, transcribed from digikey.db_schema.
-- Applied as one HTTP batch. No BEGIN/COMMIT: D1 commits each call on its own.
-- jti is TEXT. Issued values are uuid4().hex (32 chars). No length constraint.

CREATE TABLE IF NOT EXISTS digikey_api_keys (
  id TEXT PRIMARY KEY NOT NULL,
  key_hash TEXT NOT NULL,
  key_prefix TEXT NOT NULL,
  tenant_slug TEXT NOT NULL,
  project_id TEXT,
  project_config_ref TEXT,
  scopes TEXT NOT NULL,
  kind TEXT NOT NULL,
  label TEXT,
  created_at TEXT NOT NULL,
  revoked_at TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS ix_digikey_api_keys_key_prefix ON digikey_api_keys (key_prefix);
CREATE INDEX IF NOT EXISTS ix_digikey_api_keys_tenant_slug ON digikey_api_keys (tenant_slug);

CREATE TABLE IF NOT EXISTS digikey_jti_issued (
  jti TEXT PRIMARY KEY NOT NULL,
  api_key_id TEXT,
  subject TEXT,
  exp INTEGER NOT NULL,
  issued_at TEXT NOT NULL,
  revoked_at TEXT,
  FOREIGN KEY (api_key_id) REFERENCES digikey_api_keys (id)
);

CREATE INDEX IF NOT EXISTS ix_digikey_jti_issued_key_exp ON digikey_jti_issued (api_key_id, exp);
CREATE INDEX IF NOT EXISTS ix_digikey_jti_issued_subject_exp ON digikey_jti_issued (subject, exp);

CREATE TABLE IF NOT EXISTS digikey_user_profile_pointers (
  id TEXT PRIMARY KEY NOT NULL,
  subject TEXT NOT NULL,
  tenant_slug TEXT NOT NULL,
  profile_version INTEGER NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  deleted_at TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS ix_digikey_user_profile_pointers_subject ON digikey_user_profile_pointers (subject);
CREATE INDEX IF NOT EXISTS ix_digikey_user_profile_pointers_tenant_slug ON digikey_user_profile_pointers (tenant_slug);

CREATE TABLE IF NOT EXISTS digikey_licenses (
  license_id TEXT PRIMARY KEY NOT NULL,
  customer_slug TEXT NOT NULL,
  hosts TEXT NOT NULL,
  services TEXT,
  issued_at TEXT NOT NULL,
  expires_at INTEGER NOT NULL,
  revoked_at TEXT,
  label TEXT,
  terms_version TEXT
);

CREATE INDEX IF NOT EXISTS ix_digikey_licenses_customer_slug ON digikey_licenses (customer_slug);

CREATE TABLE IF NOT EXISTS digikey_product_users (
  project TEXT NOT NULL,
  user_id TEXT NOT NULL,
  email_verified INTEGER NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (project, user_id)
);

CREATE TABLE IF NOT EXISTS digikey_provider_identities (
  project TEXT NOT NULL,
  provider TEXT NOT NULL,
  provider_subject TEXT NOT NULL,
  user_id TEXT NOT NULL,
  PRIMARY KEY (project, provider, provider_subject)
);

CREATE TABLE IF NOT EXISTS digikey_memberships (
  project TEXT NOT NULL,
  workspace_id TEXT NOT NULL,
  user_id TEXT NOT NULL,
  role TEXT NOT NULL,
  PRIMARY KEY (project, workspace_id, user_id)
);

CREATE TABLE IF NOT EXISTS digikey_product_sessions (
    session_id TEXT PRIMARY KEY NOT NULL,
    project TEXT NOT NULL CHECK (project IN ('core', 'twelve-x')),
    user_id TEXT NOT NULL,
    refresh_hash TEXT NOT NULL UNIQUE,
    access_jti TEXT NOT NULL,
    access_exp INTEGER NOT NULL,
    family_id TEXT NOT NULL,
    refresh_exp INTEGER NOT NULL,
    used_at TEXT,
    revoked_at TEXT
);
