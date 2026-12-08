ALTER TABLE trades ADD COLUMN immediate_order_type TEXT
    CHECK (immediate_order_type IN ('market', 'limit'));

CREATE TABLE review_cards (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    question TEXT NOT NULL,
    due_on TEXT NOT NULL DEFAULT (DATE('now')),
    streak INTEGER NOT NULL DEFAULT 0 CHECK (streak BETWEEN 0 AND 5),
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    PRIMARY KEY (user_id, question)
);
CREATE INDEX review_cards_due ON review_cards (user_id, due_on, question);

CREATE TABLE classroom_submissions (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    details TEXT NOT NULL
);
CREATE INDEX classroom_submissions_owner ON classroom_submissions (user_id, id DESC);
