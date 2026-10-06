import unittest

from backend import Artifact, Operation, ResultStatus
from lambda_adapter import LambdaBackend


FACTORIAL = (
    'D0Elet("fact", D0Efix("f", "n", '
    'D0Eif0(D0Eop2("==", D0Evar("n"), D0Eint(0)), D0Eint(1), '
    'D0Eop2("*", D0Evar("n"), D0Eapp(D0Evar("f"), '
    'D0Eop2("-", D0Evar("n"), D0Eint(1)))))), '
    'D0Eapp(D0Evar("fact"), D0Eint(5)))'
)

FIBONACCI = (
    'D0Elet("fib", D0Efix("f", "n", '
    'D0Eif0(D0Eop2("<=", D0Evar("n"), D0Eint(0)), D0Eint(0), '
    'D0Eif0(D0Eop2("==", D0Evar("n"), D0Eint(1)), D0Eint(1), '
    'D0Eop2("+", D0Eapp(D0Evar("f"), D0Eop2("-", D0Evar("n"), D0Eint(1))), '
    'D0Eapp(D0Evar("f"), D0Eop2("-", D0Evar("n"), D0Eint(2))))))), '
    'D0Eapp(D0Evar("fib"), D0Eint(8)))'
)


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.backend = LambdaBackend()

    def test_closed_lint_returns_frozenset_without_evaluation(self):
        result = self.backend.lint('D0Eop2("/", D0Eint(1), D0Eint(0))', 1)
        self.assertEqual(result.status, ResultStatus.SUCCESS)
        self.assertEqual(result.value, frozenset())
        self.assertEqual(result.operation, Operation.LINT)

    def test_open_lint_lists_names_deterministically(self):
        result = self.backend.lint('D0Eop2("+", D0Evar("z"), D0Evar("a"))', 2)
        self.assertEqual(result.status, ResultStatus.LANGUAGE_ERROR)
        self.assertEqual(result.message, "Undeclared variables: a, z.")

    def test_interpretation_arithmetic_factorial_and_fibonacci(self):
        arithmetic = self.backend.interpret('D0Eop2("+", D0Eint(20), D0Eint(22))', 3)
        self.assertEqual(arithmetic.message, "D0Vint(arg1=42)")
        factorial = self.backend.interpret(FACTORIAL, 4)
        self.assertEqual(factorial.message, "D0Vint(arg1=120)")
        fibonacci = self.backend.interpret(FIBONACCI, 5)
        self.assertEqual(fibonacci.message, "D0Vint(arg1=21)")

    def test_runtime_and_input_errors_are_distinct(self):
        runtime = self.backend.interpret('D0Eop2("/", D0Eint(1), D0Eint(0))', 6)
        malformed = self.backend.interpret('D0Eint(', 6)
        self.assertEqual(runtime.status, ResultStatus.RUNTIME_ERROR)
        self.assertEqual(malformed.status, ResultStatus.INVALID_INPUT)

    def test_error_sentinel_inside_pair_is_not_success(self):
        result = self.backend.interpret('D0Epair(D0Evar("missing"), D0Eint(1))', 7)
        self.assertEqual(result.status, ResultStatus.RUNTIME_ERROR)

    def test_unsafe_input_is_rejected(self):
        for source in ('__import__("os")', '[D0Eint(1)]', 'D0Eint(value=1)'):
            with self.subTest(source=source):
                self.assertEqual(self.backend.lint(source, 8).status, ResultStatus.INVALID_INPUT)

    def test_placeholders_and_execute_artifact_rules(self):
        self.assertEqual(self.backend.typecheck('D0Eint(1)', 9).status, ResultStatus.NOT_IMPLEMENTED)
        self.assertEqual(self.backend.compile('D0Eint(1)', 9).status, ResultStatus.NOT_IMPLEMENTED)
        self.assertEqual(self.backend.execute(None, 9).status, ResultStatus.NOT_IMPLEMENTED)
        stale = Artifact(8, "generated-code", object())
        self.assertEqual(self.backend.execute(stale, 9).status, ResultStatus.INVALID_INPUT)


if __name__ == "__main__":
    unittest.main()
