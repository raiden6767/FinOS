ALTER TABLE replay_workspaces ADD COLUMN start_on TEXT;

UPDATE replay_workspaces
SET start_on = (
    SELECT MIN(b.trade_date) FROM historical_daily_bars b
    JOIN replay_instruments i ON i.instrument_id = b.instrument_id
    WHERE i.workspace_id = replay_workspaces.id AND b.batch_id <= replay_workspaces.batch_ceiling
);
