import unittest

from backend import BackendResult, Operation, ResultStatus
from model import ApplicationModel, ModelStateError, SourceValidationError


class ModelTests(unittest.TestCase):
    def test_revision_change_clears_results_and_artifact(self):
        model = ApplicationModel()
        model.choose_source("one", "D0Eint(1)")
        revision = model.begin_operation()
        model.complete_operation(BackendResult(Operation.COMPILE, revision, ResultStatus.NOT_IMPLEMENTED, "no"))
        self.assertEqual(len(model.results), 1)
        model.choose_source("two", "D0Eint(2)")
        self.assertEqual(model.source_revision, 2)
        self.assertEqual(model.results, [])
        self.assertIsNone(model.artifact)

    def test_unapplied_edits_block_actions_and_replacement(self):
        model = ApplicationModel()
        model.choose_source("one", "D0Eint(1)")
        model.edit_pending_source("D0Eint(2)")
        with self.assertRaises(ModelStateError):
            model.begin_operation()
        with self.assertRaises(ModelStateError):
            model.choose_source("three", "D0Eint(3)")

    def test_rejected_edit_preserves_applied_source_and_pending_text(self):
        model = ApplicationModel(max_source_chars=10)
        model.choose_source("valid", "D0Eint(1)")
        model.edit_pending_source("   ")
        with self.assertRaises(SourceValidationError):
            model.apply_changes()
        self.assertEqual(model.source_text, "D0Eint(1)")
        self.assertEqual(model.pending_text, "   ")
        self.assertIsNotNone(model.pending_error)

    def test_busy_state_recovers_after_failure(self):
        model = ApplicationModel()
        model.choose_source("one", "D0Eint(1)")
        model.begin_operation()
        with self.assertRaises(ModelStateError):
            model.edit_pending_source("D0Eint(2)")
        model.fail_operation()
        self.assertFalse(model.busy)
        model.edit_pending_source("D0Eint(2)")


if __name__ == "__main__":
    unittest.main()
