import copy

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


def rendered(expression, variable, replacement):
    return d0exp_pretty(d0exp_substitute(expression, variable, replacement))


def test_pretty_printing_all_forms_nested_values_and_booleans():
    assert d0exp_pretty(D0Eint(-999999999999999999)) == "-999999999999999999"
    assert d0exp_pretty(D0Ebtf(True)) == "true"
    assert d0exp_pretty(D0Ebtf(False)) == "false"
    assert d0exp_pretty(D0Evar("name_2")) == "name_2"
    assert d0exp_pretty(D0Eop1("+1", D0Eint(-2))) == "(+1 -2)"
    assert d0exp_pretty(D0Eop2("==", D0Eint(1), D0Eint(1))) == "(1 == 1)"
    assert d0exp_pretty(D0Elam("x", D0Evar("x"))) == "(lam x. x)"
    assert d0exp_pretty(D0Efix("f", "x", D0Evar("f"))) == "(fix f(x). f)"
    assert d0exp_pretty(D0Eapp(D0Evar("f"), D0Evar("x"))) == "(f x)"
    assert d0exp_pretty(D0Eif0(D0Ebtf(False), D0Eint(1), D0Eint(0))) == "(if false then 1 else 0)"
    assert d0exp_pretty(D0Elet("x", D0Eint(2), D0Evar("x"))) == "(let x = 2 in x)"
    assert d0exp_pretty(D0Epair(D0Eint(1), D0Eint(2))) == "(pair 1 2)"
    assert d0exp_pretty(D0Epfst(D0Evar("p"))) == "(fst p)"
    assert d0exp_pretty(D0Epsnd(D0Evar("p"))) == "(snd p)"
    expression = D0Eapp(
        D0Elam("x", D0Eop2("+", D0Evar("x"), D0Eint(1))), D0Eint(4)
    )
    assert d0exp_pretty(expression) == "((lam x. (x + 1)) 4)"
    assert d0exp_pretty(D0Eop2("/", D0Eint(1), D0Eint(0))) == "(1 / 0)"


def test_substitution_through_every_expression_form():
    expression = D0Eif0(
        D0Evar("x"),
        D0Eapp(D0Evar("x"), D0Eop1("-1", D0Evar("x"))),
        D0Epair(D0Epfst(D0Evar("x")), D0Epsnd(D0Evar("x"))),
    )
    assert rendered(expression, "x", D0Eint(5)) == (
        "(if 5 then (5 (-1 5)) else (pair (fst 5) (snd 5)))"
    )
    assert rendered(D0Eop2("+", D0Evar("x"), D0Evar("z")), "q", D0Eint(5)) == "(x + z)"
    assert rendered(D0Evar("x"), "x", D0Eop2("+", D0Evar("x"), D0Eint(1))) == "(x + 1)"


def test_lambda_let_and_fix_shadowing():
    assert rendered(D0Elam("x", D0Evar("x")), "x", D0Eint(1)) == "(lam x. x)"
    assert rendered(D0Elet("x", D0Evar("x"), D0Evar("x")), "x", D0Eint(1)) == "(let x = 1 in x)"
    expression = D0Efix("f", "n", D0Eapp(D0Evar("f"), D0Evar("n")))
    assert rendered(expression, "f", D0Eint(1)) == "(fix f(n). (f n))"
    assert rendered(expression, "n", D0Eint(1)) == "(fix f(n). (f n))"
    same = D0Efix("f", "f", D0Evar("f"))
    assert rendered(same, "x", D0Eint(1)) == "(fix f(f). f)"


def test_capture_avoidance_for_lambda_let_and_each_fix_binder():
    assert rendered(D0Elam("y", D0Eop2("+", D0Evar("x"), D0Evar("y"))), "x", D0Evar("y")) == "(lam y_1. (y + y_1))"
    assert rendered(D0Elet("y", D0Evar("x"), D0Eop2("+", D0Evar("x"), D0Evar("y"))), "x", D0Evar("y")) == "(let y_1 = y in (y + y_1))"
    expression = D0Efix("f", "n", D0Eop2("+", D0Evar("x"), D0Eapp(D0Evar("f"), D0Evar("n"))))
    assert rendered(expression, "x", D0Evar("f")) == "(fix f_1(n). (f + (f_1 n)))"
    assert rendered(expression, "x", D0Evar("n")) == "(fix f(n_1). (n + (f n_1)))"
    assert rendered(expression, "x", D0Eop2("+", D0Evar("f"), D0Evar("n"))) == "(fix f_1(n_1). ((f + n) + (f_1 n_1)))"


def test_nested_shadowing_and_fresh_name_collisions():
    expression = D0Elam("y", D0Elam("y", D0Eop2("+", D0Evar("x"), D0Evar("y"))))
    assert rendered(expression, "x", D0Evar("y")) == "(lam y_1. (lam y_2. (y + y_2)))"
    collision = D0Elam("y_1", D0Elam("y", D0Eop2("+", D0Evar("x"), D0Evar("y"))))
    assert rendered(collision, "x", D0Evar("y")) == "(lam y_1. (lam y_2. (y + y_2)))"
    same_fix = D0Efix("f", "f", D0Eop2("+", D0Evar("x"), D0Evar("f")))
    assert rendered(same_fix, "x", D0Evar("f")) == "(fix f_1(f_1). (f + f_1))"


def test_preservation_determinism_and_free_variable_property():
    expression = D0Elam("y", D0Eop2("+", D0Evar("x"), D0Evar("y")))
    replacement = D0Evar("y")
    expression_before = copy.deepcopy(expression)
    replacement_before = copy.deepcopy(replacement)
    result1 = d0exp_substitute(expression, "x", replacement)
    result2 = d0exp_substitute(expression, "x", replacement)
    assert result1 == result2
    assert expression == expression_before
    assert replacement == replacement_before

    source = D0Eapp(D0Evar("x"), D0Elam("z", D0Evar("x")))
    replacement = D0Eop2("+", D0Evar("y"), D0Evar("x"))
    result = d0exp_substitute(source, "x", replacement)
    assert d0exp_fvset(result) == (d0exp_fvset(source) - {"x"}) | d0exp_fvset(replacement)

    no_occurrence = D0Elam("z", D0Evar("z"))
    unchanged = d0exp_substitute(no_occurrence, "x", D0Evar("y"))
    assert unchanged == no_occurrence
    assert d0exp_fvset(unchanged) == d0exp_fvset(no_occurrence)
