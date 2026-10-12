"""Capture-avoiding substitution for the supplied LAMBDA expression AST."""

from lambda1_vp import (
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
    d0exp_fvset,
)
from MySolution.scope_helpers import alpha_rename_bound, d0exp_all_names


class FreshNameGenerator:
    """Generate deterministic ``base_1``, ``base_2``, ... names."""

    def __init__(self, used_names: set[str]) -> None:
        self.used_names = set(used_names)

    def fresh(self, base: str) -> str:
        index = 1
        while True:
            candidate = f"{base}_{index}"
            if candidate not in self.used_names:
                self.used_names.add(candidate)
                return candidate
            index += 1


class SubstitutionVisitor(D0ExpVisitor[d0exp]):
    """Substitute one variable while preserving lexical binding."""

    def __init__(
        self,
        variable: str,
        replacement: d0exp,
        replacement_free: frozenset[str] | None = None,
        fresh_names: FreshNameGenerator | None = None,
    ) -> None:
        self.variable = variable
        self.replacement = replacement
        self.replacement_free = (
            d0exp_fvset(replacement)
            if replacement_free is None
            else replacement_free
        )
        self.fresh_names = fresh_names or FreshNameGenerator(set())

    def visit_int(self, dexp: D0Eint) -> d0exp:
        return D0Eint(dexp.arg1)

    def visit_btf(self, dexp: D0Ebtf) -> d0exp:
        return D0Ebtf(dexp.arg1)

    def visit_var(self, dexp: D0Evar) -> d0exp:
        return self.replacement if dexp.arg1 == self.variable else D0Evar(dexp.arg1)

    def visit_op1(self, dexp: D0Eop1) -> d0exp:
        return D0Eop1(dexp.name, dexp.arg1.accept(self))

    def visit_op2(self, dexp: D0Eop2) -> d0exp:
        return D0Eop2(dexp.name, dexp.arg1.accept(self), dexp.arg2.accept(self))

    def visit_lam(self, dexp: D0Elam) -> d0exp:
        binder = dexp.arg1
        body = dexp.arg2
        if binder == self.variable or self.variable not in d0exp_fvset(body):
            return D0Elam(binder, body)
        if binder in self.replacement_free:
            fresh = self.fresh_names.fresh(binder)
            body = alpha_rename_bound(body, binder, fresh)
            binder = fresh
        return D0Elam(binder, body.accept(self))

    def visit_fix(self, dexp: D0Efix) -> d0exp:
        function_name = dexp.arg1
        parameter_name = dexp.arg2
        body = dexp.arg3

        if (function_name == self.variable
                or parameter_name == self.variable
                or self.variable not in d0exp_fvset(body)):
            return D0Efix(function_name, parameter_name, body)

        if function_name == parameter_name:
            if function_name in self.replacement_free:
                fresh = self.fresh_names.fresh(function_name)
                body = alpha_rename_bound(body, function_name, fresh)
                function_name = fresh
                parameter_name = fresh
            return D0Efix(function_name, parameter_name, body.accept(self))

        if function_name in self.replacement_free:
            fresh = self.fresh_names.fresh(function_name)
            body = alpha_rename_bound(body, function_name, fresh)
            function_name = fresh
        if parameter_name in self.replacement_free:
            fresh = self.fresh_names.fresh(parameter_name)
            body = alpha_rename_bound(body, parameter_name, fresh)
            parameter_name = fresh
        return D0Efix(function_name, parameter_name, body.accept(self))

    def visit_app(self, dexp: D0Eapp) -> d0exp:
        return D0Eapp(dexp.arg1.accept(self), dexp.arg2.accept(self))

    def visit_if0(self, dexp: D0Eif0) -> d0exp:
        return D0Eif0(
            dexp.arg1.accept(self),
            dexp.arg2.accept(self),
            dexp.arg3.accept(self),
        )

    def visit_let(self, dexp: D0Elet) -> d0exp:
        initializer = dexp.arg2.accept(self)
        binder = dexp.arg1
        body = dexp.arg3
        if binder == self.variable or self.variable not in d0exp_fvset(body):
            return D0Elet(binder, initializer, body)
        if binder in self.replacement_free:
            fresh = self.fresh_names.fresh(binder)
            body = alpha_rename_bound(body, binder, fresh)
            binder = fresh
        return D0Elet(binder, initializer, body.accept(self))

    def visit_pair(self, dexp: D0Epair) -> d0exp:
        return D0Epair(dexp.arg1.accept(self), dexp.arg2.accept(self))

    def visit_pfst(self, dexp: D0Epfst) -> d0exp:
        return D0Epfst(dexp.arg1.accept(self))

    def visit_psnd(self, dexp: D0Epsnd) -> d0exp:
        return D0Epsnd(dexp.arg1.accept(self))


def d0exp_substitute(expression: d0exp, variable: str, replacement: d0exp) -> d0exp:
    """Return ``expression[variable := replacement]`` capture-avoidantly."""
    used_names = set(d0exp_all_names(expression))
    used_names.update(d0exp_all_names(replacement))
    used_names.add(variable)
    generator = FreshNameGenerator(used_names)
    visitor = SubstitutionVisitor(
        variable,
        replacement,
        replacement_free=d0exp_fvset(replacement),
        fresh_names=generator,
    )
    return expression.accept(visitor)

