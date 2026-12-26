-- Sessions that have images in the storage, but no version. found_at: when this device noticed it first
CREATE TABLE sync_orphans (
    uid TEXT PRIMARY KEY,
    found_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
