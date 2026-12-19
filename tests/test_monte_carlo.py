import json
import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from finos import create_app
from finos.db import get_db
from finos.monte_carlo import DEFAULTS, simulate


class MonteCarloTest(unittest.TestCase):
    def test_zero_volatility_matches_known_compounding(self):
        result = simulate(Decimal(1000), Decimal(10), Decimal(0), 12, 100, 42)
        self.assertEqual(result["rows"][-1], dict(date="Month 12", low=110000, close=110000, high=110000))
        self.assertEqual(result["loss_count"], 0)
        result = simulate(Decimal(1000), Decimal(-10), Decimal(0), 12, 100, 42)
        self.assertEqual(result["rows"][-1]["close"], 90000)
        self.assertEqual(result["loss_count"], 100)

    def test_same_seed_repeats_and_percentiles_are_ordered(self):
        args = (Decimal(1000), Decimal(6), Decimal(20), 24, 100)
        result = simulate(*args, 42)
        self.assertEqual(result, simulate(*args, 42))
        self.assertNotEqual(result["rows"][-1], simulate(*args, 43)["rows"][-1])
        self.assertTrue(all(0 <= row["low"] <= row["close"] <= row["high"] for row in result["rows"]))
        self.assertEqual(len(result["rows"]), 25)

    def test_saved_simulation_flow_permissions_and_validation(self):
        with TemporaryDirectory() as directory:
            app = create_app({"TESTING": True, "DATABASE": Path(directory) / "test.sqlite3"})

            def client_for(name):
                client = app.test_client()
                client.get("/register")
                with client.session_transaction() as session:
                    csrf = session["csrf"]
                client.post("/register", data=dict(username=name, password="simulation-password", csrf=csrf))
                from tests.test_finos import seed_capabilities
                seed_capabilities(app.config["DATABASE"], name, direct_control=0)
                return client

            client = client_for("sim_owner")
            self.assertEqual(client.get("/labs/monte-carlo").status_code, 200)
            with client.session_transaction() as session:
                csrf = session["csrf"]
            url = "/labs/monte-carlo"
            bad = client.post(url, data=dict(DEFAULTS, paths="1001", csrf=csrf))
            self.assertEqual(bad.status_code, 422)
            self.assertIn(b"Simulation paths must be between", bad.data)
            submitted = client.post(url, data=dict(DEFAULTS, csrf=csrf))
            self.assertEqual(submitted.status_code, 303)
            report = client.get(submitted.location)
            self.assertIn(b"data-percentile-chart", report.data)
            self.assertIn(b"10th percentile", report.data)
            self.assertIn(b"Recent simulations", client.get(url).data)
            self.assertEqual(client_for("sim_other").get(submitted.location).status_code, 404)
            with app.app_context():
                connection = get_db()
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM monte_carlo_runs").fetchone()[0], 1)
                saved = json.loads(connection.execute("SELECT result FROM monte_carlo_runs").fetchone()[0])
                self.assertEqual(saved["version"], "gbm-monthly-v1")
                self.assertTrue(all(row[0] == 1_000_000 for row in connection.execute("SELECT cash FROM users")))
