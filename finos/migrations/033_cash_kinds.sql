CREATE TABLE cash_journals_new (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    trade_id INTEGER UNIQUE REFERENCES trades(id),
    kind TEXT NOT NULL CHECK (kind IN ('opening', 'fill', 'transfer', 'option', 'short')),
    posted INTEGER NOT NULL DEFAULT 0 CHECK (posted IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    memo TEXT,
    CHECK ((kind = 'fill' AND trade_id IS NOT NULL) OR (kind != 'fill' AND trade_id IS NULL))
);
INSERT INTO cash_journals_new (id, user_id, trade_id, kind, posted, created_at)
SELECT id, user_id, trade_id, kind, posted, created_at FROM cash_journals;
DROP TRIGGER cash_entries_reject_insert;
DROP TRIGGER cash_entries_reject_update;
DROP TRIGGER cash_entries_reject_delete;
DROP VIEW cash_book;
DROP TABLE cash_journals;
ALTER TABLE cash_journals_new RENAME TO cash_journals;
CREATE UNIQUE INDEX cash_journals_one_opening ON cash_journals(user_id) WHERE kind = 'opening';
CREATE INDEX cash_journals_user ON cash_journals(user_id, id);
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
CREATE VIEW cash_book AS
SELECT 'synthetic' AS mode, j.user_id AS account_id, j.trade_id AS fill_reference, e.account, e.currency, e.amount
FROM cash_journals j JOIN cash_entries e ON e.journal_id = j.id WHERE j.posted = 1
UNION ALL
SELECT 'replay', workspace_id, order_id, 'wallet', 'USD', wallet_amount FROM replay_cash_journals
UNION ALL
SELECT 'replay', workspace_id, order_id, 'clearing', 'USD', clearing_amount FROM replay_cash_journals;
