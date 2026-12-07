CREATE TABLE replay_dividend_events (
    id INTEGER PRIMARY KEY,
    instrument_id INTEGER NOT NULL REFERENCES instruments(id),
    record_date TEXT NOT NULL,
    pay_date TEXT NOT NULL CHECK (pay_date > record_date),
    cents_per_share INTEGER NOT NULL CHECK (cents_per_share > 0),
    source_url TEXT NOT NULL,
    permission_note TEXT NOT NULL,
    retrieved_on TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    UNIQUE (instrument_id, record_date, pay_date)
);

ALTER TABLE replay_workspaces ADD COLUMN dividend_ceiling INTEGER NOT NULL DEFAULT 0 CHECK (dividend_ceiling >= 0);

CREATE TABLE replay_dividend_payments (
    id INTEGER PRIMARY KEY,
    workspace_id INTEGER NOT NULL REFERENCES replay_workspaces(id),
    event_id INTEGER NOT NULL REFERENCES replay_dividend_events(id),
    credited_on TEXT NOT NULL,
    units INTEGER NOT NULL CHECK (units > 0),
    amount INTEGER NOT NULL CHECK (amount > 0),
    UNIQUE (workspace_id, event_id)
);

CREATE TRIGGER replay_dividend_no_update BEFORE UPDATE ON replay_dividend_payments
BEGIN
    SELECT RAISE(ABORT, 'Replay dividend payments are immutable');
END;

CREATE TRIGGER replay_dividend_no_delete BEFORE DELETE ON replay_dividend_payments
BEGIN
    SELECT RAISE(ABORT, 'Replay dividend payments are immutable');
END;

ALTER TABLE replay_cash_journals ADD COLUMN dividend_id INTEGER REFERENCES replay_dividend_payments(id);
CREATE UNIQUE INDEX replay_cash_unique_dividend ON replay_cash_journals (dividend_id);
DROP INDEX replay_cash_one_opening;
CREATE UNIQUE INDEX replay_cash_one_opening ON replay_cash_journals (workspace_id)
WHERE order_id IS NULL AND dividend_id IS NULL;
DROP TRIGGER replay_cash_validate_open;

CREATE TRIGGER replay_cash_validate_open BEFORE INSERT ON replay_cash_journals
WHEN NEW.order_id IS NULL AND NEW.dividend_id IS NULL AND NEW.wallet_amount !=
    (SELECT starting_cash FROM replay_workspaces WHERE id = NEW.workspace_id)
BEGIN
    SELECT RAISE(ABORT, 'Replay opening journal amount must equal initial cash');
END;

CREATE TRIGGER replay_cash_validate_dividend BEFORE INSERT ON replay_cash_journals
WHEN NEW.dividend_id IS NOT NULL AND (NEW.order_id IS NOT NULL OR NOT EXISTS (
    SELECT 1 FROM replay_dividend_payments p WHERE p.id = NEW.dividend_id
    AND p.workspace_id = NEW.workspace_id AND p.amount = NEW.wallet_amount
))
BEGIN
    SELECT RAISE(ABORT, 'Replay dividend journal requires a matching payment');
END;
