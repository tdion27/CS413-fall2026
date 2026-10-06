"""HTTP controller for the LAMBDA MVC front-end."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from dataclasses import dataclass

from flask import Request, request

from backend import Backend, Operation
from model import ApplicationModel, ModelStateError, SourceValidationError

from .view import render_index


@dataclass(frozen=True)
class Notice:
    kind: str
    text: str


class Controller:
    """Translate browser requests into model transitions and backend calls."""

    OPERATION_TIMEOUT_SECONDS = 5

    CANNED_SOURCES = {
        "factorial": (
            "Factorial",
            'D0Elet("fact", D0Efix("f", "n", '
            'D0Eif0(D0Eop2("==", D0Evar("n"), D0Eint(0)), D0Eint(1), '
            'D0Eop2("*", D0Evar("n"), D0Eapp(D0Evar("f"), '
            'D0Eop2("-", D0Evar("n"), D0Eint(1)))))), '
            'D0Eapp(D0Evar("fact"), D0Eint(5)))',
        ),
        "fibonacci": (
            "Fibonacci",
            'D0Elet("fib", D0Efix("f", "n", '
            'D0Eif0(D0Eop2("<=", D0Evar("n"), D0Eint(0)), D0Eint(0), '
            'D0Eif0(D0Eop2("==", D0Evar("n"), D0Eint(1)), D0Eint(1), '
            'D0Eop2("+", D0Eapp(D0Evar("f"), D0Eop2("-", D0Evar("n"), D0Eint(1))), '
            'D0Eapp(D0Evar("f"), D0Eop2("-", D0Evar("n"), D0Eint(2))))))), '
            'D0Eapp(D0Evar("fib"), D0Eint(8)))',
        ),
    }

    def __init__(self, model: ApplicationModel, backend: Backend) -> None:
        self.model = model
        self.backend = backend

    def handle_request(self):
        notice: Notice | None = None
        if request.method == "POST":
            notice = self._dispatch(request)
        return render_index(self.model, notice)

    def _dispatch(self, http_request: Request) -> Notice | None:
        if "operation" in http_request.form:
            command = "operation"
        elif "apply" in http_request.form:
            command = "apply"
        elif "discard" in http_request.form:
            command = "discard"
        elif "load" in http_request.form:
            command = "load"
        else:
            command = http_request.form.get("command", "")
        try:
            if command in {"apply", "discard", "operation", "load"}:
                self._sync_editor(http_request)
            if command == "apply":
                document = self.model.apply_changes()
                return Notice("success", f"Applied {document.name} at revision {document.revision}.")
            if command == "discard":
                self.model.discard_changes()
                return Notice("success", "Discarded unapplied edits.")
            if command == "load":
                return self._load_source(http_request)
            if command == "operation":
                return self._run_operation(http_request.form.get("operation", ""))
            return Notice("error", "Unknown request.")
        except (ModelStateError, SourceValidationError) as exc:
            return Notice("error", str(exc))

    def _sync_editor(self, http_request: Request) -> None:
        if "source_text" in http_request.form:
            self.model.edit_pending_source(
                http_request.form.get("source_text", ""),
                http_request.form.get("source_name") or self.model.pending_name,
            )

    def _load_source(self, http_request: Request) -> Notice:
        choice = http_request.form.get("source_choice", "manual")
        if choice == "manual":
            self.model.choose_manual_input()
            return Notice("success", "Manual input is ready. Enter code, then apply it.")
        if choice in self.CANNED_SOURCES:
            name, source = self.CANNED_SOURCES[choice]
            self.model.choose_source(name, source)
            return Notice("success", f"Loaded {name} at revision {self.model.source_revision}.")
        if choice == "file":
            uploaded = http_request.files.get("source_file")
            if uploaded is None or not uploaded.filename:
                return Notice("error", "Choose a UTF-8 source file first.")
            raw = uploaded.read()
            try:
                source = raw.decode("utf-8")
            except UnicodeDecodeError:
                self.model.pending_name = uploaded.filename
                self.model.pending_error = "The uploaded file is not valid UTF-8."
                return Notice("error", self.model.pending_error)
            self.model.choose_source(uploaded.filename, source)
            return Notice("success", f"Loaded {uploaded.filename} at revision {self.model.source_revision}.")
        return Notice("error", "Unknown source choice.")

    def _run_operation(self, operation_name: str) -> Notice:
        try:
            operation = Operation(operation_name)
        except ValueError:
            return Notice("error", "Unknown backend operation.")
        revision = self.model.begin_operation()
        executor = ThreadPoolExecutor(max_workers=1)
        timed_out = False
        try:
            future = executor.submit(self._invoke_backend, operation, revision)
            result = future.result(timeout=self.OPERATION_TIMEOUT_SECONDS)
            self.model.complete_operation(result)
            return Notice(result.status.value, f"{operation.value.title()}: {result.message}")
        except FutureTimeoutError:
            timed_out = True
            future.cancel()
            self.model.fail_operation()
            return Notice(
                "backend-failure",
                f"{operation.value.title()} timed out after {self.OPERATION_TIMEOUT_SECONDS} seconds; retry is available.",
            )
        except Exception as exc:
            self.model.fail_operation()
            return Notice("backend-failure", f"Backend failure: {type(exc).__name__}: {exc}")
        finally:
            executor.shutdown(wait=not timed_out, cancel_futures=timed_out)

    def _invoke_backend(self, operation: Operation, revision: int):
        source = self.model.source_text or ""
        if operation is Operation.LINT:
            return self.backend.lint(source, revision)
        if operation is Operation.INTERPRET:
            return self.backend.interpret(source, revision)
        if operation is Operation.TYPECHECK:
            return self.backend.typecheck(source, revision)
        if operation is Operation.COMPILE:
            return self.backend.compile(source, revision)
        return self.backend.execute(self.model.artifact, revision)
