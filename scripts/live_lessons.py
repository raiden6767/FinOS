"""Opt-in integration check against the configured model. Never reads learner records."""

import argparse
import io
import json
import os

from finos import tutor
from tests.test_finos import FinOSTest


def run():
    fixture = FinOSTest()
    fixture.setUp()

    def post(path, **data):
        response = fixture.post(path, **data)
        if response.status_code != 200 or not response.is_json:
            raise RuntimeError(
                f"Provider or app returned HTTP {response.status_code} for {path}"
            )
        return response.json

    try:
        fixture.register()
        print(tutor.check_connection())

        def ask(text):
            return post("/tutor/chat", message=text)

        assert not ask("Teach me mutual funds")["lesson_card"]["generated"]
        card = ask("Teach me currency carry trades")["lesson_card"]
        assert card["generated"] and card["total"] == 3
        assert post(
            "/tutor/lesson-question",
            token=card["token"],
            question="Give a different tiny example.",
        )["answer"]
        assert (
            ask("Teach me currency carry trades for beginners")["lesson_card"][
                "resume_key"
            ]
            == card["resume_key"]
        )
        key = card["resume_key"]
        # Use the isolated fixture's answer key to force a miss, then two passes.
        saved = fixture.rows(
            "SELECT payload FROM learning_lab WHERE page LIKE 'chat-lesson/%'"
        )
        steps = next(
            state["generated"]["steps"]
            for state in (json.loads(row[0]) for row in saved)
            if "generated" in state
        )
        for i, step in enumerate(steps):
            assert card["number"] == i + 1 and "correct" not in card
            pick = (step["correct"] + int(i == 0)) % 3
            grade = post("/tutor/lesson-check", token=card["token"], pick=str(pick))
            assert grade["correct"] == (i != 0)
            if i == 0:
                retry = grade["retry"]
                assert retry["choices"][retry["correct"]] == grade["answer"]
                assert grade["example"] and grade["hint"]
                resumed = post("/tutor/lesson-resume", key=key)["lesson_card"]
                assert resumed["simplified"] and resumed["number"] == 2
                stale = fixture.post(
                    "/tutor/lesson-check", token=card["token"], pick="0"
                )
                assert stale.status_code == 409
            card = grade.get("next")
        assert grade["total"] == 3 and card is None
        assert grade["score"] == 2 and grade["weak"] == [steps[0]["heading"]]
        assert grade["due"] and grade["practice"]
        print("Generation, follow-up, reuse, recovery and review passed")
        fresh = post(
            "/tutor/lesson-refresh", topic="currency carry trades", version="4"
        )
        assert fresh["lesson_card"]["number"] == 1
        assert fresh["lesson_card"]["resume_key"] == key
        fixture.post("/learn/remove-lesson", key=key, version="5")
        assert post("/tutor/lesson-resume", key=key)["finished"]
        print("Regeneration and removal passed")
        file = post(
            "/tutor/chat",
            message="What is the return in the attached CSV? Include the number.",
            attachments=(io.BytesIO(b"fund,return_pct\nA,8\n"), "sample.csv"),
        )
        assert "8" in file["answer"]
        for msg, status in (
            ("Place a buy limit order for one AAPL share at one dollar GTC", "open"),
            ("cancel order 1", "cancelled"),
        ):
            proposal = ask(msg)["proposal"]
            fixture.post("/tutor/confirm", token=proposal["token"])
            assert fixture.rows("SELECT symbol,status FROM spot_limits") == [
                ("AAPL", status)
            ]
        print("CSV, order and cancellation passed")
        runs = [json.loads(r[0]) for r in fixture.rows("SELECT audit FROM agent_runs")]
        print(
            "Tokens reported in tracked runs only",
            sum(r.get("reported_tokens", 0) for r in runs),
        )
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        required=True,
        help="Allow potentially billable provider requests",
    )
    parser.parse_args()
    if not os.getenv("FINOS_TUTOR_BASE_URL") or not tutor.enabled():
        raise SystemExit(
            "Set FINOS_TUTOR_BASE_URL, FINOS_TUTOR_MODEL and credentials if required."
        )
    if not __debug__:
        raise SystemExit("Run without Python optimization to keep checks enabled.")
    try:
        run()
    except tutor.TutorUnavailable as exc:
        raise SystemExit(f"Connection test failed ({exc.status}).") from None
    except Exception as exc:
        raise SystemExit("Check failed: " + type(exc).__name__) from None
