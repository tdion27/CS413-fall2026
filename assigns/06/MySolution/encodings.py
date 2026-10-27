"""Closed Church encodings expressed as pure target ASTs."""

from __future__ import annotations

from .target_ast import App, Lam, Term, Var


def _v(name: str) -> Var:
    return Var(name)


def _l(name: str, body: Term) -> Lam:
    return Lam(name, body)


def _a(function: Term, argument: Term) -> App:
    return App(function, argument)


def _apps(function: Term, *arguments: Term) -> Term:
    result = function
    for argument in arguments:
        result = _a(result, argument)
    return result


def _lams(names: tuple[str, ...], body: Term) -> Lam:
    result = body
    for name in reversed(names):
        result = _l(name, result)
    return result


def identity() -> Lam:
    """The closed identity term ``lam w. w``."""
    return _l("w", _v("w"))


def true() -> Lam:
    """Church true: ``lam t. lam f. t``."""
    return _lams(("t", "f"), _v("t"))


def false() -> Lam:
    """Church false: ``lam t. lam f. f``."""
    return _lams(("t", "f"), _v("f"))


def numeral(value: int) -> Lam:
    """Build the Church numeral for a nonnegative Python integer."""
    if value < 0:
        raise ValueError("Church numerals require a nonnegative integer")
    body: Term = _v("z")
    for _ in range(value):
        body = _a(_v("s"), body)
    return _lams(("s", "z"), body)


def pair() -> Lam:
    """Church ordered pair: ``lam a. lam b. lam p. p a b``."""
    return _lams(("a", "b", "p"), _apps(_v("p"), _v("a"), _v("b")))


def first_projection() -> Lam:
    """Church first projection."""
    selector = _lams(("a", "b"), _v("a"))
    return _l("p", _a(_v("p"), selector))


def second_projection() -> Lam:
    """Church second projection."""
    selector = _lams(("a", "b"), _v("b"))
    return _l("p", _a(_v("p"), selector))


def successor() -> Lam:
    """Church successor."""
    return _lams(("n", "s", "z"), _a(_v("s"), _apps(_v("n"), _v("s"), _v("z"))))


def predecessor() -> Lam:
    """Church predecessor, using the standard state-pair construction.

    Each numeral iteration carries a pair ``(previous, current)``.  The
    initial state is ``(zero, zero)``; each iteration shifts the current value
    into the previous position and applies the successor to the current value.
    The final previous component is the predecessor, so zero remains zero.
    """
    step = _l(
        "g",
        _l("h", _a(_v("h"), _a(_v("g"), _v("s")))),
    )
    initial = _l("u", _v("z"))
    finish = _l("u", _v("u"))
    return _lams(
        ("n", "s", "z"),
        _apps(_v("n"), step, initial, finish),
    )


def is_zero() -> Lam:
    """Church zero test."""
    return _l(
        "n",
        _apps(_v("n"), _l("x", false()), true()),
    )


def addition() -> Lam:
    """Church addition."""
    return _lams(
        ("m", "n", "s", "z"),
        _apps(_v("m"), _v("s"), _apps(_v("n"), _v("s"), _v("z"))),
    )


def subtraction() -> Lam:
    """Church truncated subtraction: ``m - n = max(m - n, 0)``."""
    return _lams(("m", "n"), _apps(_v("n"), predecessor(), _v("m")))


def multiplication() -> Lam:
    """Church multiplication."""
    return _lams(
        ("m", "n", "s", "z"),
        _apps(_v("m"), _apps(_v("n"), _v("s")), _v("z")),
    )


def negation() -> Lam:
    """Church Boolean negation."""
    return _lams(("p",), _apps(_v("p"), false(), true()))


def conjunction() -> Lam:
    """Church conjunction for already-evaluated Boolean values."""
    return _lams(("p", "q"), _apps(_v("p"), _v("q"), false()))


def disjunction() -> Lam:
    """Church disjunction for already-evaluated Boolean values."""
    return _lams(("p", "q"), _apps(_v("p"), true(), _v("q")))


def less_equal() -> Lam:
    """Natural-number less-than-or-equal."""
    return _lams(
        ("m", "n"),
        _apps(is_zero(), _apps(subtraction(), _v("m"), _v("n"))),
    )


def equal() -> Lam:
    """Natural-number equality."""
    return _lams(
        ("m", "n"),
        _apps(
            conjunction(),
            _apps(less_equal(), _v("m"), _v("n")),
            _apps(less_equal(), _v("n"), _v("m")),
        ),
    )


def less_than() -> Lam:
    """Natural-number less-than."""
    return _lams(
        ("m", "n"),
        _apps(
            conjunction(),
            _apps(less_equal(), _v("m"), _v("n")),
            _apps(negation(), _apps(equal(), _v("m"), _v("n"))),
        ),
    )


def greater_equal() -> Lam:
    """Natural-number greater-than-or-equal."""
    return _lams(("m", "n"), _apps(less_equal(), _v("n"), _v("m")))


def greater_than() -> Lam:
    """Natural-number greater-than."""
    return _lams(("m", "n"), _apps(less_than(), _v("n"), _v("m")))


def not_equal() -> Lam:
    """Natural-number inequality."""
    return _lams(("m", "n"), _apps(negation(), _apps(equal(), _v("m"), _v("n"))))


def z_combinator() -> Lam:
    """The call-by-value fixed-point combinator required by the assignment."""
    recursive = _l(
        "x",
        _apps(
            _v("g"),
            _l("v", _apps(_v("x"), _v("x"), _v("v"))),
        ),
    )
    return _l("g", _a(recursive, recursive))


__all__ = [
    "addition",
    "conjunction",
    "disjunction",
    "equal",
    "false",
    "first_projection",
    "greater_equal",
    "greater_than",
    "identity",
    "is_zero",
    "less_equal",
    "less_than",
    "multiplication",
    "negation",
    "not_equal",
    "numeral",
    "pair",
    "predecessor",
    "second_projection",
    "subtraction",
    "successor",
    "true",
    "z_combinator",
]
