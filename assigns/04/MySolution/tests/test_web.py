import importlib.util
import unittest


FLASK_AVAILABLE = importlib.util.find_spec("flask") is not None


@unittest.skipUnless(FLASK_AVAILABLE, "Flask dependency is not installed")
class WebTests(unittest.TestCase):
    def setUp(self):
        from app import create_app

        self.app = create_app()
        self.client = self.app.test_client()

    def test_initial_page_and_required_control_order(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertLess(body.index('value="lint"'), body.index('value="interpret"'))
        self.assertLess(body.index('value="interpret"'), body.index('value="typecheck"'))
        self.assertLess(body.index('value="typecheck"'), body.index('value="compile"'))
        self.assertLess(body.index('value="compile"'), body.index('value="execute"'))
        self.assertIn("Execute is disabled", body)

    def test_canned_source_and_literal_output(self):
        response = self.client.post("/", data={"command": "load", "source_choice": "factorial"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("revision 1", response.get_data(as_text=True))
        from app.controller import Controller

        source = Controller.CANNED_SOURCES["factorial"][1]
        # The canned expression is returned in the page and must be applied
        # unchanged before an action can run.
        response = self.client.post(
            "/",
            data={
                "command": "apply",
                "source_name": "Factorial",
                "source_text": source,
            },
        )
        response = self.client.post(
            "/",
            data={
                "command": "operation",
                "operation": "interpret",
                "source_name": "Factorial",
                "source_text": source,
            },
        )
        self.assertIn("D0Vint(arg1=120)", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
