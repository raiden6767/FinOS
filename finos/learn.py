"""Lessons with quizzes and per-user progress."""

from flask import Blueprint, abort, g, redirect, render_template, request, url_for

from .db import get_db
from .lessons import BY_SLUG, LESSONS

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
    first = next((lesson_[0] for lesson_ in LESSONS if lesson_[0] not in passed), None)
    if first and first not in {p[0] for p in picks}:
        picks.append((first, "Next in the course"))
    return [(BY_SLUG[slug], why) for slug, why in picks[:3]]


@learn.get("/")
def index():
    done = progress(g.user["id"])
    passed = sum(1 for r in done.values() if r["best"] * 100 >= r["total"] * 70)
    return render_template("learn.html", lessons=LESSONS, done=done, passed=passed, picks=recommended(g.user["id"], done))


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
    index_of = [lesson_[0] for lesson_ in LESSONS].index(slug)
    nxt = LESSONS[index_of + 1] if index_of + 1 < len(LESSONS) else None
    return render_template("lesson.html", item=item, result=result, nxt=nxt, best=progress(g.user["id"]).get(slug))


@learn.get("/glossary")
def glossary():
    from .help import BASICS, HELP  # noqa: PLC0415
    terms = {}
    for entry in HELP.values():
        for term, meaning in entry[3]:
            terms.setdefault(term, meaning)
    for term, meaning in BASICS:
        terms.setdefault(term, meaning)
    return render_template("glossary.html", terms=sorted(terms.items(), key=lambda kv: kv[0].lower()))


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
