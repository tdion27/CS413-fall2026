"""Visitor-based helpers for names and lexical-scope transformations."""

from lambda1_vp import (
    D0E000,
    D0Eapp,
    D0Ebtf,
    D0Efix,
    D0Eif0,
    D0Eint,
    D0Elet,
    D0Elam,
    D0Eop1,
    D0Eop2,
    D0Epair,
    D0Epfst,
    D0Epsnd,
    D0Evar,
    D0ExpVisitor,
    d0exp,
)


class AllNamesVisitor(D0ExpVisitor[frozenset[str]]):
    """Collect every variable and binder name occurring in an expression."""

    def visit_int(self, dexp: D0Eint) -> frozenset[str]:
        return frozenset()

    def visit_btf(self, dexp: D0Ebtf) -> frozenset[str]:
        return frozenset()

    def visit_var(self, dexp: D0Evar) -> frozenset[str]:
        return frozenset({dexp.arg1})

    def visit_op1(self, dexp: D0Eop1) -> frozenset[str]:
        return dexp.arg1.accept(self)

    def visit_op2(self, dexp: D0Eop2) -> frozenset[str]:
        return dexp.arg1.accept(self) | dexp.arg2.accept(self)

    def visit_lam(self, dexp: D0Elam) -> frozenset[str]:
        return frozenset({dexp.arg1}) | dexp.arg2.accept(self)

    def visit_fix(self, dexp: D0Efix) -> frozenset[str]:
        return frozenset({dexp.arg1, dexp.arg2}) | dexp.arg3.accept(self)

    def visit_app(self, dexp: D0Eapp) -> frozenset[str]:
        return dexp.arg1.accept(self) | dexp.arg2.accept(self)

    def visit_if0(self, dexp: D0Eif0) -> frozenset[str]:
        return (dexp.arg1.accept(self) | dexp.arg2.accept(self)
                | dexp.arg3.accept(self))

    def visit_let(self, dexp: D0Elet) -> frozenset[str]:
        return (frozenset({dexp.arg1}) | dexp.arg2.accept(self)
                | dexp.arg3.accept(self))

    def visit_pair(self, dexp: D0Epair) -> frozenset[str]:
        return dexp.arg1.accept(self) | dexp.arg2.accept(self)

    def visit_pfst(self, dexp: D0Epfst) -> frozenset[str]:
        return dexp.arg1.accept(self)

    def visit_psnd(self, dexp: D0Epsnd) -> frozenset[str]:
        return dexp.arg1.accept(self)


def d0exp_all_names(expression: d0exp) -> frozenset[str]:
    """Return all names, including bound and free names, in ``expression``."""
    return expression.accept(AllNamesVisitor())


class BoundRenameVisitor(D0ExpVisitor[d0exp]):
    """Rename occurrences of one active binder, respecting nested shadowing.

    The visitor starts with the requested binder active.  A nested binder with
    the same old name shadows that active binder for its body.  The initializer
    of a let remains in the current scope because the let name does not bind
    there.
    """

    def __init__(self, old: str, new: str, active: bool = True) -> None:
        self.old = old
        self.new = new
        self.active = active

    def _visit(self, expression: d0exp, active: bool) -> d0exp:
        return expression.accept(BoundRenameVisitor(self.old, self.new, active))

    def visit_int(self, dexp: D0Eint) -> d0exp:
        return D0Eint(dexp.arg1)

    def visit_btf(self, dexp: D0Ebtf) -> d0exp:
        return D0Ebtf(dexp.arg1)

    def visit_var(self, dexp: D0Evar) -> d0exp:
        if self.active and dexp.arg1 == self.old:
            return D0Evar(self.new)
        return D0Evar(dexp.arg1)

    def visit_op1(self, dexp: D0Eop1) -> d0exp:
        return D0Eop1(dexp.name, self._visit(dexp.arg1, self.active))

    def visit_op2(self, dexp: D0Eop2) -> d0exp:
        return D0Eop2(
            dexp.name,
            self._visit(dexp.arg1, self.active),
            self._visit(dexp.arg2, self.active),
        )

    def visit_lam(self, dexp: D0Elam) -> d0exp:
        if dexp.arg1 == self.old:
            return D0Elam(dexp.arg1, dexp.arg2)
        return D0Elam(dexp.arg1, self._visit(dexp.arg2, self.active))

    def visit_fix(self, dexp: D0Efix) -> d0exp:
        if dexp.arg1 == self.old or dexp.arg2 == self.old:
            return D0Efix(dexp.arg1, dexp.arg2, dexp.arg3)
        return D0Efix(
            dexp.arg1,
            dexp.arg2,
            self._visit(dexp.arg3, self.active),
        )

    def visit_app(self, dexp: D0Eapp) -> d0exp:
        return D0Eapp(
            self._visit(dexp.arg1, self.active),
            self._visit(dexp.arg2, self.active),
        )

    def visit_if0(self, dexp: D0Eif0) -> d0exp:
        return D0Eif0(
            self._visit(dexp.arg1, self.active),
            self._visit(dexp.arg2, self.active),
            self._visit(dexp.arg3, self.active),
        )

    def visit_let(self, dexp: D0Elet) -> d0exp:
        initializer = self._visit(dexp.arg2, self.active)
        if dexp.arg1 == self.old:
            return D0Elet(dexp.arg1, initializer, dexp.arg3)
        body = self._visit(dexp.arg3, self.active)
        return D0Elet(dexp.arg1, initializer, body)

    def visit_pair(self, dexp: D0Epair) -> d0exp:
        return D0Epair(
            self._visit(dexp.arg1, self.active),
            self._visit(dexp.arg2, self.active),
        )

    def visit_pfst(self, dexp: D0Epfst) -> d0exp:
        return D0Epfst(self._visit(dexp.arg1, self.active))

    def visit_psnd(self, dexp: D0Epsnd) -> d0exp:
        return D0Epsnd(self._visit(dexp.arg1, self.active))


def alpha_rename_bound(expression: d0exp, old: str, new: str) -> d0exp:
    """Rename occurrences bound by an enclosing ``old`` binder to ``new``."""
    return expression.accept(BoundRenameVisitor(old, new))

