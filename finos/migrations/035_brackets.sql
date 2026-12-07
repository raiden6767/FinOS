CREATE TABLE bracket_pending (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    units INTEGER NOT NULL CHECK (units > 0),
    take INTEGER NOT NULL CHECK (take > 0),
    stop INTEGER NOT NULL CHECK (stop > 0)
);
