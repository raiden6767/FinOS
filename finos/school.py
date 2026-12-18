"""Personal learning path, independent trials and practice analytics."""

import itertools
import json
from secrets import token_hex

from flask import (
    Blueprint,
    Response,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)

from . import analyst, exchange_lab, firm, lab_views, quant_lab, seminar
from . import finance_studio as studio
from . import research_course as course
from . import sim_school as sim
from .content import ASSETS, REGIONS
from .db import get_db
from .lessons import BY_SLUG, COURSE_ORDER
from .orchestrator import preferences
from .practice_hub import ranks, record
from .spaced_review import remember_miss

school = Blueprint("school", __name__, url_prefix="/lab")
PAGES = {
    "seminar": (
        "AI seminar",
        "Learn through questions, defend a thesis or take a fresh exam.",
    ),
    "wealth": (
        "Money plan",
        "Build a household plan from monthly spending to retirement.",
    ),
    "valuation": ("Deal desk", "Explore valuation, funding, bonds and uncertainty."),
    "firm": (
        "Client challenge",
        "Manage three mandates and compete against two virtual funds.",
    ),
    "workspace": ("Market desk", "Scan simulated stocks and compare price windows."),
    "showcase": ("Project guide", "Rehearse a demo and explore how FinOS works."),
    "course": (
        "Course & research",
        "Follow the lessons, investigate two annual reports and defend a trading decision.",
    ),
    "analyst": (
        "Analyst lab",
        "Read a business, price it and test what happens when rates rise or markets fall.",
    ),
    "roadmap": (
        "My roadmap",
        "Find your starting point. Missed skills come first and recent results change your route.",
    ),
    "review": (
        "Mistake detective",
        "Look for repeated errors and test what you remember after a break.",
    ),
    "exam": (
        "Oral exam",
        "Explain your thinking, defend it under a changed assumption and get feedback.",
    ),
    "visual": ("Visual lab", "Move one number at a time and see what changes."),
    "story": (
        "From stand to IPO",
        "Run a lemonade business through six decisions. Watch cash and ownership change separately.",
    ),
    "arena": (
        "Market arena",
        "Choose your exposure before each reveal. Compete against three rule-based investors.",
    ),
    "exchange": (
        "Exchange day",
        "Trade through earnings, policy news and ownership changes in an isolated INR account.",
    ),
    "quant": (
        "Strategy research",
        "Test whether a rule survives new data. Compare portfolios at the same risk budget.",
    ),
    "india": (
        "India dealing desk",
        "Test a round trip in rupees, including delivery, intraday, futures and options.",
    ),
    "access": (
        "Reading & voice",
        "Choose how the tutor explains things and how the workspace reads.",
    ),
}
PLACING = (
    "investment-basics",
    "compounding",
    "orders",
    "risk",
    "company-analysis",
    "options",
)
INDIAN = {s: ASSETS[s].name for s, v in REGIONS.items() if v == "India"}
LANGUAGES = {
    "auto": "Match my question",
    "en": "English",
    "hi": "Hindi",
    "ml": "Malayalam",
    "ta": "Tamil",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "ar": "Arabic",
    "bn": "Bengali",
    "te": "Telugu",
    "ja": "Japanese",
    "zh": "Chinese",
}
DEFAULTS = {"lang": "auto", "size": "100", "pace": "1", "depth": "auto"}


def read(page):
    row = (
        get_db()
        .execute(
            "SELECT version,payload FROM learning_lab WHERE user_id=? AND page=?",
            (g.user["id"], page),
        )
        .fetchone()
    )
    return (json.loads(row["payload"]), row["version"]) if row else ({}, 0)


def settings():
    if not g.get("user"):
        return DEFAULTS
    if "reading" not in g:
        g.reading = {**DEFAULTS, **read("access")[0]}
        rate = (
            get_db()
            .execute(
                "SELECT json_extract(payload, '$.rate') FROM learning_lab WHERE page='seminar' AND user_id=?",
                (g.user["id"],),
            )
            .fetchone()
        )
        g.reading["rate"] = rate[0] if rate else 0
    if g.reading.get("guided") and "milestone" not in g.reading:
        passed = course.path(get_db(), g.user["id"])["passed"]
        g.reading["milestone"] = (
            2 if {"orders", "risk"} <= passed else int("investment-basics" in passed)
        )
    return g.reading


def save(db, page, state, version):
    uid = g.user["id"]
    db.execute(
        "INSERT OR IGNORE INTO learning_lab(user_id,page) VALUES(?,?)", (uid, page)
    )
    if not db.execute(
        "UPDATE learning_lab SET payload=?,version=version+1 WHERE user_id=? AND page=? AND version=?",
        (json.dumps(state), uid, page, version),
    ).rowcount:
        abort(409, "A newer decision is saved. Reload this page.")


def placement(db, form):
    answers = []
    attempt = token_hex(16)
    for slug in PLACING:
        quiz = BY_SLUG[slug][8][0]
        choice = int(form.get(slug, "-1"))
        if choice not in range(len(quiz[1])):
            raise ValueError
        correct = choice == quiz[2]
        answers.append(correct)
        record(db, "coach", slug, int(correct), 1, attempt)
        if not correct:
            remember_miss(db, g.user["id"], f"lesson/{slug}/0")
    return {"answers": answers}


def roadmap():
    stats = {t["slug"]: t for t in ranks()}
    priority = {"Review": 0, "New": 1, "Practice": 2, "Secure": 3}
    return sorted(
        (stats[s] for s in COURSE_ORDER),
        key=lambda t: (priority[t["status"]], t["avg"] or 0),
    )


def trade_signals():
    """Observable patterns in recent spot trades. No inferred diagnosis."""
    rows = (
        get_db()
        .execute(
            """SELECT t.id,t.symbol,t.side,t.total,t.price,t.units,t.fee,
        (SELECT SUM(proceeds-cost) FROM spot_lot_matches WHERE sell_id=t.id) AS gain
        FROM trades t WHERE t.user_id=? ORDER BY t.id DESC LIMIT 40""",
            (g.user["id"],),
        )
        .fetchall()
    )
    signals = []
    for b, a in itertools.pairwise(rows):
        if b["side"] == "buy" and a["side"] == "sell" and a["gain"] is not None:
            if a["gain"] < 0 and b["total"] > a["total"]:
                signals.append(
                    (
                        b["id"],
                        "Possible revenge trading",
                        "A larger purchase followed a losing exit. Check whether the size was planned before the loss.",
                    )
                )
            elif a["gain"] > 0 and b["total"] >= 2 * a["total"]:
                signals.append(
                    (
                        b["id"],
                        "Confidence check",
                        "Your next purchase was at least twice the value of a winning exit. Recalculate risk independently.",
                    )
                )
        if (
            a["symbol"] == b["symbol"]
            and a["side"] == "buy"
            and b["side"] == "sell"
            and b["price"] * 100 <= a["price"] * 95
        ):
            signals.append(
                (
                    b["id"],
                    "Exit discipline",
                    "You sold after a price drop of at least 5% from your preceding buy. Was it a planned stop or a reaction to fear?",
                )
            )
    return signals[:5]


def analytics():
    db, uid = get_db(), g.user["id"]
    misses = db.execute(
        """SELECT topic,COUNT(*) AS n FROM proficiency
        WHERE user_id=? AND kind IN ('lesson','daily','exam','coach') AND score*10<total*7
        GROUP BY topic ORDER BY n DESC, MAX(id) DESC LIMIT 8""",
        (uid,),
    ).fetchall()
    cards = db.execute(
        """SELECT question,streak,attempts,due_on,due_on<=date('now') AS due
        FROM review_cards WHERE user_id=? ORDER BY due_on,question""",
        (uid,),
    ).fetchall()
    return {
        "misses": [(BY_SLUG[r[0]], r[1]) for r in misses if r[0] in BY_SLUG],
        "cards": cards,
        "retained": sum(c["streak"] >= 2 for c in cards),
        "due": sum(c["due"] for c in cards),
        "signals": trade_signals(),
    }


def trading_plan():
    """Use matched lots, so open positions and deposits cannot inflate results."""
    if not preferences()["personalize"]:
        return None
    exits = (
        get_db()
        .execute(
            """
        SELECT SUM(m.proceeds-m.cost) AS net, t.fee
        FROM trades t JOIN spot_lot_matches m ON m.sell_id=t.id
        WHERE t.user_id=? GROUP BY t.id ORDER BY t.id DESC LIMIT 20
    """,
            (g.user["id"],),
        )
        .fetchall()
    )
    if not exits:
        return None
    losses = sum(row["net"] < 0 for row in exits)
    net = sum(row["net"] for row in exits)
    if net < 0:
        focus = "Position sizing"
        task = "Repeat the crisis comparison with half your share weight. Record how much drawdown changes before your next order."
    elif losses:
        focus = "Exit discipline"
        task = "Review your losing exits. Write an exit rule before replaying the same decision, then compare both results after fees."
    else:
        focus = "Portfolio risk"
        task = "Check whether a single market shock could erase your gains. Compare your portfolio with the cash benchmark."
    return {
        "focus": focus,
        "task": task,
        "losses": losses,
        "count": len(exits),
        "net": net,
    }


def focus_area():
    prefs = preferences()
    if prefs["personalize"] and prefs["sharing"]:
        for result in read("analyst")[0].get("report", []):
            if not result["ok"]:
                return result["skill"]
        plan = trading_plan()
        if plan:
            return plan["focus"]
        return "position sizing" if trade_signals() else roadmap()[0]["name"]
    return "general finance"


def change(page, state, form, db):
    if page == "seminar":
        return seminar.update(state, form, roadmap())
    if page == "firm":
        return firm.update(state, form)
    if page == "showcase":
        return {"done": [i for i in range(len(lab_views.STEPS)) if str(i) in form]}
    if page in ("wealth", "valuation"):
        values = studio.inputs(
            studio.WEALTH if page == "wealth" else studio.MODEL, form
        )
        if page == "valuation":
            studio.deal(values)
        return values
    if page == "exchange":
        return exchange_lab.update(state, form)
    if page == "course":
        return course.update(state, form)
    if page == "analyst":
        return analyst.update(
            state, form, db, focus_area() if form.get("op") == "generate" else ""
        )
    action = form.get("op")
    if page == "roadmap":
        return placement(db, form)
    if page == "access":
        allowed = {
            "lang": LANGUAGES,
            "size": ("100", "115", "130", "150"),
            "pace": ("0.65", "0.8", "1", "1.2", "1.5"),
            "depth": ("auto", "simple", "guided", "analyst"),
        }
        if any(form.get(k) not in values for k, values in allowed.items()):
            raise ValueError
        return {**{k: form[k] for k in allowed}, "guided": form.get("guided") == "1"}
    if page == "story":
        if action == "restart" and len(state.get("steps", [])) == len(sim.STORY):
            return {}
        sim.story_step(state, int(form.get("choice", "-1")))
    elif page == "arena":
        if action == "start":
            return sim.start_arena(form.get("scenario"))
        sim.advance(state, int(form.get("weight", "-1")), form.get("mood"))
    elif page == "india":
        if action == "breaker":
            return {**state, "breaker": exchange_lab.breaker(form)}
        if action == "delivery":
            return {**state, "delivery": exchange_lab.delivery(form)}
        symbol = form.get("symbol")
        if symbol not in INDIAN:
            raise ValueError
        result = sim.india_trade(
            form.get("venue"),
            form.get("kind"),
            *[int(form.get(k, "-1")) for k in ("entry", "qty", "exit", "tax")],
        )
        result["symbol"] = symbol
        return {**state, "trades": [result, *state.get("trades", [])][:10]}
    else:
        raise ValueError
    return state


@school.get("/valuation.csv")
def spreadsheet():
    return Response(
        studio.sheet(read("valuation")[0] or studio.inputs(studio.MODEL)),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=finos-dcf.csv"},
    )


@school.get("/routes.json")
def routes():
    return [dict(path=p, methods=m, endpoint=e) for p, m, e in lab_views.manifest()]


@school.route("/<page>", methods=["GET", "POST"])
def lab(page):
    if page not in PAGES:
        abort(404)
    state, version = read(page)
    if request.method == "POST":
        if request.form.get("version", type=int) != version:
            abort(409, "A newer decision is saved. Reload this page.")
        try:
            with get_db() as db:
                save(db, page, change(page, state, request.form, db), version)
        except ValueError:
            flash("Check the choices and number ranges, then try again.", "error")
        return redirect(url_for(".lab", page=page), 303)
    data = {}
    if page == "seminar":
        data.update(route=roadmap(), task_id=token_hex(16))
    if page == "firm":
        state = firm.desk(state)
        data.update(client=firm.mandate(state))
    if page == "showcase":
        data.update(lab_views.showcase(get_db()))
    if page == "workspace":
        data.update(lab_views.market(request.args, g.user["stage"]))
    if page in ("wealth", "valuation"):
        fields = studio.WEALTH if page == "wealth" else studio.MODEL
        v = state or studio.inputs(fields)
        data.update(
            fields=fields,
            v=v,
            r=(studio.wealth if page == "wealth" else studio.deal)(v),
            modules=studio.LESSONS,
            dcf=studio.dcf,
        )
    if page == "exchange":
        state = state or exchange_lab.initial()
        data.update(
            calendar=exchange_lab.CALENDAR,
            event=exchange_lab.CALENDAR[state["step"]],
            bids=exchange_lab.levels(state, "sell"),
            asks=exchange_lab.levels(state, "buy"),
        )
    if page == "quant":
        data.update(quant_lab.view(request.args))
    if page == "course":
        data.update(
            course.path(get_db(), g.user["id"]),
            lessons=BY_SLUG,
            reports=course.REPORTS,
            flags=course.FLAGS,
            final=course.FINAL,
            ready=course.ready(state),
        )
    if page == "analyst":
        data.update(analyst.view(state, get_db(), request.args))
    if page == "roadmap":
        data.update(
            plan=trading_plan(),
            signals=trade_signals() if preferences()["personalize"] else [],
            weak=[
                r["skill"] for r in read("analyst")[0].get("report", []) if not r["ok"]
            ],
            route=roadmap(),
            placement=[BY_SLUG[k] for k in PLACING],
            repeat=request.args.get("retake") == "1",
        )
    if page == "review":
        data.update(
            analytics(),
            comparison=course.sale_comparison(get_db(), g.user["id"], g.user["stage"]),
        )
    if page == "story":
        count = len(state.get("steps", []))
        data.update(chapter=sim.STORY[count] if count < len(sim.STORY) else None)
    if page == "arena":
        data.update(moods=sim.MOODS, notes=sim.behavior(state.get("records", [])))
    if page == "exam":
        topic = request.args.get("topic", roadmap()[0]["slug"])
        if topic not in BY_SLUG:
            abort(404)
        data.update(item=BY_SLUG[topic], topics=BY_SLUG.values())
    return render_template(
        "school.html",
        page=page,
        pages=PAGES,
        state=state,
        version=version,
        companies=INDIAN,
        languages=LANGUAGES,
        **data,
    )


def brief(page):
    title, description = PAGES[page]
    parts = [description]
    if page == "course":
        parts.append(
            "Ask for the learner’s method before revealing results. Explain earnings vs operating cash and why a red flag needs investigation. Figures in USD millions for FY2024: "
            + str({k: v[:4] for k, v in course.REPORTS.items()})
            + " in order revenue, net income, operating cash, capex."
        )
    prefs = preferences()
    if not prefs["sharing"] or not prefs["personalize"]:
        return title, parts
    state, _ = read(page)
    if page == "firm" and firm.desk(state)["history"]:
        parts.append(
            "Review the last completed fictional mandate only. "
            + json.dumps(state["history"][-1])
        )
    if page == "valuation":
        parts.append(
            "Walk through discounting five years of cash flows and a growing perpetuity. Contrast this with the equity cheque after borrowing."
        )
    if page == "wealth":
        parts.append(
            "Use fictional numbers for an emergency fund and monthly surplus. Do not request personal balances."
        )
    if page == "analyst":
        parts.append(
            "Practice model inputs: " + json.dumps(state.get("model", analyst.DEFAULT))
        )
        parts.extend(
            r["skill"] + " needs review" for r in state.get("report", []) if not r["ok"]
        )
    if page == "arena" and state:
        parts.append(
            f"Observed point: {state['date']} at {state['price']}. {state['event']}. No later data or hints."
        )
        if state["records"]:
            r = state["records"][-1]
            parts.append(f"Last exposure {r['weight']}%, return of asset {r['move']}%.")
    if page == "quant":
        result = quant_lab.view(request.form)
        parts.append(
            f"Bundled 2015 data for {result['symbol']}. Each of 4 forward tests follows a 90-return training window. Cost {result['bps']} bps per side. Selected rule lagged holding in {result['warning']} tests. Training winner ranked in the bottom three of six in {result['faded']} forward tests. No forecasts."
        )
        mix = result["target"]
        parts.append(
            f"Risk ceiling {result['cap']}%, annual risk-free {result['rf']}%, fully invested grid. "
            + (
                f"Best eligible sample return {mix['annual']:.2f}%, volatility {mix['vol']:.2f}%, weights in {quant_lab.ASSETS} order {mix['weights']}%."
                if mix
                else "No eligible allocation."
            )
        )
    if page == "india" and state.get("breaker"):
        parts.append(state["breaker"])
    if page == "exchange":
        market = state or exchange_lab.initial()
        parts.extend(
            [
                exchange_lab.CALENDAR[market["step"]][2],
                "Simulated INR. "
                + str(
                    {
                        k: market[k]
                        for k in ("price", "shares", "cash", "rights", "issuer")
                    }
                ),
                "Ask levels "
                + str(exchange_lab.levels(market, "buy"))
                + " and bid levels "
                + str(exchange_lab.levels(market, "sell"))
                + " as (price,quantity).",
            ]
        )
    if page == "india" and state.get("delivery"):
        parts.append(
            "October 2024 simplified listed-equity case, INR. "
            + str({k: v for k, v in state["delivery"].items() if k != "inputs"})
        )
    if page == "india" and state.get("trades"):
        parts.append(
            "Fictional INR classroom rates. Latest round trip only: "
            + json.dumps(state["trades"][0])
        )
    if page == "story" and state:
        parts.append(
            f"Cash INR {state['cash']}, founder holds 100 of {state['shares']} shares. Last decision: {state['steps'][-1]}"
        )
    if page == "roadmap":
        plan = trading_plan()
        if plan:
            parts.append(plan["task"])
        parts.extend(t["name"] + " · " + t["status"] for t in roadmap()[:3])
    if page == "review":
        observations = analytics()
        result = course.sale_comparison(get_db(), g.user["id"], g.user["stage"])
        if result:
            parts.append(
                "Last simulated sale, cents. Sold is realized net P&L. Held is current unrealized P&L before future exit costs. Difference is held minus sold. "
                + str(result)
            )
        parts.extend(note for _, _, note in observations["signals"][:2])
        parts.extend(
            t["name"] + " · " + str(n) + " misses"
            for t, n in observations["misses"][:3]
        )
    return title, parts
