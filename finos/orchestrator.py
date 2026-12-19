"""Deterministic routing, projection and request-scoped read authority."""

import json
import os
import re
from datetime import datetime, timezone

from flask import current_app, g, has_request_context, session

from . import ai_context as facts
from .capabilities import guide, match
from .db import get_db

DEFAULTS = dict(
    memory=1,
    personalize=1,
    activity=1,
    proactive=0,
    sharing=1,
    days=30,
    objective="",
    generation=0,
    direct_control=0,
)
SCOPES = {
    "education": (),
    "tutorial": (),
    "replay": (),
    "greeting": (),
    "action": (),
    "lesson": (),
    "trade": ("review_fill", "trade_summary", "recent_trades", "search_trades", "get_trade", "rejected_orders", "journal_entries"),
    "portfolio": ("portfolio_risk", "trade_summary", "portfolio_summary", "position_details"),
    "performance": ("trade_summary", "review_fill", "recent_trades"),
    "history": ("activity_history", "review_fill", "trade_summary", "recent_trades", "search_trades"),
    "learning": ("activity_history", "learning_progress", "unlocked_capabilities", "lesson_recommendations"),
    "cash": ("cash_status", "rejected_orders", "activity_history", "trade_summary"),
    "backtest": ("explain_backtest",),
    "quote": ("get_quote",),
    "price_history": ("get_history", "compare_assets"),
    "fundamentals": ("get_financials",),
    "economics": ("get_economic_indicator",),
    "news": ("get_news",),
    "exercise": ("generate_exercise",),
}
PRIVATE = {
    "trade",
    "portfolio",
    "performance",
    "history",
    "learning",
    "backtest",
    "replay",
    "cash",
}
MARKET = {"quote", "price_history", "fundamentals", "economics", "news", "exercise"}
PATTERNS = [
    ("greeting", r"^(?:hi|hello|hey|good morning|thanks)[!. ]*$"),
    (
        "cash",
        r"available cash|buying power|unsettled|reserved cash|why.*cash.*(?:unavailable|reserved|pending|stuck|not available)|"
        r"what happened to my (?:cash|money|available cash)|where is my (?:cash|money)|cash balance|why can.t i spend",
    ),
    (
        "trade",
        r"\brate (?:my|the|this) (?:last |recent )?(?:[a-z0-9. ]{0,30}?)?(?:trades?|orders?|purchases?|sales?|buys?|fills?)\b|"
        r"\b(?:review|compare|analyse|analyze) (?:my|the|this) (?:[a-z0-9. ]{0,30}?)?(?:trades?|orders?|purchases?|sales?|fills?)\b|"
        r"\bhow (?:was|did) (?:my|the|this) (?:last |recent )?(?:trade|order|purchase|sale|fill|i do)\b|"
        r"\bdid i (?:make|do) (?:a )?(?:good|bad|wise) (?:decision|trade|choice)\b|"
        r"\bwhy did i (?:lose|win|make|gain)\b|"
        r"\bexplain (?:my|the|this) (?:recent |last )?(?:purchase|buy|sale|trade|order|loss|gain)\b|"
        r"last (?:trade|order|sale|purchase|fill)|trade fail|order reject(?:ed)?|"
        r"my (?:trade|sale|fill|purchase|order)\b|went wrong|why.*(?:reject|sell|buy)|"
        r"mistakes? did i make|what (?:went|was) wrong|order (?:rejected|failed|cancelled)|"
        r"(?:review|rate|explain|show|get|check|inspect|about)\s+(?:trade|fill|order)\s*(?:id\s*)?#?\s*\d+\b",
    ),
    (
        "performance",
        r"performance|win rate|all my trades|total.*(?:profit|loss|fees)|trading statistics|how much (?:did|have) i (?:make|made|lose|lost|earn|earned)",
    ),
    (
        "portfolio",
        r"how is my portfolio(?: doing)?|my (?:portfolio|holdings|positions|balance|exposure|[a-z0-9.]+ position)|concentration|drawdown.*my|portfolio risk",
    ),
    (
        "learning",
        r"my (?:mastery|assessment|weak|progress|mistake|quiz|calculator|calculation)|learn next|study next|what should i learn|what to learn|next lesson|keep getting|repeated|misunderstand",
    ),
    ("backtest", r"my backtest|backtest.*(?:poor|result|underperform)"),
    (
        "history",
        r"my (?:history|activity|trades|journal|orders|practice|replay|campaign|options|shorts|alerts|lessons|dividends|assignments|settlements|paper orders|monte carlo|ipos|backtests|exercises|spreads|brackets)|what (?:have|did) i|yesterday|my last|i did|i bought",
    ),
    ("news", r"(?:latest|recent|today).*news|news (?:on|about|for)"),
    (
        "fundamentals",
        r"(?:show|fetch|latest|compare).*financial statement|(?:earnings|revenue) (?:of|for)",
    ),
    (
        "economics",
        r"(?:current|latest|fetch|today).*?(?:gdp|inflation|cpi|treasury)|fred series",
    ),
    (
        "price_history",
        r"historical prices?|price history|compare .* (?:vs|and) .*returns",
    ),
    (
        "quote",
        r"current (?:price|quote)|quote for|trading at|price of|stock price|latest price",
    ),
    ("exercise", r"generate.*exercise"),
    (
        "action",
        r"\b(?:buy|sell|cancel|undo|watch|unwatch|advance|fill in|populate|set an alert)\b",
    ),
]


def preferences():
    if not has_request_context() or not g.get("user"):
        return DEFAULTS
    if "agent_prefs" not in g:
        row = (
            get_db()
            .execute("SELECT * FROM agent_preferences WHERE user_id=?", (g.user["id"],))
            .fetchone()
        )
        g.agent_prefs = dict(row) if row else dict(DEFAULTS)
    return g.agent_prefs


def classify(message, page=""):
    text = message.lower().strip()
    if page.startswith("/fills/") and re.search(
        r"this (?:trade|fill|order|receipt)|explain this", text
    ):
        return "trade"
    # A concept such as "portfolio risk" alone does not authorize a wallet read.
    personal = re.search(r"\b(i|my|mine|this|here|these|that|our|we)\b", text)
    if page.startswith("/replay") and not (text.startswith("how") and match(text)):
        if (
            not personal
            and re.match(r"^(?:what (?:is|are)|define|explain|describe)\b", text)
            and not re.search(
                r"\b(replay|today|now|happened|next|current|price|chart)\b", text
            )
        ):
            return "education"
        return "replay"
    if re.search(
        r"how (?:do|can|to|should)|walk me|teach me|guide me|tutorial|where (?:can|is)",
        text,
    ) and match(text):
        return "tutorial"
    if re.search(r"\b(?:what have i done|what did i do|my (?:activity|history))\b", text):
        return "history"
    for name, pattern in PATTERNS:
        if not re.search(pattern, text):
            continue
        if (
            name in PRIVATE
            and not personal
            and not re.search(
                r"\b(last (?:trade|sale|order|purchase)|learn next|study next|went wrong|order rejected)\b"
                r"|^(?:review|rate|explain|show|get|check|inspect|about)\s+(?:trade|fill|order)\s*(?:id\s*)?#?\s*\d+\b"
                r"|^(?:review|analyze|analyse|show|check|summarize) (?:portfolio risk|performance|win rate|concentration)\b",
                text,
            )
        ):
            continue
        return name
    return "education"


def limits(name, default, low=1, high=100000):
    value = current_app.config.get("AGENT_" + name) if has_request_context() else None
    try:
        return min(
            high, max(low, int(value or os.getenv("FINOS_AGENT_" + name, default)))
        )
    except ValueError:
        return default


def redact(value, key=""):
    if isinstance(value, dict):
        return {
            str(k): redact(v, key)
            for k, v in value.items()
            if not re.search(
                r"password|secret|credential|api.?key|token|csrf|cookie|authorization|user_id|recovery|order_key|tutor_key|session_id",
                str(k),
                re.IGNORECASE,
            )
        }
    if isinstance(value, (tuple, list)):
        return [redact(v, key) for v in value]
    if not isinstance(value, str):
        return value
    if len(key) >= 5:
        value = value.replace(key, "[redacted]")
    if has_request_context():
        for secret in (
            session.get("csrf"),
            os.getenv("FINOS_FINNHUB_API_KEY"),
            os.getenv("FINOS_TWELVEDATA_API_KEY"),
            os.getenv("FINOS_FRED_API_KEY"),
            os.getenv("FINOS_OPENAI_API_KEY"),
            os.getenv("FINOS_TUTOR_API_KEY"),
        ):
            if secret and len(secret) >= 5:
                value = value.replace(secret, "[redacted]")
    value = re.sub(
        r"(?i)\b(?:bearer\s+|sk-|(?:api[_ -]?key|token|password|secret|csrf)\s*[:=]\s*)[^\s,;]+|\b[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}\b",
        "[redacted]",
        value,
    )
    return re.sub(r"(https?://[^\s?]+)\?[^\s]+", r"\1", value)


def remember(db, uid, topic, evidence):
    prefs = preferences()
    if prefs["memory"] and prefs["activity"]:
        db.execute(
            "INSERT INTO agent_memory(user_id,topic,evidence) VALUES(?,?,?) "
            "ON CONFLICT(user_id,topic) DO UPDATE SET evidence=excluded.evidence,"
            "occurrences=occurrences+1,changed=CURRENT_TIMESTAMP",
            (uid, topic, evidence[:220]),
        )


def memories():
    prefs = preferences()
    if not prefs["memory"]:
        return []
    return [
        dict(r)
        for r in get_db().execute(
            "SELECT topic,evidence,occurrences,changed FROM agent_memory WHERE user_id=? AND changed>=datetime('now',?) "
            "ORDER BY occurrences DESC,changed DESC LIMIT 50",
            (g.user["id"], f"-{prefs['days']} days"),
        )
    ]


def _trade_symbols_in(message):
    """Resolve explicit tickers and company names mentioned in a message."""
    from .content import ASSETS

    found = []
    text = message or ""
    low = text.casefold()
    for token in re.findall(r"[A-Za-z][A-Za-z0-9.\-]{0,19}", text):
        upper = token.upper()
        if upper in ASSETS and re.search(rf"(?<![A-Za-z0-9]){re.escape(token)}(?![A-Za-z0-9])", text):
            found.append(upper)
    from .instruments import TRADE_ALIASES

    for phrase, symbol in TRADE_ALIASES.items():
        if symbol in ASSETS and re.search(rf"\b{re.escape(phrase)}\b", low):
            found.append(symbol)
    stop = {"the", "and", "for", "market", "index", "fund", "etf", "inc", "corp", "company", "limited", "ltd", "bank", "group", "global", "capital", "first", "united", "general", "american", "international", "total", "gold", "silver", "oil", "gas", "vanguard", "ishares", "spdr", "fidelity", "select", "sector", "small", "large", "broad", "mid", "short", "long", "stock", "stocks", "tech", "technology", "energy", "finance", "financial", "health", "consumer", "digital", "systems", "solutions", "industries", "holdings", "trust", "notes", "bond", "bonds", "crypto"}
    for asset in ASSETS.values():
        name_low = asset.name.casefold()
        if len(name_low) >= 4 and name_low in low:
            found.append(asset.symbol)
            continue
        words = [w for w in re.split(r"[^A-Za-z0-9]+", asset.name) if len(w) >= 5 and w.casefold() not in stop]
        if words and re.search(rf"\b{re.escape(words[0].casefold())}\b", low):
            found.append(asset.symbol)
    return list(dict.fromkeys(found))


def _trade_row_for_symbol(db, uid, symbol, loss_only=False):
    if loss_only:
        return db.execute(
            "SELECT t.id FROM trades t WHERE t.user_id=? AND t.symbol=? AND t.side='sell' "
            "AND (SELECT COALESCE(SUM(m.proceeds-m.cost),0) FROM spot_lot_matches m WHERE m.sell_id=t.id) < 0 "
            "ORDER BY t.id DESC LIMIT 1",
            (uid, symbol),
        ).fetchone()
    return db.execute(
        "SELECT id FROM trades WHERE user_id=? AND symbol=? ORDER BY id DESC LIMIT 1",
        (uid, symbol),
    ).fetchone()


def _resolve_trade(message, page, history):
    """Resolve trade context in the documented order.

    Explicit id -> interface selection -> recent conversation -> named asset ->
    most recent executed trade. Returns (trade_id, symbol, clarification, finding).
    """
    uid, db = g.user["id"], get_db()
    last_requested = bool(re.search(r"\b(?:last|latest|recent)\s+(?:trade|fill|purchase|sale|order)\b", message, re.I))
    explicit = re.search(r"\b(?:trade|fill|order)\s*(?:id\s*)?#?\s*(\d{1,12})\b", message, re.I)
    if explicit and not last_requested:
        return int(explicit.group(1)), None, None, None
    if page.startswith("/fills/") and page.split("/")[-1].isdigit() and not re.search(r"\b(?:last|latest|recent)\b", message, re.I):
        return int(page.split("/")[-1]), None, None, None
    follow = bool(re.search(r"(?:^|[\s,.])(?:why|what about|how|explain|it|that|this|fees|risk|more|instead|should)(?:[\s,.?!]|$)", message, re.I)) or len(message.split()) <= 5
    named = _trade_symbols_in(message)
    if not named and follow and history:
        for turn in reversed(history):
            text = str(turn.get("text", ""))
            explicit_old = re.search(r"\b(?:trade|fill|order)\s*(?:id\s*)?#?\s*(\d{1,12})\b", text, re.I)
            if explicit_old:
                return int(explicit_old.group(1)), None, None, None
            old = _trade_symbols_in(text)
            if old:
                named = old
                break
            if re.search(r"\b(?:paper|sourced)\b", text, re.I) and re.search(r"\b(?:trade|fill|order)\b", text, re.I):
                return None, None, None, "paper"
    if named:
        with_trades = [symbol for symbol in named if _trade_row_for_symbol(db, uid, symbol) or _trade_row_for_symbol(db, uid, symbol, loss_only=True)]
        if len(with_trades) > 1:
            options = []
            for symbol in with_trades[:2]:
                row = _trade_row_for_symbol(db, uid, symbol) or _trade_row_for_symbol(db, uid, symbol, loss_only=True)
                row = db.execute("SELECT id, side, symbol FROM trades WHERE id=?", (row[0],)).fetchone() if row else None
                if row:
                    kind = "purchase" if row["side"] == "buy" else "sale"
                    asset = facts.ASSETS.get(symbol)
                    options.append(f"your {(asset.name if asset else symbol)} {kind}")
            if len(options) > 1:
                question = "Do you mean " + " or ".join(options) + "?"
                return None, None, question, None
        if len(with_trades) == 1:
            named = with_trades
        else:
            return None, named[0], None, f"No completed practice trade was recorded for {named[0]} yet."
    if explicit and not named and not last_requested:
        return int(explicit.group(1)), None, None, None
    loss = bool(re.search(r"\b(?:lose|lost|loss|why did i lose)\b", message, re.I))
    if not named and loss:
        row = db.execute(
            "SELECT t.id FROM trades t WHERE t.user_id=? AND t.side='sell' "
            "AND (SELECT COALESCE(SUM(m.proceeds-m.cost),0) FROM spot_lot_matches m WHERE m.sell_id=t.id) < 0 "
            "ORDER BY t.id DESC LIMIT 1",
            (uid,),
        ).fetchone()
        if row:
            return row["id"], None, None, None
    if named:
        row = _trade_row_for_symbol(db, uid, named[0])
        if row:
            return row["id"], named[0], None, None
    # Recent conversation might have named an asset when the current turn did not.
    if not named and history and follow:
        for turn in reversed(history):
            old = _trade_symbols_in(str(turn.get("text", "")))
            for symbol in old:
                row = _trade_row_for_symbol(db, uid, symbol)
                if row:
                    return row["id"], symbol, None, None
    row = db.execute("SELECT id FROM trades WHERE user_id=? ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
    return (row["id"], None, None, None) if row else (None, None, None, "none")


def _trade_evidence(message, page, history):
    from . import trade_review  # noqa: PLC0415

    from .content import ASSETS as TRADE_ASSETS

    uid, db = g.user["id"], get_db()
    paper = page.startswith("/real-trading") or bool(re.search(r"\b(?:paper|sourced)\b", message, re.I))
    if paper:
        order = db.execute(
            "SELECT id,symbol,asset_class,side,order_type,status,units_milliunits,currency,limit_price_micro,"
            "fee_minor,submitted_at,executed_at,meta_json FROM real_orders WHERE user_id=? ORDER BY id DESC LIMIT 1",
            (uid,),
        ).fetchone()
        fill = db.execute(
            "SELECT id,order_id,symbol,side,units_milliunits,price_micro,currency,fee_minor,realized_pnl_minor,"
            "executed_at FROM real_fills WHERE user_id=? ORDER BY id DESC LIMIT 1",
            (uid,),
        ).fetchone()
        if not order and not fill:
            return {"last_fill": None, "trade_review": None, "mode": "paper", "has_trades": False,
                    "finding": "You have not completed a sourced paper trade yet."}
        data = {"mode": "paper"}
        if fill:
            data["last_paper_fill"] = dict(fill)
            data["finding"] = "Sourced paper fill records use minor currency units and micro prices."
        if order:
            info = dict(order)
            try:
                meta = json.loads(info.pop("meta_json") or "{}")
            except ValueError:
                meta = {}
            info["reason"] = str(meta.get("rejection", ""))[:200]
            info["meta"] = {k: meta[k] for k in list(meta)[:6] if k in ("rejection", "note", "source", "as_of", "delayed", "stale")}
            data["last_paper_order"] = info
        return data

    trade_id, symbol, clarification, finding = _resolve_trade(message, page, history)
    if clarification:
        return {"clarification": clarification, "finding": clarification, "last_fill": None}
    if finding == "paper":
        return {"last_fill": None, "finding": "Tell me which paper order or fill you want to review."}
    if finding == "none" or (trade_id is None and finding is None):
        recent = next((r for r in memories() if r["topic"] == "order rejection"), None)
        return {
            "last_fill": None,
            "trade_review": None,
            "has_trades": False,
            "recorded_rejection": recent,
            "finding": "You haven't completed a practice trade yet. I can guide you through your first one.",
        }
    if finding and trade_id is None:
        recent = next((r for r in memories() if r["topic"] == "order rejection"), None)
        return {"last_fill": None, "trade_review": None, "has_trades": bool(db.execute("SELECT 1 FROM trades WHERE user_id=? LIMIT 1", (uid,)).fetchone()),
                "recorded_rejection": recent, "finding": finding}
    trade = facts.fill_details(trade_id, include_plan=True)
    if trade is None:
        recent = next((r for r in memories() if r["topic"] == "order rejection"), None)
        return {"last_fill": None, "trade_review": None, "has_trades": False,
                "recorded_rejection": recent,
                "finding": "No trade with that identifier was found in your account."}
    trade["alternative"] = facts.trade_alternative(trade["gross_value_cents"], trade["side"], trade["realized_gain_cents"])
    plans = trade.pop("journal_plans", [])
    trade["plan"] = plans[:1]
    trade["fifo_lots"] = trade["fifo_lots"][:3]
    review = trade_review.build_review({**trade, "journal_plans": plans})
    evidence = {
        "last_fill": trade,
        "trade_review": review,
        "recorded_rejection": next((r for r in memories() if r["topic"] == "order rejection"), None),
        "finding": "Compare timestamps and recorded evidence. A profit or loss alone does not prove a good or bad decision.",
    }
    if review:
        evidence["trade_review_text"] = trade_review.format_review(review)
    if re.search(r"\b(?:mistakes?|today|recent|all my|trades)\b", message, re.I):
        rows = db.execute("SELECT id FROM trades WHERE user_id=? ORDER BY id DESC LIMIT 3", (uid,)).fetchall()
        summaries = []
        for row in rows:
            detail = facts.fill_details(row["id"], include_plan=True)
            if detail:
                plans2 = detail.get("journal_plans") or []
                detail.pop("journal_plans", None)
                item_review = trade_review.build_review({**detail, "journal_plans": plans2})
                if item_review:
                    summaries.append({
                        "fill_id": item_review["fill_id"], "symbol": item_review["symbol"],
                        "side": item_review["side"], "rating": item_review["rating"],
                        "outcome": item_review["outcome"], "improve": item_review["improve"][:1],
                    })
        evidence["recent_fill_reviews"] = summaries
    return evidence


def investigate(intent, message, page, history=()):
    uid, db = g.user["id"], get_db()
    if intent == "trade":
        return _trade_evidence(message, page, history)
    if intent == "cash":
        from .spot import available_cash, reserved_cash
        from .settlement import pending_cash
        from .derivs import short_collateral

        wallet = db.execute("SELECT cash FROM users WHERE id=?", (uid,)).fetchone()
        cash = wallet["cash"] if wallet else 0
        open_orders = db.execute(
            "SELECT id,symbol,side,order_type,status,units,limit_price,stop_price,submitted_at FROM spot_limits "
            "WHERE user_id=? AND status='open' ORDER BY id DESC LIMIT 10", (uid,)
        ).fetchall()
        rejected = db.execute(
            "SELECT id,symbol,side,order_type,status,currency,submitted_at,meta_json FROM real_orders "
            "WHERE user_id=? AND status IN ('rejected','cancelled','expired') ORDER BY id DESC LIMIT 3", (uid,)
        ).fetchall()
        rejections = []
        for row in rejected:
            item = dict(row)
            try:
                meta = json.loads(item.pop("meta_json") or "{}")
            except ValueError:
                meta = {}
            item["reason"] = str(meta.get("rejection", ""))[:200]
            rejections.append(item)
        entries = [dict(row) for row in db.execute(
            "SELECT j.created_at,j.kind,e.amount AS amount_cents FROM cash_journals j "
            "JOIN cash_entries e ON e.journal_id=j.id WHERE j.user_id=? AND j.posted=1 AND e.account='wallet' "
            "ORDER BY j.id DESC LIMIT 8", (uid,)
        )]
        return {
            "cash_cents": cash,
            "buying_power_cents": available_cash(db, uid, cash),
            "unsettled_cash_cents": pending_cash(db, uid),
            "reserved_cash_cents": reserved_cash(db, uid),
            "short_collateral_cents": short_collateral(db, uid),
            "open_orders": [dict(row) for row in open_orders],
            "recent_rejections": rejections,
            "recorded_rejection": next((r for r in memories() if r["topic"] == "order rejection"), None),
            "recent_wallet_entries": entries,
            "note": "integer cents; buying power = cash minus unsettled proceeds reservations and reserved cash.",
        }
    if intent == "portfolio":
        from .content import ASSETS
        from .fees import total_cents

        named = re.search(r"my ([a-z0-9.]+) position", message, re.IGNORECASE)
        if named and named[1].upper() in ASSETS:
            asset = facts.asset_context(named[1].upper(), False)
            return {
                k: asset[k]
                for k in (
                    "symbol",
                    "held_milliunits",
                    "synthetic_price_cents",
                    "session_change_percent",
                )
            }
        stage = g.user["stage"]
        positions = sorted(
            [
                (total_cents(ASSETS[s].price(stage), n), s)
                for s, n in db.execute(
                    "SELECT symbol,units FROM positions WHERE user_id=?", (uid,)
                )
            ],
            reverse=True,
        )
        peak = worst = 0
        for (balance,) in db.execute(
            "SELECT cash+marked_holdings FROM spot_equity_snapshots WHERE user_id=? ORDER BY id",
            (uid,),
        ):
            peak = max(balance, peak)
            worst = max(worst, 1 - balance / peak if peak else 0)
        total = sum(v for v, _ in positions)
        from .derivs import extra_equity
        from .spot import available_cash, reserved_cash
        from .settlement import pending_cash

        cash = g.user["cash"]
        equity = cash + total + extra_equity(db, uid, stage)
        realized = db.execute(
            "SELECT COALESCE(SUM(m.proceeds-m.cost),0) FROM spot_lot_matches m JOIN trades t ON t.id=m.sell_id WHERE t.user_id=?",
            (uid,),
        ).fetchone()[0]
        costs = {}
        try:
            from .inventory import spot_costs

            costs = spot_costs(db, uid)
        except Exception:  # noqa: BLE001
            costs = {}
        unrealized = sum(value - costs.get(s, 0) for value, s in positions)
        return {
            "spot_value_cents": total,
            "cash_cents": cash,
            "equity_cents": equity,
            "buying_power_cents": available_cash(db, uid, cash),
            "unsettled_cash_cents": pending_cash(db, uid),
            "reserved_cash_cents": reserved_cash(db, uid),
            "realized_gain_cents": realized,
            "unrealized_gain_cents": unrealized,
            "largest_spot_weights_pct": {
                s: round(v * 100 / total, 2) for v, s in positions[:5]
            }
            if total
            else {},
            "peak_to_trough_pct_including_cash_flows": round(100 * worst, 2),
            "session": stage,
        }
    if intent == "performance":
        return facts.trade_summary(
            "paper" if "paper" in message.lower() else "synthetic"
        )
    if intent == "learning":
        from . import progression
        from .practice_hub import ranks

        recommended = ranks()[:3]
        state, _ = facts._academy_state()
        return {
            "objective": preferences()["objective"],
            "weak_lessons": [r["name"] for r in recommended if r["status"] == "Review"],
            "recommended": recommended,
            "focus": recommended[0]["name"],
            "level": state.get("level", "Beginner"),
            "patterns": memories()[:3],
            "capabilities": progression.current_level_summary(uid),
            "next_capability": progression.current_level_summary(uid)["next"],
        }
    if intent == "backtest":
        row = db.execute(
            "SELECT id,result FROM backtest_runs WHERE user_id=? ORDER BY id DESC LIMIT 1",
            (uid,),
        ).fetchone()
        if not row:
            return {"finding": "No saved backtest."}
        result = json.loads(row["result"])
        returns = {
            period: result.get(period, {}).get("total_return")
            for period in ("training", "holdout")
        }
        return {
            "run_id": row["id"],
            "returns": returns,
            "interpretation": "Inspect out-of-sample deterioration and costs. A gap alone cannot prove overfitting.",
        }
    if intent == "replay":
        return facts.page_context(page)
    if intent == "history":
        sections = [
            facts.activity_history(name)
            for name in (facts.history_sections(message) or ["timeline"])[:2]
            if name != "timeline" or preferences()["activity"]
        ]
        return [
            {
                **s,
                "entries": s["entries"][:3],
                "next_offset": 3 if len(s["entries"]) > 3 else None,
            }
            for s in sections
        ]
    return {}


def route(message, page="", history=()):
    intent = classify(message, page)
    if has_request_context():
        g.agent_intent = intent
    context = {"learner_message": message, "intent": intent, "permission": "Virtual actions available through Tutor commands. Data tools are read only."}
    if intent == "greeting":
        return context
    prefs = preferences()
    if has_request_context() and g.get("user") and (
        intent in PRIVATE
        or intent == "learning"
        or re.search(
            r"\b(?:can i|am i|unlock|locked|roadmap|my level|ready for|access|available to me|"
            r"what should i learn|next lesson|options?|futures?|short selling|margin|leverage|"
            r"backtesting?|derivatives?|etfs?|mutual funds?|bonds?|crypto|forex|ipo|"
            r"advanced orders?|technical indicators?|algorithmic|auto(?:nomo|matic|mated)? trading)\b",
            message, re.I,
        )
    ):
        from . import progression

        context["learner_capabilities"] = progression.current_level_summary(g.user["id"])
    if re.search(r"\b(?:explain more|more detail|in detail|tell me more|go deeper|detailed|step by step)\b", message, re.I):
        context["detail_requested"] = True
    if intent in PRIVATE and prefs["sharing"] and prefs["personalize"]:
        context["evidence"] = investigate(intent, message, page, history)
        context["as_of_utc"] = datetime.now(timezone.utc).isoformat()
    if intent == "tutorial":
        context["tutorial"] = guide(match(message))
    if page and (
        intent == "replay" or intent == "trade" and page.startswith("/fills/")
    ):
        context["page"] = page.split("?")[0]
    if (
        intent != "replay"
        and prefs["sharing"]
        and prefs["personalize"]
        and prefs["memory"]
        and history
        and re.search(
            r"^(?:why[?.! ]*$|(?:i am confused|i.m confused|i don.t understand|i still don.t get it|still unclear|make it simpler|give me an example|go deeper|simplify that|explain again|explain more|more detail)[?.! ]*$|(?:explain|expand|clarify|repeat|show|what about|how about|what does|can you explain) (?:it|that|this|the previous|those|more)\b|tell me more|go on)",
            message,
            re.IGNORECASE,
        )
    ):
        context["conversation_so_far"] = [
            dict(
                role=t["role"],
                text=" ".join(t["text"].split())[
                    : 160 if t["role"] == "learner" else 210
                ],
            )
            for t in history[-2:]
        ]
    return context


def select(context):
    message = context.get("learner_message") or context.get("question") or ""
    intent = classify(message, context.get("page", "")) if message else "lesson"
    prefs = preferences()
    if intent in PRIVATE and not (prefs["sharing"] and prefs["personalize"]):
        return intent, ()
    if intent == "history" and "trades" not in facts.history_sections(message):
        return intent, ("activity_history",)
    return intent, SCOPES[intent]


def project(context, key):
    """Positive selection. Drop legacy aggregate snapshots from every provider entry point."""
    prefs = preferences()
    question = context.get("question")
    if question and "intent" not in context and has_request_context() and g.get("user"):
        context = {**context, **route(question)}
    if not prefs["sharing"] or not prefs["personalize"]:
        context = {
            k: v
            for k, v in context.items()
            if k
            in (
                "question",
                "learner_message",
                "lesson",
                "intent",
                "permission",
                "sections",
                "tutorial",
                "learner_capabilities",
                "detail_requested",
            )
        }
    priority = (
        "learner_message",
        "intent",
        "permission",
        "learner_capabilities",
        "evidence",
        "as_of_utc",
        "page",
        "tutorial",
        "conversation_so_far",
        "detail_requested",
    )
    if "learner_message" in context:
        allowed = {
            "learner_message",
            "intent",
            "permission",
            "conversation_so_far",
            "lesson",
            "sections",
            "lesson_slug",
            "lesson_level",
            "lesson_intro",
            "lesson_minutes",
            "learner_capabilities",
            "detail_requested",
        }
        intent = classify(context["learner_message"], context.get("page", ""))
        if intent in PRIVATE:
            allowed.update(("evidence", "as_of_utc", "page"))
        if intent == "tutorial":
            allowed.add("tutorial")
        context = {k: v for k, v in context.items() if k in allowed}
    result = {}
    for k in dict.fromkeys((*priority, *context)):
        if k not in context or k in (
            "account",
            "my_activity",
            "market",
            "app_guide",
            "page_text",
            "items_on_page",
            "quiz",
            "profile",
            "all_instruments_symbol_type_sector_price_change_pct",
            "page_title",
        ):
            continue
        if (
            k in ("journal_plans", "lesson_progress")
            or k == "question"
            and "learner_message" in context
        ):
            continue
        value = redact(context[k], key)
        if value not in result.values():
            result[k] = value
    return result
