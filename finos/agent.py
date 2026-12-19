"""Owner-only local tutor control plane. The model requests changes through registered FinOS actions."""

import json
import secrets
import time

from flask import (
    Blueprint,
    abort,
    current_app,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from . import agent_runtime as runtime
from . import coach_actions, spot
from .capabilities import GUIDES, guide
from .content import ASSETS
from .db import get_db
from .demonstrations import RECIPES, demonstrate
from .orchestrator import memories, preferences, redact

agent = Blueprint("agent", __name__, url_prefix="/agent")
FLAGS = ("memory", "activity", "personalize", "proactive", "sharing")


@agent.before_request
def authenticate():
    if not g.user:
        abort(401)


@agent.app_context_processor
def tab_context():
    if not g.get("user"):
        return {}
    prefs = preferences()
    nudge = None
    if prefs["proactive"] and prefs["memory"]:
        patterns = memories()
        if patterns and patterns[0]["occurrences"] > 1:
            nudge = patterns[0]["evidence"]
    grant = active(get_db()) if session.get("grant") else None
    from .capabilities import registry

    page = registry().get(request.endpoint, {})
    return dict(
        coach_grant=grant,
        coach_direct=bool(prefs.get("direct_control", 1)),
        coach_page=next(iter(page.get("guides", [])), None),
        coach_tab=session.setdefault("coach_tab", secrets.token_hex(12)) + "-" + str(prefs["generation"]),
        coach_nudge=nudge,
        coach_memory=prefs["memory"],
    )


def prune(db, uid):
    age = f"-{preferences()['days']} days"
    with db:
        db.execute(
            "DELETE FROM learner_activity WHERE user_id=? AND recorded_at<datetime('now',?)", (uid, age)
        )
        db.execute("DELETE FROM agent_memory WHERE user_id=? AND changed<datetime('now',?)", (uid, age))
        db.execute(
            "UPDATE agent_runs SET status='failed' WHERE user_id=? AND updated<datetime('now','-5 minutes') "
            "AND status NOT IN ('failed','completed','denied','cancelled')",
            (uid,),
        )


def active(db):
    return db.execute(
        "SELECT * FROM agent_grants WHERE user_id=? AND nonce=? AND expires>? AND operations>0",
        (g.user["id"], session.get("grant"), int(time.time())),
    ).fetchone()


@agent.route("", methods=["GET", "POST"])
def center(proposal=None):
    uid, db = g.user["id"], get_db()
    if request.method == "POST":
        form = (proposal or request.form)
        op = form.get("op")
        with db:
            db.execute("INSERT OR IGNORE INTO agent_preferences(user_id,direct_control) VALUES(?,0)", (uid,))
            if op == "direct" and proposal is None:
                db.execute("UPDATE agent_preferences SET direct_control=? WHERE user_id=?",
                           (int(form.get("enable") == "yes"), uid))
            elif op == "save":
                days = form.get("days")
                if days not in ("7", "30", "90"):
                    abort(400)
                db.execute(
                    "UPDATE agent_preferences SET memory=?,activity=?,personalize=?,proactive=?,sharing=?,"
                    "days=?,objective=?,generation=generation+1 WHERE user_id=?",
                    (
                        *[int(k in form) for k in FLAGS],
                        int(days),
                        redact(form.get("objective", "")[:160]),
                        uid,
                    ),
                )
            elif op == "forget":
                for table in ("agent_memory", "learner_activity"):
                    db.execute(f"DELETE FROM {table} WHERE user_id=?", (uid,))
                db.execute(
                    "UPDATE agent_preferences SET memory=0,activity=0,objective='',generation=generation+1 WHERE user_id=?",
                    (uid,),
                )
            elif op == "correct":
                evidence = redact(form.get("evidence", "").strip()[:220])
                key = uid, form.get("topic")
                if evidence:
                    db.execute(
                        "UPDATE agent_memory SET evidence=?,occurrences=1,changed=CURRENT_TIMESTAMP WHERE user_id=? AND topic=?",
                        (evidence, *key),
                    )
                else:
                    db.execute("DELETE FROM agent_memory WHERE user_id=? AND topic=?", key)
            elif op == "grant":
                from . import progression

                if not progression.has_capability("ai_delegation"):
                    abort(403, progression.locked_message("ai_delegation"))
                try:
                    budget, count, minutes = (int(form[k]) for k in ("budget", "count", "minutes"))
                except ValueError:
                    abort(400)
                if not (
                    1 <= budget <= 100000
                    and 1 <= count <= 20
                    and 1 <= minutes <= 60
                    and form["category"] in ("Stock", "ETF")
                ):
                    abort(400)
                session["grant"] = secrets.token_hex(16)
                db.execute(
                    "INSERT OR REPLACE INTO agent_grants VALUES(?,?,?,?,?,?,?,?,?)",
                    (
                        uid,
                        session["grant"],
                        int(time.time()) + minutes * 60,
                        form["category"],
                        budget * 100,
                        budget * 100,
                        count,
                        int("sell" in form),
                        int("cancel" in form),
                    ),
                )
            elif op == "revoke":
                db.execute("UPDATE agent_preferences SET direct_control=0 WHERE user_id=?", (uid,))
                db.execute("DELETE FROM agent_grants WHERE user_id=?", (uid,))
                session.pop("grant", None)
            else:
                abort(400)
        return redirect(url_for("agent.center"), 303)
    prune(db, uid)
    runs = db.execute(
        "SELECT * FROM agent_runs WHERE user_id=? ORDER BY rowid DESC LIMIT 30", (uid,)
    ).fetchall()
    return render_template(
        "agent.html",
        reversal=db.execute(
            "SELECT snapshot FROM market_undo WHERE user_id=?", (uid,)
        ).fetchone(),
        diagnostics=current_app.config.get("AGENT_DIAGNOSTICS", False),
        prefs=preferences(),
        patterns=memories(),
        runs=[
            {
                **dict(row),
                "summary": json.loads(row["audit"]),
                "receipt": json.loads(row["result"]),
            }
            for row in runs
        ],
        grant=active(db),
        guides=[guide(k) for k in GUIDES],
        recipes=RECIPES,
    )


@agent.get("/export")
def export():
    prune(get_db(), g.user["id"])
    rows = get_db().execute(
        "SELECT feature,interaction,outcome,recorded_at FROM learner_activity WHERE user_id=?",
        (g.user["id"],),
    )
    return jsonify(
        redact(dict(preferences=preferences(), memory=memories(), activity=[dict(r) for r in rows]))
    )


@agent.get("/guide/<key>")
def tutorial(key):
    from .capabilities import walkthrough

    if key not in GUIDES:
        abort(404)
    return jsonify(walkthrough(key))


def lookup(key):
    row = (
        get_db()
        .execute(
            "SELECT intent,status,audit,result FROM agent_runs WHERE id=? AND user_id=?", (key, g.user["id"])
        )
        .fetchone()
    )
    if not row:
        abort(404)
    return jsonify(
        id=key,
        status=row["status"],
        intent=row["intent"],
        audit=json.loads(row["audit"]),
        result=json.loads(row["result"]),
    )


@agent.route("/run/<key>", methods=["GET", "POST"])
def run(key):
    if request.method == "POST":
        db = get_db()
        with db:
            db.execute(
                "UPDATE agent_runs SET status='cancelled',updated=CURRENT_TIMESTAMP WHERE id=? AND user_id=? "
                "AND status NOT IN ('completed','cancelled','failed','denied')",
                (key, g.user["id"]),
            )
    return lookup(key)


@agent.post("/demo/<recipe>")
def demo(recipe):
    if recipe not in RECIPES:
        abort(404)
    if not runtime.begin("demo/" + recipe):
        return lookup(g.pop("run"))
    try:
        steps = demonstrate(recipe, lambda steps: runtime.status("running demonstration", dict(steps=steps)))
        runtime.status("completed", dict(steps=steps))
    except InterruptedError:
        pass
    except Exception as error:  # noqa: BLE001 - fail closed without exposing exercise or DB content
        g.audit["error"] = type(error).__name__
        runtime.status("failed")
    return lookup(g.run)


def delegated(message):
    """The explicit delegate prefix is parsed locally. Authorization and receipt commit with the execution."""
    from . import parse_units, progression
    from .equity import mark_equity
    from .market_series import live_price

    if not progression.has_capability("ai_delegation"):
        runtime.status("denied")
        return jsonify(error=progression.locked_message("ai_delegation")), 403
    uid, db = g.user["id"], get_db()
    cmd = coach_actions.command(message) or {}
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            if not runtime.status("authorizing"):
                raise ValueError
            grant = active(db)
            if not grant or cmd.get("mode") != "synthetic" or cmd.get("limit"):
                raise ValueError
            spent = 0
            if cmd["kind"] == "cancel" and grant["cancel"]:
                order = db.execute(
                    "SELECT symbol FROM spot_limits WHERE user_id=? AND id=? AND status='open'",
                    (uid, cmd["order"]),
                ).fetchone()
                if not order or ASSETS[order[0]].kind != grant["category"]:
                    raise ValueError
                db.execute(
                    "UPDATE spot_limits SET status='cancelled' WHERE user_id=? AND id=?", (uid, cmd["order"])
                )
                answer = f"Tutor cancelled synthetic order #{cmd['order']}."
            elif cmd["kind"] == "trade":
                side, asset, units = cmd["side"], ASSETS[cmd["symbol"].upper()], parse_units(cmd["units"])
                wallet = spot.wallet(db, uid)
                stage = wallet["stage"]
                if (
                    asset.kind != grant["category"]
                    or not asset.listed(stage)
                    or wallet["session_closed"]
                    or side == "sell"
                    and not grant["sell"]
                ):
                    raise ValueError
                if db.execute(
                    "SELECT 1 FROM trades WHERE user_id=? AND order_id=? UNION ALL "
                    "SELECT 1 FROM spot_limits WHERE user_id=? AND order_key=?",
                    (uid, g.run, uid, g.run),
                ).fetchone():
                    raise ValueError
                if db.execute("SELECT day FROM users WHERE id=?", (uid,)).fetchone()[0] != g.user["day"]:
                    raise ValueError
                price = asset.price(stage)
                if current_app.config["LIVE_FILLS"]:
                    price = live_price(asset, stage, time.time())
                    impact = min(100, spot.total_cents(price, units) // 200000)
                    price = price * (10000 + (impact if side == "buy" else -impact)) // 10000
                fee = current_app.config["SPOT_FEE_BPS"]
                gross = spot.total_cents(price, units)
                spent = gross + spot.execution_fee(gross, fee)
                if spent > grant["remaining"]:
                    raise ValueError
                fill = spot.execute_fill(
                    db,
                    wallet,
                    uid,
                    g.run,
                    asset,
                    side,
                    units,
                    price,
                    fee,
                    current_app.config["SPOT_SCHEDULED_SETTLEMENT"],
                    immediate_order_type="market",
                )
                mark_equity(db, uid, "fill")
                answer = f"Tutor synthetic fill #{fill} · {side} {units / 1000:g} {asset.symbol} at ${price / 100:.2f}. Fees ${(spent - gross) / 100:.2f}."
            else:
                raise ValueError
            db.execute(
                "UPDATE agent_grants SET remaining=remaining-?, operations=operations-1 WHERE user_id=?",
                (spent, uid),
            )
            if not runtime.status("completed", dict(answer=answer)):
                raise ValueError
        return jsonify(answer=answer, steps=[], actions=[])
    except (KeyError, ValueError):
        runtime.status("denied")
        return jsonify(error="Command outside the active grant, budget or wallet limits. No change."), 403


@agent.get("/usage")
def usage():
    """Aggregate recent usage locally. Only apply a quoted rate to its matching endpoint and model."""
    from urllib.parse import urlsplit
    from decimal import Decimal, InvalidOperation
    from .tutor import configuration
    from .orchestrator import limits

    config = configuration()
    endpoint, model = (urlsplit(config[0]).hostname, config[1]) if config else ("", "")
    groups = {}
    for row in get_db().execute(
        "SELECT status,audit,created FROM agent_runs WHERE user_id=? AND created>=datetime('now','-30 days') ORDER BY rowid DESC",
        (g.user["id"],),
    ):
        data = json.loads(row["audit"])
        if not data.get("provider"):
            continue
        key = (data["provider"], data["model"])
        group = groups.setdefault(
            key,
            dict(
                tasks=0,
                requests=0,
                tokens=0,
                failures=0,
                ms=0,
                missing=0,
                last=row["created"],
                status=row["status"],
                tools=0,
            ),
        )
        group["tasks"] += 1
        group["requests"] += data["requests"]
        group["tokens"] += data.get("reported_tokens", 0)
        group["missing"] += int(data["requests"] > 0 and data.get("metered_requests", 0) < data["requests"])
        group["failures"] += int(row["status"] == "failed")
        group["ms"] += data.get("elapsed_ms", 0)
        group["tools"] += len(data["tools"])
    raw = request.args.get("rate", "").strip()
    error = None
    if raw:
        try:
            rate = Decimal(raw)
            if (
                len(raw) > 16
                or not rate.is_finite()
                or not 0 <= rate <= 100000
                or rate.as_tuple().exponent < -8
            ):
                raise ValueError
            if (endpoint, model) in groups:
                group = groups[endpoint, model]
                group["cost"] = f"{rate * group['tokens'] / 1000000:.6f}"
        except (ValueError, InvalidOperation):
            error = "Enter a rate between 0 and 100000 with at most eight decimals."
    return render_template(
        "usage.html",
        usage_groups=groups,
        endpoint=endpoint,
        model=model,
        rate=raw[:16],
        error=error,
        calls=limits("REQUESTS", 4, 1, 8),
        seconds=limits("SECONDS", 90, 2, 180),
    )
