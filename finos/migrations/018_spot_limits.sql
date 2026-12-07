CREATE TABLE spot_limits (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    order_key TEXT NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
    units INTEGER NOT NULL CHECK (units > 0),
    limit_price INTEGER NOT NULL CHECK (limit_price > 0),
    fee_bps INTEGER NOT NULL CHECK (fee_bps BETWEEN 0 AND 1000),
    reserved_cash INTEGER NOT NULL CHECK (reserved_cash >= 0),
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'filled', 'cancelled', 'expired')),
    fill_id INTEGER UNIQUE REFERENCES trades(id),
    submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, order_key),
    CHECK ((status = 'filled') = (fill_id IS NOT NULL)),
    CHECK ((side = 'buy') = (reserved_cash > 0))
);
CREATE INDEX spot_limits_user_status ON spot_limits (user_id, status, id);

CREATE TRIGGER spot_limit_terminal BEFORE UPDATE ON spot_limits WHEN OLD.status <> 'open'
BEGIN
    SELECT RAISE(ABORT, 'Resolved spot limit orders are immutable');
END;

CREATE TRIGGER spot_limit_no_delete BEFORE DELETE ON spot_limits
BEGIN
    SELECT RAISE(ABORT, 'Spot limit order history is immutable');
END;
