"""Backend contract for the LAMBDA MVC application.

This module contains framework-independent data types and a protocol.  It does
not parse or evaluate LAMBDA expressions; those responsibilities belong to a
concrete backend adapter.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Any, Protocol


class Operation(str, Enum):
    """Operations exposed by the language-tool backend."""

    LINT = "lint"
    INTERPRET = "interpret"
    TYPECHECK = "typecheck"
    COMPILE = "compile"
    EXECUTE = "execute"


class ResultStatus(str, Enum):
    """Outcome categories visible to the model and view."""

    SUCCESS = "success"
    INVALID_INPUT = "invalid-input"
    LANGUAGE_ERROR = "language-error"
    RUNTIME_ERROR = "runtime-error"
    BACKEND_FAILURE = "backend-failure"
    NOT_IMPLEMENTED = "not-implemented"


@dataclass(frozen=True)
class Artifact:
    """Compiler output that can later be consumed by Execute.

    The revision is part of the artifact identity.  A controller/model must
    reject an artifact whose revision does not match the current applied
    source, and Execute must consume this payload without recompiling.
    """

    source_revision: int
    kind: str
    payload: Any


@dataclass(frozen=True)
class BackendResult:
    """A revision-aware result returned by every backend operation."""

    operation: Operation
    source_revision: int
    status: ResultStatus
    message: str
    value: Any = None
    artifact: Artifact | None = None

    @property
    def succeeded(self) -> bool:
        """Whether this result represents successful completed work."""

        return self.status is ResultStatus.SUCCESS


class Backend(Protocol):
    """Replaceable language-tool interface used by the controller/model."""

    def lint(self, source: str, source_revision: int) -> BackendResult:
        """Check free variables without evaluating the source."""

    def interpret(self, source: str, source_revision: int) -> BackendResult:
        """Evaluate source with an empty environment."""

    def typecheck(self, source: str, source_revision: int) -> BackendResult:
        """Run type checking or report that it is unavailable."""

    def compile(self, source: str, source_revision: int) -> BackendResult:
        """Produce an artifact or report that compilation is unavailable."""

    def execute(self, artifact: Artifact | None, source_revision: int) -> BackendResult:
        """Execute an artifact produced for the current source revision."""
