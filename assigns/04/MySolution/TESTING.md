# Testing record

## Automated command

```text
.venv/bin/python -m unittest discover -s tests -p 'test_*.py'
```

Observed result on October 6, 2026: **17 tests passed**.

## Automated coverage

| Requirement | Automated coverage |
| --- | --- |
| Free-variable rules and `frozenset` | `test_free_variables.py` covers every constructor, duplicates, nested bindings, recursive functions, and let initializer scope. |
| Real Lint without evaluation | `test_backend.py::test_closed_lint_returns_frozenset_without_evaluation` uses division by zero. |
| Interpretation and failures | `test_backend.py` covers arithmetic, factorial, Fibonacci, malformed input, runtime errors, and nested `D0V000`. |
| Source editing and rejection | `test_model.py` covers revisions, pending edits, rejection preservation, and invalidation. |
| Backend substitution and retry | `test_controller.py` injects a recording backend and a fail-once backend. |
| Placeholders and Execute | `test_backend.py` covers not-implemented statuses and stale/missing artifacts. |
| Web controls and literal output | `test_web.py` covers control order, canned source, interpretation, and disabled Execute. |

## Browser smoke test

Application command:

```text
.venv/bin/python -m flask --app app:create_app run --host 127.0.0.1 --port 5000
```

Observed manually in the local browser:

1. Manual input accepted `D0Eop2("+", D0Eint(2), D0Eint(3))`; Apply created
   revision 1, Lint passed, and Interpret displayed `D0Vint(arg1=5)`.
2. Editing to `D0Evar("<b>")` and applying created revision 2. Lint reported
   `Undeclared variables: <b>.` as literal text, not HTML.
3. Type-check and Compile displayed not-implemented results; Execute remained
   visibly disabled with an explanatory message.
4. Factorial loaded at revision 3 and interpreted as `D0Vint(arg1=120)`.
5. Fibonacci loaded at revision 4 and interpreted as `D0Vint(arg1=21)`.
6. The initial page showed controls in the required order and Execute disabled.

## F1–F10 traceability

| ID | Evidence |
| --- | --- |
| F1 | `test_web.py`; browser source menu, manual, factorial, and Fibonacci checks |
| F2 | `test_model.py`; browser Apply workflow |
| F3 | `test_model.py`; adapter validation tests; upload decoding in controller |
| F4 | `test_web.py`; browser control order |
| F5 | `test_backend.py`; browser undeclared-variable result |
| F6 | `test_backend.py`; browser arithmetic/factorial/Fibonacci results |
| F7 | `test_backend.py`; browser placeholder and disabled Execute checks |
| F8 | `test_model.py`; browser revision changes and result clearing |
| F9 | `test_web.py`; browser literal `<b>` output check and escaped `<pre>` rendering |
| F10 | `test_controller.py`; model busy recovery; five-second controller timeout |

The current browser smoke test used local loopback only and did not upload a
personal file. Invalid UTF-8 and oversized upload cases remain covered at the
controller/model boundary and should be repeated manually if the upload UI is
changed.
