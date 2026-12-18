"""Private lesson library, review scheduling and local verification."""

import json
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from secrets import token_hex

from flask import g, jsonify, request
from itsdangerous import BadData

from . import school, tutor
from .db import get_db
from .lessons import BY_SLUG
from .tutor_review import NUMBER, OPS, check


def today():
    return datetime.now(timezone.utc).date()


def canonical(topic):
    text = " ".join(topic.casefold().split()).strip(" .!?")
    text = re.sub(r"^(?:the basics of |the |an introduction to |intro to )", "", text)
    text = re.sub(
        r" (?:for (?:a )?beginners?|from scratch|please|like i(?: am|'m) (?:five|5)|in simple terms)$",
        "",
        text,
    )
    return re.sub(r"(?<=[a-z])[- ]+(?=[a-z])", " ", text)


def library():
    out = []
    for row in get_db().execute(
        "SELECT page,version,payload FROM learning_lab WHERE user_id=? AND page GLOB 'chat-lesson/*' ORDER BY rowid DESC",
        (g.user["id"],),
    ):
        state = json.loads(row["payload"])
        slug = state.get("slug")
        title = BY_SLUG[slug][1] if slug else state["generated"]["title"]
        marks = state.get("marks", [])
        due = state.get("due", "")
        out.append(
            dict(
                key=row["page"],
                version=row["version"],
                slug=slug,
                title=title,
                topic=state.get("topic", title),
                answered=len(marks),
                score=sum(marks),
                complete=state.get("complete", False),
                due=due,
                ready=bool(due and due <= today().isoformat()),
                weak=state.get("weak", []),
                updated=state.get("updated", ""),
            )
        )
    return sorted(out, key=lambda x: x["updated"], reverse=True)


def key_for(topic, slug):
    if slug:
        return "chat-lesson/" + slug
    name = canonical(topic)
    for page, saved in get_db().execute(
        "SELECT page,json_extract(payload,'$.topic') FROM learning_lab WHERE user_id=? AND page GLOB 'chat-lesson/*'",
        (g.user["id"],),
    ):
        if saved and canonical(saved) == name:
            return page
    return "chat-lesson/" + token_hex(24)


def schedule(state, lesson, index, correct):
    weak = state.setdefault("weak", [])
    concept = lesson["steps"][index]["heading"]
    if correct and concept in weak:
        weak.remove(concept)
    if not correct and concept not in weak:
        weak.append(concept)
    state["updated"] = datetime.now(timezone.utc).isoformat()
    if state["complete"]:
        state["streak"] = state.get("streak", 0) + 1 if all(state["marks"]) else 0
        days = (1, 3, 7, 14, 30)[min(state["streak"], 4)]
        state["due"] = (today() + timedelta(days=days)).isoformat()


def verify(step):
    """Check explicit arithmetic and cross-check labelled answers without eval."""
    choice = step["choices"][step["correct"]].strip().casefold()
    if "answer_text" in step and str(step["answer_text"]).strip().casefold() != choice:
        raise ValueError
    for field in ("explanation", "why", "simple"):
        value = re.sub(r"(?<=\d),(?=\d{3}\b)", "", step.get(field, ""))
        if check(value, {}) != value:
            raise ValueError
        for equation in re.findall(
            r"(?<![+×*/÷-] )(?<![\w.,+×*/÷-])[-$₹]?\d+(?:\.\d+)?\s*[+×*/÷-]\s*[$₹]?\d+(?:\.\d+)?\s*=\s*[$₹]?-?\d+(?:\.\d+)?",
            value,
        ):
            if check(equation.replace("₹", "$"), {}) != equation.replace("₹", "$"):
                raise ValueError
    if "calculation" in step and step["calculation"] is not None:
        calc = step["calculation"]
        if not isinstance(calc, str):
            raise ValueError
        m = re.fullmatch(NUMBER + r"\s*([+×*/÷-])\s*" + NUMBER, calc)
        # DeepSeek can label a numeric option "4 units" for 100*0.04.
        # Only strip known units, never arbitrary prose or a second amount.
        number = re.fullmatch(
            r"[$₹€£]?"
            + NUMBER
            + r"(?:\s*(?:%|units?|shares?|(?:percentage |basis )?points?|bps|usd|inr|eur|gbp|jpy|dollars?|rupees?))?",
            choice.replace(",", ""),
        )
        if not m or not number or (m[2] in ("/", "÷") and not Decimal(m[3])):
            raise ValueError
        if abs(OPS[m[2]](Decimal(m[1]), Decimal(m[3])) - Decimal(number[1])) > Decimal(
            "0.005"
        ):
            raise ValueError


def followup():
    from .chat_lessons import course, signer

    try:
        owner, key, version = signer().loads(
            request.form.get("token", ""), max_age=86400
        )
    except BadData:
        return jsonify(error="Reopen the lesson to ask again."), 400
    if owner != g.user["id"]:
        return jsonify(error="Open your own lesson."), 403
    state, current = school.read(key)
    if not state or current != version or state["complete"]:
        return jsonify(error="Resume your current step first."), 409
    question = request.form.get("question", "").strip()
    if not 1 <= len(question) <= 500:
        return jsonify(error="Ask a question in 500 characters or fewer."), 400
    lesson = course(state["slug"]) if state["slug"] else state["generated"]
    step = lesson["steps"][len(state["marks"])]
    if not tutor.enabled():
        return jsonify(error="Connect a model in Settings to ask a follow-up."), 503
    from . import agent_runtime

    if not agent_runtime.begin("lesson"):
        g.pop("run", None)
        return jsonify(error="Question already submitted."), 409
    try:
        answer = tutor.explain(
            "Explain this doubt in under 90 words with a new analogy. Do not solve the active quiz or give an option. Use only finance education.",
            {
                "intent": "lesson",
                "lesson": lesson["title"],
                "sections": [
                    step["heading"],
                    step["explanation"],
                    "Question: " + question,
                ],
            },
        )
    except tutor.TutorUnavailable as exc:
        return jsonify(error=exc.reason), exc.status
    return jsonify(answer=check(answer, {}))


def revision_step(step):
    # Rebuild the task from its explanation so the learner must retrieve the concept.
    choices = step["choices"]
    correct = step["correct"]
    return dict(
        question=step.get(
            "retry", "Try again after reading the example. " + step["question"]
        ),
        choices=choices[1:] + choices[:1],
        correct=(correct - 1) % len(choices),
        why=step["why"],
    )
