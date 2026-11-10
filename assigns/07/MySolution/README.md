# LAMBDA3 JSON-RPC Service

A JSON-RPC 2.0 service that exposes the LAMBDA3 type-checker, interpreter, and
Python/JavaScript compilers over a single HTTP endpoint, `POST /rpc`. It is
for local development and automated tests only.

- Contract (methods, errors, limits, examples): [`RPC.md`](./RPC.md)
- Envelope schemas: [`schema/jsonrpc.schema.json`](./schema/jsonrpc.schema.json)
- Test mapping and architecture: [`TESTING.md`](./TESTING.md)
- AI usage record: [`AI-TRANSCRIPT.md`](./AI-TRANSCRIPT.md)

## Versions

| Component | Version |
| --- | --- |
| Python | 3.14.7 (developed and tested); 3.12 or later required |
| Flask | 3.1.3 (`Flask>=3.0,<4`) |
| Werkzeug | 3.1.9 (installed with Flask) |
| pytest | 9.2.0 (`pytest>=8.0`) |

LAMBDA3 is the provided implementation in `../LAMBDA3/lambda3.py`; it is
imported in place, not copied.

## Setup

Run all commands from the assignment directory, `assigns/07/`.

```sh
python3 -m venv MySolution/.venv
source MySolution/.venv/bin/activate
pip install -r MySolution/requirements.txt
```

The virtual environment lives in `MySolution/.venv`, which `.gitignore` excludes
from submission.

## Run the tests

Automated HTTP-level tests (Flask test client; no server needed):

```sh
python -m pytest MySolution/tests -v
```

The provided black-box contract suite in `TEST/` talks to a running server.
Start the service (next section) in one terminal, then in another:

```sh
python3 -m unittest discover -s TEST -v
# or, for another URL:
LAMBDA_RPC_URL=http://127.0.0.1:9000/rpc python3 -m unittest discover -s TEST -v
```

## Start the service

```sh
python MySolution/app.py                 # http://127.0.0.1:8000/rpc
python MySolution/app.py --port 9000     # choose another port
```

Endpoint: **`POST http://127.0.0.1:8000/rpc`** with
`Content-Type: application/json`. This is Flask's development server, bound to
localhost; do not expose it publicly. Server-side error details are written to
the `lambda_rpc` log on the server's stderr, never to clients.

Each `lambda.interpret` call runs the evaluation in a separate worker process
with a 5-second deadline; starting that process adds a fraction of a second to
each call.

## curl examples

The examples assume the server is running on port 8000. Responses are exactly
what the service returned when these commands were run. Output is the JSON
text on one line; pipe through `jq` (optional) to pretty-print.

Set the URL once:

```sh
RPC=http://127.0.0.1:8000/rpc
```

### `service.health`

```sh
curl -s -X POST $RPC -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","method":"service.health","params":{},"id":1}'
```
```json
{"jsonrpc": "2.0", "id": 1, "result": {"status": "ok", "version": "1.0"}}
```

### `lambda.typecheck`

```sh
curl -s -X POST $RPC -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","method":"lambda.typecheck","params":{"source":"1 + 2"},"id":2}'
```
```json
{"jsonrpc": "2.0", "id": 2, "result": {"type": "sint"}}
```

### `lambda.interpret`: factorial

```sh
curl -s -X POST $RPC -H 'Content-Type: application/json' -d '{
  "jsonrpc": "2.0",
  "method": "lambda.interpret",
  "params": {"source": "let fact : sint -> sint = fix fact(n: sint): sint => if n <= 1 then 1 else n * fact(n - 1) in fact(6) end"},
  "id": 3
}'
```
```json
{"jsonrpc": "2.0", "id": 3, "result": {"type": "sint", "value": "720"}}
```

### Unbound variable (a type error, `-32011`)

The type-checker runs before anything is interpreted or compiled, so a free
variable is rejected:

```sh
curl -s -X POST $RPC -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","method":"lambda.interpret","params":{"source":"x + 1"},"id":4}'
```
```json
{"jsonrpc": "2.0", "id": 4, "error": {"code": -32011, "message": "LAMBDA type error: unbound variable 'x'", "data": {"detail": "unbound variable 'x'"}}}
```

A syntax error (for example `"source": "if then"`) is `-32010` with `line`
and `column` in `data`. Both are ordinary JSON-RPC responses with HTTP 200:
read success or failure from the `error` member, not the HTTP status.

### `lambda.compile`

```sh
curl -s -X POST $RPC -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","method":"lambda.compile","params":{"source":"1 + 2","target":"python"},"id":5}'
```

The result is `{"target": "python", "code": "..."}`, where `code` is the
complete generated program as one string (about 5 KB of runtime helpers plus the
compiled expression). The compiled expression at the end of it is:

```python
def _lambda_main():
    _v1 = 1
    _v2 = 2
    _v3 = (_v1 + _v2)
    return _v3

_lambda_result = _lambda_main()
```

Use `"target": "javascript"` for JavaScript output. To print just the code:

```sh
curl -s -X POST $RPC -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","method":"lambda.compile","params":{"source":"1 + 2","target":"javascript"},"id":6}' \
  | jq -r .result.code
```

**Generated code is returned but never run by the service.** The compile
methods return source text only; no method uses Python `exec` or evaluates
JavaScript, and executing generated programs over HTTP is out of scope.

### Batches and notifications

A request without an `id` is a notification: the server performs it but sends
no response. In this batch the health notification is omitted from the reply:

```sh
curl -s -X POST $RPC -H 'Content-Type: application/json' -d '[
  {"jsonrpc":"2.0","method":"service.health","params":{}},
  {"jsonrpc":"2.0","method":"lambda.typecheck","params":{"source":"1 + 2"},"id":"a"}
]'
```
```json
[{"jsonrpc": "2.0", "id": "a", "result": {"type": "sint"}}]
```

Match batch responses by `id`, not by position. A single notification, or a
batch of only notifications, returns HTTP `204` with an empty body:

```sh
curl -s -i -X POST $RPC -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","method":"service.health","params":{}}'
# HTTP/1.1 204 NO CONTENT
```

## Limits

| Limit | Value |
| --- | --- |
| `source` size | 65,536 bytes of UTF-8 |
| HTTP body | 1 MiB |
| Batch size | 50 requests |
| Interpretation time | 5 seconds (then `-32012`; this does not prove nontermination) |

## Files

| File | Role |
| --- | --- |
| `app.py` | Flask transport: `POST /rpc`, HTTP status mapping |
| `jsonrpc.py` | JSON-RPC envelope validation, batches, method dispatch, error mapping |
| `lambda_service.py` | Adapter around LAMBDA3; the worker-process deadline |
| `lambda_path.py` | Puts `../LAMBDA3` on `sys.path` |
| `schema/jsonrpc.schema.json` | JSON Schema for the envelopes |
| `tests/test_rpc_http.py` | HTTP-level tests |
| `RPC.md`, `TESTING.md`, `AI-TRANSCRIPT.md` | Contract, test report, AI record |

The `lambda3` standard-library modules in `../LAMBDA3/mylib/` are part of the
provided system but are not loaded automatically; programs can use the language
primitives (`list_cons`, `a1sz_make_ncpy`, ...) directly.
