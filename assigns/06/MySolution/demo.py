"""Run the required Assignment 6 compilation and observation examples."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .compiler import compile_expr
from .evaluator import evaluate_source
from .observers import ObservationStatus, observe_boolean, observe_natural
from .source_ast import (
    D0Eapp,
    D0Ebtf,
    D0Efix,
    D0Eif0,
    D0Eint,
    D0Elet,
    D0Elam,
    D0Eop2,
    D0Epair,
    D0Epfst,
    D0Epsnd,
    D0Evar,
)
from .target_ast import print_term
from .target_reducer import EvaluationStatus, evaluate_target


EXECUTION_BUDGET = 250_000
OBSERVATION_BUDGET = 100_000


def app(function, argument):
    return D0Eapp(function, argument)


def op(name, left, right):
    return D0Eop2(name, left, right)


def loop():
    return app(
        D0Efix("loop", "x", app(D0Evar("loop"), D0Evar("x"))),
        D0Eint(0),
    )


def factorial():
    n = D0Evar("n")
    recursive_call = app(D0Evar("fact"), op("-", n, D0Eint(1)))
    body = D0Eif0(op("==", n, D0Eint(0)), D0Eint(1), op("*", n, recursive_call))
    return app(D0Efix("fact", "n", body), D0Eint(4))


def fibonacci():
    n = D0Evar("n")
    recursive_left = app(D0Evar("fib"), op("-", n, D0Eint(1)))
    recursive_right = app(D0Evar("fib"), op("-", n, D0Eint(2)))
    body = D0Eif0(
        op("<=", n, D0Eint(1)),
        n,
        op("+", recursive_left, recursive_right),
    )
    return app(D0Efix("fib", "n", body), D0Eint(5))


@dataclass(frozen=True)
class Example:
    name: str
    expression: object
    expected: object | None
    kind: str
    diverges: bool = False


def examples() -> tuple[Example, ...]:
    return (
        Example("2 + 3 * 4", op("+", D0Eint(2), op("*", D0Eint(3), D0Eint(4))), 14, "num"),
        Example("2 - 5", op("-", D0Eint(2), D0Eint(5)), 0, "num"),
        Example("if 2 <= 3 then 7 else 9", D0Eif0(op("<=", D0Eint(2), D0Eint(3)), D0Eint(7), D0Eint(9)), 7, "num"),
        Example("let x = 3 in (lam y. x + y) 4", D0Elet("x", D0Eint(3), app(D0Elam("y", op("+", D0Evar("x"), D0Evar("y"))), D0Eint(4))), 7, "num"),
        Example("fst (pair 2 true)", D0Epfst(D0Epair(D0Eint(2), D0Ebtf(True))), 2, "num"),
        Example("snd (pair 2 true)", D0Epsnd(D0Epair(D0Eint(2), D0Ebtf(True))), True, "bool"),
        Example("(lam f. f 3) (lam x. x + 1)", app(D0Elam("f", app(D0Evar("f"), D0Eint(3))), D0Elam("x", op("+", D0Evar("x"), D0Eint(1)))), 4, "num"),
        Example("true and false", op("and", D0Ebtf(True), D0Ebtf(False)), False, "bool"),
        Example("false or true", op("or", D0Ebtf(False), D0Ebtf(True)), True, "bool"),
        Example("if true then 1 else LOOP", D0Eif0(D0Ebtf(True), D0Eint(1), loop()), 1, "num"),
        Example("(lam x. 0) LOOP", app(D0Elam("x", D0Eint(0)), loop()), None, "num", True),
        Example("factorial 4", factorial(), 24, "num"),
        Example("fibonacci 5", fibonacci(), 5, "num"),
        Example("LOOP", loop(), None, "num", True),
    )


def _source_result(expression):
    value = evaluate_source(expression)
    if hasattr(value, "arg1") and value.__class__.__name__ in {"D0Vint", "D0Vbtf"}:
        return value.arg1
    return repr(value)


def run() -> int:
    output_path = Path(__file__).with_name("demo_generated_terms.txt")
    all_passed = True
    with output_path.open("w", encoding="utf-8") as generated:
        print(f"execution budget: {EXECUTION_BUDGET} beta steps")
        print(f"observation budget: {OBSERVATION_BUDGET} beta steps")
        print(f"generated terms: {output_path}")

        for example in examples():
            print(f"\n--- {example.name} ---")
            target = compile_expr(example.expression)
            generated.write(f"{example.name}\n{print_term(target)}\n\n")

            source_expected = "budget exhaustion" if example.diverges else _source_result(example.expression)
            print(f"source expected: {example.expected if example.expected is not None else source_expected}")
            reduction = evaluate_target(target, EXECUTION_BUDGET)
            print(f"execution: {reduction.status.value}; steps={reduction.steps}")

            if reduction.status is EvaluationStatus.EXHAUSTED:
                observed = "budget exhaustion"
            else:
                assert reduction.value is not None
                decoder = observe_natural if example.kind == "num" else observe_boolean
                observation = decoder(reduction.value, OBSERVATION_BUDGET)
                print(f"observation: {observation.status.value}; steps={observation.steps}")
                observed = observation.value if observation.status is ObservationStatus.COMPLETED else observation.status.value

            print(f"decoded: {observed}")
            expected_display = "budget exhaustion" if example.diverges else example.expected
            print(f"expected: {expected_display}")
            passed = observed == expected_display
            print(f"result: {'PASS' if passed else 'FAIL'}")
            all_passed = all_passed and passed

    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(run())

