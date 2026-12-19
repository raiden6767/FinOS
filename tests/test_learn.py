import unittest

import tests.test_finos as base
from finos.db import get_db
from finos.lessons import BY_SLUG, COURSE_ORDER, LESSONS


class LearnTest(unittest.TestCase):
    setUp, hidden, post, register = (base.FinOSTest.__dict__[n] for n in ("setUp", "hidden", "post", "register"))

    def test_lessons_are_well_formed(self):
        self.assertEqual(len({l[0] for l in LESSONS}), len(LESSONS))
        self.assertCountEqual(COURSE_ORDER, [lesson[0] for lesson in LESSONS])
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

    def test_beginner_learning_flow_keeps_optional_content_collapsed(self):
        self.register("focused_learner", unlocked=False)
        home = self.client.get("/learn/").get_data(as_text=True)
        next_step, extras = home.split('<details class="terminal learn-disclosure" id="lesson-tracks">', 1)
        self.assertIn('<a class="button" href="/learn/investment-basics">Start your first lesson</a>', next_step)
        self.assertNotIn("Trading campaign", next_step)
        self.assertIn("<summary>View all lessons</summary>", extras)
        self.assertIn('<details class="terminal learn-disclosure">\n<summary>Practice and learning tools</summary>', extras)
        for slug in COURSE_ORDER:
            self.assertIn(f'href="/learn/{slug}"', extras)

        slug = COURSE_ORDER[0]
        lesson = self.client.get(f"/learn/{slug}").get_data(as_text=True)
        self.assertIn('href="/learn/?view=all#lesson-tracks"', lesson)
        self.assertIn('id="lesson-tracks" open', self.client.get("/learn/?view=all").get_data(as_text=True))
        self.assertLess(lesson.index('id="key-idea"'), lesson.index("<h3>Example</h3>"))
        self.assertIn('<details class="terminal learn-disclosure">\n    <summary>Go deeper:', lesson)
        self.assertIn(BY_SLUG[slug][7][0][1], lesson)
        self.assertIn('id="practice"', lesson)

        right = {f"q{i}": str(q[2]) for i, q in enumerate(BY_SLUG[slug][8])}
        result = self.post(f"/learn/{slug}", **right).get_data(as_text=True)
        self.assertIn("Passed.", result)
        self.assertIn("<summary>Review answers or try again</summary>", result)
        cta = f'<a class="button" href="/learn/{COURSE_ORDER[1]}">Continue your next lesson</a>'
        self.assertIn(cta, result)
        self.assertIn(cta, self.client.get("/learn/").get_data(as_text=True))

    def test_learn_home_offers_certificate_after_last_unpassed_lesson(self):
        self.register("finished_learner")
        last = COURSE_ORDER[-1]
        with self.app.app_context(), get_db() as connection:
            uid = connection.execute("SELECT id FROM users WHERE username='finished_learner'").fetchone()[0]
            connection.executemany(
                "INSERT INTO lesson_progress(user_id, slug, best, total) VALUES (?, ?, ?, ?)",
                ((uid, slug, len(BY_SLUG[slug][8]), len(BY_SLUG[slug][8])) for slug in COURSE_ORDER[:-1]),
            )
        fields = {f"q{i}": str(q[2]) for i, q in enumerate(BY_SLUG[last][8])}
        self.assertIn(b'View your certificate', self.post(f"/learn/{last}", **fields).data)
        home = self.client.get("/learn/").get_data(as_text=True)
        self.assertIn("Course complete", home)
        self.assertIn('<a class="button" href="/learn/certificate">View your certificate</a>', home)
        self.assertEqual(self.client.get("/learn/certificate").status_code, 200)

    def test_practice_scenarios_give_feedback_without_recording_quiz_progress(self):
        self.assertEqual(self.client.get("/learn/practice").status_code, 302)
        self.register("practice_user")
        self.assertIn(b"/learn/practice", self.client.get("/learn/").data)
        self.assertIn(b"Set a maximum purchase price", self.client.get("/learn/practice").data)
        path = "/learn/practice/limit-order"
        page = self.client.get(path)
        self.assertEqual(page.status_code, 200)
        self.assertNotIn(b"highest price you will accept", page.data)
        self.assertIn(b"Not quite.", self.post(path, choice="0").data)
        correct = self.post(path, choice="1")
        self.assertIn(b"Correct.", correct.data)
        self.assertIn(b"highest price you will accept", correct.data)
        self.assertEqual(self.post(path, choice="9").status_code, 400)
        self.assertEqual(self.client.get("/learn/practice/missing").status_code, 404)
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT count(*) FROM lesson_progress").fetchone()[0], 0)

    def test_flashcards_reuse_glossary_terms(self):
        self.register("flashcard_user")
        learn = self.client.get("/learn/")
        self.assertIn(b"/learn/glossary?mode=flashcards", learn.data)
        glossary = self.client.get("/learn/glossary")
        flashcards = self.client.get("/learn/glossary?mode=flashcards")
        self.assertIn(b"<dl", glossary.data)
        self.assertIn(b"<details>", flashcards.data)
        self.assertIn(b"<summary>", flashcards.data)
        self.assertNotIn(b"<details open", flashcards.data)

    def test_portfolio_challenge_scores_both_goals_without_changing_the_account(self):
        path = "/learn/portfolio-challenge"
        self.assertEqual(self.client.get(path).status_code, 302)
        self.register("allocation_user")
        self.assertIn(path.encode(), self.client.get("/learn/").data)
        fields = {"goal": "near-term", "stocks": "20", "bonds": "40", "cash": "40"}
        page = self.post(path, **fields)
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"$9,300.00", page.data)
        self.assertIn(b"$8,300.00", page.data)
        self.assertIn(b"You fell short of", page.data)
        self.assertIn(b"Correct.", self.post(path, **fields, action="reflect", driver="stocks").data)
        self.assertIn(b"Try again.", self.post(path, **fields, action="reflect", driver="bonds").data)

        fields.update(goal="long-term", stocks="0", bonds="40", cash="60")
        page = self.post(path, **fields, action="reflect", driver="none")
        self.assertIn(b"$10,200.00", page.data)
        self.assertIn(b"You met", page.data)
        self.assertIn(b"Correct.", page.data)
        self.assertEqual(self.post(path, **dict(fields, stocks="-1")).status_code, 400)
        self.assertEqual(self.post(path, **dict(fields, bonds="20")).status_code, 400)
        self.assertEqual(self.post(path, **dict(fields, goal="missing")).status_code, 400)
        with self.app.app_context():
            connection = get_db()
            self.assertEqual(connection.execute("SELECT cash FROM users").fetchone()[0], 1_000_000)
            self.assertEqual(connection.execute("SELECT count(*) FROM lesson_progress").fetchone()[0], 0)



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
        base.seed_capabilities(self.path, "ac1", direct_control=0)
        self.assertEqual(fresh.get("/markets").status_code, 200)
        with fresh.session_transaction() as s:
            csrf = s["csrf"]
        gone = fresh.post("/settings", data={"csrf": csrf, "action": "delete", "password": "third-pass-12345", "confirm": "DELETE"}, follow_redirects=True)
        self.assertIn(b"closed", gone.data)
        self.assertEqual(fresh.get("/markets").status_code, 302)
