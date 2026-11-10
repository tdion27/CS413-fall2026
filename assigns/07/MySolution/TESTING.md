# Testing

## Architecture

```
  client (curl, test client)
        │  HTTP: POST /rpc   (application/json)
        ▼
┌──────────────────────────────┐
│ app.py            transport  │  media type (415), body size (413), 404/405,
│  Flask                       │  maps outcome → HTTP 200 / 204
└──────────────┬───────────────┘
               │  handle_body(bytes) → response | [responses] | None
               ▼
┌──────────────────────────────┐
│ jsonrpc.py        dispatcher │  JSON parse (-32700), envelope (-32600),
│  no HTTP, no LAMBDA3         │  batches, notifications, method lookup
│                              │  (-32601), params (-32602), error mapping
└──────────────┬───────────────┘
               │  typecheck / interpret / compile_source (plain strings in, dicts out)
               ▼
┌──────────────────────────────┐
│ lambda_service.py    adapter │  translates LambdaSyntaxError / TypeCheckError;
│  no HTTP, no JSON-RPC        │  runs interpretation in a killable worker
└──────────────┬───────────────┘  process (5 s deadline)
               │  d0exp_parse_and_typecheck, d0exp_evaluate, format_type,
               ▼  d0val_format, d0exp_compile, d0exp_compile_js
        ../LAMBDA3/lambda3.py   (provided; imported in place via lambda_path.py)
```

Dependencies point downward only: `app` → `jsonrpc` → `lambda_service` →
`lambda3`. The two upper layers never import LAMBDA3 and the service layer
knows nothing about HTTP or JSON-RPC, so each boundary can be tested (and
faked) on its own.

## How the tests are organised

| Suite | Location | Needs a server? | Purpose |
| --- | --- | --- | --- |
| HTTP API tests (ours) | `tests/test_rpc_http.py` | No (Flask test client, in-process) | All required behaviors; asserts HTTP status and JSON-RPC envelope |
| Black-box contract tests (provided) | `../TEST/test_rpc_api.py` | Yes (`python MySolution/app.py`) | Independent check of result shapes, error codes, batches |

Success-path tests (type-check, interpret, compile) call the real LAMBDA3.
`monkeypatch` test doubles are used only for **failure injection** (a backend
exception or timeout) and **dispatch-boundary** checks (what the dispatcher
hands to the service, and that invalid params never reach it).

Commands, from `assigns/07/`:

```sh
python -m pytest MySolution/tests -v          # ours
python MySolution/app.py &                    # then, in another shell:
python3 -m unittest discover -s TEST -v       # provided
```

## Requirement → test mapping

Test names are functions in `tests/test_rpc_http.py`; a parametrized test
runs once per parameter set.

### 1. `service.health` returns status and version, preserves the id
- `test_health_returns_status_and_version_and_preserves_id` (ids: string, int, float, null, unicode)
- `test_health_accepts_omitted_params`
- Provided: `test_health`

### 2. Type-checking valid programs returns the formatted type
- `test_typecheck_valid_programs` (arithmetic, bool, tuple, lambda, list, factorial)
- Provided: `test_typecheck_arithmetic`

### 3. Interpretation: arithmetic, factorial, tuple, collection (value and type)
- `test_interpret_arithmetic_factorial_tuple_collection` (`42`, `720`, `(1, true)`, `[1, 2]`, array `[0, 0, 0]`, bool)
- `test_interpret_print_output_is_discarded`
- Provided: `test_interpret_arithmetic`, `test_interpret_tuple`, `test_interpret_list`

### 4. Python and JavaScript compilation: nonempty source, correct target field
- `test_compile_returns_code_and_target` (both targets)
- `test_compile_returns_generated_code_unchanged` (byte-identical to `d0exp_compile` / `d0exp_compile_js`)
- `test_compile_does_not_execute_generated_code`
- Provided: `test_compile_python_and_javascript`

### 5. Syntax and type errors have distinct documented codes
- `test_syntax_error_code_and_position` (`-32010`, line/column)
- `test_type_error_code_and_detail` (`-32011`)
- `test_syntax_and_type_errors_have_distinct_codes`
- `test_syntax_error_is_not_a_json_rpc_parse_error`
- `test_all_source_methods_report_language_errors` (typecheck, interpret, compile)
- Provided: `test_language_syntax_and_type_errors_are_distinct`

### 6. Malformed JSON, invalid envelopes, unknown methods, params, blank and oversized source
- Malformed JSON (`-32700`): `test_malformed_json_returns_parse_error`, `test_other_unparseable_bodies_are_parse_errors`
- Invalid envelopes (`-32600`, `id: null`): `test_invalid_envelopes_get_invalid_request_with_null_id` (11 cases)
- Unknown method (`-32601`): `test_unknown_method`, `test_method_names_are_case_sensitive`
- Absent or wrongly typed params: `test_absent_or_array_params_are_invalid_params`, `test_non_structured_params_are_an_invalid_request`
- Bad `source` (missing, non-string, blank): `test_invalid_source_param`
- Bad `target`: `test_invalid_compile_target`; unknown members: `test_unknown_params_are_rejected`
- Oversized source: `test_oversized_source_is_rejected`, `test_source_at_the_limit_is_accepted`, `test_source_limit_counts_bytes_not_characters`
- HTTP transport failures: `test_wrong_media_type_is_415`, `test_json_media_type_with_charset_is_accepted`, `test_get_is_405_with_allow_header`, `test_other_paths_are_404`, `test_oversized_http_body_is_413`
- Provided: `test_invalid_params_and_unknown_method`, `test_malformed_json_returns_parse_error`, `test_invalid_request_and_empty_batch`

### 7. A function result is formatted without leaking closure internals
- `test_function_result_is_formatted_without_closure_internals` (`<lam>`, `<fix>`; no "environment", "closure", "env", "D0V", addresses)
- Provided: `test_interpret_function_formats_closure`

### 8. Injected backend failure or timeout: documented error, id preserved, no traceback
- `test_backend_failure_is_internal_error_and_logged` (each of typecheck / interpret / compile; `-32603`, `data.phase`, id preserved, no traceback / path / exception name in the body, details present in the server log)
- `test_timeout_error_code_data_and_id` (`-32012`, injected `ExecutionTimeout`)
- `test_real_deadline_terminates_a_long_computation` (real 1 s deadline kills `fib(40)`; the next call still works)
- `test_evaluation_failures_are_internal_errors_without_details` (empty-list head, division by zero, unbounded recursion)
- `test_a_failing_batch_member_does_not_affect_others`

### 9. Type-checking rejects an unbound variable
- `test_type_checker_rejects_unbound_variable` (typecheck, interpret, compile → `-32011`, `unbound variable 'x'`)
- `test_unbound_variable_is_never_interpreted_or_compiled` (the evaluator and compiler are never called)

### 10. Batches and notifications
- `test_batch_matches_by_id_and_omits_notifications`, `test_batch_responses_can_be_matched_regardless_of_order`
- `test_invalid_batch_members_get_null_id_errors`, `test_batch_of_only_invalid_members_is_an_array_of_errors`
- `test_notification_only_batch_is_204_with_empty_body`, `test_batch_notifications_with_errors_still_produce_no_response`
- `test_empty_batch_gets_one_invalid_request_object`, `test_oversized_batch_gets_one_invalid_request_object`, `test_batch_at_size_limit_is_processed`
- `test_single_notification_is_204_with_empty_body`, `test_single_failing_notification_is_still_204`
- Provided: `test_batch_matches_by_id_and_omits_notification`, `test_notification_only_batch_has_no_response`, `test_notification_has_no_response`, `test_malformed_batch_member_gets_null_id_error`

### Dispatch boundary and envelope shape (test doubles)
- `test_dispatcher_passes_validated_params_to_the_service`
- `test_invalid_params_never_reach_the_service`
- `test_responses_have_json_content_type_and_no_extra_members`

## Observed results

Recorded 2026-11-10 on Python 3.14.7, Flask 3.1.3, Werkzeug 3.1.9, pytest 9.2.0.

| Suite | Command | Observed |
| --- | --- | --- |
| Our HTTP tests | `python -m pytest MySolution/tests -q` | **109 passed** in ~2.7 s (53 test functions; parametrization yields 109 cases) |
| Provided black-box tests | `python3 -m unittest discover -s TEST` with the server running | **Ran 15 tests, OK** in ~0.9 s |

Manual checks against the running server (curl, see `README.md`):

| Check | Observed |
| --- | --- |
| Factorial `fact(6)` via `lambda.interpret` | HTTP 200, `{"type": "sint", "value": "720"}` |
| `x + 1` via `lambda.interpret` | HTTP 200, error `-32011`, `unbound variable 'x'` |
| Python and JavaScript compile of `1 + 2` | HTTP 200, `target` echoed, nonempty `code` |
| Single notification | HTTP 204, empty body |
| Batch with one notification and one call | HTTP 200, one response (the call) |
| `GET /rpc`, `POST /other`, `text/plain` body, 1.2 MB body | 405 (`Allow: POST`), 404, 415, 413 |

Observations worth knowing:

- Evaluation failures inside LAMBDA3 (empty-list head, division by zero) and
  recursion exhaustion all surface as `-32603` with only `data.phase`; the
  exception text appears in the server log but never in the response.
- A real timeout needs a genuinely long computation. Because the interpreter
  is recursive, ordinary infinite recursion fails fast with a recursion error
  (`-32603`) instead of timing out; an exponential computation such as
  `fib(40)` exercises the `-32012` path.
- Each interpretation spawns a worker process, adding roughly 0.1 to 0.6 s
  per `lambda.interpret` call; the 109-test suite still runs in under 3 s.

## Not covered

- The service is not tested under concurrent load; it targets local development.
- Python versions other than 3.14.7 were not run.
- The provided `LAMBDA3/mylib/TEST` suite is outside this service's scope (its
  tests import the older `lambda2` module).
