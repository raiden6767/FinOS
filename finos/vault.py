"""Authenticated, per-owner credential storage. No session signing key reuse."""

import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from flask import current_app

PREFIX = "vault1:"


def cipher():
    if "tutor_cipher" not in current_app.extensions:
        key = os.environ.get("FINOS_VAULT_KEY")
        if not key:
            path = Path(current_app.config["DATABASE"]).parent / ".finos-vault"
            if not path.exists():
                try:
                    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as out:
                        out.write(Fernet.generate_key())
                except FileExistsError:
                    pass
            key = path.read_bytes()
        current_app.extensions["tutor_cipher"] = Fernet(key)
    return current_app.extensions["tutor_cipher"]


def seal(uid, value):
    if not value:
        return ""
    return PREFIX + cipher().encrypt(f"{uid}:{value}".encode()).decode()


def reveal(user):
    value = user["tutor_key"]
    if not value:
        return ""
    try:
        owner, key = cipher().decrypt(value[len(PREFIX) :].encode()).decode().split(":", 1)
        return key if owner == str(user["id"]) else None
    except (InvalidToken, ValueError, OSError):
        return None


def upgrade(db):
    if "key_protected" not in {row[1] for row in db.execute("PRAGMA table_info(users)")}:
        return
    db.execute("PRAGMA secure_delete=ON")
    with db:
        db.execute("BEGIN IMMEDIATE")
        for row in db.execute(
            "SELECT id,tutor_key FROM users WHERE tutor_key<>'' AND key_protected=0"
        ).fetchall():
            db.execute(
                "UPDATE users SET tutor_key=?,key_protected=1 WHERE id=?",
                (seal(row["id"], row["tutor_key"]), row["id"]),
            )
