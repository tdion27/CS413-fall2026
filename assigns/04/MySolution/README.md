# Assignment 4: LAMBDA MVC Web Front-End

## Runtime and setup

This application requires Python 3.12 or later. From `MySolution/`:

```text
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -p 'test_*.py'
.venv/bin/python -m flask --app app:create_app run --host 127.0.0.1 --port 5000
```

Open <http://127.0.0.1:5000/>. The server binds to loopback only.

## Supported input

The editor accepts one Python constructor expression representing a `d0exp`,
not a Python script. Constructor names are whitelisted by the restricted reader;
imports, attribute access, arbitrary calls, lists, and keyword arguments are
rejected. Comments, nested constructors, multiline input, and negative integer
literals are supported. Source is limited to 100,000 characters and uploads
must be valid UTF-8.

## Demonstration

1. Select **Factorial (canned)** and press **Load source**. Press **Interpret**
   to see `D0Vint(arg1=120)`.
2. Select **Fibonacci (canned)** and press **Load source**. Press **Interpret**
   to see `D0Vint(arg1=21)`.
3. Select **Manual input**, enter `D0Evar("x")`, apply it, and press **Lint**.
   The result reports `Undeclared variables: x.` Edit the expression to
   `D0Eint(42)`, apply it, and Lint passes.
4. Apply `D0Eop2("/", D0Eint(1), D0Eint(0))`. Lint passes because the expression
   is closed, while Interpret reports a runtime failure.
5. Type-check and Compile report that they are not implemented. Execute remains
   disabled because no generated-code artifact exists.

## Execution bounds and limitations

Each controller operation has a five-second response timeout. A timed-out
operation releases the model's busy state and permits retry; the current
thread-based bound does not forcibly terminate Python code already running in
the worker. Interpretation is therefore local and single-user, as required by
the brief. Type-checking, compilation, and generated-code execution are
placeholders. There are no accounts, persistence, public hosting, or saved
collections.

## Reflection

MVC helped most by making state rules testable without a browser. The model
owns revisions, pending edits, result invalidation, and busy state, so those
rules do not depend on which HTML control submitted a request. The backend
protocol also made it straightforward to substitute a failing or recording
backend in controller tests. The view stays concerned with labels, disabled
controls, escaped output, and status text rather than understanding LAMBDA
evaluation.

The difficult separation was deciding where parsing and error classification
belonged. It was tempting to let the controller parse input because it already
handles uploads, but that would make HTTP behavior part of language tooling.
Keeping the restricted reader and interpreter adapter together made the
language boundary clearer. A second challenge was preserving editor text when
an attempted source replacement is rejected; using one submitted form lets the
controller synchronize pending text before the model enforces its rules.

The architecture makes a real compiler easier to add later. A compiler adapter
can return an artifact tagged with the current source revision, and the model
will invalidate it whenever source changes. Execute can then consume that
artifact through the existing backend protocol without silently recompiling.
This also keeps future compiler failures visible as revision-aware results
instead of allowing stale generated code to appear trustworthy.
