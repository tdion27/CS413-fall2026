# AI Transcript

## AI tools used

- **Claude Code** (Anthropic's CLI coding agent), model **Claude Sonnet 5.5**
  (`claude-sonnet-5-5`), run inside this repository. It read the assignment and
  the provided files, wrote the code and documents in `MySolution/`, and ran
  commands (tests, a local server, curl) in the terminal.
- No other AI tool was used.

## How the work was organised

My first prompt asked the assistant to read `Assign07.md`, produce a step-by-step plan, and
then carry out one step at a time, showing me the result of each step for approval
before starting the next. Quoted from that request: "We will do each step
one-by-one, and you will show me the diff after completing each step for me to
approve before moving to the next."

The assistant proposed a ten-step plan and two design questions: which framework
(it recommended Flask) and what to do about `LAMBDA3/mylib/` (it recommended not
loading it automatically and documenting that). I replied "Go with your
recommendations and lets begin". Each later step started only after I replied
that I approved it.

| Step | Output |
| --- | --- |
| 1 | `requirements.txt`, `.gitignore`, `lambda_path.py`; checked the LAMBDA3 import |
| 2 | `RPC.md` and `schema/jsonrpc.schema.json` (written before the dispatcher) |
| 3 | `lambda_service.py`: adapter over LAMBDA3, language-error translation |
| 4 | Worker-process interpretation with a 5 s deadline |
| 5 | `jsonrpc.py`: envelopes, batches, notifications, validation, error mapping |
| 6 | `app.py`: Flask `POST /rpc`, HTTP status handling |
| 7 | `tests/test_rpc_http.py` (109 test cases) |
| 8 | `README.md` |
| 9 | `TESTING.md` |
| 10 | This file and a final verification |

## Important suggestions and decisions

Design choices the assistant proposed (and that I accepted by approving the steps):

- **Flask**, with the transport, JSON-RPC dispatcher, and LAMBDA3 adapter in three
  separate modules, so the dispatcher and adapter contain no HTTP and the
  transport contains no LAMBDA3 logic.
- **Contract first.** `RPC.md` and the schema were written and approved before
  any dispatcher code existed.
- **Worker process with `spawn`** to enforce the interpretation deadline,
  because the LAMBDA3 interpreter is recursive and has no step budget. `spawn`
  was chosen over `fork` since Flask's development server is multithreaded.
  Only plain strings cross the process boundary, so closures cannot leak.
- **Source size limit** 65,536 UTF-8 bytes, **deadline** 5 seconds, 1 MiB HTTP
  body, and a 50-request batch limit (the last is an addition beyond the
  assignment text).
- **`-32600` always carries `id: null`**, matching the JSON-RPC spec and the
  provided test for `jsonrpc: "1.0"`.
- **LAMBDA runtime failures** (empty-list head, division by zero, recursion
  exhaustion) map to `-32603` with only a `phase` hint, since the assignment
  defines no dedicated code for them.
- `LAMBDA3/mylib/` is not auto-loaded (documented in `RPC.md` and `README.md`).

Corrections made along the way:

- Step 5: `RPC.md` said `params` must be "an object or omitted" in the
  Invalid Request row, contradicting its own section 2; it was reworded to "an
  object or an array, if present".
- Step 7: the first run of the new tests had one failure. The test expected
  `"params": null` to give `-32602`; the dispatcher (and spec) treat it as an
  invalid request, `-32600`. The test was rewritten to assert each case
  exactly; the dispatcher was not changed.

## How the result was reviewed and tested

- **Each step was shown to me for approval** before the next began (the files
  are untracked, so the review was of the files themselves and the commands'
  output rather than a `git diff`).
- **Checks run against real LAMBDA3** at each stage: the adapter was smoke-tested
  with arithmetic, factorial, tuple, list, function, `print`, syntax and type
  errors; the worker was exercised with a timeout (`fib(40)` at a 1 s deadline),
  a runtime error, unbounded recursion, and a check that no child processes
  were left behind; the dispatcher was run over about 35 direct calls
  covering the envelope, parameter, and batch cases.
- **Automated tests:** `python -m pytest MySolution/tests` (109 passed) and the
  instructor-provided black-box suite `python3 -m unittest discover -s TEST`
  against a running server (15 of 15 OK). `TESTING.md` maps each requirement
  to named tests and I cross-checked that every test name in it exists.
- **Manual checks:** every curl example in `README.md` was run against the live
  server and the responses pasted from the actual output; HTTP statuses 404,
  405, 413, 415, 204 were checked with curl.
- **Failure-injection tests** confirm that internal errors return a generic
  `-32603` with the id preserved and none of the injected text (traceback,
  path, exception name) in the response, while the details do appear in the
  server log.

- **Final verification (step 10):** following the README exactly, a fresh
  `MySolution/.venv` was created, `pip install -r MySolution/requirements.txt`
  was run, and `python -m pytest MySolution/tests` gave 109 passed; the
  provided suite gave 15 of 15 OK against the running server. The venv was then
  deleted, and no caches, virtual environments, or secrets remain in `MySolution/`.

Limits of the review: only Python 3.14.7 was run, and I did not test concurrent
load.
