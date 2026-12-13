import unittest
from unittest.mock import patch

import tests.test_finos as base
from finos.studio import CARDS


class PersonalTest(unittest.TestCase):
    setUp, post, register, rows = (base.FinOSTest.__dict__[n] for n in ("setUp", "post", "register", "rows"))

    def test_demo_and_exam(self):
        self.client.get("/login")
        self.app.config.update(SPOT_FEE_BPS=10, SPOT_SCHEDULED_SETTLEMENT=True)
        response = self.post("/demo")
        self.assertIn(b"Realized", response.data)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM trades"), [(3,)])
        with self.client.session_transaction() as session:
            nonce, order = session["exam"]
        answers = {str(i): CARDS[index][2] for i, index in enumerate(order)}
        result = self.post("/learn/studio", attempt=nonce, **answers)
        self.assertIn(b"5 / 5 correct", result.data)
        self.assertEqual(self.post("/learn/studio", attempt=nonce, **answers).status_code, 400)
        self.assertEqual(self.rows("SELECT attempts, mastered FROM skill_progress"), [(1, 1)])
        self.post("/logout")
        self.register()
        self.assertNotIn(b"Realized", self.client.get("/learn/studio").data)
        self.assertNotIn(b"Demo_", self.client.get("/leaderboard").data)

    def test_private_quiz(self):
        self.register()
        with patch("finos.tutor.explain", return_value="Sample question") as explain:
            self.assertIn(b"Sample question", self.post("/learn/studio", coach="quiz").data)
            self.assertEqual(list(explain.call_args.args[1]), ["topic"])
