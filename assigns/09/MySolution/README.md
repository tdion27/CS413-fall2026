# LAMBDA-studio In-Memory Database Service (Assignment 9)

A small REST service that stores **named LAMBDA programs** and **test
collections** while it runs, plus a browser studio that saves, reloads and
runs them.

> **Data lifetime.** Everything is kept in process memory. Records survive
> browser reloads but are **lost when the service process stops**. There is no
> file, SQLite, cloud or browser-storage persistence. The studio shows this
> warning on every screen.

The service only stores and retrieves data. It never parses, type-checks,
interprets or compiles LAMBDA source: running a program or a test case is done
by the LAMBDA3 JSON-RPC service from Assign07.

| Document | Contents |
| --- | --- |
| [`API.md`](./API.md) | REST contract: routes, schemas, errors, limits, pagination, examples |
| [`schema/openapi.yaml`](./schema/openapi.yaml) | OpenAPI 3.0.3 + JSON Schema for every request and response |
| [`TESTING.md`](./TESTING.md) | Behavior-to-test mapping and observed results |
| [`AI-TRANSCRIPT.md`](./AI-TRANSCRIPT.md) | AI assistance used |

## Architecture

```
 Browser: LAMBDA-studio (static/)
 ┌──────────────────────────────────────────────────────────────────┐
 │  ui.js ──renders──▶ studio.js  (state, dirty/conflict logic)      │
 │                       │                    │                      │
 │                       │ plain methods      │ runner.js            │
 │                       ▼                    ▼                      │
 │            storage-adapter.js          rpc-client.js              │
 │         (routes, ETag/If-Match,      (JSON-RPC 2.0 calls)         │
 │          cursors, error types)                                    │
 └───────────────┬──────────────────────────────┬────────────────────┘
                 │ HTTP+JSON                    │ HTTP+JSON
                 │ /api/v1/...                  │ POST /rpc
 ┌───────────────▼───────────────┐   ┌──────────▼───────────────────┐
 │  Database service (studio_db) │   │  LAMBDA3 service (Assign07)  │
 │                               │   │                              │
 │  routes.py   HTTP only        │   │  jsonrpc.py  dispatcher      │
 │  validation.py   pure checks  │   │  lambda_service.py           │
 │  service.py  business rules   │   │  LAMBDA3/  parse, type-check,│
 │  store.py    Store interface  │   │            interpret         │
 │  memory_store.py  ──▶ dicts   │   │                              │
 │   (RLock, snapshot LRU)       │   └──────────────────────────────┘
 └───────────────────────────────┘
       one Flask process, one origin (studio_host.py joins the pieces;
       studio_db never imports LAMBDA3)
```

Running a collection: the studio fetches the stored cases from the database
service, then sends each case's source to LAMBDA3 and compares the outcome
with the stored `expected`. The database is not involved in execution.

```
studio ──GET /collections/{id}──▶ database      (stored cases)
studio ──lambda.interpret(src)──▶ LAMBDA3       (once per case)
studio compares outcome with expected, shows PASS/FAIL per case
```

## Requirements

| Tool | Version used | Needed for |
| --- | --- | --- |
| Python | 3.12 or later (developed on 3.14.7) | the service and Python tests |
| Flask | 3.1.3 (`>=3.0,<4`) | HTTP framework |
| pytest | 9.2.0 (`>=8.0`) | Python tests |
| PyYAML, jsonschema | 6.0.4, 4.26.0 | OpenAPI conformance test |
| Node.js | 26.13.0 (18 or later works) | client tests only |
| jsdom | 27.4.0 (`package.json`, dev only) | client UI tests only |

The browser client has **no dependencies and no build step**: plain HTML, CSS
and ES modules.

## Setup

From `assigns/09/MySolution/`:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
npm install            # only for the client tests (jsdom)
```

`.venv/` and `node_modules/` are git-ignored and are not part of the submission.

## Start

```bash
.venv/bin/python app.py                 # http://127.0.0.1:8000/
.venv/bin/python app.py --port 8123     # another port
```

| URL | What |
| --- | --- |
| `http://127.0.0.1:8000/` | LAMBDA-studio |
| `http://127.0.0.1:8000/api/v1` | database REST API (base URL) |
| `http://127.0.0.1:8000/rpc` | LAMBDA3 JSON-RPC service |

Flask's development server, threaded, local single-user use only.

## Test

```bash
.venv/bin/python -m pytest -q           # 253 tests, about 8 s
node --test client_tests/               # 64 tests; 5 integration tests skip without a server
```

`pytest` alone is enough: `tests/test_client_integration.py` starts a real
server on a free port and runs the whole Node suite against it (nothing
skipped, nothing mocked: real database service and real LAMBDA3). See
[`TESTING.md`](./TESTING.md).

## Limits

| Limit | Value |
| --- | --- |
| Request body | 1 MiB |
| Name | 1 to 200 characters (after trimming) |
| Source | 1 to 100,000 characters |
| Description | 0 to 2,000 characters |
| `expected.value` | 0 to 100,000 characters |
| Page size | 1 to 100 (default 50) |
| Cases per collection | 200 |
| Programs / collections | 1,000 / 200 |
| Live list snapshots | 32 (least recently used dropped) |

Exceeding a field limit is `400 invalid_request` naming the field; exceeding a
capacity limit is `409 capacity_limit`. Details in `API.md` section 6.

## Examples

```bash
B=http://127.0.0.1:8000/api/v1

# create a program (201, ETag: "1")
curl -si -X POST $B/programs -H 'Content-Type: application/json' \
  -d '{"name":"answer","source":"6 * 7"}'

# update it (If-Match must be the current revision)
curl -si -X PUT $B/programs/<id> -H 'Content-Type: application/json' \
  -H 'If-Match: "1"' -d '{"name":"answer","source":"6 * 8"}'

# the same update again is stale: 409 revision_conflict, current_revision: 2
curl -si -X PUT $B/programs/<id> -H 'Content-Type: application/json' \
  -H 'If-Match: "1"' -d '{"name":"answer","source":"1"}'

# a collection with one case, then run it through LAMBDA3 yourself
curl -s -X POST $B/collections -H 'Content-Type: application/json' -d '{"name":"demo"}'
curl -s -X POST $B/collections/<cid>/cases -H 'Content-Type: application/json' \
  -H 'If-Match: "1"' \
  -d '{"name":"mul","source":"6 * 7","expected":{"kind":"value","value":"42"}}'
curl -s -X POST http://127.0.0.1:8000/rpc -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","method":"lambda.interpret","params":{"source":"6 * 7"},"id":1}'

# paging
curl -s "$B/programs?limit=2"            # follow "next_cursor" with &cursor=...
```

## Studio guide

1. **Programs** tab: *New program*, type a name and source, *Save*. The badge
   shows **● Unsaved changes** until saved, then *Saved · revision N*.
   *Run with LAMBDA3* runs the text currently in the editor.
2. If someone else (another tab) saved first, *Save* shows a **conflict**:
   nothing is overwritten and your text stays. Choose *Reload server copy* or,
   after a confirmation, *Save my version over it*.
3. **Test collections** tab: create a collection, add cases (name, source
   snapshot, expectation: a value, a syntax error or a type error), edit or
   delete them, *Run collection with LAMBDA3*. Each case shows PASS/FAIL; one
   failure never stops the rest. Only **saved** cases are run.
4. *Use open program's source* copies the editor's source into a new case
   (a snapshot: later edits or deletion of the program do not change it).

## Layout

```
app.py              entry point               studio_host.py   mounts API + /rpc + static
studio_db/          database service          static/          browser studio (ES modules)
  errors.py           ApiError, limits          js/storage-adapter.js  all REST details
  validation.py       request validation        js/studio.js           state and workflows
  service.py          business rules            js/runner.js           run + compare cases
  store.py            Store interface           js/rpc-client.js       LAMBDA3 calls
  memory_store.py     in-memory backend         js/ui.js, main.js      rendering, wiring
  routes.py           Flask handlers          tests/  client_tests/    Python and Node tests
jsonrpc.py, lambda_service.py, LAMBDA3/   LAMBDA3 service (Assign07/08 code, unchanged)
```

## Notes and limitations

* One Flask process with threads; each mutation is atomic under a re-entrant
  lock in the store. Not designed for multiple processes or users.
* `LAMBDA3/` is the library supplied with Assign08 (Assign07's plus the `%`
  operator); `jsonrpc.py` and `lambda_service.py` are Assign07's service,
  unchanged. A LAMBDA3 run has a 5 second deadline.
* List cursors are tied to in-memory snapshots, so they expire when the
  service stops or once 32 newer multi-page listings have evicted them.
