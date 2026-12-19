import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from flask import g

from finos import tutor, coach_actions
from finos.ai_market_tools import execute_tool
from finos.db import get_db
from tests import test_finos as base
from tests.test_real_world import make_engine


class CoachActions(unittest.TestCase):
    setUp, hidden, post, register, rows, order = (
        getattr(base.FinOSTest, name) for name in ("setUp", "hidden", "post", "register", "rows", "order")
    )

    def proposal(self, message):
        response = self.post("/tutor/chat", message=message).get_json()
        self.assertIn("proposal", response)
        return response["proposal"]["token"]

    def test_review_confirm_and_replay_protection(self):
        self.register()
        token = self.proposal("buy 2 AAPL")
        self.assertFalse(self.rows("SELECT * FROM trades"))
        self.post("/tutor/confirm", token="bad"+token)
        self.assertFalse(self.rows("SELECT * FROM trades"))
        self.post("/tutor/confirm", token=token, units="999", symbol="MSFT")
        self.post("/tutor/confirm", token=token)
        self.assertEqual(self.rows("SELECT symbol,units FROM trades"), [("AAPL", 2000)])
        self.post("/tutor/confirm", token=self.proposal("sell 1 AAPL"))
        self.assertEqual(self.rows("SELECT units FROM positions"), [(1000,)])
        self.assertNotIn("proposal", self.post("/tutor/chat", message="sell 2 AAPL").get_json())

    def test_conversational_limit_is_exact_and_idempotent(self):
        self.register()
        message = ("Please submit a virtual buy limit order for exactly one share of "
                   "AAPL with a limit price of one dollar, good till cancelled.")
        with patch.object(tutor, "_post_model", side_effect=AssertionError("unexpected model call")):
            response = self.post("/tutor/chat", message=message).json
            self.assertTrue(response["proposal"]["direct"])
            token = response["proposal"]["token"]
            self.post("/tutor/confirm", token=token)
            self.post("/tutor/confirm", token=token)
            self.assertEqual(self.rows("SELECT symbol,side,units,limit_price,status FROM spot_limits"),
                             [("AAPL","buy",1000,100,"open")])
            self.assertFalse(self.rows("SELECT * FROM trades"))
            self.post("/tutor/confirm", token=self.proposal("cancel order 1"))
            self.assertEqual(self.rows("SELECT status FROM spot_limits"), [("cancelled",)])
            self.assertEqual(self.post("/tutor/chat", message=message, page="/replay/1").status_code, 403)

    def test_limit_phrasing(self):
        for message, side, raw, price in (
            ("Place a buy limit order for 1 AAPL share at $100 GTC.", "buy", "1", "100"),
            ("Sell limit order for two shares of AAPL at USD 210.55 per share", "sell", "2", "210.55"),
            ("Submit a limit order to buy 0.5 AAPL at $150, good until canceled", "buy", "0.5", "150"),
            ("Buy 3 AAPL at $1 GTC", "buy", "3", "1"),
        ):
            with self.subTest(message=message):
                intent = coach_actions.limit_instruction(coach_actions.conversational_text(message))
                self.assertEqual((intent["side"],intent["units"],intent["limit"]), (side,raw,price))
        for text in ("explain a buy limit order", "do not buy 1 aapl at $1", "what if i buy 1 aapl"):
            self.assertIsNone(coach_actions.limit_instruction(text))

    def test_incomplete_limit_never_becomes_market_order(self):
        self.register()
        for message in ("Buy limit order for 1 AAPL", "Place a buy limit order for AAPL at $10",
                        "Buy limit order for 1 AAPL at $10 or $20", "Buy limit order for 1 AAPL at $50 IOC"):
            reply = self.post("/tutor/chat", message=message).json
            self.assertNotIn("proposal", reply)
            self.assertIn("No order placed", reply["answer"])

    def test_undo_and_cancel(self):
        self.register()
        self.post("/portfolio/advance", stage="0")
        self.post("/tutor/confirm", token=self.proposal("undo"))
        self.assertEqual(self.rows("SELECT stage FROM users"), [(0,)])
        self.post("/tutor/confirm", token=self.proposal("buy 1 AAPL at 10"))
        self.post("/tutor/confirm", token=self.proposal("cancel order 1"))
        self.assertEqual(self.rows("SELECT status FROM spot_limits"), [("cancelled",)])

    def test_sourced_paper_limit(self):
        self.register()
        self.app.config["MARKET_DATA_ENGINE"] = make_engine()
        token = self.proposal("paper buy 1 AAPL at 120")
        self.post("/tutor/confirm", token=token)
        self.post("/tutor/confirm", token=token)
        self.assertEqual(self.rows("SELECT symbol FROM real_fills"), [("AAPL",)])
        self.assertFalse(self.rows("SELECT * FROM trades"))

    def test_history_owner_and_expiry(self):
        self.register()
        token = self.proposal("buy 1 AAPL")
        with self.app.app_context(), patch("itsdangerous.TimestampSigner.get_timestamp", return_value=1):
            expired = coach_actions.signer().dumps(coach_actions.signer().loads(token))
        self.post("/tutor/confirm", token=expired)
        self.assertFalse(self.rows("SELECT * FROM trades"))
        self.post("/tutor/confirm", token=token)
        self.client = self.app.test_client()
        self.register("second")
        self.assertEqual(self.post("/tutor/confirm", token=token).status_code, 403)
        with self.app.test_request_context("/"):
            g.user = get_db().execute("SELECT * FROM users WHERE username='second'").fetchone()
            self.assertFalse(execute_tool("review_fill", {"fill_id": 1})["ok"])
            self.assertEqual(execute_tool("activity_history", {"section":"trades"})["data"]["entries"], [])

    def test_private_page_and_review(self):
        self.register()
        self.post("/settings", action="ai", tutor_key="sk-private-test-value")
        self.post("/tutor/confirm", token=self.proposal("buy 1 AAPL"))
        self.post("/tutor/confirm", token=self.proposal("sell 1 AAPL"))
        with patch.object(tutor, "explain", return_value='{"answer":"Reviewed."}') as send:
            self.post("/tutor/chat", message="Review my last trade in detail", page="/settings?secret=hidden-test-90210",
                      page_text="recovery ABCD-EFGH-JKMN", targets='[{"i":1,"text":"hidden-test-90210"}]')
            context = send.call_args.args[1]
            self.assertNotIn("hidden-test-90210", json.dumps(context))
            self.assertNotIn("sk-private-test-value", json.dumps(context))
            self.assertNotIn("ABCD", json.dumps(context))
            fill = context["evidence"]["last_fill"]
            self.assertEqual(fill["matched_cost_cents"], 19000)
            self.assertEqual(fill["realized_gain_cents"], 0)
            self.assertEqual(fill["fifo_lots"][0]["quantity_milliunits"], 1000)

    def test_tool_fallback(self):
        error = HTTPError("https://example.test", 400, "", {}, io.BytesIO(b'{"error":"tools unsupported"}'))
        with patch.object(tutor, "configuration", return_value=("https://example.test","test","token-key",True)), patch.object(
                tutor, "build_opener") as opener:
            send = opener.return_value.open
            send.side_effect = [error, io.BytesIO(b'{"choices":[{"message":{"content":"Done"}}]}')]
            self.assertEqual(tutor.explain_with_tools("question", {"question":"Current price of AAPL?"}), "Done")
            self.assertNotIn("tools", json.loads(send.call_args.args[0].data))
            self.assertIn(b"Current price", send.call_args.args[0].data)

    def test_structured_proposal(self):
        self.register()
        self.post("/settings", action="ai", tutor_key="sk-test-key")
        answer = '{"answer":"Done","proposal":{"kind":"trade","units":"1","symbol":"AAPL","side":"buy"}}'
        with patch.object(tutor, "explain", return_value=answer):
            self.assertNotIn("proposal", self.post("/tutor/chat", message="Can you place a virtual order for one Apple share?").get_json())
        self.assertFalse(self.rows("SELECT * FROM trades"))

    def test_watch_and_stale_session_proposal(self):
        self.register()
        self.post("/tutor/confirm", token=self.proposal("watch AAPL"))
        self.assertEqual(self.rows("SELECT symbol FROM spot_watchlist"), [("AAPL",)])
        token = self.proposal("advance")
        self.post("/tutor/confirm", token=token)
        self.post("/tutor/confirm", token=token)
        self.assertEqual(self.rows("SELECT stage FROM users"), [(1,)])
        self.post("/tutor/confirm", token=self.proposal("undo"))
        self.post("/tutor/confirm", token=token)
        self.assertEqual(self.rows("SELECT stage FROM users"), [(0,)])

    def test_all_activity_sources(self):
        self.register()
        with self.app.test_request_context("/"):
            g.user = get_db().execute("SELECT * FROM users").fetchone()
            for section in ("trades", "orders", "paper_orders", "paper_fills", "alerts", "ipos", "cash",
                            "journal", "sessions", "lessons", "review", "exercises", "timeline",
                            "options", "shorts", "spreads", "writes", "brackets", "depth", "replays",
                            "replay_orders", "dividends", "backtests", "monte_carlo", "assignments",
                            "settlements", "campaign"):
                self.assertTrue(execute_tool("activity_history", {"section": section})["ok"], section)

    def test_general_finance_and_account_history_on_model_wire(self):
        self.register()
        self.post("/settings", action="ai", tutor_key="sk-university-test")
        self.client.get("/learn/orders")
        self.client.get("/settings?private=never-record-this")
        self.post("/tutor/confirm", token=self.proposal("buy 1 AAPL"))
        self.post("/tutor/confirm", token=self.proposal("sell 1 AAPL"))
        with patch("finos.tutor._post_model", return_value={"output_text":"Review complete."}) as send:
            result = self.post("/tutor/chat", page="/portfolio", message="What have I done today? Review my trades.")
            self.assertEqual(result.status_code, 200)
            payload = send.call_args.args[1]
            data = json.loads(payload["input"])["context"]
            self.assertNotIn("account",data)
            records = data["evidence"][0]["entries"]
            self.assertEqual([r["side"] for r in data["evidence"][1]["entries"]],["sell","buy"])
            self.assertTrue(any(r["feature"] == "learn.lesson/orders" for r in records))
            self.assertNotIn("never-record-this", payload["input"])
            self.assertNotIn("sk-university-test", payload["input"])
            question = "Help with corporate finance coursework on discounted cash flows. " + "Explain assumptions. "*40
            self.assertEqual(self.post("/learn/tutor", question=question).status_code, 200)
            self.assertEqual(json.loads(send.call_args.args[1]["input"])["context"]["learner_message"], question.strip())

    def test_trade_summary_includes_older_fills_without_combining_modes(self):
        self.register()
        for _ in range(6):
            for side in ("buy", "sell"):
                self.post("/tutor/confirm", token=self.proposal(f"{side} 1 AAPL"))
        with self.app.test_request_context("/"):
            g.user = get_db().execute("SELECT * FROM users").fetchone()
            def totals(**filters):
                return execute_tool("trade_summary", filters)["data"]["totals"]
            summary = totals(mode="synthetic", symbol="aapl")[0]
            self.assertEqual((summary["fills"], summary["break_even"]), (12, 6))
            self.assertEqual(totals(mode="synthetic", end="2000-01-01"), [])
            self.assertEqual(totals(mode="synthetic", symbol="MSFT"), [])
            self.assertEqual(totals(mode="paper"), [])

    def test_provider_failure_is_recoverable(self):
        self.register()
        self.post("/settings", action="ai", tutor_key="dummy-provider-value")
        with patch.object(tutor, "explain", side_effect=tutor.TutorUnavailable("server unavailable")):
            response = self.post("/tutor/chat", message="What is a bond?")
            self.assertEqual(response.status_code, 503)
            self.assertIn("server unavailable", response.get_json()["error"])
        with patch.object(tutor, "explain", return_value="A bond is debt."):
            self.assertEqual(self.post("/tutor/chat", message="What is a bond?").status_code, 200)

    def test_conversational_virtual_order(self):
        self.register()
        self.post("/settings", action="ai", tutor_key="dummy-provider-value")
        with patch.object(tutor, "explain", side_effect=AssertionError):
            first = self.post("/tutor/chat", message="can you help me buy a stock").json
            self.assertIn("Which stock", first["answer"])
            self.assertIn(
                "AAPL", self.post("/tutor/chat", message="Apple").json["answer"]
            )
            token = self.proposal("2 shares")
            self.assertFalse(self.rows("SELECT * FROM trades"))
            self.post("/tutor/confirm", token=token)
            self.assertEqual(
                self.rows("SELECT symbol,units FROM trades"), [("AAPL", 2000)]
            )
            self.proposal("Can you sell one share of Apple for me?")
            self.proposal("Help me buy MSFT 1")
            self.assertEqual(
                self.post(
                    "/tutor/chat", message="help me buy a stock", page="/replay/2"
                ).status_code,
                403,
            )

    def test_conversational_cancel_and_other_actions(self):
        self.register()
        self.post("/tutor/chat", message="I want to buy Apple")
        self.assertIn(
            "discarded", self.post("/tutor/chat", message="cancel").json["answer"]
        )
        self.assertNotIn("proposal", self.post("/tutor/chat", message="3").json)
        self.proposal("Could you watch AAPL for me?")
        self.proposal("Can you advance the market?")
        self.post("/tutor/chat", message="Help me paper buy AAPL")
        self.assertIn("limit", self.post("/tutor/chat", message="2").json["answer"])
        self.proposal("$180")

    def test_full_reset(self):
        self.register()
        self.post(
            "/settings",
            action="ai",
            tutor_base_url="https://api.deepseek.com",
            tutor_key="fixture-key",
        )
        self.post("/tutor/confirm", token=self.proposal("buy 1 AAPL"))
        token = self.proposal("Can you reset everything?")
        self.assertEqual(self.post("/tutor/confirm", token=token).status_code, 400)
        self.assertEqual(self.rows("SELECT count(*) FROM users"), [(1,)])
        response = self.post("/tutor/confirm", token=token, confirm="RESET")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.rows("SELECT cash,stage FROM users WHERE archived=0"), [(1000000, 0)]
        )
        self.assertEqual(
            self.rows("SELECT count(*) FROM trades WHERE user_id=2"), [(0,)]
        )
        self.assertEqual(
            self.rows("SELECT tutor_key FROM users WHERE archived=1"), [("",)]
        )
        self.assertEqual(
            self.post("/tutor/confirm", token=token, confirm="RESET").status_code, 403
        )
        with patch.object(tutor, "build_opener") as opener:
            opener.return_value.open.return_value = io.BytesIO(
                b'{"choices":[{"message":{"content":"ok"}}]}'
            )
            self.post("/learn/tutor", question="What is cash?")
            self.assertEqual(
                opener.return_value.open.call_args.args[0].get_header("Authorization"),
                "Bearer fixture-key",
            )

    def test_extended_actions(self):
        self.register()
        token = self.proposal("deposit $100")
        self.post("/tutor/confirm", token=token, amount="500")
        self.assertEqual(self.post("/tutor/confirm", token=token).status_code, 409)
        self.assertEqual(self.rows("SELECT cash FROM users"), [(1010000,)])
        for message in (
            "withdraw 100",
            "alert AAPL above 999",
            "watch AAPL",
            "clear alerts",
            "clear watchlist",
            "clear memory",
            "revoke delegation",
        ):
            self.assertEqual(
                self.post("/tutor/confirm", token=self.proposal(message)).status_code,
                200,
            )
        self.assertEqual(self.rows("SELECT cash FROM users"), [(1000000,)])
        self.assertFalse(self.rows("SELECT * FROM price_alerts"))
        self.assertFalse(self.rows("SELECT * FROM spot_watchlist"))
        self.assertEqual(self.rows("SELECT memory FROM agent_preferences"), [(0,)])

    def test_native_control(self):
        self.register()
        self.post("/settings", action="ai", tutor_key="fake-key")

        def call(op, **fields):
            return {
                "output": [
                    {
                        "type": "function_call",
                        "call_id": op,
                        "name": "finos_control",
                        "arguments": json.dumps(dict(operation=op, **fields)),
                    }
                ]
            }

        done = {"output_text": '{"answer":"Ready"}'}
        with patch.object(
            tutor,
            "_post_model",
            side_effect=[
                call("command", command="deposit 50"),
                done,
                call("inspect"),
                call("fill", form=0, values='{"amount":"10"}'),
                done,
                call("command", command="reset everything"),
                done,
            ],
        ):
            token = self.proposal("Put fifty dollars in my wallet")
            self.assertEqual(self.rows("SELECT cash FROM users"), [(1000000,)])
            self.post("/tutor/confirm", token=token)
            self.assertEqual(self.rows("SELECT cash FROM users"), [(1005000,)])
            response = self.post(
                "/tutor/chat",
                message="Fill my form",
                forms='[{"fields":["amount","password"]}]',
            )
            self.assertEqual(response.json["fill"]["values"], {"amount": "10"})
            self.assertNotIn(
                "proposal", self.post("/tutor/chat", message="Open markets").json
            )

    def test_direct_mode(self):
        self.register()
        self.post("/agent", op="direct", enable="yes")
        self.assertTrue(
            self.post("/tutor/chat", message="buy 1 AAPL").json["proposal"]["direct"]
        )
        self.assertFalse(
            self.post("/tutor/chat", message="reset everything")
            .json["proposal"]
            .get("direct")
        )
        self.assertFalse(
            self.post("/tutor/chat", message="clear alerts")
            .json["proposal"]
            .get("direct")
        )
        self.post("/agent", op="direct", enable="no")
        self.assertFalse(
            self.post("/tutor/chat", message="deposit 10").json["proposal"]["direct"]
        )
