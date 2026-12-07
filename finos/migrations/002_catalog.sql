CREATE TABLE import_batches (
    id INTEGER PRIMARY KEY,
    source_url TEXT NOT NULL,
    permission_note TEXT NOT NULL,
    retrieved_on TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    row_count INTEGER NOT NULL CHECK (row_count > 0),
    imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (source_url, retrieved_on, sha256)
);

CREATE TABLE instruments (
    id INTEGER PRIMARY KEY,
    symbol TEXT NOT NULL,
    name TEXT NOT NULL,
    venue TEXT NOT NULL,
    currency TEXT NOT NULL,
    asset_class TEXT NOT NULL CHECK (asset_class IN ('equity', 'etf', 'crypto')),
    batch_id INTEGER NOT NULL REFERENCES import_batches(id),
    UNIQUE (venue, asset_class, symbol)
);

CREATE INDEX instruments_class_symbol ON instruments (asset_class, symbol, id);
