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


@learn.get("/")
def index():
    done = progress(g.user["id"])
    passed = sum(1 for r in done.values() if r["best"] * 100 >= r["total"] * 70)
    return render_template("learn.html", lessons=LESSONS, done=done, passed=passed)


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
