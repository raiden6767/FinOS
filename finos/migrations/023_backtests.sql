CREATE TABLE backtest_runs (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    instrument_id INTEGER NOT NULL REFERENCES instruments(id),
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    fast INTEGER NOT NULL,
    slow INTEGER NOT NULL,
    result TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX backtest_runs_user ON backtest_runs (user_id, id DESC);
