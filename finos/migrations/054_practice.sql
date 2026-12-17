CREATE TABLE proficiency (
 id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 kind TEXT NOT NULL, topic TEXT NOT NULL, score INTEGER NOT NULL, total INTEGER NOT NULL,
 day TEXT NOT NULL DEFAULT (date('now')), attempt TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '',
 UNIQUE(user_id,attempt,topic)
);
CREATE INDEX proficiency_owner ON proficiency(user_id,topic,id);
CREATE TABLE stress_sessions (
 id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 capital INTEGER NOT NULL, allocation INTEGER NOT NULL, shock INTEGER NOT NULL, inflation INTEGER NOT NULL,
 decisions TEXT NOT NULL DEFAULT '[]', revision INTEGER NOT NULL DEFAULT 0,
 created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
