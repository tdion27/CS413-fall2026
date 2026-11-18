"""Observable evidence about laziness, for tests.

LazyProbe counts how many LAMBDA3 lazy cells (Lazy[T] values) are *forced*,
and can enforce a budget: forcing one cell beyond the budget raises
AssertionError ("a delayed failing computation"). It works by replacing the
interpreter's D0Vlazy class with a subclass whose thunk attribute is a
property; the interpreter reads that attribute exactly when it starts forcing
an unevaluated lazy value, and never otherwise. Already-evaluated (memoised)
lazies do not read it, so repeat forcing is not counted.

Nothing here inspects a formatted "<lazy>" string.
"""

import lambda_path  # noqa: F401
import lambda3 as L


class LazyProbe:
    def __init__(self, budget: int | None = None):
        self.budget = budget
        self.created = 0
        self.forced = 0

    def __enter__(self):
        probe = self

        class ProbedLazy(L.D0Vlazy):
            @property
            def arg1(self):  # read only when forcing an unevaluated lazy
                probe.forced += 1
                if probe.budget is not None and probe.forced > probe.budget:
                    raise AssertionError(
                        f"lazy cell forced beyond the budget of {probe.budget}"
                    )
                return self._thunk

            @arg1.setter
            def arg1(self, thunk):
                probe.created += 1
                self._thunk = thunk

        self._original = L.D0Vlazy
        L.D0Vlazy = ProbedLazy
        return self

    def __exit__(self, *exc):
        L.D0Vlazy = self._original
        return False
