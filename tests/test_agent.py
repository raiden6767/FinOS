"""Agent scenarios use a temporary wallet and a capturing provider stub."""

import json
import unittest
from unittest.mock import patch

from finos.capabilities import GUIDES
from finos.demonstrations import RECIPES
from finos.orchestrator import classify
from tests import test_finos as base


class AgentTest(unittest.TestCase):
    hidden, post, register, rows, order = (
        getattr(base.FinOSTest, name) for name in ("hidden", "post", "register", "rows", "order")
    )

    def setUp(self):
        base.FinOSTest.setUp(self)
        self.register()

    def model(self):
        self.post("/settings", action="ai", tutor_key="sk-private-example")

    def test_guides(self):
        result = self.post("/tutor/chat", message="How do I use the historical replay feature?").get_json()
        self.assertEqual(result["guide"], "replay")
        for key in GUIDES:
            item = self.client.get("/agent/guide/" + key).get_json()
            page = self.client.get(item["url"], follow_redirects=True)
            self.assertEqual(page.status_code, 200, key)
            self.assertIn('id="' + item["target"] + '"', page.get_data(as_text=True), key)

    def test_isolated_recipes(self):
        before = self.rows("SELECT cash,stage FROM users")
        for recipe in RECIPES:
            report = self.post("/agent/demo/" + recipe).get_json()
            self.assertEqual(report["status"], "completed", recipe)
            self.assertGreater(len(report["result"]["steps"]), 1)
            if recipe == "stop":
                self.assertIn("$170.00", str(report))
                self.assertIn("$9979.64", str(report))
        self.assertEqual(before, self.rows("SELECT cash,stage FROM users"))
        for table in ("spot_limits", "trades", "positions"):
            self.assertFalse(self.rows("SELECT * FROM " + table))

    def test_privacy_and_review(self):
        self.model()
        self.post("/markets/AAPL", side="buy", units="1", **self.order("AAPL"))
        with patch("finos.tutor._post_model", return_value={"output_text": "OK"}) as send:
            with (
                patch("finos.ai_context.account_snapshot", side_effect=AssertionError),
                patch("finos.ai_context.fill_details", side_effect=AssertionError),
            ):
                self.post(
                    "/tutor/chat",
                    message="What is a market order?",
                    page_text="private",
                    controls="sensitive",
                )
                body = send.call_args.args[1]
                self.assertNotIn("tools", body)
                self.assertEqual(
                    set(json.loads(body["input"])["context"]), {"learner_message", "intent", "permission"}
                )
                for secret in (
                    "private",
                    "sensitive",
                    "sk-private-example",
                    "password_hash",
                    "account_snapshot",
                    "/settings",
                ):
                    self.assertNotIn(secret, json.dumps(body))
            reply = self.post("/tutor/chat", message="What went wrong in my last trade?").get_json()
            self.assertEqual(reply["demo"], "risk")
            body = send.call_args.args[1]
            self.assertEqual(json.loads(body["input"])["context"]["evidence"]["last_fill"]["symbol"], "AAPL")
            self.assertTrue({"review_fill", "trade_summary"} <= {s["name"] for s in body["tools"]})
            self.assertIn("recent_trades", {s["name"] for s in body["tools"]})
            self.post("/agent", op="save", days="7", personalize="on")
            send.reset_mock()
            response = self.post("/tutor/chat", message="Review my last trade")
            send.assert_not_called()
            self.assertIn("AAPL", response.get_json()["answer"])

    def test_mistake_memory(self):
        for _ in range(2):
            self.assertEqual(
                self.post("/labs/calculators/compound-interest", principal="wrong").status_code, 422
            )
        exported = self.client.get("/agent/export").get_json()
        self.assertEqual(exported["memory"][0]["occurrences"], 2)
        self.assertNotIn("wrong", str(exported))
        self.post("/agent", op="correct", topic=exported["memory"][0]["topic"], evidence="Practice rates")
        self.assertIn(
            "Practice rates", self.post("/tutor/chat", message="Review my mistakes").get_json()["answer"]
        )
        self.post("/agent", op="forget")
        self.assertEqual(self.client.get("/agent/export").get_json()["memory"], [])
        self.assertFalse(self.rows("SELECT * FROM learner_activity"))

    def test_grant_and_duplicate(self):
        def command(number, message="buy 1 AAPL"):
            return self.post("/tutor/chat", message="delegate " + message, task_id=str(number) * 32)

        self.assertEqual(command(1).status_code, 403)
        self.post("/agent", op="grant", budget="200", count="3", minutes="3", category="Stock")
        self.assertEqual(command(2, "buy 2 AAPL").status_code, 403)
        self.assertIn("fill #1", command(3).get_json()["answer"])
        self.assertIn("fill #1", command(3).get_json()["result"]["answer"])
        self.assertEqual(command(4, "sell 1 AAPL").status_code, 403)
        self.post("/agent", op="revoke")
        self.assertEqual(command(5, "buy 0.001 AAPL").status_code, 403)
        self.assertEqual(len(self.rows("SELECT id FROM trades")), 1)
        self.assertEqual(len(self.rows("SELECT id FROM agent_runs WHERE status='denied'")), 4)

    def test_cancel_and_owner(self):
        self.model()
        key = "e" * 32
        with patch("finos.tutor._post_model") as provider:

            def interrupt(*args):
                self.assertEqual(self.post("/agent/run/" + key).get_json()["status"], "cancelled")
                return {"output_text": "Late response"}

            provider.side_effect = interrupt
            response = self.post("/tutor/chat", message="What is debt?", task_id=key)
            self.assertNotIn(b"Late response", response.data)
        self.assertEqual(self.client.get("/agent/run/" + key).get_json()["status"], "cancelled")
        self.post("/logout")
        self.register("another")
        self.assertEqual(self.client.get("/agent/run/" + key).status_code, 404)

    def test_budgets_and_untrusted_calls(self):
        self.model()
        self.assertEqual(classify("My portfolio risk"), "portfolio")
        with patch("finos.tutor._post_model") as provider:
            provider.side_effect = [
                {
                    "output": [
                        {
                            "type": "function_call",
                            "name": "review_fill",
                            "call_id": "x",
                            "arguments": '{"fill_id":1,"user_id":2}',
                        }
                    ]
                },
                {
                    "output_text": '{"answer":"OK","edits":[{}],"submit_index":0,"proposal":{"kind":"advance"}}'
                },
            ]
            response = self.post("/tutor/chat", message="Review my last trade", task_id="b" * 32).get_json()
            self.assertEqual(response["answer"], "OK")
            self.assertTrue({"submit_index", "proposal", "edits"}.isdisjoint(response))
            self.assertEqual(response["audit"]["tools"][0]["authorization"], "denied")
            self.assertIn("Unauthorized", provider.call_args.args[1]["input"][-1]["output"])
            self.app.config["AGENT_CONTEXT_BYTES"] = 4000
            self.assertEqual(self.post("/tutor/chat", message="a" * 3999).status_code, 503)
            self.assertEqual(provider.call_count, 2)

    def test_cancelled_grant_rolls_back_with_receipt(self):
        from finos import agent_runtime

        original = agent_runtime.status
        self.post("/agent", op="grant", budget="500", count="1", minutes="3", category="Stock")

        def refuse_completion(state, result=None):
            if state == "completed" and result:
                return False
            return original(state, result)

        with patch.object(agent_runtime, "status", side_effect=refuse_completion):
            self.assertEqual(
                self.post("/tutor/chat", message="delegate buy 1 AAPL", task_id="c" * 32).status_code, 403
            )
        self.assertFalse(self.rows("SELECT * FROM trades"))
        self.assertEqual(self.rows("SELECT remaining,operations FROM agent_grants"), [(50000, 1)])

    def test_legacy_key_upgrade_is_owner_bound_and_idempotent(self):
        from finos import create_app
        from finos.db import get_db
        from finos.vault import reveal

        with self.app.app_context():
            with get_db() as db:
                db.execute("UPDATE users SET tutor_key='legacy-private', key_protected=0")
        config = {"TESTING": True, "DATABASE": self.path}
        with create_app(config).app_context():
            owner = dict(get_db().execute("SELECT id, tutor_key, key_protected FROM users").fetchone())
            self.assertEqual(owner["key_protected"], 1)
            self.assertNotIn("legacy-private", owner["tutor_key"])
            self.assertEqual(reveal(owner), "legacy-private")
            self.assertIsNone(reveal({**owner, "id": owner["id"] + 1}))
        with create_app(config).app_context():
            self.assertEqual(
                get_db().execute("SELECT tutor_key FROM users").fetchone()[0], owner["tutor_key"]
            )

    def test_expiry_category_and_cancel_scope(self):
        from finos.db import get_db

        proposal = self.post("/tutor/chat", message="buy 1 AAPL at 10").get_json()["proposal"]
        self.post("/tutor/confirm", token=proposal["token"])

        def cancel(digit):
            return self.post("/tutor/chat", message="delegate cancel order 1", task_id=digit * 32)

        def grant(category, **flags):
            self.post("/agent", op="grant", category=category, count=2, budget=1000, minutes=2, **flags)

        grant("ETF", cancel="on")
        self.assertEqual(cancel("1").status_code, 403)
        grant("Stock")
        self.assertEqual(cancel("2").status_code, 403)
        grant("Stock", cancel="on")
        with self.app.app_context():
            with get_db() as db:
                db.execute("UPDATE agent_grants SET expires=0")
        self.assertEqual(cancel("3").status_code, 403)
        self.assertEqual(self.rows("SELECT status FROM spot_limits"), [("open",)])
        grant("Stock", cancel="on")
        self.assertEqual(cancel("4").status_code, 200)
        self.assertEqual(self.rows("SELECT status FROM spot_limits"), [("cancelled",)])
        self.assertEqual(self.rows("SELECT remaining,operations FROM agent_grants"), [(100000, 1)])

    def test_progressive_read_and_usage(self):
        self.model()
        self.post("/markets/AAPL", side="buy", units="1", **self.order("AAPL"))
        self.post("/markets/AAPL", side="sell", units="1", **self.order("AAPL"))
        requests = []

        def provider(endpoint, payload, headers, timeout):
            requests.append(json.loads(json.dumps(payload)))
            if len(requests) == 1:
                return {
                    "output": [
                        {
                            "type": "function_call",
                            "name": "review_fill",
                            "call_id": "older",
                            "arguments": '{"fill_id":1}',
                        }
                    ],
                    "usage": {"total_tokens": 37},
                }
            return {"output_text": "Compared both receipts.", "usage": {"total_tokens": 61}}

        with patch("finos.tutor._post_model", side_effect=provider):
            response = self.post(
                "/tutor/chat", message="Compare my last trade to fill 1", task_id="d" * 32
            ).get_json()
        self.assertEqual(response["audit"]["reported_tokens"], 98)
        self.assertEqual(response["audit"]["requests"], 2)
        initial = json.loads(requests[0]["input"])["context"]
        self.assertEqual(initial["evidence"]["last_fill"]["fill_id"], 2)
        result = json.loads(requests[1]["input"][-1]["output"])
        self.assertEqual(result["data"]["fill_id"], 1)
        self.assertNotIn("journal_plans", result["data"])
        self.assertNotIn("sk-private-example", json.dumps(requests))
        self.assertNotIn("Compare my last trade", str(self.rows("SELECT audit,result FROM agent_runs")))

    def test_step_chat(self):
        self.model()
        path = "/tutor/guide-chat"
        with patch(
            "finos.tutor._post_model",
            return_value={"output_text": "A limit caps your buy price."},
        ) as provider:
            fields = dict(
                guide="ticket",
                step=0,
                message="What is a limit?",
                page_text="private-form",
            )
            reply = self.post(path, **fields)
            self.assertEqual(reply.status_code, 200)
            payload = provider.call_args.args[1]
            self.assertNotIn("tools", payload)
            self.assertNotIn("private-form", payload["input"])
            self.assertIn("Choose side and order type", payload["input"])
            history = json.dumps([dict(role="tutor", text=reply.json["answer"])])
            self.post(path, guide="ticket", step=0, message="Why?", history=history)
            self.assertIn("caps your buy price", provider.call_args.args[1]["input"])
            self.assertEqual(
                self.post(path, guide="ticket", step=4, message="why").status_code, 400
            )
            self.assertNotIn(
                "proposal",
                self.post(path, guide="ticket", step=0, message="buy 1 AAPL").json,
            )
            self.assertFalse(self.rows("SELECT * FROM trades"))

    def test_offline_step_chat(self):
        with patch("finos.tutor.enabled", return_value=False):
            reply = self.post(
                "/tutor/guide-chat",
                guide="ticket",
                step=0,
                message="What is a stop-limit?",
            )
            self.assertEqual(reply.json["source"], "Guide notes")
            self.assertIn("stop-limit", reply.json["answer"])
