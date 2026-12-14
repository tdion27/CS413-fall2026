# Project explanation

Evidence below points at code, tests or commands you can run. Where something
was not verified, TESTING.md says so.

## 1. Architecture and design

**Components and boundaries** (diagram in README.md):

| Component | Responsibility | Must not |
| --- | --- | --- |
| Browser studio (`static/js`) | UI, drafts, dirty tracking, running tests via `/rpc` | read or store the session ID; build REST calls itself |
| `auth-adapter.js` | sign-in status, CSRF token (memory only), `/auth/*` calls | touch cookies or storage |
| `storage-adapter.js` | all REST routes, ETag/`If-Match`, cursors; adds `X-CSRF-Token` on writes | know about passwords |
| `auth/http.py` guard | deny-by-default: session, Origin, CSRF for everything under `/api/v1` | contain business rules |
| `auth/` (service, passwords, sessions, csrf, throttle, repository) | accounts, Argon2id, sessions, tokens, throttling | import Flask (except `http.py`) |
| `studio_db/` (routes, service, validation, store) | per-account library rules | know passwords or cookies; run LAMBDA |
| `studio_db/db.py`, `sqlite_store.py` | transactions, schema, SQL | know HTTP |
| LAMBDA3 (`jsonrpc.py`, `lambda_service.py`, `LAMBDA3/`) | parse, type-check, interpret, compile | see accounts or library data |

**Tracing one action: "Save" a program, signed in.**
1. `ui.js` calls `studio.saveProgram()`; the controller calls
   `storage.updateProgram(id, revision, fields)`.
2. The adapter sends `PUT /api/v1/programs/{id}` with `If-Match: "n"`,
   `X-CSRF-Token` (from `auth`), `credentials: same-origin`; the browser adds
   `Cookie: session=...` and `Origin`.
3. The guard (`auth/http.py`) hashes the cookie, loads the session row, checks
   revocation, idle and absolute expiry (401), sets `g.user_id`, then checks
   `Origin` and the session-bound CSRF token (403).
4. `routes.py` decodes the body (415/413/400), calls
   `service.update_program(g.user_id, ...)`.
5. `service.py` opens a transaction, loads the row **scoped by owner** (404 if
   absent or foreign), checks the revision (409), validates, checks name
   uniqueness for that owner, and `SqliteStore.replace` updates the row.
6. `COMMIT` (fsync); only then the `200` with the new `ETag` is sent.
Running a collection never touches this path: the studio fetches the stored
cases, then sends each `source` to `POST /rpc`.

**Rationale and tradeoffs.**
* *SQLite:* transactional, durable, zero-ops, one file to back up; the
  single-process requirement avoids its single-writer limitation. A single
  shared connection behind a re-entrant lock keeps the code simple at the cost
  of serialising requests, fine at this scale.
* *Durable sessions:* a restart does not sign everyone out and cannot lose a
  user's work flow; cost: session hashes are in the database, so backups drop
  them and restore revokes all sessions.
* *Argon2id 19 MiB, t=2, p=1:* OWASP's minimum profile; measured about 21 ms
  per hash, so sign-in stays responsive while each offline guess costs memory.
  A heavier setting is one environment variable away.
* *Rate limits:* per account (stops guessing one password list), per address
  (stops spraying), both bounded so an attacker cannot lock an account forever
  with one burst. The known residue: a persistent attacker can keep re-locking
  a victim in 15-minute steps. Mitigation beyond this scope: per-device
  remember-me tokens or CAPTCHAs.
* *Deployment assumptions:* one process, loopback HTTP for development;
  HTTPS terminator for anything else; trusted network for `/rpc`.

## 2. Authentication, sessions and authorization

**Registration** (`auth/service.py:register`): throttle by address, validate
the username, apply the password policy, hash, insert. A duplicate username
hits the `UNIQUE(username_key)` constraint and is swallowed, so the response is
the same `202`; the password was hashed first, so time is also equal
(`test_register_is_a_generic_acknowledgement`,
`test_duplicate_username_keeps_the_original_password`).
**Usernames:** `auth/usernames.py`, trim, `fullmatch` on
`[A-Za-z0-9][A-Za-z0-9_-]{2,31}`, key = lower-case; `users.id` is an opaque
`u_<random>` and is the only ownership key.
**Sign-in** (`login`): throttle check (429), parse username, load user, verify
against the user's hash or a dummy hash (same cost for unknown users), generic
401 on any failure, otherwise clear the account failure key, rehash if the
cost changed, revoke any previously presented session (fixation), create a
new session, return the new session-bound CSRF token.
**Sign-out**: revoke the row, clear the cookie. **`/auth/me`**: id and username
only. **Password change**: needs the current password (throttled; a wrong one
is 400, not 401, so the studio does not mistake it for a dead session), applies
the policy, then in **one transaction** sets the hash, revokes all sessions
and creates a new one.

**Password policy and hashing:** `auth/passwords.py`. NFC first, 15-256 code
points (over-256 rejected before hashing), no composition rules, control
characters refused, blocklist + words-and-digits + repetition + username +
app-name rules. Verification accepts only well-formed `$argon2id$` strings and
returns False on any exception (fail closed).

**Sessions:** `secrets.token_urlsafe(32)` (256 bits). The database stores
`sha256(id)`, user, created/last-seen/expires, revoked. Validation on every
request: unknown, revoked, disabled account, idle >= 30 min, absolute >= 12 h
all give 401. Activity renews `last_seen` (written at most every 30 s).
Cookie attributes as in API.md 12. After a restart sessions still validate
(tested: `test_sessions_survive_a_restart_because_they_are_durable`); after a
restore they do not (`test_restore_brings_back_data_and_revokes_sessions`).

**CSRF and Origin:** `GET /auth/csrf` returns a token (anonymous: signed
double-submit bound to an HttpOnly nonce cookie; signed-in: HMAC of the
session hash). Every unsafe request needs an exact allowed `Origin` and a
valid `X-CSRF-Token`; `SameSite=Lax` is only defence in depth. Never logged or
stored in the browser: the session ID (HttpOnly), the CSRF token (memory
only), passwords, verifiers. A source check in the Node suite asserts the
studio code never mentions `localStorage`, `sessionStorage`, `indexedDB` or
`document.cookie`.

**Deriving the account and scoping:** the guard sets `g.user_id` from the
validated session; handlers pass it to `Service`; every `SqliteStore` method
takes `owner` first and every statement filters `owner_id = ?`. Uniqueness is
`UNIQUE(owner_id, name)`, capacity counts `WHERE owner_id = ?`, revisions are
per row, and snapshots store `owner_id` and are loaded with it.
**Cross-account demonstration** (`test_other_users_records_are_404_exactly_like_unknown_ids`):
account B's GET/PUT/DELETE on A's program, collection, and all three case
routes return the same `404 record_not_found` as a made-up ID, and A's data is
unchanged. `test_cursors_are_bound_to_their_account`: A's cursor presented by
B gets the same 400 as an unknown cursor.

**What breaks without each control:** without the guard, an unconverted route
is public; without owner scoping any signed-in user reads everyone's data
(IDOR); without CSRF/Origin a malicious page can make a victim's browser write
to their library; without hashing a database leak reveals passwords; without
session rotation a planted session ID survives login (fixation); without
throttling passwords can be guessed online.

## 3. REST API and durable storage

Routes, ETags, `If-Match` order of checks (404, 428, 400, 409, then body,
uniqueness, capacity), snapshot pagination and error codes are in API.md and
`schema/openapi.yaml`; `test_documented_routes_match_the_implementation` and
the conformance tests keep them in sync with the code.

**Schema** (`studio_db/db.py`): `users(id, username, username_key UNIQUE,
password_hash, ...)`; `sessions(id_hash PK, user_id FK, created_at,
last_seen_at, expires_at, revoked_at)`; `throttle(key, failures, window_start,
locked_until)`; `programs` and `collections` (`seq` for creation order,
`owner_id` FK, `revision`, `UNIQUE(owner_id, name)`); `cases(collection_id FK,
position, id, name, source, description, expected_json,
UNIQUE(collection_id, name))`; `snapshots(token, owner_id FK, kind,
items_json, created_at, last_used_at)`. All foreign keys cascade on delete.

**Transactions and durability:** every mutation is one `BEGIN IMMEDIATE ...
COMMIT`; WAL + `synchronous=FULL`. A case change rewrites the parent row and
its ordered cases in the same transaction, so a reader or a crash never sees
half of it. `Database.before_commit` lets tests raise at the last moment:
`test_failed_commit_leaves_the_prior_state_and_is_not_reported_as_saved` shows
a 500 and an unchanged collection; the subprocess test kills the process with
`os._exit(9)` before and after commit and checks that the database reopens
with `integrity_check` ok and shows either the complete prior state or the
complete new one (revision and case together).

**Restart, backup, restore:** see README. The demonstration commands:
`python dbtool.py backup`, `python dbtool.py verify FILE`, stop the service,
`python dbtool.py restore FILE --yes`. Stopping the service is the operator's
duty: the tool only refuses when a write is in flight, not for an idle service
(`test_restore_cannot_detect_an_idle_open_service`). Restore validates first and leaves the
live database untouched on any failure
(`test_restore_is_validated_before_touching_live_data` feeds garbage, an
empty file, a foreign SQLite file and a corrupted backup).

## 4. LAMBDA3 implementation walkthrough

Source file `LAMBDA3/lambda3.py` (about 1,900 lines), reached only through
`lambda_service.py` and `jsonrpc.py`.

**Scanning.** `_tokens` runs one compiled regex over the text: whitespace,
`#` comments, integers, names and symbols (`=>`, `->`, `<=`, ... listed before
single characters so the longest match wins). Names found in `_KEYWORDS`
(`lam fix if then else let in end list_cons ...`) get their own token kind.
An unmatched character raises a syntax error with line and column.

**Parsing.** `_Parser` is hand-written recursive descent with one token of
lookahead (`take`/`accept`); precedence is encoded by one method per level
(comparison, additive, multiplicative, unary, application). It builds an
immutable AST of dataclasses: `D0Eint`, `D0Evar`, `D0Eop2`, `D0Elam`,
`D0Efix`, `D0Eapp`, `D0Eif0`, `D0Elets`, `D0Etupl`, ...

**Type checking.** `d0exp_typecheck` is bidirectional with unification:
`_TypeSolver` creates fresh meta-variables (`TMeta`), `unify` records
substitutions and runs an occurs check (`infinite type`), and type schemes
(`_Scheme`) are instantiated at each use of a polymorphic name. Types:
`sint`, `bool`, tuples, functions, lists, options, arrays, lazy values and
stream cells. Errors raise `TypeCheckError` (for example an unbound variable or
`+: expected bool, got sint`); parse errors raise `LambdaSyntaxError` with a
position. Both are caught in `lambda_service.parse_and_typecheck` and become
RPC errors `-32010` (syntax) and `-32011` (type).

**Evaluation.** `d0exp_evaluate(expr, env)` is a big-step, **call-by-value**
interpreter: operands and arguments are evaluated before a function is applied.
Values are `D0Vint`, `D0Vbtf`, `D0Vlam`/`D0Vfix` (closures capture their
environment), tuples, lists, options, arrays and explicit lazy cells
(`lazy_make`/`lazy_eval`, memoized). An environment is a linked list
(`ENVnil`/`ENVcns(name, value, rest)`); `d0env_search` walks it from the
innermost binding outward, which gives lexical scoping. `fix f(x). body` binds
`f` to the closure itself in the callee's environment, which is how
recursion works.

**Compilation.** `d0exp_compile` / `d0exp_compile_js` lower the AST into a
small shared instruction form (`_PyAssign`, `_PyDef`, `_PyIf`), then emit
Python or JavaScript text with a runtime prelude (`_lambda_list_cons`,
`_lambda_format`, ...). The service returns the text and **never executes it**.
`LAMBDA3/mytest/check_examples.py` compares compiled and interpreted results
for the sample programs.

**JSON-RPC glue.** `jsonrpc.py` validates the envelope (parse error `-32700`,
invalid request `-32600`, unknown method `-32601`, bad params `-32602`),
dispatches `lambda.typecheck`, `lambda.interpret`, `lambda.compile` and
`service.health`. `lambda_service.interpret` parses and type-checks in the
server process, then evaluates in a **spawned worker process** with a 5 s
deadline and a raised recursion limit; on timeout the worker is killed
(`-32012`). Only plain strings cross the pipe, and tracebacks are never
returned. Limits: 64 KiB source, 1 MiB body (Assig07/RPC.md).

**Trace of a small program** (`let x : sint = 2 in x * 3 end`), produced by
running `LAMBDA3` directly:

1. Tokens: `let`, `name x`, `:`, `name sint`, `=`, `int 2`, `in`, `name x`,
   `*`, `int 3`, `end`, `EOF`.
2. AST: `D0Elets(arg1=[D0Cval('x', D0Eint(2), ann=TSint())],
   arg2=D0Eop2('*', D0Evar('x'), D0Eint(3)))`.
3. Type check: `x : sint` (annotation unified with `D0Eint`), `*` unifies both
   operands with `sint`, result type `sint`.
4. Evaluate: bind `x = D0Vint(2)` in a new `ENVcns`; evaluate the body:
   `D0Evar('x')` finds 2 in the environment, `D0Eint(3)` is 3, the product is
   `D0Vint(6)`, formatted `6`.
5. Compiled to Python, `_lambda_main` is `_v1 = 2; _v2 = 3; _v3 = (_v1 * _v2);
   return _v3`.
6. Errors: `if then` gives a syntax error ("Expected an expression", line 1);
   `1 + true` gives a type error (`+: expected bool, got sint`).
Through the service these are `lambda.interpret` results `{ "type": "sint",
"value": "6" }`, `-32010`, and `-32011`.

**Tests.** `client_tests/integration.test.js` runs value, syntax-error,
type-error, wrong-expectation, timeout and runaway-recursion cases through the
real service; the Assign07 suites (not re-run here) cover the language
itself. This submission re-ran only the studio-level cases above.

## 5. Integration, evidence, limitations

**From saved case to result.** A case stores `source` and `expected`
(`{kind: value|error}`). The studio re-fetches the saved collection, sends each
`source` to `/rpc`, and `runner.js` maps the JSON-RPC outcome (`result`,
`-32010`, `-32011`, timeout, other) to an outcome and compares it with
`expected`. Each result records the case ID, name and the exact source it ran;
editing a case during a run cannot change a result already produced
(`runner.test.js`: "each result carries the case id, name, source and expectation that produced it" and "edits made while the run is in flight cannot mislabel results"; `studio.test.js`: "edits and deletes during a run do not mislabel its results").
**Why the database never executes source:** it keeps the trust boundary small
(a stored program cannot hurt the library service), keeps CRUD fast and
deterministic, and leaves a single place with sandboxing, deadlines and limits.

**Testing strategy.** (1) Python HTTP tests through Flask's test client against
a real SQLite file per test (auth, sessions, CSRF, ownership, API behavior);
(2) subprocess tests for crashes and the `dbtool` CLI; (3) conformance tests
tying OpenAPI to responses and routes; (4) Node unit tests of the adapters and
controller with scripted fetches; (5) one Node suite against a real server
with real Argon2id, cookies, sessions and LAMBDA3. Example "what each proves":
`test_every_registered_api_route_is_protected_or_explicitly_public` walks the
URL map, so a forgotten route fails the build; `test_process_killed_around_commit_is_consistent`
kills a real process mid-commit; the integration test
"unsaved edits survive a revoked session" has a second browser change the
password, the first gets a 401, keeps its editor text, signs in again with the
new password, and saves. Results are in TESTING.md: 362 Python tests pass and
89 Node tests pass against a live server. Not verified: real browsers, TLS,
power loss, public deployment.

**Limitations and out of scope:** password reset or recovery, email
verification, MFA, identity proofing, account deletion, automated backup
rotation or encryption, TLS termination, and production operations; the
account-lock residue noted above; public `/rpc`.

**Next improvement:** hash-chained audit events plus an admin command that
lists sign-ins and revocations. It would make the throttling and session
controls observable and is the missing piece for noticing the
re-locking attack above, without adding external providers.
