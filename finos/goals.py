"""Goals: badges worked out live from what you have done. Nothing extra is stored."""

from flask import Blueprint, g, redirect, render_template, url_for

from .content import ASSETS
from .db import get_db

goals = Blueprint("goals", __name__, url_prefix="/goals")


def count(connection, sql, uid):
    return connection.execute(sql, (uid,)).fetchone()[0]


def evaluate(connection, user):
    uid = user["id"]
    classes = {ASSETS[r["symbol"]].kind for r in connection.execute("SELECT symbol FROM positions WHERE user_id = ?", (uid,))}
    equity = connection.execute("SELECT cash + marked_holdings FROM spot_equity_snapshots WHERE user_id = ? ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
    peak = connection.execute("SELECT MAX(cash + marked_holdings) FROM spot_equity_snapshots WHERE user_id = ?", (uid,)).fetchone()[0] or 0
    limits = count(connection, "SELECT COUNT(*) FROM spot_limits WHERE user_id = ?", uid)
    passed = count(connection, "SELECT COUNT(*) FROM lesson_progress WHERE user_id = ? AND best * 100 >= total * 70", uid)
    drawdown = 100 * (peak - equity[0]) / peak if equity and peak else 0
    items = [
        ("First trade", "Place your first practice order.", count(connection, "SELECT COUNT(*) FROM trades WHERE user_id = ?", uid) > 0, "orders"),
        ("Patient buyer", "Place a limit or stop order instead of a market order.", limits > 0, "orders"),
        ("Diversified", "Hold at least three different asset classes at once.", len(classes) >= 3, "diversification"),
        ("In the black", "Be ahead of your opening value after at least one trade.", bool(equity and equity[0] > 1_000_000 and count(connection, "SELECT COUNT(*) FROM trades WHERE user_id = ?", uid)), "pnl"),
        ("Steady hands", "Keep your biggest drop from peak under 10% after trading.", bool(equity and drawdown < 10 and count(connection, "SELECT COUNT(*) FROM trades WHERE user_id = ?", uid)), "risk"),
        ("Options trader", "Open an option or a spread.",
         count(connection, "SELECT COUNT(*) FROM option_positions WHERE user_id = ?", uid)
         + count(connection, "SELECT COUNT(*) FROM option_spreads WHERE user_id = ?", uid) > 0, "options"),
        ("Short seller", "Open a short position.", count(connection, "SELECT COUNT(*) FROM short_positions WHERE user_id = ?", uid) > 0, "shorts"),
        ("IPO investor", "Subscribe to an IPO.", count(connection, "SELECT COUNT(*) FROM ipo_subscriptions WHERE user_id = ?", uid) > 0, "ipos"),
        ("Alert setter", "Set a price alert.", count(connection, "SELECT COUNT(*) FROM price_alerts WHERE user_id = ?", uid) > 0, "alerts"),
        ("Reflective", "Write a trading journal entry.", count(connection, "SELECT COUNT(*) FROM trading_journal WHERE user_id = ?", uid) > 0, "journal"),
        ("Researcher", "Run a historical backtest.", count(connection, "SELECT COUNT(*) FROM backtest_runs WHERE user_id = ?", uid) > 0, "backtests"),
        ("Scholar", "Pass five lessons.", passed >= 5, None),
        ("Graduate", "Pass every lesson.", False, None),  # filled in by the view
    ]
    return items, passed


@goals.get("/")
def index():
    if g.user is None:
        return redirect(url_for("login"))
    from .lessons import LESSONS  # noqa: PLC0415
    items, passed = evaluate(get_db(), g.user)
    items[-1] = (*items[-1][:2], passed >= len(LESSONS), None)
    return render_template("goals.html", items=items, done=sum(1 for i in items if i[2]))
