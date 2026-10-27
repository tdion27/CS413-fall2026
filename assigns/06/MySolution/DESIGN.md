# Design of the Extended LAMBDA Compiler

## Architecture

The implementation separates source syntax, target syntax, reduction,
encodings, compilation, and observation. `target_ast.py` defines the only
three target forms: `Var(name)`, `Lam(name, body)`, and `App(fn, arg)`. The
dataclasses are frozen, so reduction and compilation construct new terms rather
than mutating inputs. The target printer uses the required notation `(lam x.
body)` and `(fn arg)` recursively. Free-variable analysis respects every
abstraction, and `substitute` performs capture-avoiding substitution. When a
replacement contains a name equal to a surrounding binder, that binder is
alpha-renamed deterministically using the first available suffix
`name_0`, `name_1`, and so on.

The target reducer implements weak, left-to-right call-by-value. It evaluates
an application’s function before its argument, requires both to be lambda
values, and then performs one beta-value substitution. Lambda bodies are never
reduced. An explicit continuation stack records pending function and argument
evaluations, so a divergent term can consume its configured budget without
using Python’s call stack. Only beta contractions count as steps; alpha
renaming and structural inspection do not. Closed target execution is
required, while compilation and substitution support open terms.

## Church library

`encodings.py` constructs closed target terms for the required representations:

```text
TRUE  = lam t. lam f. t
FALSE = lam t. lam f. f
NUM(n)= lam s. lam z. s applied n times to z
PAIR  = lam a. lam b. lam p. p a b
Z     = lam g. (lam x. g (lam v. x x v))
                    (lam x. g (lam v. x x v))
```

Successor applies the successor function once after evaluating a numeral.
Predecessor uses the standard two-state construction: each iteration carries
the previous and current values, shifts current into previous, and increments
current. The initial previous/current state is zero/zero, so zero returns zero;
after `n` iterations the previous component is `n - 1` with truncation.
Subtraction applies predecessor repeatedly. Addition, multiplication, zero
testing, comparisons, equality, Boolean operations, and pair projections are
expanded into pure terms. Python arithmetic is used only to construct literal
Church numerals and inspect decoded output in tests; the target reducer never
recognizes an encoding as a primitive.

## Translation rules

Let `C[e]` denote compilation. The visitor implements these rules:

```text
C[n]                 = NUM(n)
C[true]              = TRUE
C[false]             = FALSE
C[x]                 = x
C[lam x. e]          = lam x. C[e]
C[e1 e2]             = C[e1] C[e2]
C[let x = e1 in e2]  = (lam x. C[e2]) C[e1]
C[pair e1 e2]        = PAIR C[e1] C[e2]
C[fst e]             = FST C[e]
C[snd e]             = SND C[e]
C[fix f(x). e]       = Z (lam f. lam x. C[e])
C[not e]             = NOT C[e]
C[e1 op e2]          = OP C[e1] C[e2]
```

For a Boolean conditional, compilation uses delayed branches:

```text
C[if c then t else f]
  = (C[c] (lam u. C[t]) (lam v. C[f])) I
```

`I` is the closed identity term. The branch parameters are fresh and unused.
Because target application is call by value, both branch bodies remain inside
lambda values until the selected thunk is applied to `I`. Conjunction and
disjunction use the same construction: `and` selects a thunk containing its
right operand or false, while `or` selects true or a thunk containing its right
operand. This preserves source short-circuiting.

Every source identifier, including bound names, is collected before compiling.
Compiler-introduced binders are chosen from names not in that set and not used
by an earlier generated binder. This conservative policy prevents generated
binders from capturing source free variables and keeps names such as `s`, `z`,
`t`, `f`, and `x` available to source programs. Source binders themselves are
preserved, including the coincident `fix f(f)` case, where the nested parameter
binding correctly shadows the function binding.

The compiler dispatches through the supplied `D0ExpVisitor` interface. Each
visitor method translates its children and combines the resulting target
terms; it never calls either evaluator. Since visitor dispatch traverses all
children, negative literals and unsupported operators are rejected even in an
unselected branch or unapplied lambda body. The compiler preserves free
variables because generated binders are fresh and source lexical binders are
translated at the corresponding target position.

## Shared evaluation and observation

`evaluator.py` exposes one entry point for either a source AST or a target
term. Source evaluation uses lexical closures and source values, with
left-to-right call by value for applications, lets, pairs, and arithmetic.
Conditionals and Boolean operations evaluate only the required branches.
Recursive applications bind the function value first and the parameter second,
which gives the parameter precedence when the two names coincide. Target input
is delegated to the target reducer; the evaluator does not import the
compiler.

Observers evaluate pure target contexts rather than inspecting encodings as
Python numbers or booleans. A natural observer applies the value to
`STEP = lam tail. lam c. lam z. c tail` and `BASE = lam c. lam z. z`, then
counts the resulting finite lambda-wrapped spine structurally. A Boolean
observer applies the value to two distinct closed marker lambdas. Both return
explicit completed, malformed, or budget-exhausted statuses. Pair observation
first evaluates the pair, applies pure Church projections, and recursively
observes components using caller-supplied expected kinds. Execution and
observation budgets and counts remain separate.

## Correctness claim and limits

For closed, well-typed programs in the specified call-by-value source language
whose results are naturals, booleans, or finite pairs of those values, the
intended correctness claim is that, given sufficient reduction resources,
observing the compiled result yields the same data as source evaluation.
Application and let preserve call-by-value order through ordinary target
applications. The delayed conditional translation prevents an unselected
branch from being evaluated. The `Z` combinator delays self-application until
the recursive function receives an argument, which is necessary because the
ordinary call-by-value `Y` combinator unfolds before producing a value.

The tests provide evidence for scope, substitution, reduction boundaries,
encodings, short-circuiting, recursion, and representative end-to-end cases,
but they are not a formal proof. Untyped malformed encodings are only rejected
when they fail the requested observation shape. Budget exhaustion is not a
claim of mathematical nontermination, and the implementation does not provide
a parser or general static type checker.

