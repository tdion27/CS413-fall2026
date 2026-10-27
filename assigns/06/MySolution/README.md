# Assignment 6: Extended LAMBDA Compiler

This submission compiles the required extended LAMBDA source AST into pure,
untyped Church lambda calculus. The supplied Assignment 5 source AST is loaded
from `../05/lambda1_vp.py` and is not modified.

## Requirements and commands

The implementation requires Python 3.12 or later and has no third-party
dependencies. Run these commands from `assigns/06/`:

```bash
python3 -m unittest discover -s MySolution/tests -v
python3 -m MySolution.demo
```

The test suite checks target substitution and reduction, source evaluation,
Church encodings, compiler scope and purity, observers, and end-to-end source
programs. The demonstration uses an execution budget of 250,000 beta-value
steps and a separate observation budget of 100,000 beta-value steps. These are
resource limits, not proofs that an exhausted program is nonterminating.

## Modules

- `target_ast.py`: immutable `Var`, `Lam`, and `App` terms, printing, free
  variables, fresh names, and capture-avoiding substitution.
- `target_reducer.py`: weak, left-to-right call-by-value reduction with a
  configurable beta-value-step budget.
- `source_ast.py`: read-only loader for the supplied Assignment 5 AST.
- `evaluator.py`: shared evaluator entry point for source ASTs and target
  terms. Source evaluation uses source-language values; target evaluation uses
  pure lambda reduction.
- `encodings.py`: closed Church numerals, booleans, pairs, arithmetic,
  comparisons, Boolean operations, projections, and the call-by-value `Z`
  combinator.
- `compiler.py`: `D0ExpVisitor` compiler and source validation.
- `observers.py`: bounded natural, Boolean, and recursive pair observers.
- `demo.py`: mandatory command-line demonstration.

The complete generated target terms from the demonstration are saved in
`demo_generated_terms.txt`.

## Status and limitations

Target execution is restricted to closed terms and reports either a completed
lambda value or budget exhaustion. Open expressions compile successfully and
their free-variable sets are preserved, but they are not executed by the
target reducer. Source programs are assumed well typed, except that negative
literals and unsupported operators are rejected throughout the source tree.

There is no parser, static type checker, signed-integer language, list
extension, or division. Observation requires the caller to provide the
expected result kind because Church zero and Boolean false have the same
lambda shape.

## Presentation artifacts

The slide deck is available in both formats:

- `Assignment06_Lambda_Compiler.pptx` — editable source deck
- `Assignment06_Lambda_Compiler.pdf` — submission PDF
- `Assignment06_Lambda_Compiler_Speaker_Notes.pdf` — slide-by-slide talk track and demo instructions

The 15–20 minute presentation recording remains to be recorded. It must show
the presenter's face, readable slides, audible narration, and a recursive
example.

## Attribution and AI use

The source AST and visitor interface are supplied by Assignment 5. The
submission's use of this assistant and the review process are recorded in
`AI-TRANSCRIPT.md`.
