"""Review previously missed questions without changing lesson grades."""

from .lessons import BY_SLUG
from .practice import SCENARIOS

INTERVALS = (1, 3, 7, 14, 30)


def question_for(key):
    source, _, value = key.partition("/")
    if source == "practice" and value in SCENARIOS:
        item = SCENARIOS[value]
        return item["prompt"], tuple(label for label, _ in item["choices"]), item["answer"], item["choices"][item["answer"]][1]
    if source == "lesson":
        slug, _, index = value.partition("/")
        item = BY_SLUG.get(slug)
        if item and index in {str(i) for i in range(len(item[8]))}:
            return item[8][int(index)]
    return None


def remember_miss(connection, user_id, key):
    from .orchestrator import remember
    question = question_for(key)
    if question:
        remember(connection,user_id,key,question[3])
    connection.execute(
        "INSERT INTO review_cards (user_id, question) VALUES (?, ?) "
        "ON CONFLICT(user_id, question) DO UPDATE SET streak = 0, due_on = DATE('now')",
        (user_id, key),
    )


def grade_due_card(connection, user_id, key, correct):
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        card = connection.execute(
            "SELECT streak FROM review_cards WHERE user_id = ? AND question = ? AND due_on <= DATE('now')",
            (user_id, key),
        ).fetchone()
        if card is None:
            return None
        if not correct:
            remember_miss(connection,user_id,key)
        streak = min(card["streak"] + 1, len(INTERVALS)) if correct else 0
        delay = INTERVALS[streak - 1] if correct else 1
        due_on = connection.execute("SELECT DATE('now', ?)", (f"+{delay} days",)).fetchone()[0]
        connection.execute(
            "UPDATE review_cards SET streak = ?, attempts = attempts + 1, due_on = ? "
            "WHERE user_id = ? AND question = ?", (streak, due_on, user_id, key),
        )
        return due_on
