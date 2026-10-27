import unittest
from unittest.mock import patch

from MySolution import encodings
from MySolution.compiler import CompilationError, compile_expr
from MySolution.evaluator import evaluate_source
from MySolution.observers import ObservationStatus, observe_boolean, observe_natural
from MySolution.source_ast import (
    D0Eapp,
    D0Ebtf,
    D0Efix,
    D0Eif0,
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
from MySolution.target_ast import App, Lam, Var, free_vars, print_term, substitute
from MySolution.target_reducer import (
    EvaluationStatus,
    OpenTermError,
    evaluate_target,
)


def app(function, argument):
    return D0Eapp(function, argument)


def loop():
    return app(
        D0Efix("loop", "x", app(D0Evar("loop"), D0Evar("x"))),
        D0Eint(0),
    )


def source_int(value):
    return evaluate_source(value).arg1


def source_bool(value):
    return evaluate_source(value).arg1


class SourceSemanticCoverageTests(unittest.TestCase):
    def test_every_numeric_operator_has_both_relevant_outcomes(self) -> None:
        numeric_cases = {
            "+": ((2, 3), 5),
            "-": ((2, 5), 0),
            "*": ((2, 3), 6),
        }
        for operator, ((left, right), expected) in numeric_cases.items():
            with self.subTest(operator=operator):
                self.assertEqual(
                    source_int(D0Eop2(operator, D0Eint(left), D0Eint(right))),
                    expected,
                )

        comparisons = {
            "<": (False, True, False),
            "<=": (True, True, False),
            ">": (False, False, True),
            ">=": (True, False, True),
            "==": (True, False, False),
            "!=": (False, True, True),
        }
        for operator, (equal_case, less_case, greater_case) in comparisons.items():
            with self.subTest(operator=operator):
                self.assertEqual(
                    source_bool(D0Eop2(operator, D0Eint(2), D0Eint(2))),
                    equal_case,
                )
                self.assertEqual(
                    source_bool(D0Eop2(operator, D0Eint(2), D0Eint(3))),
                    less_case,
                )
                self.assertEqual(
                    source_bool(D0Eop2(operator, D0Eint(3), D0Eint(2))),
                    greater_case,
                )

    def test_not_and_complete_boolean_truth_tables(self) -> None:
        self.assertTrue(source_bool(D0Eop1("not", D0Ebtf(False))))
        self.assertFalse(source_bool(D0Eop1("not", D0Ebtf(True))))
        for left in (False, True):
            for right in (False, True):
                with self.subTest(left=left, right=right):
                    and_result = source_bool(D0Eop2("and", D0Ebtf(left), D0Ebtf(right)))
                    or_result = source_bool(D0Eop2("or", D0Ebtf(left), D0Ebtf(right)))
                    self.assertEqual(and_result, left and right)
                    self.assertEqual(or_result, left or right)

    def test_evaluation_order_for_diverging_subexpressions(self) -> None:
        expressions = (
            D0Elet("x", loop(), D0Eint(2)),
            D0Epair(D0Eint(2), loop()),
            D0Epair(loop(), D0Ebtf(True)),
            app(D0Elam("x", D0Eint(0)), loop()),
        )
        # Source evaluation is intentionally unbounded, so run this obligation
        # through the compiled bounded target pipeline.
        for expression in expressions:
            with self.subTest(expression=expression):
                result = evaluate_target(compile_expr(expression), 500)
                self.assertEqual(result.status, EvaluationStatus.EXHAUSTED)

    def test_selected_conditional_branch_only(self) -> None:
        expression = D0Eif0(D0Ebtf(False), loop(), D0Eint(7))
        self.assertEqual(source_int(expression), 7)
        expression = D0Eif0(D0Ebtf(True), D0Eint(7), loop())
        self.assertEqual(source_int(expression), 7)

    def test_distinct_fix_binders_and_recursive_scope(self) -> None:
        expression = app(
            D0Efix(
                "f",
                "x",
                D0Eif0(
                    D0Eop2("==", D0Evar("x"), D0Eint(0)),
                    D0Eint(1),
                    op("*", D0Evar("x"), app(D0Evar("f"), op("-", D0Evar("x"), D0Eint(1)))),
                ),
            ),
            D0Eint(3),
        )
        self.assertEqual(source_int(expression), 6)

    def test_nested_let_and_lambda_shadowing(self) -> None:
        expression = D0Elet(
            "x",
            D0Eint(1),
            D0Elet("x", D0Eint(2), D0Eapp(D0Elam("x", D0Evar("x")), D0Eint(3))),
        )
        self.assertEqual(source_int(expression), 3)


class TargetAcceptanceCoverageTests(unittest.TestCase):
    def test_capture_avoidance_uses_fresh_name_against_all_names(self) -> None:
        term = Lam("y", App(Var("x"), Var("y")))
        result = substitute(term, "x", Var("y"))
        self.assertEqual(result, Lam("y_0", App(Var("y"), Var("y_0"))))
        self.assertEqual(free_vars(result), frozenset({"y"}))

    def test_left_to_right_application_counts_inner_function_then_argument(self) -> None:
        identity = Lam("x", Var("x"))
        term = App(App(identity, identity), App(identity, identity))
        result = evaluate_target(term, 3)
        self.assertEqual(result.status, EvaluationStatus.COMPLETED)
        self.assertEqual(result.steps, 3)
        self.assertEqual(result.value, identity)

    def test_budget_validation_and_open_term_rejection(self) -> None:
        with self.assertRaises(ValueError):
            evaluate_target(Lam("x", Var("x")), -1)
        with self.assertRaises(OpenTermError):
            evaluate_target(App(Var("x"), Lam("y", Var("y"))), 1)

    def test_printer_covers_variable_abstraction_application_and_nesting(self) -> None:
        self.assertEqual(print_term(Var("x")), "x")
        self.assertEqual(print_term(Lam("x", Var("x"))), "(lam x. x)")
        self.assertEqual(print_term(App(Var("x"), Var("y"))), "(x y)")
        self.assertEqual(
            print_term(App(Lam("x", App(Var("x"), Var("y"))), Var("z"))),
            "((lam x. (x y)) z)",
        )

    def test_alpha_renamed_natural_observation(self) -> None:
        zero = Lam("base_c", Lam("base_z", Var("base_z")))
        one = Lam("outer_c", Lam("outer_z", App(Var("outer_c"), zero)))
        self.assertEqual(observe_natural(one, 100).value, 1)

    def test_observer_budget_and_malformed_boolean_are_distinct(self) -> None:
        exhausted = observe_boolean(encodings.true(), 0)
        malformed = observe_boolean(Lam("x", Lam("y", Lam("z", Var("z")))), 100)
        self.assertEqual(exhausted.status, ObservationStatus.EXHAUSTED)
        self.assertEqual(malformed.status, ObservationStatus.MALFORMED)


class CompilerAcceptanceCoverageTests(unittest.TestCase):
    def test_compilation_never_calls_the_evaluator(self) -> None:
        expression = D0Eop2("+", D0Eint(2), D0Eint(3))
        with patch("MySolution.evaluator.evaluate", side_effect=AssertionError("evaluated")):
            target = compile_expr(expression)
        self.assertIsNotNone(target)

    def test_generated_names_do_not_capture_typical_source_names(self) -> None:
        expression = D0Eif0(
            D0Evar("s"),
            D0Elet("z", D0Evar("t"), D0Evar("z")),
            D0Eop2("+", D0Evar("f"), D0Evar("x")),
        )
        target = compile_expr(expression)
        self.assertEqual(free_vars(target), frozenset({"s", "t", "f", "x"}))
        self.assertEqual(target, compile_expr(expression))

    def test_unsupported_operator_diagnostics_name_the_operator(self) -> None:
        with self.assertRaisesRegex(CompilationError, "/"):
            compile_expr(D0Eop2("/", D0Eint(1), D0Eint(1)))
        with self.assertRaisesRegex(CompilationError, "negative"):
            compile_expr(D0Eint(-1))


def op(name, left, right):
    return D0Eop2(name, left, right)


if __name__ == "__main__":
    unittest.main()
