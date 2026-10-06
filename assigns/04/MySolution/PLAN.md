# Assignment 4 Implementation Plan

## Current assessment

`MySolution/` is the correct submission root required by `Assign04.md` and is
currently empty. No structural correction is needed yet. The supplied
`lambda1.py` is not present in this assignment folder or elsewhere under the
course directory, so implementation must begin by obtaining that file and
verifying its public constructors and operations before writing the adapter.

The proposed implementation uses Flask with server-rendered HTML and a small
JSON-free form workflow. Flask is easy to explain and test locally, while the
application's own model, controller, view, and backend-adapter modules keep
the MVC boundaries visible instead of making framework directories stand in
for architecture.

## Target directory

```text
MySolution/
├── app/
│   ├── __init__.py              # Flask application factory and configuration
│   ├── model.py                 # Applied source, revisions, results, artifact
│   ├── controller.py            # Request/action orchestration
│   ├── view.py                  # View-model construction and rendering boundary
│   ├── backend.py               # Replaceable protocol and result/artifact types
│   ├── lambda_adapter.py        # Restricted constructor reader + lambda1 adapter
│   ├── errors.py                # Input, language, backend, timeout exceptions
│   ├── templates/index.html     # Accessible controls and literal output display
│   └── static/style.css         # Minimal presentation only
├── tests/
│   ├── test_free_variables.py
│   ├── test_backend.py
│   ├── test_model.py
│   ├── test_controller.py
│   └── test_web.py
├── samples/
│   ├── factorial.py
│   ├── fibonacci.py
│   ├── open_variable.py
│   └── runtime_failure.py
├── lambda1.py                   # Supplied course dependency; do not rewrite
├── README.md
├── ARCHITECTURE.md
├── TESTING.md
├── AI-TRANSCRIPT.md
├── requirements.txt             # Flask and test dependencies, pinned/ranged
└── PLAN.md
```

## Implementation sequence

### 1. Verify the language dependency

Obtain the course-supplied `lambda1.py` and inspect the actual `d0exp`
constructors, `d0exp_fvset`, `d0exp_evaluate`, value types, and `D0V000()`
sentinel behavior. Run tiny direct examples for arithmetic, lambdas, recursive
functions, lets, conditionals, pairs, and malformed calls. Record any API
differences from the brief in `ARCHITECTURE.md`.

### 2. Define the backend contract first

Create typed result data carrying operation, source revision, status, text,
and optional structured data. Use statuses for success, invalid input/language
error, runtime failure, backend failure, and not implemented. Define an
artifact containing at least source revision, artifact kind, and payload; do
not create one for placeholder compilation.

Implement a backend protocol with `lint`, `interpret`, `typecheck`,
`compile`, and `execute`. The real adapter will parse only the allowed
constructor-expression format, never call `eval`, `exec`, a shell, or an
unrestricted Python parser.

### 3. Implement and test language operations

Use the restricted constructor reader supplied or built around the known
constructor set. Enforce UTF-8, input-size, argument, and expression-shape
validation. Lint parses once and calls `d0exp_fvset`, returning a
`frozenset`; sort names deterministically for display and never evaluate.
Interpret parses and calls `d0exp_evaluate` with an empty environment. Detect
`D0V000()` directly and inside pair results, and classify parse, language,
runtime, timeout, and backend failures distinctly. Type-check and compile
return not-implemented results; execute rejects a missing or stale artifact
and never falls back to interpretation.

### 4. Build the application state model

The model owns the applied source name/text, monotonically increasing source
revision, pending editor text, busy flag, result history/current results, and
generated artifact. Applying a valid upload, canned example, or edit creates a
new revision and clears results/artifacts. Rejected input leaves the applied
source intact while retaining pending text and its validation message.

The model enforces: no actions with unapplied edits, no source replacement
while busy, no source operation without applied source, and execute disabled
unless an artifact matches the current revision.

### 5. Add controller and view

The controller will map GET/POST requests to model operations and backend calls,
including file decoding, source-menu choices, Apply/Discard, and five actions
in the required order. It will set/clear busy state in `try/finally`, apply a
bounded execution timeout, preserve state on failures, and allow retry.

The view will render labels, revision, status text, disabled states, source and
results in escaped `<pre>` blocks, and no language logic. Keyboard-friendly
buttons and text status must remain understandable without color. Canned
factorial and Fibonacci values are editable constructor expressions.

### 6. Write focused automated tests

Start with model/backend tests that require no browser. Cover every expression
constructor and binding rule, duplicate free variables, `frozenset`, closed
lint, open lint, lint without evaluation, arithmetic/recursive interpretation,
runtime and malformed input, revision invalidation, rejection preservation,
placeholder statuses, stale/missing execute artifacts, timeout/failure, and
retry. Use a substitute backend in controller tests to prove the controller
boundary without changing the view.

Add Flask client tests for manual entry, upload decoding/size/empty checks,
source replacement, all controls, disabled Execute, literal HTML-like text,
busy/error recovery, and required revision/result display.

### 7. Perform browser smoke testing and documentation

Run the application only on loopback. Manually verify source selection,
factorial/Fibonacci interpretation, open-variable lint failure and correction,
runtime failure after successful lint, placeholders, disabled Execute, and
retry after an injected failure. Record exact steps, expected/observed results,
and F1–F10 traceability in `TESTING.md`.

Write `ARCHITECTURE.md` with the real module dependency diagram, responsibility
table, Load → Lint → Interpret sequence including an undeclared-variable path,
two tradeoff decisions, backend contract, and future compiler/artifact flow.
Write `README.md` with Python/dependency versions, install/start/test commands,
URL, input format, limits, demonstrations, limitations, and the required
200–300 word reflection. Complete `AI-TRANSCRIPT.md` with tools/prompts,
review decisions, and test evidence.

### 8. Clean-checkout verification

From a fresh checkout, create a new Python 3.12+ environment, install only
declared dependencies, run the complete automated suite, start the loopback
server, and repeat the smoke test. Remove caches, virtual environments,
secrets, and generated artifacts before submission. Use meaningful commits for
architecture, backend/model, web UI, tests, and documentation.

## Acceptance checklist

- [ ] `lambda1.py` is present and its API is verified.
- [ ] All submission files live under `MySolution/`.
- [ ] MVC and backend boundaries are visible in code and documentation.
- [ ] Restricted parsing, real free-variable lint, and real interpretation work.
- [ ] Placeholder type-check/compile and artifact-only execute behavior work.
- [ ] F1–F10, bounded execution, literal output, and state preservation work.
- [ ] Automated tests and browser smoke results are recorded and reproducible.
- [ ] README, architecture, reflection, samples, and AI transcript are complete.
