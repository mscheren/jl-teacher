-- sessions without a list of the allowed kinds, because Kind in repository/sessions.py defines them
CREATE TABLE sessions_new (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    name_source TEXT NOT NULL DEFAULT 'default' CHECK (name_source IN ('default', 'inferred', 'user')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
INSERT INTO sessions_new (id, kind, name, name_source, created_at, updated_at)
SELECT id, kind, name, name_source, created_at, updated_at FROM sessions;
DROP TABLE sessions;
ALTER TABLE sessions_new RENAME TO sessions;
CREATE INDEX idx_sessions_kind ON sessions (kind, updated_at);
