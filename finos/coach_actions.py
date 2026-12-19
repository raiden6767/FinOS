"""Turn an untrusted tutoring suggestion into one short-lived, user-reviewed action."""
import re
import secrets

from flask import current_app, g
from itsdangerous import URLSafeTimedSerializer

from .content import ASSETS, MARKET_STAGES
from .db import get_db
from .fees import execution_fee, total_cents
from .spot import check_resources, held_units


def signer():
    return URLSafeTimedSerializer(current_app.secret_key, salt="finos-coach-confirm-v1")


_SMALL_NUMBERS = dict(zip(
    "one two three four five six seven eight nine ten".split(), map(str, range(1, 11))
))
_AMOUNT = r"(?:[0-9]+(?:\.[0-9]+)?|" + "|".join(_SMALL_NUMBERS) + ")"
_LIMIT_PREFIX = re.compile(
    r"(?:(?:submit|place|create|put in|execute) (?:a |an |the )?)?"
    r"(?:(?P<mode>virtual|synthetic|paper) )?"
    r"(?:(?P<side>buy|sell) limit(?: order)?|limit order to (?P<verb>buy|sell)"
    r"|(?P<simple>buy|sell))(?: |$)"
    r"(?:for )?(?:exactly )?"
)
_LIMIT_TERMS = re.compile(
    rf"(?P<quantity>{_AMOUNT}) (?:shares? of |units? of )?"
    r"(?P<symbol>[a-z0-9.^/-]{1,32})(?: shares?| units?)? "
    r"(?:(?:at|with) (?:a )?(?:limit (?:price )?(?:of )?)?|limit )"
    rf"(?:usd |\$)?(?P<price>{_AMOUNT})(?: dollars?| usd)?(?: per share)?"
    r"(?:,? (?:gtc|good (?:till?|until) cancel(?:l)?ed))?"
)


def limit_instruction(text):
    """Return an explicit order, an incomplete order marker, or no match."""
    prefix = _LIMIT_PREFIX.match(text)
    if not prefix:
        return None
    terms = _LIMIT_TERMS.fullmatch(text[prefix.end():])
    if not terms:
        if prefix["simple"] and not re.search(r"\b(?:gtc|good (?:till?|until)|limit price)\b", text):
            return None  # Allow partial buy/sell conversations to use guided_order.
        return {"kind": "clarify_limit"}
    quantity, price = terms["quantity"], terms["price"]
    return {
        "kind": "trade",
        "mode": "paper" if prefix["mode"] == "paper" else "synthetic",
        "side": prefix["side"] or prefix["verb"] or prefix["simple"],
        "symbol": terms["symbol"],
        "units": _SMALL_NUMBERS.get(quantity, quantity),
        "limit": _SMALL_NUMBERS.get(price, price),
    }


def command(message):
    """Explicit commands also work when a model cannot emit structured JSON."""
    text = message.strip().rstrip(".!").lower()
    if text in ("undo", "undo advance", "undo last advance", "undo last session advance"):
        return {"kind": "undo"}
    if text in ("advance", "advance market", "advance session"):
        return {"kind": "advance"}
    watch = re.fullmatch(r"(watch|unwatch) ([a-z0-9.^/-]+)", text)
    if watch:
        return {"kind": watch[1], "symbol": watch[2]}
    cancel = re.fullmatch(r"cancel (?:(paper|synthetic) )?order #?(\d{1,18})", text)
    if cancel:
        return {"kind": "cancel", "mode": cancel[1] or "synthetic", "order": cancel[2]}
    trade = re.fullmatch(r"(?:please )?(?:(paper|synthetic) )?(buy|sell) (\d+(?:\.\d+)?) "
                         r"(?:(?:units|shares) of )?([a-z0-9.^/-]+)(?: (?:at|limit) \$?(\d+(?:\.\d+)?))?", text)
    if trade:
        return {"kind": "trade", "mode": trade[1] or "synthetic", "side": trade[2],
                "units": trade[3], "symbol": trade[4], "limit": trade[5]}
    return None


def prepare(action):
    from . import parse_units
    from .history import cents
    from .real_trading import REAL_FEE_BPS, parse_price

    uid = g.user["id"]
    kind = action.get("kind")
    mode = action.get("mode", "synthetic")
    if mode not in ("synthetic", "paper"):
        raise ValueError("Choose synthetic or sourced paper mode.")
    db = get_db()
    intent = {"owner": uid, "kind": kind, "mode": mode}
    from . import progression

    if kind in ("watch", "unwatch"):
        symbol = str(action.get("symbol", "")).strip().upper()
        if symbol not in ASSETS or not ASSETS[symbol].listed(g.user["stage"]):
            raise ValueError("Choose a listed synthetic instrument.")
        if not progression.has_capability("market_basics"):
            raise ValueError(progression.locked_message("market_basics"))
        asset_key = progression.asset_capability(ASSETS[symbol])
        if ASSETS[symbol].kind != "Stock" and not progression.has_capability(asset_key) and not progression.can_reduce(asset_key):
            raise ValueError(progression.locked_message(asset_key))
        intent["symbol"] = symbol
        label = f"{'Add' if kind == 'watch' else 'Remove'} {symbol} {'to' if kind == 'watch' else 'from'} your watchlist."
    elif kind == "advance":
        stage = g.user["stage"]
        if mode != "synthetic" or stage >= len(MARKET_STAGES)-1 or g.user["session_closed"]:
            raise ValueError("There is no further synthetic session to advance to today.")
        intent.update(stage=str(stage), day=g.user["day"])
        label = (f"Advance to {MARKET_STAGES[stage+1]}. Resting orders may fill and settlements or alerts may trigger. "
                 "Only quiet advances can be undone.")
    elif kind == "undo":
        row = db.execute("SELECT snapshot FROM market_undo WHERE user_id=?", (uid,)).fetchone()
        if not row or mode != "synthetic":
            raise ValueError("Only a quiet synthetic advance can be undone. Executed trades stay in the ledger.")
        intent["snapshot"] = row[0]
        label = "Undo the last synthetic session advance. This does not reverse trades."
    elif kind == "cancel":
        number = str(action.get("order", ""))
        if not re.fullmatch(r"[1-9][0-9]{0,17}", number):
            raise ValueError("Specify the open order number.")
        sql = ("SELECT symbol,side,units_milliunits FROM real_orders" if mode == "paper" else
               "SELECT symbol,side,units FROM spot_limits")
        row = db.execute(sql + " WHERE user_id=? AND id=? AND status='open'", (uid, int(number))).fetchone()
        if not row:
            raise ValueError("That order is not open in this account.")
        intent["number"] = int(number)
        label = f"Cancel {mode} order #{number} · {row[1]} {row[2]/1000:g} {row[0]}"
    elif kind == "trade":
        side = action.get("side")
        symbol = str(action.get("symbol", "")).strip().upper()
        raw = str(action.get("units", ""))
        units = parse_units(raw)
        if side not in ("buy", "sell") or not re.fullmatch(r"[A-Z0-9.^/-]{1,32}", symbol):
            raise ValueError("Specify buy or sell, a quantity and a symbol.")
        limit = str(action.get("limit") or "")
        intent.update(symbol=symbol, side=side, units=raw, limit_price=limit,
                      order_type="limit" if limit else "market", order_id=secrets.token_hex(16))
        if mode == "paper":
            if not progression.has_capability("market_explorer"):
                raise ValueError(progression.locked_message("market_explorer"))
            if not limit:
                raise ValueError("Specify a USD limit price for a sourced paper order, for example paper buy 1 AAPL at 180.")
            price = parse_price(limit)
            label = (f"Sourced paper · {side} {raw} {symbol} at a USD {limit} limit. "
                     f"Gross at limit USD {price * units / 1e9:,.2f}. Fee {REAL_FEE_BPS} bps. "
                     "May remain open or convert virtual cash.")
        else:
            asset = ASSETS.get(symbol)
            stage = g.user["stage"]
            if not asset or not asset.listed(stage) or g.user["session_closed"]:
                raise ValueError("Choose a listed symbol in an open synthetic session.")
            ok, message = progression.can_trade_asset(symbol, side, "limit" if limit else "market")
            if not ok:
                raise ValueError(message)
            if asset.kind == "Fund" and limit:
                raise ValueError("Funds use market orders only.")
            price = cents(limit) if limit else asset.price(stage)
            gross = total_cents(price, units)
            if gross < 1:
                raise ValueError("Order value must be at least one cent.")
            fee = execution_fee(gross, current_app.config["SPOT_FEE_BPS"])
            check_resources(db, g.user, uid, symbol, side, units, gross+fee, held_units(db, uid, symbol))
            intent.update(stage=str(stage), day=g.user["day"], confirm="1", reference=price)
            detail = "Limit may remain open." if limit else "Market price may move. Reject if over 2% worse."
            large = " Above 25% of cash." if side == "buy" and gross * 4 > g.user["cash"] else ""
            label = (f"Synthetic · {side} {raw} {symbol} · {intent['order_type']} at ${price/100:,.2f}. "
                     f"Estimated gross ${gross/100:,.2f}, fee ${fee/100:,.2f}. {detail}{large}")
    else:
        raise ValueError("That change is unavailable.")
    if mode == "synthetic" and kind in ("trade", "advance", "watch", "unwatch"):
        intent["revision"] = db.execute("SELECT MAX(id) FROM spot_equity_snapshots WHERE user_id=?", (uid,)).fetchone()[0]
    if g.get("run"):
        intent["audit_run"] = g.run
    return {"label": label, "token": signer().dumps(intent)}


def conversational_text(message):
    text = " ".join(message.lower().strip(" .!?").split())
    text = re.sub(
        r"^(?:please |(?:can|could|would) you (?:please )?|i(?: want| would like|'d like) to )+",
        "",
        text,
    )
    text = re.sub(r"^(?:help me (?:to )?|let me )", "", text)
    text = re.sub(r"^advance the ", "advance ", text)
    return re.sub(r" (?:for me|please)$", "", text)


def guided_order(text, previous):
    """Collect a virtual order from learner text only. Never infer a missing quantity."""
    start = re.fullmatch(r"(?:(paper|synthetic) )?(buy|sell|purchase)(?: (.*))?", text)
    if start:
        draft = {
            "mode": start[1] or "synthetic",
            "side": "sell" if start[2] == "sell" else "buy",
        }
        text = start[3] or ""
    elif previous:
        draft = dict(previous)
    else:
        return None
    if (
        draft["mode"] == "paper"
        and draft.get("units")
        and draft.get("symbol")
        and re.fullmatch(r"\$?\d+(?:\.\d+)?", text)
    ):
        text = "at " + text
    limit = re.search(r"(?:^| )(?:at|limit|at a limit of) \$?(\d+(?:\.\d+)?)$", text)
    if limit:
        draft["limit"] = limit[1]
        text = text[: limit.start()]
    if text in (
        "a stock",
        "stock",
        "stocks",
        "some stock",
        "some stocks",
        "shares",
        "some shares",
        "a share",
    ):
        text = ""
    text = re.sub(r"^(?:some |shares of )", "", text)
    text = re.sub(r" (?:stock|shares?)$", "", text)
    number = r"\d+(?:\.\d+)?"
    qty = re.fullmatch(
        rf"({number}|one|two|three|a)(?: (?:shares?|units?)(?: of)?)?(?: (.+))?", text
    )
    if qty:
        draft["units"] = {"a": "1", "one": "1", "two": "2", "three": "3"}.get(
            qty[1], qty[1]
        )
        text = qty[2] or ""
    else:
        reverse = re.fullmatch(rf"(.+?) (?:x ?)?({number})", text)
        if reverse:
            text, draft["units"] = reverse.groups()
    if text:
        from .instruments import TRADE_ALIASES

        symbol = TRADE_ALIASES.get(text)
        if symbol is None:
            for candidate, asset in ASSETS.items():
                cleaned = re.sub(r"[^a-z0-9 ]", " ", asset.name.lower())
                words = cleaned.split()
                if text == asset.name.lower() or (words and text == words[0]) or (words and text == " ".join(words[:2])):
                    symbol = candidate
                    break
        if symbol is None:
            symbol = text.upper()
        if symbol not in ASSETS and not (
            draft["mode"] == "paper" and re.fullmatch(r"[A-Z][A-Z0-9.-]{0,14}", symbol)
        ):
            return None
        draft["symbol"] = symbol
    if any(len(str(value)) > 32 for value in draft.values()):
        return None
    if not start and not text and not qty and not limit:
        return None
    return draft
