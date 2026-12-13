from datetime import date
from unittest import TestCase
from unittest.mock import patch

from finos.academy import DEFAULTS, MIND, PATTERNS, question, today
from tests import test_finos as base


class AcademyTest(TestCase):
    setUp,post,register,rows = (base.FinOSTest.__dict__[k] for k in ("setUp","post","register","rows"))
    root = "/learn/academy/"

    def start(self):
        self.register()
        self.rev = 0

    def submit(self,page,**data):
        response = self.post(self.root+page,revision=str(self.rev),**data)
        self.assertEqual(response.status_code,200)
        self.rev = self.rows("SELECT revision FROM academy_state")[0][0]
        return response.get_data(as_text=True)

    def test_history(self):
        self.start()
        before = self.client.get(self.root+"history")
        self.assertNotIn(b"2015-08-20",before.data)
        self.assertIn("Buy 2 AAPL at $114.08",self.submit("history",action="buy",qty="2"))
        self.assertIn("Insufficient",self.submit("history",action="sell",qty="3"))
        self.assertIn("2015-08-21",self.submit("history",action="wait"))
        self.assertIn("global sell-off",self.submit("history",action="wait"))
        self.assertIn("2016-06-22",self.client.get(self.root+"history?event=2016").text)
        self.assertEqual(self.rows("SELECT cash FROM users"),[(1000000,)])

    def test_india(self):
        self.start()
        stock = "BSE · TCS"
        self.assertIn("₹96,500.00",self.submit("india",action="buy",symbol=stock,qty="1"))
        self.assertEqual(self.post(self.root+"india",revision="0",action="wait",symbol=stock).status_code,409)
        self.assertIn("₹100,060.00",self.submit("india",action="sell",symbol=stock,qty="1"))
        self.assertIn("1 / 5",self.client.get(self.root+"campaign").text)
        self.post("/logout")
        self.register("second")
        self.assertNotIn("₹100,060.00",self.client.get(self.root+"india").text)

    @patch("finos.academy.today")
    def test_daily(self,clock):
        self.start()
        for d,streak in ((1,1),(2,2),(4,1)):
            clock.return_value=day=date(2026,1,d)
            choices=question({},"daily",day)[3]
            self.submit("daily",day=str(day),choice=choices[1])
            self.assertIn(f"{streak} day streak",self.submit("daily",day=str(day),choice=choices[0]))
            self.assertIn("already complete",self.submit("daily",day=str(day),choice=choices[0]))

    def test_practice(self):
        self.start()
        day=str(today())
        for row in PATTERNS[:3]:
            self.assertIn("Correct",self.submit("candles",day=day,choice=row[0]))
        self.assertIn("Your change",self.submit("mind",day=day,choice=MIND[0][4][1][0]))
        with patch("finos.tutor.explain",return_value="Remember the limit") as ai:
            self.assertIn("Remember the limit",self.submit("mentor"))
            self.assertEqual(ai.call_args.args[1]["correct_and_missed"],[0,1])
        self.assertIn("Saved rule",self.submit("builder",**DEFAULTS))
        self.assertIn("supported indicator",self.submit("builder",entry_indicator="code"))

    def test_campaign_end_to_end(self):
        self.start()
        for row in PATTERNS[:3]:
            self.submit("candles",day=str(today()),choice=row[0])
        for case in MIND[:3]:
            self.submit("mind",day=str(today()),choice=case[4][0][0])
        for action in ("buy","sell"):
            self.submit("india",action=action,symbol="NSE · INFY",qty="2")
        self.submit("history",action="buy",qty="2")
        for _ in range(15):
            self.submit("history",action="wait")
        self.assertIn("Replay complete",self.client.get(self.root+"history").text)
        self.submit("builder",**DEFAULTS)
        self.assertIn("Professional · 5 / 5",self.client.get(self.root+"campaign").text)
        record = self.client.get("/settings/export.json").get_json()["academy"]
        self.assertEqual(record["2015"]["positions"]["AAPL"],2)
        self.assertEqual(len(record["achievements"]),5)
