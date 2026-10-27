"""Weak, left-to-right call-by-value evaluation for target terms."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .target_ast import App, Lam, Term, free_vars, substitute


class TargetEvaluationError(Exception):
    """Base class for target evaluation errors."""


class OpenTermError(TargetEvaluationError):
    """Raised when execution is requested for a term with free variables."""


class NotAFunctionError(TargetEvaluationError):
    """Raised when a completed application has a non-lambda function value."""


class EvaluationStatus(Enum):
    COMPLETED = "completed"
    EXHAUSTED = "budget-exhausted"


@dataclass(frozen=True, slots=True)
class TargetEvaluation:
    status: EvaluationStatus
    value: Term | None
    steps: int


def evaluate_target(term: Term, max_steps: int) -> TargetEvaluation:
    """Evaluate a closed target term with at most *max_steps* beta steps.

    Evaluation is weak: lambda bodies are never evaluated.  Applications are
    traversed left-to-right, and only application of a lambda to a lambda
    value consumes a beta-value step.  The input term is never modified.
    """
    if max_steps < 0:
        raise ValueError("max_steps must be nonnegative")
    if free_vars(term):
        raise OpenTermError(
            f"target execution requires a closed term; free variables: "
            f"{sorted(free_vars(term))}"
        )

    steps = 0
    current = term
    value: Lam | None = None
    # Frames preserve the required function-then-argument traversal without
    # consuming Python's call stack during long or divergent reductions.
    frames: list[tuple[str, App, Lam | None]] = []

    while True:
        if isinstance(current, Lam):
            value = current
        elif isinstance(current, App):
            frames.append(("function", current, None))
            current = current.fn
            continue
        else:
            raise TargetEvaluationError(
                f"unexpected target term during evaluation: {type(current).__name__}"
            )

        if not frames:
            assert value is not None
            return TargetEvaluation(EvaluationStatus.COMPLETED, value, steps)

        frame_kind, application, function_value = frames.pop()
        if frame_kind == "function":
            assert value is not None
            if not isinstance(value, Lam):
                raise NotAFunctionError(f"target application is not a lambda: {value}")
            frames.append(("argument", application, value))
            current = application.arg
            continue

        assert frame_kind == "argument"
        assert function_value is not None
        assert value is not None
        if steps >= max_steps:
            return TargetEvaluation(EvaluationStatus.EXHAUSTED, None, steps)
        steps += 1
        current = substitute(function_value.body, function_value.name, value)


__all__ = [
    "EvaluationStatus",
    "OpenTermError",
    "TargetEvaluation",
    "TargetEvaluationError",
    "NotAFunctionError",
    "evaluate_target",
]
