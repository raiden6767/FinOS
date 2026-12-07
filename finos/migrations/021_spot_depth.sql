CREATE TABLE spot_depth_orders (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    order_key TEXT NOT NULL,
    symbol TEXT NOT NULL,
    stage INTEGER NOT NULL CHECK (stage BETWEEN 0 AND 3),
    side TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
    tif TEXT NOT NULL CHECK (tif IN ('IOC', 'FOK')),
    units INTEGER NOT NULL CHECK (units > 0),
    filled_units INTEGER NOT NULL CHECK (filled_units BETWEEN 0 AND units),
    status TEXT NOT NULL CHECK (status IN ('filled', 'partial', 'cancelled')),
    submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, order_key),
    CHECK ((status = 'filled' AND filled_units = units)
        OR (status = 'partial' AND tif = 'IOC' AND filled_units > 0 AND filled_units < units)
        OR (status = 'cancelled' AND filled_units = 0))
);
CREATE INDEX spot_depth_owner_stage ON spot_depth_orders (user_id, symbol, stage, side);

CREATE TABLE spot_depth_fills (
    order_id INTEGER NOT NULL REFERENCES spot_depth_orders(id),
    fill_id INTEGER NOT NULL UNIQUE REFERENCES trades(id),
    level INTEGER NOT NULL CHECK (level BETWEEN 0 AND 2),
    PRIMARY KEY (order_id, level)
);

CREATE TRIGGER spot_depth_fill_valid BEFORE INSERT ON spot_depth_fills
WHEN NOT EXISTS (
    SELECT 1 FROM spot_depth_orders o JOIN trades t ON t.id = NEW.fill_id
    WHERE o.id = NEW.order_id AND t.user_id = o.user_id AND t.symbol = o.symbol AND t.side = o.side
)
BEGIN
    SELECT RAISE(ABORT, 'Depth fill must match order owner, symbol, and side');
END;

CREATE TRIGGER spot_depth_orders_no_update BEFORE UPDATE ON spot_depth_orders
BEGIN
    SELECT RAISE(ABORT, 'Depth order history is immutable');
END;
CREATE TRIGGER spot_depth_orders_no_delete BEFORE DELETE ON spot_depth_orders
BEGIN
    SELECT RAISE(ABORT, 'Depth order history is immutable');
END;
CREATE TRIGGER spot_depth_fills_no_update BEFORE UPDATE ON spot_depth_fills
BEGIN
    SELECT RAISE(ABORT, 'Depth fill links are immutable');
END;
CREATE TRIGGER spot_depth_fills_no_delete BEFORE DELETE ON spot_depth_fills
BEGIN
    SELECT RAISE(ABORT, 'Depth fill links are immutable');
END;
