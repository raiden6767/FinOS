import io
import json
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from PIL import Image

from finos import academy, firm, tutor
from finos import finance_studio as studio
from tests import test_finos as base


class Extensions(unittest.TestCase):
    register, post, rows, hidden = (
        getattr(base.FinOSTest, k) for k in ("register", "post", "rows", "hidden")
    )

    def setUp(self):
        base.FinOSTest.setUp(self)
        self.register()

    def lab(self, page="seminar", v=0, **fields):
        return self.post("/learn/lab/" + page, version=str(v), **fields)

    def test_case_exam(self):
        case = dict(
            situation="Revenue doubled",
            question="Investigate?",
            outcome="Private outcome",
        )
        exam = dict(
            questions=[
                dict(
                    prompt=f"Question {i}",
                    choices=["A", "B", "C"],
                    correct=i % 3,
                    why="Private reasoning",
                )
                for i in range(6)
            ]
        )
        with patch.object(
            tutor, "explain", side_effect=[json.dumps(case), json.dumps(exam), "{}"]
        ) as ask:
            page = self.lab(op="case", topic="orders")
            self.assertIn(case["question"], page.text)
            self.assertNotIn(case["outcome"], page.text)
            self.assertEqual(
                set(ask.call_args.args[1]), {"intent", "lesson", "sections"}
            )
            self.assertIn(
                case["outcome"], self.lab(v=1, op="reveal", prediction="Yes").text
            )
            page = self.lab(v=2, op="exam")
            self.assertIn("Question 0", page.text)
            self.assertNotIn("Private reasoning", page.text)
            page = self.lab(v=3, op="grade", **{str(i): str(i % 3) for i in range(6)})
            self.assertIn("6/6", page.text)
            self.assertIn("Private reasoning", page.text)
            self.assertIn("6/6", self.lab(v=4, op="exam").text)
            self.assertEqual(ask.call_count, 3)

    def test_fallback(self):
        for url in ["https://example.org", "http://127.0.0.1@evil.invalid"]:
            self.assertIn(
                "Check the choices",
                self.lab(op="settings", routing="fallback", url=url, model="lab").text,
            )
        for idx, mode in enumerate(["fallback", "local", "smart"]):
            self.lab(
                v=idx * 2,
                op="settings",
                routing=mode,
                url="http://localhost:11434",
                model="lab",
            )
            with patch.object(
                tutor,
                "explain",
                side_effect=[tutor.TutorUnavailable(status=429), "Local response"],
            ) as ask:
                r = self.lab(v=idx * 2 + 1, op="lesson")
                self.assertEqual(ask.call_count, 2 if not idx else 1)
                self.assertEqual(
                    ask.call_args.kwargs["config_override"],
                    ("http://localhost:11434/v1/chat/completions", "lab", "", True),
                )
                if not idx:
                    self.assertIn("Local response", r.text)

    def test_primary_to_local_transport(self):
        self.lab(
            op="settings",
            routing="fallback",
            url="http://127.0.0.1:11434",
            model="local-study",
            rate="3",
        )
        primary = (
            "https://provider.invalid/v1/chat/completions",
            "hosted",
            "opaque-test-credential",
            True,
        )
        replies = [
            tutor.TutorUnavailable(status=429),
            {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "Discussion delivered",
                        }
                    }
                ]
            },
        ]
        with (
            patch.object(tutor, "configuration", return_value=primary),
            patch.object(tutor, "_post_model", side_effect=replies) as send,
        ):
            response = self.lab(
                v=1,
                op="debate",
                topic="orders",
                text="My thesis about limit orders",
                task_id="a" * 32,
            )
            self.assertIn("Discussion delivered", response.text)
            self.assertEqual(send.call_count, 2)
            primary_call, local_call = send.call_args_list
            self.assertIn("Authorization", primary_call.args[2])
            self.assertNotIn("Authorization", local_call.args[2])
            self.assertNotIn(primary[2], str(local_call))
            self.assertNotIn("tools", local_call.args[1])
            self.assertIn("My thesis", str(local_call.args[1]))
            self.assertNotIn(primary[2], response.text)
            self.assertEqual(
                self.lab(v=1, op="lesson", task_id="a" * 32).status_code, 409
            )
            self.assertEqual(send.call_count, 2)
        audit = json.loads(
            self.rows("SELECT audit FROM agent_runs WHERE intent='seminar'")[0][0]
        )
        self.assertEqual(audit["requests"], 2)
        self.assertNotIn("My thesis", str(audit))

    def test_mandates(self):
        m = firm.month()
        self.assertIn(
            "Check the choices",
            self.lab("firm", mode="manual", month=m, weight="90", cash="0").text,
        )
        self.assertIn(
            "Rank ", self.lab("firm", mode="adaptive", month=m, auto="1").text
        )
        self.assertEqual(self.lab("firm", mode="balanced", month=m).status_code, 409)
        with patch.object(firm, "month", return_value="2100-04"):
            self.assertIn("0 / 12", self.client.get("/learn/lab/firm").text)

    def test_math(self):
        v = studio.inputs(studio.MODEL)
        self.assertIn("C7:C12", self.client.get("/learn/lab/valuation.csv").text)
        v.update(growth=0, terminal=0, wacc=10, yieldrate=5)
        result = studio.deal(v)
        self.assertAlmostEqual(result["value"], 10 * v["fcf"])
        self.assertAlmostEqual(result["bond"], 100)
        self.assertLess(result["shock"], 100)
        self.assertIn("400.00", self.lab("valuation", **v).text)
        self.assertIn(
            "Check the choices",
            self.lab("valuation", 1, **dict(v, wacc=5, terminal=5)).text,
        )
        w = studio.inputs(studio.WEALTH)
        w.update(loan=12000, term=12, apr=0)
        self.assertEqual(studio.wealth(w)["emi"], 1000)
        self.assertIn("1,000.00", self.lab("wealth", **w).text)

    def test_journal(self):
        raw = io.BytesIO()
        Image.new("RGB", (14, 20)).save(raw, "PNG")
        raw.seek(0)
        self.assertEqual(
            self.post(
                "/journal/new", title="image", screenshot=(io.BytesIO(b"x"), "x.png")
            ).status_code,
            422,
        )
        result = self.post("/journal/new", title="image", screenshot=(raw, "test.png"))
        path = result.request.path
        self.assertIn("Saved trading screenshot", result.text)
        self.assertEqual(self.client.get(path + "/screenshot").mimetype, "image/jpeg")
        with self.client.session_transaction() as s:
            s.clear()
        self.register("second")
        self.assertEqual(self.client.get(path + "/screenshot").status_code, 404)

    def test_streak(self):
        state = {}
        for i in [0, 1, 2, 3, 4, 6]:
            day = date(2026, 1, 1) + timedelta(days=i)
            choice = academy.question(state, "daily", day)[3][0]
            academy.grade(state, "daily", day, dict(choice=choice, day=day.isoformat()))
        self.assertEqual(state["streak"], 6)
        self.assertFalse(state["shield"])

    def test_guide(self):
        self.assertTrue(self.client.get("/learn/lab/routes.json").json)
        self.assertIn("1/5 demo", self.lab("showcase", **{"0": "on"}).text)
        self.assertIn(
            "No matching stocks",
            self.client.get("/learn/lab/workspace?q=nothing123").text,
        )
