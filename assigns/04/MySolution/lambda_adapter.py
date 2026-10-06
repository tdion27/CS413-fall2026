"""Restricted source reader and concrete backend for ``lambda1.py``."""

from __future__ import annotations

import ast
from collections.abc import Callable
from typing import Any

import lambda1

from backend import Artifact, BackendResult, Operation, ResultStatus


MAX_SOURCE_CHARS = 100_000


class SourceFormatError(ValueError):
    """Raised when source is not an allowed constructor expression."""


class RestrictedConstructorReader:
    """Parse only the approved Python-constructor representation of d0exp."""

    _constructors: dict[str, tuple[int, Callable[..., lambda1.d0exp]]] = {
        "D0Eint": (1, lambda1.D0Eint),
        "D0Ebtf": (1, lambda1.D0Ebtf),
        "D0Eop1": (2, lambda1.D0Eop1),
        "D0Eop2": (3, lambda1.D0Eop2),
        "D0Evar": (1, lambda1.D0Evar),
        "D0Elam": (2, lambda1.D0Elam),
        "D0Efix": (3, lambda1.D0Efix),
        "D0Eapp": (2, lambda1.D0Eapp),
        "D0Eif0": (3, lambda1.D0Eif0),
        "D0Elet": (3, lambda1.D0Elet),
        "D0Epair": (2, lambda1.D0Epair),
        "D0Epfst": (1, lambda1.D0Epfst),
        "D0Epsnd": (1, lambda1.D0Epsnd),
    }

    def __init__(self, max_source_chars: int = MAX_SOURCE_CHARS) -> None:
        self.max_source_chars = max_source_chars

    def read(self, source: str) -> lambda1.d0exp:
        if not isinstance(source, str):
            raise SourceFormatError("Source must be text.")
        if not source.strip():
            raise SourceFormatError("Source cannot be empty or whitespace-only.")
        if len(source) > self.max_source_chars:
            raise SourceFormatError(
                f"Source exceeds the {self.max_source_chars}-character limit."
            )
        try:
            tree = ast.parse(source, mode="eval")
        except SyntaxError as exc:
            raise SourceFormatError(f"Invalid constructor expression: {exc.msg}.") from exc
        return self._expression(tree.body)

    def _expression(self, node: ast.AST) -> lambda1.d0exp:
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            raise SourceFormatError("Only approved constructor calls are allowed.")
        if node.keywords:
            raise SourceFormatError("Constructor keyword arguments are not allowed.")
        name = node.func.id
        specification = self._constructors.get(name)
        if specification is None:
            raise SourceFormatError(f"Unsupported constructor: {name}.")
        arity, constructor = specification
        if len(node.args) != arity:
            raise SourceFormatError(
                f"{name} expects {arity} positional argument(s), got {len(node.args)}."
            )

        args = [self._argument(name, index, child) for index, child in enumerate(node.args)]
        return constructor(*args)

    def _argument(self, constructor: str, index: int, node: ast.AST) -> Any:
        if constructor == "D0Eint" and index == 0:
            return self._integer(node)
        if constructor == "D0Ebtf" and index == 0:
            if isinstance(node, ast.Constant) and type(node.value) is bool:
                return node.value
            raise SourceFormatError("D0Ebtf requires a Boolean literal.")
        if constructor in {"D0Eop1", "D0Eop2"} and index == 0:
            return self._string(node, "operator")
        if constructor in {"D0Evar", "D0Elam", "D0Efix", "D0Elet"}:
            if constructor == "D0Efix" and index in {0, 1}:
                return self._string(node, "variable name")
            if constructor in {"D0Elam", "D0Elet"} and index == 0:
                return self._string(node, "variable name")
            if constructor == "D0Evar" and index == 0:
                return self._string(node, "variable name")
        return self._expression(node)

    @staticmethod
    def _string(node: ast.AST, label: str) -> str:
        if isinstance(node, ast.Constant) and type(node.value) is str:
            return node.value
        raise SourceFormatError(f"Expected a {label} string literal.")

    @staticmethod
    def _integer(node: ast.AST) -> int:
        if isinstance(node, ast.Constant) and type(node.value) is int:
            return node.value
        if (
            isinstance(node, ast.UnaryOp)
            and isinstance(node.op, ast.USub)
            and isinstance(node.operand, ast.Constant)
            and type(node.operand.value) is int
        ):
            return -node.operand.value
        raise SourceFormatError("D0Eint requires an integer literal.")


def _contains_error_value(value: lambda1.d0val) -> bool:
    """Detect the interpreter's error sentinel, including nested pairs."""

    if type(value) is lambda1.D0V000:
        return True
    if isinstance(value, lambda1.D0Vpair):
        return _contains_error_value(value.arg1) or _contains_error_value(value.arg2)
    return False


class LambdaBackend:
    """Adapter exposing lambda1 through the application backend contract."""

    def __init__(self, reader: RestrictedConstructorReader | None = None) -> None:
        self.reader = reader or RestrictedConstructorReader()

    def lint(self, source: str, source_revision: int) -> BackendResult:
        try:
            expression = self.reader.read(source)
            free_variables = lambda1.d0exp_fvset(expression)
        except SourceFormatError as exc:
            return self._failure(Operation.LINT, source_revision, ResultStatus.INVALID_INPUT, str(exc))
        except Exception as exc:
            return self._failure(
                Operation.LINT,
                source_revision,
                ResultStatus.BACKEND_FAILURE,
                f"Lint backend failure: {exc}",
            )

        if free_variables:
            names = ", ".join(sorted(free_variables))
            return BackendResult(
                Operation.LINT,
                source_revision,
                ResultStatus.LANGUAGE_ERROR,
                f"Undeclared variables: {names}.",
                value=free_variables,
            )
        return BackendResult(
            Operation.LINT,
            source_revision,
            ResultStatus.SUCCESS,
            "No free variables found.",
            value=free_variables,
        )

    def interpret(self, source: str, source_revision: int) -> BackendResult:
        try:
            expression = self.reader.read(source)
        except SourceFormatError as exc:
            return self._failure(
                Operation.INTERPRET, source_revision, ResultStatus.INVALID_INPUT, str(exc)
            )

        try:
            value = lambda1.d0exp_evaluate(expression, lambda1.ENVnil())
        except (ArithmeticError, TypeError, ValueError, RecursionError) as exc:
            return self._failure(
                Operation.INTERPRET,
                source_revision,
                ResultStatus.RUNTIME_ERROR,
                f"Interpretation failed: {type(exc).__name__}: {exc}",
            )
        except Exception as exc:
            return self._failure(
                Operation.INTERPRET,
                source_revision,
                ResultStatus.BACKEND_FAILURE,
                f"Interpret backend failure: {type(exc).__name__}: {exc}",
            )

        if _contains_error_value(value):
            return self._failure(
                Operation.INTERPRET,
                source_revision,
                ResultStatus.RUNTIME_ERROR,
                f"Interpretation returned an error value: {value}",
                value=value,
            )
        return BackendResult(
            Operation.INTERPRET,
            source_revision,
            ResultStatus.SUCCESS,
            str(value),
            value=value,
        )

    def typecheck(self, source: str, source_revision: int) -> BackendResult:
        return BackendResult(
            Operation.TYPECHECK,
            source_revision,
            ResultStatus.NOT_IMPLEMENTED,
            "Type checking is not yet implemented.",
        )

    def compile(self, source: str, source_revision: int) -> BackendResult:
        return BackendResult(
            Operation.COMPILE,
            source_revision,
            ResultStatus.NOT_IMPLEMENTED,
            "Compilation is not yet implemented; no generated artifact exists.",
        )

    def execute(self, artifact: Artifact | None, source_revision: int) -> BackendResult:
        if artifact is None:
            return self._failure(
                Operation.EXECUTE,
                source_revision,
                ResultStatus.NOT_IMPLEMENTED,
                "Execute is unavailable because no generated code artifact exists.",
            )
        if artifact.source_revision != source_revision:
            return self._failure(
                Operation.EXECUTE,
                source_revision,
                ResultStatus.INVALID_INPUT,
                "Execute rejected an artifact from an older source revision.",
            )
        return self._failure(
            Operation.EXECUTE,
            source_revision,
            ResultStatus.NOT_IMPLEMENTED,
            "Generated-code execution is not yet implemented.",
        )

    @staticmethod
    def _failure(
        operation: Operation,
        source_revision: int,
        status: ResultStatus,
        message: str,
        value: Any = None,
    ) -> BackendResult:
        return BackendResult(operation, source_revision, status, message, value=value)

