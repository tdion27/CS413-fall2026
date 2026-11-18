# Design: Animated N-Queens with CPS and Lazy Streams

Status: written **before** implementation (Assignment 8, task 1). Anything that
changes during implementation is recorded in the "Revisions" section at the end.

## 1. Overview

A fixed, reviewed LAMBDA3 program searches for N-Queens solutions by
depth-first backtracking written in continuation-passing style (CPS). Its
single result is a **lazy stream of events** (`try`, `place`, `reject`,
`backtrack`, `solution`, `done`). A small Python service keeps one such stream
per open puzzle and forces it a few cells at a time on behalf of a browser,
which animates the events as they arrive.

Three concerns live in three places and do not import each other's internals:

| Concern | Module(s) | Knows about |
| --- | --- | --- |
| Search + event stream | `queens.lam` (LAMBDA3) and `solver.py` (loads/evaluates it) | LAMBDA3 only |
| Stream table, JSON-RPC envelope | `streams.py`, `jsonrpc.py` | solver's Python API, not HTTP |
| HTTP transport, static files | `app.py` | JSON-RPC dispatcher |
| Browser client | `static/*.js`, `static/index.html`, `static/style.css` | JSON-RPC over HTTP only |

## 2. Solver state and the partial-board invariant

The solver is parameterised by the board size `n` (4 through 10). The search
state at any moment is the pair `(row, board)`:

* `row` — the next row to fill, `0 <= row <= n`.
* `board : List[sint]` — the columns of the queens already placed, **newest
  row first**: `board = [c(row-1), c(row-2), ..., c(0)]`.

**Invariant (partial board).** `length(board) == row`, every column is in
`0..n-1`, and no two queens in `board` attack each other: all columns are
distinct and for queens in rows `i != j`, `|c(i) - c(j)| != |i - j|`. (Rows are
distinct by construction, since there is one queen per row.)

Keeping the board newest-first makes the safety check natural: the head of the
list is the queen exactly `distance = 1` row above the candidate, the next is
`distance = 2` above, and so on. A candidate `column` in the current row
conflicts with a queen `q` at distance `d` iff `q == column`, `q == column - d`
or `q == column + d`.

The board crosses the Python boundary **reversed into row order** (index =
row), as the assignment requires. Only the adapter does that reversal.

A complete board is reached when `row == n`; the invariant then says it is a
valid solution, which is why no re-validation is needed.

## 3. CPS design

The answer type of every continuation is the event stream, `Strm[Event]`.
Nothing in the search returns a Boolean or a plain board to a direct-style
caller.

### 3.1 Types

```text
Event      = (sint, sint, sint, List[sint])   -- (kind, column, row, board)
Strm[Event] = Lazy[Stcn[Event]]               -- LAMBDA3 built-in stream

on_solution : (List[sint], unit -> Strm[Event]) -> Strm[Event]   success continuation
on_exhausted: unit -> Strm[Event]                                 failure continuation
on_safe     : unit -> Strm[Event]
on_conflict : unit -> Strm[Event]
```

LAMBDA3 has no sum types or strings, so an event is a 4-tuple whose first
component is an integer kind code (`0 try, 1 place, 2 reject, 3 backtrack,
4 solution, 5 done`). Unused fields hold `-1` (column/row) or the empty list
(board). The Python adapter turns codes into names and drops unused fields, so
the JSON schema in section 5 is clean.

### 3.2 Continuation conventions and how they encode search order

* **Success continuation** `on_solution(board, resume)`. Called when
  `row == n`. It receives the finished board **and the failure continuation
  that resumes the search after this solution**. It emits `solution(board)` and
  hands `resume` on as the lazy tail. Because the solver passes the rest of the
  search along instead of returning, "give me the next solution" is simply
  "force the tail".
* **Failure continuation** `on_exhausted()`. A closure over the *current search
  point*. At a nested branch it means "this row ran out of columns: emit
  `backtrack`, then try the next column of the enclosing row". At the root it
  means "emit `done`, then the empty stream".
* **Safety continuations** `on_safe()` / `on_conflict()`. The safety check walks
  the board one queen at a time and calls `on_conflict` at the first collision
  or `on_safe` when the board is exhausted.

Search order falls out of how failure continuations are built. `try_column`
for column `c` builds a new `on_exhausted'` that, when invoked, **backtracks and
continues with column `c + 1` of the same row**. It passes that closure to the
deeper `search(row + 1, ...)`. The deeper search can therefore only ever
"fail" into the next sibling column, never skip a level, which yields standard
depth-first order: rows top to bottom, columns left to right within a row.
A solution is delivered with the same closure as its resume, so enumeration
continues exactly where it stopped, with no duplicates and no omissions.

### 3.3 Pseudocode

```text
emit_lazy(e, thunk) = stcn_cons(e, lazy_make(thunk))   -- cell now; tail later
cell(e, thunk)      = lazy_make(lam () => emit_lazy(e, thunk))

search(row, board, on_solution, on_exhausted):
  if row == n: on_solution(board, on_exhausted)
  else:        try_column(row, 0, board, on_solution, on_exhausted)

try_column(row, col, board, on_solution, on_exhausted):
  if col == n: on_exhausted()                       -- row has no columns left
  else cell(try(col,row,board), lam () =>
    check_safe(col, 1, board,
      on_safe     = lam () =>
        let b2 = col :: board                       -- extend: pure
        in cell(place(col,row,b2), lam () =>
             search(row+1, b2, on_solution,
               on_exhausted' = lam () =>            -- failure continuation of this branch
                 cell(backtrack(col,row,board), lam () =>
                   try_column(row, col+1, board, on_solution, on_exhausted)))),
      on_conflict = lam () =>
        cell(reject(col,row,board), lam () =>
          try_column(row, col+1, board, on_solution, on_exhausted))))

check_safe(col, d, board, on_safe, on_conflict):
  if board is empty:               on_safe()
  else if conflicts(head(board)):  on_conflict()     -- q==col or q==col-d or q==col+d
  else check_safe(col, d+1, tail(board), on_safe, on_conflict)

on_solution(board, resume) = cell(solution(board), resume)
root_exhausted()           = cell(done, lam () => empty_stream)
initial_stream             = search(0, [], on_solution, root_exhausted)
```

`conflicts`, `extend` (cons onto the board) and the event constructors are
separate pure functions, as required.

Every call above that hands off to a continuation is in tail position. The
interpreter does not eliminate tail calls, but that does not matter here: each
`lazy_make` boundary returns a cell, so the Python stack depth reached while
forcing a single cell is bounded by roughly `n` safety steps plus a constant
number of continuation hops, independent of how deep the search tree is.

## 4. From CPS search to lazy stream

* **Constructing** the stream (`queens.open`) evaluates `search(0, [], ...)`.
  The very first thing `search` does for `n >= 1` is to build
  `cell(try(0, 0, []), ...)`, i.e. a `lazy_make` — a suspended thunk. **No
  search runs and no event is computed.** Opening therefore costs one closure
  allocation and returns without forcing.
* **Forcing one cell** (`lazy_eval`) runs exactly one thunk. That thunk does
  just enough work to produce the *next* event: at most one safety check
  (≤ `n` steps) plus the continuation hops needed to reach the next `cell(...)`.
  It returns `stcn_cons(event, <suspended tail>)`. The tail is a new
  `lazy_make` whose closure remembers the rest of the search; it is not run.
* LAMBDA3's `lazy_eval` memoises, so forcing a tail twice never repeats work.
* **No eager list.** There is no list of solutions or events anywhere; the only
  state between two events is the chain of closures (the continuations) held by
  the unforced tail.

The stream table stores the *current* stream value for each ID. `queens.next`
forces up to `limit` cells, converts each event to JSON, and replaces the stored
value with the last tail it forced. The tail after the final returned event is
never forced.

## 5. Event schema

Events are JSON objects. Boards are arrays of columns in row order (index =
row). Rows and columns count from zero.

| `event` | Fields | Board meaning |
| --- | --- | --- |
| `try` | `column`, `row`, `board` | current partial board, candidate **not** included |
| `place` | `column`, `row`, `board` | updated partial board, candidate included |
| `reject` | `column`, `row`, `board` | current partial board, candidate **not** included |
| `backtrack` | `column`, `row`, `board` | restored board, i.e. the board before `column` was placed |
| `solution` | `board` | complete board, length `size` |
| `done` | *(none)* | — |

`backtrack`'s `column`/`row` identify the placement being undone. `done` is
emitted exactly once and is always the last event.

Because `try`, `reject` and `backtrack` share the pre-placement board and
`place` carries the post-placement board, a client can render purely from the
snapshot and never needs to apply deltas.

## 6. JSON-RPC interface

Single endpoint `POST /rpc`, JSON-RPC 2.0, `application/json`. Envelope
handling is carried over from the Assign07 service (same validation rules,
batch limit and HTTP status mapping: `200` for any response object, `204` for
notifications, `404/405/413/415` for transport problems).

### 6.1 Methods

| Method | Params | Result |
| --- | --- | --- |
| `service.health` | `{}` (or omitted) | `{"status":"ok","version":"1.0"}` |
| `queens.open` | `{"size": 4..10}` (`size` is required) | `{"stream_id":"<uuid4>","size":8}` |
| `queens.next` | `{"stream_id":"...","limit":1..32}` (`limit` defaults to 1) | `{"events":[...],"done":false}` |
| `queens.close` | `{"stream_id":"..."}` | `{"closed":true}` |

`size` and `limit` must be JSON integers (booleans, floats like `8.0`, strings
and out-of-range values are `-32602`). Unknown parameter names are `-32602`.
All input is validated **before** a stream is allocated.

### 6.2 Example exchanges (size 4)

```json
→ {"jsonrpc":"2.0","method":"service.health","params":{},"id":1}
← {"jsonrpc":"2.0","id":1,"result":{"status":"ok","version":"1.0"}}

→ {"jsonrpc":"2.0","method":"queens.open","params":{"size":4},"id":2}
← {"jsonrpc":"2.0","id":2,"result":{"stream_id":"5f0c…e1","size":4}}

→ {"jsonrpc":"2.0","method":"queens.next","params":{"stream_id":"5f0c…e1","limit":3},"id":3}
← {"jsonrpc":"2.0","id":3,"result":{"events":[
     {"event":"try","column":0,"row":0,"board":[]},
     {"event":"place","column":0,"row":0,"board":[0]},
     {"event":"try","column":0,"row":1,"board":[0]}],"done":false}}

→ {"jsonrpc":"2.0","method":"queens.close","params":{"stream_id":"5f0c…e1"},"id":4}
← {"jsonrpc":"2.0","id":4,"result":{"closed":true}}

→ {"jsonrpc":"2.0","method":"queens.next","params":{"stream_id":"5f0c…e1"},"id":5}
← {"jsonrpc":"2.0","id":5,"error":{"code":-32020,"message":"Unknown, closed, or expired stream",
     "data":{"stream_id":"5f0c…e1"}}}
```

### 6.3 Errors

| Code | Meaning | When |
| --- | --- | --- |
| `-32700` | Parse error | body is not JSON |
| `-32600` | Invalid Request | bad envelope (`id` is `null` in the reply) |
| `-32601` | Method not found | unknown method |
| `-32602` | Invalid params | bad shape, `size` outside 4–10, `limit` outside 1–32, malformed `stream_id` |
| `-32603` | Internal error | unexpected failure; generic message, details only in the server log |
| `-32020` | Unknown, closed, or expired stream | ID never issued, closed, or inactive past the lifetime |
| `-32021` | Too many open streams | open-stream cap reached (section 7) |

Responses never contain Python tracebacks, file paths, or solver
closure/continuation objects. Event JSON is built field by field from integers
and lists of integers.

### 6.4 Batches

Batch is supported because the Assign07 dispatcher already has it. Batch
members are processed **sequentially, in array order**, so a batch of
`queens.next` calls on one stream sees stream state advance between members.
A batch may contain several streams. The 50-member limit from Assign07 applies.
There is no atomicity across members: each member succeeds or fails alone.

## 7. Stream lifetime, cleanup, and limits

| Item | Value |
| --- | --- |
| Stream ID | `uuid.uuid4()` string |
| Inactivity lifetime | 300 s (configurable), measured from the last `open`/`next` on that stream |
| Open-stream cap | 64 (configurable); `queens.open` beyond it → `-32021` |
| `limit` per call | 1–32 |
| Storage | process-local; a server restart invalidates all IDs |

* **Expiry** is checked with an injectable clock. Expired streams are swept
  whenever the table is touched (open/next/close), so no background thread is
  needed. An expired ID behaves exactly like an unknown ID (`-32020`).
* **Exhaustion.** When the final `done` event has been returned, the stored
  lazy stream is discarded immediately (releasing the continuation chain) but a
  small tombstone remains so that further `queens.next` calls return
  `{"events":[],"done":true}`, as specified. The tombstone expires with the same
  inactivity rule or is removed by `queens.close`.
* **Close** removes the entry; closing an unknown/closed ID is `-32020`.
* **Atomicity.** Each stream has its own lock, held while forcing and replacing
  the stored value, so concurrent requests on one stream cannot interleave or
  skip cells. A table lock guards the dictionary itself.
* **Failure inside a force** (unexpected interpreter error) removes the stream
  and reports `-32603`, so a half-advanced stream is never reused.

## 8. Architecture diagram

```text
 ┌────────────── Browser ───────────────┐
 │ index.html + style.css               │
 │  app.js ─ wires buttons              │
 │  player.js ─ buffer, step/play/next  │   fetches events in small batches
 │  board-view.js ─ renders snapshots   │   only as playback needs them
 │  rpc-client.js ─ fetch + RPC errors  │
 └───────────────┬──────────────────────┘
                 │  POST /rpc   (JSON-RPC 2.0, application/json)
                 ▼
 ┌─────────── app.py (Flask) ───────────┐   transport only: media type,
 │  POST /rpc   GET / (static client)   │   body size, 200/204/4xx mapping
 └───────────────┬──────────────────────┘
                 ▼
 ┌────────── jsonrpc.py ────────────────┐   envelope validation, batches,
 │  RPC dispatcher: method → handler    │   error codes, parameter checks
 └───────────────┬──────────────────────┘
                 ▼
 ┌────────── streams.py ────────────────┐   id → {current stream, last-used,
 │  Stream table (locks, TTL, cap)      │         lock} ; tombstones; clock
 └───────────────┬──────────────────────┘
                 │  open(n) / force N cells / event → JSON
                 ▼
 ┌────────── solver.py ─────────────────┐   parse + type-check queens.lam once,
 │  Python adapter for the solver       │   evaluate for a given n, decode
 └───────────────┬──────────────────────┘   event tuples
                 ▼
 ┌────────── queens.lam (LAMBDA3) ──────┐   CPS search: search / try_column /
 │  CPS search + pure helpers           │   check_safe, on_solution,
 └───────────────┬──────────────────────┘   on_exhausted
                 ▼
        Lazy stream  Strm[Event]:  cell₀ → <thunk> → cell₁ → <thunk> → …
        (each thunk closes over the remaining search = the continuations)
```

## 9. Testing strategy (summary; mapping goes in `TESTING.md`)

* **Solver tests** run the real LAMBDA3 interpreter: safety (row/column match,
  both diagonals, safe), CPS success/failure/resume paths, 92 distinct boards in
  deterministic order for 8×8 (plus the known counts for sizes 4–10 where
  cheap), each event kind with exact snapshots and coordinates, `done` exactly
  once and last.
* **Laziness tests** do not inspect `<lazy>` text. They count thunk
  evaluations (a hook on the interpreter's thunk application) and also use a
  delayed failing computation (a tail that raises if forced) to prove
  that opening, forcing one cell, and taking a bounded prefix leave later work
  unforced.
* **Stream/service tests** cover exhaustion, repeat `next`, close, unknown ID,
  cleanup, expiry (fake clock), cap, limits 1 and 32, IDs, malformed
  envelopes, notifications and errors.
* **HTTP end-to-end** drives `open → next… → done` for 8×8 and checks all 92
  solutions and the final done state.
* **Client** logic (transport, player state machine) is tested under Node with
  a fake `fetch`, including injected network/RPC failure. DOM and visual
  behaviour is covered by a short documented manual checklist.

## 10. Reuse and attribution

* `mytest/eight_queens*.lam` are **references only**. They are direct-style and
  list-valued (`safe` returns a Boolean; the stream version uses `stream_append`
  over recursive calls). The new solver reuses the idea of a newest-first
  board and the `row`, `row - d`, `row + d` diagonal test, but its search
  structure, events and continuations are new.
* The JSON-RPC envelope code, error-handling conventions and HTTP mapping are
  reused from my Assign07 `MySolution`, adapted to the new methods.
* The Queen Puzzle animation linked in the assignment is the visual
  inspiration; no code is copied from it.

## Revisions

**Step 2 (solver).**

* `search` and `try_column` are one function, `queens_search`'s inner `search`
  (state `(row, column, board, on_solution, on_exhausted)`). LAMBDA3 has no
  mutual recursion, so the two cannot be separate `fix` functions.
  `column == 0` starts a row and `column == size` means the row is full. The
  continuation structure and event order are exactly those of section 3.3.
* `queens.lam` is a file of declarations, not one expression. Declarations are
  type-checked, then `solver.py` evaluates `queens_stream`. This lets the tests
  call the pure helpers and `queens_search` directly with custom continuations.
* `check_safe` is polymorphic in its answer type `R` so tests can observe which
  continuation ran; the search instantiates `R = Strm[Event]`.
* `emit_lazy` wraps the cell in an outer `lazy_make`, so even the first event
  is not computed until forced. A prefix of `k` events costs exactly `2k - 1`
  lazy forces (one for the first cell; then the tail and its inner cell).
* Measured cost with the tree-walking interpreter: full 8x8 trace 33,589 events
  (about 13 s); 9x9 about 60 s; 10x10 several minutes. Tests therefore
  enumerate completely only up to 8x8 and use prefixes for 9x9/10x10.
* The solver module accepts sizes 1..12; the RPC layer narrows this to 4..10.
* The Python stack needed to force one cell is about 120 frames at 10x10 and
  does not grow with search depth; no recursion-limit change is needed.

**Steps 3-5 (service and client).**

* `StreamTable` and the RPC dispatcher are as designed. `queens.next`'s `limit`
  defaults to 1. `stream_id` must be a canonical lowercase UUID; a malformed one
  is `-32602`, a well-formed unknown one is `-32020`.
* The client is split into `rpc-client.js` (transport), `board.js` (pure board
  logic), `player.js` (buffer and playback state machine) and `app.js` (DOM
  wiring), as in the diagram. `Start` always begins a fresh search (it reads
  `Restart` once a search exists). `Step`, `Play` and `Next solution` open a
  stream on demand. `Next solution` fetches batches of 32 and shows only the
  final event of the skip; `Play` and `Step` fetch batches of 16 and only when
  the buffer is empty.
* The client's DOM logic is tested under jsdom (`npm install` once); everything
  else in the client is tested with plain `node --test`.
