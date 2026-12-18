"""Contract tests with synthetic credentials and a captured HTTP transport."""

import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from flask import jsonify

from finos import tutor
from tests import test_finos as base

HOST = "https://api.deepseek.com"
MODEL = "deepseek-v4-flash"
KEY = "sk-test-fixture-only"


def response(content=None, **fields):
    message = {"content": content, **fields}
    return io.BytesIO(
        json.dumps(
            {"model": "deepseek-flash", "choices": [{"message": message}]}
        ).encode()
    )


def failure(status, text="Authorization: Bearer " + KEY + " private holdings"):
    return HTTPError(HOST, status, text, {}, io.BytesIO(text.encode()))


def tool(cid, args="{}", name="connection_ping"):
    return response(
        reasoning_content="internal reasoning " + cid,
        tool_calls=[
            {
                "type": "function",
                "id": cid,
                "function": {"name": name, "arguments": args},
            }
        ],
    )


class ProviderTest(unittest.TestCase):
    post, register = base.FinOSTest.post, base.FinOSTest.register

    def setUp(self):
        base.FinOSTest.setUp(self)
        self.register()
        self.post(
            "/settings",
            action="ai",
            tutor_base_url=HOST,
            tutor_key=KEY,
            tutor_model=MODEL,
        )
        self.send = self.enterContext(
            patch.object(tutor, "build_opener")
        ).return_value.open

    def ask(self, **extra):
        return self.post("/tutor/chat", message="What is portfolio risk?", **extra)

    def request(self, i=0):
        return self.send.call_args_list[i].args[0]

    def test_lesson_thinking_fallback(self):
        from tests.test_chat_lessons import sample

        self.send.side_effect = [
            failure(400, "unsupported thinking"),
            response(sample()),
        ]
        result = self.post("/tutor/chat", message="Teach me currency carry trades")
        self.assertTrue(result.json["lesson_card"]["generated"])
        first, second = (json.loads(self.request(i).data) for i in range(2))
        self.assertEqual(first.pop("thinking"), {"type": "disabled"})
        self.assertEqual(first, second)

    def test_legacy_tuple(self):
        with patch(
            "finos.coach.ask", side_effect=lambda *_: (jsonify(error="No credits"), 402)
        ):
            reply = self.ask()
            self.assertEqual(reply.status_code, 402)
            self.assertEqual(reply.json, {"error": "No credits"})

    def test_minimal_request(self):
        self.send.return_value = response('{"answer":"Risk explained."}')
        with patch("finos.orchestrator.investigate", side_effect=AssertionError):
            reply = self.ask(
                page="/replay/123", page_text="private holdings", targets="private"
            )
        self.assertEqual(reply.json["answer"], "Risk explained.")
        req = self.request()
        self.assertEqual(req.full_url, HOST + "/chat/completions")
        self.assertEqual(req.get_header("Authorization"), "Bearer " + KEY)
        body = json.loads(req.data)
        self.assertEqual(body["model"], MODEL)
        self.assertEqual(body["response_format"], {"type": "json_object"})
        self.assertNotIn("tools", body)
        context = json.loads(body["messages"][1]["content"])["context"]
        self.assertEqual(set(context), {"intent", "learner_message", "permission"})
        for token in (KEY, "private holdings", "replay/123"):
            self.assertNotIn(token.encode(), req.data)
        for suffix in ("", "/v1", "/v1/chat/completions/"):
            url = tutor.build(HOST + suffix, "", KEY)[0]
            self.assertEqual(url.count("/chat/completions"), 1)

    def test_transient_recovery(self):
        self.send.side_effect = [failure(503), response('{"answer":"Recovered"}')]
        self.assertEqual(self.ask().json["answer"], "Recovered")
        self.assertEqual(self.send.call_count, 2)

    def test_provider_errors(self):
        for status in (400, 401, 402, 403, 404, 429, 500, 502, 503, 504):
            with self.subTest(status=status):
                self.send.side_effect = failure(status)
                reply = self.ask()
                self.assertEqual(reply.status_code, status)
                self.assertIn(tutor.HTTP_ERRORS[status], reply.json["error"])
                for token in (KEY, "Authorization", "private holdings"):
                    self.assertNotIn(token.encode(), reply.data)
        self.send.side_effect = failure(400, "model does not exist")
        self.assertIn("model", self.ask().json["error"])
        self.send.side_effect = failure(400, "maximum context length exceeded")
        self.assertIn("Context", self.ask().json["error"])

    def test_missing_key(self):
        self.post("/settings", action="ai_clear_key")
        self.assertEqual(self.ask().status_code, 401)
        self.send.assert_not_called()

    def test_network_and_invalid_responses(self):
        for item, status in (
            (TimeoutError(), 504),
            (URLError(TimeoutError()), 504),
            (URLError(KEY), 502),
            (io.BytesIO(b"{"), 502),
            (response(""), 502),
            (response("{bad"), 502),
            (response('{"answer":null}'), 502),
            (response(reasoning_content=KEY), 502),
            (tool("foo"), 502),
        ):
            self.send.side_effect = [item]
            reply = self.ask()
            self.assertEqual(reply.status_code, status)
            self.assertNotIn(KEY.encode(), reply.data)
            self.assertNotIn("answer", reply.json)

    def test_round_trip(self):
        self.send.side_effect = [
            tool("a"),
            tool("b", '{"index":2}'),
            response("Done " + KEY),
        ]
        with patch.object(
            tutor, "configuration", return_value=tutor.build(HOST, MODEL, KEY)
        ):
            answer = tutor.explain(
                "test",
                {},
                True,
                lambda n, args: {"ok": True},
                [{"name": "connection_ping"}],
            )
        self.assertNotIn(KEY, answer)
        self.assertNotIn("reasoning", answer)
        body = json.loads(self.request(2).data)
        self.assertNotIn("response_format", body)
        self.assertNotIn("tool_choice", body)
        for i, cid in enumerate(("a", "b")):
            assistant, result = body["messages"][2 + i * 2 : 4 + i * 2]
            self.assertEqual(
                assistant["reasoning_content"], "internal reasoning " + cid
            )
            self.assertEqual(result["tool_call_id"], cid)

    def test_capability_check(self):
        self.send.side_effect = [
            response('{"ready":true}'),
            tool("probe"),
            response("connected"),
        ]
        page = self.post("/settings", action="ai_check")
        self.assertIn(b"tool round trip verified", page.data)
        self.assertIn(b"Provider reported deepseek-flash", page.data)
        self.assertIn(b"Reasoning field observed", page.data)
        self.assertEqual(tutor.build(HOST, "", KEY)[1], "deepseek-flash")
        for i in range(3):
            data = self.request(i).data
            self.assertNotIn(KEY.encode(), data)
            self.assertNotIn(b"portfolio", data)

    def test_optional_json_and_reasoning_errors(self):
        self.send.side_effect = [
            failure(400, "response_format unsupported"),
            response("OK"),
        ]
        self.assertEqual(self.ask().json["answer"], "OK")
        self.assertNotIn("response_format", json.loads(self.request(1).data))
        self.send.side_effect = [
            failure(400, "reasoning_content missing on tool calls")
        ]
        reply = self.post("/tutor/chat", message="Review my last trade")
        self.assertEqual(reply.status_code, 400)
        self.assertIn("reasoning", reply.json["error"])

    def test_deepseek_dock_with_tool(self):
        self.send.side_effect = [
            tool("scope", '{"mode":"synthetic"}', "trade_summary"),
            response(
                '{"answer":"No trades yet."}', reasoning_content="private thought"
            ),
        ]
        reply = self.post(
            "/tutor/chat", message="Review my performance", task_id="1" * 32
        )
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json["audit"]["tools"][0]["name"], "trade_summary")
        self.assertNotIn(b"private thought", reply.data)
        self.assertNotIn(b"internal reasoning", reply.data)
        self.assertIn(b"reasoning_content", self.request(1).data)
        self.assertNotIn(b"reasoning_content", self.request(0).data)

    def test_truncation_and_invalid_calls(self):
        cut = io.BytesIO(
            b'{"choices":[{"finish_reason":"length","message":{"content":"partial"}}]}'
        )
        self.send.side_effect = [cut, tool("broken", "{", "review_fill")]
        self.assertEqual(self.ask().status_code, 502)
        with patch("finos.agent_runtime.invoke") as invoke:
            reply = self.post("/tutor/chat", message="Review my last trade")
            self.assertEqual(reply.status_code, 502)
            invoke.assert_not_called()

    def test_provider_error_on_lesson_and_settings(self):
        self.send.side_effect = [failure(402), failure(401)]
        lesson = self.post("/learn/tutor", question="What is a bond?")
        self.assertEqual(lesson.status_code, 402)
        self.assertIn(b"Insufficient API credits", lesson.data)
        settings = self.post("/settings", action="ai_check")
        self.assertIn(b"Authentication failed", settings.data)
        for page in (lesson, settings):
            self.assertNotIn(KEY.encode(), page.data)
            self.assertNotIn(b"private holdings", page.data)

    def test_guard_secrets_and_logs(self):
        self.send.side_effect = [
            failure(401),
            response(json.dumps({"answer": "Bearer " + KEY})),
        ]
        with self.assertNoLogs(self.app.logger, level="WARNING"):
            self.ask()
            reply = self.post(
                "/tutor/chat", message="Explain ETF risk. API key: " + KEY
            )
        self.assertNotIn(KEY.encode(), self.request(1).data)
        self.assertNotIn(KEY.encode(), reply.data)
        self.assertIn("[redacted]", reply.json["answer"])
