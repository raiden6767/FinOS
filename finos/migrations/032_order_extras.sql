CREATE TABLE IF NOT EXISTS order_extras (
    order_id INTEGER PRIMARY KEY REFERENCES spot_limits(id),
    trail_bps INTEGER CHECK (trail_bps BETWEEN 10 AND 5000),
    expires_stage INTEGER,
    oco_group TEXT,
    oco_role TEXT CHECK (oco_role IN ('take', 'stop'))
);
CREATE INDEX IF NOT EXISTS order_extras_group ON order_extras(oco_group);
