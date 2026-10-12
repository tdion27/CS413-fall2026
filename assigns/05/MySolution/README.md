# Assignment 5 Solution

## Requirements and setup

This solution requires Python 3.12 or later. From the assignment directory,
install pytest in the active Python environment:

```bash
python3 -m pip install pytest
```

The supplied `lambda1_vp.py` must remain in the assignment directory. The
solution modules import its AST classes and visitor interface.

Run the two independent test suites from the assignment directory:

```bash
python3 -m unittest MySolution.test_unittest
python3 -m pytest -q MySolution/test_pytest.py
```

## Examples

```python
from lambda1_vp import D0Eapp, D0Eint, D0Elam, D0Eop2, D0Evar
from MySolution.pretty_print import d0exp_pretty
from MySolution.substitution import d0exp_substitute

expression = D0Eapp(
    D0Elam("x", D0Eop2("+", D0Evar("x"), D0Eint(1))),
    D0Eint(4),
)
print(d0exp_pretty(expression))
# ((lam x. (x + 1)) 4)

capturing = D0Elam("y", D0Eop2("+", D0Evar("x"), D0Evar("y")))
result = d0exp_substitute(capturing, "x", D0Evar("y"))
print(d0exp_pretty(result))
# (lam y_1. (y + y_1))
```

## Fresh-name policy

Before substitution begins, the solution collects every variable and binder
name from both the original expression and replacement, and also reserves the
substitution target. A conflicting binder is renamed to the first available
name of the form `base_1`, `base_2`, and so on. Generated names are added to
the reserved set immediately, so names cannot collide later in the same call.
Renaming is deterministic and is performed only when substitution reaches a
free occurrence of the target in the binder's scope and the replacement has a
free variable matching that binder.

## Design explanation

The supplied `D0ExpVisitor` is generic in its result type, so each operation
uses the same expression dispatch mechanism while returning a different kind
of result. `PrettyPrintVisitor` returns strings. Every method recursively calls
`accept` on child expressions and assembles the exact required notation; it
never invokes the evaluator. `SubstitutionVisitor` returns expressions and
rebuilds constructors as it traverses them. A variable matching the target is
replaced directly by the replacement expression, so substitution is single
pass and does not recursively substitute inside inserted expressions.

Substitution carries the target variable, replacement expression, replacement
free-variable set, and a shared fresh-name generator. At a lambda or `fix`, a
matching binder stops substitution in its body. Otherwise, the visitor first
checks whether the target is free in the body. If it is not, the subtree is
left unchanged. If the replacement has a free variable equal to a binder, the
bound occurrences are alpha-renamed before recursive substitution continues.
The `fix` visitor handles both its function name and parameter, including the
case where they are equal. For `let`, the initializer is visited in the outer
scope, while the binder affects only the body.

`AllNamesVisitor` collects all names, not just free variables, which ensures
freshness against existing bound names. `BoundRenameVisitor` performs lexical
renaming through visitor dispatch and stops at nested binders that shadow the
name being renamed. Adding an operation requires a new visitor with one method
per existing expression form. Adding a new expression constructor instead
requires extending the visitor interface and updating every visitor, which is
the main tradeoff of this design.

The visitors construct replacement nodes rather than modifying their inputs.
This keeps the original expression and replacement reusable and makes repeated
substitution calls deterministic. Free-variable checks are delegated to the
supplied visitor-based `d0exp_fvset` operation, so helper logic does not bypass
the required dispatch architecture. Together, the separate result types and
scope-aware visitors keep formatting, name analysis, renaming, and substitution
as distinct operations over the same immutable-style AST interface.

## Known limitations

The solution assumes valid AST objects and valid identifier strings, as allowed
by the assignment. It provides no parser or web interface. Pytest must be
installed separately in the active environment; no dependencies are included
in the submission.
