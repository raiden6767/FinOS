"""Interactive AI tutor: page-aware chat and optional after-trade coaching."""

import json
import re
import time

from flask import Blueprint, current_app, g, jsonify, request, session

from . import knowledge, tutor
from .db import get_db
from .academy import load as academy_state, weakness

coach = Blueprint("coach", __name__)
SENT = {}      # user id -> recent request times; ponytail: per-process limiter, use shared storage if run multi-worker
MINE = re.compile(r"\b(my|mine|me|i|i've|i'm|portfolio|holdings?|positions?|goals?|lessons?|progress|journal|alerts?|watchlist|orders?|trades?|shorts?|options?|ipo|backtests?)\b", re.I)
LISTING = re.compile(r"\b(which|list|sectors?|best|worst|cheap|cheapest|safest|compare|stocks|etfs?|crypto|forex|bonds?|futures?|funds?|tech|energy|top|biggest|available|options)\b", re.I)
LIMIT = 20     # requests per minute per account


def throttled(user_id):
    now = time.monotonic()
    recent = [t for t in SENT.get(user_id, []) if now - t < 60]
    SENT[user_id] = recent + [now]
    return len(recent) >= LIMIT


def safe_snapshot():
    try:
        return snapshot()
    except Exception:      # a bad account detail must never stop the tutor answering
        current_app.logger.exception("tutor snapshot failed")
        return {}


def snapshot():
    user = g.user
    practice, _ = academy_state()
    topic = weakness(practice)
    held = [{"symbol": r["symbol"], "units": r["units"] / 1000}
            for r in get_db().execute("SELECT symbol, units FROM positions WHERE user_id = ? AND units > 0", (user["id"],))]
    return {"teaching_level": practice.get("level","Beginner"), "learning_goal": practice.get("goal","Investing"), "study_focus": topic, "correct_and_missed": practice.get("scores", {}).get(topic, [0, 0]), "cash_usd": user["cash"] / 100, "trading_day": user["day"] + 1, "session_stage": user["stage"] + 1,
            "holdings": held[:15], "note": "All prices are synthetic practice data."}


def page_endpoint():
    try:
        return current_app.url_map.bind("").match(request.form.get("page", "")[:80])[0]
    except Exception:
        return ""


def safe(fn, *args):
    try:
        return fn(*args)
    except Exception:      # missing market data must never stop the tutor answering
        current_app.logger.exception("tutor context failed")
        return {}


def ask(task, context, as_json=False):
    if g.user is None:
        return jsonify(error="Sign in to use the tutor."), 401
    if not tutor.enabled():
        return jsonify(error="Add an API key in Settings to use the tutor."), 503
    if throttled(g.user["id"]):
        return jsonify(error="Slow down a little and try again in a minute."), 429
    try:
        return jsonify(answer=tutor.explain(task, context, as_json))
    except tutor.TutorUnavailable as exc:
        return jsonify(error=tutor.UNAVAILABLE_MESSAGE + (f" ({exc.reason})" if exc.reason else "")), 503


def ticket_buttons(message):
    """A reliable 'open this stock' button for the first instrument the learner named, even if the model sent none."""
    try:
        return [b for b in (knowledge.action(f"ticket:{s}", f"Open {s}") for s in knowledge.mentioned(message, "")[:1]) if b]
    except Exception:
        return []


@coach.post("/tutor/chat")
def chat():
    message = request.form.get("message", "").strip()
    if not 1 <= len(message) <= tutor.MAX_QUESTION_LENGTH:
        return jsonify(error=f"Ask in up to {tutor.MAX_QUESTION_LENGTH} characters."), 400
    try:
        turns = json.loads(request.form.get("history", "[]"))[-6:]
        history = [{"role": "tutor" if t["role"] == "tutor" else "learner", "text": str(t["text"])[:1500]} for t in turns]
    except (ValueError, TypeError, KeyError):
        history = []
    try:
        items = [{"i": int(t["i"]), "text": str(t["text"])[:80]} for t in json.loads(request.form.get("targets", "[]"))[:40]]
    except (ValueError, TypeError, KeyError):
        items = []
    context = {"learner_message": message, "conversation_so_far": history, "page": request.form.get("page", "")[:80],
               "items_on_page": items, "account": safe_snapshot(),
               "app_guide": safe(knowledge.guide, page_endpoint(), message),
               "market": safe(knowledge.market, message, request.form.get("page", "")[:80])}
    # Only attach the bulky blocks a question can use, so small local models keep room to answer.
    if MINE.search(message):
        context["my_activity"] = safe(knowledge.account)
    if LISTING.search(message):
        context["all_instruments_symbol_type_sector_price_change_pct"] = safe(knowledge.instruments)
    reply = ask("Match vocabulary and detail to the account teaching level and learning goal. Continue the tutoring conversation. Reply as JSON: "
                '{"answer":"short plain-text reply","steps":[{"target":<i from items_on_page>,"title":"3-6 words","text":"1-2 sentences"}]}. '
                "Give steps (2 to 6, in order) only when the learner asks how to do something on this page or wants a walkthrough; "
                "otherwise steps is []. Each step must point at an item that is really needed for the task. "
                'Also add "actions": up to 3 buttons that open a page worth visiting next, as {"go":"<key>","label":"2-4 words"}. '
                "Keys: " + ", ".join(knowledge.GO) + ', or "ticket:SYMBOL" for an instrument. Use [] when no page helps.', context, True)
    if reply.status_code != 200:
        return reply
    raw = reply.get_json()["answer"].strip().removeprefix("```json").removesuffix("```").strip()
    try:
        data = json.loads(raw)
        valid = {t["i"] for t in items}
        steps = [{"target": t["target"], "title": str(t["title"])[:60], "text": str(t["text"])[:320]}
                 for t in data.get("steps", [])[:6] if isinstance(t["target"], int) and t["target"] in valid]
        buttons = [b for b in (knowledge.action(t.get("go"), t.get("label", "")) for t in data.get("actions", [])[:3] if isinstance(t, dict)) if b]
        return jsonify(answer=str(data["answer"])[:1500], steps=steps, actions=buttons + ticket_buttons(message))
    except (ValueError, TypeError, KeyError, AttributeError):
        return jsonify(answer=raw[:1500], steps=[], actions=ticket_buttons(message))      # the model ignored the format: still show what it said


@coach.post("/tutor/hint")
def hint():
    if g.user is None or not g.user["tutor_coach"]:
        return jsonify(answer="")
    trade = session.pop("coach_trade", None)
    if not trade:
        return jsonify(answer="")
    return ask("The learner just made this practice trade. In two or three short sentences, say what is worth noticing "
               "(position size, diversification, cash left, what to watch next) and end with one thing to try. No predictions.",
               {"trade": trade, "account": safe_snapshot()})

