CREATE TABLE study_notes (
    slug TEXT PRIMARY KEY,
    body TEXT NOT NULL,
    question TEXT NOT NULL,
    explanation TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE market_undo (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    day INTEGER NOT NULL,
    stage INTEGER NOT NULL,
    snapshot INTEGER NOT NULL REFERENCES spot_equity_snapshots(id)
);
CREATE TABLE alert_delivery (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    email_enabled INTEGER NOT NULL DEFAULT 0,
    desktop INTEGER NOT NULL DEFAULT 0
);

CREATE TRIGGER invalidate_stage_undo AFTER UPDATE ON users BEGIN
    DELETE FROM market_undo WHERE user_id = NEW.id;
END;
CREATE TRIGGER invalidate_snapshot_undo AFTER INSERT ON spot_equity_snapshots BEGIN
    DELETE FROM market_undo WHERE user_id = NEW.user_id;
END;
CREATE TRIGGER invalidate_order_undo AFTER INSERT ON spot_limits BEGIN
    DELETE FROM market_undo WHERE user_id = NEW.user_id;
END;
CREATE TRIGGER invalidate_alert_undo AFTER INSERT ON price_alerts BEGIN
    DELETE FROM market_undo WHERE user_id = NEW.user_id;
END;
CREATE TRIGGER invalidate_ipo_undo AFTER INSERT ON ipo_subscriptions BEGIN
    DELETE FROM market_undo WHERE user_id = NEW.user_id;
END;
