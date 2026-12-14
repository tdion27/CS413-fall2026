# LAMBDA3 JSON-RPC 2.0 Service: RPC Contract

The envelope schemas are in [`schema/jsonrpc.schema.json`](./schema/jsonrpc.schema.json).
The service is the unmodified Assign07 LAMBDA3 endpoint (`jsonrpc.py`,
`lambda_service.py`, `LAMBDA3/`).

> **Assign10 deployment notes.** `POST /rpc` is deliberately **public** and
> separate from the authenticated library API (`API.md`):
>
> * It has no access to accounts, sessions or library data: it receives LAMBDA
>   source in the request and returns a result. The library database never
>   executes source; only this endpoint does.
> * It neither reads nor sets cookies and is exempt from the CSRF and Origin
>   checks, because it holds no ambient authority a forged request could abuse.
> * Its protection is its limits (section 6 below): 1 MiB body, bounded source
>   size, and a 5 second interpretation deadline enforced by terminating a
>   worker process. It is not rate limited by account; the local single-process
>   deployment assumes a trusted network.

The service exposes the LAMBDA3 language tools (type-checker, interpreter,
Python and JavaScript compilers) over a single HTTP endpoint using
[JSON-RPC 2.0](https://www.jsonrpc.org/specification). It is intended for
the LAMBDA-studio integration, local development and automated tests.

## 1. Transport

| Item | Value |
| --- | --- |
| Endpoint | `POST /rpc` (the only endpoint) |
| Request media type | `application/json` (a `charset=utf-8` parameter is allowed) |
| Response media type | `application/json` |
| Default URL | `http://127.0.0.1:8000/rpc` |
| Encoding | UTF-8 |

Operations are **not** separate resource URLs: every operation is a method
name inside the JSON-RPC payload sent to `/rpc`.

### HTTP status versus RPC outcome

HTTP status describes whether the *transport* delivered a JSON-RPC exchange.
The JSON-RPC response object describes the *outcome of the call*. They are
independent.

| HTTP status | When | Body |
| --- | --- | --- |
| `200 OK` | Any JSON-RPC response object or response array, **including every RPC error** (parse error, invalid request, unknown method, invalid params, LAMBDA syntax/type error, timeout, internal error) | JSON-RPC response |
| `204 No Content` | A single valid notification, or a batch containing only valid notifications | empty |
| `404 Not Found` | Any path other than `/rpc` | not a JSON-RPC response |
| `405 Method Not Allowed` | `/rpc` requested with a method other than `POST` (reply carries `Allow: POST`) | not a JSON-RPC response |
| `413 Content Too Large` | HTTP body larger than 1 MiB (checked before parsing) | not a JSON-RPC response |
| `415 Unsupported Media Type` | `Content-Type` is not `application/json` | not a JSON-RPC response |

Rule of thumb: if the server understood the body as a JSON-RPC exchange, the
answer is `200` (or `204`) and success or failure is read from `result` /
`error`. A client must therefore check `error` in the body, never only the
HTTP status. Transport-level failures (`404`, `405`, `413`, `415`) happen
before any JSON-RPC processing, so they carry no JSON-RPC `id`.

## 2. JSON-RPC envelope

### Request

```json
{ "jsonrpc": "2.0", "method": "lambda.typecheck", "params": { "source": "1 + 2" }, "id": 7 }
```

| Member | Rule |
| --- | --- |
| `jsonrpc` | exactly the string `"2.0"` |
| `method` | string; case-sensitive |
| `params` | a JSON **object** for every method in this service (arrays are rejected with `-32602`). `service.health` also accepts omitted `params`; the `lambda.*` methods require it |
| `id` | string, number, or `null`. Omitting `id` makes the request a **notification** |

### Response

Success:

```json
{ "jsonrpc": "2.0", "id": 7, "result": { "type": "sint" } }
```

Failure:

```json
{ "jsonrpc": "2.0", "id": 7, "error": { "code": -32011, "message": "...", "data": { } } }
```

A response contains `result` or `error`, never both. `error.code` is an
integer, `error.message` a string, and `error.data` is optional structured
detail.

### Request IDs

The `id` is chosen by the client and echoed unchanged (same type and value) in
the matching response. It is how a client pairs a response with its request,
which matters most in batches, where the server may return responses in any
order. `id: null` is accepted but discouraged by the JSON-RPC spec.

An **Invalid Request** (`-32600`) response always has `id: null`, even when the
bad request carried an `id`, because the server cannot trust a malformed
envelope. A **Parse error** (`-32700`) likewise has `id: null`.

### Notifications

A valid request without an `id` is a notification: the server performs the
call but sends no response, whether the call succeeds or fails. A single
notification gets HTTP `204` with an empty body. A notification that fails
validation (for example unknown method or bad params) is still silently
dropped; only a request that is not a valid JSON-RPC request object at all
(wrong `jsonrpc`, non-string `method`, invalid `id` type, and so on) is
answered, with `-32600`.

### Batches

A JSON array of request objects is a batch.

- A nonempty batch gets a response array (HTTP `200`) containing one response
  for every valid call request and one `-32600` response (`id: null`) for every
  invalid member. Valid notifications contribute nothing.
- Responses may appear in any order. **Match by `id`, not by position.**
- If every member is a valid notification, the reply is HTTP `204` with an
  empty body.
- An empty array `[]` is an invalid request: a single (non-array) `-32600`
  response object with `id: null`.
- A batch may contain at most 50 members; a larger batch is rejected as a
  single `-32600` response with `data.reason` `"batch_too_large"`.
- Batch members are independent; one failing does not affect the others.

## 3. Methods

Method names are case-sensitive. Unknown `params` members are rejected with
`-32602`.

| Method | Params | Result | Behavior |
| --- | --- | --- | --- |
| `service.health` | `{}` (or omitted) | `{ "status": "ok", "version": "1.0" }` | Liveness and API version. Does not touch LAMBDA3. |
| `lambda.typecheck` | `{ "source": string }` | `{ "type": string }` | Parses and type-checks `source` with `d0exp_parse_and_typecheck`; returns the type rendered by `format_type`. |
| `lambda.interpret` | `{ "source": string }` | `{ "type": string, "value": string }` | Parses and type-checks, then evaluates with `d0exp_evaluate` under a hard deadline (section 6). `type` comes from `format_type`, `value` from `d0val_format`. Function values appear as `<lam>` or `<fix>`; no closure or environment data is returned. Text written by LAMBDA3 `print` is discarded, not returned. |
| `lambda.compile` | `{ "source": string, "target": "python" \| "javascript" }` | `{ "target": string, "code": string }` | Parses and type-checks, then returns generated source from `d0exp_compile` (Python) or `d0exp_compile_js` (JavaScript), unchanged. **The code is never executed by the service.** |

### Common behavior of the `lambda.*` methods

- `source` is LAMBDA3 text in the language's own syntax (for example
  `let f : sint -> sint = lam (x: sint) => x + 1 in f(2) end`), not a Python
  constructor expression.
- `source` must be a string that is nonempty after trimming whitespace and at
  most 65 536 bytes of UTF-8 (section 6). Otherwise the call fails with `-32602`.
- Every method parses **and** type-checks before doing anything else, so a
  program that does not type-check is never interpreted or compiled. For
  example, an unbound variable is reported as a type error (`-32011`).
- The service does not load the standard libraries in `LAMBDA3/mylib/`
  automatically; programs may use the language primitives (`list_cons`,
  `a1sz_make_ncpy`, ...) directly.
- No tracebacks, exception class names, or filesystem paths are ever returned.

## 4. Errors

| Code | Name | Raised when | `data` |
| --- | --- | --- | --- |
| `-32700` | Parse error | HTTP body is not valid JSON | omitted |
| `-32600` | Invalid Request | Body is JSON but not a valid request: wrong `jsonrpc`, non-string `method`, `params` present but neither an object nor an array, `id` not string/number/null (booleans included), member of a batch that is not an object, empty batch, oversize batch | `{ "reason": string }` |
| `-32601` | Method not found | `method` is not one of the four above | `{ "method": string }` |
| `-32602` | Invalid params | `params` missing or not an object; `source` missing, not a string, blank, or too large; `target` missing or not `python`/`javascript`; unknown param members | `{ "param": string, "reason": string }`; `reason` is one of `missing`, `wrong_type`, `blank`, `unsupported`, `unknown_param`, `source_too_large` (the last adds `"maxBytes"` and `"actualBytes"`) |
| `-32603` | Internal error | Unexpected failure in the service or in LAMBDA3 (including an evaluation failure such as taking the head of an empty list, or exhausting the recursion limit). Details are logged on the server only | `{ "phase": "typecheck" \| "interpret" \| "compile" }` when the phase is known, else omitted |
| `-32010` | LAMBDA syntax error | `LambdaSyntaxError` while parsing | `{ "line": int, "column": int, "detail": string }` (one-based line and column) |
| `-32011` | LAMBDA type error | `TypeCheckError`, including unbound variables | `{ "detail": string }` |
| `-32012` | Execution timeout | Interpretation exceeded the deadline and its worker process was terminated | `{ "timeoutSeconds": number }` |

Syntax and type errors are **application errors** reported inside a normal
JSON-RPC response, not JSON-RPC parse errors. `-32700` means the HTTP body was
not JSON at all; a malformed LAMBDA program inside valid JSON yields `-32010`.

A timeout does not prove that the program fails to terminate; it only means
it did not finish within the deadline.

## 5. Examples

All examples use HTTP `POST /rpc` with `Content-Type: application/json`.
Compiler output is abbreviated with `...`; the real `code` string contains the
complete generated program.

### 5.1 Health

Request:
```json
{ "jsonrpc": "2.0", "method": "service.health", "params": {}, "id": "health-1" }
```
Response (HTTP 200):
```json
{ "jsonrpc": "2.0", "id": "health-1", "result": { "status": "ok", "version": "1.0" } }
```

### 5.2 Successful type-check

Request:
```json
{ "jsonrpc": "2.0", "method": "lambda.typecheck", "params": { "source": "1 + 2" }, "id": 2 }
```
Response (HTTP 200):
```json
{ "jsonrpc": "2.0", "id": 2, "result": { "type": "sint" } }
```

### 5.3 Successful interpretation (factorial)

Request:
```json
{
  "jsonrpc": "2.0",
  "method": "lambda.interpret",
  "params": {
    "source": "let fact : sint -> sint =\n  fix fact(n: sint): sint =>\n    if n <= 1 then 1 else n * fact(n - 1)\nin fact(6) end"
  },
  "id": 3
}
```
Response (HTTP 200):
```json
{ "jsonrpc": "2.0", "id": 3, "result": { "type": "sint", "value": "720" } }
```

A function value, for `let f : sint -> sint = lam (x: sint) => x in f end`:
```json
{ "jsonrpc": "2.0", "id": 4, "result": { "type": "sint -> sint", "value": "<lam>" } }
```

### 5.4 Compilation

Request:
```json
{ "jsonrpc": "2.0", "method": "lambda.compile", "params": { "source": "1 + 2", "target": "python" }, "id": 5 }
```
Response (HTTP 200, `code` abbreviated):
```json
{
  "jsonrpc": "2.0",
  "id": 5,
  "result": {
    "target": "python",
    "code": "# The emitted program uses Python values for integers, ...\n\ndef _lambda_main():\n    _v1 = 1\n    _v2 = 2\n    _v3 = (_v1 + _v2)\n    return _v3\n\n_lambda_result = _lambda_main()\n"
  }
}
```
With `"target": "javascript"` the result is `{ "target": "javascript", "code": "const _lambda_some_tag = Symbol(\"some\"); ..." }`.
The service returns this text only; it does not run it.

### 5.5 Syntax error (`-32010`)

Request:
```json
{ "jsonrpc": "2.0", "method": "lambda.typecheck", "params": { "source": "if then" }, "id": "syntax" }
```
Response (HTTP 200):
```json
{
  "jsonrpc": "2.0",
  "id": "syntax",
  "error": {
    "code": -32010,
    "message": "LAMBDA syntax error: Expected an expression",
    "data": { "line": 1, "column": 4, "detail": "Expected an expression" }
  }
}
```

### 5.6 Type error (`-32011`)

Request (an unbound variable):
```json
{ "jsonrpc": "2.0", "method": "lambda.interpret", "params": { "source": "x + 1" }, "id": "type" }
```
Response (HTTP 200):
```json
{
  "jsonrpc": "2.0",
  "id": "type",
  "error": {
    "code": -32011,
    "message": "LAMBDA type error: unbound variable 'x'",
    "data": { "detail": "unbound variable 'x'" }
  }
}
```

### 5.7 Invalid params (`-32602`)

Request:
```json
{ "jsonrpc": "2.0", "method": "lambda.compile", "params": { "source": "1 + 2", "target": "ruby" }, "id": 6 }
```
Response (HTTP 200):
```json
{
  "jsonrpc": "2.0",
  "id": 6,
  "error": {
    "code": -32602,
    "message": "Invalid params: target must be \"python\" or \"javascript\"",
    "data": { "param": "target", "reason": "unsupported" }
  }
}
```

### 5.8 Parse error and invalid request

Body `{"jsonrpc":` (HTTP 200):
```json
{ "jsonrpc": "2.0", "id": null, "error": { "code": -32700, "message": "Parse error" } }
```
Body `{"jsonrpc": "1.0", "method": "service.health", "id": 1}` (HTTP 200):
```json
{
  "jsonrpc": "2.0",
  "id": null,
  "error": { "code": -32600, "message": "Invalid Request", "data": { "reason": "jsonrpc must be \"2.0\"" } }
}
```

### 5.9 Batch with calls and a notification

Request (HTTP `POST /rpc`):
```json
[
  { "jsonrpc": "2.0", "method": "lambda.interpret", "params": { "source": "6 * 7" }, "id": "answer" },
  { "jsonrpc": "2.0", "method": "service.health", "params": {} },
  { "jsonrpc": "2.0", "method": "lambda.typecheck", "params": { "source": "1 + true" }, "id": "bad" },
  "not-a-request-object"
]
```
Response (HTTP 200). The health notification produces no entry, the invalid
member produces a `null`-id error, and order is not significant:
```json
[
  { "jsonrpc": "2.0", "id": "answer", "result": { "type": "sint", "value": "42" } },
  { "jsonrpc": "2.0", "id": "bad", "error": { "code": -32011, "message": "LAMBDA type error: +: expected bool, got sint", "data": { "detail": "+: expected bool, got sint" } } },
  { "jsonrpc": "2.0", "id": null, "error": { "code": -32600, "message": "Invalid Request", "data": { "reason": "batch member must be an object" } } }
]
```

### 5.10 Notification-only batch

Request:
```json
[
  { "jsonrpc": "2.0", "method": "service.health", "params": {} },
  { "jsonrpc": "2.0", "method": "lambda.typecheck", "params": { "source": "1 + 2" } }
]
```
Response: HTTP `204 No Content`, empty body. A single notification behaves the
same way.

### 5.11 Empty batch

Body `[]` (HTTP 200): one response object, not an array:
```json
{ "jsonrpc": "2.0", "id": null, "error": { "code": -32600, "message": "Invalid Request", "data": { "reason": "empty batch" } } }
```

### 5.12 Timeout (`-32012`)

A program that does not finish within the deadline (HTTP 200):
```json
{
  "jsonrpc": "2.0",
  "id": 9,
  "error": {
    "code": -32012,
    "message": "Execution timed out after 5 seconds",
    "data": { "timeoutSeconds": 5 }
  }
}
```

## 6. Limits

| Limit | Value | Effect when exceeded |
| --- | --- | --- |
| Maximum `source` size | **65 536 bytes** of UTF-8 (64 KiB) | `-32602`, `reason: "source_too_large"` |
| Maximum HTTP body | 1 MiB | HTTP `413` |
| Maximum batch size | 50 requests | `-32600`, `reason: "batch_too_large"` |
| Interpretation deadline | **5 seconds** wall-clock | `-32012` |

The LAMBDA3 interpreter is recursive and has no step budget, so interpretation
runs in a separate worker process that the service terminates when the
deadline expires. Type-checking and compilation are not given a deadline
because they are bounded by the size of the (limited) source. Expiry of the
deadline does not prove nontermination.

Generated code is returned as text and is never executed (no Python `exec`,
no JavaScript evaluation) by any method.

## 7. Schema

[`schema/jsonrpc.schema.json`](./schema/jsonrpc.schema.json) is a JSON Schema
(draft 2020-12) with definitions for the request, notification, batch, success
and error responses, and the per-method params and result shapes
(`#/$defs/methods`).
