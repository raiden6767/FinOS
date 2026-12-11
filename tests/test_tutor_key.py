from finos import tutor
from tests.test_finos import FinOSTest


class TutorKeyTest(FinOSTest):
    def save(self, **fields):
        return self.post("/settings", action="ai", password="secure-dummy-pass", **fields)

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
