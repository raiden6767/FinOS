CREATE TABLE cash_journals (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    trade_id INTEGER UNIQUE REFERENCES trades(id),
    kind TEXT NOT NULL CHECK (kind IN ('opening', 'fill')),
    posted INTEGER NOT NULL DEFAULT 0 CHECK (posted IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK ((kind = 'opening' AND trade_id IS NULL) OR (kind = 'fill' AND trade_id IS NOT NULL))
);
CREATE UNIQUE INDEX cash_journals_one_opening ON cash_journals(user_id) WHERE kind = 'opening';
CREATE INDEX cash_journals_user ON cash_journals(user_id, id);

CREATE TABLE cash_entries (
    journal_id INTEGER NOT NULL REFERENCES cash_journals(id),
    account TEXT NOT NULL CHECK (account IN ('wallet', 'clearing')),
    currency TEXT NOT NULL CHECK (currency = 'USD'),
    amount INTEGER NOT NULL CHECK (typeof(amount) = 'integer'),
    PRIMARY KEY (journal_id, account)
);

CREATE TRIGGER cash_journals_validate_post BEFORE UPDATE OF posted ON cash_journals
WHEN NEW.posted = 1 AND (
    (SELECT COUNT(*) FROM cash_entries WHERE journal_id = OLD.id) <> 2
    OR (SELECT SUM(amount) FROM cash_entries WHERE journal_id = OLD.id) <> 0
)
BEGIN
    SELECT RAISE(ABORT, 'Cash journal must balance before posting');
END;

CREATE TRIGGER cash_journals_reject_posted_insert BEFORE INSERT ON cash_journals
WHEN NEW.posted = 1
BEGIN
    SELECT RAISE(ABORT, 'Insert a draft journal before posting');
END;

CREATE TRIGGER cash_journals_validate_trade_owner BEFORE INSERT ON cash_journals
WHEN NEW.trade_id IS NOT NULL
     AND NOT EXISTS (SELECT 1 FROM trades WHERE id = NEW.trade_id AND user_id = NEW.user_id)
BEGIN
    SELECT RAISE(ABORT, 'Cash journal owner must match fill owner');
END;

CREATE TRIGGER cash_journals_reject_update BEFORE UPDATE ON cash_journals WHEN OLD.posted = 1
BEGIN
    SELECT RAISE(ABORT, 'Posted cash journals are immutable');
END;

CREATE TRIGGER cash_journals_reject_delete BEFORE DELETE ON cash_journals WHEN OLD.posted = 1
BEGIN
    SELECT RAISE(ABORT, 'Posted cash journals are immutable');
END;

CREATE TRIGGER cash_entries_reject_insert BEFORE INSERT ON cash_entries
WHEN (SELECT posted FROM cash_journals WHERE id = NEW.journal_id) = 1
BEGIN
    SELECT RAISE(ABORT, 'Posted cash entries are immutable');
END;

CREATE TRIGGER cash_entries_reject_update BEFORE UPDATE ON cash_entries
WHEN EXISTS (SELECT 1 FROM cash_journals WHERE id IN (OLD.journal_id, NEW.journal_id) AND posted = 1)
BEGIN
    SELECT RAISE(ABORT, 'Posted cash entries are immutable');
END;

CREATE TRIGGER cash_entries_reject_delete BEFORE DELETE ON cash_entries
WHEN (SELECT posted FROM cash_journals WHERE id = OLD.journal_id) = 1
BEGIN
    SELECT RAISE(ABORT, 'Posted cash entries are immutable');
END;

INSERT INTO cash_journals (user_id, kind) SELECT id, 'opening' FROM users;
INSERT INTO cash_journals (user_id, trade_id, kind, created_at)
SELECT user_id, id, 'fill', executed_at FROM trades ORDER BY id;

WITH movement(user_id, amount) AS (
    SELECT user_id, SUM(CASE side WHEN 'buy' THEN -total ELSE total END) FROM trades GROUP BY user_id
)
INSERT INTO cash_entries (journal_id, account, currency, amount)
SELECT j.id, 'wallet', 'USD',
       CASE WHEN j.kind = 'opening' THEN u.cash - COALESCE(m.amount, 0)
            WHEN t.side = 'buy' THEN -t.total ELSE t.total END
FROM cash_journals j JOIN users u ON u.id = j.user_id
LEFT JOIN movement m ON m.user_id = u.id
LEFT JOIN trades t ON t.id = j.trade_id;

INSERT INTO cash_entries (journal_id, account, currency, amount)
SELECT journal_id, 'clearing', currency, -amount FROM cash_entries WHERE account = 'wallet';
UPDATE cash_journals SET posted = 1;
