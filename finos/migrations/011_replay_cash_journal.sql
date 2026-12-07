CREATE TABLE replay_cash_journals (
    id INTEGER PRIMARY KEY,
    workspace_id INTEGER NOT NULL REFERENCES replay_workspaces(id),
    order_id INTEGER UNIQUE REFERENCES replay_orders(id),
    wallet_amount INTEGER NOT NULL CHECK (typeof(wallet_amount) = 'integer'),
    clearing_amount INTEGER NOT NULL CHECK (typeof(clearing_amount) = 'integer'),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (wallet_amount + clearing_amount = 0)
);

CREATE UNIQUE INDEX replay_cash_one_opening ON replay_cash_journals (workspace_id) WHERE order_id IS NULL;
CREATE INDEX replay_cash_workspace ON replay_cash_journals (workspace_id, id);

CREATE TRIGGER replay_cash_validate_order BEFORE INSERT ON replay_cash_journals
WHEN NEW.order_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM replay_orders o WHERE o.id = NEW.order_id AND o.workspace_id = NEW.workspace_id
    AND o.filled_units > 0 AND NEW.wallet_amount = (CASE o.side WHEN 'buy' THEN -o.fill_total ELSE o.fill_total END) - o.fee
)
BEGIN
    SELECT RAISE(ABORT, 'Replay journal requires a matching executed order and net cash delta');
END;

CREATE TRIGGER replay_cash_validate_open BEFORE INSERT ON replay_cash_journals
WHEN NEW.order_id IS NULL AND NEW.wallet_amount !=
    (SELECT starting_cash FROM replay_workspaces WHERE id = NEW.workspace_id)
BEGIN
    SELECT RAISE(ABORT, 'Replay opening journal amount must equal initial cash');
END;

CREATE TRIGGER replay_cash_no_update BEFORE UPDATE ON replay_cash_journals
BEGIN
    SELECT RAISE(ABORT, 'Replay cash journals are immutable');
END;

CREATE TRIGGER replay_cash_no_delete BEFORE DELETE ON replay_cash_journals
BEGIN
    SELECT RAISE(ABORT, 'Replay cash journals are immutable');
END;

INSERT INTO replay_cash_journals (workspace_id, wallet_amount, clearing_amount, created_at)
SELECT id, starting_cash, -starting_cash, created_at FROM replay_workspaces;

INSERT INTO replay_cash_journals (workspace_id, order_id, wallet_amount, clearing_amount)
SELECT workspace_id, id, CASE side WHEN 'buy' THEN -fill_total - fee ELSE fill_total - fee END,
       CASE side WHEN 'buy' THEN fill_total + fee ELSE -fill_total + fee END
FROM replay_orders WHERE filled_units > 0 ORDER BY id;

CREATE VIEW cash_book AS
SELECT 'synthetic' AS mode, j.user_id AS account_id, j.trade_id AS fill_reference, e.account, e.currency, e.amount
FROM cash_journals j JOIN cash_entries e ON e.journal_id = j.id WHERE j.posted = 1
UNION ALL
SELECT 'replay', workspace_id, order_id, 'wallet', 'USD', wallet_amount FROM replay_cash_journals
UNION ALL
SELECT 'replay', workspace_id, order_id, 'clearing', 'USD', clearing_amount FROM replay_cash_journals;
