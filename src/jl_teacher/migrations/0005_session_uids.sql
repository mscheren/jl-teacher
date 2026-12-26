-- uid: identifies a session on all devices
-- Existing sessions get it from their function and creation time, so that a session that was moved to another device by
-- export and import has the same one there
CREATE TABLE sessions_new (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    name_source TEXT NOT NULL DEFAULT 'default' CHECK (name_source IN ('default', 'inferred', 'user')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    uid TEXT NOT NULL UNIQUE
);
INSERT INTO sessions_new (id, kind, name, name_source, created_at, updated_at, uid)
SELECT id, kind, name, name_source, created_at, updated_at,
    kind || '-' || replace(replace(replace(created_at, '-', ''), ':', ''), ' ', '-')
    || '-' || row_number() OVER (PARTITION BY kind, created_at ORDER BY id)
FROM sessions;
DROP TABLE sessions;
ALTER TABLE sessions_new RENAME TO sessions;
CREATE INDEX idx_sessions_kind ON sessions (kind, updated_at);

-- Last synchronized version of every session. The row outlives its session, which shows that it was deleted here
-- content_hash: identifies the content of this version
-- history: JSON list with the ids of all versions before it
CREATE TABLE sync_state (
    uid TEXT PRIMARY KEY,
    version TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    history TEXT NOT NULL
);

-- The storage that sync_state belongs to, at most one row
-- synced_at: end of the last complete synchronization, NULL before the first one
CREATE TABLE sync_meta (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    storage TEXT NOT NULL,
    synced_at TEXT
);
