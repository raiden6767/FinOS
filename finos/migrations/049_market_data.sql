-- Provider health monitoring and provenance metadata for historical imports.
CREATE TABLE provider_health (
    provider TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'unknown'
        CHECK (status IN ('unknown', 'ok', 'degraded', 'error', 'unconfigured')),
    configured INTEGER NOT NULL DEFAULT 0 CHECK (configured IN (0, 1)),
    last_success_at TEXT,
    last_error_at TEXT,
    last_error TEXT NOT NULL DEFAULT '',
    last_latency_ms INTEGER,
    last_endpoint TEXT NOT NULL DEFAULT '',
    quota_remaining INTEGER,
    quota_limit INTEGER,
    quota_reset_at TEXT,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE historical_batches ADD COLUMN provider TEXT NOT NULL DEFAULT 'file';
ALTER TABLE historical_batches ADD COLUMN adjusted INTEGER NOT NULL DEFAULT 0 CHECK (adjusted IN (0, 1));
ALTER TABLE historical_batches ADD COLUMN currency TEXT NOT NULL DEFAULT 'USD';
ALTER TABLE historical_batches ADD COLUMN source_attribution TEXT NOT NULL DEFAULT '';
