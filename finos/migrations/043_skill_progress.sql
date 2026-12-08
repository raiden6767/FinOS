CREATE TABLE skill_progress (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    activity TEXT NOT NULL,
    attempts INTEGER NOT NULL CHECK (attempts > 0),
    mastered INTEGER NOT NULL CHECK (mastered IN (0, 1)),
    PRIMARY KEY (user_id, activity)
);
