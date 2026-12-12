# Living Docs — binding contract

Documentation that tests itself. Python stdlib only. No backdating, no
fabricated results: every number in README/bench comes from a real run.

## Example format (in Markdown docs)

A fenced block whose info string is `python example=<id>` is a living
example. Lines inside starting with `# =>` declare expected stdout, in
order. All other lines are code, executed in order.

    ```python example=add-basic
    print(add(2, 3))
    # => 5
    ```

An example with no `# =>` lines must simply run without raising and
produce no output requirement (status pass if it exits cleanly).

## Core API (`livingdocs/core.py`, Slice A)

- `Example` dataclass: `id: str`, `doc_path: str`, `line: int`
  (1-based line of the opening fence), `code: str`,
  `expected: tuple[str, ...]`.
- `parse_markdown(text: str, doc_path: str = "<doc>") -> list[Example]`
  Only `python example=<id>` fences count; other fences ignored.
  Duplicate ids within one document raise `ValueError`.
- `Result` dataclass: `example: Example`, `status: str` one of
  `"pass" | "drift" | "error"`, `actual: tuple[str, ...]`,
  `error: str | None`, `diff: str` (unified diff expected vs actual,
  empty on pass).
- `run_example(example, setup_code: str = "") -> Result`
  Executes `setup_code` then example code in a fresh namespace,
  captures stdout lines. Exception -> status `error`, `error` is
  `"<ExcType>: <msg>"`. Output != expected -> `drift`.
  Output is capped (e.g. 10_000 lines) to bound runaway prints.
- `Report` dataclass: `results: list[Result]`, properties
  `passed`, `drifted`, `errors` (counts), `ok: bool`.
- `check_docs(docs: dict[str, str], setup_code: str = "") -> Report`
  Parse + run every example in every doc. Each example gets a fresh
  namespace (setup re-run) so examples cannot leak state into each
  other.
- `Proposal` dataclass: `example_id: str`, `doc_path: str`,
  `kind: str` one of `"output-drift" | "error"`, `confidence: float`
  in [0,1], `rationale: str`, `old_expected: tuple[str, ...]`,
  `new_expected: tuple[str, ...] | None` (None for error kind).
- `propose_correction(example, result, setup_code: str = "") -> Proposal | None`
  None if result passes. For drift: re-run once; if the second run
  produces identical actual output, confidence >= 0.9 (deterministic
  drift, safe to propose); if it differs (nondeterministic example),
  confidence <= 0.4 and rationale says so. For error: kind `error`,
  new_expected None, confidence <= 0.5, rationale names the exception
  — docs must not silently rewrite themselves around a crash.
- `apply_proposal(markdown: str, proposal: Proposal) -> str`
  Returns markdown with that example's `# =>` lines replaced by
  `new_expected` (inserted after the code if there were none).
  Raises `ValueError` if proposal has no new_expected or the example
  id is not found. Applying then re-checking must pass for a
  deterministic drift proposal.
- `livingdocs/__init__.py` re-exports the names above.

Execution is `exec` of doc code — that is the point of the tool, and
the SPEC must state plainly: only run living docs you trust, same as
running the test suite. No sandbox claims.

## CLI + benchmark (Slice B)

- `livingdocs/cli.py` with `main(argv=None) -> int`, and executable
  `bin/livingdocs` shim. Subcommands:
  - `check <doc.md>... [--setup FILE]` — print per-example status;
    exit 0 all pass, 2 any drift/error, 1 usage/IO error.
  - `propose <doc.md>... [--setup FILE] [--write]` — print proposals
    with evidence (diff + confidence + rationale); `--write` applies
    deterministic (confidence >= 0.9) proposals in place. Exit codes
    as check (2 if drift found, even if written).
  - `bench` — run benchmark, print table, write `bench/results.json`.
  - `demo` — self-contained seeded-drift demonstration, exit 0.
- `bench/benchmark.py`: seeded drift. A small library API in two
  versions (v1 docs written against, v2 with known behaviour changes)
  plus unchanged controls. Measure: drift detection rate (seeded
  changes caught), false alarms (unchanged examples flagged),
  correction quality (proposals applied -> re-check passes; and
  proposals correctly withheld/low-confidence for error and
  nondeterministic cases). Deterministic, labelled synthetic.
  Writes `bench/results.json` with methodology + seed.
- `SPEC.md`: RFC-style (explicitly not an IETF document): example
  format, execution model + trust warning, drift detection,
  correction proposals + confidence rules, CLI exit codes, security
  considerations, honest limits.
- `examples/` sample: a tiny library + docs page used by demo/bench.

## Demo (Slice C)

- `web/index.html`, `web/living.js`, `web/style.css`: self-contained,
  zero external resources, honestly labelled in-browser simulation.
  Shows a docs page with living examples, a "code changed" toggle
  (library v1 -> v2), drift flags with diffs, correction proposals
  with confidence, apply-proposal fixing the doc, re-check green.
  Loading state first; status in words not colour alone;
  keyboard accessible; prefers-reduced-motion respected.
- Root `index.html`: redirect to `web/` for GitHub Pages.

## Tests

unittest, Python 3.10 + 3.12, `python3 -m unittest discover -s tests`.
Slice A: `tests/test_core.py`. Slice B: `tests/test_cli_bench.py`.
Slice C: `tests/test_demo.py` (assets exist, no external URLs,
required labels/controls present).

## Ownership (disjoint files)

- Slice A: `livingdocs/__init__.py`, `livingdocs/core.py`,
  `tests/test_core.py`
- Slice B: `SPEC.md`, `livingdocs/cli.py`, `bin/livingdocs`,
  `bench/benchmark.py`, `examples/*`, `tests/test_cli_bench.py`
- Slice C: `web/*`, `index.html`, `tests/test_demo.py`
- Integration (coordinator): `README.md`, `bench/results.json`,
  `docs/screenshots/*`, favicon, fixes reconciling slices.

Workers: branch from local main in your clone, commit with identity
GeltraxGT <88043201+GeltraxGT@users.noreply.github.com>, push branch
via `python3 ~/workspace/ci-healer-tools/api_push.py <clone> <branch> living-docs`,
open PR via GT API, merge only after green CI. Never read/print/commit
credentials. Geltrax69 untouched.
