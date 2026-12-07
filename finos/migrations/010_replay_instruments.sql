CREATE TABLE replay_instruments (
    workspace_id INTEGER NOT NULL REFERENCES replay_workspaces(id),
    instrument_id INTEGER NOT NULL REFERENCES instruments(id),
    PRIMARY KEY (workspace_id, instrument_id)
);

INSERT INTO replay_instruments (workspace_id, instrument_id)
SELECT id, instrument_id FROM replay_workspaces;

ALTER TABLE replay_orders ADD COLUMN instrument_id INTEGER REFERENCES instruments(id);

CREATE TRIGGER replay_order_instrument_membership BEFORE INSERT ON replay_orders
WHEN NEW.instrument_id IS NULL OR NOT EXISTS (
    SELECT 1 FROM replay_instruments WHERE workspace_id = NEW.workspace_id AND instrument_id = NEW.instrument_id
)
BEGIN
    SELECT RAISE(ABORT, 'Replay order requires a workspace instrument');
END;
