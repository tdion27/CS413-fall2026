import importlib.util
import unittest


FLASK_AVAILABLE = importlib.util.find_spec("flask") is not None


@unittest.skipUnless(FLASK_AVAILABLE, "Flask dependency is not installed")
class ControllerTests(unittest.TestCase):
    def setUp(self):
        from flask import Flask

        from app.controller import Controller
        from model import ApplicationModel

        self.app = Flask(__name__)
        self.model = ApplicationModel()
        self.backend = RecordingBackend()
        self.controller = Controller(self.model, self.backend)

    def test_controller_dispatches_to_substituted_backend(self):
        from flask import request

        self.model.choose_source("manual", "D0Eint(1)")
        with self.app.test_request_context(
            "/", method="POST", data={"command": "operation", "operation": "lint", "source_text": "D0Eint(1)"}
        ):
            notice = self.controller._dispatch(request)
        self.assertEqual(self.backend.calls, [("lint", 1)])
        self.assertEqual(self.model.results[-1].message, "fake lint")
        self.assertEqual(notice.kind, "success")

    def test_backend_failure_releases_busy_state_for_retry(self):
        from flask import request

        self.model.choose_source("manual", "D0Eint(1)")
        self.controller.backend = FailOnceBackend()
        data = {"command": "operation", "operation": "lint", "source_text": "D0Eint(1)"}
        with self.app.test_request_context("/", method="POST", data=data):
            first = self.controller._dispatch(request)
        self.assertEqual(first.kind, "backend-failure")
        self.assertFalse(self.model.busy)
        with self.app.test_request_context("/", method="POST", data=data):
            second = self.controller._dispatch(request)
        self.assertEqual(second.kind, "success")


class RecordingBackend:
    def __init__(self):
        self.calls = []

    def lint(self, source, source_revision):
        from backend import BackendResult, Operation, ResultStatus

        self.calls.append(("lint", source_revision))
        return BackendResult(Operation.LINT, source_revision, ResultStatus.SUCCESS, "fake lint")

    def interpret(self, source, source_revision):
        raise AssertionError("unexpected dispatch")

    def typecheck(self, source, source_revision):
        raise AssertionError("unexpected dispatch")

    def compile(self, source, source_revision):
        raise AssertionError("unexpected dispatch")

    def execute(self, artifact, source_revision):
        raise AssertionError("unexpected dispatch")


class FailOnceBackend(RecordingBackend):
    def __init__(self):
        super().__init__()
        self.failed = False

    def lint(self, source, source_revision):
        if not self.failed:
            self.failed = True
            raise RuntimeError("temporary backend failure")
        return super().lint(source, source_revision)


if __name__ == "__main__":
    unittest.main()
