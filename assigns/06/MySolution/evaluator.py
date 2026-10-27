"""The shared evaluator for Assignment 6 source and target expressions."""

from __future__ import annotations

from typing import Any

from . import source_ast as source
from .target_ast import App, Lam, Term, Var
from .target_reducer import TargetEvaluation, evaluate_target


class SourceEvaluationError(Exception):
    """Base class for source-language evaluation errors."""


class UnboundVariableError(SourceEvaluationError):
    pass


class InvalidApplicationError(SourceEvaluationError):
    pass


class SharedEvaluator(source.D0ExpVisitor[source.d0val]):
    """Evaluate source ASTs using lexical environments and call by value."""

    def __init__(self, environment: source.d0env = source.ENVnil()) -> None:
        self.environment = environment

    def visit_int(self, expression: source.D0Eint) -> source.d0val:
        if expression.arg1 < 0:
            raise SourceEvaluationError("natural-number literal must be nonnegative")
        return source.D0Vint(expression.arg1)

    def visit_btf(self, expression: source.D0Ebtf) -> source.d0val:
        return source.D0Vbtf(expression.arg1)

    def visit_var(self, expression: source.D0Evar) -> source.d0val:
        value = source.d0env_search(self.environment, expression.arg1)
        if type(value) is source.D0V000:
            raise UnboundVariableError(f"unbound source variable: {expression.arg1}")
        return value

    def visit_lam(self, expression: source.D0Elam) -> source.d0val:
        return source.D0Vlam(self.environment, expression)

    def visit_fix(self, expression: source.D0Efix) -> source.d0val:
        return source.D0Vfix(self.environment, expression)

    def visit_app(self, expression: source.D0Eapp) -> source.d0val:
        function = expression.arg1.accept(self)
        argument = expression.arg2.accept(self)

        if isinstance(function, source.D0Vlam):
            abstraction = function.arg2
            environment = source.ENVcns(
                abstraction.arg1, argument, function.arg1
            )
            return abstraction.arg2.accept(SharedEvaluator(environment))

        if isinstance(function, source.D0Vfix):
            recursive = function.arg2
            environment = source.ENVcns(
                recursive.arg1, function, function.arg1
            )
            # This is intentionally added after the function binding: when
            # the names coincide, the parameter shadows the function name.
            environment = source.ENVcns(
                recursive.arg2, argument, environment
            )
            return recursive.arg3.accept(SharedEvaluator(environment))

        raise InvalidApplicationError(f"not a source function value: {function}")

    def visit_if0(self, expression: source.D0Eif0) -> source.d0val:
        condition = expression.arg1.accept(self)
        if not isinstance(condition, source.D0Vbtf):
            raise SourceEvaluationError("if condition must be Boolean")
        branch = expression.arg2 if condition.arg1 else expression.arg3
        return branch.accept(SharedEvaluator(self.environment))

    def visit_let(self, expression: source.D0Elet) -> source.d0val:
        value = expression.arg2.accept(self)
        environment = source.ENVcns(expression.arg1, value, self.environment)
        return expression.arg3.accept(SharedEvaluator(environment))

    def visit_pair(self, expression: source.D0Epair) -> source.d0val:
        first = expression.arg1.accept(self)
        second = expression.arg2.accept(self)
        return source.D0Vpair(first, second)

    def visit_pfst(self, expression: source.D0Epfst) -> source.d0val:
        pair = expression.arg1.accept(self)
        if not isinstance(pair, source.D0Vpair):
            raise SourceEvaluationError("fst expects a pair")
        return pair.arg1

    def visit_psnd(self, expression: source.D0Epsnd) -> source.d0val:
        pair = expression.arg1.accept(self)
        if not isinstance(pair, source.D0Vpair):
            raise SourceEvaluationError("snd expects a pair")
        return pair.arg2

    def visit_op1(self, expression: source.D0Eop1) -> source.d0val:
        if expression.name != "not":
            raise SourceEvaluationError(f"unsupported unary operator: {expression.name}")
        value = expression.arg1.accept(self)
        if not isinstance(value, source.D0Vbtf):
            raise SourceEvaluationError("not expects a Boolean")
        return source.D0Vbtf(not value.arg1)

    def visit_op2(self, expression: source.D0Eop2) -> source.d0val:
        if expression.name == "and":
            left = expression.arg1.accept(self)
            if not isinstance(left, source.D0Vbtf):
                raise SourceEvaluationError("and expects Boolean operands")
            if not left.arg1:
                return source.D0Vbtf(False)
            right = expression.arg2.accept(self)
            if not isinstance(right, source.D0Vbtf):
                raise SourceEvaluationError("and expects Boolean operands")
            return source.D0Vbtf(right.arg1)

        if expression.name == "or":
            left = expression.arg1.accept(self)
            if not isinstance(left, source.D0Vbtf):
                raise SourceEvaluationError("or expects Boolean operands")
            if left.arg1:
                return source.D0Vbtf(True)
            right = expression.arg2.accept(self)
            if not isinstance(right, source.D0Vbtf):
                raise SourceEvaluationError("or expects Boolean operands")
            return source.D0Vbtf(right.arg1)

        left = expression.arg1.accept(self)
        right = expression.arg2.accept(self)
        if not isinstance(left, source.D0Vint) or not isinstance(right, source.D0Vint):
            raise SourceEvaluationError("numeric operator expects natural numbers")

        match expression.name:
            case "+":
                return source.D0Vint(left.arg1 + right.arg1)
            case "-":
                return source.D0Vint(max(left.arg1 - right.arg1, 0))
            case "*":
                return source.D0Vint(left.arg1 * right.arg1)
            case "<":
                return source.D0Vbtf(left.arg1 < right.arg1)
            case "<=":
                return source.D0Vbtf(left.arg1 <= right.arg1)
            case ">":
                return source.D0Vbtf(left.arg1 > right.arg1)
            case ">=":
                return source.D0Vbtf(left.arg1 >= right.arg1)
            case "==":
                return source.D0Vbtf(left.arg1 == right.arg1)
            case "!=":
                return source.D0Vbtf(left.arg1 != right.arg1)
            case _:
                raise SourceEvaluationError(f"unsupported binary operator: {expression.name}")


def evaluate_source(expression: source.d0exp) -> source.d0val:
    """Evaluate a source AST using the required source-language semantics."""
    return expression.accept(SharedEvaluator())


def evaluate(expression: Any, max_steps: int | None = None) -> source.d0val | TargetEvaluation:
    """Evaluate either a source AST or a target term.

    Source evaluation is unbounded and returns an Assignment 5 value.  Target
    evaluation requires a nonnegative beta-step budget and returns a bounded
    ``TargetEvaluation`` result.
    """
    if isinstance(expression, (Var, Lam, App)):
        if max_steps is None:
            raise ValueError("target evaluation requires max_steps")
        return evaluate_target(expression, max_steps)
    if isinstance(expression, source.D0E000):
        if max_steps is not None:
            raise ValueError("source evaluation does not use a beta-step budget")
        return evaluate_source(expression)
    raise TypeError(f"unsupported expression type: {type(expression).__name__}")


__all__ = [
    "InvalidApplicationError",
    "SharedEvaluator",
    "SourceEvaluationError",
    "UnboundVariableError",
    "evaluate",
    "evaluate_source",
]
