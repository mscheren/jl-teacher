-- What the learner said about a point of a learning focus. session_id as primary key: one hidden session per point
-- topic, example: from the report, which is not synchronized
-- state: see State in repository/points.py
CREATE TABLE points (
    session_id INTEGER PRIMARY KEY REFERENCES sessions (id) ON DELETE CASCADE,
    topic TEXT NOT NULL,
    example TEXT NOT NULL,
    state TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
