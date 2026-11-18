# Animated N-Queens with CPS and Lazy Streams (Assignment 8)

A backtracking N-Queens search written in **LAMBDA3 in continuation-passing
style**, exposed as a **lazy stream of events** (`try`, `place`, `reject`,
`backtrack`, `solution`, `done`) through a small **JSON-RPC 2.0** service. A
browser page requests events a few at a time and animates the search.

* Design (read first): [`DESIGN.md`](./DESIGN.md)
* Requirement-to-test mapping and observed results: [`TESTING.md`](./TESTING.md)
* AI use: [`AI-TRANSCRIPT.md`](./AI-TRANSCRIPT.md)

Everything is local use only: no authentication, no database, no public
deployment. The service runs the fixed solver in `queens.lam`; it never
evaluates source text from a request.

## Requirements

| Tool | Version | Used for |
| --- | --- | --- |
| Python | **3.12 or later** (developed and tested on 3.14.7) | solver, service, Python tests |
| Flask | 3.x (`requirements.txt`) | HTTP transport |
| pytest | 8 or later (`requirements.txt`) | Python tests |
| Node.js | 18 or later (tested on 26) | client tests only (`node --test`) |
| jsdom | 27.x (`package.json`, dev dependency) | browser-control tests only |

The browser client itself has **no dependencies and no build step**: plain
HTML, CSS and ES modules, with no external service or account needed.

## Setup

All commands are run from the assignment directory, `assigns/08/`.

```bash
python3 -m venv MySolution/.venv
MySolution/.venv/bin/pip install -r MySolution/requirements.txt
(cd MySolution && npm install)        # only needed for the browser-control tests
```

The virtual environment and `node_modules/` are git-ignored and must not be
submitted.

## Run

```bash
MySolution/.venv/bin/python MySolution/app.py
```

Then open **http://127.0.0.1:8000/**.

Options: `--host`, `--port` (default 8000), `--ttl SECONDS` (inactivity lifetime
of a stream, default 300), `--max-streams N` (default 64). The server is
Flask's development server in threaded mode; it is meant for local use.

## Test

From `assigns/08/`:

```bash
MySolution/.venv/bin/python -m pytest MySolution/tests -q     # 238 tests, about 45 s
(cd MySolution && node --test client_tests/)                  # 55 pass, 6 skipped (see below)
```

The Python suite also runs the whole Node suite against a live server
(`tests/test_client.py`), where nothing is skipped (61 of 61 pass), so
`pytest` alone is enough to exercise everything. Running `node --test`
directly skips the 6 integration tests because they need `QUEENS_URL`, which
the pytest wrapper sets. About 13 s of the Python time is the complete 8×8
search (33,589 events), computed once and shared.

`TESTING.md` maps each assignment requirement to named tests.

## Using the page

| Control | What it does |
| --- | --- |
| **Start** (reads **Restart** once a search exists) | Begins a fresh search and plays it. Also the way to restart after completion. |
| **Step** | Reveals exactly one event. Pauses playback. |
| **Play / Pause** | Plays events at the chosen speed; pressing again pauses. |
| **Next solution** | Runs quickly until the next `solution` event (or the end), showing only that last event. |
| **Reset** | Closes the stream on the server and returns to the empty board. |
| Board size (4–10) | Default 8. Changing it discards the current search. |
| Speed | 1000 ms down to 10 ms per event. |

The board uses one visual state per event: **try** (dashed amber `?`),
**place** (green outline), **reject** (red `✕`, with the attacking queen
outlined), **backtrack** (purple `↩` where the queen was removed) and
**solution** (gold queens and a gold board border). Glyphs and aria-labels carry
the same information, so colour is not the only signal. The status line says in
words why a candidate was rejected. Counters show solutions found, events,
placements and backtracks. The **Search** badge reads *Complete* only after the
`done` event; a solution just pauses the run. Network or RPC failures appear in
a red alert (and the log); pressing a control again retries.

## RPC reference

One endpoint: `POST /rpc`, `Content-Type: application/json`, JSON-RPC 2.0. The
complete contract (errors, limits, lifetime, batches) is in
[`DESIGN.md`](./DESIGN.md) sections 5–7.

| Method | Params | Result |
| --- | --- | --- |
| `service.health` | `{}` | `{"status":"ok","version":"1.0"}` |
| `queens.open` | `{"size": 4..10}` | `{"stream_id":"<uuid>","size":8}` |
| `queens.next` | `{"stream_id":"...","limit":1..32}` (`limit` defaults to 1) | `{"events":[...],"done":false}` |
| `queens.close` | `{"stream_id":"..."}` | `{"closed":true}` |

Errors: `-32700`, `-32600`, `-32601`, `-32602` and `-32603` as in JSON-RPC;
**`-32020`** unknown, closed or expired stream; **`-32021`** too many open
streams. A valid notification (no `id`) gets HTTP 204 and no body; everything
else is HTTP 200.

```bash
curl -s localhost:8000/rpc -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","method":"queens.open","params":{"size":4},"id":1}'
# {"jsonrpc": "2.0", "id": 1, "result": {"stream_id": "…", "size": 4}}

curl -s localhost:8000/rpc -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","method":"queens.next","params":{"stream_id":"…","limit":3},"id":2}'
# {"jsonrpc": "2.0", "id": 2, "result": {"events": [
#   {"event": "try",   "column": 0, "row": 0, "board": []},
#   {"event": "place", "column": 0, "row": 0, "board": [0]},
#   {"event": "try",   "column": 0, "row": 1, "board": [0]}], "done": false}}

curl -s localhost:8000/rpc -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","method":"queens.close","params":{"stream_id":"…"},"id":3}'
# {"jsonrpc": "2.0", "id": 3, "result": {"closed": true}}
```

Events carry boards as arrays of column numbers in row order (index = row;
rows and columns count from zero). `try`, `reject` and `backtrack` show the
board without the candidate; `place` shows it with the candidate; `solution`
shows the complete board.

## Layout

| File | Role |
| --- | --- |
| `queens.lam` | LAMBDA3: pure helpers, CPS safety check, CPS search, event stream |
| `solver.py` | Loads/type-checks `queens.lam`, opens streams, forces cells, decodes events |
| `streams.py` | Stream table: IDs, per-stream locks, inactivity expiry, cap, close |
| `jsonrpc.py` | JSON-RPC envelope validation and method dispatch (no HTTP, no search) |
| `app.py` | Flask transport: `POST /rpc`, static files |
| `static/` | Browser client (`rpc-client.js`, `board.js`, `player.js`, `app.js`) |
| `tests/`, `client_tests/` | Python and Node tests |
| `lambda_path.py` | Puts `../LAMBDA3/` on `sys.path` (the supplied interpreter) |

## Limitations

* **Speed.** LAMBDA3 is a tree-walking interpreter in Python. A complete 8×8
  trace is 33,589 events (about 13 s); a complete 9×9 run takes about a minute
  and 10×10 several minutes. Finding the first 8×8 solution takes about 1,860
  events (well under a second). Laziness is what makes 9×9 and 10×10 usable.
  Only prefixes of those sizes are tested.
* **State is process-local.** A server restart invalidates stream IDs. There is
  no durable storage and no pause/resume across a browser reload (an optional
  extension, not implemented).
* **One stream is advanced by one request at a time** (a per-stream lock), so
  concurrent `next` calls on the same stream are correct but not parallel.
* The Flask development server is not a production server.
* Sizes outside 4–10 and limits outside 1–32 are rejected by the service; the
  solver module itself accepts 1–12 so small edge cases can be tested.
* The `-32603` internal error is deliberately generic; details are only in the
  server log.
