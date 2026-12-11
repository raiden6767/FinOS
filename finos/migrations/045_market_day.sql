-- Trading days: each account can close a four-session day and open the next one.
ALTER TABLE users ADD COLUMN day INTEGER NOT NULL DEFAULT 0 CHECK (day >= 0);
