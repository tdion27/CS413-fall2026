import unittest

from MySolution.evaluator import evaluate, evaluate_source
from MySolution.source_ast import (
    D0Eapp,
    D0Ebtf,
    D0Efix,
    D0Eint,
    D0Elet,
    D0Elam,
    D0Eop1,
    D0Eop2,
    D0Epair,
    D0Epfst,
    D0Epsnd,
    D0Evar,
)
from MySolution.target_ast import Lam, Var
from MySolution.target_reducer import EvaluationStatus


class SharedEvaluatorTests(unittest.TestCase):
    def test_target_dispatch_uses_target_reducer(self) -> None:
        result = evaluate(Lam("x", Var("x")), 0)
        self.assertEqual(result.status, EvaluationStatus.COMPLETED)
        self.assertEqual(result.steps, 0)

    def test_arithmetic_uses_truncated_subtraction(self) -> None:
        expression = D0Eop2("-", D0Eint(2), D0Eint(5))
        self.assertEqual(evaluate_source(expression).arg1, 0)

    def test_short_circuit_and_skips_divergent_right_side(self) -> None:
        loop = D0Eapp(
            D0Efix("loop", "x", D0Eapp(D0Evar("loop"), D0Evar("x"))),
            D0Eint(0),
        )
        expression = D0Eop2("and", D0Ebtf(False), loop)
        result = evaluate_source(expression)
        self.assertFalse(result.arg1)

    def test_short_circuit_or_skips_divergent_right_side(self) -> None:
        loop = D0Eapp(
            D0Efix("loop", "x", D0Eapp(D0Evar("loop"), D0Evar("x"))),
            D0Eint(0),
        )
        expression = D0Eop2("or", D0Ebtf(True), loop)
        result = evaluate_source(expression)
        self.assertTrue(result.arg1)

    def test_let_initializer_and_pair_components_are_evaluated(self) -> None:
        expression = D0Elet(
            "x",
            D0Eint(3),
            D0Epair(D0Evar("x"), D0Eop1("not", D0Ebtf(False))),
        )
        result = evaluate_source(expression)
        self.assertEqual(result.arg1.arg1, 3)
        self.assertTrue(result.arg2.arg1)

    def test_fix_parameter_shadows_coincident_function_name(self) -> None:
        expression = D0Eapp(
            D0Efix("f", "f", D0Evar("f")),
            D0Eint(3),
        )
        result = evaluate_source(expression)
        self.assertEqual(result.arg1, 3)

    def test_conditionals_and_projections(self) -> None:
        pair = D0Epair(D0Eint(2), D0Ebtf(True))
        expression = D0Epfst(pair)
        self.assertEqual(evaluate_source(expression).arg1, 2)

        expression = D0Epsnd(
            D0Epair(D0Eint(2), D0Ebtf(True))
        )
        self.assertTrue(evaluate_source(expression).arg1)

    def test_lambda_application_and_let_scope(self) -> None:
        expression = D0Elet(
            "x",
            D0Eint(3),
            D0Eapp(
                D0Elam("y", D0Eop2("+", D0Evar("x"), D0Evar("y"))),
                D0Eint(4),
            ),
        )
        self.assertEqual(evaluate_source(expression).arg1, 7)


if __name__ == "__main__":
    unittest.main()

