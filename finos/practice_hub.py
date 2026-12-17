"""Local practice, scored reviews and resumable hypothetical stress tests."""

import json
import re
import secrets
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from flask import Blueprint, abort, g, redirect, render_template, request, url_for

from .calculators import compound
from .db import get_db
from .lessons import BY_SLUG
from .orchestrator import remember
from .spaced_review import remember_miss

hub = Blueprint("hub", __name__, url_prefix="/practice-hub")


@hub.before_request
def require_user():
    if not g.user:
        abort(401)


def record(db, kind, topic, score, total, attempt, detail=""):
    return db.execute(
        "INSERT INTO proficiency(user_id,kind,topic,score,total,attempt,detail) VALUES(?,?,?,?,?,?,?) "
        "ON CONFLICT(user_id,attempt,topic) DO NOTHING",
        (g.user["id"], kind, topic, score, total, attempt, detail),
    ).rowcount


def ranks():
    rows = get_db().execute(
        """
    WITH recent AS (
      SELECT topic,score,total,ROW_NUMBER() OVER(PARTITION BY topic ORDER BY id DESC) AS n,
             COUNT(*) OVER(PARTITION BY topic) AS attempts
      FROM proficiency WHERE user_id=? AND kind IN ('lesson','exam','daily','coach')
    ) SELECT topic, MAX(attempts), ROUND(100.0*SUM(score)/SUM(total)),
      MAX(CASE WHEN n=1 THEN ROUND(100.0*score/total) END),
      MAX(CASE WHEN n=2 THEN ROUND(100.0*score/total) END)
      FROM recent WHERE n<=3 GROUP BY topic""",
        (g.user["id"],),
    )
    stats = {
        slug: (n, int(avg), int(last), None if prev is None else int(last - prev))
        for slug, n, avg, last, prev in rows
    }
    for slug, best, total in get_db().execute(
        "SELECT slug,best,total FROM lesson_progress WHERE user_id=?", (g.user["id"],)
    ):
        stats.setdefault(slug, (1, round(best * 100 / total), round(best * 100 / total), None))
    result = []
    for slug, item in BY_SLUG.items():
        count, avg, last, change = stats.get(slug, (0, None, None, None))
        status = (
            "New"
            if not count
            else "Review"
            if avg < 70 or last < 70
            else "Secure"
            if count >= 3 and avg >= 85
            else "Practice"
        )
        result.append(dict(slug=slug, name=item[1], count=count, avg=avg, change=change, status=status))
    return sorted(
        result,
        key=lambda t: (["Review", "New", "Practice", "Secure"].index(t["status"]), t["avg"] or 0, t["count"]),
    )


BIASES = [
    (
        "A holding has fallen. You want to buy more solely to lower your average cost.",
        ["Buy twice as much", "Recheck the thesis and risk limit", "Ignore new information"],
        1,
        "Anchoring on the purchase price can hide changes in value. Evaluate the next dollar independently.",
    ),
    (
        "After a loss you want to double the next position to win it back.",
        ["Pause and return to the planned size", "Double exposure", "Remove the stop"],
        0,
        "Loss chasing can compound a drawdown. A previous loss does not improve the odds of the next trade.",
    ),
    (
        "A popular stock surged today and friends insist you must act immediately.",
        ["Copy the largest position", "Buy before researching", "Write down the downside and entry criteria"],
        2,
        "Fear of missing out can replace analysis with social pressure. Set objective entry conditions first.",
    ),
    (
        "Your forecast conflicts with a new cash flow statement.",
        [
            "Read only bullish commentary",
            "Test what evidence would invalidate the forecast",
            "Keep the old forecast by default",
        ],
        1,
        "Confirmation bias favors supporting information. Look for evidence that could change the decision.",
    ),
]


def exercise(day):
    seed = day.toordinal()
    principal = 500 * (1 + seed % 8)
    rate = 3 + seed % 7
    years = 2 + seed % 3
    balance = compound(Decimal(principal), Decimal(rate), years, 1)[0][1].quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return principal, rate, years, balance, BIASES[seed % len(BIASES)]


@hub.route("", methods=["GET", "POST"])
def home():
    db = get_db()
    uid = g.user["id"]
    today = datetime.now(timezone.utc).date()
    topics = ranks()
    attempt = "daily-" + today.isoformat()
    saved = db.execute(
        "SELECT topic,detail FROM proficiency WHERE user_id=? AND attempt=? AND kind='daily'", (uid, attempt)
    ).fetchone()
    slug = saved["topic"] if saved else topics[0]["slug"]
    item = BY_SLUG[slug]
    number = today.toordinal() % len(item[8])
    q = item[8][number]
    principal, rate, years, balance, bias = exercise(today)
    if request.method == "POST":
        if saved or request.form.get("day") != today.isoformat() or request.form.get("slug") != slug:
            return redirect(url_for("hub.home"), 303)
        raw = request.form.get("balance", "").strip()
        pick = request.form.get("choice")
        decision = request.form.get("decision")
        if (
            not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,2})?", raw)
            or pick not in map(str, range(len(q[1])))
            or decision not in ("0", "1", "2")
        ):
            abort(400)
        marks = [pick == str(q[2]), Decimal(raw) == balance, decision == str(bias[2])]
        with db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute(
                "SELECT 1 FROM proficiency WHERE user_id=? AND attempt=?", (uid, attempt)
            ).fetchone():
                record(db, "daily", slug, int(marks[0]), 1, attempt, json.dumps(marks))
                if not marks[0]:
                    remember_miss(db, uid, f"lesson/{slug}/{number}")
                for topic, correct, reason in (
                    (
                        "compounding",
                        marks[1],
                        "Multiply principal by (1 + annual rate / 100) raised to the year count.",
                    ),
                    ("decision-making", marks[2], bias[3]),
                ):
                    record(db, "skill", topic, int(correct), 1, attempt)
                    if not correct:
                        remember(db, uid, topic, reason)
        return redirect(url_for("hub.home"), 303)
    skills = db.execute(
        "SELECT topic,SUM(score),COUNT(*) FROM proficiency WHERE user_id=? AND kind='skill' GROUP BY topic",
        (uid,),
    ).fetchall()
    sessions = db.execute(
        "SELECT * FROM stress_sessions WHERE user_id=? ORDER BY id DESC LIMIT 10", (uid,)
    ).fetchall()
    return render_template(
        "hub.html",
        topics=topics,
        day=today,
        slug=slug,
        item=item,
        q=q,
        bias=bias,
        principal=principal,
        rate=rate,
        years=years,
        balance=balance,
        marks=json.loads(saved["detail"]) if saved else None,
        skills=skills,
        sessions=sessions,
    )


@hub.route("/exam", methods=["GET", "POST"])
def exam():
    db = get_db()
    uid = g.user["id"]
    token = request.form.get("attempt", "") if request.method == "POST" else secrets.token_hex(16)
    if not re.fullmatch("[0-9a-f]{32}", token):
        abort(400)
    questions = [(slug, item[1], int(token, 16) % len(item[8])) for slug, item in BY_SLUG.items()]
    batch = "exam-" + token
    if request.method == "POST":
        with db:
            for slug, _, i in questions:
                q = BY_SLUG[slug][8][i]
                answer = request.form.get(slug)
                if answer not in map(str, range(len(q[1]))):
                    abort(400)
                correct = int(answer == str(q[2]))
                if record(db, "exam", slug, correct, 1, batch, str(i)) and not correct:
                    remember_miss(db, uid, f"lesson/{slug}/{i}")
        return redirect(url_for("hub.exam", report=token), 303)
    report = request.args.get("report")
    marks = {}
    if report:
        marks = dict(
            db.execute(
                "SELECT topic,score FROM proficiency WHERE user_id=? AND attempt=?", (uid, "exam-" + report)
            )
        )
        if not marks:
            abort(404)
        questions = [
            (s, BY_SLUG[s][1], int(i))
            for s, i in db.execute(
                "SELECT topic,detail FROM proficiency WHERE user_id=? AND attempt=? ORDER BY id",
                (uid, "exam-" + report),
            )
        ]
    attempts = db.execute(
        "SELECT substr(attempt,6),day,SUM(score),COUNT(*) FROM proficiency WHERE user_id=? AND kind='exam' GROUP BY attempt,day ORDER BY MAX(id) DESC LIMIT 8",
        (uid,),
    ).fetchall()
    return render_template(
        "exam.html",
        questions=[(s, title, BY_SLUG[s][8][i]) for s, title, i in questions],
        marks=marks,
        token=token,
        attempts=attempts,
    )


def path(row, decisions):
    """Weights are chosen before each return. Rebalance costlessly in this isolated scenario."""
    value = row["capital"] * 100
    invested = value * row["allocation"] // 100
    history = []
    for move, action in zip((-row["shock"], -8, 12, 25), decisions):
        if action != "hold":
            invested = (value * {"cash": 0, "half": 50, "invest": 100}[action] + 50) // 100
        weight = round(100 * invested / value, 2)
        delta = int((Decimal(invested) * move / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        value += delta
        invested += delta
        divisor = Decimal(1) + Decimal(row["inflation"]) / 100
        real = int(
            (Decimal(value) / divisor ** (len(history) + 1)).quantize(Decimal(1), rounding=ROUND_HALF_UP)
        )
        history.append((weight, move, value, real))
    return history


@hub.post("/stress")
def create_stress():
    values = []
    for key, low, high in (
        ("capital", 100, 10000000),
        ("allocation", 0, 100),
        ("shock", 5, 80),
        ("inflation", 0, 25),
    ):
        value = request.form.get(key, type=int)
        if value is None or not low <= value <= high:
            abort(400)
        values.append(value)
    with get_db() as db:
        number = db.execute(
            "INSERT INTO stress_sessions(user_id,capital,allocation,shock,inflation) VALUES(?,?,?,?,?)",
            (g.user["id"], *values),
        ).lastrowid
    return redirect(url_for("hub.stress", number=number), 303)


@hub.route("/stress/<int:number>", methods=["GET", "POST"])
def stress(number):
    db = get_db()
    row = db.execute(
        "SELECT * FROM stress_sessions WHERE user_id=? AND id=?", (g.user["id"], number)
    ).fetchone()
    if not row:
        abort(404)
    choices = json.loads(row["decisions"])
    if request.method == "POST":
        action = request.form.get("action")
        if action == "undo" and choices:
            choices.pop()
        elif action == "run":
            choices += ["hold"] * (4 - len(choices))
        elif action in ("hold", "cash", "half", "invest") and len(choices) < 4:
            choices.append(action)
        else:
            abort(400)
        with db:
            if not db.execute(
                "UPDATE stress_sessions SET decisions=?,revision=revision+1 WHERE id=? AND user_id=? AND revision=?",
                (json.dumps(choices), number, g.user["id"], request.form.get("revision", type=int)),
            ).rowcount:
                abort(409)
        return redirect(url_for("hub.stress", number=number), 303)
    return render_template(
        "stress.html", row=row, history=path(row, choices), baseline=path(row, ["hold"] * len(choices))
    )
