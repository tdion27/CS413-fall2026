# Architecture

## Components and dependencies

```text
Browser
  │ HTTP form requests / rendered HTML
  ▼
app.controller.Controller ───────► app.view.render_index ─────► templates/index.html
  │                                  (presentation only)
  │ delegates operations
  ▼
model.ApplicationModel ◄──────── BackendResult / Artifact
  │ state rules                         ▲
  ▼                                     │ protocol
backend.Backend ◄──────────── lambda_adapter.LambdaBackend
                                      │ restricted reader
                                      ▼
                                  lambda1.py
```

The controller coordinates requests, the model, and the backend. The model
does not import Flask or templates. The view receives model state and renders
it; it performs no parsing, free-variable analysis, or interpretation. The
backend adapter is replaceable through the `Backend` protocol.

## Responsibility table

| Responsibility | Implementation |
| --- | --- |
| Applied source, pending edits, revisions, busy state | `model.ApplicationModel` in `model.py` |
| Result/artifact invalidation and revision checks | `ApplicationModel` |
| Backend result/status/artifact contract | `backend.py` (`BackendResult`, `Artifact`, `Backend`) |
| Restricted constructor reader | `lambda_adapter.RestrictedConstructorReader` |
| Real Lint and Interpret | `lambda_adapter.LambdaBackend` |
| Placeholder Type-check/Compile and artifact-only Execute | `LambdaBackend` |
| HTTP routing and dispatch | `app/__init__.py`, `app.controller.Controller` |
| View-model boundary and HTML rendering | `app.view.render_index` and `app/templates/index.html` |
| Presentation styling | `app/static/style.css` |

## Backend contract

The backend exposes `lint(source, revision)`, `interpret(source, revision)`,
`typecheck(source, revision)`, `compile(source, revision)`, and
`execute(artifact, revision)`. Every `BackendResult` carries its operation and
source revision. Statuses are `success`, `invalid-input`, `language-error`,
`runtime-error`, `backend-failure`, and `not-implemented`.

Lint returns a `frozenset` in `value`; a nonempty set is a language error and
is displayed in sorted order. Interpret returns the language value in `value`
and text in `message`. `D0V000()` directly or inside a pair is a runtime error.
Compile returns no artifact while it is a placeholder. An artifact must carry
the source revision and Execute rejects missing or stale artifacts without
recompiling.

## Load source → Lint → Interpret

1. The browser submits a source selection or editor content to the controller.
2. The controller synchronizes editor text into `ApplicationModel` and either
   applies a valid source revision or reports a validation error while keeping
   pending text.
3. For Lint, the model reserves the current revision and the controller calls
   the backend adapter.
4. The restricted reader constructs only approved `d0exp` objects. No Python
   code is executed.
5. `d0exp_fvset` computes the free-variable `frozenset` without evaluation.
6. If the set is nonempty, the backend returns `language-error` with sorted
   names, such as `Undeclared variables: x.` The model stores that result.
7. For Interpret, the controller reserves the same applied revision and calls
   `d0exp_evaluate(expression, ENVnil())`.
8. A successful value is stored and displayed as text. Parse errors are input
   errors; division by zero and other evaluator failures are runtime errors.
9. The model releases busy state in both success and failure paths. A source
   change increments the revision and clears all previous results/artifacts.

## Design decisions and tradeoffs

1. **Server-rendered Flask forms instead of a client-heavy SPA.** This keeps
   the view easy to inspect, keyboard-friendly, and simple to test with the
   Flask client. The tradeoff is a full-page request after each action and no
   incremental progress display.
2. **The controller coordinates backend calls while the model owns state.**
   This keeps language tools replaceable and makes controller substitution tests
   direct. The tradeoff is that the controller must carefully reserve and
   release busy state around every call.

## Future type-checking, compilation, and execution

A type-checker can be added behind `Backend.typecheck` and return a successful
or language-error result without changing the view. A compiler can implement
`compile` and return an `Artifact(kind, payload, source_revision)`. The model
would retain it only while its revision matches the applied source. Execute
would pass that artifact to a backend implementation that runs generated code;
it must reject stale artifacts and must not silently invoke the interpreter or
recompile source.
