"""Local dataset administration through strictly validated CSV imports."""

from hashlib import sha256
import json

import click
from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for
from itsdangerous import BadData, URLSafeTimedSerializer

from .audit import import_auditor
from .catalog import import_rows, parse_catalog, validate_source
from .dataset_files import MAX_BYTES, choose_format
from .db import get_db
from .dividends import load_dividends
from .history import import_history

admin = Blueprint("admin", __name__, url_prefix="/admin")
DATASETS = {"identities": "Instrument identities", "history": "Historical OHLCV", "dividends": "Cash dividends"}


@admin.before_request
def require_admin():
    if g.user is None:
        return redirect(url_for("login"))
    if not g.user["is_admin"]:
        abort(403)


def dashboard(message=None, error=None, values=None, token=None):
    connection = get_db()
    coverage = connection.execute(
        "SELECT asset_class, COUNT(*) AS count FROM instruments GROUP BY asset_class ORDER BY asset_class"
    ).fetchall()
    history = connection.execute(
        "SELECT COUNT(*) AS count, MIN(trade_date) AS first_date, MAX(trade_date) AS last_date FROM historical_daily_bars"
    ).fetchone()
    events = connection.execute(
        "SELECT a.*, u.username FROM admin_audit a LEFT JOIN users u ON u.id = a.actor_id "
        "ORDER BY a.id DESC LIMIT 30"
    ).fetchall()
    return render_template("admin.html", coverage=coverage, history=history, events=events, datasets=DATASETS,
                           message=message, error=error, values=values or {}, token=token)


@admin.get("/")
def index():
    return dashboard()


@admin.post("/import")
def upload():
    values = {key: request.form.get(key, "").strip() for key in ("dataset", "source_url", "retrieved_on", "permission_note", "unadjusted")}
    try:
        file = request.files.get("dataset_file")
        if file is None or not file.filename:
            raise ValueError("Choose a CSV or JSON file.")
        file_format = choose_format(file.filename)
        data = file.stream.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError("Choose a file no larger than 2 MB.")
        dataset = values["dataset"]
        if dataset not in DATASETS:
            raise ValueError("Choose a supported dataset.")
        if dataset == "dividends" and values["unadjusted"] != "yes":
            raise ValueError("Confirm that matching historical prices are unadjusted for dividends.")
        metadata = (values["source_url"], values["retrieved_on"], values["permission_note"])
        validate_source(*metadata)
        checksum = sha256(data).hexdigest()
        fingerprint = sha256(json.dumps([g.user["id"], dataset, file_format, *metadata, values["unadjusted"], checksum]).encode()).hexdigest()
        signer = URLSafeTimedSerializer(current_app.secret_key, salt="finos-admin-import")
        action = request.form.get("action")
        if action not in ("preview", "commit"):
            raise ValueError("Choose preview or import.")
        committing = action == "commit"
        if committing and signer.loads(request.form.get("token", ""), max_age=900) != fingerprint:
            raise ValueError("The file or source fields changed. Preview the current upload again.")
        connection = get_db()

        write_audit = import_auditor(connection, dataset, checksum, g.user["id"])

        def audit(batch_id, rows):
            if not connection.execute("SELECT 1 FROM users WHERE id = ? AND is_admin = 1", (g.user["id"],)).fetchone():
                abort(403)
            write_audit(batch_id, rows)

        if dataset == "identities":
            rows = parse_catalog(data, file_format)
            if committing:
                batch, added = import_rows(connection, rows, *metadata, checksum, audit=audit)
                status = f"{'Imported' if added else 'Already imported'} {len(rows)} identities in batch {batch}."
            else:
                status = f"Validated {len(rows)} identities. SHA-256: {checksum}"
        else:
            importer = import_history if dataset == "history" else load_dividends
            status = importer(connection, data, *metadata, not committing, audit=audit, file_format=file_format)
    except BadData:
        return dashboard(error="Preview this upload again before importing.", values=values), 422
    except ValueError as error:
        return dashboard(error=str(error), values=values), 422
    if committing:
        flash(status, "success")
        return redirect(url_for("admin.index"), code=303)
    return dashboard(message=status, values=values, token=signer.dumps(fingerprint))


def register_admin_cli(app):
    @app.cli.command("set-admin")
    @click.argument("username")
    @click.option("--revoke", is_flag=True, help="Remove administrative access.")
    def set_admin(username, revoke):
        """Grant or revoke a local account's administrative access."""
        connection = get_db()
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            user = connection.execute("SELECT id, is_admin FROM users WHERE username = ?",
                                      (username.strip().lower(),)).fetchone()
            if user is None:
                raise click.ClickException("Account not found.")
            target = int(not revoke)
            if user["is_admin"] != target:
                connection.execute("UPDATE users SET is_admin = ? WHERE id = ?", (target, user["id"]))
                connection.execute(
                    "INSERT INTO admin_audit (action, subject, detail) VALUES (?, ?, ?)",
                    ("role revoked" if revoke else "role granted", str(user["id"]), "Local CLI"),
                )
        click.echo("Administrator access revoked." if revoke else "Administrator access granted.")
