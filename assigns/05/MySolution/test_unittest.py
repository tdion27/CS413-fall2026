import copy
import unittest

from lambda1_vp import (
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
    d0exp_fvset,
)
from MySolution.pretty_print import d0exp_pretty
from MySolution.substitution import d0exp_substitute


class PrettyPrintTests(unittest.TestCase):
    def test_every_constructor_and_nested_format(self):
        expressions_and_outputs = [
            (D0Eint(-12345678901234567890), "-12345678901234567890"),
            (D0Ebtf(True), "true"),
            (D0Ebtf(False), "false"),
            (D0Evar("x"), "x"),
            (D0Eop1("-1", D0Eint(4)), "(-1 4)"),
            (D0Eop2("+", D0Eint(2), D0Eint(3)), "(2 + 3)"),
            (D0Elam("x", D0Evar("x")), "(lam x. x)"),
            (D0Efix("f", "n", D0Eapp(D0Evar("f"), D0Evar("n"))),
             "(fix f(n). (f n))"),
            (D0Eapp(D0Evar("f"), D0Eint(1)), "(f 1)"),
            (D0Eif0(D0Ebtf(True), D0Eint(1), D0Eint(2)),
             "(if true then 1 else 2)"),
            (D0Elet("x", D0Eint(1), D0Evar("x")),
             "(let x = 1 in x)"),
            (D0Epair(D0Eint(1), D0Eint(2)), "(pair 1 2)"),
            (D0Epfst(D0Evar("p")), "(fst p)"),
            (D0Epsnd(D0Evar("p")), "(snd p)"),
        ]
        for expression, expected in expressions_and_outputs:
            with self.subTest(expected=expected):
                self.assertEqual(d0exp_pretty(expression), expected)

        nested = D0Eapp(
            D0Elam("x", D0Eop2("+", D0Evar("x"), D0Eint(1))),
            D0Eint(4),
        )
        self.assertEqual(d0exp_pretty(nested), "((lam x. (x + 1)) 4)")

    def test_pretty_print_does_not_evaluate(self):
        expression = D0Eop2("/", D0Eint(1), D0Eint(0))
        self.assertEqual(d0exp_pretty(expression), "(1 / 0)")


class SubstitutionTests(unittest.TestCase):
    def substitute(self, expression, variable, replacement):
        return d0exp_pretty(d0exp_substitute(expression, variable, replacement))

    def test_all_nonbinding_forms_and_matching_variables(self):
        expression = D0Eif0(
            D0Eop1("-1", D0Evar("x")),
            D0Epair(D0Evar("x"), D0Eint(7)),
            D0Epair(D0Epfst(D0Evar("p")), D0Epsnd(D0Evar("x"))),
        )
        self.assertEqual(
            self.substitute(expression, "x", D0Eop2("+", D0Evar("x"), D0Eint(1))),
            "(if (-1 (x + 1)) then (pair (x + 1) 7) else (pair (fst p) (snd (x + 1))))",
        )
        self.assertEqual(
            self.substitute(D0Eop2("/", D0Eint(1), D0Eint(0)), "x", D0Eint(2)),
            "(1 / 0)",
        )

    def test_lambda_shadowing_and_capture_avoidance(self):
        self.assertEqual(
            self.substitute(D0Elam("x", D0Eop2("+", D0Evar("x"), D0Evar("y"))),
                             "x", D0Eint(3)),
            "(lam x. (x + y))",
        )
        self.assertEqual(
            self.substitute(D0Elam("y", D0Eop2("+", D0Evar("x"), D0Evar("y"))),
                             "x", D0Evar("y")),
            "(lam y_1. (y + y_1))",
        )
        self.assertEqual(
            self.substitute(D0Evar("x"), "x", D0Eop2("+", D0Evar("x"), D0Eint(1))),
            "(x + 1)",
        )

    def test_let_initializer_and_body(self):
        self.assertEqual(
            self.substitute(D0Elet("x", D0Evar("x"), D0Eop2("+", D0Evar("x"), D0Evar("y"))),
                             "x", D0Eint(3)),
            "(let x = 3 in (x + y))",
        )
        self.assertEqual(
            self.substitute(D0Elet("y", D0Evar("x"), D0Eop2("+", D0Evar("x"), D0Evar("y"))),
                             "x", D0Evar("y")),
            "(let y_1 = y in (y + y_1))",
        )
        self.assertEqual(
            self.substitute(D0Elet("y", D0Evar("z"), D0Evar("x")), "x", D0Eint(4)),
            "(let y = z in 4)",
        )

    def test_fix_binders_and_capture_avoidance(self):
        expression = D0Efix("f", "n", D0Eop2(
            "+", D0Evar("x"), D0Eapp(D0Evar("f"), D0Evar("n"))))
        self.assertEqual(
            self.substitute(expression, "x", D0Evar("f")),
            "(fix f_1(n). (f + (f_1 n)))",
        )
        self.assertEqual(
            self.substitute(expression, "x", D0Evar("n")),
            "(fix f(n_1). (n + (f n_1)))",
        )
        self.assertEqual(
            self.substitute(expression, "x", D0Eop2("+", D0Evar("f"), D0Evar("n"))),
            "(fix f_1(n_1). ((f + n) + (f_1 n_1)))",
        )
        same = D0Efix("f", "f", D0Eop2("+", D0Evar("x"), D0Evar("f")))
        self.assertEqual(
            self.substitute(same, "x", D0Evar("f")),
            "(fix f_1(f_1). (f + f_1))",
        )

    def test_nested_shadowing_and_fresh_collisions(self):
        nested = D0Elam("y", D0Elam("y", D0Eop2("+", D0Evar("x"), D0Evar("y"))))
        self.assertEqual(
            self.substitute(nested, "x", D0Evar("y")),
            "(lam y_1. (lam y_2. (y + y_2)))",
        )
        collision = D0Elam("y_1", D0Elam("y", D0Eop2("+", D0Evar("x"), D0Evar("y"))))
        self.assertEqual(
            self.substitute(collision, "x", D0Evar("y")),
            "(lam y_1. (lam y_2. (y + y_2)))",
        )

    def test_preservation_determinism_and_free_variable_property(self):
        expression = D0Elam("y", D0Eop2("+", D0Evar("x"), D0Evar("y")))
        replacement = D0Evar("y")
        original_expression = copy.deepcopy(expression)
        original_replacement = copy.deepcopy(replacement)
        result1 = d0exp_substitute(expression, "x", replacement)
        result2 = d0exp_substitute(expression, "x", replacement)
        self.assertEqual(result1, result2)
        self.assertEqual(expression, original_expression)
        self.assertEqual(replacement, original_replacement)

        source = D0Eapp(D0Evar("x"), D0Elam("z", D0Evar("x")))
        replacement = D0Eop2("+", D0Evar("y"), D0Evar("x"))
        result = d0exp_substitute(source, "x", replacement)
        self.assertEqual(
            d0exp_fvset(result),
            (d0exp_fvset(source) - {"x"}) | d0exp_fvset(replacement),
        )

        no_occurrence = D0Elam("z", D0Evar("z"))
        unchanged = d0exp_substitute(no_occurrence, "x", D0Evar("y"))
        self.assertEqual(unchanged, no_occurrence)
        self.assertEqual(d0exp_fvset(unchanged), d0exp_fvset(no_occurrence))


if __name__ == "__main__":
    unittest.main()

