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
    # Enrich cards with a consistent requirement checklist for aligned rendering.
    for card in cards:
        requirements = [
            {"label": lesson["title"], "done": lesson["passed"], "kind": "lesson"}
            for lesson in card["lessons"]
        ]
        requirements.append({
            "label": "Knowledge check",
            "done": card["assessment_ok"] or card["placement_ok"],
            "kind": "assessment",
        })
        if card["exercise"]:
            exercise_item = progression.EXERCISES.get(card["exercise"])
            requirements.append({
                "label": exercise_item["title"] if exercise_item else "Practice exercise",
                "done": card["exercise_ok"],
                "kind": "exercise",
            })
        card["requirements"] = requirements
        card["exercise_title"] = (
            progression.EXERCISES[card["exercise"]]["title"] if card["exercise"] else None
        )

    next_card = next((card for card in cards if not card["granted"]), None)
    progress_rows = get_db().execute(
        "SELECT slug,best,total FROM lesson_progress WHERE user_id=?", (uid,)
    ).fetchall()
    passed_lessons = {
        row["slug"] for row in progress_rows
        if row["slug"] in BY_SLUG and row["total"] and row["best"] * 100 >= row["total"] * 70
    }
    completed_lessons = len(passed_lessons)
    total_lessons = len(BY_SLUG)
    unlocked_capabilities = sum(1 for card in cards if card["granted"])
    started = bool(unlocked_capabilities or completed_lessons)

    next_action = None
    if next_card:
        first_unpassed = next((lesson for lesson in next_card["lessons"] if not lesson["passed"]), None)
        if first_unpassed:
            next_action = {
                "kind": "lesson",
                "eyebrow": "Start here" if not started else "Next step",
                "title": first_unpassed["title"],
                "description": "Read the short lesson, then pass its quick quiz. You can retry as many times as you need.",
                "label": "Start lesson" if not started else "Continue lesson",
                "url": url_for("learn.lesson", slug=first_unpassed["slug"]),
            }
        elif not (next_card["assessment_ok"] or next_card["placement_ok"]):
            next_action = {
                "kind": "assessment",
                "eyebrow": "Next step",
                "title": "Knowledge check: " + next_card["title"],
                "description": "Answer the short check for this step. You need 80% and every essential risk question correct.",
                "label": "Take knowledge check",
                "url": url_for("roadmap.capability", key=next_card["key"]) + "#assessment",
            }
        elif next_card["exercise"] and not next_card["exercise_ok"]:
            exercise_item = progression.EXERCISES.get(next_card["exercise"])
            next_action = {
                "kind": "exercise",
                "eyebrow": "Next step",
                "title": exercise_item["title"] if exercise_item else "Practice exercise",
                "description": "Try the short practice exercise. It runs in an isolated example and never changes your wallet.",
                "label": "Try practice exercise",
                "url": url_for("roadmap.capability", key=next_card["key"]) + "#exercise",
            }
        else:
            next_action = {
                "kind": "review",
                "eyebrow": "Almost there",
                "title": next_card["title"],
                "description": "Review this step and finish any remaining requirement to unlock it.",
                "label": "Open this step",
                "url": url_for("roadmap.capability", key=next_card["key"]),
            }

    progress = {
        "level": summary["level"],
        "lessons_completed": completed_lessons,
        "lessons_total": total_lessons,
        "capabilities_unlocked": unlocked_capabilities,
        "capabilities_total": len(cards),
        "lesson_percent": round(completed_lessons * 100 / total_lessons) if total_lessons else 0,
        "capability_percent": round(unlocked_capabilities * 100 / len(cards)) if cards else 0,
    }
    return render_template(
        "roadmap.html",
        cards=cards,
        summary=summary,
        next_card=next_card,
        next_action=next_action,
        progress=progress,
        started=started,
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
    next_step = None
    if not req["granted"]:
        first_unpassed = next((lesson for lesson in req["lessons"] if not lesson["passed"]), None)
        if first_unpassed:
            next_step = {
                "title": "Start with: " + first_unpassed["title"],
                "description": "Read the lesson and pass its quiz first. Then come back here for the knowledge check.",
                "label": "Open lesson",
                "url": url_for("learn.lesson", slug=first_unpassed["slug"]),
            }
        elif not (req["assessment_ok"] or req["placement_ok"]):
            next_step = {
                "title": "Next: take the knowledge check",
                "description": "Answer the questions below. You need the mastery threshold and every essential risk question correct.",
                "label": "Go to knowledge check",
                "url": "#assessment",
            }
        elif req.get("exercise") and not req["exercise_ok"]:
            exercise_info = progression.EXERCISES.get(req["exercise"])
            next_step = {
                "title": "Next: " + (exercise_info["title"] if exercise_info else "Try the practice exercise"),
                "description": "Complete the short isolated exercise to finish this step.",
                "label": "Go to exercise",
                "url": "#exercise",
            }
    return render_template(
        "capability.html",
        key=key,
        item=item,
        req=req,
        next_step=next_step,
        items=items,
        result=result,
        exercise_result=exercise_result,
        exercise=progression.EXERCISES.get(item.get("exercise")),
        mode=mode,
        threshold=progression.mastery_threshold(),
        lessons=BY_SLUG,
    )
