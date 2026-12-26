-- Learning focus made of the sessions that were changed after `since`
-- source: 'model' or 'local' (the app made it itself, because the model gave no usable answer)
-- facts_hash: identifies the content of the sessions and the options, so that nothing is requested twice
CREATE TABLE focus_reports (
    id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    since TEXT NOT NULL,
    title TEXT NOT NULL,
    notification TEXT NOT NULL,
    result TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('model', 'local')),
    facts_hash TEXT NOT NULL
);
