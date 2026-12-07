CREATE TABLE historical_batches (
    id INTEGER PRIMARY KEY,
    source_url TEXT NOT NULL,
    permission_note TEXT NOT NULL,
    retrieved_on TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    row_count INTEGER NOT NULL CHECK (row_count > 0),
    imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (source_url, retrieved_on, sha256)
);

CREATE TABLE historical_daily_bars (
    instrument_id INTEGER NOT NULL REFERENCES instruments(id),
    trade_date TEXT NOT NULL,
    open_cents INTEGER NOT NULL CHECK (open_cents > 0),
    high_cents INTEGER NOT NULL,
    low_cents INTEGER NOT NULL CHECK (low_cents > 0),
    close_cents INTEGER NOT NULL CHECK (close_cents > 0),
    volume INTEGER NOT NULL CHECK (volume >= 0),
    batch_id INTEGER NOT NULL REFERENCES historical_batches(id),
    CHECK (low_cents <= MIN(open_cents, close_cents) AND high_cents >= MAX(open_cents, close_cents)),
    PRIMARY KEY (instrument_id, trade_date)
);
