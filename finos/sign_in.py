"""Reserve sign-in attempts before expensive password verification."""

from hmac import digest
from time import time

WINDOW_SECONDS = 300
PAIR_LIMIT = 5
CLIENT_LIMIT = 25
ACCOUNT_LIMIT = 30


def reserve_attempt(connection, username, client_address):
    """Return seconds until the blocked scopes expire, or zero after reservation."""
    client = client_address or "unknown"
    scopes = [(f"client\0{client}", CLIENT_LIMIT)]
    if username:
        scopes.extend(((f"account\0{username}", ACCOUNT_LIMIT),
                       (f"pair\0{username}\0{client}", PAIR_LIMIT)))
    secret = connection.execute("SELECT secret FROM sign_in_key WHERE id = 1").fetchone()[0]
    keys = [(digest(secret, scope.encode(), "sha256"), limit) for scope, limit in scopes]
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        now = int(time())
        connection.execute("DELETE FROM sign_in_buckets WHERE expires_at <= ?", (now,))
        blocked = []
        for key, limit in keys:
            row = connection.execute(
                "SELECT attempts, expires_at FROM sign_in_buckets WHERE key = ?", (key,),
            ).fetchone()
            if row and row["attempts"] >= limit:
                blocked.append(row["expires_at"])
        if blocked:
            return max(blocked) - now
        connection.executemany(
            "INSERT INTO sign_in_buckets (key, attempts, expires_at) VALUES (?, 1, ?) "
            "ON CONFLICT (key) DO UPDATE SET attempts = attempts + 1",
            [(key, now + WINDOW_SECONDS) for key, _ in keys],
        )
    return 0
