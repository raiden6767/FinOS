CREATE TABLE replay_settlements (
    order_id INTEGER PRIMARY KEY REFERENCES replay_orders(id),
    released_on TEXT
);

CREATE TRIGGER replay_settlement_sale BEFORE INSERT ON replay_settlements
WHEN NOT EXISTS (
    SELECT 1 FROM replay_orders o
    WHERE o.id = NEW.order_id AND o.side = 'sell' AND o.filled_units > 0
)
BEGIN
    SELECT RAISE(ABORT, 'Replay settlement requires an executed sale');
END;

CREATE TRIGGER replay_settlement_final BEFORE UPDATE ON replay_settlements
WHEN OLD.released_on IS NOT NULL OR NEW.released_on IS NULL OR NEW.order_id != OLD.order_id
BEGIN
    SELECT RAISE(ABORT, 'Replay sale settlement must release once');
END;

CREATE TRIGGER replay_settlement_no_delete BEFORE DELETE ON replay_settlements
BEGIN
    SELECT RAISE(ABORT, 'Replay settlement records are immutable');
END;
