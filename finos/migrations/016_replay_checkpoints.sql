ALTER TABLE replay_workspaces ADD COLUMN checkpoint_name TEXT
    CHECK (checkpoint_name IS NULL OR length(checkpoint_name) BETWEEN 1 AND 48);
