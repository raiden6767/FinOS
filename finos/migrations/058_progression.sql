-- Progressive capability unlocking, assessment records, practical exercises,
-- canonical instrument identities, provider usage budgets and tutor tool audit.
CREATE TABLE capability_grants (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    capability TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('migration', 'assessment', 'placement', 'exercise', 'legacy_exposure')),
    granted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, capability)
);

CREATE TABLE progression_state (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    migrated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE assessment_attempts (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    capability TEXT NOT NULL,
    score INTEGER NOT NULL CHECK (score >= 0),
    total INTEGER NOT NULL CHECK (total > 0),
    passed INTEGER NOT NULL CHECK (passed IN (0, 1)),
    essential_ok INTEGER NOT NULL CHECK (essential_ok IN (0, 1)),
    detail TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX assessment_owner ON assessment_attempts(user_id, capability, id DESC);

CREATE TABLE practical_exercises (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    exercise TEXT NOT NULL,
    capability TEXT NOT NULL,
    passed INTEGER NOT NULL CHECK (passed IN (0, 1)),
    detail TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX practical_owner ON practical_exercises(user_id, exercise, id DESC);

CREATE TABLE capability_events (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    capability TEXT NOT NULL,
    event TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    seen INTEGER NOT NULL DEFAULT 0 CHECK (seen IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX capability_events_owner ON capability_events(user_id, seen, id DESC);

CREATE TABLE capability_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
INSERT INTO capability_settings(key, value) VALUES ('mastery_threshold', '0.8');

CREATE TABLE instrument_identities (
    id INTEGER PRIMARY KEY,
    internal_id TEXT NOT NULL UNIQUE,
    symbol TEXT NOT NULL,
    name TEXT NOT NULL,
    exchange TEXT NOT NULL,
    currency TEXT NOT NULL,
    country TEXT NOT NULL DEFAULT '',
    asset_class TEXT NOT NULL,
    provider_symbols TEXT NOT NULL DEFAULT '{}',
    provenance TEXT NOT NULL DEFAULT '',
    verified_at TEXT,
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX instrument_identity_symbol ON instrument_identities(symbol, exchange);

CREATE TABLE provider_requests (
    id INTEGER PRIMARY KEY,
    provider TEXT NOT NULL,
    capability TEXT NOT NULL,
    day TEXT NOT NULL,
    month TEXT NOT NULL,
    cache_hit INTEGER NOT NULL DEFAULT 0 CHECK (cache_hit IN (0, 1)),
    latency_ms INTEGER,
    ok INTEGER NOT NULL DEFAULT 1 CHECK (ok IN (0, 1)),
    error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX provider_requests_period ON provider_requests(provider, day, month);
CREATE INDEX provider_requests_month ON provider_requests(provider, month);

CREATE TABLE tutor_tool_calls (
    id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    tool TEXT NOT NULL,
    ok INTEGER NOT NULL DEFAULT 0 CHECK (ok IN (0, 1)),
    error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX tutor_tool_calls_owner ON tutor_tool_calls(user_id, id DESC);
