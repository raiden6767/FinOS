"""Regenerate the self-study document with python -m scripts.export_handbook."""

from pathlib import Path

from finos.handbook import DESK, EXAMPLES
from finos.learn import handbook
from finos.lessons import BY_SLUG, COURSE_TRACKS


def document():
    terms = handbook()
    parts = [
        "# FinOS trading handbook",
        "Start with the lemonade stand. Read each example and make a prediction before opening the answer. "
        "Use virtual money throughout. All example prices are fictional.",
        "Jump to the [analyst desk](#analyst-desk) or the [alphabetical reference](#alphabetical-reference).",
    ]
    for section, topics in COURSE_TRACKS:
        parts.append("## " + section)
        for slug in topics:
            lesson = BY_SLUG[slug]
            example, prompt, answer = EXAMPLES[slug]
            parts.extend(["### " + lesson[1], lesson[6], example,
                          f"**{prompt}**", f"<details><summary>Check your prediction</summary>\n\n{answer}\n\n</details>",
                          f"In FinOS, open Learn → {lesson[1]}. Take the quiz, then choose “{lesson[5]}” to practice."])
    parts.extend(["## Analyst desk",
                  "Bloomberg Terminal users identify a security, its exchange and its asset class before choosing a function. "
                  "For example, AAPL US Equity DES GO opens a security description. These independent cases use invented data. "
                  "For each, write down the evidence, your conclusion and one thing you still need to verify."])
    for title, evidence, question, options, correct, reason in DESK:
        parts.extend(["### " + title, evidence, question, "\n".join("- " + option for option in options),
                      f"<details><summary>Check your reasoning</summary>\n\n**{options[correct]}**. {reason}\n\n</details>"])
    parts.extend(["## Alphabetical reference", f"{len(terms)} entries. Use Ctrl+F or Command+F to find a word."])
    letter = None
    for term, meaning in terms:
        if term[0].upper() != letter:
            letter = term[0].upper()
            parts.append("### " + letter)
        parts.append(f"**{term}** — {meaning}")
    return "\n\n".join(parts) + "\n"


if __name__ == "__main__":
    target = Path(__file__).resolve().parents[1] / "docs" / "TRADING_HANDBOOK.md"
    target.write_text(document(), encoding="utf-8")
