"""Funding, listed options (long only, cash-settled) and margin short selling, journaled through the cash ledger."""

import math
import re
import sqlite3
from decimal import Decimal

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from .content import ASSETS, MARKET_STAGES
from .db import get_db
from .fees import total_cents
from .ledger import net_funding, post_entry

derivs = Blueprint("derivs", __name__)
MULTIPLIER = 100          # shares per option contract
VOL = {"Stock": 0.35, "ETF": 0.2}
RATE = 0.04
SHORT_MARGIN = 150        # percent of short notional held back as collateral
MARGIN_WARN = 120        # flag a short once the price is this percent of entry
LIQUIDATE_AT = 140        # auto-cover when the price reaches this percent of entry
MAX_DEPOSIT = 10_000_000  # $100,000 per deposit


# ---- pricing -------------------------------------------------------------------------------------------------
def _cdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs_price(kind, spot, strike, years, vol, rate=RATE):
    if years <= 0:
        return max(0.0, spot - strike) if kind == "call" else max(0.0, strike - spot)
    d1 = (math.log(spot / strike) + (rate + vol * vol / 2) * years) / (vol * math.sqrt(years))
    d2 = d1 - vol * math.sqrt(years)
    if kind == "call":
        return spot * _cdf(d1) - strike * math.exp(-rate * years) * _cdf(d2)
    return strike * math.exp(-rate * years) * _cdf(-d2) - spot * _cdf(-d1)


def quote(asset, kind, strike, expiry, stage):
    """Bid and ask per share, in cents, with a small spread around the model value."""
    theo = bs_price(kind, asset.price(stage), strike, (expiry - stage) * 30 / 365, VOL[asset.kind])
    return max(0, round(theo * 0.98 - 1)), max(2, round(theo * 1.02 + 1))


def strikes(asset, stage):
    spot = asset.price(stage)
    return sorted({max(asset.tick, round(spot * m / asset.tick) * asset.tick) for m in (.9, .95, 1, 1.05, 1.1)})


def optionable(stage):
    return [a for a in ASSETS.values() if a.kind in VOL and a.listed(stage)]


# ---- equity and settlement hooks ----------------------------------------------------------------------------
def options_value(connection, user_id, stage):
    total = 0
    for row in connection.execute("SELECT * FROM option_positions WHERE user_id = ?", (user_id,)):
        bid, _ = quote(ASSETS[row["underlying"]], row["kind"], row["strike"], row["expiry_stage"], stage)
        total += bid * MULTIPLIER * row["contracts"]
    return total


def spread_edges(asset, row, stage):
    """(bid, ask) per share for a vertical spread. Debit spreads: long inner leg, short outer leg.
    Credit spreads are the mirror image: bid is the credit received to open, ask the cost to buy it back."""
    kind, lo, hi, exp = row["kind"], row["low_strike"], row["high_strike"], row["expiry_stage"]
    (lb, la), (hb, ha) = quote(asset, kind, lo, exp, stage), quote(asset, kind, hi, exp, stage)
    debit = (max(0, lb - ha), max(1, la - hb)) if kind == "call" else (max(0, hb - la), max(1, ha - lb))
    return debit  # a credit spread is the same legs reversed: open at this bid, buy back at this ask


def spreads_value(connection, user_id, stage):
    """Debit spreads are assets worth their bid; credit spreads are liabilities costing their ask to buy back."""
    return sum((-spread_edges(ASSETS[r["underlying"]], r, stage)[1] if r["credit"] else spread_edges(ASSETS[r["underlying"]], r, stage)[0])
               * MULTIPLIER * r["contracts"]
               for r in connection.execute("SELECT * FROM option_spreads WHERE user_id = ?", (user_id,)))


def writes_liability(connection, user_id, stage):
    """Cost to buy back every written option at its ask."""
    return sum(quote(ASSETS[r["underlying"]], r["kind"], r["strike"], r["expiry_stage"], stage)[1] * MULTIPLIER * r["contracts"]
               for r in connection.execute("SELECT * FROM option_writes WHERE user_id = ?", (user_id,)))


def write_collateral(asset, kind, strike, stage, qty):
    """Calls hold 150% of the underlying's notional; puts are cash-secured at the strike."""
    notional = strike if kind == "put" else asset.price(stage) * SHORT_MARGIN // 100
    return notional * MULTIPLIER * qty


def short_liability(connection, user_id, stage):
    return sum(total_cents(ASSETS[r["symbol"]].price(stage), r["units"]) for r in
               connection.execute("SELECT symbol, units FROM short_positions WHERE user_id = ?", (user_id,)))


def extra_equity(connection, user_id, stage):
    try:
        return (options_value(connection, user_id, stage) + spreads_value(connection, user_id, stage)
                - short_liability(connection, user_id, stage) - writes_liability(connection, user_id, stage))
    except sqlite3.OperationalError:  # tables do not exist yet while early migrations backfill baselines
        return 0


def risk_summary(holdings, derivative_rows, equity, wallet, collateral):
    """Exposure by asset class, concentration and collateral for the portfolio risk panel."""
    classes = {}
    for asset, _, value, _ in holdings:
        classes[asset.kind] = classes.get(asset.kind, 0) + value
    for kind, _, _, value, _, _ in derivative_rows:
        key = "Shorts (liability)" if kind == "Short" else "Options and spreads"
        classes[key] = classes.get(key, 0) + value
    classes["Cash"] = wallet["cash"]
    top = max(((a.symbol, v) for a, _, v, _ in holdings), key=lambda t: t[1], default=None)
    weight = top[1] / equity if top and equity > 0 else 0
    return {"classes": sorted(classes.items(), key=lambda kv: -abs(kv[1])), "equity": equity, "collateral": collateral,
            "top": top[0] if top else None, "weight": weight, "concentrated": weight > 0.4,
            "gross": sum(abs(v) for k, v in classes.items() if k != "Cash")}


def open_positions(connection, user_id, stage):
    """Every open short, option, spread and written option as display rows: (type, name, qty, value, link endpoint)."""
    rows = []
    for r in connection.execute("SELECT * FROM short_positions WHERE user_id = ? ORDER BY id", (user_id,)):
        price = ASSETS[r["symbol"]].price(stage)
        rows.append(("Short", r["symbol"], r["units"], -total_cents(price, r["units"]), "derivs.shorts",
                     total_cents(r["entry_price"], r["units"]) - total_cents(price, r["units"])))
    for r in connection.execute("SELECT * FROM option_positions WHERE user_id = ? ORDER BY id", (user_id,)):
        bid = quote(ASSETS[r["underlying"]], r["kind"], r["strike"], r["expiry_stage"], stage)[0]
        rows.append(("Long " + r["kind"], f"{r['underlying']} {r['strike'] / 100:,.2f} · {MARKET_STAGES[r['expiry_stage']]}", r["contracts"] * 1000,
                     bid * MULTIPLIER * r["contracts"], "derivs.options", None))
    for r in connection.execute("SELECT * FROM option_spreads WHERE user_id = ? ORDER BY id", (user_id,)):
        bid, ask = spread_edges(ASSETS[r["underlying"]], r, stage)
        rows.append((("Credit " if r["credit"] else "Debit ") + r["kind"] + " spread",
                     f"{r['underlying']} {r['low_strike'] / 100:,.2f}/{r['high_strike'] / 100:,.2f} · {MARKET_STAGES[r['expiry_stage']]}",
                     r["contracts"] * 1000, (-ask if r["credit"] else bid) * MULTIPLIER * r["contracts"], "derivs.options", None))
    for r in connection.execute("SELECT * FROM option_writes WHERE user_id = ? ORDER BY id", (user_id,)):
        ask = quote(ASSETS[r["underlying"]], r["kind"], r["strike"], r["expiry_stage"], stage)[1]
        rows.append(("Written " + r["kind"], f"{r['underlying']} {r['strike'] / 100:,.2f} · {MARKET_STAGES[r['expiry_stage']]}", r["contracts"] * 1000,
                     -ask * MULTIPLIER * r["contracts"], "derivs.options", None))
    return rows


def short_collateral(connection, user_id):
    shorts = connection.execute("SELECT COALESCE(SUM(collateral), 0) FROM short_positions WHERE user_id = ?",
                                (user_id,)).fetchone()[0]
    credit = connection.execute("SELECT COALESCE(SUM((high_strike - low_strike) * contracts), 0) FROM option_spreads "
                                "WHERE user_id = ? AND credit = 1", (user_id,)).fetchone()[0]
    writes = connection.execute("SELECT COALESCE(SUM(collateral), 0) FROM option_writes WHERE user_id = ?",
                                (user_id,)).fetchone()[0]
    return shorts + credit * MULTIPLIER + writes


def settle_derivatives(connection, user_id, stage):
    """Cash-settle expiring options and liquidate shorts that breached maintenance margin."""
    notes = []
    for row in connection.execute("SELECT * FROM option_positions WHERE user_id = ? AND expiry_stage <= ?",
                                  (user_id, stage)).fetchall():
        spot = ASSETS[row["underlying"]].price(stage)
        intrinsic = max(0, spot - row["strike"]) if row["kind"] == "call" else max(0, row["strike"] - spot)
        payout = intrinsic * MULTIPLIER * row["contracts"]
        if payout:
            post_entry(connection, user_id, payout, "option", f"Expiry {row['underlying']} {row['kind']} {row['strike']}")
        connection.execute("DELETE FROM option_positions WHERE id = ?", (row["id"],))
        notes.append(f"{row['underlying']} {row['kind']} expired " + (f"in the money (+${payout / 100:,.2f})" if payout else "worthless"))
    for row in connection.execute("SELECT * FROM option_spreads WHERE user_id = ? AND expiry_stage <= ?",
                                  (user_id, stage)).fetchall():
        spot = ASSETS[row["underlying"]].price(stage)
        width = row["high_strike"] - row["low_strike"]
        inner = spot - row["low_strike"] if row["kind"] == "call" else row["high_strike"] - spot
        payout = min(width, max(0, inner)) * MULTIPLIER * row["contracts"]
        if payout:
            post_entry(connection, user_id, -payout if row["credit"] else payout, "option",
                       f"Expiry {row['underlying']} {row['kind']} spread")
        connection.execute("DELETE FROM option_spreads WHERE id = ?", (row["id"],))
        notes.append(f"{row['underlying']} {row['kind']} spread expired " + (f"(+${payout / 100:,.2f})" if payout else "worthless"))
    for row in connection.execute("SELECT * FROM option_writes WHERE user_id = ?", (user_id,)).fetchall():
        asset, cash = ASSETS[row["underlying"]], connection.execute("SELECT cash FROM users WHERE id = ?", (user_id,)).fetchone()[0]
        spot = asset.price(stage)
        if row["expiry_stage"] <= stage:
            intrinsic = max(0, spot - row["strike"]) if row["kind"] == "call" else max(0, row["strike"] - spot)
            owed, why = intrinsic * MULTIPLIER * row["contracts"], "expired"
        else:
            owed, why = quote(asset, row["kind"], row["strike"], row["expiry_stage"], stage)[1] * MULTIPLIER * row["contracts"], "liquidated"
            if owed < row["collateral"]:
                continue
        owed = min(owed, cash)  # losses cannot exceed the account's cash
        if owed:
            post_entry(connection, user_id, -owed, "option", f"Written {row['underlying']} {row['kind']} {row['strike']} {why}")
        connection.execute("DELETE FROM option_writes WHERE id = ?", (row["id"],))
        notes.append(f"Written {row['underlying']} {row['kind']} {why}" + (f" (-${owed / 100:,.2f})" if owed else " worthless"))
    for row in connection.execute("SELECT * FROM short_positions WHERE user_id = ?", (user_id,)).fetchall():
        price = ASSETS[row["symbol"]].price(stage)
        if price * 100 >= row["entry_price"] * LIQUIDATE_AT:
            cost = total_cents(price, row["units"])
            post_entry(connection, user_id, -cost, "short", f"Margin call cover {row['symbol']}")
            connection.execute("DELETE FROM short_positions WHERE id = ?", (row["id"],))
            notes.append(f"{row['symbol']} short liquidated by margin call")
    return notes


def cover_all_shorts(connection, user_id, stage):
    """Buy back every open short at the session price; used when the practice session closes."""
    covered = 0
    for row in connection.execute("SELECT * FROM short_positions WHERE user_id = ?", (user_id,)).fetchall():
        cost = total_cents(ASSETS[row["symbol"]].price(stage), row["units"])
        post_entry(connection, user_id, -cost, "short", f"Closing cover {row['symbol']}")
        connection.execute("DELETE FROM short_positions WHERE id = ?", (row["id"],))
        covered += 1
    return covered


# ---- helpers -------------------------------------------------------------------------------------------------
def account(connection):
    from .spot import available_cash  # noqa: PLC0415
    row = connection.execute("SELECT cash, stage, session_closed FROM users WHERE id = ?", (g.user["id"],)).fetchone()
    return row, available_cash(connection, g.user["id"], row["cash"])


def snapshot(connection, uid, event="fill"):
    from .equity import mark_equity  # noqa: PLC0415
    mark_equity(connection, uid, event)


def guard():
    return redirect(url_for("login")) if g.user is None else None


def cents(raw):
    raw = raw.strip()
    if not re.fullmatch(r"[0-9]{1,9}(\.[0-9]{1,2})?", raw):
        raise ValueError("Enter a positive USD amount with up to two decimals.")
    value = int(Decimal(raw) * 100)
    if value < 1:
        raise ValueError("Enter a positive USD amount.")
    return value


# ---- funding -------------------------------------------------------------------------------------------------
@derivs.route("/funding", methods=["GET", "POST"])
def funding(proposal=None):
    if (r := guard()):
        return r
    connection, uid = get_db(), g.user["id"]
    if request.method == "POST":
        action = (proposal or request.form).get("action")
        try:
            amount = cents((proposal or request.form).get("amount", ""))
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                acct, available = account(connection)
                if action == "deposit":
                    if amount > MAX_DEPOSIT:
                        raise ValueError("Deposits are limited to $100,000 at a time.")
                    post_entry(connection, uid, amount, "transfer", "Deposit")
                    flash(f"Deposited ${amount / 100:,.2f} of practice cash.", "success")
                elif action == "withdraw":
                    if amount > available:
                        raise ValueError("You can only withdraw cash that is not reserved for orders, IPOs or short margin.")
                    post_entry(connection, uid, -amount, "transfer", "Withdrawal")
                    flash(f"Withdrew ${amount / 100:,.2f}.", "success")
                else:
                    abort(400)
                snapshot(connection, uid)
        except ValueError as error:
            flash(str(error), "error")
        return redirect(url_for("derivs.funding"), code=303)
    acct, available = account(connection)
    history = connection.execute(
        "SELECT j.created_at, j.memo, e.amount FROM cash_journals j JOIN cash_entries e ON e.journal_id = j.id "
        "AND e.account = 'wallet' WHERE j.user_id = ? AND j.kind = 'transfer' ORDER BY j.id DESC LIMIT 20", (uid,)).fetchall()
    return render_template("funding.html", cash=acct["cash"], available=available, net=net_funding(connection, uid),
                           history=history, presets=(100000, 500000, 1000000, 5000000))


# ---- options -------------------------------------------------------------------------------------------------
@derivs.get("/options")
def options():
    if (r := guard()):
        return r
    connection, stage = get_db(), g.user["stage"]
    symbol = request.args.get("symbol", "")
    asset = ASSETS.get(symbol)
    chain = []
    if asset and asset in optionable(stage):
        for expiry in range(stage + 1, len(MARKET_STAGES)):
            rows = []
            for strike in strikes(asset, stage):
                c, p = quote(asset, "call", strike, expiry, stage), quote(asset, "put", strike, expiry, stage)
                rows.append({"strike": strike, "call": c, "put": p})
            chain.append({"expiry": expiry, "name": MARKET_STAGES[expiry], "rows": rows})
    else:
        asset = None
    positions = []
    for row in connection.execute("SELECT * FROM option_positions WHERE user_id = ? ORDER BY id", (g.user["id"],)):
        bid, _ = quote(ASSETS[row["underlying"]], row["kind"], row["strike"], row["expiry_stage"], stage)
        positions.append({**dict(row), "bid": bid, "value": bid * MULTIPLIER * row["contracts"], "expiry": MARKET_STAGES[row["expiry_stage"]]})
    spreads = []
    for row in connection.execute("SELECT * FROM option_spreads WHERE user_id = ? ORDER BY id", (g.user["id"],)):
        bid, ask = spread_edges(ASSETS[row["underlying"]], row, stage)
        spreads.append({**dict(row), "value": (-ask if row["credit"] else bid) * MULTIPLIER * row["contracts"], "expiry": MARKET_STAGES[row["expiry_stage"]],
                        "max_gain": (row["high_strike"] - row["low_strike"]) * MULTIPLIER * row["contracts"]})
    writes = []
    for row in connection.execute("SELECT * FROM option_writes WHERE user_id = ? ORDER BY id", (g.user["id"],)):
        ask = quote(ASSETS[row["underlying"]], row["kind"], row["strike"], row["expiry_stage"], stage)[1]
        writes.append({**dict(row), "cost": ask * MULTIPLIER * row["contracts"], "expiry": MARKET_STAGES[row["expiry_stage"]]})
    return render_template("options.html", asset=asset, chain=chain, positions=positions, spreads=spreads, writes=writes, assets=optionable(stage),
                           multiplier=MULTIPLIER, spot=asset.price(stage) if asset else 0, stage=stage)


def _buy_leg(connection, uid, asset, kind, strike, expiry, qty, stage, available):
    """Pay the ask for one option leg and add it to the position; returns the premium in cents."""
    cost = quote(asset, kind, strike, expiry, stage)[1] * MULTIPLIER * qty
    if cost > available:
        raise ValueError("Your buying power cannot cover that premium.")
    post_entry(connection, uid, -cost, "option", f"Buy {qty} {asset.symbol} {kind} {strike}")
    held = connection.execute(
        "SELECT id FROM option_positions WHERE user_id = ? AND underlying = ? AND kind = ? AND strike = ? AND expiry_stage = ?",
        (uid, asset.symbol, kind, strike, expiry)).fetchone()
    if held:
        connection.execute("UPDATE option_positions SET contracts = contracts + ? WHERE id = ?", (qty, held["id"]))
    else:
        connection.execute("INSERT INTO option_positions (user_id, underlying, kind, strike, expiry_stage, contracts) "
                           "VALUES (?, ?, ?, ?, ?, ?)", (uid, asset.symbol, kind, strike, expiry, qty))
    return cost


@derivs.post("/options/strategy")
def option_strategy():
    """Buy both legs of a long straddle (same strike) or strangle (put one strike down, call one strike up)."""
    if (r := guard()):
        return r
    connection, uid, f = get_db(), g.user["id"], request.form
    asset = ASSETS.get(f.get("underlying", ""))
    try:
        name, expiry, qty = f.get("strategy"), int(f.get("expiry", "0")), int(f.get("contracts", "0"))
        if asset is None or asset.kind not in VOL or name not in ("straddle", "strangle") or not 1 <= qty <= 100:
            raise ValueError("Choose a strategy, underlying and a quantity from 1 to 100.")
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            acct, available = account(connection)
            stage = acct["stage"]
            if acct["session_closed"] or not stage < expiry < len(MARKET_STAGES):
                raise ValueError("That expiry is not available to trade.")
            ladder = strikes(asset, stage)
            mid = ladder[len(ladder) // 2]
            legs = [("call", mid), ("put", mid)] if name == "straddle" else [("call", ladder[-2]), ("put", ladder[1])]
            total = 0
            for kind, strike in legs:
                total += _buy_leg(connection, uid, asset, kind, strike, expiry, qty, stage, available - total)
            snapshot(connection, uid)
        flash(f"Opened a {name} on {asset.symbol}: {qty} x 2 legs for ${total / 100:,.2f}.", "success")
    except ValueError as error:
        flash(str(error) or "Invalid strategy order.", "error")
    return redirect(url_for("derivs.options", symbol=asset.symbol if asset else None), code=303)


@derivs.post("/options/spread")
def option_spread():
    """Open or close a vertical spread. Debit spreads risk only the premium; credit spreads hold the full width as collateral."""
    if (r := guard()):
        return r
    connection, uid, f = get_db(), g.user["id"], request.form
    asset = ASSETS.get(f.get("underlying", ""))
    try:
        kind, _, flag = (f.get("kind") or "").partition("|")
        action = f.get("action", "open")
        expiry, qty, width = int(f.get("expiry", "0")), int(f.get("contracts", "0")), int(f.get("width", "1"))
        credit = 1 if (flag or f.get("credit")) == "1" else 0
        if asset is None or asset.kind not in VOL or kind not in ("call", "put") or not 1 <= qty <= 100 or width not in (1, 2):
            raise ValueError("Choose a valid spread and a quantity from 1 to 100.")
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            acct, available = account(connection)
            stage = acct["stage"]
            if acct["session_closed"] or not stage < expiry < len(MARKET_STAGES):
                raise ValueError("That expiry is not available to trade.")
            if action == "close":
                row = connection.execute("SELECT * FROM option_spreads WHERE id = ? AND user_id = ?",
                                         (int(f.get("id", "0")), uid)).fetchone()
                if not row:
                    raise ValueError("Spread not found.")
                bid, ask = spread_edges(ASSETS[row["underlying"]], row, stage)
                proceeds = (-ask if row["credit"] else bid) * MULTIPLIER * row["contracts"]
                held_back = (row["high_strike"] - row["low_strike"]) * MULTIPLIER * row["contracts"] if row["credit"] else 0
                if proceeds < 0 and -proceeds > available + held_back:
                    raise ValueError("Your cash cannot cover the cost to buy that spread back.")
                if proceeds:
                    post_entry(connection, uid, proceeds, "option", f"Close {row['underlying']} {row['kind']} spread")
                connection.execute("DELETE FROM option_spreads WHERE id = ?", (row["id"],))
                flash(f"Closed the spread for {'-' if proceeds < 0 else ''}${abs(proceeds) / 100:,.2f}.", "success")
            else:
                ladder = strikes(asset, stage)
                mid = len(ladder) // 2
                lo, hi = (ladder[mid], ladder[min(mid + width, len(ladder) - 1)]) if kind == "call" else (
                    ladder[max(mid - width, 0)], ladder[mid])
                if lo >= hi:
                    raise ValueError("No strikes available for that spread.")
                row = {"kind": kind, "low_strike": lo, "high_strike": hi, "expiry_stage": expiry, "credit": credit}
                if connection.execute("SELECT 1 FROM option_spreads WHERE user_id = ? AND underlying = ? AND kind = ? AND low_strike = ? "
                                      "AND high_strike = ? AND expiry_stage = ? AND credit != ?",
                                      (uid, asset.symbol, kind, lo, hi, expiry, credit)).fetchone():
                    raise ValueError("Close your opposite spread on those strikes first.")
                bid, ask = spread_edges(asset, row, stage)
                if credit:
                    received, collateral = bid * MULTIPLIER * qty, (hi - lo) * MULTIPLIER * qty
                    if received < 1:
                        raise ValueError("That spread pays no credit right now.")
                    if collateral - received > available:
                        raise ValueError("Your buying power cannot cover the collateral for that spread.")
                    post_entry(connection, uid, received, "option", f"Open {qty} {asset.symbol} {kind} credit spread {lo}/{hi}")
                    note = f"Received ${received / 100:,.2f} and holding ${collateral / 100:,.2f} collateral. Max loss ${(collateral - received) / 100:,.2f}."
                else:
                    cost = ask * MULTIPLIER * qty
                    if cost > available:
                        raise ValueError("Your buying power cannot cover that debit.")
                    post_entry(connection, uid, -cost, "option", f"Open {qty} {asset.symbol} {kind} spread {lo}/{hi}")
                    note = f"Paid ${cost / 100:,.2f}. Max loss is the debit."
                connection.execute(
                    "INSERT INTO option_spreads (user_id, underlying, kind, low_strike, high_strike, expiry_stage, contracts, credit) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (user_id, underlying, kind, low_strike, high_strike, expiry_stage) "
                    "DO UPDATE SET contracts = contracts + excluded.contracts", (uid, asset.symbol, kind, lo, hi, expiry, qty, credit))
                flash(f"Opened {qty} {'credit' if credit else 'debit'} {kind} spread {lo / 100:,.2f}/{hi / 100:,.2f} on {asset.symbol}. {note}", "success")
            snapshot(connection, uid)
    except ValueError as error:
        flash(str(error) or "Invalid spread order.", "error")
    return redirect(url_for("derivs.options", symbol=asset.symbol if asset else None), code=303)


@derivs.post("/options/write")
def option_write():
    """Write (sell to open) a call or put and hold collateral, or buy a written option back."""
    if (r := guard()):
        return r
    connection, uid, f = get_db(), g.user["id"], request.form
    asset = ASSETS.get(f.get("underlying", ""))
    try:
        kind, action = f.get("kind"), f.get("action", "open")
        strike, expiry, qty = int(f.get("strike", "0")), int(f.get("expiry", "0")), int(f.get("contracts", "0"))
        if asset is None or asset.kind not in VOL or kind not in ("call", "put") or not 1 <= qty <= 100:
            raise ValueError("Choose a valid contract and a quantity from 1 to 100.")
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            acct, available = account(connection)
            stage = acct["stage"]
            if acct["session_closed"] or not stage < expiry < len(MARKET_STAGES):
                raise ValueError("That expiry is not available to trade.")
            bid, ask = quote(asset, kind, strike, expiry, stage)
            held = connection.execute("SELECT * FROM option_writes WHERE user_id = ? AND underlying = ? AND kind = ? "
                                      "AND strike = ? AND expiry_stage = ?", (uid, asset.symbol, kind, strike, expiry)).fetchone()
            if action == "close":
                if not held:
                    raise ValueError("You have not written that contract.")
                cost = ask * MULTIPLIER * held["contracts"]
                if cost > available + held["collateral"]:
                    raise ValueError("Your cash cannot cover the cost to buy that option back.")
                post_entry(connection, uid, -cost, "option", f"Buy back {asset.symbol} {kind} {strike}")
                connection.execute("DELETE FROM option_writes WHERE id = ?", (held["id"],))
                flash(f"Bought back the written {kind} for ${cost / 100:,.2f}.", "success")
            else:
                if strike not in strikes(asset, stage):
                    raise ValueError("That strike is not available.")
                received, collateral = bid * MULTIPLIER * qty, write_collateral(asset, kind, strike, stage, qty)
                if received < 1:
                    raise ValueError("That option pays no premium right now.")
                if collateral - received > available:
                    raise ValueError("Your buying power cannot cover the collateral for that option.")
                post_entry(connection, uid, received, "option", f"Write {qty} {asset.symbol} {kind} {strike}")
                if held:
                    connection.execute("UPDATE option_writes SET contracts = contracts + ?, collateral = collateral + ? WHERE id = ?",
                                       (qty, collateral, held["id"]))
                else:
                    connection.execute("INSERT INTO option_writes (user_id, underlying, kind, strike, expiry_stage, contracts, collateral) "
                                       "VALUES (?, ?, ?, ?, ?, ?, ?)", (uid, asset.symbol, kind, strike, expiry, qty, collateral))
                flash(f"Wrote {qty} {asset.symbol} {kind}(s): received ${received / 100:,.2f}, holding ${collateral / 100:,.2f} collateral. "
                      "Losses are limited to your cash.", "success")
            snapshot(connection, uid)
    except ValueError as error:
        flash(str(error) or "Invalid option order.", "error")
    return redirect(url_for("derivs.options", symbol=asset.symbol if asset else None), code=303)


@derivs.post("/options/trade")
def option_trade():
    if (r := guard()):
        return r
    connection, uid = get_db(), g.user["id"]
    f = request.form
    asset = ASSETS.get(f.get("underlying", ""))
    try:
        kind, action = f.get("kind"), f.get("action")
        strike, expiry = int(f.get("strike", "0")), int(f.get("expiry", "0"))
        qty = int(f.get("contracts", "0"))
        if (asset is None or asset.kind not in VOL or kind not in ("call", "put") or action not in ("buy", "sell")
                or not 1 <= qty <= 100):
            raise ValueError("Choose a valid contract and a quantity from 1 to 100.")
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            acct, available = account(connection)
            stage = acct["stage"]
            if acct["session_closed"] or not stage < expiry < len(MARKET_STAGES) or strike not in strikes(asset, stage) and action == "buy":
                raise ValueError("That contract is not available to trade.")
            bid, ask = quote(asset, kind, strike, expiry, stage)
            held = connection.execute(
                "SELECT id, contracts FROM option_positions WHERE user_id = ? AND underlying = ? AND kind = ? AND strike = ? "
                "AND expiry_stage = ?", (uid, asset.symbol, kind, strike, expiry)).fetchone()
            if action == "buy":
                cost = _buy_leg(connection, uid, asset, kind, strike, expiry, qty, stage, available)
                flash(f"Bought {qty} {asset.symbol} {kind}(s) for ${cost / 100:,.2f}.", "success")
            else:
                if not held or held["contracts"] < qty:
                    raise ValueError("You can only sell contracts you own.")
                proceeds = bid * MULTIPLIER * qty
                if proceeds:
                    post_entry(connection, uid, proceeds, "option", f"Sell {qty} {asset.symbol} {kind} {strike}")
                if held["contracts"] == qty:
                    connection.execute("DELETE FROM option_positions WHERE id = ?", (held["id"],))
                else:
                    connection.execute("UPDATE option_positions SET contracts = contracts - ? WHERE id = ?", (qty, held["id"]))
                flash(f"Sold {qty} contract(s) for ${proceeds / 100:,.2f}.", "success")
            snapshot(connection, uid)
    except ValueError as error:
        flash(str(error) or "Invalid option order.", "error")
    return redirect(url_for("derivs.options", symbol=asset.symbol if asset else None), code=303)


# ---- short selling -------------------------------------------------------------------------------------------
@derivs.route("/shorts", methods=["GET", "POST"])
def shorts():
    if (r := guard()):
        return r
    from . import parse_units  # noqa: PLC0415
    connection, uid = get_db(), g.user["id"]
    if request.method == "POST":
        action, symbol = request.form.get("action"), request.form.get("symbol", "")
        asset = ASSETS.get(symbol)
        try:
            if action == "toggle":
                with connection:
                    connection.execute("UPDATE users SET shorts_enabled = 1 - shorts_enabled WHERE id = ?", (uid,))
                flash("Short selling turned " + ("off" if g.user["shorts_enabled"] else "on") + " for your account.", "success")
                return redirect(url_for("derivs.shorts"), code=303)
            if asset is None or action not in ("short", "cover"):
                raise ValueError("Choose an instrument and an action.")
            if action == "short" and not g.user["shorts_enabled"]:
                raise ValueError("Short selling is turned off for your account. Turn it on below to open shorts.")
            if asset.kind == "Fund" and action == "short":
                raise ValueError("Mutual funds cannot be sold short.")
            units = parse_units(request.form.get("units", "").strip())
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                acct, available = account(connection)
                stage = acct["stage"]
                if acct["session_closed"] or not asset.listed(stage):
                    raise ValueError("That instrument is not available to trade.")
                price = asset.price(stage)
                held = connection.execute("SELECT * FROM short_positions WHERE user_id = ? AND symbol = ?", (uid, symbol)).fetchone()
                if action == "short":
                    held_long = connection.execute("SELECT units FROM positions WHERE user_id = ? AND symbol = ?", (uid, symbol)).fetchone()
                    if held_long:
                        raise ValueError("Sell your long position before shorting the same instrument.")
                    proceeds = total_cents(price, units)
                    collateral = proceeds * SHORT_MARGIN // 100
                    if proceeds == 0 or collateral - proceeds > available:
                        raise ValueError("Short selling needs cash for 50% initial margin. Try a smaller size.")
                    post_entry(connection, uid, proceeds, "short", f"Short {symbol}")
                    if held:
                        avg = (held["entry_price"] * held["units"] + price * units) // (held["units"] + units)
                        connection.execute("UPDATE short_positions SET units = units + ?, entry_price = ?, collateral = collateral + ? WHERE id = ?",
                                           (units, avg, collateral, held["id"]))
                    else:
                        connection.execute("INSERT INTO short_positions (user_id, symbol, units, entry_price, collateral) VALUES (?, ?, ?, ?, ?)",
                                           (uid, symbol, units, price, collateral))
                    flash(f"Shorted {units / 1000:g} {symbol} at ${price / 100:,.2f}. Auto-cover at ${price * LIQUIDATE_AT / 10000:,.2f}.", "success")
                else:
                    if not held or held["units"] < units:
                        raise ValueError("You can only cover units you are short.")
                    cost = total_cents(price, units)
                    if cost > acct["cash"]:
                        raise ValueError("Not enough cash to cover.")
                    post_entry(connection, uid, -cost, "short", f"Cover {symbol}")
                    if held["units"] == units:
                        connection.execute("DELETE FROM short_positions WHERE id = ?", (held["id"],))
                    else:
                        release = held["collateral"] * units // held["units"]
                        connection.execute("UPDATE short_positions SET units = units - ?, collateral = collateral - ? WHERE id = ?",
                                           (units, release, held["id"]))
                    gain = total_cents(held["entry_price"], units) - cost
                    flash(f"Covered {units / 1000:g} {symbol} for ${cost / 100:,.2f}. Realized {'gain' if gain >= 0 else 'loss'}: ${abs(gain) / 100:,.2f} (sold at ${held['entry_price'] / 100:,.2f}, bought back at ${price / 100:,.2f}).", "success")
                snapshot(connection, uid)
        except ValueError as error:
            flash(str(error), "error")
        return redirect(url_for("derivs.shorts"), code=303)
    stage = g.user["stage"]
    rows = []
    for r_ in connection.execute("SELECT * FROM short_positions WHERE user_id = ? ORDER BY id", (uid,)):
        price = ASSETS[r_["symbol"]].price(stage)
        rows.append({**dict(r_), "price": price, "pnl": total_cents(r_["entry_price"], r_["units"]) - total_cents(price, r_["units"]),
                     "stop": r_["entry_price"] * LIQUIDATE_AT // 100,
                     "warn": price * 100 >= r_["entry_price"] * MARGIN_WARN})
    return render_template("shorts.html", rows=rows, assets=[a for a in ASSETS.values() if a.listed(stage) and a.kind != "Fund"], margin=SHORT_MARGIN, enabled=bool(g.user["shorts_enabled"]))


# ---- chart wall ----------------------------------------------------------------------------------------------
DEFAULT_WALL = ("AAPL", "BTC", "CL", "GC", "EURUSD", "SPY")


@derivs.get("/charts")
def charts():
    if (r := guard()):
        return r
    stage = g.user["stage"]
    from .watchlist import symbols as watched_symbols  # noqa: PLC0415
    picked = [s for s in request.args.getlist("s") if s in ASSETS and ASSETS[s].listed(stage)][:9]
    if not picked:
        picked = [s for s in watched_symbols(get_db(), g.user["id"]) if s in ASSETS and ASSETS[s].listed(stage)][:6] or list(DEFAULT_WALL)
    return render_template("charts.html", tiles=[ASSETS[s] for s in picked], picked=picked,
                           assets=[a for a in ASSETS.values() if a.listed(stage)])
