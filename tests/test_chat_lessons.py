import json
import unittest
from unittest.mock import patch

from finos import tutor
from finos.lessons import BY_SLUG
from tests import test_finos as base


def sample():
    return json.dumps(
        dict(
            title="Credit spreads",
            practice="Compare two fictional bond yields.",
            steps=[
                dict(
                    heading=f"Bond {i}",
                    explanation="Subtract the reference yield from the bond yield.",
                    question=f"What is {i + 4}% minus {i + 2}%?",
                    choices=["1 point", "2 points", "3 points"],
                    correct=1,
                    why="The gap is two percentage points.",
                )
                for i in range(3)
            ],
        )
    )


class ChatLessons(unittest.TestCase):
    register, post, rows, hidden = (
        getattr(base.FinOSTest, k) for k in ("register", "post", "rows", "hidden")
    )

    def setUp(self):
        base.FinOSTest.setUp(self)
        self.register()

    def ask(self, text):
        return self.post("/tutor/chat", message=text)

    def grade(self, card, pick):
        return self.post("/tutor/lesson-check", token=card["token"], pick=str(pick))

    def test_course(self):
        with patch.object(
            tutor, "explain", side_effect=AssertionError("unnecessary call")
        ):
            card = self.ask("help me learn about mutual funds").json["lesson_card"]
            self.assertFalse(card["generated"])
            self.assertNotIn("correct", card)
            response = self.grade(card, 0)
            self.assertFalse(response.json["correct"])
            self.assertEqual(self.grade(card, 1).status_code, 409)
            resumed = self.ask("Teach me mutual funds").json["lesson_card"]
            self.assertEqual(resumed["number"], 2)
            third = self.grade(resumed, 2).json["next"]
            done = self.grade(third, 0).json
            self.assertEqual(done["score"], 2)
            self.assertEqual(done["quiz"], "/learn/mutual-funds")
            self.assertIn("kind=Fund", done["destination"])
            self.assertEqual(
                self.rows("SELECT question FROM review_cards"),
                [("lesson/mutual-funds/0",)],
            )
            self.assertEqual(len(self.rows("SELECT * FROM proficiency")), 3)
            self.assertFalse(self.rows("SELECT * FROM lesson_progress"))
            for slug, item in BY_SLUG.items():
                self.assertEqual(
                    self.ask("Teach me " + item[1]).json["lesson_card"]["title"],
                    item[1],
                )

    def test_generated(self):
        with (
            patch.object(tutor, "enabled", return_value=True),
            patch.object(tutor, "explain", return_value=sample()) as send,
        ):
            card = self.ask("Create a lesson on credit spreads").json["lesson_card"]
            self.assertTrue(card["generated"])
            self.assertNotIn("why", card)
            self.assertEqual(
                send.call_args.args[1], {"lesson": "credit spreads", "intent": "lesson"}
            )
            self.assertEqual(self.grade(card, 3).status_code, 400)
            for _ in range(3):
                result = self.grade(card, 1).json
                card = result.get("next")
            self.assertEqual(result["score"], 3)
            self.assertIn("Credit spreads", self.client.get("/learn/").text)
            card = self.ask("Help me learn about CREDIT SPREADS").json["lesson_card"]
            self.assertEqual(card["number"], 1)
            self.assertEqual(send.call_count, 1)
            self.post("/logout")
            self.register("another")
            self.assertEqual(self.grade(card, 1).status_code, 403)
            self.assertNotIn("Credit spreads · Repeat", self.client.get("/learn/").text)

    def test_errors(self):
        with patch.object(tutor, "enabled", return_value=False):
            self.assertEqual(
                self.ask("Teach me covered interest parity").status_code, 503
            )
        with (
            patch.object(tutor, "enabled", return_value=True),
            patch.object(
                tutor,
                "explain",
                side_effect=["{}", tutor.TutorUnavailable("Busy", 429)],
            ),
        ):
            self.assertEqual(
                self.ask("Teach me covered interest parity").status_code, 502
            )
            self.assertEqual(
                self.ask("Teach me covered interest parity").status_code, 429
            )
        self.assertFalse(
            self.rows("SELECT * FROM learning_lab WHERE page LIKE 'chat-lesson/%'")
        )
