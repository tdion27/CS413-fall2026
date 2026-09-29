# AI Use Transcript

## Tool used

OpenAI Codex in the Codex desktop application.

Date used: September 29, 2026.

## Purpose of AI use

AI was used as a requirements-engineering review and drafting assistant. It
was not used to implement the LAMBDA compiler, the browser application, or any
working software.

## Important prompts and interactions

### 1. Review the assignment materials

Prompt:

> Take a look at the assignment 3 markdown and thoroughly review the criteria
> of this assignment. We are given a stakeholder briefing and given a list of
> tasks, including a specification doc.

AI inspected `Assign03.md` and
`LAMBDA-UI-informal-requirements.md`, then summarized the required deliverable,
the evaluation weights, the stakeholder needs, the scope boundaries, and the
likely grading risks.

### 2. Create the requirements specification

Prompt:

> Please create REQUIREMENTS.md with all of the requirements that we just
> discussed after reviewing the stakeholder briefing together.

AI created `MySolution/REQUIREMENTS.md` containing the purpose, stakeholders,
scope, priorities, clarification questions, assumptions, unresolved issues,
functional requirements, quality requirements, interfaces and dependencies,
acceptance criteria, traceability, and review notes.

### 3. Add this transcript

Prompt:

> Let us add the AI-TRANSCRIPT to record how AI was used.

This file was created to document the AI-assisted work as required by the
assignment.

## Significant AI suggestions

The most significant suggestions incorporated into the specification were:

- Separate the browser testing environment from the evolving LAMBDA compiler.
- Treat the LAMBDA source notation and compiler protocol as unresolved rather
  than inventing stakeholder decisions.
- Include explicit handling for compilation failures, runtime failures, and
  compiler or connection failures as different outcome categories.
- Preserve programs and tests when the compiler is unavailable.
- Associate results with the source-program version that produced them so that
  stale results cannot be confused with results from a later edit.
- Include cancellation for long-running or non-terminating programs.
- Support both tests that expect values and tests that expect compilation
  rejection.
- Require test collections to continue after an independent test fails.
- Label simulated compiler responses so they cannot be mistaken for actual
  compiler results.
- Connect every requirement to the stakeholder brief, an assumption, or an
  unresolved question through a traceability table.

## Human review and corrections

The generated specification was reviewed against the original assignment and
stakeholder brief. The review confirmed that it included:

- The required stakeholder and scope analysis
- Eight clarification questions, within the required range of five to eight
- Functional and quality requirements with unique identifiers
- Priorities and explicit assumptions
- Compiler and other external dependencies
- Ten acceptance criteria, including more than two exceptional scenarios
- Traceability for the requirements
- More than three documented draft-review issues

The document was also checked for the following issues:

- It does not claim that stakeholder questions have been answered when no
  answers were provided.
- Proposed numerical quality targets are identified as proposals rather than
  stakeholder commitments.
- The document does not prescribe a programming language, framework, or
  compiler algorithm.
- Optional features such as class-wide sharing are kept outside the first
  version.
- Simulated compiler results are explicitly distinguished from real results.

The final specification remains subject to stakeholder confirmation for the
program representation, compiler interface, persistence mechanism, file
formats, error-matching rules, execution limits, and browser support matrix.
