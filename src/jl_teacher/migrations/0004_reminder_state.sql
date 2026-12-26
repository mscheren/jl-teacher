-- State of the reminders, at most one row. Times in UTC with microseconds
-- checked_until: all events of the schedule up to this time were handled
-- claimed_at: when a process started to handle the later ones, NULL if none does
CREATE TABLE reminder_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    checked_until TEXT NOT NULL,
    claimed_at TEXT
);
