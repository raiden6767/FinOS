CREATE TABLE dividend_import_batches (
    id INTEGER PRIMARY KEY,
    source_url TEXT NOT NULL,
    permission_note TEXT NOT NULL,
    retrieved_on TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    row_count INTEGER NOT NULL CHECK (row_count > 0),
    last_event_id INTEGER NOT NULL CHECK (last_event_id > 0),
    archived_at TEXT
);
CREATE UNIQUE INDEX dividend_import_active_source
ON dividend_import_batches (source_url, retrieved_on, sha256) WHERE archived_at IS NULL;

INSERT INTO dividend_import_batches (source_url, permission_note, retrieved_on, sha256, row_count, last_event_id)
SELECT source_url, MIN(permission_note), retrieved_on, sha256, COUNT(*), MAX(id)
FROM replay_dividend_events GROUP BY source_url, retrieved_on, sha256;

ALTER TABLE replay_dividend_events ADD COLUMN batch_id INTEGER REFERENCES dividend_import_batches(id);
UPDATE replay_dividend_events SET batch_id = (
    SELECT b.id FROM dividend_import_batches b WHERE b.source_url = replay_dividend_events.source_url
    AND b.retrieved_on = replay_dividend_events.retrieved_on AND b.sha256 = replay_dividend_events.sha256
);
CREATE INDEX replay_dividend_event_batch ON replay_dividend_events (batch_id, instrument_id, id);
CREATE INDEX replay_dividend_payment_event ON replay_dividend_payments (event_id);

CREATE TRIGGER dividend_batch_archive_only BEFORE UPDATE ON dividend_import_batches
WHEN OLD.archived_at IS NOT NULL OR NEW.archived_at IS NULL OR NEW.id != OLD.id
    OR NEW.source_url != OLD.source_url OR NEW.permission_note != OLD.permission_note
    OR NEW.retrieved_on != OLD.retrieved_on OR NEW.sha256 != OLD.sha256
    OR NEW.row_count != OLD.row_count OR NEW.last_event_id != OLD.last_event_id
BEGIN
    SELECT RAISE(ABORT, 'Dividend batch provenance is immutable');
END;
CREATE TRIGGER dividend_batch_no_delete BEFORE DELETE ON dividend_import_batches
BEGIN
    SELECT RAISE(ABORT, 'Dividend batch records are immutable');
END;
