CREATE TABLE option_spreads (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    underlying TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('call', 'put')),
    low_strike INTEGER NOT NULL CHECK (low_strike > 0),
    high_strike INTEGER NOT NULL CHECK (high_strike > low_strike),
    expiry_stage INTEGER NOT NULL CHECK (expiry_stage BETWEEN 1 AND 3),
    contracts INTEGER NOT NULL CHECK (contracts > 0),
    UNIQUE (user_id, underlying, kind, low_strike, high_strike, expiry_stage)
);
