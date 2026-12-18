"""Owner-scoped trading notes with optional immutable spot fill references."""

import base64
import re

from flask import Response
from PIL import Image
from . import attachments, tutor

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from .db import get_db

journal = Blueprint("journal", __name__, url_prefix="/journal")

FIELDS = {
    "title": ("Title", 100),
    "thesis": ("Trade thesis", 1500),
    "intended_risk": ("Intended risk", 750),
    "exit_plan": ("Exit plan", 750),
    "notes": ("Notes", 3000),
    "review": ("Post-trade review", 3000),
    "tags": ("Tags", 150),
}
PAGE_SIZE = 25
MAX_ID = 2**63 - 1


@journal.before_request
def require_account():
    if g.user is None:
        return redirect(url_for("login"))


def parse_id(raw):
    if not re.fullmatch(r"[0-9]{1,19}", raw):
        abort(400, "Invalid record number.")
    value = int(raw)
    if not 1 <= value <= MAX_ID:
        abort(400, "Invalid record number.")
    return value


def account_fill(fill_id):
    fill = get_db().execute(
        "SELECT id, symbol, side, executed_at FROM trades WHERE id = ? AND user_id = ?",
        (parse_id(str(fill_id)), g.user["id"]),
    ).fetchone()
    if fill is None:
        abort(404)
    return fill


def entry_for(entry_id):
    if entry_id > MAX_ID:
        abort(404)
    entry = get_db().execute(
        "SELECT * FROM trading_journal WHERE id = ? AND user_id = ?", (entry_id, g.user["id"]),
    ).fetchone()
    if entry is None:
        abort(404)
    return entry


def tag_name(raw):
    tag = raw.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9 -]{0,23}", tag):
        raise ValueError("Tags must contain 1–24 letters, numbers, spaces or hyphens.")
    return tag


@journal.get("/")
def index():
    before = request.args.get("before", "")
    tag = request.args.get("tag", "")
    try:
        tag = tag_name(tag) if tag else ""
    except ValueError as error:
        abort(400, str(error))
    rows = get_db().execute(
        "SELECT id, title, tags, changed_at FROM trading_journal "
        "WHERE user_id = ? AND id <= ? AND (? = '' OR instr(',' || tags || ',', ',' || ? || ',') > 0) "
        "ORDER BY id DESC LIMIT ?",
        (g.user["id"], parse_id(before) - 1 if before else MAX_ID, tag, tag, PAGE_SIZE + 1),
    ).fetchall()
    cursor = rows[PAGE_SIZE - 1]["id"] if len(rows) > PAGE_SIZE else None
    return render_template("journal.html", entries=rows[:PAGE_SIZE], cursor=cursor, tag=tag)


@journal.get("/<int:entry_id>/screenshot")
def screenshot(entry_id):
    entry_for(entry_id)
    row = get_db().execute("SELECT image FROM journal_images WHERE entry_id=?", (entry_id,)).fetchone()
    if not row:
        abort(404)
    return Response(row[0], mimetype="image/jpeg", headers={"Cache-Control": "private, no-store"})


def editor(entry=None):
    values = dict(entry) if entry else {}
    fill_id = request.args.get("fill", "") if not entry else entry["trade_id"]
    fill = account_fill(fill_id) if fill_id else None
    error = None
    if request.method == "POST":
        values.update({field: request.form.get(field, "").strip()[:limit + 1]
                       for field, (_, limit) in FIELDS.items()})
        if entry:
            values["version"] = parse_id(request.form.get("version", ""))
        try:
            for field, (label, limit) in FIELDS.items():
                if len(values[field]) > limit:
                    raise ValueError(f"{label} is limited to {limit} characters.")
            if not values["title"]:
                raise ValueError("Enter a title.")
            upload = request.files.get("screenshot")
            image = None
            if upload:
                raw = upload.read(4194305)
                if len(raw) > 4194304:
                    raise ValueError("Choose a screenshot up to 4 MiB.")
                try:
                    image = base64.b64decode(attachments.image_url(raw).split(",", 1)[1])
                except (OSError, ValueError, SyntaxError, Image.DecompressionBombError, tutor.TutorUnavailable):
                    raise ValueError("Choose a valid PNG or JPEG up to 12 megapixels.") from None
            tags = list(dict.fromkeys(tag_name(tag) for tag in values["tags"].split(",") if tag.strip()))
            if len(tags) > 8:
                raise ValueError("Use no more than eight tags.")
            values["tags"] = ",".join(tags)
        except ValueError as exc:
            error = str(exc)
        else:
            connection = get_db()
            inputs = tuple(values[field] for field in FIELDS)
            with connection:
                if entry:
                    version = values["version"]
                    saved = connection.execute(
                        "UPDATE trading_journal SET title = ?, thesis = ?, intended_risk = ?, exit_plan = ?, notes = ?, "
                        "review = ?, tags = ?, version = version + 1, changed_at = CURRENT_TIMESTAMP "
                        "WHERE id = ? AND user_id = ? AND version = ?",
                        (*inputs, entry["id"], g.user["id"], version),
                    )
                    if not saved.rowcount:
                        abort(409, "This entry changed in another tab. Reload it before saving.")
                    entry_id = entry["id"]
                else:
                    saved = connection.execute(
                        "INSERT INTO trading_journal (title, thesis, intended_risk, exit_plan, notes, review, tags, "
                        "user_id, trade_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (*inputs, g.user["id"], fill["id"] if fill else None),
                    )
                    entry_id = saved.lastrowid
                if image:
                    connection.execute("INSERT OR REPLACE INTO journal_images VALUES (?,?)", (entry_id, image))
                elif request.form.get("remove_image"):
                    connection.execute("DELETE FROM journal_images WHERE entry_id=?", (entry_id,))
            flash("Journal entry saved.", "success")
            return redirect(url_for("journal.edit", entry_id=entry_id), code=303)
    return render_template("journal.html", fields=FIELDS, values=values, fill=fill,
                           entry=entry, has_image=entry and get_db().execute("SELECT 1 FROM journal_images WHERE entry_id=?", (entry["id"],)).fetchone(), error=error), 422 if error else 200


@journal.route("/new", methods=["GET", "POST"])
def create():
    return editor()


@journal.route("/<int:entry_id>", methods=["GET", "POST"])
def edit(entry_id):
    return editor(entry_for(entry_id))


@journal.post("/<int:entry_id>/delete")
def delete(entry_id):
    entry = entry_for(entry_id)
    if request.form.get("confirm") != "yes":
        abort(400, "Confirm deletion before submitting.")
    version = parse_id(request.form.get("version", ""))
    connection = get_db()
    with connection:
        removed = connection.execute(
            "DELETE FROM trading_journal WHERE id = ? AND user_id = ? AND version = ?",
            (entry["id"], g.user["id"], version),
        )
        if not removed.rowcount:
            abort(409, "This entry changed in another tab. Reload it before deleting.")
    flash("Journal entry deleted.", "success")
    return redirect(url_for("journal.index"), code=303)
