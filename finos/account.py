"""Account settings, recovery codes, password change, data export and account deletion."""

import json
import secrets

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from . import tutor
from .vault import reveal, seal
from .db import get_db

account = Blueprint("account", __name__)
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def new_recovery_code(connection, user_id):
    """Store a hashed one-time recovery code and return it to show once."""
    code = "-".join("".join(secrets.choice(ALPHABET) for _ in range(4)) for _ in range(3))
    connection.execute("UPDATE users SET recovery_hash = ? WHERE id = ?", (generate_password_hash(code), user_id))
    return code


@account.before_request
def require_account():
    if request.endpoint != "account.forgot" and g.user is None:
        return redirect(url_for("login"))


@account.route("/settings", methods=["GET", "POST"])
def settings():
    connection, user = get_db(), g.user
    if request.method == "POST":
        action = request.form.get("action")
        if action == "ai_check":
            try:
                flash(tutor.check_connection(), "success")
            except tutor.TutorUnavailable as error:
                flash(error.reason or "Save a valid tutor configuration first.", "error")
            return redirect(url_for("account.settings"), code=303)
        if action in ("ai", "ai_remove", "ai_clear_key"):
            if action == "ai":
                key, base, model = (request.form.get(k, "").strip()[:300] for k in ("tutor_key", "tutor_base_url", "tutor_model"))
                if model.lower().startswith("deepseek-") and not base:
                    flash("Enter https://api.deepseek.com as the DeepSeek base URL and supply its API key.", "error")
                    return redirect(url_for("account.settings"), code=303)
                key = key or (reveal(user) if base == user["tutor_base_url"] else "")  # blank keeps the saved key only for the same server
                coach_on = 1 if request.form.get("coach") else 0
                if key is None or ((key or base) and tutor.build(base, model, key) is None):
                    flash("Enter a valid API key, or an HTTPS base URL (http only for localhost) with a model name.", "error")
                    return redirect(url_for("account.settings"), code=303)
                with connection:
                    connection.execute("UPDATE users SET tutor_key = ?, key_protected=1, tutor_base_url = ?, tutor_model = ?, tutor_coach = ? WHERE id = ?",
                                       (seal(user["id"], key), base, model, coach_on, user["id"]))
                flash("AI tutor settings saved.", "success")
            elif action == "ai_clear_key":
                with connection:
                    connection.execute("UPDATE users SET tutor_key = '' WHERE id = ?", (user["id"],))
                flash("Saved key removed. Your server and model settings are kept.", "success")
            else:
                with connection:
                    connection.execute("UPDATE users SET tutor_key = '', tutor_base_url = '', tutor_model = '', tutor_coach = 0 WHERE id = ?", (user["id"],))
                flash("AI tutor key removed.", "success")
            return redirect(url_for("account.settings"), code=303)
        if not check_password_hash(user["password_hash"], request.form.get("password", "")[:128]):
            flash("Your current password was not right.", "error")
            return redirect(url_for("account.settings"), code=303)
        if action == "password":
            new = request.form.get("new_password", "")
            if not 6 <= len(new) <= 128:
                flash("Use a new password of 6 to 128 characters.", "error")
                return redirect(url_for("account.settings"), code=303)
            with connection:
                connection.execute("UPDATE users SET password_hash = ? WHERE id = ?", (generate_password_hash(new), user["id"]))
            flash("Password changed.", "success")
        elif action == "recovery":
            with connection:
                code = new_recovery_code(connection, user["id"])
            flash(f"Your new recovery code is {code}. Save it now; it is only shown once and replaces the old one.", "success")
        elif action == "delete":
            if request.form.get("confirm", "").strip().upper() != "DELETE":
                flash("Type DELETE to confirm.", "error")
                return redirect(url_for("account.settings"), code=303)
            with connection:
                connection.execute("UPDATE users SET username = ?, archived = 1, recovery_hash = NULL, tutor_key = '' WHERE id = ?",
                                   (f"~{user['id']}~{user['username']}", user["id"]))
            session.clear()
            flash("Your account was closed and removed from the leaderboard.", "success")
            return redirect(url_for("home"), code=303)
        return redirect(url_for("account.settings"), code=303)
    own = bool(user["tutor_key"] or user["tutor_base_url"])
    return render_template("settings.html", has_code=bool(user["recovery_hash"]), ai_own=own, ai_hint=bool(user["tutor_key"]),
                           ai_base=user["tutor_base_url"], ai_model=user["tutor_model"], coach_on=bool(user["tutor_coach"]))


@account.get("/settings/export.json")
def export_all():
    connection, uid = get_db(), g.user["id"]
    rows = lambda sql: [dict(r) for r in connection.execute(sql, (uid,))]  # noqa: E731
    academy = connection.execute("SELECT payload FROM academy_state WHERE user_id=?", (uid,)).fetchone()
    data = {"username": g.user["username"], "cash_cents": g.user["cash"], "stage": g.user["stage"],
            "academy": json.loads(academy[0]) if academy else {},
            "positions": rows("SELECT symbol, units FROM positions WHERE user_id = ?"),
            "trades": rows("SELECT executed_at, side, symbol, units, price, total, fee FROM trades WHERE user_id = ? ORDER BY id"),
            "shorts": rows("SELECT symbol, units, entry_price, collateral FROM short_positions WHERE user_id = ?"),
            "options": rows("SELECT underlying, kind, strike, expiry_stage, contracts FROM option_positions WHERE user_id = ?"),
            "alerts": rows("SELECT * FROM price_alerts WHERE user_id = ?"),
            "journal": rows("SELECT title, thesis, intended_risk, exit_plan, notes, review, tags FROM trading_journal WHERE user_id = ?"),
            "lessons": rows("SELECT slug, best, total, attempts FROM lesson_progress WHERE user_id = ?"),
            "skills": rows("SELECT activity, attempts, mastered FROM skill_progress WHERE user_id = ? ORDER BY activity"),
            "practice_scores": rows("SELECT day,kind,topic,score,total FROM proficiency WHERE user_id=? ORDER BY id"),
            "stress_scenarios": rows("SELECT created,capital,allocation,shock,inflation,decisions FROM stress_sessions WHERE user_id=? ORDER BY id"),
            "spaced_review": rows("SELECT question, due_on, streak, attempts FROM review_cards WHERE user_id = ?"),
            "classroom_submissions": [
                {"id": row["id"], "submitted_at_utc": row["submitted_at"], **json.loads(row["details"])}
                for row in rows("SELECT id, submitted_at, details FROM classroom_submissions WHERE user_id = ?")
            ]}
    return app_response(json.dumps(data, indent=2, default=str))


def app_response(body):
    from flask import Response  # noqa: PLC0415
    return Response(body, mimetype="application/json", headers={"Content-Disposition": "attachment; filename=finos-data.json"})


@account.route("/forgot", methods=["GET", "POST"])
def forgot():
    if request.method == "POST":
        connection = get_db()
        username = request.form.get("username", "").strip().lower()
        user = connection.execute("SELECT * FROM users WHERE username = ? AND archived = 0", (username,)).fetchone() if username else None
        new = request.form.get("new_password", "")
        ok = bool(user and user["recovery_hash"] and 6 <= len(new) <= 128
                  and check_password_hash(user["recovery_hash"], request.form.get("code", "").strip().upper()))
        if not ok:
            flash("That username, recovery code and new password did not work. Codes look like ABCD-EFGH-JKMN.", "error")
            return redirect(url_for("account.forgot"), code=303)
        with connection:
            connection.execute("UPDATE users SET password_hash = ? WHERE id = ?", (generate_password_hash(new), user["id"]))
            code = new_recovery_code(connection, user["id"])
        session.clear()
        session["user_id"] = user["id"]
        flash(f"Password reset. Your new recovery code is {code}. Save it now; it is only shown once.", "success")
        return redirect(url_for("markets"), code=303)
    return render_template("forgot.html")
