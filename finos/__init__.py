import os
import re
import secrets
import sqlite3
from functools import wraps
from pathlib import Path

from flask import (
    Flask, abort, flash, g, redirect, render_template, request, session, url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from .content import ASSETS, LESSONS, MARKET_STAGES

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
    )
    if config:
        app.config.update(config)
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)

    def db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DATABASE"])
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
        return g.db

    @app.teardown_appcontext
    def close_db(_error):
        connection = g.pop("db", None)
        if connection is not None:
            connection.close()

    with app.app_context():
        db().executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))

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
        return render_template("home.html", assets=ASSETS.values())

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
        selected = [
            asset for asset in ASSETS.values()
            if (not kind or kind == asset.kind)
            and query.casefold() in f"{asset.symbol} {asset.name}".casefold()
        ]
        return render_template("markets.html", assets=selected, query=query, kind=kind,
                               stage=MARKET_STAGES[g.user["stage"]])

    @app.get("/markets/<symbol>")
    @signed_in
    def ticket(symbol):
        asset = ASSETS.get(symbol)
        if asset is None:
            abort(404)
        position = db().execute("SELECT units FROM positions WHERE user_id = ? AND symbol = ?",
                                (g.user["id"], symbol)).fetchone()
        quotes = [(name, asset.price(index)) for index, name in enumerate(MARKET_STAGES)
                  if index <= g.user["stage"]]
        low = min(price for _, price in quotes)
        spread = max(price for _, price in quotes) - low
        points = [
            (24 + index * 168, 96 - round(72 * (price - low) / spread) if spread else 60)
            for index, (_, price) in enumerate(quotes)
        ]
        return render_template(
            "ticket.html", asset=asset, price=asset.price(g.user["stage"]),
            holding=position["units"] if position else 0, order_id=secrets.token_hex(16),
            quotes=quotes, points=points,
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
                wallet = connection.execute("SELECT cash, stage FROM users WHERE id = ?", (user_id,)).fetchone()
                if request.form.get("stage") != str(wallet["stage"]):
                    raise ValueError("The practice market moved. Review the new quote and try again.")
                price = asset.price(wallet["stage"])
                total = total_cents(price, units)
                if total == 0:
                    raise ValueError("The order total must be at least one cent.")
                position = connection.execute(
                    "SELECT units FROM positions WHERE user_id = ? AND symbol = ?", (user_id, symbol),
                ).fetchone()
                held = position["units"] if position else 0
                if side == "buy":
                    if wallet["cash"] < total:
                        raise ValueError("Your wallet cannot cover this order. Try a smaller quantity.")
                    held += units
                    cash = wallet["cash"] - total
                else:
                    if held < units:
                        raise ValueError("You can only sell units you own.")
                    held -= units
                    cash = wallet["cash"] + total

                connection.execute("UPDATE users SET cash = ? WHERE id = ?", (cash, user_id))
                if held:
                    connection.execute(
                        "INSERT INTO positions VALUES (?, ?, ?) "
                        "ON CONFLICT(user_id, symbol) DO UPDATE SET units = excluded.units",
                        (user_id, symbol, held),
                    )
                else:
                    connection.execute("DELETE FROM positions WHERE user_id = ? AND symbol = ?", (user_id, symbol))
                connection.execute(
                    "INSERT INTO trades (user_id, order_id, symbol, side, units, price, total) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (user_id, order_id, symbol, side, units, price, total),
                )
        except ValueError as error:
            flash(str(error), "error")
            return redirect(url_for("ticket", symbol=symbol), code=303)
        flash(f"{side.capitalize()} filled for {quantity(units)} {symbol} at {money(price)} per unit.", "success")
        return redirect(url_for("portfolio"), code=303)

    @app.get("/portfolio")
    @signed_in
    def portfolio():
        connection = db()
        user_id = g.user["id"]
        # One snapshot keeps the wallet, positions, and ledger in sync on screen.
        with connection:
            connection.execute("BEGIN")
            wallet = connection.execute("SELECT cash, stage FROM users WHERE id = ?", (user_id,)).fetchone()
            positions = connection.execute(
                "SELECT symbol, units FROM positions WHERE user_id = ? ORDER BY symbol", (user_id,),
            ).fetchall()
            trades = connection.execute(
                "SELECT * FROM trades WHERE user_id = ? ORDER BY id DESC LIMIT 20", (user_id,),
            ).fetchall()
            trade_count = connection.execute(
                "SELECT COUNT(*) FROM trades WHERE user_id = ?", (user_id,),
            ).fetchone()[0]
        holdings = [
            (ASSETS[row["symbol"]], row["units"],
             total_cents(ASSETS[row["symbol"]].price(wallet["stage"]), row["units"]))
            for row in positions
        ]
        holdings_total = sum(value for _, _, value in holdings)
        equity = wallet["cash"] + holdings_total
        largest_holding = max(holdings, key=lambda holding: holding[2], default=None)
        return render_template(
            "portfolio.html", wallet=wallet, holdings=holdings, holdings_total=holdings_total,
            equity=equity, change=equity - STARTING_CASH, trades=trades, stages=MARKET_STAGES,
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
            flash("The market moved. Compare your cash and holdings below.", "success")
        return redirect(url_for("portfolio"), code=303)

    @app.get("/learn")
    @signed_in
    def learn():
        completed = {row["lesson"] for row in db().execute(
            "SELECT lesson FROM learned WHERE user_id = ?", (g.user["id"],),
        )}
        return render_template("learn.html", lessons=LESSONS, completed=completed)

    @app.route("/learn/<slug>", methods=["GET", "POST"])
    @signed_in
    def lesson(slug):
        item = LESSONS.get(slug)
        if item is None:
            abort(404)
        connection = db()
        user_id = g.user["id"]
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
        return render_template("lesson.html", lesson=item, complete=complete)

    return app
