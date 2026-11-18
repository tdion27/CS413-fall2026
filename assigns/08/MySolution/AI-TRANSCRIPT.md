# AI use transcript

**AI was used for this assignment.** This document lists the tool, the prompts
that shaped the work, what the AI suggested and got wrong, and how the result
was reviewed and tested.

## Tool

* **Claude Code** (Anthropic's command-line coding agent), running the model
  **Claude Sonnet 5.5**. It read the assignment and the provided LAMBDA3 files,
  wrote the code, tests and documents in this directory, and ran the tests and
  the server on this machine. No other AI tool was used.

## Meaningful prompts (the student's own words, lightly trimmed)

1. *"i am trying to git pull from the cloned repo ... but it doesn't seem to be
   working. i need assignment 8 so that we can work on it."* The AI found that
   the pull had been blocked by a stale `.git/index.lock` (left behind by a hung
   `git status`), cleared it once no git process was running, and pulled.
2. *"we now need to complete the assignment. it should be in my own personal
   repo (not the cloned one provided by the professor). come up with a step by
   step plan for the assignment, and begin implementing it. allow me to manually
   review and approve the code before we move to the next step."* This set the
   working method: a six-step plan, with the AI stopping for approval after each
   step. The steps were: (1) `DESIGN.md`; (2) the LAMBDA3 CPS solver and its
   tests; (3) the stream table; (4) JSON-RPC and HTTP; (5) the browser client;
   (6) documentation and the final run.
3. After each step the student replied *"i approve"* (with a short instruction
   to move to the next step) before the AI continued.
4. When an automated permission check blocked the AI's `npm install` (needed for
   the jsdom test dependency), the AI did not work around it and asked the
   student to run it. The student ran `npm install` themselves, and the AI then
   ran the full suite.

## What the AI suggested or decided (and where it is recorded)

* **Event encoding.** LAMBDA3 has no strings or sum types, so events are
  4-tuples `(kind, column, row, board)` with integer kind codes, decoded to JSON
  in `solver.py` (`DESIGN.md` section 3.1).
* **Board order.** Newest-row-first inside the solver so the safety check can
  walk outward; reversed to row order only at the Python boundary.
* **Merging `search` and `try_column`** into one function, because LAMBDA3 has no
  mutual recursion. The CPS structure is otherwise exactly the assignment's
  pseudocode (`DESIGN.md`, Revisions).
* **Polymorphic `check_safe[R]`** so tests can observe which continuation ran.
* **Exhausted-stream marker.** The assignment asks both to "remove exhausted
  streams" and to return `done: true` on later calls; the AI proposed freeing the
  lazy stream immediately but keeping a small marker until close or expiry
  (`DESIGN.md` section 7).
* **Laziness evidence.** A probe that counts forced lazy cells and raises past a
  budget (`tests/lazy_probe.py`), instead of inspecting `<lazy>` text.
* **Reuse.** The JSON-RPC envelope validation, batch handling and HTTP status
  mapping come from the student's Assign07 service, adapted to the new methods.
  `mytest/eight_queens*.lam` were used only as references (idea of a
  newest-first board and the diagonal test); the search, events and
  continuations are new (`DESIGN.md` section 10).
* **Client structure.** Four modules (transport, pure board logic, playback
  state machine, DOM wiring) so everything but the DOM wiring is testable
  without a browser.

## Mistakes the AI made and corrected during the work

* Several of its own **test expectations were wrong** and were fixed against
  measured behaviour, not by loosening the code under test: a lazy-force budget
  that was one too generous (a prefix of `k` events costs exactly `2k - 1`
  forces); a guess that the first 8×8 solution costs under 1,000 forces (it
  costs 3,715); a test that read only 32 events before the first 4×4 solution;
  a test input that was all digits so "uppercase" changed nothing; a `sleep`
  double that blocked playback before it could reach the point under test.
* It first assumed the Flask `Allow` header would be `POST`; Flask adds
  `OPTIONS`, so the handler was changed.
* An `npm install` combined with file writes in one command was blocked by the
  permission check; the files were written separately and the install was left
  to the student.
* It left a few sloppy lines in tests (a dead `if False` expression, an unused
  variable) that it removed after noticing them in its own output.
* The timing of the interpreter (about 13 s for a full 8×8 trace, about a minute
  for 9×9) was measured only after the solver existed; tests and documentation
  were adjusted to enumerate fully only up to 8×8.

## How the work was reviewed and tested

* **Step-by-step review.** The AI stopped after every step and summarised what
  changed; the student reviewed and approved before the next step.
* **Automated tests** (see `TESTING.md`): 238 Python tests and 61 Node tests,
  all passing at the time of writing. The solver tests run the real LAMBDA3
  interpreter and check every event of complete traces (sizes 1–6 and 8×8)
  against an independent direct-style model.
* **End-to-end runs**: the complete 8×8 search through `POST /rpc` (92
  distinct solutions, `done` last), real TCP-socket tests including concurrent
  clients, and the browser client (jsdom) against the real service.
* **Manual runs**: the AI started the real server with `python app.py`, made
  `curl` calls to it, and rendered the page in headless Chrome to check the
  initial layout (which exposed a low-contrast button and an emoji-style queen
  glyph that were then fixed). Animation behaviour was verified by the jsdom
  tests, not by watching it in a browser; `TESTING.md` lists a manual checklist
  for that.
* **Not independently verified by the AI:** how the animation looks and feels in
  a real browser during playback.
