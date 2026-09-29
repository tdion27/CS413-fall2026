# LAMBDA Testing Environment Requirements Specification

## 1. Purpose

This document specifies a small, browser-based environment for writing,
compiling, running, and testing LAMBDA programs. The environment is intended
to make it easier for students and the instructor to experiment with LAMBDA
without directly using the language tools. It also provides a repeatable way
to keep examples as tests while the LAMBDA compiler evolves.

This document specifies the behavior of the testing environment. It does not
specify or implement the LAMBDA compiler, interpreter, language syntax, or
compiler algorithms.

## 2. Stakeholders and goals

### 2.1 Students writing LAMBDA programs

Students need to enter or import programs, run them, understand results and
errors, preserve examples, and return to their work later.

### 2.2 Students testing or changing the compiler

These students need to compile programs independently of running them, inspect
available compiler artifacts, create named tests, run test collections, and
identify regressions after compiler changes.

### 2.3 Instructor

The instructor needs to move quickly between examples during lectures, modify
an example without losing the original, show results, and optionally display
compiler-produced information such as an abstract syntax tree or generated
code.

### 2.4 Compiler-development team

The compiler team needs a documented integration boundary so that the user
interface can be developed before the real compiler is ready and connected
later without redesigning the entire environment.

### 2.5 Project team or maintainer

The maintainer needs a local setup that another person can follow and a system
whose behavior remains understandable as the compiler interface changes.

## 3. Scope and priorities

### 3.1 First-version scope

The first version shall be a locally runnable application accessed through a
commonly used web browser. It shall support individual users working with
programs and named tests on a student's or instructor's computer.

The first version includes editing, examples, import and persistence,
compilation, execution, result and error presentation, cancellation,
compiler-artifact inspection when available, and repeatable test collections.

Requirements marked **Must** are essential to the first version. Requirements
marked **Should** are important but may be adjusted if the compiler interface
or schedule requires it. Requirements marked **Could** are useful extensions
that are not required for the first version.

### 3.2 Out of scope

The following are outside the first-version system boundary:

- Developing or changing the LAMBDA compiler itself
- A public hosted website
- User accounts, authentication, or server-side account management
- Several people editing the same program simultaneously
- Sophisticated visual effects or full integrated-development-environment
  features
- Mandatory class-wide sharing of test collections

Class sharing is a possible future feature, but the brief states that it can
be omitted from the first version.

### 3.3 System boundary

The environment owns the browser interface, program and test editing,
persistence, request coordination, result presentation, and test reporting.
The compiler or interpreter owns parsing, compilation, execution, and the
production of compiler-defined artifacts and diagnostics. The environment
shall not infer that a program is wrong merely because the compiler service is
unavailable.

## 4. Clarification questions, assumptions, and unresolved issues

No stakeholder answers have been recorded. The assumptions below are working
decisions for this specification, not claims about decisions already made by
the instructor.

### 4.1 Clarification questions

| ID | Question | Why the answer matters |
|---|---|---|
| Q-01 | What representation should students edit in the first version: source notation, Python-constructed abstract syntax trees, or both? | The brief says the current interpreter works with Python-built ASTs while source notation is still being discussed. This determines the editor input format, import format, and compiler adapter. |
| Q-02 | What compiler interface will be provided, and what inputs and outputs will it support? | The environment needs a stable integration boundary for compile, run, diagnostics, and optional artifacts. |
| Q-03 | Where should programs and tests be stored: browser-local storage, files, or both? | The brief requires preservation across refreshes and later sessions but does not specify the storage mechanism or portability expectations. |
| Q-04 | Which file formats should import and export support, and should a file include only a program or also its named tests and expected results? | Students should not have to retype saved programs, but the file model and portability requirements are unspecified. |
| Q-05 | Which result types and comparison rules should tests support beyond integers and Boolean values? | The test runner needs to know how to compare expected results and report mismatches. |
| Q-06 | How should an expected compilation error be identified: error category, source location, message pattern, or another structured property? | Negative tests must be repeatable without relying on fragile presentation text. |
| Q-07 | What limits should apply to programs that run for a long time or do not terminate? | The brief requires stopping such programs, but does not specify a timeout, resource limit, or cancellation guarantee. |
| Q-08 | Which compiler artifacts are required in the first version, and what should the interface display when an artifact is unavailable? | ASTs and generated code are useful only when the compiler produces them; the first-version priority and fallback behavior need agreement. |

### 4.2 Working assumptions

| ID | Assumption | Impact |
|---|---|---|
| A-01 | The first version will use a compiler adapter with separate operations for compilation and execution, even if the initial adapter uses sample responses. | Keeps the interface independent of the unfinished compiler and supports later integration. |
| A-02 | Until Q-01 is answered, the specification treats the editable program as an opaque compiler-supported program representation. The implementation shall not invent or standardize LAMBDA syntax. | Prevents the testing environment from making an unsupported language decision. |
| A-03 | Persistence will be local to the user's computer and will not require accounts or a hosted service. | Satisfies the local-first scope while leaving the exact browser/file mechanism unresolved. |
| A-04 | A test expectation will use structured result data when available rather than comparing arbitrary screen text. | Makes test results repeatable and independently verifiable. |
| A-05 | Sample compiler responses may be used during interface development, but every sample result will be visibly labeled as simulated or demonstrative. | Prevents users from mistaking a demonstration for actual compilation. |
| A-06 | Proposed response-time targets in the quality requirements are acceptance targets proposed by the project team, not stakeholder commitments. | Makes measurable quality criteria possible without presenting invented targets as stakeholder decisions. |

### 4.3 Unresolved issues

The exact LAMBDA notation, compiler protocol, artifact schema, persistence
format, result comparison rules, execution limits, and required browser matrix
remain unresolved until the stakeholder or compiler team answers the relevant
questions. Requirements depending on these choices are deliberately expressed
through an adapter or structured interface rather than a specific framework,
language, or file format.

## 5. Functional requirements

Each requirement is intended to describe one independently testable system
behavior. Priorities use **Must**, **Should**, and **Could** as defined above.

### Program editing and examples

| ID | Priority | Requirement |
|---|---|---|
| FR-01 | Must | The system shall provide an editor in which a user can create, view, modify, and delete the current LAMBDA program representation supported by the configured compiler adapter. |
| FR-02 | Must | The system shall allow a user to paste program content into the editor without requiring the user to retype it. |
| FR-03 | Must | The system shall provide a set of starter examples that a user can select and load into the editor. |
| FR-04 | Must | When a user modifies a starter example, the system shall preserve access to the original example and shall make the modified program a separate editable instance. |
| FR-05 | Must | The system shall allow a user to import a supported program file and shall report an understandable import error without discarding the currently preserved work when the file cannot be read or interpreted. |
| FR-06 | Must | The system shall allow a user to save a program and later reopen it from the same local environment. |
| FR-07 | Must | The system shall preserve saved programs and named tests across a page refresh and, subject to the selected local storage mechanism, across a later session. |

### Compilation, execution, and results

| ID | Priority | Requirement |
|---|---|---|
| FR-08 | Must | The system shall allow a user to submit the current program for compilation without executing it. |
| FR-09 | Must | The system shall allow a user to submit the current program for execution and shall display the resulting value or execution outcome returned by the compiler or interpreter. |
| FR-10 | Should | When the compiler returns an abstract syntax tree, generated code, or another supported artifact, the system shall allow the user to inspect that artifact separately from the ordinary run result. |
| FR-11 | Must | For a compilation failure, the system shall display a diagnostic that identifies the outcome as a compilation failure and presents the compiler's available explanation. |
| FR-12 | Must | When a compiler diagnostic includes a source position, the system shall identify that position in the editor or provide an interaction that takes the user to it. |
| FR-13 | Must | The system shall present compilation failures, runtime failures, and environment or compiler-connection failures as distinguishable outcome categories. |
| FR-14 | Must | If the environment cannot reach or communicate with the compiler, the system shall tell the user that the compiler service or connection failed and shall preserve the user's program and tests for later retry. |
| FR-15 | Must | The system shall provide a way for a user to cancel an in-progress compilation or execution request when the configured compiler interface supports cancellation or termination. |
| FR-16 | Must | While compilation or execution is in progress, the system shall show that work is in progress and shall keep ordinary navigation and editing actions usable to the extent supported by the browser. |
| FR-17 | Must | The system shall associate each displayed compilation or execution result with the program version that produced it, so that a result from an earlier version cannot be mistaken for a result from a later edit. |
| FR-18 | Should | When simulated compiler responses are enabled, the system shall visibly label the response as simulated or demonstrative and shall distinguish it from a result returned by the real compiler. |

### Named tests and test collections

| ID | Priority | Requirement |
|---|---|---|
| FR-19 | Must | The system shall allow a user to create, name, edit, save, and delete a test containing a program and an expected outcome. |
| FR-20 | Must | The system shall support tests whose expected outcome is a structured value, including at least an integer or Boolean value when the compiler supports those values. |
| FR-21 | Must | The system shall support tests whose expected outcome is that compilation rejects the program. |
| FR-22 | Must | The system shall allow a user to run a selected test collection and shall compare each observed outcome with that test's expected outcome. |
| FR-23 | Must | After running a test collection, the system shall provide a summary identifying which tests passed, failed, or could not be run, together with enough detail to investigate each non-passing test. |
| FR-24 | Must | If one test in a collection fails or produces an unexpected outcome, the system shall record that failure and continue running the remaining independent tests whenever the compiler interface remains usable. |
| FR-25 | Must | The system shall distinguish at least an expected compilation rejection, an unexpected compilation result, an unexpected runtime result, and an environment or compiler failure in test details. |

## 6. Quality requirements

The numerical targets below are proposed acceptance targets based on the brief;
they require stakeholder confirmation and may be revised after browser and
compiler constraints are known.

| ID | Priority | Quality requirement |
|---|---|---|
| QR-01 | Must | The system shall support the main user tasks—selecting an example, editing a program, compiling, running, saving, and running tests—using keyboard-operable controls, and messages shall not communicate essential status or errors by color alone. |
| QR-02 | Must | The system shall preserve user-edited programs and saved tests when a compile or run request fails because of a compiler or environment problem. |
| QR-03 | Must | The system shall keep ordinary editing and interface actions responsive while a compiler request is in progress; as a proposed target, a local editing action should receive visible acknowledgement within 200 ms when the browser is otherwise available. |
| QR-04 | Should | The local setup shall include instructions sufficient for another person to start the environment in a supported browser without requiring a public deployment or user account; the exact browser matrix remains subject to stakeholder confirmation. |
| QR-05 | Must | Given the same saved program, test expectation, compiler version, and compiler response, the system shall report the same test outcome and shall retain enough structured information to reproduce or investigate the outcome. |

## 7. External interfaces and dependencies

### 7.1 Compiler interface

The environment depends on a compiler or interpreter supplied by a separate
project. The integration boundary should expose, at minimum:

- A compile operation that accepts the environment's program representation
  and returns success or a structured compilation diagnostic
- An execution operation that accepts a compilable program and returns a
  structured value or runtime failure
- Optional compiler artifacts, such as an AST or generated code
- Source positions for diagnostics when available
- A way to identify connection or service failures separately from program
  failures
- A cancellation or termination mechanism, if supported by the compiler

The exact protocol, data format, and operation names are unresolved. A
compiler adapter shall isolate those details from the rest of the interface.

### 7.2 Browser interface

The application shall run in a commonly used web browser on the user's local
computer. Browser support, storage APIs, and file-selection behavior are
dependencies that must be documented by the implementation.

### 7.3 Local persistence and file access

The environment requires local persistence for programs and tests. It may also
use local file import and export. The exact mechanism and supported file
formats are unresolved pending Q-03 and Q-04.

### 7.4 Demonstration compiler responses

Before the real compiler is available, the environment may connect to sample
responses or a simulated adapter. Simulated responses must be clearly labeled
and must use the same result categories and data shapes as far as practical so
that the real compiler can later replace the adapter.

## 8. Acceptance criteria

These are proposed future checks. They describe how to establish whether the
requirements are satisfied; they do not report completed implementation tests.

### AC-01 — Load and modify an example

- **Requirement:** FR-03, FR-04
- **Starting conditions:** The application is open and contains an original
  factorial starter example.
- **Action:** The user selects the example, changes its input, and saves or
  runs the modified program.
- **Expected result:** The modified program is available for the action, the
  original starter example remains selectable and unchanged, and the result
  is associated with the modified version.

### AC-02 — Compile without running

- **Requirement:** FR-08
- **Starting conditions:** The editor contains a valid program with an
  observable execution result.
- **Action:** The user chooses compile-only.
- **Expected result:** The system reports compilation success or failure and
  does not display the program's execution result as though it was run.

### AC-03 — Locate a compilation error

- **Requirement:** FR-11, FR-12, FR-13
- **Starting conditions:** The editor contains a program that the compiler
  rejects with a source position.
- **Action:** The user submits the program for compilation.
- **Expected result:** The system labels the outcome as a compilation failure,
  displays the available explanation, and highlights or navigates to the
  reported source position.

### AC-04 — Preserve work during compiler outage

- **Requirement:** FR-14, QR-02
- **Starting conditions:** A program and at least one named test have been
  edited but not yet successfully compiled.
- **Action:** The compiler endpoint is made unreachable and the user submits
  a compile or run request.
- **Expected result:** The system identifies a compiler or connection failure,
  does not label the program as invalid, and preserves the program and test
  so the user can retry later.

### AC-05 — Cancel a non-terminating execution

- **Requirement:** FR-15, FR-16
- **Starting conditions:** The compiler supports termination and the editor
  contains a program that does not finish.
- **Action:** The user starts execution and then selects cancel.
- **Expected result:** The interface indicates that the request was cancelled
  or terminated, returns control to the user, and does not present a partial
  or stale value as the completed result.

### AC-06 — Identify a stale result

- **Requirement:** FR-17
- **Starting conditions:** Program version V1 is running.
- **Action:** Before V1 finishes, the user edits the program to create V2.
- **Expected result:** When the V1 response arrives, the system labels it as
  belonging to V1 and does not present it as the result of V2. The user can
  explicitly determine which version produced the displayed result.

### AC-07 — Run positive and negative tests

- **Requirement:** FR-19, FR-20, FR-21, FR-22, FR-23
- **Starting conditions:** A collection contains one test expecting an integer,
  one test expecting a Boolean, and one test expecting compilation rejection.
- **Action:** The user runs the collection.
- **Expected result:** Each observed outcome is compared with its expectation;
  the summary marks each test as passed or failed and provides details for any
  mismatch.

### AC-08 — Continue after one test fails

- **Requirement:** FR-24, FR-25
- **Starting conditions:** A collection contains three independent tests, with
  the first test configured to produce an unexpected result.
- **Action:** The user runs the collection.
- **Expected result:** The first test is reported as failed, the remaining
  tests are attempted, and the final summary distinguishes the failed test
  from tests that passed or could not be run.

### AC-09 — Simulated response labeling

- **Requirement:** FR-18
- **Starting conditions:** The real compiler is unavailable and the sample
  compiler adapter is enabled.
- **Action:** The user compiles or runs a program.
- **Expected result:** The displayed response is clearly labeled simulated or
  demonstrative, and the interface does not imply that the real compiler
  produced it.

### AC-10 — Persistence after refresh

- **Requirement:** FR-06, FR-07
- **Starting conditions:** The user has saved a program and a named test.
- **Action:** The user refreshes the page and later reopens the application in
  the supported local environment.
- **Expected result:** The saved items remain available according to the
  selected persistence mechanism. If persistence cannot be completed, the
  system reports the problem rather than silently claiming the work was saved.

## 9. Traceability

The following table connects every requirement to the stakeholder brief,
clarification questions, or explicit assumptions.

| Requirement(s) | Source or basis |
|---|---|
| FR-01, FR-02 | Brief: “typing or pasting a short program”; “Students may already have programs saved in files.” Q-01 and A-02 constrain the representation. |
| FR-03, FR-04 | Brief: “Having a few examples to start from”; “modify an example without losing access to the original.” |
| FR-05 | Brief: students already have programs saved in files and should not have to retype them. Q-04 defines unresolved file-format details. |
| FR-06, FR-07 | Brief: students should be able to keep a program and return later; refreshing should not lose examples; students want to return in another session. A-03 records local persistence as a working assumption. |
| FR-08, FR-09 | Brief: asking the system to compile or run a program; sometimes only checking compilation and sometimes seeing the answer. |
| FR-10 | Brief: inspect an AST or generated code when available. Q-08 addresses first-version artifact scope. |
| FR-11, FR-12 | Brief: useful explanations and help finding the source location of a reported problem. |
| FR-13 | Brief: compilation errors and failures while running should not look the same. |
| FR-14 | Brief: compiler reachability problems should not make students think their program is wrong; work should be preserved for retry. |
| FR-15, FR-16 | Brief: long-running or non-terminating programs need a way to stop; the page should remain usable while work is in progress. Q-07 addresses exact limits. |
| FR-17 | Brief: users need to know which program version produced a result after editing during an earlier run. |
| FR-18 | Brief: sample compiler responses are acceptable before the compiler is ready, provided nobody mistakes them for actual results. A-05. |
| FR-19–FR-22 | Brief: named tests contain a program and expected behavior; expected values may be integers or Booleans; some tests expect rejection; collections can be rerun after compiler changes. Q-05 and Q-06 address comparison details. |
| FR-23–FR-25 | Brief: quick summaries should identify what worked, provide detail for failures, and ensure one troublesome test does not make the collection useless. |
| QR-01 | Brief: main tasks should be keyboard-accessible and messages should not depend only on colors. |
| QR-02 | Brief: reliable editing and preserving work during compiler/environment problems. |
| QR-03 | Brief: the environment should respond promptly to ordinary actions even when compilation takes longer. A-06 identifies the numerical target as proposed. |
| QR-04 | Brief: local execution is sufficient, the browser should be one students normally use, and setup should be straightforward. |
| QR-05 | Brief: repeatable tests are more important than sophisticated visual effects; compiler testing requires rerunning collections after changes. |
| Interface and dependency requirements | Brief: current tools use Python-built ASTs, notation is under discussion, the compiler is a separate evolving project, and the interface should proceed before the compiler is ready. Q-01, Q-02, and Q-08; A-01 and A-05. |
| Out-of-scope decisions | Brief: no public website, accounts, or simultaneous collaboration; sharing is useful but can wait; compiler development is separate. |

## 10. Draft review notes

### Issue 1: Program notation was not settled

The brief describes a current interpreter that accepts Python-constructed ASTs
while source notation is still under discussion. Treating source syntax as
already fixed would make the specification prematurely dependent on an
unresolved decision. This was addressed by making the program representation
an adapter-supported input, recording Q-01, and avoiding invented syntax.

### Issue 2: “Save” and “return later” were ambiguous

The brief requires preservation across refreshes and later sessions but does
not state whether data belongs in browser storage, local files, or both. This
was addressed by requiring observable persistence behavior while leaving the
mechanism and file format as questions Q-03 and Q-04, with local persistence
recorded as assumption A-03.

### Issue 3: Compiler failures could be confused with program failures

Without separate outcome categories, a compiler outage could incorrectly look
like a student syntax error. This was addressed with FR-13 and FR-14, which
require distinct categories, appropriate messaging, and preservation of work.

### Issue 4: Results could become stale after editing

The brief specifically raises the case where a program changes while an
earlier run is still working. A generic “show results” requirement would not
make this verifiable. This was addressed with FR-17 and AC-06, which require
version association and explicit stale-result handling.

### Issue 5: Negative tests need a stable expectation model

The brief requires tests that expect compiler rejection but does not say how
to compare errors. This was addressed by supporting rejection as a distinct
expected outcome in FR-21 and recording Q-06 so that error matching can later
be defined without relying only on display text.

### Issue 6: Compiler artifacts may not always exist

ASTs and generated code are useful only when the compiler provides them. This
was addressed by making artifact inspection conditional in FR-10 and recording
Q-08 rather than making unavailable artifacts mandatory.

## 11. Summary of first-version priorities

The first version should prioritize reliable editing and persistence, clear
compile/run outcomes, compiler integration, cancellation, source-oriented
diagnostics, and repeatable named tests. Artifact inspection and simulated
responses are important for development and teaching but should remain
separable from the ordinary simple-run workflow. Class sharing and broader
collaboration should wait until the local single-user workflow is stable.
