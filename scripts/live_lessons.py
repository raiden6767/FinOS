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
        for i in range(3):
            assert card["number"] == i + 1 and "correct" not in card
            grade = post("/tutor/lesson-check", token=card["token"], pick="0")
            card = grade.get("next")
        assert grade["total"] == 3 and card is None
        print("Generation, follow-up, reuse and grading passed")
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
