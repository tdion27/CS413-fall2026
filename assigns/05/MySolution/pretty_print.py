"""Pretty printing for the supplied LAMBDA expression AST."""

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


class PrettyPrintVisitor(D0ExpVisitor[str]):
    """Produce the assignment's exact single-line representation."""

    def visit_int(self, dexp: D0Eint) -> str:
        return str(dexp.arg1)

    def visit_btf(self, dexp: D0Ebtf) -> str:
        return "true" if dexp.arg1 else "false"

    def visit_var(self, dexp: D0Evar) -> str:
        return dexp.arg1

    def visit_op1(self, dexp: D0Eop1) -> str:
        return f"({dexp.name} {dexp.arg1.accept(self)})"

    def visit_op2(self, dexp: D0Eop2) -> str:
        left = dexp.arg1.accept(self)
        right = dexp.arg2.accept(self)
        return f"({left} {dexp.name} {right})"

    def visit_lam(self, dexp: D0Elam) -> str:
        return f"(lam {dexp.arg1}. {dexp.arg2.accept(self)})"

    def visit_fix(self, dexp: D0Efix) -> str:
        return f"(fix {dexp.arg1}({dexp.arg2}). {dexp.arg3.accept(self)})"

    def visit_app(self, dexp: D0Eapp) -> str:
        function = dexp.arg1.accept(self)
        argument = dexp.arg2.accept(self)
        return f"({function} {argument})"

    def visit_if0(self, dexp: D0Eif0) -> str:
        condition = dexp.arg1.accept(self)
        when_true = dexp.arg2.accept(self)
        when_false = dexp.arg3.accept(self)
        return f"(if {condition} then {when_true} else {when_false})"

    def visit_let(self, dexp: D0Elet) -> str:
        initializer = dexp.arg2.accept(self)
        body = dexp.arg3.accept(self)
        return f"(let {dexp.arg1} = {initializer} in {body})"

    def visit_pair(self, dexp: D0Epair) -> str:
        first = dexp.arg1.accept(self)
        second = dexp.arg2.accept(self)
        return f"(pair {first} {second})"

    def visit_pfst(self, dexp: D0Epfst) -> str:
        return f"(fst {dexp.arg1.accept(self)})"

    def visit_psnd(self, dexp: D0Epsnd) -> str:
        return f"(snd {dexp.arg1.accept(self)})"


def d0exp_pretty(expression: d0exp) -> str:
    """Return the exact pretty-printed form of ``expression``."""
    return expression.accept(PrettyPrintVisitor())

