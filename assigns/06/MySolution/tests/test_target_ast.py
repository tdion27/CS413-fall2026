import unittest

from MySolution.target_ast import App, Lam, Var, free_vars, print_term, substitute


class TargetAstTests(unittest.TestCase):
    def test_printer_uses_required_recursive_format(self) -> None:
        term = App(Lam("x", Var("x")), App(Var("y"), Var("z")))
        self.assertEqual(
            print_term(term), "((lam x. x) (y z))"
        )

    def test_free_variables_respect_abstraction(self) -> None:
        term = Lam("x", App(Var("x"), Var("y")))
        self.assertEqual(free_vars(term), frozenset({"y"}))

    def test_substitution_respects_shadowing(self) -> None:
        term = Lam("x", App(Var("x"), Var("y")))
        self.assertEqual(substitute(term, "x", Var("z")), term)

    def test_substitution_avoids_capture(self) -> None:
        result = substitute(Lam("y", Var("x")), "x", Var("y"))
        self.assertEqual(result, Lam("y_0", Var("y")))
        self.assertEqual(free_vars(result), frozenset({"y"}))

    def test_substitution_preserves_replacement(self) -> None:
        replacement = Lam("q", Var("y"))
        term = App(Var("x"), Var("x"))
        result = substitute(term, "x", replacement)
        self.assertEqual(result, App(replacement, replacement))
        self.assertEqual(replacement, Lam("q", Var("y")))


if __name__ == "__main__":
    unittest.main()

