-- kind: the function of the app the session belongs to
-- name_source: 'default' (placeholder), 'inferred' (set by the app), 'user' (renamed; never overwritten by inference)
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('kanji', 'correction', 'conversation')),
    name TEXT NOT NULL,
    name_source TEXT NOT NULL DEFAULT 'default' CHECK (name_source IN ('default', 'inferred', 'user')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_sessions_kind ON sessions (kind, updated_at);

-- All session ids given out, because a late answer for a deleted session must not end up in a new one with the same id
CREATE TABLE IF NOT EXISTS session_ids (id INTEGER PRIMARY KEY);

-- Every image (render or chat attachment) belongs to one session and is deleted with it
CREATE TABLE IF NOT EXISTS images (
    id INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    sha256 TEXT NOT NULL,
    mime TEXT NOT NULL,
    data BLOB NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_images_session ON images (session_id);

-- session_id as primary key: exactly one render per Kanji session
CREATE TABLE IF NOT EXISTS renders (
    session_id INTEGER PRIMARY KEY REFERENCES sessions (id) ON DELETE CASCADE,
    image_id INTEGER NOT NULL REFERENCES images (id) ON DELETE CASCADE,
    result TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages (session_id, id);

CREATE TABLE IF NOT EXISTS message_images (
    message_id INTEGER NOT NULL REFERENCES messages (id) ON DELETE CASCADE,
    image_id INTEGER NOT NULL REFERENCES images (id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    PRIMARY KEY (message_id, position)
);

-- session_id as primary key: exactly one text per correction session
CREATE TABLE IF NOT EXISTS corrections (
    session_id INTEGER PRIMARY KEY REFERENCES sessions (id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    result TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Situation of a conversation session, inferred from what the learner says
CREATE TABLE IF NOT EXISTS conversations (
    session_id INTEGER PRIMARY KEY REFERENCES sessions (id) ON DELETE CASCADE,
    scenario TEXT NOT NULL,
    learner_role TEXT NOT NULL,
    partner_role TEXT NOT NULL
);
