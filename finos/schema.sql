CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    cash INTEGER NOT NULL CHECK (cash >= 0),
    stage INTEGER NOT NULL DEFAULT 0 CHECK (stage BETWEEN 0 AND 3)
);

CREATE TABLE IF NOT EXISTS positions (
    user_id INTEGER NOT NULL REFERENCES users(id),
    symbol TEXT NOT NULL,
    units INTEGER NOT NULL CHECK (units > 0),
    PRIMARY KEY (user_id, symbol)
);

CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    order_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
    units INTEGER NOT NULL CHECK (units > 0),
    price INTEGER NOT NULL CHECK (price > 0),
    total INTEGER NOT NULL CHECK (total > 0),
    executed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, order_id)
);

CREATE INDEX IF NOT EXISTS trades_user_history ON trades (user_id, id DESC);

CREATE TABLE IF NOT EXISTS learned (
    user_id INTEGER NOT NULL REFERENCES users(id),
    lesson TEXT NOT NULL,
    PRIMARY KEY (user_id, lesson)
);
