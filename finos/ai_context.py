"""Bounded, owner-scoped context supplied to the optional AI tutor.

Only the signed-in learner's own data is read. Credentials, account identifiers and
other secrets are never included. Amounts keep the simulator's storage units so the
model can reason exactly; the tutor instructions explain how to convert them.
"""

import json
import re
import time
from datetime import datetime, timezone
from urllib.parse import parse_qs, unquote, urlsplit

from flask import g, has_request_context

from .content import ASSETS, MARKET_STAGES
from .db import get_db
from .derivs import extra_equity, open_positions, short_collateral
from .fees import total_cents
from .indicators import calculate
from .inventory import spot_costs
from .ledger import net_funding
from .lessons import BY_SLUG, COURSE_ORDER, LESSONS
from .market_series import INTERVALS, chart_bars, session_change
from .settlement import pending_cash
from .spot import available_cash, held_units, reserved_cash, sellable_units
from .watchlist import symbols as watched_symbols

MAX_RECENT_FILLS = 10
MAX_JOURNAL_ENTRIES = 5
MAX_LIST_ITEMS = 20
NOTE = "The main portfolio is synthetic. Sourced paper trading and historical replay are separate virtual accounts."


def _text(value, limit):
    return str(value or "")[:limit]


def _academy_state():
    try:
        from .academy import load, weakness  # noqa: PLC0415

        state, _revision = load()
        focus = weakness(state)
        return state, focus
    except Exception:  # noqa: BLE001 - context extraction must never stop a tutor request
        return {}, "risk"


def learner_profile():
    """Learning profile, study focus, quiz record and campaign progress."""
    state, focus = _academy_state()
    scores = state.get("scores", {})
    focus_counts = scores.get(focus, [0, 0])
    progress_rows = get_db().execute(
        "SELECT slug, best, total, attempts FROM lesson_progress WHERE user_id = ? ORDER BY slug",
        (g.user["id"],),
    ).fetchall()
    lessons = []
    for row in progress_rows:
        item = BY_SLUG.get(row["slug"])
        lessons.append({
            "slug": row["slug"],
            "title": item[1] if item else row["slug"],
            "best": row["best"],
            "total": row["total"],
            "attempts": row["attempts"],
            "passed": row["best"] * 100 >= row["total"] * 70,
        })
    passed = sum(1 for row in lessons if row["passed"])
    focus_item = BY_SLUG.get(focus)
    return {
        "teaching_level": state.get("level", "Beginner"),
        "learning_goal": state.get("goal", "Investing"),
        "study_focus": focus_item[1] if focus_item else focus,
        "study_focus_slug": focus,
        "correct_and_missed": focus_counts,
        "practice_scores": {slug: list(counts) for slug, counts in list(scores.items())[:30]},
        "daily_minutes": state.get("minutes", 20),
        "learning_style": state.get("style"),
        "profile_answers": state.get("profile", {}),
        "streak_days": state.get("days", 0),
        "last_daily": state.get("last"),
        "achievements": {
            key: len(value) for key, value in state.get("achievements", {}).items()
        },
        "skills_mastered": [
            key for key, ok in state.get("skills", {}).items() if ok
        ],
        "lessons_passed": passed,
        "lessons_total": len(LESSONS),
        "lesson_progress": lessons,
        "weak_lessons": [
            row["slug"] for row in lessons
            if not row["passed"] and row["attempts"] > 0
        ][:10],
        "curriculum": [
            {"slug": slug, "title": BY_SLUG[slug][1], "level": BY_SLUG[slug][2], "minutes": BY_SLUG[slug][3]}
            for slug in COURSE_ORDER if slug in BY_SLUG
        ],
    }


def lesson_brief(slug):
    """One lesson's teaching material, quiz and the learner's own score."""
    item = BY_SLUG.get(slug)
    if item is None:
        return None
    row = get_db().execute(
        "SELECT best, total, attempts FROM lesson_progress WHERE user_id = ? AND slug = ?",
        (g.user["id"], slug),
    ).fetchone()
    quiz = [
        {"question": q[0], "options": list(q[1]), "answer_index": q[2], "explanation": q[3]}
        for q in item[8]
    ]
    return {
        "slug": slug,
        "title": item[1],
        "level": item[2],
        "minutes": item[3],
        "intro": item[6],
        "sections": [{"heading": heading, "text": text} for heading, text in item[7]],
        "quiz": quiz,
        "progress": dict(row) if row else None,
    }


def market_overview():
    stage = g.user["stage"]
    assets = [asset for asset in ASSETS.values() if asset.listed(stage)]
    changes = sorted(
        ((asset, session_change(asset, stage)) for asset in assets),
        key=lambda pair: -abs(pair[1]),
    )
    return {
        "stage_index": stage,
        "stage_name": MARKET_STAGES[stage],
        "listed_instruments": len(assets),
        "largest_movers": [
            {"symbol": asset.symbol, "name": asset.name, "kind": asset.kind, "change_percent": round(change, 3)}
            for asset, change in changes[:10]
        ],
    }


def asset_context(symbol, include_chart=True, interval="1D"):
    """Live synthetic quote and the learner's position for one instrument."""
    asset = ASSETS.get(symbol)
    if asset is None:
        return None
    db, uid = get_db(), g.user["id"]
    stage = g.user["stage"]
    listed = asset.listed(stage)
    price = asset.price(stage)
    held = held_units(db, uid, symbol)
    result = {
        "symbol": asset.symbol,
        "name": asset.name,
        "kind": asset.kind,
        "sector": asset.sector,
        "description": asset.about,
        "listed": listed,
        "listed_stage": MARKET_STAGES[asset.listing_stage] if asset.is_ipo else None,
        "synthetic_price_cents": price,
        "session_change_percent": round(session_change(asset, stage), 3),
        "settles_next_session": bool(asset.settles_next_session),
        "held_milliunits": held,
        "sellable_milliunits": sellable_units(db, uid, symbol, held) if listed else 0,
    }
    if listed:
        result["watching"] = symbol in watched_symbols(db, uid)
        if include_chart:
            bars = chart_bars(asset, stage, interval, time.time())
            result["recent_bars"] = [
                {
                    "date": bar["date"],
                    **{key: bar[key] for key in ("open", "high", "low", "close")},
                }
                for bar in bars[-10:]
            ]
            try:
                result["indicators"] = calculate(bars)[-1]["indicators"]
            except Exception:  # noqa: BLE001
                pass
    return result


def fill_details(fill_id, *, include_plan=False):
    """Owner-scoped details for a spot fill receipt, used by explanations and page chat."""
    db, uid = get_db(), g.user["id"]
    fill = db.execute(
        "SELECT * FROM trades WHERE id = ? AND user_id = ?", (fill_id, uid),
    ).fetchone()
    if fill is None:
        return None
    journal = db.execute(
        "SELECT j.id, e.amount FROM cash_journals j JOIN cash_entries e ON e.journal_id = j.id "
        "WHERE j.trade_id = ? AND j.user_id = ? AND j.posted = 1 AND e.account = 'wallet'",
        (fill_id, uid),
    ).fetchone()
    allocations = db.execute(
        "SELECT m.units, m.cost, m.proceeds, b.executed_at FROM spot_lot_matches m "
        "JOIN trades b ON b.id = m.buy_id WHERE m.sell_id = ? AND b.user_id = ? ORDER BY m.buy_id",
        (fill_id, uid),
    ).fetchall()
    settlement = db.execute(
        "SELECT s.due_session, r.released_session, r.released_at FROM spot_settlements s "
        "LEFT JOIN spot_settlement_releases r USING (trade_id) WHERE s.trade_id = ?", (fill_id,),
    ).fetchone()
    submission = db.execute(
        "SELECT order_type, submitted_at, triggered_stage, limit_price, stop_price FROM spot_limits "
        "WHERE user_id = ? AND fill_id = ? UNION ALL "
        "SELECT 'depth', o.submitted_at, NULL, NULL, NULL FROM spot_depth_orders o "
        "JOIN spot_depth_fills f ON f.order_id = o.id WHERE o.user_id = ? AND f.fill_id = ?",
        (uid, fill_id, uid, fill_id),
    ).fetchone()
    plans = db.execute(
        "SELECT title, thesis, intended_risk, exit_plan, notes, review, tags, changed_at FROM trading_journal "
        "WHERE user_id = ? AND (trade_id = ? OR trade_id IN "
        "(SELECT buy_id FROM spot_lot_matches WHERE sell_id = ?)) ORDER BY id DESC LIMIT 5",
        (uid, fill_id, fill_id),
    ).fetchall() if include_plan or g.get("include_plan") else []
    asset = ASSETS.get(fill["symbol"])
    facts = {
        "fill_id": fill["id"],
        "executed_at_utc": fill["executed_at"],
        "side": fill["side"],
        "symbol": fill["symbol"],
        "instrument_name": asset.name if asset else None,
        "instrument_kind": asset.kind if asset else None,
        "quantity_milliunits": fill["units"],
        "fill_price_cents": fill["price"],
        "gross_value_cents": fill["total"],
        "fee_cents": fill["fee"],
        "net_cash_change_cents": journal["amount"] if journal else None,
        "settlement_pending": bool(settlement and settlement["released_session"] is None),
        "settlement_due_session": (
            MARKET_STAGES[settlement["due_session"]]
            if settlement and settlement["due_session"] < len(MARKET_STAGES)
            else ("session close" if settlement and settlement["released_session"] is None else None)
        ),
        "settlement_released_at": settlement["released_at"] if settlement else None,
        "matched_cost_cents": sum(lot["cost"] for lot in allocations) if allocations else None,
        "net_proceeds_cents": sum(lot["proceeds"] for lot in allocations) if allocations else None,
        "realized_gain_cents": (
            sum(lot["proceeds"] - lot["cost"] for lot in allocations) if allocations else None
        ),
        "fifo_lots": [
            {
                "bought_at_utc": lot["executed_at"],
                "quantity_milliunits": lot["units"],
                "cost_cents": lot["cost"],
                "proceeds_cents": lot["proceeds"],
            }
            for lot in allocations[:20]
        ],
        "submission": dict(submission) if submission else None,
        "journal_plans": [
            {
                "title": plan["title"],
                "thesis": _text(plan["thesis"], 400),
                "intended_risk": _text(plan["intended_risk"], 300),
                "exit_plan": _text(plan["exit_plan"], 300),
                "notes": _text(plan["notes"], 400),
                "review": _text(plan["review"], 400),
                "tags": _text(plan["tags"], 120),
                "changed_at": plan["changed_at"],
            }
            for plan in plans
        ],
    }
    return facts


def practice_summary():
    """Read stored account facts without fetching quotes or changing a wallet."""
    db = get_db()
    uid = g.user["id"]

    def rows(sql):
        return [dict(row) for row in db.execute(sql, (uid,))]

    return {
        "units": "minor = 1/100 of indicated currency, micro = 1/1000000, milliunits = 1/1000 unit",
        "wallets": rows("SELECT currency,cash_minor FROM real_wallets WHERE user_id=? ORDER BY currency LIMIT 20"),
        "positions": rows("SELECT symbol,asset_class,currency,units_milliunits,cost_basis_minor,"
                          "realized_pnl_minor,last_price_micro,last_quote_at FROM real_positions "
                          "WHERE user_id=? AND units_milliunits>0 ORDER BY updated_at DESC LIMIT 20"),
        "recent_orders": rows("SELECT id AS order_number,symbol,currency,side,order_type,units_milliunits,limit_price_micro,"
                              "stop_price_micro,status,triggered,filled_units AS filled_milliunits,submitted_at "
                              "FROM real_orders WHERE user_id=? ORDER BY id DESC LIMIT 10"),
        "recent_fills": rows("SELECT symbol,currency,side,units_milliunits,price_micro,fee_minor,"
                             "realized_pnl_minor,executed_at FROM real_fills WHERE user_id=? ORDER BY id DESC LIMIT 10"),
        "note": "Stored sourced paper account. Marks may be stale. Lists are recent samples, not totals.",
    }


def replay_summary(workspace_id):
    from .replay import balances, workspace_instruments

    db = get_db()
    workspace = db.execute("SELECT * FROM replay_workspaces WHERE id=? AND user_id=?",
                           (workspace_id, g.user["id"])).fetchone()
    if not workspace:
        return {}
    cash, units = balances(db, workspace)
    return {"mode": "historical replay", "as_of": workspace["as_of"], "cash_cents": cash,
            "starting_cash_cents": workspace["starting_cash"],
            "recent_orders": [dict(r) for r in db.execute(
                "SELECT i.symbol,o.side,o.units AS requested_milliunits,o.filled_units AS filled_milliunits,"
                "o.status,o.submitted_on,o.resolved_on,o.fill_price AS fill_price_cents,o.fee AS fee_cents "
                "FROM replay_orders o JOIN instruments i ON i.id=COALESCE(o.instrument_id,?) "
                "WHERE workspace_id=? AND submitted_on<=? AND (resolved_on IS NULL OR resolved_on<=?) "
                "ORDER BY o.id DESC LIMIT 10", (workspace["instrument_id"],workspace_id,workspace["as_of"],workspace["as_of"]))],

            "instruments": [{"symbol": row["symbol"], "venue": row["venue"], "close_cents": row["close"],
                             "held_milliunits": units.get(row["id"], 0)}
                            for row in workspace_instruments(db, workspace)]}


def account_snapshot():
    """Everything the tutor needs to understand the learner's current practice account."""
    user, db, uid = g.user, get_db(), g.user["id"]
    stage = user["stage"]
    cash = user["cash"]

    positions = db.execute(
        "SELECT symbol, units FROM positions WHERE user_id = ? AND units > 0 ORDER BY symbol",
        (uid,),
    ).fetchall()
    costs = spot_costs(db, uid)
    holdings = []
    for row in positions:
        asset = ASSETS.get(row["symbol"])
        if asset is None:
            continue
        price = asset.price(stage)
        value = total_cents(price, row["units"])
        cost = costs.get(row["symbol"], 0)
        holdings.append({
            "symbol": asset.symbol,
            "name": asset.name,
            "kind": asset.kind,
            "sector": asset.sector,
            "units_milliunits": row["units"],
            "price_cents": price,
            "market_value_cents": value,
            "cost_basis_cents": cost,
            "unrealized_pnl_cents": value - cost,
        })
    holdings_total = sum(item["market_value_cents"] for item in holdings)

    derivative_rows = open_positions(db, uid, stage)
    derivatives = [
        {
            "type": kind,
            "name": name,
            "quantity_milliunits": quantity,
            "value_cents": value,
            "unrealized_pnl_cents": pnl,
        }
        for kind, name, quantity, value, _endpoint, pnl in derivative_rows[:MAX_LIST_ITEMS]
    ]
    collateral = short_collateral(db, uid)
    equity = cash + holdings_total + extra_equity(db, uid, stage)

    fills = db.execute(
        "SELECT t.id, t.executed_at, t.side, t.symbol, t.units, t.price, t.total, t.fee, t.immediate_order_type, "
        "(SELECT SUM(m.proceeds - m.cost) FROM spot_lot_matches m WHERE m.sell_id = t.id) AS realized "
        "FROM trades t WHERE t.user_id = ? ORDER BY t.id DESC LIMIT ?",
        (uid, MAX_RECENT_FILLS),
    ).fetchall()
    recent_fills = []
    for row in fills:
        asset = ASSETS.get(row["symbol"])
        recent_fills.append({
            "fill_id": row["id"],
            "executed_at_utc": row["executed_at"],
            "side": row["side"],
            "symbol": row["symbol"],
            "name": asset.name if asset else row["symbol"],
            "units_milliunits": row["units"],
            "price_cents": row["price"],
            "gross_value_cents": row["total"],
            "fee_cents": row["fee"],
            "realized_pnl_cents": row["realized"],
            "order_type": row["immediate_order_type"] or "market",
        })

    orders = db.execute(
        "SELECT id, symbol, side, order_type, units, limit_price, stop_price, status, submitted_at "
        "FROM spot_limits WHERE user_id = ? AND status = 'open' ORDER BY id DESC LIMIT ?",
        (uid, MAX_LIST_ITEMS),
    ).fetchall()
    open_orders = [
        {
            "symbol": row["symbol"],
            "side": row["side"],
            "order_number": row["id"],
            "order_type": row["order_type"],
            "units_milliunits": row["units"],
            "limit_price_cents": row["limit_price"],
            "stop_price_cents": row["stop_price"],
            "submitted_at_utc": row["submitted_at"],
        }
        for row in orders
    ]

    alerts = db.execute(
        "SELECT symbol, direction, price, status, triggered_stage FROM price_alerts "
        "WHERE user_id = ? ORDER BY id DESC LIMIT 10", (uid,),
    ).fetchall()
    journal = db.execute(
        "SELECT title, thesis, intended_risk, exit_plan, notes, review, tags, changed_at "
        "FROM trading_journal WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (uid, MAX_JOURNAL_ENTRIES),
    ).fetchall()
    skills = db.execute(
        "SELECT activity, attempts, mastered FROM skill_progress WHERE user_id = ? ORDER BY activity LIMIT 30",
        (uid,),
    ).fetchall()

    profile = learner_profile()
    return {
        "learner": profile,
        "as_of_utc": datetime.now(timezone.utc).isoformat(),
        "sourced_paper": practice_summary(),
        "recorded_synthetic_totals": dict(db.execute(
            "SELECT COUNT(*) AS fills,COALESCE(SUM(fee),0) AS fees_cents,"
            "COALESCE(SUM(side='buy'),0) AS buys,COALESCE(SUM(side='sell'),0) AS sells,"
            "MIN(executed_at) AS first_fill_utc,MAX(executed_at) AS latest_fill_utc "
            "FROM trades WHERE user_id=?", (uid,)).fetchone()),
        "closed_lot_results": dict(db.execute(
            "SELECT COUNT(*) AS sales,COALESCE(SUM(net),0) AS realized_cents,"
            "COALESCE(SUM(net>0),0) AS winning_sales,COALESCE(SUM(net<0),0) AS losing_sales "
            "FROM (SELECT SUM(m.proceeds-m.cost) AS net FROM spot_lot_matches m "
            "JOIN trades t ON m.sell_id=t.id WHERE t.user_id=? GROUP BY m.sell_id)", (uid,)).fetchone()),
        "saved_backtests": [dict(row) for row in db.execute(
            "SELECT r.id AS run_id,i.symbol,r.start_date,r.end_date FROM backtest_runs r "
            "JOIN instruments i ON i.id=r.instrument_id WHERE r.user_id=? ORDER BY r.id DESC LIMIT 8", (uid,))],
        "market": {
            "stage_index": stage,
            "stage_name": MARKET_STAGES[stage],
            "trading_day": user["day"] + 1,
            "session_closed": bool(user["session_closed"]),
            "shorting_enabled": bool(user["shorts_enabled"]),
        },
        "portfolio": {
            "cash_cents": cash,
            "buying_power_cents": available_cash(db, uid, cash),
            "unsettled_cash_cents": pending_cash(db, uid),
            "reserved_cash_cents": reserved_cash(db, uid),
            "collateral_cents": collateral,
            "equity_cents": equity,
            "net_funding_cents": net_funding(db, uid),
            "holdings": holdings,
            "largest_spot_share_pct": round(100 * max((h["market_value_cents"] for h in holdings), default=0)
                                            / holdings_total, 2) if holdings_total else None,
            "latest_fill_review": fill_details(fills[0]["id"]) if fills else None,
            "quiet_advance_undo_available": bool(db.execute("SELECT 1 FROM market_undo WHERE user_id=?", (uid,)).fetchone()),
            "holdings_total_cents": holdings_total,
            "derivatives": derivatives,
            "recent_fills": recent_fills,
            "open_orders": open_orders,
            "alerts": [
                {
                    "symbol": row["symbol"],
                    "direction": row["direction"],
                    "price_cents": row["price"],
                    "status": row["status"],
                }
                for row in alerts
            ],
            "watchlist": watched_symbols(db, uid)[:40],
            "journal_entries": [
                {
                    "title": row["title"],
                    "thesis": _text(row["thesis"], 400),
                    "intended_risk": _text(row["intended_risk"], 300),
                    "exit_plan": _text(row["exit_plan"], 300),
                    "notes": _text(row["notes"], 400),
                    "review": _text(row["review"], 400),
                    "tags": _text(row["tags"], 120),
                    "changed_at": row["changed_at"],
                }
                for row in journal
            ],
        },
        "learning": {
            "reviews_due": db.execute("SELECT COUNT(*) FROM review_cards WHERE user_id=? "
                                      "AND due_on<=DATE('now')", (uid,)).fetchone()[0],
            "market_exercises": [dict(row) for row in db.execute(
                "SELECT e.kind,COUNT(*) AS attempts,SUM(a.correct) AS correct FROM market_exercise_attempts a "
                "JOIN market_exercises e ON e.id=a.exercise_id AND e.user_id=a.user_id "
                "WHERE a.user_id=? GROUP BY e.kind LIMIT 20", (uid,))],
            "skill_attempts": [dict(row) for row in skills],
        },
        "note": NOTE,
    }


def page_context(raw_path=""):
    """Route-aware facts for the current page, in addition to the visible page text."""
    if not raw_path:
        return {}
    parts = urlsplit(raw_path)
    path = unquote(parts.path or "")
    query = parse_qs(parts.query)
    if path.startswith("/replay/"):
        key = path.split("/")[2]
        return replay_summary(int(key)) if key.isdecimal() and len(key) <= 18 else {}
    if path.rstrip("/") == "/real-trading":
        return {"mode": "sourced paper", "symbol": query.get("symbol", [""])[0][:40]}
    if path.startswith("/markets/"):
        tf = query.get("tf", ["1D"])[0]
        tf = tf if tf in INTERVALS else "1D"
        return {"instrument": asset_context(path.split("/")[2], interval=tf), "interval": tf}
    if path.startswith("/fills/") and path.split("/")[-1].isdigit():
        return {"fill": fill_details(int(path.split("/")[-1]))}
    if path.startswith("/learn/"):
        rest = path[len("/learn/"):].strip("/")
        if rest in ("study", "tutor") and query.get("topic", query.get("lesson", [""]))[0] in BY_SLUG:
            rest = query.get("topic", query.get("lesson"))[0]
        if rest in BY_SLUG:
            return {"lesson": lesson_brief(rest)}
        if rest == "workshop/chart":
            return {"workshop": "technical_analysis", "requested_sessions": query.get("bars", ["55"])[0]}
        if rest.startswith("workshop/"):
            return {"workshop": rest.split("/", 1)[1]}
        if rest.startswith("academy/"):
            return {"campaign_page": rest.split("/", 1)[1]}
        if rest == "tutor":
            return {"tutor_page": True}
    if path == "/overview":
        return {"overview": market_overview()}
    if path == "/":
        return {}
    return {}


def learner_context():
    """Compact helper used by server-rendered AI actions."""
    if not has_request_context() or not g.get("user"):
        return {}
    from .orchestrator import preferences
    if not preferences()["personalize"] or not preferences()["sharing"]:
        return {}
    return {"objective": preferences()["objective"]} if preferences()["objective"] else {}


def activity_history(section, offset=0, symbol=None):
    """Page through recorded history. No raw SQL, credentials or cross-account identifiers."""
    queries = {
        "timeline": "SELECT feature,interaction,outcome,recorded_at FROM learner_activity WHERE user_id=?",
        "options": "SELECT underlying,kind,strike AS strike_cents,expiry_stage,contracts FROM option_positions WHERE user_id=?",
        "shorts": "SELECT symbol,units AS units_milliunits,entry_price AS entry_cents,collateral AS collateral_cents "
                  "FROM short_positions WHERE user_id=?",
        "spreads": "SELECT underlying,kind,low_strike,high_strike,expiry_stage,contracts,credit FROM option_spreads WHERE user_id=?",
        "writes": "SELECT underlying,kind,strike,expiry_stage,contracts,collateral FROM option_writes WHERE user_id=?",
        "brackets": "SELECT symbol,units AS units_milliunits,take AS take_cents,stop AS stop_cents FROM bracket_pending WHERE user_id=?",
        "depth": "SELECT symbol,stage,side,tif,units AS units_milliunits,filled_units AS filled_milliunits,status,submitted_at "
                 "FROM spot_depth_orders WHERE user_id=?",
        "replays": "SELECT w.id AS id,i.symbol,w.start_on,w.as_of,w.starting_cash,w.created_at FROM replay_workspaces w "
                   "JOIN instruments i ON i.id=w.instrument_id WHERE w.user_id=?",
        "replay_orders": "SELECT o.id AS id,o.workspace_id AS replay,i.symbol,o.side,o.status,o.submitted_on,o.resolved_on,"
                         "o.units AS units_milliunits,o.filled_units AS filled_milliunits,o.fill_price AS price_cents,o.fee AS fee_cents "
                         "FROM replay_orders o JOIN replay_workspaces w ON w.id=o.workspace_id "
                         "JOIN instruments i ON i.id=COALESCE(o.instrument_id,w.instrument_id) WHERE w.user_id=? "
                         "AND o.submitted_on<=w.as_of AND (o.resolved_on IS NULL OR o.resolved_on<=w.as_of)",
        "dividends": "SELECT p.id AS id,p.workspace_id AS replay,i.symbol,p.credited_on,p.amount AS amount_cents "
                     "FROM replay_dividend_payments p JOIN replay_workspaces w ON w.id=p.workspace_id "
                     "JOIN replay_dividend_events e ON e.id=p.event_id JOIN instruments i ON i.id=e.instrument_id "
                     "WHERE w.user_id=? AND p.credited_on<=w.as_of",
        "backtests": "SELECT r.id AS id,i.symbol,r.start_date,r.end_date,r.fast,r.slow,r.created_at FROM backtest_runs r "
                     "JOIN instruments i ON i.id=r.instrument_id WHERE r.user_id=?",
        "monte_carlo": "SELECT inputs,result,created_at FROM monte_carlo_runs WHERE user_id=?",
        "assignments": "SELECT submitted_at,details AS submission FROM classroom_submissions WHERE user_id=?",
        "settlements": "SELECT t.id AS id,t.symbol,t.side,t.executed_at,s.due_session,r.released_session,r.released_at "
                       "FROM spot_settlements s JOIN trades t ON t.id=s.trade_id LEFT JOIN spot_settlement_releases r "
                       "ON r.trade_id=t.id WHERE t.user_id=?",
        "trades": "SELECT id AS fill_id,symbol,side,units AS units_milliunits,price AS price_cents,"
                  "fee AS fee_cents,executed_at FROM trades WHERE user_id=?",
        "orders": "SELECT id AS order_number,symbol,side,order_type,status,units AS units_milliunits,"
                  "limit_price AS limit_cents,submitted_at FROM spot_limits WHERE user_id=?",
        "paper_orders": "SELECT id AS order_number,symbol,currency,order_type,side,status,"
                        "units_milliunits,limit_price_micro,submitted_at FROM real_orders WHERE user_id=?",
        "paper_fills": "SELECT symbol,currency,side,units_milliunits,price_micro,fee_minor,realized_pnl_minor,"
                       "executed_at FROM real_fills WHERE user_id=?",
        "journal": "SELECT trade_id AS fill_id,substr(title,1,100) AS title,substr(thesis,1,250) AS thesis,"
                   "substr(intended_risk,1,120) AS risk,substr(exit_plan,1,200) AS exit_plan,"
                   "substr(review,1,180) AS review,changed_at FROM trading_journal WHERE user_id=?",
        "alerts": "SELECT symbol,direction,price AS target_cents,status,created_at FROM price_alerts WHERE user_id=?",
        "ipos": "SELECT symbol,shares,allocated_shares,reserved_cash AS reserved_cents,status,created_at "
                "FROM ipo_subscriptions WHERE user_id=?",
        "cash": "SELECT j.id AS id,j.kind,j.created_at,e.amount AS amount_cents FROM cash_journals j "
                "JOIN cash_entries e ON j.id=e.journal_id WHERE j.user_id=? AND j.posted=1 AND e.account='wallet'",
        "sessions": "SELECT stage,event,cash AS cash_cents,marked_holdings AS holdings_cents,"
                    "captured_at FROM spot_equity_snapshots WHERE user_id=?",
        "lessons": "SELECT slug,best,total,attempts,updated_at FROM lesson_progress WHERE user_id=?",
        "review": "SELECT question,due_on,attempts,streak FROM review_cards WHERE user_id=?",
        "exercises": "SELECT exercise_id,correct,created_at FROM market_exercise_attempts WHERE user_id=?",
    }
    if section == "campaign":
        return campaign_history(offset)
    if section not in queries or not isinstance(offset, int) or not 0 <= offset <= 1000000:
        raise ValueError("Choose an available activity and a valid offset.")
    sql, params = queries[section], [g.user["id"]]
    if symbol and section in ("trades", "orders", "paper_orders", "paper_fills", "shorts", "alerts", "ipos",
                              "brackets", "depth", "options", "writes", "spreads", "dividends", "replays",
                              "replay_orders", "backtests", "settlements"):
        field = "underlying" if section in ("options", "writes", "spreads") else "symbol"
        sql += f" AND {field}=?"
        params.append(str(symbol).upper())
    sort = {"lessons": "updated_at DESC, slug", "review": "due_on, question"}.get(section, "id DESC")
    rows = list(get_db().execute(sql + " ORDER BY " + sort + " LIMIT 11 OFFSET ?", (*params, offset)))
    entries = [dict(r) for r in rows[:10]]
    if section == "assignments":
        for entry in entries:
            details = json.loads(entry.pop("submission"))
            entry.update({key: details.get(key) for key in ("assignment", "decision", "reasoning", "reflection")})
    if section == "monte_carlo":
        for entry in entries:
            result = json.loads(entry.pop("result"))
            entry.update(inputs=json.loads(entry["inputs"]), paths=result.get("paths"),
                         losses=result.get("loss_count"), final_percentiles_cents=(result.get("rows") or [None])[-1])
    return {"section": section, "entries": entries,
            "next_offset": offset+10 if len(rows) > 10 else None}


def campaign_history(offset=0):
    """Expose completed choices, keeping blind portfolio identities hidden during practice."""
    if type(offset) is not int or offset < 0:
        raise ValueError("Invalid activity offset.")
    state, _ = _academy_state()
    records = []
    for key in ("india", "2015", "2016"):
        book = state.get(key)
        if book:
            records.append({"practice": key, "step": book.get("step"), "cash_minor": book.get("cash"),
                            "positions": book.get("positions"), "fills": book.get("fills", [])[-20:]})
    for slot, run in state.get("books", {}).items():
        record = {k: run.get(k) for k in ("step", "tier", "shares", "cash", "orders", "equity", "passed")}
        if run.get("step", 0) >= 15:
            record["symbol"] = run.get("symbol")
        records.append({"blind_portfolio": slot, **record})
    for key in ("feedback_daily", "feedback_candles", "feedback_mind", "rules", "achievements"):
        if key in state:
            records.append({key: state[key]})
    records.extend({"date": day, "mood": mood} for day, mood in sorted(state.get("moods", {}).items(), reverse=True))
    return {"section": "campaign", "entries": records[offset:offset+10],
            "next_offset": offset+10 if len(records) > offset+10 else None}


def history_sections(message):
    """Ground common retrospective questions even on models without function calling."""
    patterns = {
        "timeline": r"activity|everything|visited|what (?:did|have) i|last session|yesterday|today",
        "campaign": r"campaign|workshop|blind|practice wallet|mood|daily challenge|psychology|candles",
        "assignments": r"assignment|reflection|submission",
        "backtests": r"backtest|strateg(?:y|ies)",
        "monte_carlo": r"monte carlo|simulation runs?|percentile",
        "replay_orders": r"replay|historical trade",
        "dividends": r"dividend",
        "settlements": r"settle|delivery",
        "depth": r"depth|order book",
        "paper_fills": r"paper trade|paper account|sourced",
        "exercises": r"exercise|attempt|wrong answer",
        "cash": r"funding|transfer|cash flow|deposit|withdraw",
        "journal": r"journal|thesis|exit plan",
        "trades": r"trades?|sold|bought|fills?",
    }
    patterns.update({"orders":r"orders?", "options":r"option", "shorts":r"short", "alerts":r"alert",
                     "ipos":r"ipo", "lessons":r"lesson", "review":r"review cards", "sessions":r"market sessions",
                     "spreads":r"spread", "writes":r"written", "brackets":r"bracket", "replays":r"workspace",
                     "paper_orders":r"paper orders?"})
    return [section for section, pattern in patterns.items() if re.search(pattern, message, re.I)]


def question_history(message):
    matching = history_sections(message)
    return [activity_history(section) for section in matching[:3]]


def trade_summary(mode="synthetic", symbol=None, start=None, end=None):
    """Group the full requested range by currency. Never add incompatible wallet units."""
    from datetime import date

    if mode not in ("synthetic", "paper"):
        raise ValueError("Choose synthetic or paper.")
    for day in (start, end):
        if day and date.fromisoformat(day).isoformat() != day:
            raise ValueError("Use ISO calendar dates.")
    if start and end and start > end:
        raise ValueError("Start must precede the end.")
    params = [g.user["id"]]
    conditions = ["t.user_id=?"]
    for clause, value in (("t.symbol=?", symbol.upper() if symbol else None),
                          ("t.executed_at>=?", start), ("t.executed_at<=?", end+" 23:59:59.999999" if end else None)):
        if value:
            conditions.append(clause)
            params.append(value)
    source = ("SELECT 'USD' AS currency,t.side,t.fee AS fee,"
              "(SELECT SUM(m.proceeds-m.cost) FROM spot_lot_matches m WHERE m.sell_id=t.id) AS pnl FROM trades t "
              if mode == "synthetic" else
              "SELECT t.currency,t.side,t.fee_minor AS fee,t.realized_pnl_minor AS pnl FROM real_fills t ")
    sql = ("WITH selected AS (" + source + "WHERE " + " AND ".join(conditions) + ") "
           "SELECT currency,COUNT(*) AS fills,SUM(side='buy') AS buys,SUM(side='sell') AS sells,"
           "SUM(fee) AS fees_minor,COALESCE(SUM(pnl),0) AS realized_minor,"
           "COUNT(CASE WHEN pnl>0 THEN 1 END) AS wins,COUNT(CASE WHEN pnl<0 THEN 1 END) AS losses,"
           "COUNT(CASE WHEN pnl=0 THEN 1 END) AS break_even FROM selected GROUP BY currency")
    return {"mode": mode, "symbol": symbol, "from_utc": start, "through_utc": end,
            "totals": [dict(row) for row in get_db().execute(sql, params)],
            "note": "Realized spot P&L includes fees. Do not subtract fees again. Open holdings are not realized."}


def trade_alternative(gross,side,gain):
    """Stress the same quantity at a 5% worse price. Round the gross difference to cents."""
    delta = (gross*5+50)//100
    if side=="buy":
        return (f"A 5% drop just after purchase would reduce this position by ${delta/100:.2f} before exit fees. "
                f"Half the exposure would risk roughly ${delta/200:.2f} on the same move. Compare that with your loss limit.")
    if gain is None:
        return "The matched entry cost is missing. Check the receipt before evaluating profit."
    return (f"At a 5% lower sale price with fees held fixed, the FIFO result would be ${(gain-delta)/100:.2f}. "
            "Compare that downside with your planned exit. This is a hypothetical change, not a forecast.")
