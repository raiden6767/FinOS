import sqlite3
from contextlib import closing
from unittest import TestCase
from unittest.mock import patch
from tests import test_finos as base
from finos.workshop import PAGES, public_quote


class WorkshopTests(TestCase):
    setUp, register, post, rows = (base.FinOSTest.__dict__[k] for k in ("setUp","register","post","rows"))
    root = "/learn/workshop/"

    def test_routes_and_rules(self):
        self.assertEqual(self.client.get(self.root+"plan").status_code,302)
        self.register()
        for page in PAGES:
            self.assertEqual(self.client.get(self.root+page).status_code,200)
        self.assertIn("Holiday or weekend",self.client.get(self.root+"india?day=2").text)
        self.assertIn("Halt 105",self.client.get(self.root+"india?move=15").text)
        self.assertEqual(self.client.get(self.root+"chart?bars=0").status_code,400)
        self.assertIn("Patient",self.post(self.root+"plan",revision=0,level="Expert",goal="Investing",
                                         minutes=30,entry=0,drawdown=1,horizon=0).text.title())

    def test_blind_portfolios(self):
        self.register()
        url=self.root+"career"
        first=self.post(url,revision=0,action="start")
        self.assertNotIn("First decision",first.text)
        self.post(url+"?slot=B",revision=1,action="start")
        for i in range(15):
            result=self.post(url,revision=i+2,action="buy" if i==0 else "sell" if i==1 else "wait",shares=1)
        self.assertIn("First decision",result.text)
        self.assertIn("Analyst",result.text)
        self.assertIn("Session 0 / 15",self.client.get(url+"?slot=B").text)
        self.assertEqual(self.rows("SELECT cash FROM users"),[(1000000,)])

    def test_backup(self):
        self.register()
        url=self.root+"system"
        self.assertEqual(self.post(url,action="backup").status_code,403)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE users SET is_admin=1")
        password="secure-dummy-pass"
        self.assertIn("Verified snapshot",self.post(url,action="backup",password=password).text)
        file=next((self.path.parent/"snapshots").glob("*.sqlite3"))
        self.post(self.root+"career",revision=0,action="start")
        self.assertEqual(self.post(url,action="restore",file=file.name,password=password,confirm="RESTORE").status_code,200)
        self.assertEqual(self.rows("SELECT count(*) FROM academy_state"),[(0,)])
        self.assertEqual(len(list(file.parent.glob("*.sqlite3"))),2)

    @patch("finos.workshop.urlopen")
    def test_quote(self, get):
        get.return_value.__enter__.return_value.read.return_value=b'{"data":{"amount":"1500","base":"ETH","currency":"USD"}}'
        self.assertIn("1,500.00",public_quote("ETH"))
        self.assertRaises(ValueError, public_quote, "BTC")

    def test_skill_gate_and_ai_plan(self):
        self.register()
        url=self.root+"plan"
        self.assertEqual(self.post(url,revision=0,action="check",key="candles",answer="Resistance").status_code,403)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO academy_state (user_id,payload) VALUES(1,?)",
                       ('{"achievements":{"candles":[1,2,3]}}',))
        self.assertIn("Mastered",self.post(url,revision=0,action="check",key="candles",answer="Resistance").text)
        with patch("finos.tutor.explain",return_value="Practice for 10 minutes") as ask:
            self.assertIn("Practice for 10 minutes",self.post(url,action="roadmap").text)
            self.assertIn("minutes",ask.call_args.args[1])

    def test_calendar_and_mood(self):
        self.client.get("/login")
        self.post("/demo")
        stamp=self.rows("SELECT substr(executed_at,1,10) FROM trades")[0][0]
        page=self.post(self.root+"review",revision=0,mood="Calm",stamp=stamp)
        self.assertIn("Calm ·",page.text)
        self.assertIn("3 fills",page.text)
