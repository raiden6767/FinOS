CREATE TABLE option_positions (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    underlying TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('call', 'put')),
    strike INTEGER NOT NULL CHECK (strike > 0),
    expiry_stage INTEGER NOT NULL CHECK (expiry_stage BETWEEN 1 AND 3),
    contracts INTEGER NOT NULL CHECK (contracts > 0),
    UNIQUE (user_id, underlying, kind, strike, expiry_stage)
);
CREATE TABLE short_positions (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    units INTEGER NOT NULL CHECK (units > 0),
    entry_price INTEGER NOT NULL CHECK (entry_price > 0),
    collateral INTEGER NOT NULL CHECK (collateral > 0),
    UNIQUE (user_id, symbol)
);
