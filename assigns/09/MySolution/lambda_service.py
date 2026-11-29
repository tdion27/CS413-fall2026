"""Service adapter: a thin, JSON-RPC-agnostic wrapper around LAMBDA3.

This layer knows nothing about HTTP or JSON-RPC envelopes. It takes
already-validated source text, calls the provided LAMBDA3 operations, and
returns plain strings. Language errors are translated into small exception
types that carry only client-safe diagnostics (no tracebacks, no paths).
Anything else that goes wrong propagates unchanged so the caller can log it
and report a generic internal error.

No generated code is ever executed here.
"""

import contextlib
import io
import multiprocessing
import sys

import lambda_path  # noqa: F401  (puts LAMBDA3/ on sys.path)
import lambda3 as L

COMPILE_TARGETS = ("python", "javascript")
INTERPRET_TIMEOUT_SECONDS = 5
WORKER_RECURSION_LIMIT = 10_000


class LambdaServiceError(Exception):
    """Base class for language errors that are reported to the client."""


class LambdaSyntaxFailure(LambdaServiceError):
    """The source could not be parsed. Position is one-based."""

    def __init__(self, line: int | None, column: int | None, detail: str):
        super().__init__(detail)
        self.line = line
        self.column = column
        self.detail = detail


class LambdaTypeFailure(LambdaServiceError):
    """The source parsed but does not type-check (e.g. unbound variable)."""

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class ExecutionTimeout(LambdaServiceError):
    """Interpretation exceeded its deadline and the worker was terminated.

    A timeout does not prove that the program fails to terminate.
    """

    def __init__(self, timeout_seconds: float):
        super().__init__(f"execution exceeded {timeout_seconds} seconds")
        self.timeout_seconds = timeout_seconds


def parse_and_typecheck(source: str):
    """Return (expression, type) or raise a LambdaServiceError subclass."""
    try:
        return L.d0exp_parse_and_typecheck(source)
    except L.LambdaSyntaxError as error:
        raise LambdaSyntaxFailure(
            error.lineno, error.offset, error.msg or "syntax error"
        ) from None
    except L.TypeCheckError as error:
        raise LambdaTypeFailure(str(error)) from None


def typecheck(source: str) -> dict:
    """lambda.typecheck: {"type": <formatted type>}."""
    _, typ = parse_and_typecheck(source)
    return {"type": L.format_type(typ)}


def evaluate(source: str) -> dict:
    """Parse, type-check, evaluate, and format. Runs in the calling process.

    Evaluation can be slow or non-terminating, so the RPC layer runs this
    function under a hard deadline in a separate process. Text written by
    LAMBDA3 `print` is discarded.
    """
    expression, typ = parse_and_typecheck(source)
    with contextlib.redirect_stdout(io.StringIO()):
        value = L.d0exp_evaluate(expression)
        formatted = L.d0val_format(value)
    return {"type": L.format_type(typ), "value": formatted}


def _worker_main(source: str, conn) -> None:
    """Child-process entry point: evaluate and send back one plain message.

    Only plain tuples of strings/ints cross the pipe, never exceptions or
    LAMBDA3 values (closures and environments are not serializable and must
    not leak).
    """
    try:
        # The interpreter is recursive; allow deeper programs than the default.
        sys.setrecursionlimit(WORKER_RECURSION_LIMIT)
        try:
            message = ("ok", evaluate(source))
        except LambdaSyntaxFailure as error:
            message = ("syntax", error.line, error.column, error.detail)
        except LambdaTypeFailure as error:
            message = ("type", error.detail)
        except BaseException as error:  # noqa: BLE001 - reported, never raised
            message = ("error", f"{type(error).__name__}: {error}")
        conn.send(message)
    finally:
        conn.close()


def interpret(source: str, timeout: float | None = None) -> dict:
    """lambda.interpret: {"type": ..., "value": ...} under a hard deadline.

    The source is parsed and type-checked here first, so syntax and type
    errors are reported without starting a process. Evaluation then runs in a
    separate (spawned) process that is killed if it exceeds the deadline.
    Raises ExecutionTimeout on expiry. A worker that dies or fails
    unexpectedly raises RuntimeError, which the caller logs and reports as an
    internal error; its text is for server logs only.
    """
    if timeout is None:
        timeout = INTERPRET_TIMEOUT_SECONDS
    parse_and_typecheck(source)

    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=_worker_main, args=(source, sender), daemon=True)
    process.start()
    sender.close()  # parent's copy, so EOF is seen if the child dies
    try:
        if not receiver.poll(timeout):
            raise ExecutionTimeout(timeout)
        try:
            message = receiver.recv()
        except EOFError:
            raise RuntimeError(
                f"interpretation worker exited without a result "
                f"(exit code {_exit_code(process)})"
            ) from None
    finally:
        receiver.close()
        if process.is_alive():
            process.kill()
        process.join()

    kind = message[0]
    if kind == "ok":
        return message[1]
    if kind == "syntax":
        raise LambdaSyntaxFailure(message[1], message[2], message[3])
    if kind == "type":
        raise LambdaTypeFailure(message[1])
    raise RuntimeError(f"interpretation worker failed: {message[1]}")


def _exit_code(process) -> int | None:
    process.join(timeout=1)
    return process.exitcode


def compile_source(source: str, target: str) -> dict:
    """lambda.compile: {"target": ..., "code": ...}; code is not executed."""
    if target not in COMPILE_TARGETS:
        raise ValueError(f"unsupported target: {target!r}")
    expression, _ = parse_and_typecheck(source)
    if target == "python":
        code = L.d0exp_compile(expression)
    else:
        code = L.d0exp_compile_js(expression)
    return {"target": target, "code": code}
