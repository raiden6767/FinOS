"""Tutor actions use the signed-in learner's existing FinOS controls."""

import json
import re

from flask import abort, current_app, g, request, url_for

from . import coach_actions
from .db import get_db
from .orchestrator import preferences

LABELS = {
    "reset_all": "Reset everything in this practice account? Archive your old wallet, trades, study progress, tutor memory and settings. Start with $10,000. Keep your login, recovery, privacy choices and tutor connection. This cannot be undone.",
    "reset_wallet": "Archive the current practice wallet and orders. Start with $10,000 and keep course progress, login and tutor connection. This cannot be undone.",
    "forget": "Clear tutor memory, saved objective and activity history. Disable memory and activity recording.",
    "revoke": "Revoke the tutor’s delegated trading permission.",
    "clear_watchlist": "Remove all symbols from your watchlist.",
    "clear_alerts": "Remove all your synthetic price alerts.",
}


def command(text):
    for kind, pattern in (
        (
            "reset_all",
            r"(?:reset|wipe|clear|restart|delete) (?:everything|all(?: my data)?|(?:my |the )?(?:entire )?(?:account|app|finos|progress and wallet))|start (?:completely )?over from scratch",
        ),
        (
            "reset_wallet",
            r"reset (?:my |the )?(?:wallet|portfolio|trading account|balance)|start over",
        ),
        (
            "forget",
            r"(?:forget|clear|reset|delete) (?:all )?(?:(?:my|your|tutor) )?(?:memory|memories|tutor memory)",
        ),
        (
            "revoke",
            r"(?:stop|disable|revoke) (?:all )?(?:delegation|trading permissions|delegated trading)",
        ),
        ("clear_watchlist", r"(?:clear|reset|empty) (?:my )?watchlist"),
        ("clear_alerts", r"(?:clear|delete|remove) (?:all )?(?:my )?(?:price )?alerts"),
    ):
        if re.fullmatch(pattern, text):
            return {"kind": kind}
    transfer = re.fullmatch(
        r"(deposit|withdraw|add) \$?(\d{1,9}(?:\.\d{1,2})?)(?: (?:dollars|usd|practice cash))?(?: (?:to|from) my wallet)?",
        text,
    )
    if transfer:
        return {
            "kind": "funding",
            "action": "withdraw" if transfer[1] == "withdraw" else "deposit",
            "amount": transfer[2],
        }
    alert = re.fullmatch(
        r"(?:set (?:an? )?(?:price )?alert (?:for |on )?|alert me (?:if |when )?|alert )([a-z0-9.-]+) (?:is |goes )?(above|below) \$?(\d{1,9}(?:\.\d{1,2})?)",
        text,
    )
    if alert:
        return {
            "kind": "alert",
            "symbol": alert[1].upper(),
            "direction": alert[2],
            "price": alert[3],
        }
    return None


def prepare(action):
    kind = action["kind"]
    if kind == "funding":
        from .derivs import cents

        label = f"{action['action'].title()} ${cents(action['amount']) / 100:,.2f} in practice cash."
    elif kind == "alert":
        label = f"Set a price alert for {action['symbol']} {action['direction']} ${action['price']}."
    else:
        label = LABELS[kind]
    payload = dict(action, owner=g.user["id"], run=g.run)
    return {
        "label": label,
        "token": coach_actions.signer().dumps(payload),
        "reset": kind.startswith("reset_"),
    }


def confirm(action):
    kind = action["kind"]
    if (
        kind.startswith("reset_")
        and request.form.get("confirm", "").strip().upper() != "RESET"
    ):
        abort(400, "Type RESET to confirm.")
    with get_db() as db:
        changed = db.execute(
            "UPDATE agent_runs SET result=? WHERE id=? AND user_id=? AND status='completed' AND result='{}'",
            ('{"consumed":true}', action["run"], g.user["id"]),
        )
        if not changed.rowcount:
            abort(409, "This action was already used or expired.")
    from . import progression

    if kind == "trade":
        if action.get("mode") == "paper":
            if not progression.has_capability("market_explorer"):
                abort(403, progression.locked_message("market_explorer"))
        else:
            ok, message = progression.can_trade_asset(
                str(action.get("symbol", "")), action.get("side", "buy"),
                action.get("order_type", "limit" if action.get("limit_price") else "market"),
            )
            if not ok:
                abort(403, message)
    views = current_app.view_functions
    if kind.startswith("reset_"):
        return views["reset_account"](full=kind == "reset_all")
    if kind == "funding":
        return views["derivs.funding"](proposal=action)
    if kind == "alert":
        return views["pro.alerts"](proposal=action)
    if kind in ("forget", "revoke"):
        return views["agent.center"](proposal={"op": kind})
    from flask import flash, redirect

    table, endpoint = {
        "clear_watchlist": ("spot_watchlist", "portfolio"),
        "clear_alerts": ("price_alerts", "pro.alerts"),
    }[kind]
    with db:
        db.execute(f"DELETE FROM {table} WHERE user_id=?", (g.user["id"],))
    flash(
        "Watchlist cleared." if kind == "clear_watchlist" else "Price alerts cleared.",
        "success",
    )
    return redirect(url_for(endpoint), 303)


def preview(action):
    if g.get("audit") is not None:
        g.audit["action_kind"] = action["kind"]
    if action["kind"] in LABELS or action["kind"] in ("funding", "alert"):
        proposal = prepare(action)
    else:
        proposal = coach_actions.prepare(action)
    if action["kind"] in (
        "trade",
        "cancel",
        "watch",
        "unwatch",
        "advance",
        "undo",
        "funding",
        "alert",
    ):
        proposal["direct"] = bool(preferences().get("direct_control", 1))
    return proposal


SPEC = {
    "name": "finos_control",
    "description": (
        "Operate FinOS for a learner request. Use command for a reviewed virtual action: buy 2 AAPL, sell 1 MSFT, "
        "paper buy 1 AAPL at 200, cancel order 3, watch AAPL, unwatch AAPL, advance, undo, deposit 100, withdraw 20, "
        "alert AAPL above 250, clear alerts, clear watchlist, revoke delegation, clear memory, reset wallet or reset everything. "
        "For other actions use inspect to find current page forms and destinations, then fill or open. "
        "Use values as a JSON string mapping field names to strings. Never invent missing order details. "
        "Supported virtual commands execute by default. Only issue commands explicitly requested by the learner."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "operation": {
                "type": "string",
                "enum": ["command", "inspect", "fill", "open"],
            },
            "command": {"type": "string"},
            "form": {"type": "integer"},
            "values": {"type": "string"},
            "destination": {"type": "string"},
        },
        "required": ["operation"],
        "additionalProperties": False,
    },
}


def enable(message, page):
    if page.startswith("/replay") or not re.search(
        r"^(?:(?:please|can you|could you|would you|help me|i want (?:you )?to) )*(?:control|open|take me|go to|fill|submit|set|put|create|make|start|change|adjust|update|place|remove|add|delete|clear|reset|wipe|deposit|withdraw|transfer|buy|sell|purchase|cancel|undo|advance|watch|unwatch|revoke|disable|enable|save|run|do|execute|move|turn|schedule|use|enter|configure|manage|show me the controls)\b",
        message,
        re.I,
    ):
        return
    g.control_enabled = True


def forms():
    if not preferences()["sharing"]:
        return []
    raw = request.form.get("forms", "[]")
    if len(raw) > 8000:
        return []
    try:
        items = json.loads(raw)
    except (ValueError, RecursionError):
        return []
    if not isinstance(items, list):
        return []
    clean = []
    for item in items[:30]:
        if not isinstance(item, dict) or not isinstance(item.get("fields"), list):
            return []
        names = [
            n
            for n in item["fields"][:30]
            if isinstance(n, str)
            and re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", n)
            and not re.search("password|token|key|csrf|secret|email|recovery", n, re.I)
        ]
        purpose = item.get("purpose")
        if purpose not in (
            "deposit",
            "withdraw",
            "calculate",
            "save",
            "buy",
            "sell",
            "search",
            "compare",
        ):
            purpose = ""
        clean.append({"form": len(clean), "fields": names, "purpose": purpose})
    return clean


def control(args):
    from .capabilities import registry
    from .orchestrator import redact

    from . import progression

    destinations = {
        k: v
        for k, v in registry().items()
        if v["permission"] == "learner"
        and not v["inputs"]
        and not v["route"].startswith(("/export", "/logout", "/admin", "/api/"))
        and progression.endpoint_visible(k, g.user["id"])
    }
    op = args.get("operation")
    if op == "inspect":
        return {"ok": True, "forms": forms(), "destinations": list(destinations)}
    if g.get("control_result"):
        return {"ok": False, "error": "Only one action per request."}
    if op == "command" and isinstance(args.get("command"), str):
        text = coach_actions.conversational_text(args["command"][:180])
        action = command(text) or coach_actions.command(text)
        if not action:
            return {"ok": False, "error": "Unknown command or missing details."}
        if action["kind"] in ("reset_all", "reset_wallet") and not re.search(
            r"\b(reset|wipe|start over|restart|erase|clear everything|delete everything)\b",
            request.form["message"],
            re.I,
        ):
            return {
                "ok": False,
                "error": "The learner must explicitly request a reset.",
            }
        try:
            g.control_result = {"proposal": preview(action)}
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
    elif (
        op == "open"
        and isinstance(args.get("destination"), str)
        and args["destination"] in destinations
    ):
        dest = args["destination"]
        g.control_result = {
            "actions": [
                {"url": url_for(dest), "label": "Open " + destinations[dest]["name"]}
            ]
        }
    elif op == "fill" and type(args.get("form")) is int:
        items = forms()
        index = args["form"]
        try:
            values = json.loads(args.get("values", "{}"))
        except (ValueError, TypeError, RecursionError):
            return {"ok": False, "error": "Invalid values."}
        if not (
            0 <= index < len(items)
            and isinstance(values, dict)
            and values
            and set(values) <= set(items[index]["fields"])
            and all(
                isinstance(v, str) and len(v) <= 500 and redact(v) == v
                for v in values.values()
            )
        ):
            return {"ok": False, "error": "Choose fields from the current form."}
        g.control_result = {"fill": {"form": index, "values": values}}
    else:
        return {"ok": False, "error": "Choose a registered operation."}
    return {
        "ok": True,
        "status": "Prepared for learner review. No change has been made.",
    }
