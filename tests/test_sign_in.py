import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

from finos import create_app
from finos.db import get_db
from finos.sign_in import ACCOUNT_LIMIT, CLIENT_LIMIT, PAIR_LIMIT, WINDOW_SECONDS, reserve_attempt


class SignInThrottleTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config = {"TESTING": True, "DATABASE": Path(temp.name) / "test.sqlite3"}
        self.app = create_app(self.config)

    def post(self, client, url, address="192.0.2.3", **fields):
        client.get(url)
        with client.session_transaction() as session:
            fields["csrf"] = session["csrf"]
        return client.post(url, data=fields, environ_overrides={"REMOTE_ADDR": address})

    def test_http_limit_precedes_hash_and_expires_across_restart(self):
        client = self.app.test_client()
        identify = dict(username="case_user", password="right-password")
        self.assertEqual(self.post(client, "/register", **identify).status_code, 303)
        client = self.app.test_client()
        with patch("finos.sign_in.time", return_value=100):
            for _ in range(PAIR_LIMIT):
                failed = self.post(client, "/login", username=" CASE_USER ", password="wrong")
                self.assertEqual(failed.status_code, 401)
            with patch("finos.check_password_hash") as check:
                blocked = self.post(client, "/login", **identify)
                self.assertEqual(blocked.status_code, 429)
                self.assertEqual(blocked.headers["Retry-After"], str(WINDOW_SECONDS))
                check.assert_not_called()
        restarted = create_app(self.config).test_client()
        with patch("finos.sign_in.time", return_value=101):
            self.assertEqual(self.post(restarted, "/login", **identify).status_code, 429)
            self.assertEqual(self.post(restarted, "/login", address="192.0.2.4", **identify).status_code, 303)
        with patch("finos.sign_in.time", return_value=100 + WINDOW_SECONDS):
            self.assertEqual(self.post(restarted, "/login", **identify).status_code, 303)

    def test_client_and_account_budgets(self):
        with self.app.app_context(), patch("finos.sign_in.time", return_value=100):
            connection = get_db()
            for count in range(CLIENT_LIMIT):
                self.assertEqual(reserve_attempt(connection, f"user{count}", "192.0.2.3"), 0)
            self.assertEqual(reserve_attempt(connection, "different_user", "192.0.2.3"), WINDOW_SECONDS)
            for count in range(ACCOUNT_LIMIT):
                self.assertEqual(reserve_attempt(connection, "shared_user", f"198.51.100.{count}"), 0)
            self.assertEqual(reserve_attempt(connection, "shared_user", "198.51.100.200"), WINDOW_SECONDS)

    def test_atomic_reservation_under_concurrent_requests(self):
        barrier = Barrier(PAIR_LIMIT + 2)

        def reserve():
            with self.app.app_context():
                barrier.wait(timeout=5)
                return reserve_attempt(get_db(), "concurrent_user", "192.0.2.3")

        with patch("finos.sign_in.time", return_value=100), ThreadPoolExecutor(max_workers=PAIR_LIMIT + 2) as pool:
            results = list(pool.map(lambda _: reserve(), range(PAIR_LIMIT + 2)))
        self.assertEqual(results.count(0), PAIR_LIMIT)
        self.assertEqual(results.count(WINDOW_SECONDS), 2)
