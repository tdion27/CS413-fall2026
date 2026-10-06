"""Application state model for the LAMBDA MVC front-end.

The model has no Flask, HTTP, template, or browser dependencies.  It owns the
state transitions that must remain true regardless of which view or controller
invokes them.
"""

from __future__ import annotations

from dataclasses import dataclass

from backend import Artifact, BackendResult


MAX_SOURCE_CHARS = 100_000


class ModelStateError(RuntimeError):
    """Raised when an operation violates an application-state rule."""


class SourceValidationError(ValueError):
    """Raised for rejected source content while preserving pending edits."""


@dataclass(frozen=True)
class SourceDocument:
    name: str
    text: str
    revision: int


class ApplicationModel:
    """Own applied source, pending edits, operation results, and artifacts."""

    def __init__(self, max_source_chars: int = MAX_SOURCE_CHARS) -> None:
        self.max_source_chars = max_source_chars
        self.applied_source: SourceDocument | None = None
        self.pending_name = "Manual input"
        self.pending_text = ""
        self.pending_error: str | None = None
        self.busy = False
        self.results: list[BackendResult] = []
        self.artifact: Artifact | None = None
        self._next_revision = 1

    @property
    def source_name(self) -> str | None:
        return self.applied_source.name if self.applied_source else None

    @property
    def source_text(self) -> str | None:
        return self.applied_source.text if self.applied_source else None

    @property
    def source_revision(self) -> int | None:
        return self.applied_source.revision if self.applied_source else None

    @property
    def has_applied_source(self) -> bool:
        return self.applied_source is not None

    @property
    def has_unapplied_edits(self) -> bool:
        if self.applied_source is None:
            return bool(self.pending_text)
        return (
            self.pending_name != self.applied_source.name
            or self.pending_text != self.applied_source.text
        )

    @property
    def execute_available(self) -> bool:
        return (
            self.applied_source is not None
            and not self.has_unapplied_edits
            and self.artifact is not None
            and self.artifact.source_revision == self.applied_source.revision
        )

    def choose_manual_input(self) -> None:
        """Open a blank editor without applying a new source revision."""

        self._ensure_not_busy()
        self._ensure_no_unapplied_edits()
        self.pending_name = "Manual input"
        self.pending_text = ""
        self.pending_error = None

    def choose_source(self, name: str, text: str) -> None:
        """Select an upload or canned example and apply it immediately."""

        self._ensure_not_busy()
        self._ensure_no_unapplied_edits()
        self.pending_name = name
        self.pending_text = text
        try:
            self._validate_source(text)
        except SourceValidationError as exc:
            self.pending_error = str(exc)
            raise
        self._apply_validated_source(name, text)

    def edit_pending_source(self, text: str, name: str | None = None) -> None:
        """Update the editor buffer; validation is deferred until Apply."""

        self._ensure_not_busy()
        if name is not None:
            self.pending_name = name
        self.pending_text = text
        self.pending_error = None

    def apply_changes(self) -> SourceDocument:
        """Validate and apply the editor buffer as a new source revision."""

        self._ensure_not_busy()
        try:
            self._validate_source(self.pending_text)
        except SourceValidationError as exc:
            self.pending_error = str(exc)
            raise
        return self._apply_validated_source(self.pending_name, self.pending_text)

    def discard_changes(self) -> None:
        """Restore the editor buffer to the applied source, if one exists."""

        self._ensure_not_busy()
        self.pending_error = None
        if self.applied_source is None:
            self.pending_name = "Manual input"
            self.pending_text = ""
        else:
            self.pending_name = self.applied_source.name
            self.pending_text = self.applied_source.text

    def begin_operation(self) -> int:
        """Reserve the model for one backend operation and return its revision."""

        self._ensure_not_busy()
        if self.applied_source is None:
            raise ModelStateError("Apply a source before running an operation.")
        if self.has_unapplied_edits:
            raise ModelStateError("Apply or discard edits before running an operation.")
        self.busy = True
        return self.applied_source.revision

    def complete_operation(self, result: BackendResult) -> None:
        """Store a result and release the busy reservation.

        Results for an old revision cannot be attached to the current model.
        The busy flag is released even when the result is unsuccessful.
        """

        try:
            if self.applied_source is None:
                raise ModelStateError("Cannot store a result without applied source.")
            if result.source_revision != self.applied_source.revision:
                raise ModelStateError("Cannot store a result from an older source revision.")
            if result.artifact is not None:
                if result.artifact.source_revision != self.applied_source.revision:
                    raise ModelStateError("Cannot store an artifact from an older source revision.")
            self.results.append(result)
            if result.artifact is not None:
                self.artifact = result.artifact
        finally:
            self.busy = False

    def fail_operation(self) -> None:
        """Release the busy reservation after a controller/backend failure."""

        self.busy = False

    def _apply_validated_source(self, name: str, text: str) -> SourceDocument:
        document = SourceDocument(name=name or "Unnamed source", text=text, revision=self._next_revision)
        self._next_revision += 1
        self.applied_source = document
        self.pending_name = document.name
        self.pending_text = document.text
        self.pending_error = None
        self.results.clear()
        self.artifact = None
        return document

    def _validate_source(self, text: str) -> None:
        if not isinstance(text, str):
            raise SourceValidationError("Source must be text.")
        if not text.strip():
            raise SourceValidationError("Source cannot be empty or whitespace-only.")
        if len(text) > self.max_source_chars:
            raise SourceValidationError(
                f"Source exceeds the {self.max_source_chars}-character limit."
            )

    def _ensure_not_busy(self) -> None:
        if self.busy:
            raise ModelStateError("The application is busy; try again when the operation finishes.")

    def _ensure_no_unapplied_edits(self) -> None:
        if self.has_unapplied_edits:
            raise ModelStateError("Apply or discard edits before replacing the source.")
