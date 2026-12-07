import unittest

import tests.test_finos as base
from finos.db import get_db
from finos.lessons import LESSONS


class LearnTest(unittest.TestCase):
    setUp, hidden, post, register = (base.FinOSTest.__dict__[n] for n in ("setUp", "hidden", "post", "register"))

    def test_lessons_are_well_formed(self):
        self.assertEqual(len({l[0] for l in LESSONS}), len(LESSONS))
        for l in LESSONS:
            self.assertTrue(l[7] and l[8], l[0])
            for q in l[8]:
                self.assertTrue(0 <= q[2] < len(q[1]), (l[0], q[0]))

    def test_pages_quiz_and_progress(self):
        self.assertEqual(self.client.get("/learn/").status_code, 302)
        self.register("lr1")
        self.assertEqual(self.client.get("/learn/").status_code, 200)
        for l in LESSONS:
            self.assertEqual(self.client.get(f"/learn/{l[0]}").status_code, 200, l[0])
        self.assertEqual(self.client.get("/learn/nope").status_code, 404)
        quiz = LESSONS[0][8]
        wrong = {f"q{i}": str((q[2] + 1) % len(q[1])) for i, q in enumerate(quiz)}
        self.assertIn(b"scored 0 of 3", self.post("/learn/orders", **wrong).data)
        right = {f"q{i}": str(q[2]) for i, q in enumerate(quiz)}
        self.assertIn(b"Passed.", self.post("/learn/orders", **right).data)
        self.assertIn(b"Best 3/3", self.client.get("/learn/").data)
        self.assertIn(b"Recommended for you", self.client.get("/learn/").data)
        self.post("/learn/orders", **wrong)  # a worse retry keeps the best score
        with self.app.app_context():
            row = get_db().execute("SELECT best, attempts FROM lesson_progress").fetchone()
        self.assertEqual(tuple(row), (3, 3))


class HelpTest(unittest.TestCase):
    setUp, hidden, post, register = (base.FinOSTest.__dict__[n] for n in ("setUp", "hidden", "post", "register"))

    def test_every_mapped_page_has_help_content(self):
        from finos.help import HELP, PAGE
        for key in PAGE.values():
            title, purpose, steps, terms = HELP[key]
            self.assertTrue(purpose and steps and terms, key)

    def test_help_panel_on_pages(self):
        self.assertIn(b'id="help-panel"', self.client.get("/login").data)
        self.register("hp1")
        for path in ("/markets", "/markets/AAPL", "/portfolio", "/options", "/shorts", "/funding", "/learn/", "/learn/orders", "/replay", "/labs/"):
            page = self.client.get(path).data
            self.assertIn(b"Step by step", page, path)
