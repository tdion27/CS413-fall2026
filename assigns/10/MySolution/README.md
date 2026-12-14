# LAMBDA-studio: password-authenticated, crash-resilient (Assignment 10)

A multi-user LAMBDA-studio. Users register and sign in with a password; the
server keeps an opaque session in an HttpOnly cookie, checks CSRF and Origin on
every state change, and scopes every program, collection and case to the
verified account. Library records, accounts and sessions live in SQLite and
survive restarts. Test cases are still run by the real LAMBDA3 JSON-RPC
service; the library database never executes LAMBDA source.

| Document | Contents |
| --- | --- |
| [`API.md`](./API.md) | REST + authentication contract, limits, examples |
| [`schema/openapi.yaml`](./schema/openapi.yaml) | OpenAPI 3.0.3 + JSON Schemas |
| [`Assig07/RPC.md`](./Assig07/RPC.md) | the separate public `POST /rpc` LAMBDA3 contract |
| [`TESTING.md`](./TESTING.md) | requirement-to-test map, observed results, gaps |
| [`EXPLANATION.md`](./EXPLANATION.md) | project explanation report |
| [`SLIDES.md`](./SLIDES.md) | presentation slides (Marp markdown) |
| [`AI-TRANSCRIPT.md`](./AI-TRANSCRIPT.md) | AI assistance and review |

## Setup and start

Python 3.12+ (developed on 3.14). Node 20+ only for the browser-client tests.

```bash
cd MySolution
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt            # Flask, argon2-cffi, pytest, PyYAML, jsonschema
python app.py                              # http://127.0.0.1:8000/
```

Open `http://127.0.0.1:8000/` (use exactly this host: allowed origins default
to `127.0.0.1:<port>` and `localhost:<port>`). You are sent to `/signin`;
choose **Create one** to register.

```bash
pytest                                     # 362 tests (includes the live-server Node suite)
npm install && node --test client_tests/   # browser-client tests; integration ones skip without a server
```

### Environment variables

| Variable | Meaning | Default |
| --- | --- | --- |
| `STUDIO_DB_PATH` | SQLite database file | `data/studio.sqlite3` |
| `STUDIO_ORIGINS` | comma-separated exact allowed origins | loopback `127.0.0.1` and `localhost` on `--port` |
| `STUDIO_SECRET_KEY` | CSRF HMAC secret (>= 32 chars); keep out of source control | random per process |
| `STUDIO_IDLE_TIMEOUT`, `STUDIO_ABSOLUTE_TIMEOUT` | session limits (seconds) | 1800, 43200 |
| `STUDIO_ARGON2_MEMORY_KIB`, `STUDIO_ARGON2_TIME_COST` | password hashing cost | 19456, 2 |
| `STUDIO_REGISTER_PER_HOUR` | registrations per address per hour | 10 |

`.env` files, databases and backups are git-ignored and must never be
committed.

### Local HTTP versus HTTPS

The default configuration is loopback-only HTTP: the session cookie is named
`session`, is `HttpOnly; SameSite=Lax; Path=/` with no `Domain`, and is not
`Secure` (browsers do not send `Secure` cookies to plain `http://127.0.0.1`
reliably). **Any `http://` origin that is not loopback is a startup error.**
For HTTPS set `STUDIO_ORIGINS=https://your.host`: the cookie becomes
`__Host-session; Secure`, the CSRF nonce cookie `__Host-csrf; Secure`, and the
app must sit behind a TLS terminator (the bundled Flask server does not do
TLS and is a development server, not for the public internet).

## Architecture

```
 Browser (same origin)
 ┌──────────────────────────────────────────────────────────────────────┐
 │ signin / register pages ─┐      studio UI (ui.js) ── studio.js        │
 │ (auth-pages.js)          │         controller: drafts, dirty, 401 prompt│
 │                          ▼              │                │            │
 │              auth-adapter.js     storage-adapter.js   rpc-client.js    │
 │       (status + CSRF token,      (REST, ETag, cursors,  (JSON-RPC)     │
 │        memory only)               X-CSRF-Token)                        │
 └──────────┬───────────────────────────┬──────────────────┬─────────────┘
   cookie (HttpOnly, automatic)          │                  │
            │ /api/v1/auth/*             │ /api/v1/programs…│ POST /rpc
 ┌──────────▼────────────────────────────▼──────┐  ┌────────▼────────────┐
 │ Flask app (one process)                      │  │ LAMBDA3 service      │
 │  auth/http.py  deny-by-default GUARD         │  │ (Assign07)           │
 │    session → 401; Origin + CSRF → 403        │  │ jsonrpc.py           │
 │  ┌─────────────────┐  ┌───────────────────┐  │  │ lambda_service.py    │
 │  │ auth/ (no HTTP) │  │ studio_db/        │  │  │ LAMBDA3/ parse,      │
 │  │ passwords.py    │  │ routes.py (HTTP)  │  │  │  type-check,         │
 │  │  Argon2id+policy│  │ service.py (rules)│  │  │  interpret, compile  │
 │  │ sessions.py     │  │ validation.py     │  │  │ no account/library   │
 │  │ csrf.py         │  │ store.py interface│  │  │ access, no cookies   │
 │  │ throttle.py     │  │ sqlite_store.py   │  │  └─────────────────────┘
 │  │ service.py      │  └─────────┬─────────┘  │
 │  └────────┬────────┘            │ owner = session's user id
 │           └──────────┬──────────┘            │
 │                      ▼                       │
 │        studio_db/db.py  (SQLite, WAL, FULL, FK ON, transactions)       │
 └──────────────────────┬───────────────────────┘
                        ▼
        data/studio.sqlite3: users · sessions(hash) · throttle
                             programs · collections · cases · snapshots
                        ▲
        dbtool.py: init · check · backup (online API) · verify · restore
```

* **Authentication layer** (`auth/`): plain Python, no Flask, no SQL outside
  `repository.py`. `auth/http.py` is the only glue.
* **Library layer** (`studio_db/`): never imports `auth` internals; it receives
  an owner ID from the route handler (`g.user_id`, set only by the guard).
* **LAMBDA3** is reached only by the browser through `POST /rpc`. The
  library database stores source and expectations and never runs them.

## Accounts and password policy

* Username: trimmed, 3-32 ASCII letters/digits/`_`/`-`, letter or digit
  first, unique case-insensitively. Ownership uses an opaque immutable user ID.
* Password: at least 15 and at most 256 Unicode code points after NFC
  normalization (longer inputs are rejected before hashing; 64+ characters are
  supported untruncated); spaces and any printable Unicode allowed; no
  composition rules; paste and password-manager autofill allowed. Rejected: a
  blocklist (`auth/blocklist.txt`) and words+digits built from it, repeated
  patterns, passwords containing the username or the application name.
* Hashing: Argon2id, 19 MiB, 2 iterations, 1 lane, via `argon2-cffi`; the hash
  string stores algorithm and parameters; rehashed after a successful login if
  the cost setting changed. **Benchmark** (development machine,
  Python 3.14): about 21 ms to hash and 18 ms to verify at these settings: well
  inside an interactive budget, while each guess costs an attacker 19 MiB of
  memory. Raise `STUDIO_ARGON2_MEMORY_KIB` on stronger hosts.
* Registration answers identically for taken and free usernames (the UI
  explains this); sign-in failures are one generic message.
* Throttling: persisted per username and per client address; bounded lockouts
  (`30 s x 2^n`, at most 15 min) that do not extend while locked (API.md 12).

## Sessions

Opaque 256-bit ID in an HttpOnly cookie; the database holds only its SHA-256.
Idle timeout 30 min, absolute 12 h, enforced server-side on every request.
Rotated at sign-in and password change; revoked at sign-out; a password change
revokes the account's other sessions. **Sessions are durable and survive a
service restart** until they expire; restoring a backup revokes all sessions
(backups contain none). CSRF: anonymous signed double-submit before sign-in,
session-bound HMAC after; Origin must be an exact configured origin
(API.md 13).

## Database, backup and recovery

* **Location:** `data/studio.sqlite3` (override `STUDIO_DB_PATH`), plus
  `-wal`/`-shm` while running. Settings: WAL, `synchronous=FULL`,
  `foreign_keys=ON` per connection, 5 s busy timeout. Schema is versioned via
  `PRAGMA user_version` migrations in `studio_db/db.py`; creating or migrating
  is automatic at start, or `python dbtool.py init`.
* **Integrity check:** `python dbtool.py check` (runs `PRAGMA integrity_check`
  and `foreign_key_check`; exit code 1 on failure).
* **Backup (service may keep running):**
  `python dbtool.py backup [--out PATH]` uses SQLite's online backup API, then
  empties `sessions`, `throttle` and `snapshots` in the copy, validates it, and
  writes it with mode `0600` in a `0700` directory (default `backups/`, never
  the live file). A backup contains accounts **including password verifiers**,
  so restrict access to it. It contains no raw session IDs and no deployment
  secret (`STUDIO_SECRET_KEY` is only in the environment).
* **Verify a backup:** `python dbtool.py verify backups/studio-....sqlite3`.
* **Restore (stop the service first):**
  `python dbtool.py restore backups/studio-....sqlite3 --yes`. The backup is
  fully validated (integrity, foreign keys, schema version, required tables)
  and rebuilt beside the live file *before* anything is replaced; the old
  database is kept as `studio.sqlite3.pre-restore-<time>`; stale `-wal`/`-shm`
  files are removed; all sessions are empty, so everyone signs in again. A
  failed validation leaves the live database untouched. **The tool only
  detects an active writer** (`BEGIN EXCLUSIVE`); it cannot tell that an idle
  service is running, so stopping the service first is the operator's duty
  (`test_restore_cannot_detect_an_idle_open_service` documents this).
* **Crash recovery:** SQLite replays or discards the WAL on the next open. No
  manual step; run `dbtool.py check` afterwards if desired.
* **Data retention:** records stay until their owner deletes them. Account
  deletion is **not implemented**; deleting a `users` row would cascade to all
  of that account's records and sessions atomically. Rotate backups yourself
  (for example keep the last 7 daily files); no rotation is automated.

## Limitations (what this does not do)

* No email verification, password reset or recovery, MFA, social login or
  identity proofing: a lost password cannot be recovered. The registration
  form and API reflect that.
* Single process, development WSGI server, no TLS of its own; HTTPS needs a
  reverse proxy or tunnel. The client address used for throttling is the TCP
  peer; behind a proxy every user would share one address.
* An attacker who keeps failing sign-ins against a username can keep it
  locked in 15-minute steps (bounded, not eliminated).
* `POST /rpc` is public and unauthenticated; its protection is size and time
  limits (Assig07/RPC.md), not identity.
* Backups are manual and unencrypted (only permission-protected).
* The per-process CSRF secret changes at restart unless `STUDIO_SECRET_KEY` is
  set; the studio simply fetches a new token.
* The public-deployment bonus was not attempted.
