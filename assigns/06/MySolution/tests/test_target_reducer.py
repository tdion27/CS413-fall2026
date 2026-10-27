import unittest

from MySolution.target_ast import App, Lam, Var
from MySolution.target_reducer import (
    EvaluationStatus,
    OpenTermError,
    evaluate_target,
)


I = Lam("x", Var("x"))


class TargetReducerTests(unittest.TestCase):
    def test_lambda_is_a_zero_step_value(self) -> None:
        result = evaluate_target(I, 0)
        self.assertEqual(result.status, EvaluationStatus.COMPLETED)
        self.assertEqual(result.value, I)
        self.assertEqual(result.steps, 0)

    def test_application_exhausts_with_zero_budget(self) -> None:
        result = evaluate_target(App(I, I), 0)
        self.assertEqual(result.status, EvaluationStatus.EXHAUSTED)
        self.assertIsNone(result.value)
        self.assertEqual(result.steps, 0)

    def test_application_completes_on_last_permitted_step(self) -> None:
        result = evaluate_target(App(I, I), 1)
        self.assertEqual(result.status, EvaluationStatus.COMPLETED)
        self.assertEqual(result.value, I)
        self.assertEqual(result.steps, 1)

    def test_no_reduction_under_lambda(self) -> None:
        redex = App(I, I)
        term = Lam("x", redex)
        result = evaluate_target(term, 0)
        self.assertEqual(result.status, EvaluationStatus.COMPLETED)
        self.assertEqual(result.value, term)
        self.assertEqual(result.steps, 0)

    def test_diverging_term_exhausts_without_claiming_nontermination(self) -> None:
        omega = Lam("x", App(Var("x"), Var("x")))
        diverging = App(omega, omega)
        result = evaluate_target(diverging, 4)
        self.assertEqual(result.status, EvaluationStatus.EXHAUSTED)
        self.assertEqual(result.steps, 4)

    def test_open_terms_are_rejected_for_execution(self) -> None:
        with self.assertRaises(OpenTermError):
            evaluate_target(Var("free"), 0)

    def test_inputs_are_not_mutated_and_reduction_is_deterministic(self) -> None:
        term = App(I, I)
        first = evaluate_target(term, 1)
        second = evaluate_target(term, 1)
        self.assertEqual(first, second)
        self.assertEqual(term, App(I, I))


if __name__ == "__main__":
    unittest.main()

