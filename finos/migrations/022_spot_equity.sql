CREATE TABLE spot_equity_snapshots (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    stage INTEGER NOT NULL CHECK (stage BETWEEN 0 AND 3),
    event TEXT NOT NULL CHECK (event IN ('baseline', 'opening', 'fill', 'depth', 'advance', 'close')),
    cash INTEGER NOT NULL CHECK (cash >= 0),
    marked_holdings INTEGER NOT NULL CHECK (marked_holdings >= 0),
    captured_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX spot_equity_account ON spot_equity_snapshots (user_id, id DESC);

CREATE TRIGGER spot_equity_no_update BEFORE UPDATE ON spot_equity_snapshots
BEGIN
    SELECT RAISE(ABORT, 'Equity snapshots are immutable');
END;
CREATE TRIGGER spot_equity_no_delete BEFORE DELETE ON spot_equity_snapshots
BEGIN
    SELECT RAISE(ABORT, 'Equity snapshots are immutable');
END;
