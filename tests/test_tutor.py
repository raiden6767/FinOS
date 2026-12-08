import io
import json
import os
import unittest
from unittest.mock import patch

from finos import create_app, tutor
import tests.test_finos as base


class TutorTest(unittest.TestCase):
    setUp, hidden, post, register, order = (
        base.FinOSTest.__dict__[name] for name in ("setUp", "hidden", "post", "register", "order")
    )

    def test_optional_configuration_and_explicit_requests(self):
        self.register()
        path = "/learn/tutor"
        with patch.dict(os.environ, {"FINOS_OPENAI_API_KEY": ""}):
            self.assertIn(b"The AI tutor is off", self.client.get(path).data)
            self.assertEqual(self.post(path, question="What is a limit order?").status_code, 503)
        with patch.dict(os.environ, {"FINOS_OPENAI_API_KEY": "test-key"}), patch(
            "finos.tutor.explain", return_value="A limit order controls price. <b>Example</b>."
        ) as explain:
            self.assertIn(b'value="orders" selected', self.client.get(path + "?lesson=orders").data)
            self.assertEqual(self.post(path, question=" " * 3).status_code, 400)
            explain.assert_not_called()
            response = self.post(path, lesson="orders", question="What is a limit order?")
            self.assertEqual(response.status_code, 200)
            self.assertIn(b"&lt;b&gt;Example&lt;/b&gt;", response.data)
            self.assertEqual(explain.call_args.args[1]["question"], "What is a limit order?")
            self.assertNotIn(b"test-key", response.data)

    def test_challenge_explanation_uses_calculated_results_and_preserves_them_on_failure(self):
        self.register()
        path = "/learn/portfolio-challenge"
        fields = dict(goal="near-term", stocks="20", bonds="40", cash="40")
        with patch.dict(os.environ, {"FINOS_OPENAI_API_KEY": "test-key"}), patch(
            "finos.tutor.explain", return_value="Stocks drove the loss."
        ) as explain:
            self.assertIn(b"Explain with AI", self.post(path, **fields).data)
            explain.assert_not_called()
            response = self.post(path, **fields, action="ai-explain", ending_cents="999")
            self.assertIn(b"Stocks drove the loss.", response.data)
            context = explain.call_args.args[1]
            self.assertEqual(context["ending_cents"], 930_000)
            self.assertEqual(context["benchmark_ending_cents"], 830_000)
            explain.side_effect = tutor.TutorUnavailable
            response = self.post(path, **fields, action="ai-explain")
            self.assertEqual(response.status_code, 503)
            self.assertIn(b"$9,300.00", response.data)

    def test_receipt_explanation_is_scoped_to_its_owner(self):
        self.app = create_app({"TESTING": True, "DATABASE": self.path})
        self.client = self.app.test_client()
        self.register("first")
        self.post("/markets/AAPL", side="buy", units="1", **self.order("AAPL"))
        path = "/fills/1"
        with patch.dict(os.environ, {"FINOS_OPENAI_API_KEY": "test-key"}), patch(
            "finos.tutor.explain", return_value="Your fee was 19 cents."
        ) as explain:
            self.assertIn(b"Explain with AI", self.client.get(path).data)
            explain.assert_not_called()
            self.assertIn(b"Your fee was 19 cents.", self.post(path).data)
            self.assertEqual(explain.call_args.args[1]["fee_cents"], 19)
            self.assertNotIn("user_id", explain.call_args.args[1])
            self.client = self.app.test_client()
            self.register("second")
            self.assertEqual(self.post(path).status_code, 404)
            explain.assert_called_once()

    def test_responses_api_request_and_output(self):
        body = {"output": [{"type": "message", "role": "assistant", "content": [
            {"type": "output_text", "text": "Explain the fee."}
        ]}]}
        with patch.dict(os.environ, {"FINOS_OPENAI_API_KEY": "test-key", "FINOS_OPENAI_MODEL": "test-model"}), patch(
            "finos.tutor.build_opener"
        ) as opener:
            send = opener.return_value.open
            send.return_value = io.BytesIO(json.dumps(body).encode())
            self.assertEqual(tutor.explain("Explain", {"fee_cents": 19}), "Explain the fee.")
            request = send.call_args.args[0]
            self.assertEqual(request.full_url, tutor.ENDPOINT)
            self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
            payload = json.loads(request.data)
            self.assertEqual(payload["model"], "test-model")
            self.assertFalse(payload["store"])
            self.assertNotIn("test-key", payload["input"])
            send.side_effect = TimeoutError
            with self.assertRaises(tutor.TutorUnavailable):
                tutor.explain("Explain", {})

    def test_hosted_compatible_request_uses_the_provider_key(self):
        body = {"choices": [{"message": {"content": "Compare your allocation with the benchmark."}}]}
        with patch.dict(os.environ, {
            "FINOS_TUTOR_BASE_URL": "https://provider.example/api/v1/",
            "FINOS_TUTOR_MODEL": "provider/model",
            "FINOS_TUTOR_API_KEY": "provider-key",
            "FINOS_OPENAI_API_KEY": "legacy-key",
        }), patch("finos.tutor.build_opener") as opener:
            send = opener.return_value.open
            send.return_value = io.BytesIO(json.dumps(body).encode())
            self.assertEqual(tutor.explain("Explain", {}), body["choices"][0]["message"]["content"])
            request = send.call_args.args[0]
            self.assertEqual(request.full_url, "https://provider.example/api/v1/chat/completions")
            self.assertEqual(request.get_header("Authorization"), "Bearer provider-key")
            payload = json.loads(request.data)
            self.assertEqual(payload["model"], "provider/model")
            self.assertEqual([message["role"] for message in payload["messages"]], ["system", "user"])
            self.assertFalse(payload["stream"])

    def test_local_model_works_keyless_with_legacy_key_present(self):
        body = {"choices": [{"message": {"content": "A market order seeks immediate execution."}}]}
        self.register()
        with patch.dict(os.environ, {
            "FINOS_TUTOR_BASE_URL": "http://127.0.0.1:11434/v1",
            "FINOS_TUTOR_MODEL": "llama3.2",
            "FINOS_TUTOR_API_KEY": "",
            "FINOS_OPENAI_API_KEY": "legacy-key",
        }), patch("finos.tutor.build_opener") as opener:
            send = opener.return_value.open
            send.return_value = io.BytesIO(json.dumps(body).encode())
            response = self.post("/learn/tutor", question="What is a market order?")
            self.assertEqual(response.status_code, 200)
            self.assertIn(b"seeks immediate execution", response.data)
            request = send.call_args.args[0]
            self.assertEqual(request.full_url, "http://127.0.0.1:11434/v1/chat/completions")
            self.assertIsNone(request.get_header("Authorization"))
            self.assertNotIn(b"legacy-key", request.data)

    def test_invalid_compatible_configuration_stays_disabled(self):
        with patch.dict(os.environ, {"FINOS_TUTOR_MODEL": "some-model", "FINOS_OPENAI_API_KEY": "legacy"}):
            for base_url in (
                "http://remote.example/v1",
                "https://user:key@remote.example/v1",
                "https://remote.example/v1?key=abc",
                "file:///tmp/model",
            ):
                with self.subTest(base_url=base_url), patch.dict(os.environ, {"FINOS_TUTOR_BASE_URL": base_url}):
                    self.assertFalse(tutor.enabled())
                    with self.assertRaises(tutor.TutorUnavailable):
                        tutor.explain("Explain", {})
            with patch.dict(os.environ, {
                "FINOS_TUTOR_BASE_URL": "http://localhost:11434/v1",
                "FINOS_TUTOR_MODEL": "",
            }):
                self.assertFalse(tutor.enabled())
