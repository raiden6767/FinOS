ALTER TABLE spot_limits ADD COLUMN replaces_id INTEGER REFERENCES spot_limits(id);
CREATE UNIQUE INDEX spot_limit_replacement ON spot_limits (replaces_id);

CREATE TRIGGER spot_limit_replacement_valid BEFORE INSERT ON spot_limits
WHEN NEW.replaces_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM spot_limits o WHERE o.id = NEW.replaces_id AND o.user_id = NEW.user_id
    AND o.status = 'cancelled' AND o.symbol = NEW.symbol AND o.side = NEW.side
)
BEGIN
    SELECT RAISE(ABORT, 'Replacement must follow a cancelled order for the same account and instrument');
END;
