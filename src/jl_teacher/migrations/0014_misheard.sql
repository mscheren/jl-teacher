-- is_misheard: the learner said something else than the speech recognition understood
ALTER TABLE messages ADD COLUMN is_misheard INTEGER NOT NULL DEFAULT 0 CHECK (is_misheard IN (0, 1));
