CREATE TABLE spot_watchlist (
    user_id INTEGER NOT NULL REFERENCES users(id),
    symbol TEXT NOT NULL,
    position INTEGER NOT NULL CHECK (position >= 0),
    PRIMARY KEY (user_id, symbol)
);
CREATE INDEX spot_watchlist_by_position ON spot_watchlist (user_id, position, symbol);
