import unittest
from unittest.mock import patch

from finos import tutor_review
from finos.research_course import FINAL, FLAGS, REPORTS
from tests import test_finos as base


class CourseTests(unittest.TestCase):
    post, register, hidden, order = (
        getattr(base.FinOSTest, k) for k in ("post", "register", "hidden", "order")
    )

    def setUp(self):
        base.FinOSTest.setUp(self)
        self.register()

    def submit(self, version, op, **data):
        return self.post("/learn/lab/course", version=str(version), op=op, **data)

    def test_research_path(self):
        self.assertIn("unlock the final", self.submit(0, "final").text)
        for i, (name, (sales, profit, cash, capex, _)) in enumerate(REPORTS.items()):
            page = self.submit(
                i,
                "report",
                company=name,
                margin=str(round(profit * 100 / sales, 1)),
                fcf=str(cash - capex),
                note="Investigate the timing of customer payments.",
            )
            self.assertIn("Margin correct", page.text)
        self.assertEqual(self.submit(1, "flags").status_code, 409)
        self.assertIn(
            "unlock the final", self.submit(2, "flags", q0=0, q1=0, q2=0).text
        )
        for i, (key, quiz) in enumerate([("flags", FLAGS), ("final", FINAL)], 3):
            page = self.submit(
                i, key, **{f"q{j}": str(q[2]) for j, q in enumerate(quiz)}
            )
        self.assertIn("Decisions 3/3", page.text)
        self.assertIn("Analysis 5/5", page.text)
        self.post("/logout")
        self.register("learner2")
        other = self.client.get("/learn/lab/course")
        self.assertNotIn("Investigate the timing", other.text)
        self.assertIn("unlock the final", other.text)

    def test_workspace(self):
        result = self.client.get("/learn/catalog/search").json
        for term in ("Apple", "Volatility", "Course & research"):
            self.assertTrue(any(term in row[0] for row in result["pages"]))
        self.assertNotIn("learner", result["terms"])
        reply = self.post(
            "/learn/lab/access",
            lang="en",
            size="100",
            depth="simple",
            pace="1",
            guided="1",
            version="0",
        )
        self.assertIn("Beginner mode", reply.text)
        self.assertIn("One step at a time", self.client.get("/learn/").text)
        self.assertIn("MiB reusable", self.client.get("/learn/workshop/system").text)
        self.assertEqual(
            self.post("/learn/workshop/system", action="optimize").status_code, 403
        )

    def test_review(self):
        for side in ("buy", "sell"):
            self.post("/markets/AAPL", side=side, units="1", **self.order("AAPL"))
        self.assertIn(
            "Holding would change profit", self.client.get("/learn/lab/review").text
        )
        response = self.post("/tutor/chat", message="watch MSFT")
        self.post("/tutor/confirm", token=response.json["proposal"]["token"])
        self.assertIn("Submitted for processing", self.client.get("/agent").text)

    def test_teaching_context(self):
        self.assertIn("analogy", tutor_review.method("I am confused", []))
        self.assertIn(
            "diagram",
            tutor_review.method(
                "still unclear", [{"role": "learner", "text": "I am confused"}]
            ),
        )
        self.assertIn("Socratic", tutor_review.method("quiz me", []))
        self.assertIn("20.00", tutor_review.check("4 × 5 = 22", {}))
        self.assertEqual(tutor_review.check("4 × 5 = 20", {}), "4 × 5 = 20")
        with (
            patch("finos.tutor.enabled", return_value=True),
            patch(
                "finos.tutor.explain_with_tools",
                return_value='{"answer":"10 + 5 = 20"}',
            ),
        ):
            response = self.post("/tutor/chat", message="Explain compounding")
            self.assertIn("Local check", response.json["answer"])

    def test_second_miss_switches_method(self):
        from flask import g

        from finos.lessons import BY_SLUG
        from finos.teaching import check_for

        for repeat in (False, True):
            with self.app.test_request_context():
                g.user = {"id": 1}
                token = check_for("risk", 0)["token"]
            pick = (BY_SLUG["risk"][8][0][2] + 1) % len(BY_SLUG["risk"][8][0][1])
            response = self.post("/tutor/check", token=token, pick=pick)
            self.assertEqual(response.json["support"]["repeat"], repeat)
