"""Narrow local checks. Never execute model-provided arithmetic or fetch new records."""

import operator
import re
from decimal import Decimal

OPS = {
    "+": operator.add,
    "-": operator.sub,
    "×": operator.mul,
    "*": operator.mul,
    "/": operator.truediv,
    "÷": operator.truediv,
}
NUMBER = r"(-?\d{1,12}(?:\.\d{1,6})?)"
EQUATION = re.compile(
    r"^\s*\$?"
    + NUMBER
    + r"\s*([+×*/÷-])\s*\$?"
    + NUMBER
    + r"\s*=\s*\$?"
    + NUMBER
    + r"\.?\s*$",
    re.MULTILINE,
)
CONFUSED = re.compile(
    r"\b(confused|i am lost|i.m lost|too hard|simpler|don't (?:get|understand)|do not understand|explain again|still unclear)\b",
    re.IGNORECASE,
)


def method(message, history):
    if CONFUSED.search(message):
        repeats = sum(
            t["role"] == "learner" and bool(CONFUSED.search(t["text"])) for t in history
        )
        return (
            "Switch to a tiny worked calculation, draw a text diagram using arrows, then propose a hands-on step."
            if repeats
            else "Start over with a familiar everyday analogy and a two-step example. Avoid jargon."
        ) + " Ask one concrete question and wait for an attempt."
    if re.search(
        r"\b(quiz me|guide me|socratic|teach me|give me a hint)\b",
        message,
        re.IGNORECASE,
    ):
        return "Use Socratic teaching. Give one clue and ask one question. Wait for the learner before revealing the solution."
    return ""


def check(answer, context):
    notes = []
    for a, op, b, c in EQUATION.findall(answer)[:5]:
        if op in ("/", "÷") and not Decimal(b):
            notes.append("Division by zero is undefined.")
            continue
        result = OPS[op](Decimal(a), Decimal(b))
        if abs(result - Decimal(c)) > Decimal(".005"):
            notes.append(f"{a} {op} {b} = {result:.2f} (rounded).")
    evidence = context.get("evidence")
    if isinstance(evidence, dict):
        fill = evidence.get("last_fill")
        if isinstance(fill, dict) and "fill_price_cents" in fill:
            notes.append(
                f"Recorded fill #{fill['fill_id']} · {fill['side']} {fill['symbol']} at ${fill['fill_price_cents'] / 100:.2f} · fee ${fill['fee_cents'] / 100:.2f}."
            )
        if "spot_value_cents" in evidence:
            notes.append(
                f"Recorded spot holdings ${evidence['spot_value_cents'] / 100:.2f} · cash ${evidence['cash_cents'] / 100:.2f}."
            )
    return (
        answer
        if not notes
        else "Local check\n" + "\n".join(notes) + "\n\nTutor explanation\n" + answer
    )


def digest(text, limit):
    """Extract an opening fact and the next question without another provider call."""
    clean = " ".join(text.split())
    if len(clean) <= limit:
        return clean
    end = re.split(r"(?<=[.!?]) ", clean)[-1]
    if end.endswith("?") and len(end) <= limit // 2:
        return clean[: limit - len(end) - 3].rsplit(" ", 1)[0] + " … " + end
    return clean[: limit - 1].rsplit(" ", 1)[0] + "…"
