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


class AccountTest(unittest.TestCase):
    setUp, hidden, post, register = (base.FinOSTest.__dict__[n] for n in ("setUp", "hidden", "post", "register"))

    def test_recovery_password_change_export_goals_delete(self):
        import re
        self.client.get("/register")
        r = self.post("/register", username="ac1", password="secure-dummy-pass")
        code = re.search(rb"recovery code is ([A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4})", r.data).group(1).decode()
        self.assertEqual(self.client.get("/settings").status_code, 200)
        self.assertEqual(self.client.get("/goals/").status_code, 200)
        self.assertEqual(self.client.get("/learn/glossary").status_code, 200)
        self.assertIn(b"Pass all", self.client.get("/learn/certificate", follow_redirects=True).data)
        self.assertIn(b"ac1", self.client.get("/settings/export.json").data)
        self.assertIn(b"not right", self.post("/settings", action="password", password="wrong", new_password="another-pass-123").data)
        self.post("/settings", action="password", password="secure-dummy-pass", new_password="another-pass-123")
        fresh = self.app.test_client()
        page = fresh.get("/forgot")
        token = self.hidden(page, "csrf")
        bad = fresh.post("/forgot", data={"csrf": token, "username": "ac1", "code": "AAAA-AAAA-AAAA", "new_password": "third-pass-12345"}, follow_redirects=True)
        self.assertIn(b"did not work", bad.data)
        ok = fresh.post("/forgot", data={"csrf": token, "username": "ac1", "code": code, "new_password": "third-pass-12345"}, follow_redirects=True)
        self.assertIn(b"Password reset", ok.data)
        self.assertEqual(fresh.get("/markets").status_code, 200)
        with fresh.session_transaction() as s:
            csrf = s["csrf"]
        gone = fresh.post("/settings", data={"csrf": csrf, "action": "delete", "password": "third-pass-12345", "confirm": "DELETE"}, follow_redirects=True)
        self.assertIn(b"closed", gone.data)
        self.assertEqual(fresh.get("/markets").status_code, 302)
