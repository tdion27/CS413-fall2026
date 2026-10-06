# AI transcript and review record

This assignment used Codex as an implementation assistant. Important prompts
asked it to inspect `Assign04.md`, verify the supplied `lambda1.py`, proceed
through the implementation plan one step at a time, pause after each step for
human review, and test each completed boundary.

Codex suggestions used in the implementation included:

- a Flask MVC decomposition with explicit model, controller, view, and backend
  adapter boundaries;
- a restricted Python AST reader instead of `eval` or `exec`;
- revision-aware result and generated-artifact contracts;
- model tests independent of Flask and controller tests with a substitute
  backend;
- escaped literal output and loopback-only startup.

The implementation was reviewed during each step. The `lambda1.py` API,
binding behavior, evaluator results, error sentinel behavior, and parser
rejections were directly inspected. A browser smoke test then caught and
prompted correction of a form-dispatch issue where duplicate submit fields
prevented Apply from being recognized. The corrected form was retested through
manual Apply, Lint, Interpret, source replacement, placeholders, canned
factorial/Fibonacci examples, disabled Execute, and literal HTML-like output.

Automated tests were run after the correction with the declared Flask
dependency installed in a temporary local virtual environment. The final run
reported 17 passing tests. The virtual environment is a verification artifact,
not part of the intended submission.
