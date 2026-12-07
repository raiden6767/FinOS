ALTER TABLE spot_limits ADD COLUMN order_type TEXT NOT NULL DEFAULT 'limit'
    CHECK (order_type IN ('limit', 'stop_market', 'stop_limit'));
ALTER TABLE spot_limits ADD COLUMN stop_price INTEGER CHECK (stop_price > 0);
ALTER TABLE spot_limits ADD COLUMN triggered_stage INTEGER CHECK (triggered_stage BETWEEN 0 AND 3);
ALTER TABLE spot_limits ADD COLUMN failure_reason TEXT;

CREATE TRIGGER spot_stop_requires_trigger BEFORE INSERT ON spot_limits
WHEN (NEW.order_type = 'limit') != (NEW.stop_price IS NULL)
BEGIN
    SELECT RAISE(ABORT, 'A stop price is required for stop orders only');
END;
