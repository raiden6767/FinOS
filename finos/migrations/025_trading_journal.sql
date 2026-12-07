CREATE TABLE trading_journal (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    trade_id INTEGER REFERENCES trades(id),
    title TEXT NOT NULL,
    thesis TEXT NOT NULL,
    intended_risk TEXT NOT NULL,
    exit_plan TEXT NOT NULL,
    notes TEXT NOT NULL,
    tags TEXT NOT NULL,
    review TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX trading_journal_owner ON trading_journal (user_id, id DESC);
