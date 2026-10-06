import unittest

import lambda1


class FreeVariableTests(unittest.TestCase):
    def test_every_expression_constructor_and_scope_rules(self):
        expressions = [
            (lambda1.D0Eint(1), set()),
            (lambda1.D0Ebtf(True), set()),
            (lambda1.D0Eop1("+1", lambda1.D0Evar("x")), {"x"}),
            (lambda1.D0Eop2("+", lambda1.D0Evar("x"), lambda1.D0Evar("x")), {"x"}),
            (lambda1.D0Evar("x"), {"x"}),
            (lambda1.D0Elam("x", lambda1.D0Eop2("+", lambda1.D0Evar("x"), lambda1.D0Evar("y"))), {"y"}),
            (lambda1.D0Efix("f", "x", lambda1.D0Eop2("+", lambda1.D0Evar("f"), lambda1.D0Evar("y"))), {"y"}),
            (lambda1.D0Eapp(lambda1.D0Evar("f"), lambda1.D0Evar("x")), {"f", "x"}),
            (lambda1.D0Eif0(lambda1.D0Evar("c"), lambda1.D0Evar("x"), lambda1.D0Evar("y")), {"c", "x", "y"}),
            (lambda1.D0Elet("x", lambda1.D0Evar("x"), lambda1.D0Evar("x")), {"x"}),
            (lambda1.D0Epair(lambda1.D0Evar("x"), lambda1.D0Evar("y")), {"x", "y"}),
            (lambda1.D0Epfst(lambda1.D0Evar("x")), {"x"}),
            (lambda1.D0Epsnd(lambda1.D0Evar("x")), {"x"}),
        ]
        for expression, expected in expressions:
            with self.subTest(expression=expression):
                result = lambda1.d0exp_fvset(expression)
                self.assertIsInstance(result, frozenset)
                self.assertEqual(result, frozenset(expected))

    def test_nested_bindings_and_duplicate_occurrences(self):
        expression = lambda1.D0Elam(
            "x",
            lambda1.D0Elet(
                "y",
                lambda1.D0Evar("z"),
                lambda1.D0Epair(lambda1.D0Evar("x"), lambda1.D0Evar("z")),
            ),
        )
        self.assertEqual(lambda1.d0exp_fvset(expression), frozenset({"z"}))


if __name__ == "__main__":
    unittest.main()
