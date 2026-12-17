from finos import tutor
from tests.test_finos import FinOSTest


class TutorKeyTest(FinOSTest):
    def save(self, **fields):
        return self.post("/settings", action="ai", **fields)

    def test_key_is_per_account_and_never_shown(self):
        self.register()
        self.save(tutor_key="sk-secret-1234", tutor_base_url="", tutor_model="")
        self.assertEqual(self.rows("SELECT tutor_key FROM users"), [("sk-secret-1234",)])
        page = self.client.get("/settings").get_data(as_text=True)
        self.assertIn("ending in 1234", page)
        self.assertNotIn("sk-secret-1234", page)
        self.assertIn("Ask", self.client.get("/learn/tutor").get_data(as_text=True))

    def test_other_account_does_not_see_it_and_remove_works(self):
        self.register()
        self.save(tutor_key="sk-secret-1234", tutor_base_url="", tutor_model="")
        self.post("/logout")
        self.register("second")
        self.assertEqual(self.rows("SELECT tutor_key FROM users WHERE username = 'second'"), [("",)])
        self.assertIn("Configure a model provider", self.post("/learn/tutor", question="What is a stock?").get_data(as_text=True))

    def test_bad_base_url_is_refused(self):
        self.register()
        self.save(tutor_key="k", tutor_base_url="http://example.com/v1", tutor_model="m")
        self.assertEqual(self.rows("SELECT tutor_key FROM users"), [("",)])
        self.assertIsNone(tutor.build("http://example.com/v1", "m", "k"))

    def test_chat_and_coach_hint(self):
        from unittest import mock
        self.register()
        self.save(tutor_key="k", tutor_base_url="", tutor_model="")
        self.save(tutor_key="", tutor_base_url="", tutor_model="", coach="1")
        with mock.patch.object(tutor, "explain", return_value="Diversify.") as ask:
            self.post("/markets/AAPL", side="buy", units="1", **self.order("AAPL"))
            self.assertEqual(self.post("/tutor/hint").get_json(), {"answer": "Diversify."})
            self.assertEqual(self.post("/tutor/hint").get_json(), {"answer": ""})      # one hint per trade
            reply = self.post("/tutor/chat", message="What is risk?", history="[]", page="/portfolio").get_json()
            self.assertEqual(reply, {"answer": "Diversify.", "steps": [], "actions": []})
            self.assertIn("conversation_so_far", ask.call_args[0][1])
        self.assertEqual(self.post("/tutor/chat", message="x" * 700).status_code, 400)
        page = self.client.get("/portfolio").get_data(as_text=True)
        self.assertIn("data-coach-open", page)

    def test_how_to_question_returns_only_real_steps(self):
        from unittest import mock
        self.register()
        self.save(tutor_key="k", tutor_base_url="", tutor_model="")
        reply = '```json\n{"answer":"Here is how.","steps":[{"target":1,"title":"Cash","text":"Your buying power."},{"target":99,"title":"x","text":"y"}]}\n```'
        with mock.patch.object(tutor, "explain", return_value=reply):
            data = self.post("/tutor/chat", message="How do I buy?", history="[]", page="/markets/AAPL",
                             targets='[{"i":0,"text":"Order ticket"},{"i":1,"text":"Cash"}]').get_json()
            self.assertEqual(data, {"answer": "Here is how.", "steps": [{"target": 1, "title": "Cash", "text": "Your buying power."}], "actions": []})
        with mock.patch.object(tutor, "explain", return_value="Plain text, not JSON."):
            self.assertEqual(self.post("/tutor/chat", message="Hi").get_json(), {"answer": "Plain text, not JSON.", "steps": [], "actions": []})

    def test_api_requests_get_complete_safe_account_and_page_context(self):
        import json
        from unittest import mock
        self.register()
        self.save(tutor_key="sk-secret-1234", tutor_base_url="", tutor_model="", coach="1")
        self.post("/markets/AAPL", side="buy", units="1", **self.order("AAPL"))
        with mock.patch.object(tutor, "explain", return_value="Context received.") as ask:
            reply = self.post(
                "/tutor/chat", message="How is my AAPL position doing?", page="/markets/AAPL",
                page_title="AAPL · FinOS", page_text="Buy AAPL synthetic price $190.00",
                history="[]", targets='[{"i":0,"text":"Order ticket"}]',
            )
            self.assertEqual(reply.status_code, 200)
            context = ask.call_args.args[1]
            self.assertEqual(context["page_context"]["instrument"]["symbol"], "AAPL")
            self.assertIn("recent_bars", context["page_context"]["instrument"])
            self.assertEqual(context["page_context"]["instrument"]["held_milliunits"], 1000)
            account = context["account"]["account"]
            self.assertEqual(account["portfolio"]["holdings"][0]["symbol"], "AAPL")
            self.assertEqual(account["portfolio"]["recent_fills"][0]["fee_cents"], 0)
            self.assertIn("learner", account)
            self.assertIn("learning", account)
            serialized = json.dumps(context)
            for secret in ("user_id", "password_hash", "sk-secret-1234", "tutor_key", "recovery_hash"):
                self.assertNotIn(secret, serialized)
            self.post("/tutor/hint")
            trade = ask.call_args.args[1]["trade"]
            self.assertEqual(trade["fee_cents"], 0)
            self.assertEqual(trade["gross_value_cents"], 19000)
            fill_reply = self.post("/fills/1")
            self.assertEqual(fill_reply.status_code, 200)
            fill_context = ask.call_args.args[1]
            self.assertEqual(fill_context["fee_cents"], 0)
            self.assertEqual(fill_context["fifo_lots"], [])
            self.assertIn("account", fill_context)

    def test_no_password_needed_blank_key_keeps_saved_one(self):
        self.register()
        self.save(tutor_key="sk-secret-1234", tutor_base_url="", tutor_model="", coach="1")
        self.save(tutor_key="", tutor_base_url="", tutor_model="")           # edit other fields: key stays
        self.assertEqual(self.rows("SELECT tutor_key, tutor_coach FROM users"), [("sk-secret-1234", 0)])
        self.post("/settings", action="ai_remove")
        self.assertEqual(self.rows("SELECT tutor_key, tutor_base_url FROM users"), [("", "")])

    def test_saved_key_not_sent_to_a_new_base_url(self):
        self.register()
        self.save(tutor_key="sk-secret-1234", tutor_base_url="https://api.example.com/v1", tutor_model="m")
        self.save(tutor_key="", tutor_base_url="https://api.example.com/v1", tutor_model="m2")
        self.assertEqual(self.rows("SELECT tutor_key FROM users"), [("sk-secret-1234",)])
        self.save(tutor_key="", tutor_base_url="http://127.0.0.1:1234/v1", tutor_model="m")
        self.assertEqual(self.rows("SELECT tutor_key FROM users"), [("",)])

    def test_local_server_gets_v1_and_failures_say_why(self):
        self.assertEqual(tutor.build("http://127.0.0.1:1234", "m", "")[0], "http://127.0.0.1:1234/v1/chat/completions")
        self.assertEqual(tutor.build("http://127.0.0.1:1234/v1", "m", "")[0], "http://127.0.0.1:1234/v1/chat/completions")
        with self.assertRaises(tutor.TutorUnavailable) as caught:
            from unittest import mock
            with mock.patch.object(tutor, "configuration", return_value=("http://127.0.0.1:9/v1/chat/completions", "m", "", True)):
                tutor.explain("t", {})
        self.assertIn("could not be reached", caught.exception.reason)


def test_tutor_prompt_is_finance_only_and_hardcoded():
    from finos import tutor
    assert "only discuss finance" in tutor.INSTRUCTIONS
    assert "I can only help with finance and using FinOS" in tutor.INSTRUCTIONS


def test_session_survives_restart_and_is_permanent(tmp_path):
    from finos import create_app
    db = str(tmp_path / "f.sqlite3")
    a = create_app({"TESTING": True, "DATABASE": db})
    b = create_app({"TESTING": True, "DATABASE": db, "SECRET_KEY": None})
    c = create_app({"TESTING": True, "DATABASE": db, "SECRET_KEY": None})
    assert b.config["SECRET_KEY"] == c.config["SECRET_KEY"]
    r = a.test_client().get("/login")
    assert "Max-Age" in r.headers.get("Set-Cookie", "") or "Expires" in r.headers.get("Set-Cookie", "")



class TutorContextTest(FinOSTest):
    def test_tutor_gets_app_guide_and_market_data(self):
        from unittest import mock
        self.register()
        self.post("/settings", action="ai", tutor_key="sk-secret-1234", tutor_base_url="", tutor_model="")
        seen = {}
        with mock.patch.object(tutor, "explain", side_effect=lambda task, ctx, j=False: seen.update(ctx) or "{}"):
            self.post("/tutor/chat", message="Should I buy AAPL? How do limit orders work?", page="/markets/AAPL")
        self.assertIn("paper-trading", seen["app_guide"]["about_finos"])
        self.assertEqual(seen["app_guide"]["current_page"]["page"], "Trade ticket")
        self.assertIn("limit", " ".join(m["text"] for m in seen["app_guide"]["best_matches_for_question"]).lower())
        self.assertIn("Options", seen["app_guide"]["everything_the_app_can_do"])
        stock = seen["market"]["instruments_asked_about"][0]
        self.assertEqual(stock["symbol"], "AAPL")
        self.assertEqual(len(stock["last_20_daily_closes_usd"]), 20)
        self.assertIn("rsi", stock["indicators"])
        self.assertTrue(seen["market"]["headlines"] is not None)


    def test_knowledge_search_finds_features_beyond_the_current_page(self):
        from finos import knowledge
        for question, needle in (("how do I back up my database", "backup"), ("what is the Monte Carlo lab", "monte"),
                                 ("how does the trading journal work", "journal"), ("what happens at a margin call", "margin")):
            hits = knowledge.search(question)
            self.assertTrue(hits and needle in " ".join(h["text"] + h["source"] for h in hits).lower(), question)

    def test_tutor_sees_the_learners_own_activity_and_the_instrument_list(self):
        from unittest import mock
        self.register()
        self.post("/markets/AAPL", side="buy", units="2", **self.order("AAPL"))
        self.post("/markets/AAPL", side="sell", units="1", **self.order("AAPL"))
        self.post("/settings", action="ai", tutor_key="sk-secret-1234", tutor_base_url="", tutor_model="")
        seen = {}
        with mock.patch.object(tutor, "explain", side_effect=lambda task, ctx, j=False: seen.update(ctx) or "{}"):
            self.post("/tutor/chat", message="Why did my last trade make money? Which stocks are tech?", page="/portfolio")
        mine = seen["my_activity"]
        self.assertEqual([t["side"] for t in mine["recent_trades"]], ["sell", "buy"])
        self.assertEqual(mine["holdings"][0]["symbol"], "AAPL")
        self.assertIn("realized_pnl_usd", mine)
        self.assertIn("First trade", mine["goals"])
        self.assertEqual(mine["goals"]["First trade"], "done")
        self.assertTrue(any(row[0] == "AAPL" for row in seen["all_instruments_symbol_type_sector_price_change_pct"]))

    def test_search_copes_with_paraphrases(self):
        from finos import knowledge
        for question, needle in (("how can I limit my losses automatically", "stop"), ("what is diversification", "diversif"),
                                 ("how do I add more money to my account", "deposit"), ("can I borrow shares to bet on a fall", "short")):
            hits = knowledge.search(question)
            self.assertTrue(hits and needle in " ".join(h["text"] + h["source"] for h in hits).lower(), question)

    def test_concepts_and_clear_key_only(self):
        from finos import knowledge
        self.assertTrue(any("Hedging" in h["source"] for h in knowledge.search("what does hedging mean")))
        self.assertTrue(any("Dividend" in h["source"] for h in knowledge.search("how do dividends work")))
        self.register()
        self.post("/settings", action="ai", tutor_key="sk-secret-1234", tutor_base_url="http://127.0.0.1:11434/v1", tutor_model="llama3")
        self.post("/settings", action="ai_clear_key")
        self.assertEqual(self.rows("SELECT tutor_key, tutor_base_url, tutor_model FROM users"), [("", "http://127.0.0.1:11434/v1", "llama3")])

    def test_action_buttons_are_validated_navigation(self):
        from unittest import mock
        self.register()
        self.post("/settings", action="ai", tutor_key="sk-secret-1234", tutor_base_url="", tutor_model="")
        reply = '{"answer":"Try options.","steps":[],"actions":[{"go":"options","label":"Open Options"},{"go":"//evil.example","label":"x"},{"go":"ticket:NOPE","label":"y"}]}'
        with mock.patch.object(tutor, "explain", return_value=reply):
            data = self.post("/tutor/chat", message="Tell me about AAPL", page="/portfolio").get_json()
        urls = [a["url"] for a in data["actions"]]
        self.assertIn("/options", urls)
        self.assertIn("/markets/AAPL", urls)
        self.assertTrue(all(u.startswith("/") and not u.startswith("//") for u in urls))
        self.assertEqual(len(urls), 2)
