-- Learning summary of a conversation. A conversation with a summary is closed, continuing it deletes the row.
CREATE TABLE conversation_summaries (
    session_id INTEGER PRIMARY KEY REFERENCES sessions (id) ON DELETE CASCADE,
    result TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
