ALTER TABLE users ADD COLUMN session_closed INTEGER NOT NULL DEFAULT 0
    CHECK (session_closed IN (0, 1));

CREATE TABLE spot_settlements (
    trade_id INTEGER PRIMARY KEY REFERENCES trades(id),
    due_session INTEGER NOT NULL CHECK (due_session BETWEEN 1 AND 4)
);

CREATE TABLE spot_settlement_releases (
    trade_id INTEGER PRIMARY KEY REFERENCES spot_settlements(trade_id),
    released_session INTEGER NOT NULL CHECK (released_session BETWEEN 1 AND 4),
    released_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TRIGGER spot_release_due BEFORE INSERT ON spot_settlement_releases
WHEN NEW.released_session < (SELECT due_session FROM spot_settlements WHERE trade_id = NEW.trade_id)
BEGIN
    SELECT RAISE(ABORT, 'Settlement cannot release before its due session');
END;

CREATE TRIGGER spot_settlement_release_immutable BEFORE UPDATE ON spot_settlement_releases
BEGIN
    SELECT RAISE(ABORT, 'Settlement release is immutable');
END;

CREATE TRIGGER spot_settlement_release_no_delete BEFORE DELETE ON spot_settlement_releases
BEGIN
    SELECT RAISE(ABORT, 'Settlement release is immutable');
END;
