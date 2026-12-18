"""Learner-only assignments with objective checks and branching cases."""

from flask import abort, flash, g, redirect, render_template, request, url_for

from . import school
from .db import get_db
from .lesson_tools import library, today
from .lessons import BY_SLUG, COURSE_TRACKS

CASES = [
    (
        "Beginner · Protect tuition",
        "You need ₹9,000 next month and have ₹10,000 today. An equity fund could fall 20% before the bill arrives.",
        [
            (
                "Keep tuition in accessible cash",
                "The fund falls 20%. You invested only the remaining ₹1,000. How much is left in total?",
                ["₹9,800", "₹8,000", "₹10,200"],
                0,
                "Cash stays ₹9,000 and the investment falls to ₹800.",
            ),
            (
                "Invest all ₹10,000",
                "The fund falls 20%. How much of the tuition bill is unfunded?",
                ["₹2,000", "₹1,000", "Nothing"],
                1,
                "The fund is worth ₹8,000. The bill is ₹9,000. Match near-term spending to accessible savings.",
            ),
        ],
    ),
    (
        "Intermediate · Execution",
        "A stock last traded at $50. The next opening offer is $55. You want 10 shares and can spend at most $520. Ignore fees.",
        [
            (
                "Buy at market",
                "All shares fill at $55. By how much did you exceed the budget?",
                ["$50", "$0", "$30"],
                2,
                "10 × $55 = $550. A market order prioritizes execution.",
            ),
            (
                "Set a $52 buy limit",
                "The offer stays at $55. How many shares fill?",
                ["10", "0", "9"],
                1,
                "No seller meets your cap. A price limit can leave an order unfilled.",
            ),
        ],
    ),
    (
        "Advanced · Balance sheet",
        "A company worth $1,000,000 can be acquired with cash or $600,000 of fixed debt plus equity. At exit the business is worth $800,000. Ignore distributions, interest and costs.",
        [
            (
                "Use only equity",
                "What is the equity return?",
                ["−20%", "−50%", "+20%"],
                0,
                "The $200,000 loss is 20% of $1,000,000.",
            ),
            (
                "Borrow $600,000",
                "After paying the debt, what is the equity return?",
                ["−20%", "−33%", "−50%"],
                2,
                "Equity fell from $400,000 to $200,000. Debt magnifies the loss.",
            ),
        ],
    ),
    (
        "Analyst · Rate shock",
        "A mandate caps the estimated loss at $4,000 on a $100,000 bond position. Yields rise one percentage point. Use the modified duration approximation, ignoring convexity.",
        [
            (
                "Select duration 3",
                "What is the approximate change and mandate result?",
                ["−$300, pass", "−$3,000, pass", "+$3,000, pass"],
                1,
                "−3 × 0.01 × $100,000 is −$3,000. The estimate stays inside the limit.",
            ),
            (
                "Select duration 7",
                "How far beyond the loss budget is the estimated loss?",
                ["$7,000", "$4,000", "$3,000"],
                2,
                "−7 × 0.01 × $100,000 is −$7,000. The loss exceeds the limit by $3,000.",
            ),
        ],
    ),
]


def plan():
    lessons = library()
    due = [l for l in lessons if l["ready"] and l["complete"]]
    active = [l for l in lessons if not l["complete"]]
    state, _ = school.read("fieldwork")
    return dict(
        saved_lessons=lessons,
        due_lessons=due,
        unfinished=active,
        upcoming=sorted(
            [l for l in lessons if l["due"] and not l["ready"]], key=lambda l: l["due"]
        )[:5],
        level=state.get("level", 0),
        cases=CASES,
        homework=state.get("homework"),
        today=today(),
    )


def receipt(state):
    if "after" not in state:
        return None
    return (
        get_db()
        .execute(
            "SELECT id,symbol,side,units,price,total,fee FROM trades WHERE user_id=? AND id>? AND symbol='AAPL' AND side='buy' AND units=1000 ORDER BY id LIMIT 1",
            (g.user["id"], state["after"]),
        )
        .fetchone()
    )


def path():
    db = get_db()
    state, version = school.read("fieldwork")
    level = state.get("level", 0)
    task = CASES[level] if level < len(CASES) else None
    branch = task[2][state["choice"]] if task and "choice" in state else None
    fill = receipt(state)
    if request.method == "POST":
        if request.form.get("version", type=int) != version:
            abort(409)
        op = request.form.get("op")
        pick = request.form.get("pick", type=int)
        if op == "choose" and task and not branch and pick in range(2):
            state.update(choice=pick, feedback="")
        elif op == "answer" and branch and pick in range(3):
            passed = pick == branch[3]
            state.update(
                feedback=("Passed. " if passed else "Try this level again. ")
                + branch[4],
                level=level + int(passed),
            )
            state.pop("choice")
        elif op == "restart" and task is None:
            state.update(level=0, feedback="")
        elif op == "assign" and "after" not in state:
            last = db.execute(
                "SELECT COALESCE(MAX(id),0) FROM trades WHERE user_id=?",
                (g.user["id"],),
            ).fetchone()[0]
            state.update(after=last, homework="assigned")
        elif op == "evaluate" and fill and state.get("homework") != "passed":
            from decimal import Decimal, InvalidOperation

            try:
                value = Decimal(request.form.get("amount", ""))
                passed = (
                    value.is_finite()
                    and value == Decimal(fill["total"] + fill["fee"]) / 100
                )
            except InvalidOperation:
                passed = False
            state["homework"] = "passed" if passed else "retry"
            flash(
                "Correct. You included both execution value and fees."
                if passed
                else "Try again. Add the fee to the value of one filled share.",
                "success" if passed else "error",
            )
        else:
            abort(400)
        with db:
            school.save(db, "fieldwork", state, version)
        return redirect(
            url_for(
                ".fieldwork",
                _anchor="assignment" if op in ("assign", "evaluate") else "case",
            ),
            303,
        )
    return render_template(
        "fieldwork.html",
        **plan(),
        version=version,
        state=state,
        task=task,
        branch=branch,
        fill=fill,
        tracks=COURSE_TRACKS,
        lessons=BY_SLUG,
        skills={s["slug"]: s for s in school.roadmap()},
    )
