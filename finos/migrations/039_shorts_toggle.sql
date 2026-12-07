ALTER TABLE users ADD COLUMN shorts_enabled INTEGER NOT NULL DEFAULT 1 CHECK (shorts_enabled IN (0, 1));
