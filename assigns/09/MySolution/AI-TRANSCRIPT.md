# AI use transcript

**AI was used for this assignment.** This document records the tool, the
prompts that shaped the work, what the AI proposed and got wrong, and how the
result was checked.

## Tool

* **Claude Code** (Anthropic's command-line coding agent) running the model
  **Claude Sonnet 5.5**. It read the assignment and the earlier assignments in
  this repository, wrote the code, tests and documents in this directory, and
  ran the tests and the server on this machine. No other AI tool was used.

## Meaningful prompts (the student's own words, lightly trimmed)

1. *"check out the assignment 9 in the cloned repo. we need to implement the
   assignment within our own repo within this directory. look at the assignment
   9 markdown file and come up with a plan for implementation, then report
   back."* The AI read `Assign09.md`, the Assign07 JSON-RPC service, the
   Assign08 client and the LAMBDA3 library, and reported a plan: layered Flask
   service, in-memory store behind an interface, a studio client with a storage
   adapter, tests, documentation.
2. *"okay, after each step check in with me for a manual review of the code. i
   will approve and then you will proceed with the next step."* This set the
   working method. The AI stopped after each step: (1) API specification,
   (2) database service and API tests, (3) studio client and `/rpc`
   integration, (4) client and integration tests plus documentation.
3. After steps 1 to 3 the student replied with an approval (*"i approve,
   proceed"*, *"looks good, move to step 3"*, *"go ahead and review"*) before
   the AI continued.
4. For this document the student asked that it cover AI usage only.

## What the AI proposed or decided (and where it is recorded)

* **Step 1, contract** (`API.md`, `schema/openapi.yaml`). Beyond the
  assignment's required error codes the AI added `precondition_required` (428)
  and `method_not_allowed` (405), because the assignment fixes the statuses but
  not their codes. It also chose the check order for mutations (404, 428, 400
  for a malformed `If-Match`, 409 stale, then body validation, duplicate name,
  capacity) and all numeric limits (`API.md` sections 5 and 6).
* **Step 2, service.** Layers `routes.py` / `validation.py` / `service.py` /
  `store.py` / `memory_store.py`. Records are treated as immutable and replaced
  on update, so list snapshots can hold references instead of copies; a snapshot
  is saved only when a second page exists; snapshots are an LRU of 32. One
  re-entrant lock makes each mutation atomic.
* **Step 3, client.** Plain ES modules with no build step: `storage-adapter.js`
  (all REST details), `rpc-client.js`, `runner.js` (pure matching and run
  logic), `studio.js` (state and workflows, no DOM), `ui.js` (rendering). Results
  of a collection run are tied to a snapshot of each case, so edits during the
  run cannot mislabel them. The AI added an explicit, confirmed "Save my version
  over it" after a conflict, in addition to the required "Reload server copy".
* **Reuse.** `jsonrpc.py` and `lambda_service.py` are Assign07's service,
  copied unchanged; `LAMBDA3/` is the copy supplied with Assign08 (Assign07's
  plus the `%` operator); the `NetworkError`/RPC-client structure follows
  Assign08's `rpc-client.js`. Everything under `studio_db/`, `studio_host.py`
  and the other `static/` files was written for this assignment.
* **Step 4, tests.** The AI designed the Python and Node suites, a fake storage
  for controller unit tests (used only there), and an integration test that
  runs against a started server with the real LAMBDA3 service.

## What the AI got wrong, and how it was found

* **Wrong test expectations.** Two first-draft tests were incorrect: a
  `json=None` test request sends no body, and an update arriving after a delete
  is a 404 and not a 409. The failing runs showed this; the tests, not the
  service, were corrected.
* **Static files returned 404.** Flask's built-in `/static` route in the API
  app shadowed the studio's own. A `curl` of the client modules showed it; the
  API app now disables its static folder.
* **A client bug that unit tests of the controller could not show.** The `h()` helper
  registered `onClick` as the DOM event `"Click"`, so no button would have
  worked in a real browser. A jsdom smoke run that clicked buttons failed on the
  first click and exposed it; it was fixed before the UI tests were written.
* **A test whose name claimed more than it checked.** The first "never
  terminates" integration test finished in 0.3 s, which did not fit a 5 s
  timeout. Querying `/rpc` showed infinite recursion returns `-32603` (an
  unexpected server error), not a timeout. The test was rewritten to cover both
  cases honestly: a real timeout (`fib(30)`) and the server error.
* **Shell slip.** A first attempt to edit a file with macOS `sed -i` failed on
  syntax; the edit was redone with the editor tool.

## Review and testing

* **Manual review by the student after every step.** The AI reported the files,
  design decisions and caveats of each step and waited for approval before
  starting the next.
* **Automated checks run by the AI after every change:** 253 Python tests and 64
  Node tests (see `TESTING.md` for the mapping and observed results), the
  concurrency tests repeated 15 times to look for flakiness, and the OpenAPI
  file loaded and used to validate real responses.
* **Checks against the real services,** not mocks: the controller flows, the
  jsdom UI flow and the final integration tests were run against a live server
  using the real LAMBDA3 service.
* **Limits of that checking:** the UI was exercised in jsdom, not in a real
  browser, and the AI cannot judge the visual layout.
