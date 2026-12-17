"""Price alerts, analytics, account statement and the paper-trading leaderboard."""

import os
import math
import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for

from .content import ASSETS, MARKET_STAGES, market_day
from .db import get_db
from .equity import equity_history
from .derivs import extra_equity
from .fees import total_cents
from .ledger import net_funding

pro = Blueprint("pro", __name__)
START = 1_000_000


def signed_in():
    return g.user is not None


def check_alerts(connection, user_id, stage):
    """Trigger active alerts the session price has crossed; return the triggered descriptions."""
    hit = []
    for row in connection.execute("SELECT * FROM price_alerts WHERE user_id = ? AND status = 'active'", (user_id,)).fetchall():
        asset = ASSETS[row["symbol"]]
        if not asset.listed(stage):
            continue
        price = asset.price(stage)
        if (row["direction"] == "above" and price >= row["price"]) or (row["direction"] == "below" and price <= row["price"]):
            connection.execute("UPDATE price_alerts SET status = 'triggered', triggered_stage = ? WHERE id = ?", (stage, row["id"]))
            hit.append(f"{row['symbol']} {row['direction']} ${row['price'] / 100:,.2f}")
    return hit


@pro.route("/alerts", methods=["GET", "POST"])
def alerts(proposal=None):
    if not signed_in():
        return redirect(url_for("login"))
    connection, user_id = get_db(), g.user["id"]
    if request.method == "POST":
        symbol, direction = (proposal or request.form).get("symbol", ""), (proposal or request.form).get("direction", "")
        raw = (proposal or request.form).get("price", "").strip()
        asset = ASSETS.get(symbol)
        try:
            price = int(Decimal(raw) * 100) if re.fullmatch(r"[0-9]{1,9}(\.[0-9]{1,2})?", raw) else 0
        except InvalidOperation:
            price = 0
        stage = g.user["stage"]
        if asset is None or not asset.listed(stage) or direction not in ("above", "below") or price < 1:
            flash("Choose a listed instrument, a direction and a valid price.", "error")
        elif (direction == "above" and asset.price(stage) >= price) or (direction == "below" and asset.price(stage) <= price):
            flash(f"{symbol} is already {direction} that price.", "error")
        else:
            with connection:
                connection.execute("INSERT INTO price_alerts (user_id, symbol, direction, price) VALUES (?, ?, ?, ?)",
                                   (user_id, symbol, direction, price))
            flash(f"Alert set: {symbol} {direction} ${price / 100:,.2f}.", "success")
        return redirect(url_for("pro.alerts"), code=303)
    rows = connection.execute("SELECT * FROM price_alerts WHERE user_id = ? ORDER BY status, id DESC", (user_id,)).fetchall()
    stage = g.user["stage"]
    return render_template("alerts.html", alerts=rows, email_ready=email_ready(),
                           settings=connection.execute("SELECT * FROM alert_delivery WHERE user_id=?", (user_id,)).fetchone(),
                           assets=[a for a in ASSETS.values() if a.listed(stage)],
                           stage=stage, stages=MARKET_STAGES)


@pro.post("/alerts/<int:alert_id>/delete")
def delete_alert(alert_id):
    if not signed_in():
        return redirect(url_for("login"))
    with get_db() as connection:
        connection.execute("DELETE FROM price_alerts WHERE id = ? AND user_id = ?", (alert_id, g.user["id"]))
    return redirect(url_for("pro.alerts"), code=303)


def performance(history):
    values = [row["cash"] + row["marked_holdings"] for row in history]
    peak, drawdown = 0, 0.0
    for v in values:
        peak = max(peak, v)
        if peak:
            drawdown = min(drawdown, (v - peak) / peak)
    returns = [(b - a) / a for a, b in zip(values, values[1:]) if a]
    mean = sum(returns) / len(returns) if returns else 0
    sd = math.sqrt(sum((r - mean) ** 2 for r in returns) / len(returns)) if len(returns) > 1 else 0
    return values, drawdown, (mean / sd if sd else 0.0)


def polyline(values, width=640, height=160):
    if len(values) < 2:
        return ""
    low, high = min(values), max(values)
    span = (high - low) or 1
    step = width / (len(values) - 1)
    return " ".join(f"{i * step:.1f},{height - 8 - (v - low) * (height - 16) / span:.1f}" for i, v in enumerate(values))


@pro.get("/analytics")
def analytics():
    if not signed_in():
        return redirect(url_for("login"))
    connection, user_id, stage = get_db(), g.user["id"], g.user["stage"]
    history = equity_history(connection, user_id)
    values, drawdown, sharpe = performance(history)
    allocation = defaultdict(int)
    for row in connection.execute("SELECT symbol, units FROM positions WHERE user_id = ?", (user_id,)):
        asset = ASSETS[row["symbol"]]
        allocation[asset.kind] += total_cents(asset.price(stage), row["units"])
    allocation["Cash"] += g.user["cash"]
    total = sum(allocation.values()) or 1
    sells = connection.execute(
        "SELECT t.symbol, SUM(m.proceeds - m.cost) AS pnl FROM spot_lot_matches m JOIN trades t ON t.id = m.sell_id "
        "WHERE t.user_id = ? GROUP BY t.id", (user_id,)).fetchall()
    wins = [r for r in sells if r["pnl"] > 0]
    statement = connection.execute(
        "SELECT j.created_at, j.kind, j.memo, t.symbol, t.side, e.amount FROM cash_journals j "
        "JOIN cash_entries e ON e.journal_id = j.id AND e.account = 'wallet' LEFT JOIN trades t ON t.id = j.trade_id "
        "WHERE j.user_id = ? AND j.posted = 1 ORDER BY j.id DESC LIMIT 25", (user_id,)).fetchall()
    equity = values[-1] if values else START
    basis = START + net_funding(connection, user_id)
    return render_template(
        "analytics.html", line=polyline(values), equity=equity, pnl=equity - basis, drawdown=drawdown, sharpe=sharpe,
        allocation=sorted(((k, v, 100 * v / total) for k, v in allocation.items() if v), key=lambda x: -x[1]),
        trades=len(sells), win_rate=(100 * len(wins) / len(sells)) if sells else None,
        best=max(sells, key=lambda r: r["pnl"], default=None), worst=min(sells, key=lambda r: r["pnl"], default=None),
        statement=statement, points=len(values),
    )


@pro.get("/leaderboard")
def leaderboard():
    if not signed_in():
        return redirect(url_for("login"))
    connection = get_db()
    rows = []
    for user in connection.execute("SELECT id, username, cash, stage, day FROM users WHERE archived = 0 AND id = ?", (g.user["id"],)).fetchall():
        with market_day(user["day"]):
            held = sum(total_cents(ASSETS[p["symbol"]].price(user["stage"]), p["units"]) for p in
                       connection.execute("SELECT symbol, units FROM positions WHERE user_id = ?", (user["id"],)))
            equity = user["cash"] + held + extra_equity(connection, user["id"], user["stage"])
        basis = START + net_funding(connection, user["id"])
        rows.append({"id": user["id"], "name": user["username"], "equity": equity, "ret": 100 * (equity - basis) / basis,
                     "stage": f"Day {user['day'] + 1} · {MARKET_STAGES[user['stage']]}" if user["day"] else MARKET_STAGES[user["stage"]]})
    rows.sort(key=lambda r: -r["equity"])
    return render_template("leaderboard.html", rows=rows[:25], me=g.user["id"], total=len(rows))


def email_ready():
    return all(os.environ.get("FINOS_SMTP_" + key) for key in ("HOST", "FROM", "TO"))


@pro.post("/alerts/delivery")
def delivery():
    if not signed_in():
        return redirect(url_for("login"))
    with get_db() as connection:
        connection.execute("INSERT OR REPLACE INTO alert_delivery(user_id,email_enabled,desktop) VALUES(?,?,?)",
                           (g.user["id"], email_ready() and "email" in request.form, "desktop" in request.form))
    flash("Alert preferences saved.", "success")
    return redirect(url_for("pro.alerts"), code=303)


def deliver_alerts(triggered):
    """Run only after commit so transport errors cannot roll back the market."""
    if not triggered:
        return
    settings = get_db().execute("SELECT * FROM alert_delivery WHERE user_id=?", (g.user["id"],)).fetchone()
    if not settings:
        return
    if settings["desktop"]:
        session["price_notice"] = ", ".join(triggered[:5])
    if not settings["email_enabled"] or not email_ready():
        return
    import smtplib
    import ssl
    from email.message import EmailMessage

    try:
        message = EmailMessage()
        message["Subject"] = "FinOS practice price alert"
        message["From"] = os.environ["FINOS_SMTP_FROM"]
        message["To"] = os.environ["FINOS_SMTP_TO"]
        message.set_content("Synthetic market only.\n" + "\n".join(triggered))
        with smtplib.SMTP(os.environ["FINOS_SMTP_HOST"], int(os.getenv("FINOS_SMTP_PORT", "587")), timeout=5) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if os.getenv("FINOS_SMTP_USER"):
                smtp.login(os.environ["FINOS_SMTP_USER"], os.getenv("FINOS_SMTP_PASSWORD", ""))
            smtp.send_message(message)
    except (OSError, ValueError, OverflowError, RuntimeError):
        flash("Market advanced. Email delivery failed. Check SMTP settings.", "error")
