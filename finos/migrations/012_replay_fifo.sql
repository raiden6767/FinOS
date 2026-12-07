CREATE TABLE replay_lot_matches (
    sell_id INTEGER NOT NULL REFERENCES replay_orders(id),
    buy_id INTEGER NOT NULL REFERENCES replay_orders(id),
    units INTEGER NOT NULL CHECK (units > 0),
    cost INTEGER NOT NULL CHECK (cost >= 0),
    proceeds INTEGER NOT NULL CHECK (proceeds >= 0),
    PRIMARY KEY (sell_id, buy_id),
    CHECK (buy_id < sell_id)
);
CREATE INDEX replay_lots_by_purchase ON replay_lot_matches (buy_id);

CREATE TRIGGER replay_lots_validate BEFORE INSERT ON replay_lot_matches
WHEN NOT EXISTS (
    SELECT 1 FROM replay_orders b JOIN replay_orders s ON s.workspace_id = b.workspace_id
    JOIN replay_workspaces w ON w.id = b.workspace_id
    WHERE b.id = NEW.buy_id AND s.id = NEW.sell_id AND b.side = 'buy' AND s.side = 'sell'
    AND COALESCE(b.instrument_id, w.instrument_id) = COALESCE(s.instrument_id, w.instrument_id)
    AND b.filled_units > 0 AND s.filled_units > 0
)
BEGIN
    SELECT RAISE(ABORT, 'Replay lot allocation requires matching instrument and workspace fills');
END;

CREATE TRIGGER replay_lots_no_update BEFORE UPDATE ON replay_lot_matches
BEGIN
    SELECT RAISE(ABORT, 'Replay lot matches are immutable');
END;

CREATE TRIGGER replay_lots_no_delete BEFORE DELETE ON replay_lot_matches
BEGIN
    SELECT RAISE(ABORT, 'Replay lot matches are immutable');
END;
