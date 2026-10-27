"""Bounded observers for Church naturals, booleans, and pairs."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, TypeAlias

from . import encodings
from .target_ast import App, Lam, Term, Var
from .target_reducer import EvaluationStatus, evaluate_target


class ObservationStatus(Enum):
    COMPLETED = "completed"
    EXHAUSTED = "budget-exhausted"
    MALFORMED = "malformed-output"


@dataclass(frozen=True, slots=True)
class ObservationResult:
    status: ObservationStatus
    value: Any | None
    steps: int
    message: str | None = None


@dataclass(frozen=True, slots=True)
class PairObservationResult:
    status: ObservationStatus
    value: Any | None
    execution_steps: int
    observation_steps: int
    message: str | None = None


ExpectedKind: TypeAlias = str | tuple[str, "ExpectedKind", "ExpectedKind"]


def _validate_budget(budget: int) -> None:
    if budget < 0:
        raise ValueError("observation budgets must be nonnegative")


def _completed(value: Any, steps: int) -> ObservationResult:
    return ObservationResult(ObservationStatus.COMPLETED, value, steps)


def _malformed(steps: int, message: str) -> ObservationResult:
    return ObservationResult(ObservationStatus.MALFORMED, None, steps, message)


def _exhausted(steps: int) -> ObservationResult:
    return ObservationResult(ObservationStatus.EXHAUSTED, None, steps)


def _base_shape(term: Term, outer: str | None = None) -> bool:
    """Recognize ``lam c. lam z. z`` up to bound-name choice."""
    if not isinstance(term, Lam) or not isinstance(term.body, Lam):
        return False
    inner = term.body
    return isinstance(inner.body, Var) and inner.body.name == inner.name


def _decode_natural_shape(term: Term) -> int | None:
    if _base_shape(term):
        return 0

    if not isinstance(term, Lam) or not isinstance(term.body, Lam):
        return None
    step_name = term.name
    body = term.body.body
    if not isinstance(body, App):
        return None
    if not isinstance(body.fn, Var) or body.fn.name != step_name:
        return None

    tail_count = _decode_natural_shape(body.arg)
    if tail_count is None or tail_count >= 1_000_000:
        return None
    return 1 + tail_count


def observe_natural(value: Term, budget: int) -> ObservationResult:
    """Decode a Church natural using a pure finite-spine context."""
    _validate_budget(budget)
    step = Lam("tail", Lam("c", Lam("z", App(Var("c"), Var("tail")))))
    base = Lam("c", Lam("z", Var("z")))
    observed = App(App(value, step), base)
    reduction = evaluate_target(observed, budget)
    if reduction.status is EvaluationStatus.EXHAUSTED:
        return _exhausted(reduction.steps)
    assert reduction.value is not None
    decoded = _decode_natural_shape(reduction.value)
    if decoded is None:
        return _malformed(reduction.steps, "result is not a finite Church natural")
    return _completed(decoded, reduction.steps)


def observe_boolean(value: Term, budget: int) -> ObservationResult:
    """Decode a Church Boolean using two distinct closed marker values."""
    _validate_budget(budget)
    true_marker = Lam("true_marker", Var("true_marker"))
    false_marker = Lam("false_marker", Var("false_marker"))
    observed = App(App(value, true_marker), false_marker)
    reduction = evaluate_target(observed, budget)
    if reduction.status is EvaluationStatus.EXHAUSTED:
        return _exhausted(reduction.steps)
    assert reduction.value is not None
    if reduction.value == true_marker:
        return _completed(True, reduction.steps)
    if reduction.value == false_marker:
        return _completed(False, reduction.steps)
    return _malformed(reduction.steps, "result did not select a Boolean marker")


def _observe_value(
    value: Term,
    expected: ExpectedKind,
    budget: int,
) -> tuple[Any | None, ObservationStatus, int, str | None]:
    if expected == "num":
        result = observe_natural(value, budget)
        return result.value, result.status, result.steps, result.message
    if expected == "bool":
        result = observe_boolean(value, budget)
        return result.value, result.status, result.steps, result.message
    if (
        isinstance(expected, tuple)
        and len(expected) == 3
        and expected[0] == "pair"
    ):
        result = _observe_pair_value(value, expected[1], expected[2], budget)
        return result.value, result.status, result.observation_steps, result.message
    raise ValueError(f"unknown expected observation kind: {expected!r}")


def _observe_pair_value(
    pair_value: Term,
    first_kind: ExpectedKind,
    second_kind: ExpectedKind,
    budget: int,
) -> PairObservationResult:
    first_term = App(encodings.first_projection(), pair_value)
    first_reduction = evaluate_target(first_term, budget)
    if first_reduction.status is EvaluationStatus.EXHAUSTED:
        return PairObservationResult(
            ObservationStatus.EXHAUSTED,
            None,
            0,
            first_reduction.steps,
        )
    assert first_reduction.value is not None

    first, status, first_steps, message = _observe_value(
        first_reduction.value, first_kind, budget
    )
    if status is not ObservationStatus.COMPLETED:
        return PairObservationResult(status, None, 0, first_reduction.steps + first_steps, message)

    second_term = App(encodings.second_projection(), pair_value)
    second_reduction = evaluate_target(second_term, budget)
    if second_reduction.status is EvaluationStatus.EXHAUSTED:
        return PairObservationResult(
            ObservationStatus.EXHAUSTED,
            None,
            0,
            first_reduction.steps + first_steps + second_reduction.steps,
        )
    assert second_reduction.value is not None

    second, status, second_steps, message = _observe_value(
        second_reduction.value, second_kind, budget
    )
    total_observation_steps = (
        first_reduction.steps
        + first_steps
        + second_reduction.steps
        + second_steps
    )
    if status is not ObservationStatus.COMPLETED:
        return PairObservationResult(
            status, None, 0, total_observation_steps, message
        )
    return PairObservationResult(
        ObservationStatus.COMPLETED,
        (first, second),
        0,
        total_observation_steps,
    )


def observe_pair(
    term: Term,
    first_kind: ExpectedKind,
    second_kind: ExpectedKind,
    execution_budget: int,
    observation_budget: int,
) -> PairObservationResult:
    """Evaluate a pair, then decode both components through projections."""
    _validate_budget(execution_budget)
    _validate_budget(observation_budget)
    execution = evaluate_target(term, execution_budget)
    if execution.status is EvaluationStatus.EXHAUSTED:
        return PairObservationResult(
            ObservationStatus.EXHAUSTED,
            None,
            execution.steps,
            0,
        )
    assert execution.value is not None
    decoded = _observe_pair_value(
        execution.value, first_kind, second_kind, observation_budget
    )
    return PairObservationResult(
        decoded.status,
        decoded.value,
        execution.steps,
        decoded.observation_steps,
        decoded.message,
    )


__all__ = [
    "ExpectedKind",
    "ObservationResult",
    "ObservationStatus",
    "PairObservationResult",
    "observe_boolean",
    "observe_natural",
    "observe_pair",
]
