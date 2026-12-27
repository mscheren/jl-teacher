-- session_id as primary key: exactly one impression per session
-- source: 'photo' (the image is in renders), 'text' or 'voice'
-- text: what the learner entered or said, or what was read on the photo
-- revision: increased when the learning focus should use the impression again
CREATE TABLE impressions (
    session_id INTEGER PRIMARY KEY REFERENCES sessions (id) ON DELETE CASCADE,
    source TEXT NOT NULL CHECK (source IN ('photo', 'text', 'voice')),
    text TEXT NOT NULL,
    note TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision > 0),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Impressions in the request for the report: JSON object with session id and revision
ALTER TABLE focus_reports ADD COLUMN offered TEXT NOT NULL DEFAULT '{}';
