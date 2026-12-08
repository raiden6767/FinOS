"""Lessons with quizzes and per-user progress."""

from flask import Blueprint, abort, g, redirect, render_template, request, url_for

from . import tutor
from .db import get_db
from .lessons import BY_SLUG, COURSE_ORDER, COURSE_TRACKS, LESSONS
from .portfolio_challenge import ASSETS, BENCHMARK, CHALLENGES, STARTING_CENTS, allocation_result
from .practice import SCENARIOS

learn = Blueprint("learn", __name__, url_prefix="/learn")


@learn.before_request
def require_account():
    if g.user is None:
        return redirect(url_for("login"))


def progress(user_id):
    return {r["slug"]: r for r in get_db().execute("SELECT * FROM lesson_progress WHERE user_id = ?", (user_id,))}


USED = [  # (lesson, reason, SQL that returns a row when the user has used the feature)
    ("shorts", "you opened a short", "SELECT 1 FROM short_positions WHERE user_id = ?"),
    ("options", "you hold options", "SELECT 1 FROM option_positions WHERE user_id = ?"),
    ("spreads", "you opened a spread", "SELECT 1 FROM option_spreads WHERE user_id = ?"),
    ("ipos", "you subscribed to an IPO", "SELECT 1 FROM ipo_subscriptions WHERE user_id = ?"),
    ("alerts", "you set an alert", "SELECT 1 FROM price_alerts WHERE user_id = ?"),
    ("journal", "you wrote a journal entry", "SELECT 1 FROM trading_journal WHERE user_id = ?"),
    ("backtests", "you ran a backtest", "SELECT 1 FROM backtest_runs WHERE user_id = ?"),
    ("orders", "you placed an order", "SELECT 1 FROM trades WHERE user_id = ?"),
]


def recommended(user_id, done):
    """Lessons for features you have already used and not yet passed, then the first lesson not passed."""
    connection = get_db()
    passed = {s for s, r in done.items() if r["best"] * 100 >= r["total"] * 70}
    picks = [(slug, f"Because {why}") for slug, why, sql in USED if slug not in passed and connection.execute(sql, (user_id,)).fetchone()]
    first = next((slug for slug in COURSE_ORDER if slug not in passed), None)
    if first and first not in {p[0] for p in picks}:
        picks.append((first, "Next in the course"))
    return [(BY_SLUG[slug], why) for slug, why in picks[:3]]


@learn.get("/")
def index():
    done = progress(g.user["id"])
    passed = sum(1 for r in done.values() if r["best"] * 100 >= r["total"] * 70)
    tracks = [(title, [BY_SLUG[slug] for slug in slugs]) for title, slugs in COURSE_TRACKS]
    return render_template("learn.html", lessons=LESSONS, tracks=tracks, done=done, passed=passed, picks=recommended(g.user["id"], done))


@learn.route("/<slug>", methods=["GET", "POST"])
def lesson(slug):
    item = BY_SLUG.get(slug)
    if item is None:
        abort(404)
    quiz, result = item[8], None
    if request.method == "POST":
        picks = [request.form.get(f"q{i}", "") for i in range(len(quiz))]
        marks = [p == str(q[2]) for p, q in zip(picks, quiz)]
        score = sum(marks)
        with get_db() as connection:
            connection.execute(
                "INSERT INTO lesson_progress (user_id, slug, best, total) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(user_id, slug) DO UPDATE SET best = MAX(best, excluded.best), "
                "total = excluded.total, attempts = attempts + 1, updated_at = CURRENT_TIMESTAMP",
                (g.user["id"], slug, score, len(quiz)))
        result = {"score": score, "total": len(quiz), "marks": marks, "picks": picks}
    index_of = COURSE_ORDER.index(slug)
    nxt = BY_SLUG[COURSE_ORDER[index_of + 1]] if index_of + 1 < len(COURSE_ORDER) else None
    return render_template("lesson.html", item=item, result=result, nxt=nxt, best=progress(g.user["id"]).get(slug))


@learn.get("/practice")
def practice_index():
    return render_template("practice.html", scenarios=SCENARIOS)


@learn.route("/practice/<slug>", methods=["GET", "POST"])
def practice_scenario(slug):
    scenario = SCENARIOS.get(slug)
    if scenario is None:
        abort(404)
    selected = None
    if request.method == "POST":
        choices = {str(index): index for index in range(len(scenario["choices"]))}
        selected = choices.get(request.form.get("choice"))
        if selected is None:
            abort(400)
    return render_template("practice.html", scenario=scenario, selected=selected)


@learn.route("/tutor", methods=["GET", "POST"])
def ask_tutor():
    fields = request.form if request.method == "POST" else request.args
    topic = fields.get("lesson", "")
    item = BY_SLUG.get(topic)
    if topic and item is None:
        abort(404)
    question = request.form.get("question", "").strip()
    answer = error = None
    status = 200
    available = tutor.enabled()
    if request.method == "POST":
        if not available:
            error, status = "Configure a model provider to use the AI tutor.", 503
        elif not 1 <= len(question) <= tutor.MAX_QUESTION_LENGTH:
            error, status = f"Enter a question up to {tutor.MAX_QUESTION_LENGTH} characters.", 400
        else:
            context = {"question": question}
            if item:
                context.update(lesson=item[1], sections=item[7])
            try:
                answer = tutor.explain("Explain the learner’s question.", context)
            except tutor.TutorUnavailable:
                error, status = tutor.UNAVAILABLE_MESSAGE, 503
    return render_template(
        "tutor.html", available=available, topic=topic, lessons=LESSONS, question=question,
        answer=answer, error=error, max_length=tutor.MAX_QUESTION_LENGTH,
    ), status


@learn.route("/portfolio-challenge", methods=["GET", "POST"])
def portfolio_challenge():
    goal = request.form.get("goal", "near-term")
    challenge = CHALLENGES.get(goal)
    if challenge is None:
        abort(400)
    values = {key: request.form.get(key, str(weight)) for (key, _), weight in zip(ASSETS, BENCHMARK)}
    result = benchmark = error = reflection = ai_answer = ai_error = None
    ai_enabled = tutor.enabled()
    selected = request.form.get("driver")
    if request.method == "POST":
        weights = [int(value) for value in values.values()
                   if 1 <= len(value) <= 3 and value.isascii() and value.isdecimal()]
        if len(weights) != len(ASSETS) or sum(weights) != 100:
            error = "Enter a whole percentage from 0 to 100 for each asset. The total must be 100%."
        else:
            result = allocation_result(weights, challenge["returns"])
            benchmark = allocation_result(BENCHMARK, challenge["returns"])
            action = request.form.get("action")
            if action == "ai-explain":
                try:
                    ai_answer = tutor.explain(
                        "Explain this portfolio challenge result.",
                        tutor.challenge_context(challenge, result, benchmark, STARTING_CENTS),
                    )
                except tutor.TutorUnavailable:
                    ai_error = tutor.UNAVAILABLE_MESSAGE
            elif action == "reflect":
                valid_drivers = {key for key, _ in ASSETS} | {"none"}
                if selected not in valid_drivers:
                    error = "Choose an answer before checking your explanation."
                else:
                    reflection = selected in result["drivers"]
    return render_template(
        "portfolio_challenge.html", assets=ASSETS, challenges=CHALLENGES, goal=goal,
        challenge=challenge, values=values, result=result, benchmark=benchmark, error=error,
        starting=STARTING_CENTS, reflection=reflection, selected=selected,
        ai_enabled=ai_enabled, ai_answer=ai_answer, ai_error=ai_error,
    ), 400 if error else 503 if ai_error else 200


@learn.get("/glossary")
def glossary():
    from .help import BASICS, HELP  # noqa: PLC0415
    terms = {}
    for entry in HELP.values():
        for term, meaning in entry[3]:
            terms.setdefault(term, meaning)
    for term, meaning in BASICS:
        terms.setdefault(term, meaning)
    return render_template(
        "glossary.html",
        terms=sorted(terms.items(), key=lambda kv: kv[0].lower()),
        flashcards=request.args.get("mode") == "flashcards",
    )


@learn.get("/certificate")
def certificate():
    done = progress(g.user["id"])
    passed = sum(1 for r in done.values() if r["best"] * 100 >= r["total"] * 70)
    if passed < len(LESSONS):
        from flask import flash  # noqa: PLC0415
        flash(f"Pass all {len(LESSONS)} lessons to earn the certificate. You have passed {passed}.", "error")
        return redirect(url_for("learn.index"))
    latest = max(r["updated_at"] for r in done.values())[:10]
    return render_template("certificate.html", date=latest, lessons_total=len(LESSONS))
