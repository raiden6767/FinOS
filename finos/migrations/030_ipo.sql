CREATE TABLE IF NOT EXISTS ipo_subscriptions (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    shares INTEGER NOT NULL CHECK (shares BETWEEN 1 AND 10000),
    reserved_cash INTEGER NOT NULL CHECK (reserved_cash > 0),
    status TEXT NOT NULL CHECK (status IN ('open', 'allocated')) DEFAULT 'open',
    allocated_shares INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, symbol)
);
