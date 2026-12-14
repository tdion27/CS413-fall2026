---
marp: true
theme: default
paginate: true
title: Password-authenticated, crash-resilient LAMBDA-studio
---

# Password-authenticated, crash-resilient LAMBDA-studio
CS413 Assignment 10, final project

Multi-user studio: passwords, sessions, CSRF, per-user data, durable SQLite, real LAMBDA3

<!-- Render with Marp (`marp SLIDES.md -o slides.pdf`) or present the Markdown directly. Notes below each slide are speaker notes. -->

---

## What was built

- Register / sign in with an app-managed password (Argon2id)
- Opaque server-side session in an HttpOnly cookie
- CSRF token + exact Origin check on every state change
- Every program, collection, case scoped to the verified account
- SQLite, transactions, backup / restore / integrity check
- Test cases run by the real LAMBDA3 JSON-RPC service

---

## Architecture

(Show the README diagram.)

Browser forms → auth adapter → **guard** (session 401 / Origin+CSRF 403) → routes → service → store → SQLite
Browser → `POST /rpc` → LAMBDA3 (no accounts, no cookies, no library data)

Boundaries: `auth/` has no Flask; `studio_db/` gets only `g.user_id`; the DB never runs LAMBDA.

---

## One action, end to end: Save

1. `saveProgram()` → storage adapter → `PUT /programs/{id}` + `If-Match` + `X-CSRF-Token`
2. Browser attaches the cookie + Origin
3. Guard: hash cookie → session row → expiry/revocation → CSRF/Origin
4. Service: transaction, `WHERE owner_id = ?`, revision check, uniqueness
5. COMMIT (fsync) → only then `200` + new ETag

---

## Registration, sign-in, password change

- Username: trimmed, 3-32 ASCII, case-insensitive; opaque `u_...` ID owns data
- Register: **same 202** whether the name was taken (hash first so timing matches)
- Login: one generic 401; dummy hash for unknown users; throttled (429)
- Password change: verify current → one transaction: new hash + revoke all sessions + new session + new CSRF token

Demo: register, sign in, `GET /auth/me` shows id + username only

---

## Passwords

- NFC, 15-256 code points, no composition rules, paste allowed
- Blocklist, repeated patterns, username, app name → actionable message
- Argon2id 19 MiB, t=2, p=1 (~21 ms hash here); params live in the hash; rehash on login
- Malformed / non-Argon2id verifier → treated as wrong password (fail closed)

Tests: `test_malformed_or_unsupported_verifier_fails_closed`, `test_hash_is_upgraded_after_successful_login`

---

## Sessions and cookies

- 256-bit random ID; DB stores SHA-256 only
- Idle 30 min, absolute 12 h, enforced every request
- Rotate at login / password change; revoke at logout; password change revokes others
- `HttpOnly; SameSite=Lax; Path=/`, no Domain; `__Host-` + `Secure` on HTTPS
- **Durable**: survive a restart; **restore revokes all**

---

## CSRF and Origin

- `GET /auth/csrf` → token in the JSON body (memory only in the browser)
- Anonymous: signed double-submit with an HttpOnly nonce cookie
- Signed in: HMAC of the session hash (old tokens die at rotation)
- Unsafe methods need exact `Origin` **and** `X-CSRF-Token`; SameSite is only defence in depth
- No CORS; same origin; strict CSP on pages

---

## Authorization and isolation

- Owner comes only from the session (`g.user_id`)
- Every SQL statement filters `owner_id`; uniqueness, capacity, revisions, cursors per account
- Foreign account → **same 404** as an unknown ID
- Cursors bound to the account → same 400 as unknown cursor

Live: user B requests A's program id → 404 identical to a random id

---

## What breaks without each control

| Missing | Consequence |
| --- | --- |
| deny-by-default guard | a forgotten route is public |
| owner scoping | any user reads all data |
| CSRF + Origin | a hostile page writes with your cookie |
| password hashing | leak = passwords |
| session rotation | fixation survives login |
| throttling | online guessing |

---

## REST + storage

- Assign09 behavior kept: ETag / `If-Match`, 404 → 428 → 400 → 409, snapshot pages
- Schema: users, sessions, throttle, programs, collections, cases (ordered), snapshots; FKs cascade
- One `BEGIN IMMEDIATE` per mutation; WAL + `synchronous=FULL`; failed commit → 500, never "saved"

---

## Crash, backup, restore (demo)

```
python dbtool.py backup            # online backup API, no sessions, 0600
python dbtool.py verify FILE
python dbtool.py restore FILE --yes   # stop the service first; validate; keep pre-restore copy
python dbtool.py check
```
Evidence: process killed around COMMIT (`os._exit`) → prior state **or** complete new state; garbage / corrupt backups refused, live DB untouched. Limit: restore only detects an active writer, so stop the service first

---

## LAMBDA3: source to result

`let x : sint = 2 in x * 3 end`

1. Tokens: `let name : name = int in name * int end`
2. AST: `D0Elets([D0Cval('x', D0Eint(2), TSint)], D0Eop2('*', D0Evar x, D0Eint 3))`
3. Type: unify → `sint`
4. Eval (call-by-value, linked-list env): `D0Vint(6)`
5. Compile → Python `_v3 = _v1 * _v2`
Errors: `if then` → syntax (-32010); `1 + true` → type (-32011)

---

## LAMBDA3 internals

- Regex scanner; keywords as token kinds; line/column errors
- Recursive-descent parser, precedence by method; immutable AST dataclasses
- Unification type checker (meta variables, occurs check, schemes)
- Interpreter: closures, `fix` for recursion, explicit memoized lazy cells
- Service: worker process, 5 s deadline, kill on timeout (-32012); never executes generated code

---

## Integration: case → result

- DB stores `source` + `expected`; **never runs source**
- Studio fetches saved cases → `/rpc` per case → compare with `expected`
- Each result keeps case id + the source that ran (edits mid-run can't mislabel)
- Demo: value case, syntax case, type case, wrong expectation → 4 pass / 1 fail

---

## Testing: strategy

1. HTTP tests on a real SQLite file (auth, CSRF, ownership, API)
2. Subprocess tests: crash at commit, CLI backup / restore
3. OpenAPI conformance (routes + responses)
4. Node adapter/controller tests with scripted fetch
5. Live-server Node suite: real Argon2id, cookies, sessions, LAMBDA3

---

## Testing: representative evidence

- `test_every_registered_api_route_is_protected_or_explicitly_public`
- `test_other_users_records_are_404_exactly_like_unknown_ids`
- `test_every_state_change_needs_csrf_and_origin` (11 routes)
- `test_process_killed_around_commit_is_consistent[before|after]`
- `unsaved edits survive a revoked session; the user signs in again and saves`

**Results:** pytest 362 passed; Node 89/89 against a live server

---

## What is NOT verified

- No manual browser run (layout, autofill, Safari cookies)
- HTTPS only structurally (no real TLS)
- Crash = process kill, not power loss
- Throttle tested with a fake clock
- Public deployment bonus: not attempted

---

## Limitations and next step

Out of scope: password reset / recovery, email verification, MFA, account deletion, production ops
Known: persistent attacker can re-lock a username in 15-min steps; `/rpc` is public with limits only

**Next:** audit events + admin report of sign-ins / revocations, to detect that attack
