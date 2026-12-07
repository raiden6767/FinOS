CREATE TABLE historical_batch_archive (
    id INTEGER PRIMARY KEY,
    source_url TEXT NOT NULL,
    permission_note TEXT NOT NULL,
    retrieved_on TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    row_count INTEGER NOT NULL,
    imported_at TEXT NOT NULL,
    archived_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX historical_bars_by_batch ON historical_daily_bars (batch_id, instrument_id);
CREATE INDEX replay_workspace_batch ON replay_workspaces (batch_ceiling);
CREATE TRIGGER historical_archive_no_update BEFORE UPDATE ON historical_batch_archive
BEGIN
    SELECT RAISE(ABORT, 'Historical batch archives are immutable');
END;
CREATE TRIGGER historical_archive_no_delete BEFORE DELETE ON historical_batch_archive
BEGIN
    SELECT RAISE(ABORT, 'Historical batch archives are immutable');
END;
