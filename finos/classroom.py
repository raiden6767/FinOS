"""Learning routes for event experiments, spaced review and classroom work."""

import io
import json

from flask import Blueprint, abort, g, redirect, render_template, request, send_file, url_for

from .classroom_exercises import ACTIONS, ASSIGNMENT_ID, ASSIGNMENT_WEIGHTS, EVENTS, decision_paths
from .db import get_db
from .portfolio_challenge import ASSETS, allocation_result, parse_weights
from .spaced_review import grade_due_card, question_for

classroom = Blueprint("classroom", __name__)


@classroom.route("/market-events", methods=["GET", "POST"])
def market_events():
    event_key = request.form.get("event", "rate-hike")
    event = EVENTS.get(event_key)
    if event is None:
        abort(400)
    values = {key: request.form.get(key, str(weight)) for (key, _), weight in zip(ASSETS, ASSIGNMENT_WEIGHTS)}
    result = error = None
    if request.method == "POST":
        weights = parse_weights(values.values())
        if weights is None:
            error = "Enter three whole percentages that total 100%."
        else:
            result = allocation_result(weights, event["shock"])
    return render_template("market_events.html", events=EVENTS, event=event, event_key=event_key,
                           values=values, assets=ASSETS, result=result, error=error), 400 if error else 200


@classroom.get("/decision-replay")
def decision_replay():
    event_key = request.args.get("event", "rate-hike")
    event = EVENTS.get(event_key)
    if event is None:
        abort(404)
    values = tuple(request.args.get(key, str(weight)) for (key, _), weight in zip(ASSETS, ASSIGNMENT_WEIGHTS))
    weights = parse_weights(values)
    if weights is None:
        abort(400)
    return render_template(
        "decision_replay.html", event=event, event_key=event_key, events=EVENTS,
        values=dict(zip((key for key, _ in ASSETS), values)), assets=ASSETS,
        paths=decision_paths(event, weights),
    )


@classroom.get("/review")
def review():
    cards = []
    for row in get_db().execute(
        "SELECT question, due_on, due_on <= DATE('now') AS due FROM review_cards "
        "WHERE user_id = ? ORDER BY due_on, question", (g.user["id"],)
    ):
        question = question_for(row["question"])
        if question:
            cards.append((row, question[0]))
    return render_template("spaced_review.html", cards=cards)


@classroom.route("/review/<path:key>", methods=["GET", "POST"])
def review_question(key):
    connection = get_db()
    question = question_for(key)
    due = connection.execute(
        "SELECT 1 FROM review_cards WHERE user_id = ? AND question = ? AND due_on <= DATE('now')",
        (g.user["id"], key),
    ).fetchone()
    if not question or due is None:
        abort(404)
    correct = next_date = None
    if request.method == "POST":
        choices = {str(i): i for i in range(len(question[1]))}
        selected = choices.get(request.form.get("choice"))
        if selected is None:
            abort(400)
        correct = selected == question[2]
        next_date = grade_due_card(connection, g.user["id"], key, correct)
        if next_date is None:
            return redirect(url_for(".review"), code=303)
    return render_template("spaced_review.html", question=question, correct=correct, next_date=next_date)


@classroom.route("/assignment", methods=["GET", "POST"])
def assignment():
    connection = get_db()
    event = EVENTS["rate-hike"]
    paths = decision_paths(event, ASSIGNMENT_WEIGHTS)
    action = request.form.get("decision", "")
    reasoning = request.form.get("reasoning", "").strip()
    reflection = request.form.get("reflection", "").strip()
    error = None
    if request.method == "POST":
        if action not in ACTIONS or not all(1 <= len(note) <= 1500 for note in (reasoning, reflection)):
            error = "Choose a decision and enter a reason and a reflection of up to 1,500 characters each."
        else:
            details = {
                "assignment": ASSIGNMENT_ID, "event": event, "weights_percent": dict(zip(
                    (label for _, label in ASSETS), ASSIGNMENT_WEIGHTS)),
                "decision": action, "reasoning": reasoning, "reflection": reflection, "calculations": paths,
            }
            with connection:
                submission_id = connection.execute(
                    "INSERT INTO classroom_submissions (user_id, details) VALUES (?, ?)",
                    (g.user["id"], json.dumps(details)),
                ).lastrowid
            return redirect(url_for(".submission", submission_id=submission_id), code=303)
    previous = connection.execute(
        "SELECT id, submitted_at FROM classroom_submissions WHERE user_id = ? ORDER BY id DESC",
        (g.user["id"],),
    ).fetchall()
    return render_template("classroom_assignment.html", event=event, assignment_id=ASSIGNMENT_ID,
                           paths=paths, actions=ACTIONS, action=action, reasoning=reasoning,
                           reflection=reflection, error=error, previous=previous), 400 if error else 200


def owned_submission(submission_id):
    row = get_db().execute(
        "SELECT submitted_at, details FROM classroom_submissions WHERE id = ? AND user_id = ?",
        (submission_id, g.user["id"]),
    ).fetchone()
    if row is None:
        abort(404)
    return {**json.loads(row["details"]), "submitted_at_utc": row["submitted_at"],
            "learner": g.user["username"]}


@classroom.get("/assignment/<int:submission_id>")
def submission(submission_id):
    return render_template("assignment_submission.html", report=owned_submission(submission_id),
                           submission_id=submission_id)


@classroom.get("/assignment/<int:submission_id>/export")
def export_assignment(submission_id):
    report = owned_submission(submission_id)
    return send_file(io.BytesIO(json.dumps(report, indent=2, ensure_ascii=False).encode("utf-8")),
                     mimetype="application/json", as_attachment=True,
                     download_name=f"finos-assignment-{submission_id}.json")
