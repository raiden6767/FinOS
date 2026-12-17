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
    batches = connection.execute(
        "SELECT id, retrieved_on, row_count, sha256, provider, adjusted, currency "
        "FROM historical_batches ORDER BY id DESC LIMIT 30"
    ).fetchall()
    archived = connection.execute(
        "SELECT id, retrieved_on, row_count, sha256, archived_at FROM historical_batch_archive "
        "ORDER BY archived_at DESC, id DESC LIMIT 30"
    ).fetchall()
    dividend_batches = connection.execute(
        "SELECT id, row_count, retrieved_on, archived_at FROM dividend_import_batches ORDER BY id DESC LIMIT 30"
    ).fetchall()
    events = connection.execute(
        "SELECT a.*, u.username FROM admin_audit a LEFT JOIN users u ON u.id = a.actor_id "
        "ORDER BY a.id DESC LIMIT 30"
    ).fetchall()
    return render_template("admin.html", coverage=coverage, history=history, events=events, datasets=DATASETS,
                           message=message, error=error, values=values or {}, token=token,
                           batches=batches, archived=archived, dividend_batches=dividend_batches)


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


def pinned_history(connection, batch_id):
    return connection.execute(
        "SELECT EXISTS(SELECT 1 FROM replay_workspaces WHERE batch_ceiling = ?) OR EXISTS("
        "SELECT 1 FROM historical_daily_bars b JOIN replay_instruments i ON i.instrument_id = b.instrument_id "
        "JOIN replay_workspaces w ON w.id = i.workspace_id WHERE b.batch_id = ? AND w.batch_ceiling >= ?)",
        (batch_id, batch_id, batch_id),
    ).fetchone()[0]


@admin.route("/history/<int:batch_id>/rollback", methods=["GET", "POST"])
def rollback_history(batch_id):
    if not 0 < batch_id <= 2**63 - 1:
        abort(404)
    connection = get_db()
    if request.method == "GET":
        batch = connection.execute("SELECT * FROM historical_batches WHERE id = ?", (batch_id,)).fetchone()
        if batch is None:
            abort(404)
        return render_template("history_rollback.html", batch=batch, pinned=pinned_history(connection, batch_id))

    if request.form.get("confirm") != "rollback":
        abort(400, "Confirm rollback before submitting.")
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        if not connection.execute("SELECT 1 FROM users WHERE id = ? AND is_admin = 1", (g.user["id"],)).fetchone():
            abort(403)
        batch = connection.execute("SELECT * FROM historical_batches WHERE id = ?", (batch_id,)).fetchone()
        if batch is None:
            abort(404)
        if pinned_history(connection, batch_id):
            return render_template("history_rollback.html", batch=batch, pinned=True), 409
        connection.execute(
            "INSERT INTO historical_batch_archive (id, source_url, permission_note, retrieved_on, sha256, row_count, imported_at) "
            "SELECT id, source_url, permission_note, retrieved_on, sha256, row_count, imported_at "
            "FROM historical_batches WHERE id = ?", (batch_id,),
        )
        connection.execute("DELETE FROM historical_daily_bars WHERE batch_id = ?", (batch_id,))
        connection.execute("DELETE FROM historical_batches WHERE id = ?", (batch_id,))
        connection.execute(
            "INSERT INTO admin_audit (actor_id, action, subject, detail) VALUES (?, 'dataset rollback', 'history', ?)",
            (g.user["id"], f"Rows {batch['row_count']}; batch {batch_id}; SHA-256 {batch['sha256']}"),
        )
    flash(f"Removed historical batch {batch_id}. Its source metadata remains in the archive.", "success")
    return redirect(url_for("admin.index"), code=303)


def pinned_dividends(connection, batch_id):
    return connection.execute(
        "SELECT EXISTS(SELECT 1 FROM replay_dividend_events d JOIN replay_dividend_payments p ON p.event_id = d.id "
        "WHERE d.batch_id = ?) OR EXISTS(SELECT 1 FROM replay_dividend_events d "
        "JOIN replay_instruments i ON i.instrument_id = d.instrument_id "
        "JOIN replay_workspaces w ON w.id = i.workspace_id WHERE d.batch_id = ? AND w.dividend_ceiling >= d.id)",
        (batch_id, batch_id),
    ).fetchone()[0]


@admin.route("/dividends/<int:batch_id>/rollback", methods=["GET", "POST"])
def rollback_dividends(batch_id):
    if not 0 < batch_id <= 2**63 - 1:
        abort(404)
    connection = get_db()
    with connection:
        connection.execute("BEGIN IMMEDIATE" if request.method == "POST" else "BEGIN")
        batch = connection.execute(
            "SELECT * FROM dividend_import_batches WHERE id = ? AND archived_at IS NULL", (batch_id,),
        ).fetchone()
        if batch is None:
            abort(404)
        pinned = pinned_dividends(connection, batch_id)
        if request.method == "GET" or pinned:
            return render_template("history_rollback.html", batch=batch, pinned=pinned, dividend=True), (
                409 if request.method == "POST" else 200
            )
        if request.form.get("confirm") != "rollback":
            abort(400, "Confirm rollback before submitting.")
        if not connection.execute("SELECT 1 FROM users WHERE id = ? AND is_admin = 1", (g.user["id"],)).fetchone():
            abort(403)
        connection.execute("DELETE FROM replay_dividend_events WHERE batch_id = ?", (batch_id,))
        connection.execute("UPDATE dividend_import_batches SET archived_at = CURRENT_TIMESTAMP WHERE id = ?", (batch_id,))
        connection.execute(
            "INSERT INTO admin_audit (actor_id, action, subject, detail) VALUES (?, 'dataset rollback', 'dividends', ?)",
            (g.user["id"], f"Rows {batch['row_count']}; batch {batch_id}; SHA-256 {batch['sha256']}"),
        )
    flash(f"Removed dividend batch {batch_id}. Its source metadata remains in the archive.", "success")
    return redirect(url_for("admin.index"), code=303)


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


@admin.route("/lesson/<slug>", methods=["GET","POST"])
def supplement(slug):
    from .lessons import BY_SLUG
    if slug not in BY_SLUG:
        abort(404)
    connection = get_db()
    if request.method == "POST":
        fields = [request.form.get(key, "").strip() for key in ("body", "question", "explanation")]
        with connection:
            if request.form.get("remove"):
                connection.execute("DELETE FROM study_notes WHERE slug=?", (slug,))
            elif all(0 < len(value) <= 3000 for value in fields):
                connection.execute("INSERT OR REPLACE INTO study_notes(slug,body,question,explanation) VALUES (?,?,?,?)",
                                   (slug, *fields))
            else:
                abort(400, "Complete all three fields with up to 3000 characters each.")
        return redirect(url_for("learn.lesson", slug=slug), code=303)
    return render_template("supplement.html", item=BY_SLUG[slug],
                           note=connection.execute("SELECT * FROM study_notes WHERE slug=?", (slug,)).fetchone())
