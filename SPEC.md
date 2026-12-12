# Living Docs Specification

```
Living Docs                                            Specification
Category: Informational (project-local)

        Living Docs: Documentation That Tests Itself
```

## Status of This Memo

This document is written in the style of an RFC for readability. It
is **not** an IETF document, has not been reviewed by the IETF, and
carries no IETF endorsement or standards status. It specifies the
behaviour of the Living Docs tool in this repository only. The key
words "MUST", "MUST NOT", "SHOULD", and "MAY" are used in their
ordinary RFC 2119 sense as a drafting convention.

## Abstract

Living Docs treats code examples inside Markdown documentation as
tests. An example declares its expected output inline; the tool
executes the example, compares actual output with the declaration,
and reports *drift* when the code being documented has changed
behaviour since the docs were written. For drifted examples the tool
proposes a correction to the documentation, with evidence (a diff)
and a confidence score, and applies only deterministic corrections
automatically. Erroring and nondeterministic examples are reported
but never silently rewritten.

## 1. Introduction

Documentation rots quietly: the library changes, the guide does not,
and the first person to notice is a reader following instructions
that no longer work. Living Docs closes that loop by making the
examples in the docs executable and checked, the same way a test
suite is checked, and by drafting the fix to the docs when the
output has legitimately changed.

The design goals are, in order:

1. Detect drift between documented examples and actual behaviour.
2. Never hide a crash or a nondeterministic example by rewriting the
   docs around it.
3. Make every proposed correction carry its evidence, so a human can
   accept or reject it on sight.
4. Stay small: Python standard library only.

## 2. Terminology

- **Living example**: a fenced code block in a Markdown document
  whose info string is `python example=<id>` (Section 3).
- **Setup code**: Python code supplied separately (typically a file
  importing the documented library) that is executed before each
  example.
- **Drift**: an example ran without raising but its actual output
  differs from its declared expected output.
- **Error**: an example (or the setup code before it) raised an
  exception.
- **Proposal**: a suggested correction to an example's declared
  expected output, with a kind, a confidence in [0, 1], and a
  rationale (Section 6).
- **Deterministic drift**: drift where re-running the example
  produces identical output, so the new output is stable enough to
  write into the docs.

## 3. Example Format

A living example is a fenced code block whose info string is exactly
`python example=<id>`, where `<id>` is a non-empty identifier unique
within the document:

    ```python example=add-basic
    print(add(2, 3))
    # => 5
    ```

Rules:

- Only fences with the `python example=<id>` info string are living
  examples. All other fenced blocks are ordinary documentation and
  MUST be ignored by the checker.
- Inside a living example, lines starting with `# =>` declare
  expected standard-output lines, in order. The expected line is the
  text after `# =>` with one leading space removed if present. All
  other lines are code, executed in order.
- Expected output is compared line by line, exactly, against the
  example's captured stdout lines.
- An example with no `# =>` lines has no output requirement: it
  passes if it runs without raising, whatever it prints.
- Duplicate example ids within one document are an error and MUST be
  reported as such (the CLI exits 1; see Section 7). Ids need only be
  unique within a document, not across documents.
- Examples are identified in reports by document path, id, and the
  1-based line number of the opening fence.

## 4. Execution Model and Trust Warning

**Warning: checking living docs executes the code inside them.**
Execution is `exec` of the setup code followed by the example code,
in the checking process, with the checking user's privileges. There
is **no sandbox**. An example can read and write files, open network
connections, and do anything else Python code can do.

Therefore:

- Only run Living Docs on documentation you trust, exactly as you
  would only run a test suite you trust.
- Do not point the checker at untrusted documents (for example,
  docs from an unreviewed pull request) on a machine or account
  whose compromise would matter. If you must, run it in the same
  isolation you would use for untrusted tests, such as a disposable
  CI runner.
- No claim is made that examples are contained, restricted, or safe.

Mechanics:

- Each example runs in a fresh namespace, with the setup code
  re-executed before it, so examples cannot leak state into each
  other through variables. (State leaked through the filesystem,
  environment, or imported modules is outside this guarantee.)
- Stdout is captured per example. Captured output is capped (on the
  order of 10,000 lines) so a runaway print loop cannot exhaust
  memory; output beyond the cap does not participate in comparison.
- An exception in setup or example code yields status `error`, with
  the exception reported as `<ExcType>: <message>`. Stderr is not
  part of the comparison.
- There is no per-example timeout in this version: an example that
  loops forever will hang the checker, as it would hang a test
  suite. Run untrusted or flaky docs under an external timeout.

## 5. Drift Detection

Each example ends in exactly one status:

- `pass` — ran cleanly and actual output equals expected output
  (or no output was declared).
- `drift` — ran cleanly but actual output differs from expected.
  The report includes a unified diff of expected versus actual
  lines as evidence.
- `error` — raised an exception; the report names it.

A check over one or more documents aggregates per-example results
into counts of passed, drifted, and errored examples. The check is
*ok* only when every example passes.

Drift detection is exact-match on stdout lines. It does not
normalise whitespace, ordering, float formatting, or timestamps.
Examples that print inherently variable values (times, random
numbers, memory addresses, dict orderings that vary, absolute paths)
will drift on every run; that is a property of the example, and
Section 6 describes how proposals treat it. Authors SHOULD write
examples with stable, meaningful output.

## 6. Correction Proposals and Confidence

For each non-passing example the tool can propose a correction. A
passing example yields no proposal. A proposal records the example
id and document, a kind (`output-drift` or `error`), a confidence in
[0, 1], a human-readable rationale, the old expected lines, and the
new expected lines (or none).

Confidence rules:

- **Deterministic drift** — the example is re-run once; if the
  second run produces output identical to the first, the new output
  is stable and the proposal confidence MUST be at least 0.9. The
  new expected lines are the actual output lines.
- **Nondeterministic drift** — if the re-run produces different
  output, there is no stable correction to write. Confidence MUST
  be at most 0.4 and the rationale MUST say the example appears
  nondeterministic.
- **Error** — kind `error`, no replacement text, confidence at most
  0.5, and the rationale names the exception. A crash usually means
  the API changed or the example is wrong in a way output-editing
  cannot fix; the docs MUST NOT silently rewrite themselves around
  it.

Applying a proposal replaces the example's `# =>` lines with the new
expected lines (inserting them after the code if there were none).
Applying a proposal with no replacement text, or to a document that
does not contain the example id, is an error. For a deterministic
drift proposal, applying it and re-checking MUST pass: that round
trip is the correction-quality guarantee the benchmark measures.

Automatic application (`propose --write`, Section 7) MUST apply only
proposals with confidence at least 0.9 that carry replacement text.
Everything else is withheld for a human. Confidence is a statement
about output stability, not about correctness: a deterministic but
*wrong* new behaviour will produce a confident proposal to document
the wrong behaviour. The diff and rationale exist so a human reviews
what is being written; `--write` is a convenience, not a substitute
for that review in version control.

## 7. Command-Line Interface and Exit Codes

```
livingdocs check   <doc.md>... [--setup FILE]
livingdocs propose <doc.md>... [--setup FILE] [--write]
livingdocs bench   [--out FILE]
livingdocs demo
```

- `check` prints one line per example (`PASS`, `DRIFT`, or `ERROR`,
  with document, id, and line), the diff for drifted examples, the
  exception for errored ones, and a summary count.
- `propose` prints the same, plus each proposal's kind, confidence,
  rationale, and old/new expected lines. With `--write`, proposals
  meeting the Section 6 automatic-application rule are applied to
  the document files in place, and the numbers applied and withheld
  are printed.
- `bench` runs the seeded-drift benchmark (synthetic; see
  `bench/benchmark.py` for methodology), prints a results table, and
  writes `bench/results.json` (or `--out FILE`) including the
  methodology and seed.
- `demo` runs a self-contained seeded-drift demonstration: docs
  pass against library v1, drift against v2, a proposal is shown
  and applied, and the re-check passes.

Exit codes:

| Code | Meaning |
|------|---------|
| 0 | Success: every example passed; or `bench`/`demo` completed |
| 2 | Drift or error found in at least one example |
| 1 | Usage error or IO error (bad arguments, unreadable file, duplicate example ids, unavailable core) |

Notes:

- `propose` exits 2 when drift or error was found **even if**
  `--write` applied corrections: the docs as checked did not match
  the code, and CI should see that. Re-running `check` after a
  write is the way to confirm the fix.
- Exit code 1 is reserved for "the tool could not do the check",
  never for "the check found problems", so scripts can distinguish
  a broken invocation from drifting docs.

## 8. Security Considerations

- **Code execution is the feature.** Section 4's warning is the
  security model: examples run with full privileges and there is no
  sandbox. Treat a living doc as code, review it as code, and run
  the checker with the same trust you extend to the project's test
  suite.
- **Setup files are code too**, executed before every example.
- **`propose --write` edits documentation files.** It only ever
  rewrites `# =>` lines of examples in the files named on the
  command line, and only for high-confidence deterministic
  proposals. Even so, run it on version-controlled files and review
  the resulting diff; a confident proposal can still document a
  regression (Section 6).
- **Resource use**: output capture is capped, but CPU time is not.
  A hostile or buggy example can hang or exhaust the checking
  process. Use external timeouts and resource limits in automation.
- The tool itself needs no credentials, no network, and no
  third-party packages.

## 9. Honest Limits

- **Exact stdout matching only.** No fuzzy comparison, no
  normalisation, no assertion language beyond "runs cleanly" for
  output-free examples. Examples must be written to print stable
  values.
- **One re-run decides determinism.** An example that is usually
  stable but occasionally varies can earn a high-confidence proposal
  on a lucky pair of runs. Confidence is evidence, not proof.
- **Drift is detected, not explained.** The tool shows *that* output
  changed and proposes documenting the new output; it cannot know
  whether the change was intentional or a bug. That judgement is
  the reviewer's.
- **Errors are reported, not repaired.** If an API is renamed, every
  affected example errors and a human must fix the docs (or the
  API). This is deliberate.
- **No isolation between examples beyond fresh namespaces**, no
  timeout, no sandbox (Sections 4 and 8).
- **Markdown parsing is intentionally narrow**: only the documented
  fence format is recognised. Examples inside HTML blocks, nested
  fences, or other languages are not supported.
- **The benchmark is synthetic.** It measures detection, false
  alarms, and correction quality against seeded changes in a toy
  library. It says nothing about performance on any real codebase;
  its value is regression-testing the tool's own behaviour.

## 10. References

- RFC 2119, "Key words for use in RFCs to Indicate Requirement
  Levels" — drafting convention only; see Status of This Memo.
- `CONTRACT.md` in this repository — the binding build contract this
  specification was written against.
- `bench/benchmark.py` — benchmark methodology, seed, and fixture.
- `examples/` — a tiny library and docs page using this format.
