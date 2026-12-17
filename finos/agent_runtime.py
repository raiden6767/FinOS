"""Request budgets and sanitized run state. Only server events may transition state."""

import json
import re
import secrets
import time
from contextlib import nullcontext

from flask import g, has_request_context, request

from .db import get_db
from .orchestrator import limits, preferences, redact

TERMINAL = ("completed", "cancelled", "failed", "denied")


def begin(intent):
    if not has_request_context() or not g.get("user") or g.get("run"):
        return True
    key = request.form.get("task_id", "")
    if not re.fullmatch("[0-9a-f]{32}", key):
        key = secrets.token_hex(16)
    g.audit = {"intent": intent, "requests": 0, "tools": [], "market_calls": 0, "sources": []}
    g.started = time.monotonic()
    g.run = key
    db = get_db()
    from .agent import prune

    prune(db, g.user["id"])
    with db:
        return bool(
            db.execute(
                "INSERT OR IGNORE INTO agent_runs(id,user_id,intent,status) VALUES(?,?,?,'initializing')",
                (key, g.user["id"], intent),
            ).rowcount
        )


def status(state, result=None):
    if not has_request_context() or not g.get("run"):
        return True
    g.audit["elapsed_ms"] = int(1000 * (time.monotonic() - g.started))
    db = get_db()
    with nullcontext() if db.in_transaction else db:
        return bool(
            db.execute(
                "UPDATE agent_runs SET status=?,updated=CURRENT_TIMESTAMP,audit=?,result=COALESCE(?,result) "
                "WHERE id=? AND user_id=? AND status NOT IN ('cancelled','failed','completed','denied')",
                (
                    state,
                    json.dumps(g.audit),
                    json.dumps(result) if result is not None else None,
                    g.run,
                    g.user["id"],
                ),
            ).rowcount
        )


def market_request():
    if has_request_context() and g.get("run") and g.get("model_active"):
        if g.audit["market_calls"] >= limits("DATA_REQUESTS", 5) or not status("executing tool"):
            raise ValueError("Market request budget exhausted.")
        g.audit["market_calls"] += 1


def validate(schema, args):
    props = schema.get("properties", {})
    if not isinstance(args, dict) or set(args) - set(props) or set(schema.get("required", [])) - set(args):
        return False
    for key, value in args.items():
        field = props[key]
        if "enum" in field and value not in field["enum"]:
            return False
        if field.get("type") == "array":
            if (
                not isinstance(value, list)
                or len(value) > 4
                or not all(isinstance(x, str) and len(x) <= 50 for x in value)
            ):
                return False
        elif field.get("type") == "integer":
            if type(value) != int or not 0 <= value < 2**63:
                return False
        elif field.get("type") == "boolean":
            if type(value) != bool:
                return False
        elif not isinstance(value, str) or len(value) > 120 or re.search(r"://|\.\.|[\x00-\x1f]", value):
            return False
    return True


def invoke(name, args):
    from .ai_market_tools import REGISTRY, execute_tool

    spec = REGISTRY.get(name)
    if (
        not g.get("user")
        or not spec
        or name not in g.get("allowed_reads", ())
        or not validate(spec["parameters"], args)
    ):
        return {"ok": False, "error": "Unauthorized tool arguments."}
    if name == "activity_history":
        section = args.get("section")
        if (
            section not in g.get("allowed_sections", ())
            or g.agent_intent == "learning"
            and section not in ("lessons", "review", "exercises", "campaign", "assignments")
            or section == "timeline"
            and not preferences()["activity"]
        ):
            return {"ok": False, "error": "Access denied."}
    if not status("executing tool"):
        return {"ok": False, "error": "Task stopped."}
    g.model_active = True
    try:
        result = execute_tool(name, args)
    finally:
        g.model_active = False
    if not isinstance(result, dict) or result.get("ok") is not True:
        return {"ok": False, "error": "No verified data available for this request."}
    if name == "review_fill" and not g.get("include_plan"):
        result["data"].pop("journal_plans", None)
    meta = result.get("meta") or {}
    if meta.get("provider") and g.get("audit"):
        g.audit["sources"].append({k: str(meta.get(k, ""))[:55] for k in ("provider", "as_of", "currency")})
    return redact(result)
