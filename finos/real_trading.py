"""Real-market paper trading mode using sourced quotes and order books (virtual money only)."""

import json
import math
import re
from datetime import datetime, timezone
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
from urllib.parse import urlsplit

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from .db import get_db
from .learning_exercises import record_skill
from .market_data import MarketDataError, infer_asset_class
from .real_core import (
    MAX_QUOTE_AGE_SECONDS, REAL_FEE_BPS, REAL_SLIPPAGE_BPS, REAL_SPREAD_BPS,
    amount_minor, fee_minor, price_micro, source_summary,
)

real_trading = Blueprint("real_trading", __name__, url_prefix="/real-trading")
STARTING_USD_MINOR = 1_000_000
ORDER_TYPES = ("market", "limit", "stop_loss", "stop_limit")


@real_trading.before_request
def require_account():
    if g.user is None:
        return redirect(url_for("login"))
    return None


def engine():
    override = current_app.config.get("MARKET_DATA_ENGINE")
    if override is not None:
        return override
    from . import market_data_engine  # noqa: PLC0415
    return market_data_engine()


def parse_units(raw):
    if not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,3})?", str(raw or "").strip()):
        raise ValueError("Enter a positive quantity with up to three decimal places.")
    whole, _, fraction = str(raw).strip().partition(".")
    units = int(whole) * 1000 + int(fraction.ljust(3, "0"))
    if not 0 < units <= 100_000_000_000:
        raise ValueError("Quantity must be greater than zero and at most 100,000,000 units.")
    return units


def parse_price(raw):
    if not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,6})?", str(raw or "").strip()):
        raise ValueError("Enter a positive price with up to six decimal places.")
    value = Decimal(str(raw).strip())
    if value <= 0:
        raise ValueError("Price must be positive.")
    return int((value * 1_000_000).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def format_units(units):
    return f"{units / 1000:,.3f}".rstrip("0").rstrip(".")


def ensure_wallets(connection, uid):
    exists = connection.execute("SELECT 1 FROM real_wallets WHERE user_id = ?", (uid,)).fetchone()
    if not exists:
        connection.execute(
            "INSERT INTO real_wallets (user_id, currency, cash_minor) VALUES (?, 'USD', ?)",
            (uid, STARTING_USD_MINOR),
        )
    return connection.execute(
        "SELECT currency, cash_minor FROM real_wallets WHERE user_id = ? ORDER BY currency", (uid,),
    ).fetchall()


def quote_freshness(meta):
    raw = (meta or {}).get("as_of")
    stamp = None
    if raw:
        try:
            text = str(raw).replace("Z", "+00:00")
            stamp = datetime.fromisoformat(text)
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
        except ValueError:
            stamp = None
    now = datetime.now(timezone.utc)
    age_seconds = (now - stamp).total_seconds() if stamp else None
    stale = age_seconds is None or age_seconds < -300 or age_seconds > MAX_QUOTE_AGE_SECONDS
    missing_timestamp = stamp is None
    status = (meta or {}).get("market_status") or "unknown"
    label = "real-time" if (meta or {}).get("realtime") else "delayed/EOD" if (meta or {}).get("delayed") else status
    return {
        "timestamp": raw, "age_seconds": round(age_seconds, 1) if age_seconds is not None else None,
        "stale": stale, "missing_timestamp": missing_timestamp, "status": status, "freshness_label": label,
        "market_closed_note": "Quote may reflect the last session close or a delayed price; simulated fills use this sourced price.",
    }


def _convert_native_to_usd(engine_obj, amount_minor_value, currency):
    if currency == "USD":
        return amount_minor_value, None
    result = engine_obj.convert(amount_minor_value / 100, currency, "USD")
    converted = int((Decimal(str(result["data"]["converted"])) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return converted, result["meta"]


def _ensure_native_cash(connection, uid, engine_obj, currency, needed_minor):
    wallet = connection.execute(
        "SELECT cash_minor FROM real_wallets WHERE user_id = ? AND currency = ?", (uid, currency),
    ).fetchone()
    available = wallet["cash_minor"] if wallet else 0
    if available >= needed_minor:
        return None
    shortfall = needed_minor - available
    if currency == "USD":
        raise ValueError("Insufficient virtual USD cash for this order.")
    usd_row = connection.execute(
        "SELECT cash_minor FROM real_wallets WHERE user_id = ? AND currency = 'USD'", (uid,),
    ).fetchone()
    usd_available = usd_row["cash_minor"] if usd_row else 0
    if usd_available <= 0:
        raise ValueError(f"Insufficient virtual cash in {currency} or USD for this order.")
    conversion = engine_obj.convert(shortfall / 100, currency, "USD")
    converted = conversion["data"]["converted"]
    usd_needed = int((Decimal(str(converted)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if usd_needed <= 0:
        raise ValueError("Conversion is below one cent.")
    if usd_needed > usd_available:
        raise ValueError("Insufficient virtual USD cash to convert for this order.")
    connection.execute("UPDATE real_wallets SET cash_minor = cash_minor - ?, updated_at = CURRENT_TIMESTAMP "
                       "WHERE user_id = ? AND currency = 'USD'", (usd_needed, uid))
    connection.execute(
        "INSERT INTO real_wallets (user_id, currency, cash_minor, updated_at) VALUES (?, ?, ?, CURRENT_TIMESTAMP) "
        "ON CONFLICT(user_id, currency) DO UPDATE SET cash_minor = cash_minor + excluded.cash_minor, "
        "updated_at = CURRENT_TIMESTAMP", (uid, currency, shortfall),
    )
    return {"from": currency, "to": "USD", "native_amount_minor": shortfall, "usd_amount_minor": usd_needed,
            "rate": conversion["data"]["rate"], "source": source_summary(conversion["meta"])}


def _order_book_fill(engine_obj, symbol, side, units):
    try:
        book = engine_obj.order_book(symbol, 50)
    except MarketDataError:
        return None
    meta = book.get("meta") or {}
    if meta.get("is_synthetic") or quote_freshness(meta)["stale"]:
        return None
    data = book.get("data") or {}
    levels = data.get("asks") if side == "buy" else data.get("bids")
    if not levels:
        return None
    remaining = units
    total_value_minor = 0
    consumed = 0
    used_levels = []
    for level in levels:
        try:
            level_price, level_size = float(level[0]), float(level[1])
        except (TypeError, ValueError, IndexError):
            continue
        if not (math.isfinite(level_price) and math.isfinite(level_size)) or level_price <= 0 or level_size <= 0:
            continue
        level_units = min(remaining, int((Decimal(str(level_size)) * 1000).quantize(Decimal("1"), rounding=ROUND_FLOOR)))
        if level_units <= 0:
            continue
        level_price_micro = price_micro(level_price)
        value_minor = amount_minor(level_price_micro, level_units)
        total_value_minor += value_minor
        consumed += level_units
        remaining -= level_units
        used_levels.append({"price": level_price, "size": level_size, "units_milliunits": level_units,
                            "value_minor": value_minor})
        if remaining <= 0:
            break
    if consumed <= 0:
        return None
    return {"units": consumed, "notional_minor": total_value_minor, "levels": used_levels,
            "price_micro": int(Decimal(str(total_value_minor * 10_000_000 / consumed)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)),
            "meta": source_summary(meta), "raw_meta": meta}


def _quote_snapshot(quote_result):
    meta = quote_result.get("meta") or {}
    data = quote_result.get("data") or {}
    if meta.get("is_synthetic"):
        raise ValueError("Synthetic data cannot be used in real-market paper trading.")
    if data.get("price") is None:
        raise ValueError("The provider returned no usable quote price.")
    if not (data.get("currency") or meta.get("currency")):
        raise ValueError("Quote currency is unavailable.")
    price_micro(data["price"])
    return data, meta


def _try_fill_order(connection, uid, engine_obj, order, quote_result):
    data, meta = _quote_snapshot(quote_result)
    freshness = quote_freshness(meta)
    if freshness["stale"]:
        return {"status": "open", "note": "Quote is stale; order remains open until a fresh quote is available."}
    quote_micro = price_micro(data["price"])
    side = order["side"]
    order_type = order["order_type"]
    limit_micro = order["limit_price_micro"]
    stop_micro = order["stop_price_micro"]
    triggered = bool(order["triggered"])
    should_fill = False
    if order_type == "market":
        should_fill = True
    elif order_type == "limit":
        should_fill = quote_micro <= limit_micro if side == "buy" else quote_micro >= limit_micro
    elif order_type in ("stop_loss", "stop_limit"):
        if not triggered:
            triggered = quote_micro >= stop_micro if side == "buy" else quote_micro <= stop_micro
        if triggered:
            if order_type == "stop_loss":
                should_fill = True
            else:
                should_fill = quote_micro <= limit_micro if side == "buy" else quote_micro >= limit_micro
    if not should_fill:
        if triggered:
            with connection:
                connection.execute("UPDATE real_orders SET triggered=1 WHERE id=? AND user_id=? AND status='open'",
                                   (order["id"], uid))
        return {"status": "open", "note": "Order conditions are not met yet."}

    units_to_fill = order["units_milliunits"]
    fill_model = "sourced_quote"
    assumptions = {
        "fee_bps": REAL_FEE_BPS, "spread_bps": REAL_SPREAD_BPS, "slippage_bps": REAL_SLIPPAGE_BPS,
        "disclaimer": "Simulated paper fill based on sourced market data and disclosed assumptions; it is not an actual exchange execution.",
    }
    book_fill = None
    if order["asset_class"] == "crypto" and order_type in ("market", "stop_loss"):
        book_fill = _order_book_fill(engine_obj, order["symbol"], side, units_to_fill)
    if book_fill and book_fill["raw_meta"].get("currency") not in (None, order["currency"]):
        book_fill = None
    if book_fill:
        units_to_fill = book_fill["units"]
        notional_minor = book_fill["notional_minor"]
        exec_micro = book_fill["price_micro"]
        fill_model = "sourced_order_book"
        assumptions["order_book"] = book_fill["levels"]
        assumptions["order_book_source"] = book_fill["meta"]
    else:
        bps = REAL_SPREAD_BPS + REAL_SLIPPAGE_BPS
        exec_micro = quote_micro * (10000 + bps if side == "buy" else 10000 - bps) // 10000
        if order_type in ("limit", "stop_limit") and limit_micro:
            exec_micro = min(exec_micro, limit_micro) if side == "buy" else max(exec_micro, limit_micro)
        notional_minor = amount_minor(exec_micro, units_to_fill)
        if order["asset_class"] == "crypto":
            assumptions["note"] = "Order book unavailable or insufficient; fell back to sourced quote with simulated slippage."
    fee = fee_minor(notional_minor)
    currency = (data.get("currency") or meta.get("currency") or order["currency"] or "USD").upper()
    if currency != order["currency"]:
        raise ValueError("Quote currency changed. Cancel the order and check the instrument.")
    fx_info = None
    realized = None
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            # A refresh can race cancellation or another refresh while fetching a quote.
            current = connection.execute("SELECT status FROM real_orders WHERE id=? AND user_id=?",
                                         (order["id"], uid)).fetchone()
            if not current or current["status"] != "open":
                raise ValueError("This order is no longer open.")
            if notional_minor >= 10**18:
                raise ValueError("This order exceeds the paper trading limit.")
            if notional_minor <= 0:
                raise ValueError("Trade value is below one minor unit.")
            existing = connection.execute("SELECT currency, asset_class FROM real_positions WHERE user_id=? AND symbol=?",
                                          (uid, order["symbol"])).fetchone()
            if existing and (existing["currency"] != currency or existing["asset_class"] != order["asset_class"]):
                raise ValueError("The instrument or currency differs from the held position.")
            if side == "buy":
                total_cost = notional_minor + fee
                fx_info = _ensure_native_cash(connection, uid, engine_obj, currency, total_cost)
                connection.execute(
                    "UPDATE real_wallets SET cash_minor = cash_minor - ?, updated_at = CURRENT_TIMESTAMP "
                    "WHERE user_id = ? AND currency = ?", (total_cost, uid, currency),
                )
                position = connection.execute(
                    "SELECT * FROM real_positions WHERE user_id = ? AND symbol = ?", (uid, order["symbol"]),
                ).fetchone()
                if position:
                    new_units = position["units_milliunits"] + units_to_fill
                    new_basis = position["cost_basis_minor"] + total_cost
                    connection.execute(
                        "UPDATE real_positions SET asset_class = ?, currency = ?, units_milliunits = ?, "
                        "cost_basis_minor = ?, last_price_micro = ?, last_quote_at = ?, last_quote_meta = ?, "
                        "updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND symbol = ?",
                        (order["asset_class"], currency, new_units, new_basis, quote_micro,
                         meta.get("as_of") or meta.get("fetched_at"), json.dumps(source_summary(meta)),
                         uid, order["symbol"]),
                    )
                else:
                    connection.execute(
                        "INSERT INTO real_positions (user_id, symbol, asset_class, currency, units_milliunits, "
                        "cost_basis_minor, realized_pnl_minor, last_price_micro, last_quote_at, last_quote_meta) "
                        "VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?)",
                        (uid, order["symbol"], order["asset_class"], currency, units_to_fill, total_cost,
                         quote_micro, meta.get("as_of") or meta.get("fetched_at"), json.dumps(source_summary(meta))),
                    )
            else:
                position = connection.execute(
                    "SELECT * FROM real_positions WHERE user_id = ? AND symbol = ?", (uid, order["symbol"]),
                ).fetchone()
                if position is None or position["units_milliunits"] < units_to_fill:
                    raise ValueError("Insufficient paper holdings to sell this quantity.")
                if units_to_fill == position["units_milliunits"]:
                    removed_basis = position["cost_basis_minor"]
                else:
                    removed_basis = (position["cost_basis_minor"] * units_to_fill * 2 + position["units_milliunits"]) // (
                        2 * position["units_milliunits"])
                realized = notional_minor - fee - removed_basis
                remaining_units = position["units_milliunits"] - units_to_fill
                remaining_basis = position["cost_basis_minor"] - removed_basis
                if remaining_units:
                    connection.execute(
                        "UPDATE real_positions SET units_milliunits = ?, cost_basis_minor = ?, realized_pnl_minor = "
                        "realized_pnl_minor + ?, last_price_micro = ?, last_quote_at = ?, last_quote_meta = ?, "
                        "updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND symbol = ?",
                        (remaining_units, remaining_basis, realized, quote_micro,
                         meta.get("as_of") or meta.get("fetched_at"), json.dumps(source_summary(meta)),
                         uid, order["symbol"]),
                    )
                else:
                    connection.execute("DELETE FROM real_positions WHERE user_id = ? AND symbol = ?", (uid, order["symbol"]))
                net_proceeds = notional_minor - fee
                connection.execute(
                    "INSERT INTO real_wallets (user_id, currency, cash_minor, updated_at) VALUES (?, ?, ?, CURRENT_TIMESTAMP) "
                    "ON CONFLICT(user_id, currency) DO UPDATE SET cash_minor = cash_minor + excluded.cash_minor, "
                    "updated_at = CURRENT_TIMESTAMP", (uid, currency, net_proceeds),
                )
            if fx_info:
                assumptions["currency_conversion"] = fx_info
            if order["order_type"] == "limit" and side == "buy":
                assumptions["limit_price_micro"] = limit_micro
            if order["order_type"] == "limit" and side == "sell":
                assumptions["limit_price_micro"] = limit_micro
            meta_record = {
                "quote": source_summary(meta), "freshness": freshness, "fill_model": fill_model,
                "assumptions": assumptions, "quote_data": {
                    "price": data.get("price"), "currency": data.get("currency"),
                    "timestamp": data.get("timestamp"), "name": data.get("name"),
                },
            }
            status = "filled" if units_to_fill == order["units_milliunits"] else "partial"
            connection.execute(
                "UPDATE real_orders SET status = ?, filled_units = ?, fill_price_micro = ?, fee_minor = ?, "
                "executed_at = CURRENT_TIMESTAMP, meta_json = ? WHERE id = ?",
                (status, units_to_fill, exec_micro, fee, json.dumps(meta_record), order["id"]),
            )
            connection.execute(
                "INSERT INTO real_fills (order_id, user_id, symbol, side, units_milliunits, price_micro, currency, "
                "fee_minor, realized_pnl_minor, fx_from, fx_rate_micro, fx_source, meta_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (order["id"], uid, order["symbol"], side, units_to_fill, exec_micro, currency, fee, realized,
                 fx_info["from"] if fx_info else None,
                 int(Decimal(str(fx_info["rate"] * 1_000_000)).quantize(Decimal("1"))) if fx_info else None,
                 fx_info["source"]["provider"] if fx_info else None, json.dumps(meta_record)),
            )
            record_skill(connection, uid, "real-trading", True)
        return {
            "status": status, "units": units_to_fill, "price_micro": exec_micro, "notional_minor": notional_minor,
            "fee_minor": fee, "currency": currency, "realized_pnl_minor": realized, "meta": meta_record,
            "note": "Filled using sourced market data and simulated assumptions; not an actual exchange execution.",
        }
    except ValueError as exc:
        with connection:
            connection.execute(
                "UPDATE real_orders SET status = 'rejected', triggered = ?, executed_at = CURRENT_TIMESTAMP, "
                "meta_json = ? WHERE id = ? AND user_id = ? AND status='open'",
                (1 if triggered else 0, json.dumps({"rejection": str(exc)}), order["id"], uid),
            )
        raise


def place_order(connection, uid, engine_obj, *, symbol, asset_class, side, order_type, units, limit_price=None,
                stop_price=None, order_key, expected_currency=None):
    if side not in ("buy", "sell") or order_type not in ORDER_TYPES:
        raise ValueError("Choose a valid side and order type.")
    if not re.fullmatch("[0-9a-f]{32}", order_key or ""):
        raise ValueError("Open the order ticket again to get a valid order key.")
    if connection.execute("SELECT 1 FROM real_orders WHERE user_id = ? AND order_key = ?",
                          (uid, order_key)).fetchone():
        raise ValueError("That order was already submitted.")
    if order_type in ("limit", "stop_limit") and not limit_price:
        raise ValueError("Enter a limit price for this order type.")
    if order_type in ("stop_loss", "stop_limit") and not stop_price:
        raise ValueError("Enter a stop price for this order type.")
    kind = infer_asset_class(symbol, asset_class)
    quote_result = engine_obj.quote(symbol, kind)
    data, meta = _quote_snapshot(quote_result)
    freshness = quote_freshness(meta)
    if freshness["stale"]:
        raise ValueError("The available quote is stale; refresh market data before placing an order.")
    currency = (data.get("currency") or meta.get("currency") or "USD").upper()
    if expected_currency and currency != expected_currency:
        raise ValueError("The quote currency differs from the approved currency.")
    if not re.fullmatch("[A-Z]{3}", currency):
        raise ValueError("The provider did not supply a valid quote currency.")
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute("SELECT 1 FROM real_orders WHERE user_id=? AND order_key=?", (uid,order_key)).fetchone():
            raise ValueError("That order was already submitted.")
        if side == "sell":
            held = connection.execute("SELECT units_milliunits FROM real_positions WHERE user_id=? AND symbol=?",
                                      (uid, symbol.upper())).fetchone()
            if not held or held[0] < units:
                raise ValueError("Insufficient paper holdings to sell this quantity.")
        ensure_wallets(connection, uid)
        order_id = connection.execute(
            "INSERT INTO real_orders (user_id, order_key, symbol, asset_class, side, order_type, units_milliunits, "
            "limit_price_micro, stop_price_micro, currency, meta_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (uid, order_key, str(symbol).upper(), kind, side, order_type, units, limit_price, stop_price, currency,
             json.dumps({"submitted_quote": source_summary(meta), "freshness": freshness})),
        ).lastrowid
    order = connection.execute("SELECT * FROM real_orders WHERE id = ?", (order_id,)).fetchone()
    fill = _try_fill_order(connection, uid, engine_obj, order, quote_result)
    return order_id, fill


def refresh_quotes(connection, uid, engine_obj):
    positions = connection.execute(
        "SELECT * FROM real_positions WHERE user_id = ? AND units_milliunits > 0", (uid,),
    ).fetchall()
    updated, errors = 0, []
    for position in positions:
        try:
            result = engine_obj.quote(position["symbol"], position["asset_class"])
            data, meta = _quote_snapshot(result)
            if quote_freshness(meta)["stale"]:
                raise ValueError("Kept previous mark because the quote is stale.")
            if (data.get("currency") or meta.get("currency") or "").upper() != position["currency"]:
                raise ValueError("Kept previous mark because the quote currency changed.")
            with connection:
                connection.execute(
                    "UPDATE real_positions SET last_price_micro = ?, last_quote_at = ?, last_quote_meta = ?, "
                    "updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND symbol = ?",
                    (price_micro(data["price"]), meta.get("as_of") or meta.get("fetched_at"),
                     json.dumps(source_summary(meta)), uid, position["symbol"]),
                )
            updated += 1
        except Exception as error:  # noqa: BLE001
            errors.append(f"{position['symbol']}: {error}")
    return updated, errors


def check_orders(connection, uid, engine_obj):
    orders = connection.execute(
        "SELECT * FROM real_orders WHERE user_id = ? AND status = 'open' ORDER BY id", (uid,),
    ).fetchall()
    results = []
    for order in orders:
        try:
            quote_result = engine_obj.quote(order["symbol"], order["asset_class"])
            fill = _try_fill_order(connection, uid, engine_obj, order, quote_result)
            results.append((order["symbol"], fill.get("status"), fill.get("note", "Updated.")))
        except Exception as error:  # noqa: BLE001
            results.append((order["symbol"], "error", str(error)))
    return results


def portfolio_summary(connection, uid, engine_obj):
    wallets = ensure_wallets(connection, uid)
    positions = connection.execute(
        "SELECT * FROM real_positions WHERE user_id = ? AND units_milliunits > 0 ORDER BY symbol", (uid,),
    ).fetchall()
    total_usd = 0
    conversion_notes = []
    wallet_rows = []
    for wallet in wallets:
        currency, cash = wallet["currency"], wallet["cash_minor"]
        try:
            usd, meta = _convert_native_to_usd(engine_obj, cash, currency)
            conversion_notes.append({"currency": currency, "rate_source": source_summary(meta) if meta else None})
        except Exception as error:  # noqa: BLE001
            usd = None
            conversion_notes.append({"currency": currency, "error": str(error)})
        if usd is not None:
            total_usd += usd
        wallet_rows.append({"currency": currency, "cash_minor": cash, "usd_minor": usd})
    position_rows = []
    for position in positions:
        last_price = position["last_price_micro"]
        native_value = amount_minor(last_price, position["units_milliunits"]) if last_price else None
        unrealized = (native_value - position["cost_basis_minor"]) if native_value is not None else None
        try:
            usd_value, meta = _convert_native_to_usd(engine_obj, native_value, position["currency"]) if native_value is not None else (None, None)
        except Exception as error:  # noqa: BLE001
            usd_value = None
            conversion_notes.append({"currency": position["currency"], "error": str(error)})
        if usd_value is not None:
            total_usd += usd_value
        try:
            quote_meta = json.loads(position["last_quote_meta"] or "{}")
        except ValueError:
            quote_meta = {}
        freshness = quote_freshness(quote_meta)
        position_rows.append({
            **dict(position), "native_value_minor": native_value, "unrealized_minor": unrealized,
            "usd_value_minor": usd_value, "quote_meta": quote_meta, "freshness": freshness,
            "units_display": format_units(position["units_milliunits"]),
        })
    orders = connection.execute(
        "SELECT * FROM real_orders WHERE user_id = ? ORDER BY id DESC LIMIT 30", (uid,),
    ).fetchall()
    fills = connection.execute(
        "SELECT f.*, o.order_type FROM real_fills f JOIN real_orders o ON o.id = f.order_id "
        "WHERE f.user_id = ? ORDER BY f.id DESC LIMIT 25", (uid,),
    ).fetchall()
    parsed_fills = []
    for fill in fills:
        try:
            details = json.loads(fill["meta_json"] or "{}")
        except ValueError:
            details = {}
        parsed_fills.append({**dict(fill), "details": details})
    return {
        "wallets": wallet_rows, "positions": position_rows, "orders": orders, "fills": parsed_fills,
        "total_usd_minor": total_usd, "conversion_notes": conversion_notes,
        "assumptions": {"fee_bps": REAL_FEE_BPS, "spread_bps": REAL_SPREAD_BPS, "slippage_bps": REAL_SLIPPAGE_BPS},
    }


@real_trading.get("")
@real_trading.get("/")
def portfolio():
    connection = get_db()
    uid = g.user["id"]
    with connection:
        ensure_wallets(connection, uid)
    quote = quote_error = None
    symbol = request.args.get("symbol", "").strip()[:40]
    asset_class = request.args.get("asset_class", "").strip()[:20] or None
    if request.args.get("fetch") == "quote" and symbol:
        try:
            quote_result = engine().quote(symbol, asset_class)
            data, meta = _quote_snapshot(quote_result)
            quote = {"data": data, "meta": source_summary(meta), "freshness": quote_freshness(meta),
                     "raw_meta": meta, "schedule": session_status(meta, {**data, "asset_class": infer_asset_class(symbol, asset_class)})}
        except Exception as error:  # noqa: BLE001
            quote_error = str(error)
    summary = portfolio_summary(connection, uid, engine())
    return render_template("real_trading.html", summary=summary, quote=quote, quote_error=quote_error,
                           symbol=symbol, asset_class=asset_class or "", order_key=__import__("secrets").token_hex(16),
                           order_types=ORDER_TYPES, starting_usd_minor=STARTING_USD_MINOR,
                           fee_bps=REAL_FEE_BPS, spread_bps=REAL_SPREAD_BPS, slippage_bps=REAL_SLIPPAGE_BPS)


@real_trading.post("/order")
def order(proposal=None):
    fields = proposal if proposal is not None else request.form
    connection = get_db()
    uid = g.user["id"]
    symbol = fields.get("symbol", "").strip()[:40]
    asset_class = fields.get("asset_class", "").strip()[:20] or None
    side = fields.get("side", "")
    order_type = fields.get("order_type", "market")
    order_key = proposal["order_id"] if proposal else fields.get("order_key", "")
    try:
        units = parse_units(fields.get("units"))
        limit_price = parse_price(fields.get("limit_price")) if fields.get("limit_price", "").strip() else None
        stop_price = parse_price(fields.get("stop_price")) if fields.get("stop_price", "").strip() else None
        if not symbol:
            raise ValueError("Enter a market symbol.")
        order_id, result = place_order(
            connection, uid, engine(), symbol=symbol, asset_class=asset_class, side=side,
            order_type=order_type, units=units, limit_price=limit_price, stop_price=stop_price, order_key=order_key,
            expected_currency="USD" if proposal else None,
        )
        if result["status"] == "open":
            flash(f"Order #{order_id} is open. {result.get('note', '')}", "success")
        else:
            flash(
                f"Paper {side} filled for {format_units(result['units'])} {symbol.upper()} at "
                f"{result['price_micro'] / 1_000_000:,.6f} {result['currency']} · fee "
                f"{result['fee_minor'] / 100:,.2f} {result['currency']}. {result['note']}",
                "success",
            )
    except (ValueError, MarketDataError) as error:
        flash(str(error), "error")
    return redirect(url_for("real_trading.portfolio"), code=303)


@real_trading.post("/refresh")
def refresh():
    connection = get_db()
    try:
        updated, errors = refresh_quotes(connection, g.user["id"], engine())
        message = f"Refreshed {updated} position quote(s)."
        if errors:
            message += " Errors: " + "; ".join(errors[:3])
            flash(message, "error")
        else:
            flash(message, "success")
    except Exception as error:  # noqa: BLE001
        flash(f"Quote refresh failed: {error}", "error")
    return redirect(url_for("real_trading.portfolio"), code=303)


@real_trading.post("/orders/check")
def check():
    connection = get_db()
    try:
        results = check_orders(connection, g.user["id"], engine())
        if not results:
            flash("There are no open orders to check.", "success")
        else:
            flash("; ".join(f"{symbol}: {status} {note}" for symbol, status, note in results[:6]), "success")
    except Exception as error:  # noqa: BLE001
        flash(f"Order check failed: {error}", "error")
    return redirect(url_for("real_trading.portfolio"), code=303)


@real_trading.post("/orders/<int:order_id>/cancel")
def cancel(order_id):
    connection = get_db()
    with connection:
        changed = connection.execute(
            "UPDATE real_orders SET status = 'cancelled', executed_at = CURRENT_TIMESTAMP "
            "WHERE id = ? AND user_id = ? AND status = 'open'", (order_id, g.user["id"]),
        ).rowcount
    if not changed:
        abort(404)
    flash("Paper order cancelled.", "success")
    return redirect(url_for("real_trading.portfolio"), code=303)


@real_trading.post("/convert")
def convert_currency():
    connection = get_db()
    uid = g.user["id"]
    try:
        source = request.form.get("from_currency", "").strip().upper()
        target = request.form.get("to_currency", "").strip().upper()
        if len(source) != 3 or len(target) != 3 or not source.isalpha() or not target.isalpha() or source == target:
            raise ValueError("Choose two distinct three-letter currencies.")
        units = parse_units(request.form.get("amount", "0"))
        amount = (units * 100 + 500) // 1000
        if amount <= 0:
            raise ValueError("Enter a positive amount in the source currency.")
        with connection:
            ensure_wallets(connection, uid)
            wallet = connection.execute(
                "SELECT cash_minor FROM real_wallets WHERE user_id = ? AND currency = ?", (uid, source),
            ).fetchone()
            if not wallet or wallet["cash_minor"] < amount:
                raise ValueError(f"Insufficient virtual {source} cash.")
            result = engine().convert(amount / 100, source, target)
            converted_minor = int((Decimal(str(result["data"]["converted"])) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            connection.execute(
                "UPDATE real_wallets SET cash_minor = cash_minor - ?, updated_at = CURRENT_TIMESTAMP "
                "WHERE user_id = ? AND currency = ?", (amount, uid, source),
            )
            connection.execute(
                "INSERT INTO real_wallets (user_id, currency, cash_minor, updated_at) VALUES (?, ?, ?, CURRENT_TIMESTAMP) "
                "ON CONFLICT(user_id, currency) DO UPDATE SET cash_minor = cash_minor + excluded.cash_minor, "
                "updated_at = CURRENT_TIMESTAMP", (uid, target, converted_minor),
            )
            meta = source_summary(result["meta"])
        flash(f"Converted {amount / 100:,.2f} {source} to {converted_minor / 100:,.2f} {target} "
              f"at rate {result['data']['rate']} ({meta['provider']}, {meta['as_of']}).", "success")
    except Exception as error:  # noqa: BLE001
        flash(f"Currency conversion failed: {error}", "error")
    return redirect(url_for("real_trading.portfolio"), code=303)


def session_status(meta, data, now=None):
    """Venue schedule only. A provider outage or trading halt can override scheduled hours."""
    if data.get("asset_class") == "crypto":
        return "Crypto · normally 24/7"
    venue = str(meta.get("exchange") or data.get("exchange") or "").upper()
    calendar = {"NYQ": "XNYS", "NYSE": "XNYS", "XNYS": "XNYS", "NMS": "XNYS", "NGM": "XNYS",
                "NCM": "XNYS", "XNAS": "XNYS", "NASDAQ": "XNYS", "LSE": "XLON", "XLON": "XLON",
                "HKG": "XHKG", "XHKG": "XHKG", "JPX": "XTKS", "XTKS": "XTKS"}.get(venue)
    if not calendar:
        return "Schedule unavailable"
    try:
        import exchange_calendars as calendars
        instant = (now or datetime.now(timezone.utc)).replace(second=0, microsecond=0)
        opened = calendars.get_calendar(calendar, side="left").is_open_on_minute(instant)
    except (ImportError, ValueError, KeyError):
        return "Schedule unavailable"
    return f"{venue} · scheduled {'open' if opened else 'closed'} ({calendar} regular hours)"
