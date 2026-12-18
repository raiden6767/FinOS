"""Exercise the opt-in provider script against an isolated HTTP server in CI."""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from unittest import TestCase
from unittest.mock import patch

from scripts.live_lessons import run
from tests.test_chat_lessons import sample


class LessonProvider(TestCase):
    def test_regression_runner(self):
        received = []

        class Provider(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                payload = json.loads(
                    self.rfile.read(int(self.headers["Content-Length"]))
                )
                received.append(payload)
                content = json.dumps(payload["messages"])
                message = {"role": "assistant", "content": "The return is 8%."}
                if "connection_ping" in content:
                    if payload["messages"][-1]["role"] == "tool":
                        message["content"] = "connected"
                    else:
                        message.update(
                            content=None,
                            tool_calls=[
                                dict(
                                    id="first",
                                    type="function",
                                    function=dict(
                                        name="connection_ping", arguments="{}"
                                    ),
                                )
                            ],
                        )
                elif "Return JSON" in content and "ready" in content:
                    message["content"] = '{"ready":true}'
                elif "interactive finance lesson" in content:
                    message["content"] = sample()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(
                    json.dumps(
                        {
                            "choices": [
                                {
                                    "message": message,
                                    "finish_reason": "tool_calls"
                                    if "tool_calls" in message
                                    else "stop",
                                }
                            ]
                        }
                    ).encode()
                )

        with ThreadingHTTPServer(("127.0.0.1", 0), Provider) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                with patch.dict(
                    os.environ,
                    FINOS_TUTOR_BASE_URL=f"http://127.0.0.1:{server.server_port}/v1",
                    FINOS_TUTOR_API_KEY="",
                    FINOS_TUTOR_MODEL="local-test",
                ):
                    run()
                self.assertEqual(len(received), 6)
            finally:
                server.shutdown()
                worker.join()
