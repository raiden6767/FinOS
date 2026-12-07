import os
import re
import secrets
import sqlite3
from functools import wraps
from pathlib import Path

from flask import (
    Flask, abort, flash, g, jsonify, redirect, render_template, request, session, url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from .catalog import register_cli, search_catalog
from .content import ASSETS, LESSONS, MARKET_STAGES
from .db import close_db, get_db as db, migrate
from .dividends import register_dividend_cli
from .fees import execution_fee
from .history import register_history_cli
from .inventory import allocate_sale, spot_costs
from .ledger import journal_cash, post_cash, register_ledger_cli
from .market_series import daily_bars
from .replay import replay
from .settlement import pending_cash, pending_units, release_due
from .watchlist import symbols as watched_symbols, watchlist

STARTING_CASH = 1_000_000
MAX_UNITS = 10_000_000


def total_cents(price, units):
    return (price * units + 500) // 1000


def parse_units(value):
    if not re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,3})?", value):
        raise ValueError("Enter a positive quantity with up to three decimal places.")
    whole, _, fraction = value.partition(".")
    units = int(whole) * 1000 + int(fraction.ljust(3, "0"))
    if not 0 < units <= MAX_UNITS:
        raise ValueError("Enter a quantity from 0.001 to 10,000.")
    return units


def create_app(config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("FINOS_SECRET_KEY") or secrets.token_hex(32),
        DATABASE=Path(app.instance_path) / "finos.sqlite3",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("FINOS_HTTPS") == "1",
        MAX_CONTENT_LENGTH=16_384,
        SPOT_FEE_BPS=10,
        SPOT_SCHEDULED_SETTLEMENT=True,
    )
    if config:
        app.config.update(config)
    fee_bps = app.config["SPOT_FEE_BPS"]
    if type(fee_bps) is not int or not 0 <= fee_bps <= 1000:
        raise ValueError("SPOT_FEE_BPS must be an integer between 0 and 1000.")
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)

    app.teardown_appcontext(close_db)
    with app.app_context():
        migrate(db())
    register_cli(app)
    register_history_cli(app)
    register_dividend_cli(app)
    app.register_blueprint(replay)
    app.register_blueprint(watchlist)
    register_ledger_cli(app)

    @app.before_request
    def load_user_and_check_csrf():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(32)
        if request.method == "POST":
            token = request.form.get("csrf", "")
            if not token.isascii() or not secrets.compare_digest(token, session["csrf"]):
                abort(400, "The form expired. Reload the page and try again.")
        user_id = session.get("user_id")
        g.user = db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone() if user_id else None

    @app.after_request
    def add_security_headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; base-uri 'none'; "
            "frame-ancestors 'none'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.template_filter("money")
    def money(cents):
        dollars, remainder = divmod(abs(cents), 100)
        sign = "−" if cents < 0 else ""
        return f"{sign}${dollars:,}.{remainder:02d}"

    @app.template_filter("quantity")
    def quantity(units):
        whole, fraction = divmod(units, 1000)
        return f"{whole:,}.{fraction:03d}".rstrip("0").rstrip(".")

    def signed_in(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("login"))
            return view(*args, **kwargs)
        return wrapped

    @app.get("/")
    def home():
        if g.user:
            return redirect(url_for("portfolio"))
        featured = ASSETS["AAPL"]
        return render_template("home.html", assets=ASSETS.values(), featured=featured,
                               bars=daily_bars(featured, 0))

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if request.method == "POST":
            username = request.form.get("username", "").strip().lower()
            password = request.form.get("password", "")
            if not re.fullmatch("[a-z0-9_]{3,24}", username) or not 10 <= len(password) <= 128:
                return render_template("auth.html", register=True,
                                       error="Use 3–24 letters, numbers or underscores and a 10–128 character password."), 400
            password_hash = generate_password_hash(password)
            connection = db()
            try:
                with connection:
                    user_id = connection.execute(
                        "INSERT INTO users (username, password_hash, cash) VALUES (?, ?, ?)",
                        (username, password_hash, STARTING_CASH),
                    ).lastrowid
                    post_cash(connection, user_id, STARTING_CASH)
            except sqlite3.IntegrityError:
                return render_template("auth.html", register=True,
                                       error="That username is already taken."), 409
            session.clear()
            session["user_id"] = user_id
            return redirect(url_for("lesson", slug="first-trade"), code=303)
        return render_template("auth.html", register=True)

    dummy_hash = generate_password_hash(secrets.token_hex())

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            user = db().execute("SELECT * FROM users WHERE username = ?",
                                (request.form.get("username", "").strip().lower(),)).fetchone()
            password = request.form.get("password", "")
            password_hash = user["password_hash"] if user else dummy_hash
            if len(password) <= 128 and check_password_hash(password_hash, password) and user:
                session.clear()
                session["user_id"] = user["id"]
                return redirect(url_for("portfolio"), code=303)
            return render_template("auth.html", register=False,
                                   error="Check your username and password and try again."), 401
        return render_template("auth.html", register=False)

    @app.post("/logout")
    @signed_in
    def logout():
        session.clear()
        return redirect(url_for("home"), code=303)

    @app.get("/markets")
    @signed_in
    def markets():
        query = request.args.get("q", "").strip()[:80]
        kind = request.args.get("kind", "")
        watching = request.args.get("view") == "watchlist"
        sort = request.args.get("sort", "")
        watched = watched_symbols(db(), g.user["id"])
        universe = [ASSETS[symbol] for symbol in watched if symbol in ASSETS] if watching else ASSETS.values()
        selected = [
            asset for asset in universe
            if (not kind or kind == asset.kind)
            and query.casefold() in f"{asset.symbol} {asset.name}".casefold()
        ]
        stage = g.user["stage"]
        changes = {
            asset.symbol: 100 * (asset.price(stage) - asset.price(stage - 1)) / asset.price(stage - 1)
            for asset in selected if stage
        }
        if not watching and sort in ("gainers", "losers"):
            direction = -1 if sort == "gainers" else 1
            selected.sort(key=lambda asset: (direction * changes.get(asset.symbol, 0), asset.symbol))
        return render_template("markets.html", assets=selected, query=query, kind=kind, sort=sort,
                               stage=MARKET_STAGES[stage], changes=changes, watching=watching, watched=watched)

    def catalog_params():
        query = request.args.get("q", "").strip()[:80]
        asset_class = request.args.get("class", "")
        raw_cursor = request.args.get("cursor", "0")
        if asset_class not in ("", "equity", "etf", "crypto") or not re.fullmatch("[0-9]{1,18}", raw_cursor):
            raise ValueError("Invalid asset class or cursor.")
        return query, asset_class, int(raw_cursor)

    @app.get("/api/instruments")
    def instrument_api():
        request_id = secrets.token_hex(8)
        if g.user is None:
            return jsonify(request_id=request_id, error={"code": "auth_required", "message": "Sign in."}), 401
        try:
            rows, next_cursor = search_catalog(db(), *catalog_params())
        except ValueError as error:
            return jsonify(request_id=request_id, error={"code": "invalid_query", "message": str(error)}), 400
        return jsonify(request_id=request_id, data=[dict(row) for row in rows], next_cursor=next_cursor)

    @app.get("/catalog")
    @signed_in
    def catalog():
        try:
            query, asset_class, cursor = catalog_params()
        except ValueError as error:
            abort(400, str(error))
        rows, next_cursor = search_catalog(db(), query, asset_class, cursor)
        return render_template("catalog.html", instruments=rows, next_cursor=next_cursor,
                               query=query, asset_class=asset_class, cursor=cursor)

    @app.get("/api/market/<symbol>/candles")
    def candle_api(symbol):
        request_id = secrets.token_hex(8)
        if g.user is None:
            return jsonify(request_id=request_id, error={"code": "auth_required", "message": "Sign in."}), 401
        asset = ASSETS.get(symbol)
        if asset is None:
            return jsonify(request_id=request_id, error={"code": "unknown_instrument", "message": "Instrument not found."}), 404
        if request.args.get("tf", "1D") != "1D":
            return jsonify(request_id=request_id, error={"code": "unsupported_timeframe", "message": "Available timeframe: 1D."}), 400
        bars = daily_bars(asset, g.user["stage"])
        return jsonify(request_id=request_id, data=bars, mode="synthetic", timeframe="1D",
                       as_of=bars[-1]["date"], currency="USD", price_units="cents")

    @app.get("/markets/<symbol>")
    @signed_in
    def ticket(symbol):
        asset = ASSETS.get(symbol)
        if asset is None:
            abort(404)
        connection = db()
        user_id = g.user["id"]
        with connection:
            connection.execute("BEGIN")
            wallet = connection.execute("SELECT cash, stage, session_closed FROM users WHERE id = ?", (user_id,)).fetchone()
            position = connection.execute("SELECT units FROM positions WHERE user_id = ? AND symbol = ?",
                                          (user_id, symbol)).fetchone()
            held = position["units"] if position else 0
            available = wallet["cash"] - pending_cash(connection, user_id)
            sellable = held - pending_units(connection, user_id, symbol)
            watched = symbol in watched_symbols(connection, user_id)
        stage = wallet["stage"]
        bars = daily_bars(asset, stage)
        return render_template(
            "ticket.html", asset=asset, price=asset.price(stage),
            holding=held, sellable=sellable, available=available, stage=stage, closed=wallet["session_closed"],
            delayed=app.config["SPOT_SCHEDULED_SETTLEMENT"] and asset.kind != "Crypto",
            order_id=secrets.token_hex(16), bars=bars, stage_name=MARKET_STAGES[stage], fee_bps=fee_bps,
            watched=watched,
        )

    @app.post("/markets/<symbol>")
    @signed_in
    def trade(symbol):
        asset = ASSETS.get(symbol)
        if asset is None:
            abort(404)
        side = request.form.get("side")
        order_id = request.form.get("order_id", "")
        if side not in ("buy", "sell") or not re.fullmatch("[0-9a-f]{32}", order_id):
            abort(400, "Invalid order. Open the trade form and try again.")
        user_id = g.user["id"]
        connection = db()
        try:
            units = parse_units(request.form.get("units", "").strip())
            with connection:
                # Serialize cash and position checks across tabs and requests.
                connection.execute("BEGIN IMMEDIATE")
                if connection.execute("SELECT 1 FROM trades WHERE user_id = ? AND order_id = ?",
                                      (user_id, order_id)).fetchone():
                    flash("That order was already filled.", "success")
                    return redirect(url_for("portfolio"), code=303)
                wallet = connection.execute("SELECT cash, stage, session_closed FROM users WHERE id = ?", (user_id,)).fetchone()
                if wallet["session_closed"]:
                    raise ValueError("Trading has closed for this synthetic session.")
                if request.form.get("stage") != str(wallet["stage"]):
                    raise ValueError("The practice market moved. Review the new quote and try again.")
                price = asset.price(wallet["stage"])
                total = total_cents(price, units)
                fee = execution_fee(total, fee_bps)
                if total == 0:
                    raise ValueError("The order total must be at least one cent.")
                position = connection.execute(
                    "SELECT units FROM positions WHERE user_id = ? AND symbol = ?", (user_id, symbol),
                ).fetchone()
                held = position["units"] if position else 0
                if side == "buy":
                    if wallet["cash"] - pending_cash(connection, user_id) < total + fee:
                        raise ValueError("Your wallet cannot cover this order. Try a smaller quantity.")
                    held += units
                    cash_delta = -total - fee
                else:
                    if held < units:
                        raise ValueError("You can only sell units you own.")
                    if held - pending_units(connection, user_id, symbol) < units:
                        raise ValueError("Some units have not settled. Advance the session before selling them.")
                    held -= units
                    cash_delta = total - fee

                connection.execute("UPDATE users SET cash = cash + ? WHERE id = ?", (cash_delta, user_id))
                if held:
                    connection.execute(
                        "INSERT INTO positions VALUES (?, ?, ?) "
                        "ON CONFLICT(user_id, symbol) DO UPDATE SET units = excluded.units",
                        (user_id, symbol, held),
                    )
                else:
                    connection.execute("DELETE FROM positions WHERE user_id = ? AND symbol = ?", (user_id, symbol))
                trade_id = connection.execute(
                    "INSERT INTO trades (user_id, order_id, symbol, side, units, price, total, fee) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (user_id, order_id, symbol, side, units, price, total, fee),
                ).lastrowid
                post_cash(connection, user_id, cash_delta, trade_id)
                if side == "sell":
                    allocate_sale(connection, trade_id, user_id, symbol, units, cash_delta)
                if app.config["SPOT_SCHEDULED_SETTLEMENT"] and asset.kind != "Crypto":
                    connection.execute("INSERT INTO spot_settlements VALUES (?, ?)", (trade_id, wallet["stage"] + 1))
        except ValueError as error:
            flash(str(error), "error")
            return redirect(url_for("ticket", symbol=symbol), code=303)
        flash(f"{side.capitalize()} filled for {quantity(units)} {symbol} at {money(price)} per unit.", "success")
        return redirect(url_for("portfolio"), code=303)

    @app.get("/fills/<int:fill_id>")
    @signed_in
    def fill_receipt(fill_id):
        connection = db()
        fill = connection.execute("SELECT * FROM trades WHERE id = ? AND user_id = ?",
                                  (fill_id, g.user["id"])).fetchone()
        if fill is None:
            abort(404)
        journal = connection.execute(
            "SELECT j.id, e.amount FROM cash_journals j JOIN cash_entries e ON e.journal_id = j.id "
            "WHERE j.trade_id = ? AND j.user_id = ? AND j.posted = 1 AND e.account = 'wallet'",
            (fill_id, g.user["id"]),
        ).fetchone()
        allocations = connection.execute(
            "SELECT m.*, b.executed_at FROM spot_lot_matches m JOIN trades b ON b.id = m.buy_id "
            "WHERE m.sell_id = ? AND b.user_id = ? ORDER BY m.buy_id", (fill_id, g.user["id"]),
        ).fetchall()
        settlement = connection.execute(
            "SELECT s.due_session, r.released_session FROM spot_settlements s "
            "LEFT JOIN spot_settlement_releases r USING (trade_id) WHERE s.trade_id = ?", (fill_id,),
        ).fetchone()
        return render_template("fill.html", fill=fill, journal=journal, allocations=allocations,
                               settlement=settlement, stages=MARKET_STAGES)

    @app.get("/portfolio")
    @signed_in
    def portfolio():
        connection = db()
        user_id = g.user["id"]
        # One snapshot keeps the wallet, positions, and ledger in sync on screen.
        with connection:
            connection.execute("BEGIN")
            wallet = connection.execute("SELECT cash, stage, session_closed FROM users WHERE id = ?", (user_id,)).fetchone()
            if journal_cash(connection, user_id) != wallet["cash"]:
                abort(500, "The cash ledger could not be reconciled.")
            positions = connection.execute(
                "SELECT symbol, units FROM positions WHERE user_id = ? ORDER BY symbol", (user_id,),
            ).fetchall()
            trades = connection.execute(
                "SELECT t.*, (SELECT SUM(m.proceeds - m.cost) FROM spot_lot_matches m "
                "WHERE m.sell_id = t.id) AS realized FROM trades t WHERE t.user_id = ? ORDER BY t.id DESC LIMIT 20",
                (user_id,),
            ).fetchall()
            trade_count = connection.execute(
                "SELECT COUNT(*) FROM trades WHERE user_id = ?", (user_id,),
            ).fetchone()[0]
            costs = spot_costs(connection, user_id)
            unsettled_cash = pending_cash(connection, user_id)
            realized = connection.execute(
                "SELECT COALESCE(SUM(m.proceeds - m.cost), 0) FROM spot_lot_matches m "
                "JOIN trades t ON t.id = m.sell_id WHERE t.user_id = ?", (user_id,),
            ).fetchone()[0]
        holdings = [
            (ASSETS[row["symbol"]], row["units"],
             total_cents(ASSETS[row["symbol"]].price(wallet["stage"]), row["units"]),
             costs[row["symbol"]])
            for row in positions
        ]
        holdings_total = sum(value for _, _, value, _ in holdings)
        unrealized = sum(value - cost for _, _, value, cost in holdings)
        equity = wallet["cash"] + holdings_total
        largest_holding = max(holdings, key=lambda holding: holding[2], default=None)
        return render_template(
            "portfolio.html", wallet=wallet, holdings=holdings, holdings_total=holdings_total,
            equity=equity, change=equity - STARTING_CASH, trades=trades, stages=MARKET_STAGES,
            realized=realized, unrealized=unrealized,
            unsettled_cash=unsettled_cash,
            trade_count=trade_count, return_pct=(equity - STARTING_CASH) / STARTING_CASH,
            largest_symbol=largest_holding[0].symbol if largest_holding else None,
            largest_weight=largest_holding[2] / equity if largest_holding else 0,
        )

    @app.post("/portfolio/advance")
    @signed_in
    def advance():
        stage = request.form.get("stage", "")
        if stage not in {str(index) for index in range(len(MARKET_STAGES) - 1)}:
            abort(400, "Choose the next practice market stage from your portfolio.")
        connection = db()
        with connection:
            moved = connection.execute(
                "UPDATE users SET stage = stage + 1 WHERE id = ? AND stage = ?",
                (g.user["id"], int(stage)),
            ).rowcount
            if moved:
                release_due(connection, g.user["id"], int(stage) + 1)
        if moved:
            flash("The market moved. Compare your cash and holdings below.", "success")
        return redirect(url_for("portfolio"), code=303)

    @app.post("/portfolio/close-session")
    @signed_in
    def close_session():
        connection = db()
        with connection:
            closed = connection.execute(
                "UPDATE users SET session_closed = 1 WHERE id = ? AND stage = ? AND session_closed = 0",
                (g.user["id"], len(MARKET_STAGES) - 1),
            ).rowcount
            if closed:
                release_due(connection, g.user["id"], len(MARKET_STAGES))
                flash("Synthetic trading closed and all pending deliveries settled.", "success")
        return redirect(url_for("portfolio"), code=303)

    @app.get("/learn")
    @signed_in
    def learn():
        completed = {row["lesson"] for row in db().execute(
            "SELECT lesson FROM learned WHERE user_id = ?", (g.user["id"],),
        )}
        if "first-trade" in completed and not first_buy():
            completed.remove("first-trade")
        return render_template("learn.html", lessons=LESSONS, completed=completed)

    def first_buy():
        return db().execute(
            "SELECT symbol, units, total FROM trades WHERE user_id = ? AND side = 'buy' ORDER BY id LIMIT 1",
            (g.user["id"],),
        ).fetchone()

    @app.route("/learn/<slug>", methods=["GET", "POST"])
    @signed_in
    def lesson(slug):
        item = LESSONS.get(slug)
        if item is None:
            abort(404)
        connection = db()
        user_id = g.user["id"]
        guided = slug == "first-trade"
        fill = first_buy() if guided else None
        if request.method == "POST":
            answer = request.form.get("answer")
            if answer not in {str(index) for index in range(len(item.choices))}:
                abort(400, "Choose one answer before submitting.")
            if int(answer) == item.correct:
                with connection:
                    connection.execute("INSERT OR IGNORE INTO learned VALUES (?, ?)", (user_id, slug))
                flash(item.explanation, "success")
            else:
                flash("Try again. " + item.explanation, "error")
            return redirect(url_for("lesson", slug=slug), code=303)
        complete = connection.execute("SELECT 1 FROM learned WHERE user_id = ? AND lesson = ?",
                                      (user_id, slug)).fetchone()
        return render_template("lesson.html", lesson=item, quiz_passed=complete, guided=guided,
                               fill=fill, complete=complete and (not guided or fill))

    return app
