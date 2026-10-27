import unittest

from MySolution.compiler import CompilationError, compile_expr, target_is_pure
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
    D0Evar,
)
from MySolution.target_ast import free_vars


class CompilerTests(unittest.TestCase):
    def test_output_is_pure_and_source_input_is_unchanged(self) -> None:
        expression = D0Eop2("+", D0Eint(2), D0Eint(3))
        before = repr(expression)
        target = compile_expr(expression)
        self.assertTrue(target_is_pure(target))
        self.assertEqual(repr(expression), before)

    def test_free_variables_are_preserved(self) -> None:
        expression = D0Eop2(
            "+", D0Evar("s"), D0Evar("z")
        )
        self.assertEqual(free_vars(compile_expr(expression)), frozenset({"s", "z"}))

    def test_let_initializer_scope_is_preserved(self) -> None:
        expression = D0Elet("x", D0Evar("x"), D0Evar("x"))
        self.assertEqual(free_vars(compile_expr(expression)), frozenset({"x"}))

    def test_fix_coincident_binders_preserve_free_variables(self) -> None:
        expression = D0Efix("f", "f", D0Evar("f"))
        self.assertEqual(free_vars(compile_expr(expression)), frozenset())

    def test_generated_binders_avoid_source_names(self) -> None:
        expression = D0Eif0(D0Evar("u"), D0Evar("v"), D0Evar("w"))
        target = compile_expr(expression)
        self.assertEqual(free_vars(target), frozenset({"u", "v", "w"}))

    def test_all_source_forms_compile(self) -> None:
        expressions = (
            D0Eint(0),
            D0Ebtf(True),
            D0Evar("x"),
            D0Elam("x", D0Evar("x")),
            D0Eapp(D0Elam("x", D0Evar("x")), D0Eint(1)),
            D0Eop1("not", D0Ebtf(False)),
            D0Eop2("and", D0Ebtf(True), D0Ebtf(False)),
            D0Eif0(D0Ebtf(True), D0Eint(1), D0Eint(2)),
            D0Elet("x", D0Eint(1), D0Evar("x")),
            D0Efix("f", "x", D0Evar("x")),
        )
        for expression in expressions:
            with self.subTest(expression=expression):
                self.assertTrue(target_is_pure(compile_expr(expression)))

    def test_unsupported_forms_are_rejected_anywhere(self) -> None:
        unsupported = (
            D0Eint(-1),
            D0Eop1("+1", D0Eint(0)),
            D0Eop2("/", D0Eint(1), D0Eint(1)),
            D0Eif0(D0Ebtf(True), D0Eop2("/", D0Eint(1), D0Eint(1)), D0Eint(0)),
            D0Elam("x", D0Eop1("+1", D0Evar("x"))),
        )
        for expression in unsupported:
            with self.subTest(expression=expression):
                with self.assertRaises(CompilationError):
                    compile_expr(expression)


if __name__ == "__main__":
    unittest.main()

