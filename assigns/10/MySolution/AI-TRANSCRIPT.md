# AI assistance

AI (Claude Code, model Claude Sonnet 5.5) was used throughout this assignment,
working in the student's repository at their direction. This file records what
it did and how the work was reviewed. It is a summary, not a verbatim log.

## What the assistant did

1. **Read the assignment and the Assign09 solution, then proposed a plan**
   (store, scoping, auth layer first; then recovery tooling, studio UI, tests,
   documents). The student approved the plan and the added dependency
   `argon2-cffi`, and chose to skip the public-deployment bonus.
2. **Implemented steps 1-3** (SQLite store with transactions and migrations,
   per-account scoping through the service and routes, the `auth/` layer:
   Argon2id passwords and policy, sessions, CSRF/Origin guard, throttling).
   The student reviewed that code by hand before the work continued.
3. **Implemented the rest:** `dbtool.py` (backup, verify, restore, check),
   the sign-in/registration pages and auth adapter, the studio's session-expiry
   behavior, the automated tests, the OpenAPI/API/README/TESTING documents, and
   the explanation and slides.
4. **Ran the tests and reported results** (see TESTING.md for exact numbers
   and gaps). Failures found along the way and fixed: pagination and
   concurrency tests that assumed the old in-memory store; a missing
   error-code enum in the OpenAPI schema (caught by the conformance test); a
   login path that rejected a still-signed-in browser's token; an
   over-strict test password that the username rule correctly rejected.

## What was reused

The Assign09 REST API and studio client, the Assign07 LAMBDA3 service and the
LAMBDA3 language implementation were reused unchanged (the studio client and
`studio_db` were adapted as described above). `Assig07/RPC.md` is the
student's own Assign07 contract with a short deployment note added.

## Review and responsibility

* The student read and approved the authentication, storage and scoping code.
  Later code (recovery tooling, UI changes, tests, documents) was generated
  by the assistant and checked by running the test suites; the student should
  re-read it before presenting.
* Security claims in the documents were checked against the code and tests as
  written; where something could not be verified (real browsers, TLS, power-loss
  durability, public deployment) TESTING.md says so rather than claiming it.
* No secrets, credentials or real passwords were placed in the repository;
  the passwords in tests are throwaway fixtures.
