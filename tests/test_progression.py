"""Acceptance tests for progressive unlocking, migration, legacy exposure and tutor awareness."""

import json
import sqlite3
import unittest
from unittest.mock import patch

import tests.test_finos as base
from finos import progression, tutor
from finos.lessons import BY_SLUG


class ProgressionTests(unittest.TestCase):
    setUp, hidden, post, register, rows, order = (
        base.FinOSTest.__dict__[name]
        for name in ("setUp", "hidden", "post", "register", "rows", "order")
    )

    def raw_register(self, username="beginner"):
        self.assertEqual(self.client.get("/register").status_code, 200)
        response = self.post("/register", username=username, password="secure-dummy-pass")
        self.assertIn(b"simulated prices", response.data)
        return response

    def answer_lesson(self, slug, wrong=False):
        quiz = BY_SLUG[slug][8]
        if wrong:
            fields = {f"q{i}": str((q[2] + 1) % len(q[1])) for i, q in enumerate(quiz)}
        else:
            fields = {f"q{i}": str(q[2]) for i, q in enumerate(quiz)}
        return self.post(f"/learn/{slug}", **fields)

    def answer_capability(self, key, wrong=False, action="assessment", extra=None):
        items = progression.assessment_items(key)
        fields = {}
        for index, item in enumerate(items):
            answer = item["answer"]
            if wrong and item["essential"]:
                answer = (answer + 1) % len(item["options"])
            elif wrong:
                answer = (answer + 1) % len(item["options"])
            fields[f"q{index}"] = str(answer)
        if extra:
            fields.update(extra)
        return self.post(f"/learn/roadmap/{key}", action=action, **fields)

    def fetch(self, sql, params=()):
        connection = sqlite3.connect(self.path)
        try:
            return connection.execute(sql, params).fetchall()
        finally:
            connection.close()

    def unlock(self, key, unlock_lessons=True):
        item = progression.CAPABILITIES[key]
        if unlock_lessons:
            for slug in item["lessons"]:
                self.answer_lesson(slug)
        result = self.answer_capability(key)
        self.assertIn(b"Assessment passed", result.data, key)
        if item.get("exercise"):
            exercise = progression.EXERCISES[item["exercise"]]
            self.assertIn(
                b"Exercise passed",
                self.post(f"/learn/roadmap/{key}", action="exercise", answer=exercise["answer"]).data,
            )
        self.assertIn(b"unlocked", (result.data + self.client.get("/learn/roadmap").data).lower())
        return self.fetch(
            "SELECT capability, source FROM capability_grants WHERE capability=?", (key,)
        )

    def test_ac01_new_user_only_foundation_capabilities(self):
        self.raw_register("newbie")
        self.assertEqual(self.rows("SELECT capability FROM capability_grants"), [])
        page = self.client.get("/learn/roadmap")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Learning roadmap", page.data)
        self.assertIn(b"Stocks and company profiles", page.data)
        self.assertIn(b"Complete these to unlock this step", page.data)
        self.assertIn(b"Start lesson", page.data)
        self.assertEqual(self.client.get("/markets").status_code, 403)
        self.assertEqual(self.client.get("/portfolio").status_code, 200)

    def test_ac02_beginner_navigation_hides_advanced_tools(self):
        self.raw_register("navuser")
        page = self.client.get("/learn/").get_data(as_text=True)
        nav = page.split("<nav", 1)[1].split("</nav>", 1)[0]
        for path in ("/options", "/shorts", "/labs/", "/replay", "/charts", "/analytics"):
            self.assertNotIn(f'href="{path}"', nav)
        for label in ("Options", "Short selling", "Chart wall", "Analytics"):
            self.assertNotIn(label, nav)
        self.assertIn("/learn/roadmap", page)

    def test_market_filters_follow_asset_unlocks(self):
        self.raw_register("market_filters")
        self.unlock("market_basics")
        self.assertNotIn(b'value="Future"', self.client.get("/markets").data)
        self.unlock("stock_trading")
        self.assertIn(b"Assessment passed", self.answer_capability("futures").data)
        self.assertEqual(self.client.get("/markets/ES").status_code, 403)
        for path in ("/markets", "/markets?view=watchlist"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b'value="Stock"', response.data)
                self.assertNotIn(b'kind=Future', response.data)
                self.assertNotIn(b'value="Future"', response.data)
                self.assertNotIn(b'value="Crypto"', response.data)

        exercise = progression.EXERCISES["futures_scenario"]
        result = self.post("/learn/roadmap/futures", action="exercise", answer=exercise["answer"])
        self.assertIn(b"Exercise passed", result.data)
        self.assertEqual(self.client.get("/markets/ES").status_code, 200)
        for path in ("/markets", "/markets?view=watchlist"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b'kind=Future', response.data)
                self.assertIn(b'value="Future"', response.data)
                self.assertNotIn(b'value="Crypto"', response.data)

    def test_market_basics_shows_stock_profiles_before_trading(self):
        self.raw_register("market_beginner")
        self.unlock("market_basics")
        page = self.client.get("/markets?kind=Stock")
        self.assertIn(b'href="/markets/AAPL"', page.data)
        self.assertIn(b'View profile', page.data)
        self.assertIn(b'guided stock trading', page.data)
        self.assertNotIn(b'>Trade<span', page.data)
        ticket = self.client.get("/markets/AAPL")
        self.assertEqual(ticket.status_code, 200)
        self.assertIn(b'Stock trading is locked', ticket.data)
        self.assertNotIn(b'href="/markets/AAPL/depth"', ticket.data)
        watchlist = self.post("/watchlist/AAPL", action="add", view="watchlist")
        self.assertIn(b'href="/markets/AAPL"', watchlist.data)

    def test_stale_locked_market_filter_falls_back_to_all(self):
        self.raw_register("stale_filters")
        self.unlock("market_basics")
        self.unlock("stock_trading")
        self.post("/watchlist/AAPL", action="add")
        for path in ("/markets?kind=Future&q=AAPL", "/markets?view=watchlist&kind=Future&q=AAPL"):
            with self.subTest(path=path):
                page = self.client.get(path)
                self.assertIn(b'href="/markets/AAPL"', page.data)
                self.assertIn(b'<option value="" selected>All assets', page.data)
                self.assertNotIn(b'kind=Future', page.data)
                self.assertNotIn(b'value="Future"', page.data)

    def test_beginner_pages_only_link_to_unlocked_tools(self):
        self.raw_register("beginner_links")
        portfolio = self.client.get("/portfolio")
        self.assertNotIn(b'href="/orders"', portfolio.data)
        self.assertNotIn(b'href="/markets"', portfolio.data)
        self.assertIn(b'Unlock market basics', portfolio.data)
        self.assertNotIn(b'href="/learn/desk"', self.client.get("/learn/").data)
        self.unlock("market_basics")
        self.assertNotIn(b'href="/orders"', self.client.get("/markets/AAPL").data)
        self.assertIn(b'Browse markets', self.client.get("/portfolio").data)
        self.unlock("stock_trading")
        ticket = self.client.get("/markets/AAPL")
        self.assertIn(b'href="/orders"', ticket.data)
        self.assertNotIn(b'href="/shorts"', ticket.data)

    def test_ac03_direct_locked_routes_denied_with_education_step(self):
        self.raw_register("routeuser")
        for path in ("/options", "/shorts", "/labs/", "/replay", "/charts", "/analytics"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 403, path)
            if path == "/options":
                self.assertIn(b"not unlocked yet", response.data)
                self.assertIn(b"/learn/roadmap/derivatives", response.data)
        self.assertEqual(self.client.get("/api/instruments").status_code, 403)
        self.assertEqual(self.client.get("/agent").status_code, 200)

    def test_ac04_locked_api_and_form_actions_rejected(self):
        self.raw_register("actionuser")
        page = self.client.get("/register")
        # Markets ticket itself is locked at level 0; direct POST is also denied.
        response = self.post("/markets/AAPL", side="buy", units="1", order_id="a" * 32,
                             stage="0", csrf="placeholder")
        self.assertIn(response.status_code, (400, 403))
        self.assertIn(b"not unlocked yet", response.data)
        shorts = self.post("/shorts", action="short", symbol="AAPL", units="1")
        self.assertEqual(shorts.status_code, 403)
        self.assertIn(b"not unlocked yet", shorts.data)
        # Even after market discovery unlocks, trading stocks is still locked.
        self.answer_lesson("investment-basics")
        self.answer_capability("market_basics")
        self.assertEqual(self.client.get("/markets").status_code, 200)
        trade = self.post("/markets/AAPL", side="buy", units="1", order_id="b" * 32,
                          stage="0", confirm="1")
        self.assertEqual(trade.status_code, 403)
        self.assertIn(b"Guided stock paper trading is not unlocked yet", trade.data)
        self.assertEqual(self.rows("SELECT id FROM trades"), [])

    def test_ac05_ai_tool_cannot_execute_locked_action(self):
        self.raw_register("aikeeper")
        self.post("/settings", action="ai", tutor_key="sk-test-key")
        tool_call = {
            "output": [{
                "type": "function_call", "name": "finos_control", "call_id": "c1",
                "arguments": json.dumps({"operation": "command", "command": "buy 1 AAPL"}),
            }]
        }
        final = {"output_text": json.dumps({"answer": "That action is locked. Complete the lessons first."})}
        with patch("finos.tutor._post_model", side_effect=[tool_call, final]) as send:
            response = self.post("/tutor/chat", message="Please control and buy 1 AAPL", task_id="a" * 32)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.rows("SELECT id FROM trades"), [])
        self.assertFalse(self.rows("SELECT * FROM positions"))
        tool_messages = [m for m in send.call_args.args[1].get("input", []) if isinstance(m, dict) and m.get("type") == "function_call_output"]
        self.assertTrue(any("not unlocked yet" in str(m.get("output")) for m in tool_messages))
        # Direct typed action is also rejected without a proposal.
        reply = self.post("/tutor/chat", message="buy 1 AAPL").get_json()
        self.assertNotIn("proposal", reply)
        self.assertIn("not unlocked yet", reply["answer"])
        self.assertEqual(self.rows("SELECT id FROM trades"), [])

    def test_ac06_opening_lesson_without_completing_keeps_capability_locked(self):
        self.raw_register("lessonview")
        self.assertEqual(self.client.get("/learn/investment-basics").status_code, 200)
        self.assertEqual(self.client.get("/markets").status_code, 403)
        self.assertEqual(self.rows("SELECT capability FROM capability_grants"), [])
        self.answer_lesson("investment-basics", wrong=True)
        self.assertEqual(self.client.get("/markets").status_code, 403)

    def test_ac07_failed_assessment_keeps_capability_locked(self):
        self.raw_register("failassess")
        self.answer_lesson("investment-basics")
        response = self.answer_capability("market_basics", wrong=True)
        self.assertIn(b"Not passed", response.data)
        self.assertEqual(self.client.get("/markets").status_code, 403)
        self.assertEqual(self.rows("SELECT capability FROM capability_grants WHERE user_id=(SELECT id FROM users WHERE username='failassess')"), [])
        with self.app.app_context():
            attempts = progression.get_db().execute(
                "SELECT COUNT(*) FROM assessment_attempts WHERE capability='market_basics'"
            ).fetchone()[0]
        self.assertEqual(attempts, 1)

    def test_ac08_pass_all_prerequisites_unlocks_and_notifies(self):
        self.raw_register("unlocker")
        self.answer_lesson("investment-basics")
        response = self.answer_capability("market_basics")
        self.assertIn(b"Market discovery unlocked", response.data)
        self.assertEqual(self.client.get("/markets").status_code, 200)
        connection = sqlite3.connect(self.path)
        try:
            grant = connection.execute(
                "SELECT capability, source FROM capability_grants WHERE user_id=(SELECT id FROM users WHERE username='unlocker')"
            ).fetchall()
            events = connection.execute(
                "SELECT capability, event, detail FROM capability_events WHERE user_id=(SELECT id FROM users WHERE username='unlocker') AND event='unlocked'"
            ).fetchall()
        finally:
            connection.close()
        self.assertEqual(grant, [("market_basics", "assessment")])
        self.assertIn("Market discovery unlocked", events[0][2])

    def test_ac08b_stock_trading_requires_lessons_assessment_and_practice_trade(self):
        self.raw_register("traderprog")
        self.unlock("market_basics")
        item = progression.CAPABILITIES["stock_trading"]
        for slug in item["lessons"]:
            self.assertIn(b"Passed", self.answer_lesson(slug).data, slug)
        # Passing assessment alone is not enough: the guided practice trade is required.
        self.answer_capability("stock_trading")
        self.assertEqual(
            self.fetch("SELECT capability FROM capability_grants WHERE capability='stock_trading'"), []
        )
        self.post("/learn/roadmap/stock_trading", action="exercise", answer="90")
        self.assertEqual(
            self.fetch("SELECT capability, source FROM capability_grants WHERE capability='stock_trading'"),
            [("stock_trading", "assessment")],
        )
        self.assertEqual(self.client.get("/markets").status_code, 200)
        fields = self.order("AAPL")
        trade = self.post("/markets/AAPL", side="buy", units="1", **fields)
        self.assertEqual(trade.status_code, 200)
        self.assertIn(b"Buy filled", trade.data)

    def test_ac09_progress_persists_after_restart(self):
        self.raw_register("persist")
        self.unlock("market_basics")
        from finos import create_app

        app2 = create_app({"TESTING": True, "DATABASE": self.path, "SPOT_FEE_BPS": 0,
                           "SPOT_SCHEDULED_SETTLEMENT": False})
        client = app2.test_client()
        client.get("/login")
        with client.session_transaction() as session:
            csrf = session["csrf"]
        response = client.post("/login", data={"csrf": csrf, "username": "persist", "password": "secure-dummy-pass"},
                               follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(client.get("/markets").status_code, 200)
        self.assertIn(b"Stocks and company profiles", client.get("/learn/roadmap").data)

    def test_ac10_migration_preserves_records_and_derives_capabilities(self):
        self.raw_register("legacy")
        uid = self.rows("SELECT id FROM users WHERE username='legacy'")[0][0]
        connection = sqlite3.connect(self.path)
        try:
            with connection:
                connection.execute(
                    "INSERT INTO lesson_progress(user_id,slug,best,total,attempts) VALUES(?,?,?,?,1)",
                    (uid, "investment-basics", 3, 3),
                )
                connection.execute(
                    "INSERT INTO positions(user_id,symbol,units) VALUES(?,?,?)", (uid, "AAPL", 1000)
                )
                connection.execute(
                    "INSERT INTO option_positions(user_id,underlying,kind,strike,expiry_stage,contracts) "
                    "VALUES(?,?,?,?,?,?)", (uid, "AAPL", "call", 19000, 1, 1)
                )
                connection.execute("DELETE FROM capability_grants WHERE user_id=?", (uid,))
                connection.execute("DELETE FROM progression_state WHERE user_id=?", (uid,))
            before = connection.execute("SELECT cash FROM users WHERE id=?", (uid,)).fetchone()[0]
            position_before = connection.execute("SELECT symbol,units FROM positions WHERE user_id=?", (uid,)).fetchall()
            options_before = connection.execute("SELECT underlying,contracts FROM option_positions WHERE user_id=?", (uid,)).fetchall()
            progression.migrate_existing_users(connection)
            grants = dict(connection.execute(
                "SELECT capability, source FROM capability_grants WHERE user_id=?", (uid,)
            ).fetchall())
            after = connection.execute("SELECT cash FROM users WHERE id=?", (uid,)).fetchone()[0]
            self.assertEqual(connection.execute("SELECT symbol,units FROM positions WHERE user_id=?", (uid,)).fetchall(), position_before)
            self.assertEqual(connection.execute("SELECT underlying,contracts FROM option_positions WHERE user_id=?", (uid,)).fetchall(), options_before)
        finally:
            connection.close()
        self.assertEqual(before, after)
        self.assertEqual(grants.get("market_basics"), "migration")
        self.assertEqual(grants.get("derivatives"), "legacy_exposure")
        self.assertNotEqual(grants.get("derivatives"), "migration")
        # Re-running migration is idempotent.
        connection = sqlite3.connect(self.path)
        try:
            progression.migrate_existing_users(connection)
            count = connection.execute("SELECT COUNT(*) FROM capability_grants WHERE user_id=?", (uid,)).fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(count, len(grants))

    def test_ac11_legacy_holder_can_view_and_close_restricted_position_but_not_open_new(self):
        self.raw_register("legacyholder")
        uid = self.rows("SELECT id FROM users WHERE username='legacyholder'")[0][0]
        connection = sqlite3.connect(self.path)
        try:
            with connection:
                connection.execute(
                    "INSERT INTO short_positions(user_id,symbol,units,entry_price,collateral) VALUES(?,?,?,?,?)",
                    (uid, "AAPL", 1000, 19000, 19000),
                )
                connection.execute(
                    "INSERT OR IGNORE INTO capability_grants(user_id,capability,source) VALUES(?,?,?)",
                    (uid, "short_selling", "legacy_exposure"),
                )
                connection.execute("UPDATE users SET shorts_enabled=1 WHERE id=?", (uid,))
        finally:
            connection.close()
        self.assertEqual(self.client.get("/shorts").status_code, 200)
        opened = self.post("/shorts", action="short", symbol="AAPL", units="1")
        self.assertEqual(opened.status_code, 403)
        covered = self.post("/shorts", action="cover", symbol="AAPL", units="1")
        self.assertEqual(covered.status_code, 200)
        self.assertEqual(self.rows("SELECT units FROM short_positions"), [])
        # Existing options exposure: view and sell allowed; buying a new contract locked.
        connection = sqlite3.connect(self.path)
        try:
            with connection:
                connection.execute(
                    "INSERT INTO option_positions(user_id,underlying,kind,strike,expiry_stage,contracts) "
                    "VALUES(?,?,?,?,?,?)", (uid, "AAPL", "call", 19000, 1, 1)
                )
                connection.execute(
                    "INSERT OR IGNORE INTO capability_grants(user_id,capability,source) VALUES(?,?,?)",
                    (uid, "derivatives", "legacy_exposure"),
                )
        finally:
            connection.close()
        self.assertEqual(self.client.get("/options").status_code, 200)
        blocked = self.post("/options/trade", underlying="AAPL", kind="call", action="buy",
                            strike="19000", expiry="1", contracts="1")
        self.assertEqual(blocked.status_code, 403)
        closed = self.post("/options/trade", underlying="AAPL", kind="call", action="sell",
                           strike="19000", expiry="1", contracts="1")
        self.assertEqual(closed.status_code, 200)
        self.assertEqual(self.rows("SELECT contracts FROM option_positions"), [])

    def test_ac28_locked_guided_exercise_stays_isolated(self):
        self.raw_register("exerciseuser")
        before_cash = self.rows("SELECT cash FROM users")
        response = self.post("/learn/roadmap/stock_trading", action="exercise", answer="90")
        self.assertIn(b"Exercise passed", response.data)
        self.assertEqual(self.rows("SELECT cash FROM users"), before_cash)
        self.assertFalse(self.rows("SELECT id FROM trades"))
        self.assertFalse(self.rows("SELECT * FROM positions"))
        self.assertEqual(self.rows("SELECT capability FROM capability_grants"), [])
        self.assertEqual(self.rows("SELECT passed FROM practical_exercises"), [(1,)])

    def test_ac29_unlock_never_auto_grants_ai_execution_permission(self):
        self.raw_register("aidelegator")
        self.unlock("ai_delegation")
        uid = self.rows("SELECT id FROM users WHERE username='aidelegator'")[0][0]
        prefs = self.fetch("SELECT direct_control FROM agent_preferences WHERE user_id=?", (uid,))
        self.assertEqual(prefs, [(0,)])
        self.assertFalse(self.rows("SELECT * FROM agent_grants"))
        # Delegation still requires a separate informed authorization.
        denied = self.post("/tutor/chat", message="delegate buy 1 AAPL", task_id="f" * 32)
        self.assertEqual(denied.status_code, 403)
        self.assertFalse(self.rows("SELECT id FROM trades"))
        # Granting now is an explicit action and still bounded by limits.
        self.assertEqual(self.post("/agent", op="grant", budget="500", count="1", minutes="5", category="Stock").status_code, 200)
        self.assertEqual(len(self.rows("SELECT * FROM agent_grants")), 1)

    def test_unlocked_capability_enforced_at_server_after_progress(self):
        self.raw_register("serveruser")
        self.unlock("market_basics")
        self.assertEqual(self.client.get("/markets/AAPL").status_code, 200)
        # Order form hidden at level 1; historical/advanced assets remain hidden.
        ticket = self.client.get("/markets/AAPL")
        self.assertIn(b"Stock trading is locked.", ticket.data)
        self.assertNotIn(b'name="order_id"', ticket.data)
        self.assertEqual(self.client.get("/markets/BTC").status_code, 403)
        self.assertEqual(self.client.get("/options").status_code, 403)

    def test_placement_assessment_can_bypass_lessons_but_not_essential_risk_or_exercise(self):
        self.raw_register("placed")
        response = self.answer_capability("market_basics", action="placement")
        self.assertIn(b"Assessment passed", response.data)
        self.assertEqual(self.client.get("/markets").status_code, 200)
        # High-risk placement with a wrong essential answer does not unlock.
        blocked = self.answer_capability("derivatives", wrong=True, action="placement")
        self.assertIn(b"essential risk", blocked.data)
        self.assertEqual(self.client.get("/options").status_code, 403)
        # Correct placement still needs the required practical exercise.
        correct = self.answer_capability("derivatives", action="placement")
        self.assertIn(b"Assessment passed", correct.data)
        self.assertEqual(self.client.get("/options").status_code, 403)
        self.post("/learn/roadmap/derivatives", action="exercise", answer="600")
        self.assertEqual(self.client.get("/options").status_code, 200)


if __name__ == "__main__":
    unittest.main()
