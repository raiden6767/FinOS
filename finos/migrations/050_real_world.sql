-- Real-market paper trading, multi-currency wallets, frozen market exercises and real-data learning records.
CREATE TABLE real_wallets (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    currency TEXT NOT NULL CHECK (length(currency) = 3),
    cash_minor INTEGER NOT NULL CHECK (cash_minor >= 0),
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, currency)
);

CREATE TABLE real_positions (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    asset_class TEXT NOT NULL,
    currency TEXT NOT NULL CHECK (length(currency) = 3),
    units_milliunits INTEGER NOT NULL CHECK (units_milliunits >= 0),
    cost_basis_minor INTEGER NOT NULL CHECK (cost_basis_minor >= 0),
    realized_pnl_minor INTEGER NOT NULL DEFAULT 0,
    last_price_micro INTEGER,
    last_quote_at TEXT,
    last_quote_meta TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, symbol)
);

CREATE TABLE real_orders (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    order_key TEXT NOT NULL,
    symbol TEXT NOT NULL,
    asset_class TEXT NOT NULL,
    side TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
    order_type TEXT NOT NULL CHECK (order_type IN ('market', 'limit', 'stop_loss', 'stop_limit')),
    units_milliunits INTEGER NOT NULL CHECK (units_milliunits > 0),
    limit_price_micro INTEGER CHECK (limit_price_micro > 0),
    stop_price_micro INTEGER CHECK (stop_price_micro > 0),
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'filled', 'partial', 'cancelled', 'rejected', 'expired')),
    triggered INTEGER NOT NULL DEFAULT 0 CHECK (triggered IN (0, 1)),
    currency TEXT NOT NULL CHECK (length(currency) = 3),
    submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    executed_at TEXT,
    filled_units INTEGER NOT NULL DEFAULT 0 CHECK (filled_units >= 0),
    fill_price_micro INTEGER,
    fee_minor INTEGER NOT NULL DEFAULT 0 CHECK (fee_minor >= 0),
    meta_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE (user_id, order_key)
);
CREATE INDEX real_orders_user_history ON real_orders (user_id, id DESC);
CREATE INDEX real_orders_user_open ON real_orders (user_id, status);

CREATE TABLE real_fills (
    id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES real_orders(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
    units_milliunits INTEGER NOT NULL CHECK (units_milliunits > 0),
    price_micro INTEGER NOT NULL CHECK (price_micro > 0),
    currency TEXT NOT NULL CHECK (length(currency) = 3),
    fee_minor INTEGER NOT NULL CHECK (fee_minor >= 0),
    realized_pnl_minor INTEGER,
    fx_from TEXT,
    fx_rate_micro INTEGER,
    fx_source TEXT,
    executed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    meta_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX real_fills_user_history ON real_fills (user_id, id DESC);

CREATE TABLE market_exercises (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    prompt TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    answer TEXT NOT NULL,
    explanation TEXT NOT NULL,
    source_json TEXT NOT NULL,
    source_fingerprint TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX market_exercises_user ON market_exercises (user_id, id DESC);

CREATE TABLE market_exercise_attempts (
    id INTEGER PRIMARY KEY,
    exercise_id INTEGER NOT NULL REFERENCES market_exercises(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    answer TEXT NOT NULL,
    correct INTEGER NOT NULL CHECK (correct IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX market_exercise_attempts_user ON market_exercise_attempts (user_id, exercise_id, id DESC);
