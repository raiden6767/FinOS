ALTER TABLE replay_orders ADD COLUMN fee INTEGER NOT NULL DEFAULT 0
    CHECK (typeof(fee) = 'integer' AND fee >= 0 AND fee <= fill_total);
