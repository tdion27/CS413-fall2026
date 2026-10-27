"""Pure, untyped lambda-calculus target terms.

The target language intentionally has exactly three forms: variables,
single-parameter abstractions, and applications.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Var:
    name: str


@dataclass(frozen=True, slots=True)
class Lam:
    name: str
    body: Term


@dataclass(frozen=True, slots=True)
class App:
    fn: Term
    arg: Term


Term = Var | Lam | App


def print_term(term: Term) -> str:
    """Print a target term using the assignment's required notation."""
    if isinstance(term, Var):
        return term.name
    if isinstance(term, Lam):
        return f"(lam {term.name}. {print_term(term.body)})"
    if isinstance(term, App):
        return f"({print_term(term.fn)} {print_term(term.arg)})"
    raise TypeError(f"unsupported target term: {type(term).__name__}")


def free_vars(term: Term) -> frozenset[str]:
    """Return the names free in *term*."""
    if isinstance(term, Var):
        return frozenset({term.name})
    if isinstance(term, Lam):
        return free_vars(term.body) - {term.name}
    if isinstance(term, App):
        return free_vars(term.fn) | free_vars(term.arg)
    raise TypeError(f"unsupported target term: {type(term).__name__}")


def all_names(term: Term) -> frozenset[str]:
    """Return every name occurring in *term*, bound or free."""
    if isinstance(term, Var):
        return frozenset({term.name})
    if isinstance(term, Lam):
        return all_names(term.body) | {term.name}
    if isinstance(term, App):
        return all_names(term.fn) | all_names(term.arg)
    raise TypeError(f"unsupported target term: {type(term).__name__}")


def fresh_name(base: str, forbidden: set[str] | frozenset[str]) -> str:
    """Choose a deterministic identifier based on *base*.

    The unsuffixed base is preferred.  If it is unavailable, ``base_0``,
    ``base_1``, ... are tried in order.
    """
    if base not in forbidden:
        return base
    index = 0
    while f"{base}_{index}" in forbidden:
        index += 1
    return f"{base}_{index}"


def substitute(term: Term, variable: str, replacement: Term) -> Term:
    """Capture-avoiding substitution ``term[variable := replacement]``.

    The returned term and both inputs are immutable; no input object is
    modified.  Bound variables are alpha-renamed only when necessary.
    """
    if isinstance(term, Var):
        return replacement if term.name == variable else term

    if isinstance(term, App):
        return App(
            substitute(term.fn, variable, replacement),
            substitute(term.arg, variable, replacement),
        )

    if isinstance(term, Lam):
        binder = term.name
        if binder == variable:
            return term

        if binder not in free_vars(replacement):
            return Lam(binder, substitute(term.body, variable, replacement))

        forbidden = set(all_names(term.body))
        forbidden.update(all_names(replacement))
        forbidden.add(variable)
        renamed = fresh_name(binder, forbidden)
        renamed_body = substitute(term.body, binder, Var(renamed))
        return Lam(renamed, substitute(renamed_body, variable, replacement))

    raise TypeError(f"unsupported target term: {type(term).__name__}")

