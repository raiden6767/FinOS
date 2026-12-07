CREATE TABLE replay_workspaces (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    instrument_id INTEGER NOT NULL REFERENCES instruments(id),
    as_of TEXT NOT NULL,
    batch_ceiling INTEGER NOT NULL REFERENCES historical_batches(id),
    starting_cash INTEGER NOT NULL CHECK (starting_cash > 0),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX replay_owner ON replay_workspaces (user_id, id);

CREATE TABLE replay_orders (
    id INTEGER PRIMARY KEY,
    workspace_id INTEGER NOT NULL REFERENCES replay_workspaces(id),
    order_key TEXT NOT NULL,
    side TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
    units INTEGER NOT NULL CHECK (units > 0),
    submitted_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'filled', 'partial', 'cancelled', 'rejected', 'expired')),
    filled_units INTEGER NOT NULL DEFAULT 0 CHECK (filled_units >= 0 AND filled_units <= units),
    fill_price INTEGER CHECK (fill_price > 0),
    fill_total INTEGER NOT NULL DEFAULT 0 CHECK (fill_total >= 0),
    resolved_on TEXT,
    reason TEXT,
    UNIQUE (workspace_id, order_key)
);
CREATE UNIQUE INDEX replay_one_open_order ON replay_orders (workspace_id) WHERE status = 'open';

CREATE TRIGGER replay_order_final_update BEFORE UPDATE ON replay_orders WHEN OLD.status <> 'open'
BEGIN
    SELECT RAISE(ABORT, 'Resolved replay orders are immutable');
END;

CREATE TRIGGER replay_order_final_delete BEFORE DELETE ON replay_orders WHEN OLD.status <> 'open'
BEGIN
    SELECT RAISE(ABORT, 'Resolved replay orders are immutable');
END;
