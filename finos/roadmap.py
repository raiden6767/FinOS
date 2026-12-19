"""Learning roadmap, capability assessments, placement checks and isolated exercises."""

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from . import progression
from .db import get_db
from .lessons import BY_SLUG

bpy = Blueprint("roadmap", __name__, url_prefix="/learn")

ROADMAP = bpy


@ROADMAP.before_request
def require_account():
    if g.user is None:
        return redirect(url_for("login"))
    return None


def _visible_roadmap():
    return progression.capability_roadmap(g.user["id"])


@ROADMAP.get("/roadmap")
def index():
    cards = _visible_roadmap()
    summary = progression.current_level_summary(g.user["id"])
    uid = g.user["id"]
    # Adaptive ordering: weak/Review topics and recorded misses come first; the
    # next capability remains the first locked one in level order.
    adaptive = {"weak": [], "due_reviews": 0, "signals": [], "goal": ""}
    try:
        from .practice_hub import ranks
        from .db import get_db

        ranked = ranks()
        adaptive["weak"] = [row for row in ranked if row["status"] == "Review"][:3]
        adaptive["weak_cards"] = [next((l for l in progression.BY_SLUG.items() if l[0] == row["slug"]), None) for row in adaptive["weak"]]
        adaptive["due_reviews"] = get_db().execute(
            "SELECT COUNT(*) FROM review_cards WHERE user_id=? AND due_on<=DATE('now')", (uid,)
        ).fetchone()[0]
        adaptive["signals"] = [
            dict(row) for row in get_db().execute(
                "SELECT topic,evidence,occurrences FROM agent_memory WHERE user_id=? ORDER BY occurrences DESC, changed DESC LIMIT 3",
                (uid,),
            )
        ]
        from .ai_context import _academy_state
        state, _ = _academy_state()
        adaptive["goal"] = state.get("goal", "")
        adaptive["minutes"] = state.get("minutes")
    except Exception:  # noqa: BLE001 - recommendation must not break the roadmap
        pass
    next_card = next((card for card in cards if not card["granted"]), None)
    return render_template(
        "roadmap.html",
        cards=cards,
        summary=summary,
        next_card=next_card,
        adaptive=adaptive,
        threshold=progression.mastery_threshold(),
        lessons=BY_SLUG,
    )


@ROADMAP.get("/placement")
def placement_index():
    cards = [card for card in _visible_roadmap() if not card["granted"]]
    return render_template("placement.html", cards=cards, threshold=progression.mastery_threshold())


@ROADMAP.route("/roadmap/<key>", methods=["GET", "POST"])
def capability(key):
    if not progression.exists(key):
        abort(404)
    item = progression.CAPABILITIES[key]
    mode = "placement" if request.args.get("placement") == "1" else "assessment"
    result = exercise_result = None
    if request.method == "POST":
        action = request.form.get("action", "assessment")
        if action == "exercise" and item.get("exercise"):
            exercise_result = progression.record_exercise(item["exercise"], request.form, g.user["id"])
            if exercise_result["passed"]:
                flash(f"Exercise passed: {progression.EXERCISES[item['exercise']]['title']}.", "success")
            else:
                flash("Not quite yet. Check the worked solution and try again.", "error")
            for unlocked in exercise_result["unlocked"]:
                flash(progression.CAPABILITIES[unlocked]["unlock_message"], "success")
        elif action in ("assessment", "placement"):
            mode = "placement" if action == "placement" else "assessment"
            result = progression.record_assessment(key, request.form, mode=mode, user_id=g.user["id"])
            if result["passed"]:
                flash(f"Assessment passed: {result['score']} of {result['total']}.", "success")
            else:
                reason = (
                    "Every essential risk question must be answered correctly."
                    if not result["essential_ok"]
                    else f"Score {result['score']} of {result['total']} is below the {round(result['threshold'] * 100)}% mastery threshold."
                )
                flash("Keep learning and try again. " + reason, "error")
            for unlocked in result["unlocked"]:
                flash(progression.CAPABILITIES[unlocked]["unlock_message"], "success")
        else:
            abort(400)
    req = progression.requirements(key, g.user["id"])
    items = progression.assessment_items(key) if not result else result["items"]
    return render_template(
        "capability.html",
        key=key,
        item=item,
        req=req,
        items=items,
        result=result,
        exercise_result=exercise_result,
        exercise=progression.EXERCISES.get(item.get("exercise")),
        mode=mode,
        threshold=progression.mastery_threshold(),
        lessons=BY_SLUG,
    )
