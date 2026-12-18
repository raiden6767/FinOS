CREATE TABLE journal_images (
    entry_id INTEGER PRIMARY KEY REFERENCES trading_journal(id) ON DELETE CASCADE,
    image BLOB NOT NULL
);
