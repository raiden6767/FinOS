import os
from datetime import timedelta
import re
import secrets
import threading
import time
import sqlite3
from functools import wraps
from pathlib import Path

from flask import (
    Flask, abort, flash, g, jsonify, redirect, render_template, request, session, url_for,
)
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash

from .activity import record_activity
from .admin import admin, register_admin_cli
from .backup import register_backup_cli
from .book import affordable_units, book_levels, execute_depth_order
from .catalog import MAX_BYTES as IMPORT_MAX_BYTES, register_cli, search_catalog
from .content import ASSETS, REGIONS, MARKET_STAGES, set_market_day
from .db import close_db, get_db as db, migrate
from .dividends import register_dividend_cli
from .equity import equity_history, mark_equity
from .history import cents, register_history_cli
from .indicators import METRICS, OVERLAYS, calculate
from .inventory import spot_costs
from .ledger import journal_cash, net_funding, post_cash, register_ledger_cli
from .market_series import INTERVALS, chart_bars, daily_bars, live_price, session_change
from .advanced import activate_brackets, advanced, extras
from .derivs import derivs, extra_equity, risk_summary, settle_derivatives
from .insights import insights
from .pro import check_alerts, deliver_alerts, pro
from .ipo import allocate_ipos, ipo
from .help import BASICS, page_info
from .account import account, new_recovery_code
from .goals import goals
from .journal import journal
from .learn import learn
from .lessons import LESSONS
from . import tutor
from .ai_context import fill_details, learner_context, trade_alternative
from .coach import coach
from .labs import labs
from .replay import replay
from .reports import reports
from .settlement import pending_cash, release_due
from .sign_in import reserve_attempt
from .spot import (
    available_cash, execute_fill, held_units, match_spot_orders, reserved_cash, sellable_units,
    submit_order, total_cents, wallet as spot_wallet,
)
from .watchlist import symbols as watched_symbols, watchlist
from .market_data.integration import register_market_data_cli
from .market_data.routes import bp as market_data_bp
from .real_trading import real_trading
from .real_labs import real_labs
from . import progression
from .roadmap import ROADMAP as roadmap_bp

STARTING_CASH = 1_000_000
MAX_UNITS = 10_000_000
_MARKET_ENGINE_LOCK = threading.Lock()
_DEFAULT_MARKET_ENGINE = None


def market_data_engine():
    """Return the app-scoped market data engine, or one cached per process outside Flask."""
    global _DEFAULT_MARKET_ENGINE
    from flask import current_app, has_app_context  # noqa: PLC0415
    from .market_data import MarketDataEngine  # noqa: PLC0415

    if has_app_context():
        override = current_app.config.get("MARKET_DATA_ENGINE")
        if override is not None:
            return override
        with _MARKET_ENGINE_LOCK:
            engine = current_app.extensions.get("finos_market_data")
            if engine is None:
                engine = MarketDataEngine()
                current_app.extensions["finos_market_data"] = engine
            return engine
    with _MARKET_ENGINE_LOCK:
        if _DEFAULT_MARKET_ENGINE is None:
            _DEFAULT_MARKET_ENGINE = MarketDataEngine()
        return _DEFAULT_MARKET_ENGINE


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
        SECRET_KEY=os.environ.get("FINOS_SECRET_KEY"),
        DATABASE=os.environ.get("FINOS_DATABASE") or Path(app.instance_path) / "finos.sqlite3",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("FINOS_HTTPS") == "1",
        MAX_CONTENT_LENGTH=16_384,
        SPOT_FEE_BPS=10,
        SPOT_SCHEDULED_SETTLEMENT=True,
    )
    if config:
        app.config.update(config)
    if not app.config.get("SECRET_KEY"):
        # A random key per start signed everyone out on every restart; keep one beside the database.
        keyfile = Path(app.config["DATABASE"]).parent / "secret_key"
        try:
            app.config["SECRET_KEY"] = keyfile.read_text().strip() or None
            if not app.config["SECRET_KEY"]:
                raise OSError
        except OSError:
            app.config["SECRET_KEY"] = secrets.token_hex(32)
            try:
                keyfile.parent.mkdir(parents=True, exist_ok=True)
                keyfile.write_text(app.config["SECRET_KEY"])
                keyfile.chmod(0o600)
            except OSError:
                pass
    app.config.setdefault("PERMANENT_SESSION_LIFETIME", timedelta(days=30))
    # Market orders fill at the live tick, not the session price. Tests and FINOS_LIVE_FILLS=0 keep fills deterministic.
    app.config.setdefault("LIVE_FILLS", not app.config.get("TESTING") and os.environ.get("FINOS_LIVE_FILLS") != "0")
    fee_bps = app.config["SPOT_FEE_BPS"]
    if type(fee_bps) is not int or not 0 <= fee_bps <= 1000:
        raise ValueError("SPOT_FEE_BPS must be an integer between 0 and 1000.")
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)

    app.teardown_appcontext(close_db)
    with app.app_context():
        migrate(db())
        from .vault import upgrade
        upgrade(db())
        tables = {row[0] for row in db().execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "progression_state" in tables:
            progression.migrate_existing_users(db())
        if "instrument_identities" in tables:
            from .instruments import sync_registry
            sync_registry(db())
        if db().execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError("FinOS database integrity check failed. Restore a verified backup.")
    register_cli(app)
    register_history_cli(app)
    register_dividend_cli(app)
    app.register_blueprint(replay)
    app.register_blueprint(labs)
    app.register_blueprint(journal)
    app.register_blueprint(learn)
    app.register_blueprint(account)
    app.register_blueprint(goals)
    app.register_blueprint(reports)
    app.register_blueprint(watchlist)
    app.register_blueprint(ipo)
    app.register_blueprint(insights)
    app.register_blueprint(pro)
    app.register_blueprint(advanced)
    app.register_blueprint(derivs)
    register_ledger_cli(app)
    register_backup_cli(app)
    if os.environ.get("FINOS_VERIFY_RECOVERY") == "1":
        from .backup import verify_recovery
        verify_recovery(Path(app.config["DATABASE"]))
    register_admin_cli(app)
    register_market_data_cli(app)
    app.register_blueprint(admin)
    app.register_blueprint(coach)
    from .agent import agent
    app.register_blueprint(agent)
    from .practice_hub import hub
    app.register_blueprint(hub)
    app.register_blueprint(market_data_bp)
    app.register_blueprint(real_trading)
    app.register_blueprint(real_labs)
    app.register_blueprint(roadmap_bp)

    @app.before_request
    def load_user_and_check_csrf():
        if request.endpoint in ("coach.chat","coach.guide_chat","learn.ask_tutor","journal.create","journal.edit") and request.mimetype=="multipart/form-data":
            request.max_content_length = 4 * 1024 * 1024 + 65536
        if request.endpoint == "admin.upload":
            user_id = session.get("user_id")
            if not user_id:
                return redirect(url_for("login"))
            role = db().execute("SELECT is_admin FROM users WHERE id = ? AND archived = 0", (user_id,)).fetchone()
            if not role or not role["is_admin"]:
                abort(403)
            request.max_content_length = IMPORT_MAX_BYTES + 16_384
        session.permanent = True  # stay signed in across browser restarts
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(32)
        if request.method == "POST":
            token = request.form.get("csrf", "")
            if not token.isascii() or not secrets.compare_digest(token, session["csrf"]):
                abort(400, "The form expired. Reload the page and try again.")
        user_id = session.get("user_id")
        g.user = db().execute("SELECT * FROM users WHERE id = ? AND archived = 0", (user_id,)).fetchone() if user_id else None
        set_market_day(g.user["day"] if g.user else 0)   # prices follow the signed-in account's trading day
        if g.user:
            denied = progression.request_denied(g.user["id"])
            if denied:
                if request.path.startswith(("/api/", "/tutor/")) or request.endpoint in (
                    "coach.chat", "learn.ask_tutor",
                ):
                    return jsonify(error=denied, code="capability_locked"), 403
                return render_template("error.html", code=403, headline="Not unlocked yet", message=denied), 403

    @app.teardown_request
    def reset_market_day(_error):
        set_market_day(0)        # never let one account's trading day leak into later work on this thread

    app.after_request(record_activity)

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

    @app.context_processor
    def page_help():
        from .school import settings
        info = page_info(request.endpoint)
        fallback = ("Page guide", "Use this screen to work through the task below.",
                    ["Read the instructions and check the units or dates shown.",
                     "Review your inputs before submitting. Use the handbook for unfamiliar words."], [])
        unlocks = []
        if g.get("user") and request.endpoint != "static":
            unlocks = progression.pop_unlocks(g.user["id"])
        return {
            "reading": settings(), "help_page": info or fallback, "infer_help": not info,
            "help_basics": BASICS, "unlock_notices": unlocks,
            "can": lambda key: progression.has_capability(key),
            "nav_allowed": lambda endpoint: progression.endpoint_visible(endpoint),
            "can_order": lambda symbol, side="buy", order_type="market": progression.can_trade_asset(symbol, side, order_type)[0],
        }

    @app.context_processor
    def market_chrome():
        stage = g.user["stage"] if g.get("user") else 0

        def change(asset):
            return session_change(asset, stage)

        def spark(asset, width=96, height=28):
            closes = [bar["close"] for bar in daily_bars(asset, stage)]
            low, high = min(closes), max(closes)
            span = (high - low) or 1
            step = width / (len(closes) - 1)
            return " ".join(f"{index * step:.1f},{height - 2 - (value - low) * (height - 4) / span:.1f}"
                            for index, value in enumerate(closes))

        def candles(asset, width=300, height=96, count=22):
            bars = daily_bars(asset, stage)[-count:]
            low, high = min(b["low"] for b in bars), max(b["high"] for b in bars)
            span = (high - low) or 1
            y = lambda value: round(height - 4 - (value - low) * (height - 8) / span, 1)
            step = width / len(bars)
            return [{"x": round(index * step + step / 2, 1), "high": y(b["high"]), "low": y(b["low"]),
                     "top": y(max(b["open"], b["close"])), "body": max(1.5, abs(y(b["open"]) - y(b["close"]))),
                     "up": b["close"] >= b["open"]} for index, b in enumerate(bars)], step

        def sma_points(asset, period=5, width=300, height=96, count=22):
            closes = [b["close"] for b in daily_bars(asset, stage)]
            window = [sum(closes[i - period + 1:i + 1]) / period for i in range(period - 1, len(closes))][-count:]
            tail = closes[-count:]
            low, high = min(tail + window), max(tail + window)
            span = (high - low) or 1
            step = width / (count - 1)
            line = lambda values: " ".join(f"{i * step:.1f},{height - 4 - (v - low) * (height - 8) / span:.1f}" for i, v in enumerate(values))
            return line(tail), line(window)

        tape = [{"symbol": a.symbol, "price": a.price(stage), "change": change(a)} for a in list(ASSETS.values())[:18] if a.listed(stage)]
        side = None
        if g.get("user"):
            held = sum(total_cents(a.price(stage), r["units"]) for r in db().execute(
                "SELECT symbol, units FROM positions WHERE user_id = ?", (g.user["id"],)) for a in [ASSETS[r["symbol"]]])
            side = {"stage": stage, "stages": len(MARKET_STAGES), "stage_name": MARKET_STAGES[stage],
                    "day": g.user["day"] + 1, "closed": bool(g.user["session_closed"]),
                    "equity": g.user["cash"] + held + extra_equity(db(), g.user["id"], stage),
                    "tutor": tutor.enabled(), "coach": bool(g.user["tutor_coach"])}
        return {"side": side, "tape": tape, "spark": spark, "change_of": change, "candles": candles, "sma_points": sma_points}

    @app.template_filter("money")
    def money(cents):
        dollars, remainder = divmod(abs(cents), 100)
        sign = "−" if cents < 0 else ""
        return f"{sign}${dollars:,}.{remainder:02d}"

    @app.template_filter("quantity")
    def quantity(units):
        whole, fraction = divmod(units, 1000)
        return f"{whole:,}.{fraction:03d}".rstrip("0").rstrip(".")

    @app.template_filter("currency_amount")
    def currency_amount(minor, currency="USD"):
        if minor is None:
            return "Unavailable"
        prefix = "-" if minor < 0 else ""
        value = abs(int(minor)) / 100
        code = str(currency or "").upper()
        return f"{prefix}{value:,.2f} {code}".strip()

    def signed_in(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("login"))
            return view(*args, **kwargs)
        return wrapped

    @app.errorhandler(HTTPException)
    def http_error(error):
        """Styled error page for browsers, JSON for the API."""
        if error.code == 413 and request.endpoint in ("coach.chat","coach.guide_chat"):
            return jsonify(error="Attachments must total 4 MB or less."), 413
        if request.path.startswith("/api/"):
            return jsonify(error=error.name, message=error.description), error.code
        headline = {404: "That page does not exist", 403: "You cannot open that", 405: "That action is not allowed here",
                    409: "The market moved on", 413: "That upload is too large", 429: "Slow down a little"}.get(error.code, "Something was not right")
        return render_template("error.html", code=error.code, headline=headline, message=error.description), error.code

    @app.get("/")
    def home():
        if g.user:
            if progression.has_capability("market_basics", g.user["id"]):
                return redirect(url_for("portfolio"))
            return redirect(url_for("roadmap.index"))
        featured = ASSETS["AAPL"]
        return render_template("home.html", assets=ASSETS.values(), featured=featured,
                               bars=daily_bars(featured, 0), session_count=len(MARKET_STAGES), lesson_count=len(LESSONS))

    @app.post("/demo")
    def demo():
        if g.user:
            return redirect(url_for("learn.studio"))
        connection = db()
        with connection:
            uid = connection.execute(
                "INSERT INTO users(username,password_hash,cash) VALUES(?,?,?)",
                ("Demo_" + secrets.token_hex(6), generate_password_hash(secrets.token_hex(32)), STARTING_CASH),
            ).lastrowid
            post_cash(connection, uid, STARTING_CASH)
            mark_equity(connection, uid, "opening")
            progression.init_new_user(connection, uid)
            for symbol, side, units in [("AAPL", "buy", 8000), ("VOO", "buy", 3000), ("AAPL", "sell", 4000)]:
                if side == "sell":
                    connection.execute("UPDATE users SET stage=1 WHERE id=?", (uid,))
                    release_due(connection, uid, 1)
                    mark_equity(connection, uid, "advance")
                account = spot_wallet(connection, uid)
                asset = ASSETS[symbol]
                execute_fill(connection, account, uid, secrets.token_hex(16), asset, side, units,
                             asset.price(account["stage"]), app.config["SPOT_FEE_BPS"],
                             app.config["SPOT_SCHEDULED_SETTLEMENT"], immediate_order_type="market")
                mark_equity(connection, uid, "fill")
        session.clear()
        session.update(user_id=uid, demo=True)
        return redirect(url_for("learn.studio"), 303)

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if request.method == "POST":
            username = request.form.get("username", "").strip().lower()
            password = request.form.get("password", "")
            if not re.fullmatch("[a-z0-9_]{3,24}", username) or not 6 <= len(password) <= 128:
                return render_template("auth.html", register=True,
                                       error="Use 3–24 letters, numbers or underscores and a 6–128 character password."), 400
            password_hash = generate_password_hash(password)
            connection = db()
            try:
                with connection:
                    user_id = connection.execute(
                        "INSERT INTO users (username, password_hash, cash) VALUES (?, ?, ?)",
                        (username, password_hash, STARTING_CASH),
                    ).lastrowid
                    post_cash(connection, user_id, STARTING_CASH)
                    mark_equity(connection, user_id, "opening")
                    progression.init_new_user(connection, user_id)
                    code = new_recovery_code(connection, user_id)
            except sqlite3.IntegrityError:
                return render_template("auth.html", register=True,
                                       error="That username is already taken."), 409
            session.clear()
            session["user_id"] = user_id
            flash(f"Welcome! Your recovery code is {code}. Save it now: it is the only way to reset a forgotten password and it is shown once.", "success")
            return redirect(url_for("roadmap.index"), code=303)
        return render_template("auth.html", register=True)

    dummy_hash = generate_password_hash(secrets.token_hex())

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            connection = db()
            username = request.form.get("username", "").strip().lower()
            if not re.fullmatch("[a-z0-9_]{3,24}", username):
                username = ""
            retry_after = reserve_attempt(connection, username, request.remote_addr)
            if retry_after:
                return render_template("auth.html", register=False,
                                       error="Too many sign-in attempts. Wait a few minutes and try again."), 429, {
                    "Retry-After": str(retry_after),
                }
            user = connection.execute("SELECT * FROM users WHERE username = ? AND archived = 0", (username,)).fetchone()
            password = request.form.get("password", "")
            password_hash = user["password_hash"] if user else dummy_hash
            if len(password) <= 128 and check_password_hash(password_hash, password) and user:
                session.clear()
                session["user_id"] = user["id"]
                if progression.has_capability("market_basics", user["id"]):
                    return redirect(url_for("portfolio"), code=303)
                return redirect(url_for("roadmap.index"), code=303)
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
        region = request.args.get("region", "")
        watched = watched_symbols(db(), g.user["id"])
        kinds = progression.visible_kinds(g.user["id"])
        if kind not in kinds:
            kind = ""
        universe = [ASSETS[symbol] for symbol in watched if symbol in ASSETS] if watching else ASSETS.values()
        universe = [a for a in universe if a.listed(g.user["stage"]) and a.kind in kinds]
        selected = [
            asset for asset in universe
            if (not region or REGIONS.get(asset.symbol) == region)
            and (not kind or kind == asset.kind)
            and query.casefold() in f"{asset.symbol} {asset.name}".casefold()
        ]
        stage = g.user["stage"]
        changes = {asset.symbol: session_change(asset, stage) for asset in selected}
        if not watching and sort in ("gainers", "losers"):
            direction = -1 if sort == "gainers" else 1
            selected.sort(key=lambda asset: (direction * changes.get(asset.symbol, 0), asset.symbol))
        size = 40
        pages = 1 if watching else max(1, (len(selected) + size - 1) // size)
        page = min(pages, max(1, request.args.get("page", 1, type=int)))
        if not watching:
            selected = selected[(page - 1) * size:page * size]
        return render_template("markets.html", assets=selected, region=region, regions=REGIONS, page=page, pages=pages, query=query, kind=kind, sort=sort,
                               visible_kinds=kinds,
                               stage=MARKET_STAGES[stage], changes=changes, watching=watching, watched=watched,
                               first_run=not db().execute("SELECT 1 FROM trades WHERE user_id = ?", (g.user["id"],)).fetchone())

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
        if asset is None or not asset.listed(g.user["stage"]):
            return jsonify(request_id=request_id, error={"code": "unknown_instrument", "message": "Instrument not found."}), 404
        tf = request.args.get("tf", "1D")
        if tf != "1D" and tf not in INTERVALS:
            return jsonify(request_id=request_id, error={"code": "unsupported_timeframe", "message": "Choose 1D, 1m, 5m or 15m."}), 400
        bars = chart_bars(asset, g.user["stage"], tf, time.time())
        return jsonify(request_id=request_id, data=bars, mode="synthetic", timeframe=tf,
                       as_of=bars[-1]["date"], currency="USD", price_units="cents")

    @app.get("/markets/<symbol>")
    @signed_in
    def ticket(symbol):
        asset = ASSETS.get(symbol)
        if asset is None:
            abort(404)
        if not asset.listed(g.user["stage"]):
            return redirect(url_for("ipo.index"))
        connection = db()
        user_id = g.user["id"]
        with connection:
            connection.execute("BEGIN")
            wallet = spot_wallet(connection, user_id)
            held = held_units(connection, user_id, symbol)
            available = available_cash(connection, user_id, wallet["cash"])
            sellable = sellable_units(connection, user_id, symbol, held)
            watched = symbol in watched_symbols(connection, user_id)
        stage = wallet["stage"]
        tf = request.args.get("tf", "1D")
        if tf != "1D" and tf not in INTERVALS:
            abort(400)
        bars = chart_bars(asset, stage, tf, time.time())
        return render_template(
            "ticket.html", tf=tf, asset=asset, price=asset.price(stage),
            holding=held, sellable=sellable, available=available, stage=stage, closed=wallet["session_closed"],
            delayed=app.config["SPOT_SCHEDULED_SETTLEMENT"] and asset.settles_next_session,
            order_id=secrets.token_hex(16), bars=calculate(bars), stage_name=MARKET_STAGES[stage], fee_bps=fee_bps,
            indicator_metrics=METRICS, indicator_overlays=OVERLAYS,
            watched=watched,
        )

    @app.post("/markets/<symbol>")
    @signed_in
    def trade(symbol, proposal=None):
        fields = proposal if proposal is not None else request.form
        asset = ASSETS.get(symbol)
        if asset is None or not asset.listed(g.user["stage"]):
            abort(404)
        side = fields.get("side")
        order_type = fields.get("order_type", "market")
        order_id = fields.get("order_id", "")
        if asset.kind == "Fund" and order_type != "market":
            flash("Mutual funds trade once a session at net asset value. Use a market order.", "error")
            return redirect(url_for("ticket", symbol=symbol), code=303)
        if (side not in ("buy", "sell") or order_type not in ("market", "limit", "stop_market", "stop_limit")
                or not re.fullmatch("[0-9a-f]{32}", order_id)):
            abort(400, "Invalid order. Open the trade form and try again.")
        user_id = g.user["id"]
        connection = db()
        try:
            units = parse_units(fields.get("units", "").strip())
            limit_price = None
            stop_price = None
            if order_type != "market":
                try:
                    if order_type in ("stop_market", "stop_limit"):
                        stop_price = cents(fields.get("stop_price", "").strip())
                        if not stop_price:
                            raise ValueError
                    limit_price = stop_price if order_type == "stop_market" else cents(fields.get("limit_price", "").strip())
                except ValueError as error:
                    raise ValueError("Enter positive USD prices with up to two decimal places.") from error
            with connection:
                # Serialize cash and position checks across tabs and requests.
                connection.execute("BEGIN IMMEDIATE")
                if connection.execute("SELECT 1 FROM trades WHERE user_id = ? AND order_id = ?",
                                      (user_id, order_id)).fetchone():
                    flash("That order was already filled.", "success")
                    return redirect(url_for("portfolio"), code=303)
                if connection.execute("SELECT 1 FROM spot_limits WHERE user_id = ? AND order_key = ?",
                                      (user_id, order_id)).fetchone():
                    flash("That order was already submitted.", "success")
                    return redirect(url_for("spot_orders"), code=303)
                wallet = spot_wallet(connection, user_id)
                if wallet["session_closed"]:
                    raise ValueError("Trading has closed for this synthetic session.")
                if fields.get("stage") != str(wallet["stage"]):
                    raise ValueError("The practice market moved. Review the new quote and try again.")
                if proposal and proposal["revision"] != connection.execute(
                        "SELECT MAX(id) FROM spot_equity_snapshots WHERE user_id=?", (user_id,)).fetchone()[0]:
                    raise ValueError("Your portfolio changed. Ask for a fresh proposal.")
                if proposal and proposal["day"] != connection.execute(
                        "SELECT day FROM users WHERE id=?", (user_id,)).fetchone()[0]:
                    raise ValueError("The practice day changed. Request a fresh order.")
                price = asset.price(wallet["stage"])
                if limit_price is None and app.config["LIVE_FILLS"] and asset.kind != "Fund":
                    price = live_price(asset, wallet["stage"], time.time())
                    # Size moves the price against you: 1 basis point per $2,000, capped at 1%.
                    impact = min(100, total_cents(price, units) // 200_000)
                    price = price * (10_000 + impact if side == "buy" else 10_000 - impact) // 10_000
                delayed = app.config["SPOT_SCHEDULED_SETTLEMENT"]
                if proposal and not limit_price:
                    reference = proposal["reference"]
                    if (side == "buy" and price * 100 > reference * 102 or
                            side == "sell" and price * 100 < reference * 98):
                        raise ValueError("The simulated fill moved outside the approved range.")
                requested = units
                if limit_price is None and fields.get("partial") == "yes":
                    if side == "buy":
                        budget = available_cash(connection, user_id, wallet["cash"])
                        units = affordable_units(price, units, budget, fee_bps)
                    else:
                        held = held_units(connection, user_id, symbol)
                        units = min(units, sellable_units(connection, user_id, symbol, held))
                    if not units or not total_cents(price, units):
                        raise ValueError("No executable quantity. Check available cash or sellable holdings.")
                if side == "buy" and not fields.get("confirm") and total_cents(limit_price or price, units) * 4 > wallet["cash"]:
                    raise ValueError("This order is over 25% of your cash. Tick the large-order confirmation box and submit again.")
                if limit_price is None:
                    execute_fill(connection, wallet, user_id, order_id, asset, side, units, price, fee_bps, delayed,
                                 immediate_order_type="market")
                    if side == "buy" and fields.get("bracket_take") and fields.get("bracket_stop"):
                        take, stop = cents(fields["bracket_take"]), cents(fields["bracket_stop"])
                        if not stop < price < take:
                            raise ValueError("Bracket exits need a stop below the fill price and a take-profit above it.")
                        connection.execute("INSERT INTO bracket_pending (user_id, symbol, units, take, stop) VALUES (?, ?, ?, ?, ?)",
                                           (user_id, symbol, units, take, stop))
                        for note in activate_brackets(connection, user_id, wallet["stage"]):
                            flash(note, "success")
                else:
                    tif = fields.get("tif", "gtc")
                    if tif not in ("gtc", "day", "ioc"):
                        raise ValueError("Choose a valid time in force.")
                    fill_id = submit_order(connection, wallet, user_id, order_id, asset, side, units,
                                           limit_price, fee_bps, delayed, order_type=order_type, stop_price=stop_price,
                                           immediate_only=tif == "ioc")
                    if fill_id is None and tif == "day":
                        extras(connection, order_id, user_id, expires_stage=wallet["stage"])
                    if fill_id is None:
                        flash("Limit order accepted." if order_type == "limit" else "Stop order accepted.", "success")
                        return redirect(url_for("spot_orders"), code=303)
                mark_equity(connection, user_id, "fill")
        except ValueError as error:
            from .orchestrator import remember
            with connection:
                remember(connection,user_id,"order rejection",str(error))
            flash(str(error), "error")
            return redirect(url_for("ticket", symbol=symbol), code=303)
        note = ""
        if side == "sell":
            gain = connection.execute(
                "SELECT SUM(m.proceeds - m.cost) FROM spot_lot_matches m JOIN trades t ON t.id = m.sell_id "
                "WHERE t.user_id = ? AND t.order_id = ?", (user_id, order_id)).fetchone()[0]
            if gain is not None:
                note = f" Realized {'gain' if gain >= 0 else 'loss'} on the lots sold: {money(abs(gain))}."
        if g.user["tutor_coach"]:
            fill_row = connection.execute(
                "SELECT id, executed_at, side, symbol, units, price, total, fee, immediate_order_type "
                "FROM trades WHERE user_id = ? AND order_id = ?", (user_id, order_id),
            ).fetchone()
            settled = connection.execute(
                "SELECT s.due_session, r.released_session FROM spot_settlements s "
                "LEFT JOIN spot_settlement_releases r USING (trade_id) "
                "WHERE s.trade_id = ?", (fill_row["id"],),
            ).fetchone() if fill_row else None
            session["coach_trade"] = {
                "trade_id": fill_row["id"] if fill_row else None,
                "executed_at_utc": fill_row["executed_at"] if fill_row else None,
                "side": side,
                "symbol": symbol,
                "units": units / 1000,
                "units_milliunits": units,
                "price_usd": price / 100,
                "price_cents": fill_row["price"] if fill_row else price,
                "gross_value_cents": fill_row["total"] if fill_row else None,
                "fee_cents": fill_row["fee"] if fill_row else None,
                "net_cash_change_cents": (
                    -(fill_row["total"] + fill_row["fee"]) if side == "buy"
                    else fill_row["total"] - fill_row["fee"]
                ) if fill_row else None,
                "order_type": fill_row["immediate_order_type"] if fill_row and fill_row["immediate_order_type"] else "market",
                "settlement_pending": bool(settled and settled["released_session"] is None),
                "settlement_due_session": settled["due_session"] if settled else None,
                "stage": wallet["stage"],
                "stage_name": MARKET_STAGES[wallet["stage"]],
            }
        if requested > units:
            note += f" Partial fill. Requested {quantity(requested)}, cancelled {quantity(requested - units)}."
        flash(f"{side.capitalize()} filled for {quantity(units)} {symbol} at {money(price)} per unit.{note}", "success")
        return redirect(url_for("portfolio"), code=303)

    @app.get("/export/trades.csv")
    @signed_in
    def export_trades():
        import csv, io  # noqa: PLC0415, E401
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["executed_at_utc", "side", "symbol", "units", "price_usd", "total_usd", "realized_pnl_usd"])
        for t in db().execute(
            "SELECT t.*, (SELECT SUM(m.proceeds - m.cost) FROM spot_lot_matches m WHERE m.sell_id = t.id) AS realized "
            "FROM trades t WHERE t.user_id = ? ORDER BY t.id", (g.user["id"],)):
            writer.writerow([t["executed_at"], t["side"], t["symbol"], t["units"] / 1000, t["price"] / 100, t["total"] / 100,
                             "" if t["realized"] is None else t["realized"] / 100])
        return app.response_class(out.getvalue(), mimetype="text/csv",
                                  headers={"Content-Disposition": "attachment; filename=finos-trades.csv"})

    @app.get("/orders")
    @signed_in
    def spot_orders():
        status = request.args.get("status", "")
        page = request.args.get("page", 1, type=int)
        if status not in ("", "open", "filled", "partial", "cancelled", "expired") or not 1 <= page <= 100_000:
            abort(400, "Invalid order history page or status.")
        items = db().execute(
            "WITH combined AS (SELECT o.id AS id, o.submitted_at, o.symbol, o.side, o.units, o.stop_price, "
            "o.limit_price, o.status, o.order_type, o.triggered_stage, o.failure_reason, o.fill_id, r.id AS replacement "
            "FROM spot_limits o LEFT JOIN spot_limits r ON r.replaces_id = o.id WHERE o.user_id = ? "
            "UNION ALL SELECT t.id, t.executed_at, t.symbol, t.side, t.units, NULL, NULL, 'filled', 'market', "
            "NULL, NULL, t.id, NULL FROM trades t WHERE t.user_id = ? "
            "AND NOT EXISTS (SELECT 1 FROM spot_limits WHERE fill_id = t.id) "
            "AND NOT EXISTS (SELECT 1 FROM spot_depth_fills WHERE fill_id = t.id) "
            "UNION ALL SELECT d.id, d.submitted_at, d.symbol, d.side, d.units, NULL, NULL, d.status, 'depth', "
            "NULL, NULL, NULL, NULL FROM spot_depth_orders d WHERE d.user_id = ?) "
            "SELECT * FROM combined WHERE (? = '' OR status = ?) "
            "ORDER BY status = 'open' DESC, submitted_at DESC, id DESC, order_type LIMIT 51 OFFSET ?",
            (g.user["id"], g.user["id"], g.user["id"], status, status, (page - 1) * 50),
        ).fetchall()
        return render_template("spot_orders.html", orders=items[:50], status=status, page=page, has_next=len(items) > 50)

    @app.route("/markets/<symbol>/depth", methods=["GET", "POST"])
    @signed_in
    def depth_ticket(symbol):
        asset = ASSETS.get(symbol)
        if asset is None or not asset.listed(g.user["stage"]):
            abort(404)
        if not asset.listed(g.user["stage"]):
            return redirect(url_for("ipo.index"))
        connection = db()
        user_id = g.user["id"]
        if request.method == "POST":
            side, tif = request.form.get("side"), request.form.get("tif")
            key = request.form.get("order_key", "")
            if side not in ("buy", "sell") or tif not in ("IOC", "FOK") or not re.fullmatch("[0-9a-f]{32}", key):
                abort(400, "Choose a side and time in force.")
            try:
                units = parse_units(request.form.get("units", "").strip())
            except ValueError as error:
                flash(str(error), "error")
                return redirect(url_for("depth_ticket", symbol=symbol), code=303)
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                existing = connection.execute(
                    "SELECT id FROM spot_depth_orders WHERE user_id = ? AND order_key = ?", (user_id, key),
                ).fetchone()
                if existing:
                    return redirect(url_for("depth_receipt", order_id=existing["id"]), code=303)
                account = spot_wallet(connection, user_id)
                if account["session_closed"] or request.form.get("stage") != str(account["stage"]):
                    abort(409, "The synthetic session changed. Reopen the depth ticket.")
                order_id = execute_depth_order(connection, account, user_id, asset, side, units, tif, key, fee_bps,
                                               app.config["SPOT_SCHEDULED_SETTLEMENT"])
                if connection.execute("SELECT filled_units FROM spot_depth_orders WHERE id = ?", (order_id,)).fetchone()[0]:
                    mark_equity(connection, user_id, "depth")
            return redirect(url_for("depth_receipt", order_id=order_id), code=303)
        with connection:
            connection.execute("BEGIN")
            account = spot_wallet(connection, user_id)
            asks = book_levels(connection, user_id, asset, account["stage"], "buy")
            bids = book_levels(connection, user_id, asset, account["stage"], "sell")
            cash = available_cash(connection, user_id, account["cash"])
            units = sellable_units(connection, user_id, symbol, held_units(connection, user_id, symbol))
        return render_template("depth_ticket.html", asset=asset, asks=asks, bids=bids, account=account,
                               cash=cash, units=units, order_key=secrets.token_hex(16), fee_bps=fee_bps)

    @app.get("/orders/depth/<int:order_id>")
    @signed_in
    def depth_receipt(order_id):
        connection = db()
        order = connection.execute("SELECT * FROM spot_depth_orders WHERE id = ? AND user_id = ?",
                                   (order_id, g.user["id"])).fetchone()
        if order is None:
            abort(404)
        fills = connection.execute(
            "SELECT t.* FROM spot_depth_fills f JOIN trades t ON t.id = f.fill_id WHERE f.order_id = ? ORDER BY f.level",
            (order_id,),
        ).fetchall()
        return render_template("depth_receipt.html", order=order, fills=fills, fees=sum(row["fee"] for row in fills))

    @app.post("/orders/<int:order_id>/amend")
    @signed_in
    def amend_spot_order(order_id):
        connection = db()
        user_id = g.user["id"]
        try:
            units = parse_units(request.form.get("units", "").strip())
            price = cents(request.form.get("limit_price", "").strip())
            if not price:
                raise ValueError("Enter a positive limit price.")
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                original = connection.execute(
                    "SELECT * FROM spot_limits WHERE id = ? AND user_id = ?", (order_id, user_id),
                ).fetchone()
                if original is None:
                    abort(404)
                if connection.execute("SELECT 1 FROM spot_limits WHERE replaces_id = ?", (order_id,)).fetchone():
                    flash("This order already has a replacement.", "success")
                    return redirect(url_for("spot_orders"), code=303)
                account = spot_wallet(connection, user_id)
                if original["status"] != "open" or original["order_type"] != "limit" or account["session_closed"]:
                    abort(409, "Only an open limit order can be replaced.")
                connection.execute("UPDATE spot_limits SET status = 'cancelled' WHERE id = ?", (order_id,))
                fill_id = submit_order(
                    connection, account, user_id, secrets.token_hex(16), ASSETS[original["symbol"]],
                    original["side"], units, price, fee_bps, app.config["SPOT_SCHEDULED_SETTLEMENT"],
                    replaces_id=order_id,
                )
                if fill_id:
                    mark_equity(connection, user_id, "fill")
        except ValueError as error:
            flash(str(error), "error")
            return redirect(url_for("spot_orders"), code=303)
        flash("Replacement filled." if fill_id else "Replacement queued with new priority.", "success")
        return redirect(url_for("spot_orders"), code=303)

    @app.post("/orders/<int:order_id>/cancel")
    @signed_in
    def cancel_spot_order(order_id):
        connection = db()
        with connection:
            changed = connection.execute(
                "UPDATE spot_limits SET status = 'cancelled' WHERE id = ? AND user_id = ? AND status = 'open'",
                (order_id, g.user["id"]),
            ).rowcount
        if not changed:
            abort(404)
        flash("Order cancelled. Its reservation was released.", "success")
        return redirect(url_for("spot_orders"), code=303)

    @app.route("/fills/<int:fill_id>", methods=["GET", "POST"])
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
            "SELECT s.due_session, r.released_session, r.released_at FROM spot_settlements s "
            "LEFT JOIN spot_settlement_releases r USING (trade_id) WHERE s.trade_id = ?", (fill_id,),
        ).fetchone()
        submission = connection.execute(
            "SELECT order_type, submitted_at, triggered_stage, limit_price, stop_price FROM spot_limits "
            "WHERE user_id = ? AND fill_id = ? UNION ALL "
            "SELECT 'depth', o.submitted_at, NULL, NULL, NULL FROM spot_depth_orders o "
            "JOIN spot_depth_fills f ON f.order_id = o.id WHERE o.user_id = ? AND f.fill_id = ?",
            (g.user["id"], fill_id, g.user["id"], fill_id),
        ).fetchone()
        plans = connection.execute(
            "SELECT j.id, j.title, j.thesis, j.intended_risk, j.exit_plan, j.review, j.changed_at "
            "FROM trading_journal j WHERE j.user_id = ? AND "
            "(j.trade_id = ? OR j.trade_id IN (SELECT buy_id FROM spot_lot_matches WHERE sell_id = ?)) "
            "ORDER BY j.id DESC",
            (g.user["id"], fill_id, fill_id),
        ).fetchall()
        review = None
        if fill["side"] == "sell" and allocations:
            gain = sum(a["proceeds"] - a["cost"] for a in allocations)
            cost = sum(a["cost"] for a in allocations)
            pct = 100 * gain / cost if cost else 0
            if gain > 0:
                tip = "A gain. Check whether you sold on a plan or on a feeling, and write that down in the journal."
                lesson = "journal"
            elif gain < 0:
                tip = "A loss. Compare it with the exit you intended. A stop can trigger an exit, and the fill price can differ from the stop price."
                lesson = "risk"
            else:
                tip = "Break-even after fees."
                lesson = "pnl"
            review = {"gain": gain, "pct": pct, "tip": tip, "lesson": lesson}
        ai_enabled = tutor.enabled()
        ai_answer = ai_error = None
        if request.method == "POST":
            facts = fill_details(fill_id) or {
                "side": fill["side"],
                "quantity_milliunits": fill["units"],
                "fill_price_cents": fill["price"],
                "gross_value_cents": fill["total"],
                "fee_cents": fill["fee"],
                "net_cash_change_cents": journal["amount"] if journal else None,
                "settlement_pending": bool(settlement and settlement["released_session"] is None),
                "matched_cost_cents": sum(lot["cost"] for lot in allocations) if allocations else None,
                "realized_gain_cents": review["gain"] if review else None,
            }
            facts.update(learner_context())
            try:
                ai_answer = tutor.explain_with_tools(
                    "Explain this synthetic spot receipt. Cover fees, cash, settlement, and FIFO if present. "
                    "Use only the supplied order, lot, journal and account records. Do not invent missing "
                    "order triggers or price history.",
                    facts,
                )
            except tutor.TutorUnavailable as exc:
                ai_error, ai_status = exc.reason, exc.status
        return render_template(
            "fill.html", alternative=trade_alternative(fill["total"],fill["side"],review["gain"] if review else None), fill=fill, journal=journal, allocations=allocations, settlement=settlement,
            stages=MARKET_STAGES, review=review, ai_enabled=ai_enabled, ai_answer=ai_answer,
            ai_error=ai_error, submission=submission, plans=plans,
        ), ai_status if ai_error else 200

    @app.get("/portfolio")
    @signed_in
    def portfolio():
        connection = db()
        user_id = g.user["id"]
        # One snapshot keeps the wallet, positions, and ledger in sync on screen.
        with connection:
            connection.execute("BEGIN")
            wallet = connection.execute("SELECT cash, stage, session_closed, day FROM users WHERE id = ?", (user_id,)).fetchone()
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
            held_cash = reserved_cash(connection, user_id)
            history = equity_history(connection, user_id)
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
        equity = wallet["cash"] + holdings_total + extra_equity(db(), user_id, wallet["stage"])
        basis = STARTING_CASH + net_funding(db(), user_id)
        largest_holding = max(holdings, key=lambda holding: holding[2], default=None)
        from .derivs import open_positions, short_collateral  # noqa: PLC0415
        derivative_rows_ = open_positions(db(), user_id, wallet["stage"])
        extra_collateral = short_collateral(db(), user_id)
        return render_template(
            "portfolio.html", wallet=wallet,
            undo=db().execute("SELECT snapshot FROM market_undo WHERE user_id=?", (g.user["id"],)).fetchone(),
            dividends=db().execute(
                "SELECT i.symbol,p.amount,p.credited_on,p.workspace_id FROM replay_dividend_payments p "
                "JOIN replay_workspaces w ON w.id=p.workspace_id JOIN instruments i ON i.id=w.instrument_id "
                "WHERE w.user_id=? ORDER BY p.id DESC LIMIT 20", (g.user["id"],)).fetchall(), holdings=holdings, holdings_total=holdings_total,
            derivative_rows=derivative_rows_,
            equity=equity, change=equity - basis, trades=trades, stages=MARKET_STAGES,
            realized=realized, unrealized=unrealized,
            unsettled_cash=unsettled_cash, held_cash=held_cash,
            history=history, bars=[
                {"date": f"{row['captured_at'][5:10]} · {index + 1}", "label": row["captured_at"] + " UTC",
                 "close": row["cash"] + row["marked_holdings"]}
                for index, row in enumerate(history)
            ],
            risk=risk_summary(holdings, derivative_rows_, equity, wallet, extra_collateral),
            trade_count=trade_count, return_pct=(equity - basis) / basis,
            largest_symbol=largest_holding[0].symbol if largest_holding else None,
            largest_weight=largest_holding[2] / equity if largest_holding else 0,
        )

    @app.post("/portfolio/reset")
    @signed_in
    def reset_account(full=False):
        """Start over: archive this account's history and open a fresh one with the same login."""
        if request.form.get("confirm", "").strip().upper() != "RESET":
            flash("Type RESET to confirm starting over.", "error")
            return redirect(url_for("portfolio"), code=303)
        old, connection = g.user, db()
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            from .vault import reveal, seal
            old = connection.execute("SELECT * FROM users WHERE id=? AND archived=0", (old["id"],)).fetchone()
            if not old:
                abort(409)
            key = reveal(old)
            if key is None:
                abort(409, "Restore the tutor vault or clear your saved key before resetting.")
            connection.execute("UPDATE users SET username=?, archived=1, tutor_key='', recovery_hash=NULL, is_admin=0 WHERE id=?",
                               (f"~{old['id']}~{old['username']}", old["id"]))
            new_id = connection.execute(
                "INSERT INTO users(username,password_hash,cash,recovery_hash,is_admin,tutor_base_url,tutor_model,tutor_coach,key_protected) VALUES(?,?,?,?,?,?,?,?,1)",
                (old["username"],old["password_hash"],STARTING_CASH,old["recovery_hash"],old["is_admin"],
                 old["tutor_base_url"],old["tutor_model"],old["tutor_coach"])).lastrowid
            connection.execute("UPDATE users SET tutor_key=? WHERE id=?", (seal(new_id,key),new_id))
            connection.execute("DELETE FROM agent_grants WHERE user_id=?", (old["id"],))
            connection.execute("INSERT INTO agent_preferences(user_id,memory,activity,personalize,proactive,sharing,direct_control,days) "
                               "SELECT ?,memory,activity,personalize,proactive,sharing,direct_control,days FROM agent_preferences WHERE user_id=?", (new_id,old["id"]))
            post_cash(connection, new_id, STARTING_CASH)
            mark_equity(connection, new_id, "opening")
            if not full:
                connection.execute("UPDATE lesson_progress SET user_id = ? WHERE user_id = ?", (new_id, old["id"]))
                connection.execute("UPDATE skill_progress SET user_id = ? WHERE user_id = ?", (new_id, old["id"]))
                connection.execute("UPDATE academy_state SET user_id = ? WHERE user_id = ?", (new_id, old["id"]))
                connection.execute("UPDATE learning_lab SET user_id = ? WHERE user_id = ?", (new_id, old["id"]))
                connection.execute("UPDATE review_cards SET user_id = ? WHERE user_id = ?", (new_id, old["id"]))
                connection.execute("UPDATE classroom_submissions SET user_id = ? WHERE user_id = ?", (new_id, old["id"]))
                for table in ("capability_grants", "assessment_attempts", "practical_exercises", "capability_events"):
                    connection.execute(f"UPDATE {table} SET user_id = ? WHERE user_id = ?", (new_id, old["id"]))
                connection.execute("INSERT OR IGNORE INTO progression_state(user_id) SELECT ? WHERE EXISTS (SELECT 1 FROM progression_state WHERE user_id=?)", (new_id, old["id"]))
            else:
                progression.init_new_user(connection, new_id)
        session.clear()
        session["user_id"] = new_id
        flash("Practice account reset. New wallet and learning profile with $10,000." if full else "Fresh start: $10,000 of practice cash and the first session. Your learning progress was kept.", "success")
        return redirect(url_for("roadmap.index"), code=303)

    @app.post("/portfolio/advance")
    @signed_in
    def advance(proposal=None):
        stage = proposal["stage"] if proposal else request.form.get("stage", "")
        if stage not in {str(index) for index in range(len(MARKET_STAGES) - 1)}:
            abort(400, "Choose the next practice market stage from your portfolio.")
        connection = db()
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute("SELECT day, stage, session_closed FROM users WHERE id=?", (g.user["id"],)).fetchone()
            if (current["stage"] != int(stage) or current["session_closed"] or
                    (proposal and (proposal["day"] != current["day"] or proposal["revision"] != connection.execute(
                        "SELECT MAX(id) FROM spot_equity_snapshots WHERE user_id=?", (g.user["id"],)).fetchone()[0]))):
                flash("The session changed. Review the portfolio before advancing.", "error")
                return redirect(url_for("portfolio"), code=303)
            connection.execute("DELETE FROM market_undo WHERE user_id=?", (g.user["id"],))
            before = connection.total_changes
            moved = connection.execute(
                "UPDATE users SET stage = stage + 1 WHERE id = ? AND stage = ? AND session_closed=0",
                (g.user["id"], int(stage)),
            ).rowcount
            if moved:
                release_due(connection, g.user["id"], int(stage) + 1)
                bracket_notes = activate_brackets(connection, g.user["id"], int(stage) + 1)
                listed = allocate_ipos(connection, g.user["id"], int(stage) + 1)
                triggered = check_alerts(connection, g.user["id"], int(stage) + 1)
                notes = settle_derivatives(connection, g.user["id"], int(stage) + 1)
                fills = match_spot_orders(connection, g.user["id"], int(stage) + 1, app.config["SPOT_SCHEDULED_SETTLEMENT"])
                mark_equity(connection, g.user["id"], "advance")
                if connection.total_changes - before == 2:
                    connection.execute(
                        "INSERT INTO market_undo SELECT id,day,stage,last_insert_rowid() FROM users WHERE id=?",
                        (g.user["id"],))
        if moved:
            deliver_alerts(triggered)
            flash(f"The market moved. Resting orders filled: {fills}." + (f" IPO allocations received: {listed}." if listed else "") + (f" Alerts triggered: {', '.join(triggered)}." if triggered else "") + (f" {'; '.join(notes + bracket_notes)}." if notes or bracket_notes else ""), "success")
        return redirect(url_for("portfolio"), code=303)

    @app.post("/portfolio/undo")
    @signed_in
    def undo_stage(snapshot=None):
        connection = db()
        uid = g.user["id"]
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            changed = connection.execute(
                "UPDATE users SET stage=stage-1 WHERE id=? AND session_closed=0 AND stage>0 AND EXISTS "
                "(SELECT 1 FROM market_undo m WHERE m.user_id=users.id AND m.stage=users.stage "
                "AND m.day=users.day AND m.snapshot=?)", (uid, snapshot or request.form.get("snapshot"))).rowcount
            if changed:
                mark_equity(connection, uid, "advance")
        flash("Returned to the previous session." if changed else "This move can no longer be undone.")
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
                from .derivs import cover_all_shorts  # noqa: PLC0415
                covered = cover_all_shorts(connection, g.user["id"], len(MARKET_STAGES) - 1)
                connection.execute("UPDATE spot_limits SET status = 'expired' WHERE user_id = ? AND status = 'open'",
                                   (g.user["id"],))
                mark_equity(connection, g.user["id"], "close")
                flash("Synthetic trading closed and all pending deliveries settled."
                      + (f" {covered} open short(s) were covered at the closing price." if covered else ""), "success")
        return redirect(url_for("portfolio"), code=303)

    @app.post("/portfolio/next-day")
    @signed_in
    def next_day():
        """Open the next trading day: four fresh sessions that start from yesterday's closing prices."""
        connection = db()
        with connection:
            moved = connection.execute(
                "UPDATE users SET stage = 0, session_closed = 0, day = day + 1 WHERE id = ? AND session_closed = 1",
                (g.user["id"],)).rowcount
            if moved:
                day = connection.execute("SELECT day FROM users WHERE id = ?", (g.user["id"],)).fetchone()["day"]
                set_market_day(day)
                bracket_notes = activate_brackets(connection, g.user["id"], 0)
                triggered = check_alerts(connection, g.user["id"], 0)
                fills = match_spot_orders(connection, g.user["id"], 0, app.config["SPOT_SCHEDULED_SETTLEMENT"])
                mark_equity(connection, g.user["id"], "advance")
        if moved:
            deliver_alerts(triggered)
            flash(f"Day {day + 1} is open. Prices start from yesterday's close." + (f" Resting orders filled: {fills}." if fills else "")
                  + (f" Alerts triggered: {', '.join(triggered)}." if triggered else "") + (f" {'; '.join(bracket_notes)}." if bracket_notes else ""), "success")
        return redirect(url_for("portfolio"), code=303)

    return app
