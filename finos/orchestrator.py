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
)
SCOPES = {
    "education": (),
    "tutorial": (),
    "replay": (),
    "greeting": (),
    "action": (),
    "lesson": (),
    "trade": ("review_fill", "trade_summary"),
    "portfolio": ("portfolio_risk", "trade_summary"),
    "performance": ("trade_summary", "review_fill"),
    "history": ("activity_history", "review_fill", "trade_summary"),
    "learning": ("activity_history",),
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
}
MARKET = {"quote", "price_history", "fundamentals", "economics", "news", "exercise"}
PATTERNS = [
    ("greeting", r"^(?:hi|hello|hey|good morning|thanks)[!. ]*$"),
    (
        "trade",
        r"last (?:trade|order|sale|purchase)|trade fail|order reject|my (?:trade|sale|fill)\b|went wrong|why.*(?:reject|sell|buy)",
    ),
    (
        "performance",
        r"performance|win rate|all my trades|total.*(?:profit|loss|fees)|trading statistics",
    ),
    (
        "portfolio",
        r"my (?:portfolio|holdings|positions|balance|exposure|[a-z0-9.]+ position)|concentration|drawdown.*my|portfolio risk",
    ),
    (
        "learning",
        r"my (?:mastery|assessment|weak|progress|mistake|quiz|calculator|calculation)|learn next|study next|keep getting|repeated|misunderstand",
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
    for name, pattern in PATTERNS:
        if not re.search(pattern, text):
            continue
        if (
            name in PRIVATE
            and not personal
            and not re.search(
                r"\b(last (?:trade|sale|order|purchase)|learn next|study next|went wrong|order rejected)\b"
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


def investigate(intent, message, page):
    uid, db = g.user["id"], get_db()
    if intent == "trade":
        if page.startswith("/real-trading") or "paper" in message.lower():
            row = db.execute(
                "SELECT symbol,side,status,units_milliunits,currency,fee_minor,submitted_at,meta_json "
                "FROM real_orders WHERE user_id=? ORDER BY id DESC LIMIT 1",
                (uid,),
            ).fetchone()
            if not row:
                return {"finding": "No sourced paper order recorded."}
            data = dict(row)
            meta = json.loads(data.pop("meta_json"))
            data["reason"] = str(meta.get("rejection", ""))[:160]
            return data
        include_plan = bool(re.search(r"\b(?:plan|journal)\b", message, re.I))
        if page.startswith("/fills/") and not re.search(
            r"last|latest", message, re.IGNORECASE
        ):
            trade = facts.fill_details(
                int(page.split("/")[-1]), include_plan=include_plan
            )
        else:
            row = db.execute(
                "SELECT id FROM trades WHERE user_id=? ORDER BY id DESC LIMIT 1", (uid,)
            ).fetchone()
            trade = (
                facts.fill_details(row[0], include_plan=include_plan) if row else None
            )
        if trade:
            trade["alternative"] = facts.trade_alternative(
                trade["gross_value_cents"], trade["side"], trade["realized_gain_cents"]
            )
            plans = trade.pop("journal_plans", [])
            if include_plan:
                trade["plan"] = plans[:1]
            trade["fifo_lots"] = trade["fifo_lots"][:3]
        recent = next((r for r in memories() if r["topic"] == "order rejection"), None)
        return {
            "last_fill": trade,
            "recorded_rejection": recent,
            "finding": "Compare timestamps. A loss alone does not prove a mistake.",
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
        return {
            "spot_value_cents": total,
            "cash_cents": g.user["cash"],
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
    if intent in PRIVATE and prefs["sharing"] and prefs["personalize"]:
        context["evidence"] = investigate(intent, message, page)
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
            r"^(?:why[?.! ]*$|(?:i am confused|i.m confused|i don.t understand|i still don.t get it|still unclear|make it simpler|give me an example|go deeper|simplify that|explain again)[?.! ]*$|(?:explain|expand|clarify|repeat|show|what about|how about|what does|can you explain) (?:it|that|this|the previous|those|more)\b|tell me more|go on)",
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
            )
        }
    priority = (
        "learner_message",
        "intent",
        "permission",
        "evidence",
        "as_of_utc",
        "page",
        "tutorial",
        "conversation_so_far",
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
