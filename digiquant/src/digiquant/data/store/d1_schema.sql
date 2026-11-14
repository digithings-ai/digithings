-- digiquant #58 schema v1; same artifact for D1 and SQLite mirror.
-- Source: Phase 0 core rwagjbkvxkdwqmouagad/schema.sql, SHA-256
-- 65772671b634764847abeecd6ed79b2659af7ca6ab9444736efc890015c70453.
-- Definitions: 1388-1414, 1930-1998, 2224-2234, 2331-2349;
-- keys: 5571-5739; indexes: 6793-7703; workspace FK: 8986-8987.
-- Existing workspaces(id) is caller-owned; never create/seed it here.
-- UUIDs are supplied once by the writer before retry; no SQLite UUID generator.
-- idx_daily_snapshots_snapshot_gin is omitted: SQLite/D1 has no GIN;
-- bounded metadata predicates need no replacement index or FTS table.

CREATE TABLE documents (
    id TEXT PRIMARY KEY NOT NULL,
    date TEXT NOT NULL,
    title TEXT NOT NULL,
    doc_type TEXT CHECK (doc_type IN ('Daily Digest', 'Daily Delta', 'Weekly Rollup', 'Monthly Summary', 'Deep Dive', 'Research Delta', 'Research Baseline Manifest', 'Document Delta', 'Research Changelog', 'Rebalance Decision', 'Asset Recommendation', 'Deliberation Transcript', 'Deliberation Session Index', 'Market Thesis Exploration', 'Thesis Vehicle Map', 'PM Allocation Memo', 'PM Direction Memo', 'Commit Run', 'Sector Report', 'Evolution Sources', 'Evolution Quality Log', 'Evolution Proposals', 'Pipeline Review', 'Custom Research', 'Beliefs', 'Attention Plan')),
    phase INTEGER CHECK (phase BETWEEN 1 AND 9),
    category TEXT CHECK (category IN ('synthesis', 'macro', 'asset-class', 'equity', 'sector', 'alt-data', 'institutional', 'portfolio', 'delta', 'output', 'rollup', 'deep-dive', 'learning', 'planner')),
    segment TEXT,
    sector TEXT,
    run_type TEXT CHECK (run_type IN ('baseline', 'delta')),
    document_key TEXT NOT NULL,
    content TEXT,
    payload TEXT CHECK (payload IS NULL OR json_valid(payload)),
    workspace_id TEXT NOT NULL REFERENCES workspaces(id),
    UNIQUE (workspace_id, date, document_key)
);

CREATE TABLE daily_snapshots (
    id TEXT PRIMARY KEY NOT NULL,
    date TEXT NOT NULL UNIQUE,
    run_type TEXT NOT NULL CHECK (run_type IN ('baseline', 'delta')),
    baseline_date TEXT,
    created_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    snapshot TEXT CHECK (snapshot IS NULL OR json_valid(snapshot)),
    digest_markdown TEXT
);

CREATE TABLE archive_objects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_table TEXT NOT NULL,
    source_key TEXT NOT NULL CHECK (json_valid(source_key) AND json_type(source_key) = 'object'),
    r2_key TEXT NOT NULL UNIQUE,
    sha256 TEXT NOT NULL,
    size INTEGER NOT NULL,
    owner TEXT NOT NULL DEFAULT 'house',
    archived_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    status TEXT NOT NULL DEFAULT 'archived'
);

CREATE TABLE checkpoints (
    thread_id TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    checkpoint_id TEXT NOT NULL,
    parent_checkpoint_id TEXT,
    type TEXT,
    checkpoint TEXT NOT NULL CHECK (json_valid(checkpoint) AND json_type(checkpoint) = 'object'),
    metadata TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata) AND json_type(metadata) = 'object'),
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
);

CREATE TABLE checkpoint_blobs (
    thread_id TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    channel TEXT NOT NULL,
    version TEXT NOT NULL,
    type TEXT NOT NULL,
    blob BLOB,
    PRIMARY KEY (thread_id, checkpoint_ns, channel, version)
);

CREATE TABLE checkpoint_writes (
    thread_id TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    checkpoint_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    channel TEXT NOT NULL,
    type TEXT,
    blob BLOB,
    task_path TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
);

-- Durable claims are intentionally retained after source deletion. These are
-- integrity guards at the trusted package boundary, not caller authorization.
CREATE TABLE checkpoint_thread_owners (
    thread_id TEXT PRIMARY KEY NOT NULL,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id)
);

CREATE TABLE archive_key_claims (
    r2_key TEXT PRIMARY KEY NOT NULL,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id),
    source_table TEXT NOT NULL,
    source_key TEXT NOT NULL CHECK (json_valid(source_key) AND json_type(source_key) = 'object'),
    sha256 TEXT NOT NULL CHECK (length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
    size INTEGER NOT NULL CHECK (size >= 0),
    state TEXT NOT NULL CHECK (state IN ('pending', 'verified'))
);

CREATE INDEX checkpoint_blobs_thread_id_idx ON checkpoint_blobs (thread_id);
CREATE INDEX checkpoint_writes_thread_id_idx ON checkpoint_writes (thread_id);
CREATE INDEX checkpoints_thread_id_idx ON checkpoints (thread_id);
CREATE INDEX idx_archive_objects_owner_table ON archive_objects (owner, source_table);
CREATE INDEX idx_docs_category_date ON documents (category, date DESC);
CREATE INDEX idx_docs_date ON documents (date DESC);
CREATE INDEX idx_docs_doc_type_date ON documents (doc_type, date DESC);
CREATE INDEX idx_docs_segment ON documents (segment);
CREATE INDEX idx_documents_workspace_date ON documents (workspace_id, date DESC);
CREATE INDEX idx_documents_workspace_key_date ON documents (workspace_id, document_key, date DESC);
CREATE INDEX idx_snapshots_date ON daily_snapshots (date DESC);
CREATE INDEX idx_snapshots_run_type_date ON daily_snapshots (run_type, date DESC);

-- Snapshot timestamp port from d1_function_triggers.sql at a91d3b75.
CREATE TRIGGER IF NOT EXISTS trg_d1_daily_snapshots_ins_updated_at
AFTER INSERT ON daily_snapshots FOR EACH ROW
WHEN NEW.updated_at IS NULL
BEGIN
    UPDATE daily_snapshots
       SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
     WHERE rowid = NEW.rowid;
END;

CREATE TRIGGER IF NOT EXISTS trg_d1_daily_snapshots_upd_updated_at
AFTER UPDATE ON daily_snapshots FOR EACH ROW
WHEN NEW.updated_at IS OLD.updated_at
BEGIN
    UPDATE daily_snapshots
       SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
     WHERE rowid = NEW.rowid;
END;

CREATE TRIGGER checkpoint_thread_owners_no_delete BEFORE DELETE ON checkpoint_thread_owners
BEGIN
    SELECT RAISE(ABORT, 'durable claim cannot be deleted');
END;

CREATE TRIGGER archive_key_claims_no_delete BEFORE DELETE ON archive_key_claims
BEGIN
    SELECT RAISE(ABORT, 'durable claim cannot be deleted');
END;

CREATE TRIGGER checkpoint_thread_owners_immutable BEFORE UPDATE ON checkpoint_thread_owners
WHEN NEW.thread_id IS NOT OLD.thread_id OR NEW.workspace_id IS NOT OLD.workspace_id
BEGIN
    SELECT RAISE(ABORT, 'thread owner is immutable');
END;

-- Refuse retroactive ownership of imported, unowned threads. Existing matching
-- owners may be retried; reassignment through INSERT OR REPLACE also fails.
CREATE TRIGGER checkpoint_thread_owners_insert BEFORE INSERT ON checkpoint_thread_owners
WHEN EXISTS (SELECT 1 FROM checkpoint_thread_owners WHERE thread_id = NEW.thread_id AND workspace_id IS NOT NEW.workspace_id)
  OR (NOT EXISTS (SELECT 1 FROM checkpoint_thread_owners WHERE thread_id = NEW.thread_id)
      AND (EXISTS (SELECT 1 FROM checkpoints WHERE thread_id = NEW.thread_id)
        OR EXISTS (SELECT 1 FROM checkpoint_blobs WHERE thread_id = NEW.thread_id)
        OR EXISTS (SELECT 1 FROM checkpoint_writes WHERE thread_id = NEW.thread_id)))
BEGIN
    SELECT RAISE(ABORT, 'thread ownership conflict');
END;

CREATE TRIGGER checkpoints_owner_insert BEFORE INSERT ON checkpoints
WHEN NOT EXISTS (SELECT 1 FROM checkpoint_thread_owners WHERE thread_id = NEW.thread_id)
BEGIN
    SELECT RAISE(ABORT, 'checkpoint thread has no owner');
END;

CREATE TRIGGER checkpoints_owner_update BEFORE UPDATE ON checkpoints
WHEN NEW.thread_id IS NOT OLD.thread_id
  OR NOT EXISTS (SELECT 1 FROM checkpoint_thread_owners WHERE thread_id = NEW.thread_id)
BEGIN
    SELECT RAISE(ABORT, 'checkpoint thread has no owner');
END;

CREATE TRIGGER checkpoint_blobs_owner_insert BEFORE INSERT ON checkpoint_blobs
WHEN NOT EXISTS (SELECT 1 FROM checkpoint_thread_owners WHERE thread_id = NEW.thread_id)
BEGIN
    SELECT RAISE(ABORT, 'checkpoint thread has no owner');
END;

CREATE TRIGGER checkpoint_blobs_owner_update BEFORE UPDATE ON checkpoint_blobs
WHEN NEW.thread_id IS NOT OLD.thread_id
  OR NOT EXISTS (SELECT 1 FROM checkpoint_thread_owners WHERE thread_id = NEW.thread_id)
BEGIN
    SELECT RAISE(ABORT, 'checkpoint thread has no owner');
END;

CREATE TRIGGER checkpoint_writes_owner_insert BEFORE INSERT ON checkpoint_writes
WHEN NOT EXISTS (SELECT 1 FROM checkpoint_thread_owners WHERE thread_id = NEW.thread_id)
BEGIN
    SELECT RAISE(ABORT, 'checkpoint thread has no owner');
END;

CREATE TRIGGER checkpoint_writes_owner_update BEFORE UPDATE ON checkpoint_writes
WHEN NEW.thread_id IS NOT OLD.thread_id
  OR NOT EXISTS (SELECT 1 FROM checkpoint_thread_owners WHERE thread_id = NEW.thread_id)
BEGIN
    SELECT RAISE(ABORT, 'checkpoint thread has no owner');
END;

CREATE TRIGGER archive_key_claims_immutable BEFORE UPDATE ON archive_key_claims
WHEN NEW.r2_key IS NOT OLD.r2_key OR NEW.workspace_id IS NOT OLD.workspace_id
  OR NEW.source_table IS NOT OLD.source_table OR NEW.source_key IS NOT OLD.source_key
  OR NEW.sha256 IS NOT OLD.sha256 OR NEW.size IS NOT OLD.size
  OR (OLD.state = 'verified' AND NEW.state IS NOT OLD.state)
BEGIN
    SELECT RAISE(ABORT, 'archive claim is immutable');
END;

CREATE TRIGGER archive_key_claims_guard_insert BEFORE INSERT ON archive_key_claims
WHEN (NEW.source_table = 'documents' AND json_extract(NEW.source_key, '$.workspace_id') IS NOT NEW.workspace_id)
  OR (NEW.source_table IN ('checkpoints', 'checkpoint_blobs', 'checkpoint_writes')
      AND NOT EXISTS (SELECT 1 FROM checkpoint_thread_owners
          WHERE thread_id = json_extract(NEW.source_key, '$.thread_id') AND workspace_id = NEW.workspace_id))
  OR EXISTS (SELECT 1 FROM archive_key_claims c WHERE c.r2_key = NEW.r2_key
      AND (c.workspace_id IS NOT NEW.workspace_id OR c.source_table IS NOT NEW.source_table
        OR c.source_key IS NOT NEW.source_key OR c.sha256 IS NOT NEW.sha256 OR c.size IS NOT NEW.size
        OR (c.state = 'verified' AND NEW.state = 'pending')))
  OR EXISTS (SELECT 1 FROM archive_objects a WHERE a.r2_key = NEW.r2_key
      AND (a.source_table IS NOT NEW.source_table OR a.source_key IS NOT NEW.source_key
        OR a.sha256 IS NOT NEW.sha256 OR a.size IS NOT NEW.size))
BEGIN
    SELECT RAISE(ABORT, 'archive claim conflict');
END;

CREATE TRIGGER archive_key_claims_guard_update BEFORE UPDATE ON archive_key_claims
WHEN (NEW.source_table = 'documents' AND json_extract(NEW.source_key, '$.workspace_id') IS NOT NEW.workspace_id)
  OR (NEW.source_table IN ('checkpoints', 'checkpoint_blobs', 'checkpoint_writes')
      AND NOT EXISTS (SELECT 1 FROM checkpoint_thread_owners
          WHERE thread_id = json_extract(NEW.source_key, '$.thread_id') AND workspace_id = NEW.workspace_id))
  OR EXISTS (SELECT 1 FROM archive_key_claims c WHERE c.r2_key = NEW.r2_key
      AND (c.workspace_id IS NOT NEW.workspace_id OR c.source_table IS NOT NEW.source_table
        OR c.source_key IS NOT NEW.source_key OR c.sha256 IS NOT NEW.sha256 OR c.size IS NOT NEW.size
        OR (c.state = 'verified' AND NEW.state = 'pending')))
  OR EXISTS (SELECT 1 FROM archive_objects a WHERE a.r2_key = NEW.r2_key
      AND (a.source_table IS NOT NEW.source_table OR a.source_key IS NOT NEW.source_key
        OR a.sha256 IS NOT NEW.sha256 OR a.size IS NOT NEW.size))
BEGIN
    SELECT RAISE(ABORT, 'archive claim conflict');
END;

-- source_key is canonical sorted JSON from the column codec; owner='house'
-- is descriptive only. The claim, not that label, binds workspace ownership.
CREATE TRIGGER archive_objects_verified_insert BEFORE INSERT ON archive_objects
WHEN NOT EXISTS (SELECT 1 FROM archive_key_claims c WHERE c.r2_key = NEW.r2_key
    AND c.state = 'verified' AND c.source_table = NEW.source_table
    AND c.source_key = NEW.source_key AND c.sha256 = NEW.sha256 AND c.size = NEW.size)
BEGIN
    SELECT RAISE(ABORT, 'archive pointer needs matching verified claim');
END;

-- source_key is canonical sorted JSON from the column codec; owner='house'
-- is descriptive only. The claim, not that label, binds workspace ownership.
CREATE TRIGGER archive_objects_verified_update BEFORE UPDATE ON archive_objects
WHEN NOT EXISTS (SELECT 1 FROM archive_key_claims c WHERE c.r2_key = NEW.r2_key
    AND c.state = 'verified' AND c.source_table = NEW.source_table
    AND c.source_key = NEW.source_key AND c.sha256 = NEW.sha256 AND c.size = NEW.size)
BEGIN
    SELECT RAISE(ABORT, 'archive pointer needs matching verified claim');
END;

-- Imported unowned rows fail closed, including direct mutation/deletion.
CREATE TRIGGER checkpoints_owner_delete BEFORE DELETE ON checkpoints
WHEN NOT EXISTS (SELECT 1 FROM checkpoint_thread_owners WHERE thread_id = OLD.thread_id)
BEGIN
    SELECT RAISE(ABORT, 'checkpoint thread has no owner');
END;

-- Imported unowned rows fail closed, including direct mutation/deletion.
CREATE TRIGGER checkpoint_blobs_owner_delete BEFORE DELETE ON checkpoint_blobs
WHEN NOT EXISTS (SELECT 1 FROM checkpoint_thread_owners WHERE thread_id = OLD.thread_id)
BEGIN
    SELECT RAISE(ABORT, 'checkpoint thread has no owner');
END;

-- Imported unowned rows fail closed, including direct mutation/deletion.
CREATE TRIGGER checkpoint_writes_owner_delete BEFORE DELETE ON checkpoint_writes
WHEN NOT EXISTS (SELECT 1 FROM checkpoint_thread_owners WHERE thread_id = OLD.thread_id)
BEGIN
    SELECT RAISE(ABORT, 'checkpoint thread has no owner');
END;
