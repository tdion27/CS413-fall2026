"""Compositional compiler from extended LAMBDA source ASTs to pure terms."""

from __future__ import annotations

from . import encodings
from . import source_ast as source
from .target_ast import App, Lam, Term, Var, all_names, free_vars, fresh_name


class CompilationError(Exception):
    """Raised when a source expression is outside the required language."""


def _source_names(expression: source.d0exp) -> set[str]:
    """Collect every source identifier, including bound and free names."""
    if isinstance(expression, source.D0Eint | source.D0Ebtf):
        return set()
    if isinstance(expression, source.D0Evar):
        return {expression.arg1}
    if isinstance(expression, source.D0Elam):
        return {expression.arg1} | _source_names(expression.arg2)
    if isinstance(expression, source.D0Efix):
        return {
            expression.arg1,
            expression.arg2,
            *_source_names(expression.arg3),
        }
    if isinstance(expression, source.D0Eapp):
        return _source_names(expression.arg1) | _source_names(expression.arg2)
    if isinstance(expression, source.D0Eif0):
        return (
            _source_names(expression.arg1)
            | _source_names(expression.arg2)
            | _source_names(expression.arg3)
        )
    if isinstance(expression, source.D0Elet):
        return {
            expression.arg1,
            *_source_names(expression.arg2),
            *_source_names(expression.arg3),
        }
    if isinstance(expression, source.D0Epair):
        return _source_names(expression.arg1) | _source_names(expression.arg2)
    if isinstance(expression, source.D0Epfst | source.D0Epsnd):
        return _source_names(expression.arg1)
    if isinstance(expression, source.D0Eop1):
        return _source_names(expression.arg1)
    if isinstance(expression, source.D0Eop2):
        return _source_names(expression.arg1) | _source_names(expression.arg2)
    raise CompilationError(f"unsupported source expression: {type(expression).__name__}")


class Compiler(source.D0ExpVisitor[Term]):
    """Visitor implementing the source-to-target translation rules."""

    def __init__(self, used_names: set[str]) -> None:
        self.used_names = used_names

    def _fresh(self, hint: str) -> str:
        name = fresh_name(hint, self.used_names)
        self.used_names.add(name)
        return name

    def visit_int(self, expression: source.D0Eint) -> Term:
        if expression.arg1 < 0:
            raise CompilationError(
                f"unsupported negative natural-number literal: {expression.arg1}"
            )
        return encodings.numeral(expression.arg1)

    def visit_btf(self, expression: source.D0Ebtf) -> Term:
        return encodings.true() if expression.arg1 else encodings.false()

    def visit_var(self, expression: source.D0Evar) -> Term:
        return Var(expression.arg1)

    def visit_lam(self, expression: source.D0Elam) -> Term:
        return Lam(expression.arg1, expression.arg2.accept(self))

    def visit_app(self, expression: source.D0Eapp) -> Term:
        return App(expression.arg1.accept(self), expression.arg2.accept(self))

    def visit_let(self, expression: source.D0Elet) -> Term:
        initializer = expression.arg2.accept(self)
        body = expression.arg3.accept(self)
        return App(Lam(expression.arg1, body), initializer)

    def visit_fix(self, expression: source.D0Efix) -> Term:
        body = expression.arg3.accept(self)
        function = Lam(expression.arg1, Lam(expression.arg2, body))
        return App(encodings.z_combinator(), function)

    def visit_if0(self, expression: source.D0Eif0) -> Term:
        condition = expression.arg1.accept(self)
        true_branch = expression.arg2.accept(self)
        false_branch = expression.arg3.accept(self)
        true_parameter = self._fresh("u")
        false_parameter = self._fresh("v")
        return App(
            App(
                App(
                    condition,
                    Lam(true_parameter, true_branch),
                ),
                Lam(false_parameter, false_branch),
            ),
            encodings.identity(),
        )

    def visit_pair(self, expression: source.D0Epair) -> Term:
        return App(
            App(
                encodings.pair(),
                expression.arg1.accept(self),
            ),
            expression.arg2.accept(self),
        )

    def visit_pfst(self, expression: source.D0Epfst) -> Term:
        return App(encodings.first_projection(), expression.arg1.accept(self))

    def visit_psnd(self, expression: source.D0Epsnd) -> Term:
        return App(encodings.second_projection(), expression.arg1.accept(self))

    def visit_op1(self, expression: source.D0Eop1) -> Term:
        if expression.name != "not":
            raise CompilationError(f"unsupported unary operator: {expression.name}")
        return App(encodings.negation(), expression.arg1.accept(self))

    def visit_op2(self, expression: source.D0Eop2) -> Term:
        if expression.name == "and":
            left = expression.arg1.accept(self)
            right = expression.arg2.accept(self)
            selected_true = self._fresh("and_true")
            selected_false = self._fresh("and_false")
            return App(
                App(
                    App(left, Lam(selected_true, right)),
                    Lam(selected_false, encodings.false()),
                ),
                encodings.identity(),
            )

        if expression.name == "or":
            left = expression.arg1.accept(self)
            right = expression.arg2.accept(self)
            selected_true = self._fresh("or_true")
            selected_false = self._fresh("or_false")
            return App(
                App(
                    App(left, Lam(selected_true, encodings.true())),
                    Lam(selected_false, right),
                ),
                encodings.identity(),
            )

        builders = {
            "+": encodings.addition,
            "-": encodings.subtraction,
            "*": encodings.multiplication,
            "<": encodings.less_than,
            "<=": encodings.less_equal,
            ">": encodings.greater_than,
            ">=": encodings.greater_equal,
            "==": encodings.equal,
            "!=": encodings.not_equal,
        }
        builder = builders.get(expression.name)
        if builder is None:
            raise CompilationError(f"unsupported binary operator: {expression.name}")
        return App(
            App(builder(), expression.arg1.accept(self)),
            expression.arg2.accept(self),
        )


def compile_expr(expression: source.d0exp) -> Term:
    """Compile a source expression without evaluating it."""
    compiler = Compiler(_source_names(expression))
    return expression.accept(compiler)


def target_is_pure(term: Term) -> bool:
    """Return whether a term contains only the three target constructors."""
    if isinstance(term, Var):
        return True
    if isinstance(term, Lam):
        return target_is_pure(term.body)
    if isinstance(term, App):
        return target_is_pure(term.fn) and target_is_pure(term.arg)
    return False


__all__ = [
    "CompilationError",
    "Compiler",
    "compile_expr",
    "target_is_pure",
]

