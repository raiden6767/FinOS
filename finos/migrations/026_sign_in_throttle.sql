CREATE TABLE sign_in_key (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    secret BLOB NOT NULL CHECK (length(secret) = 32)
);
INSERT INTO sign_in_key (id, secret) VALUES (1, randomblob(32));

CREATE TABLE sign_in_buckets (
    key BLOB PRIMARY KEY NOT NULL,
    attempts INTEGER NOT NULL CHECK (attempts > 0),
    expires_at INTEGER NOT NULL
);
CREATE INDEX sign_in_expiration ON sign_in_buckets (expires_at);
