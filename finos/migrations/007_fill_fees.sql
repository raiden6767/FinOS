ALTER TABLE trades ADD COLUMN fee INTEGER NOT NULL DEFAULT 0
    CHECK (typeof(fee) = 'integer' AND fee >= 0 AND fee <= total);

CREATE TRIGGER spot_fills_immutable_update BEFORE UPDATE ON trades
BEGIN
    SELECT RAISE(ABORT, 'Spot fills are immutable');
END;

CREATE TRIGGER spot_fills_immutable_delete BEFORE DELETE ON trades
BEGIN
    SELECT RAISE(ABORT, 'Spot fills are immutable');
END;
