# Living Docs

Documentation that tests itself: examples in docs execute continuously,
drift is detected when code changes, and docs propose their own
corrections — with evidence, and with confidence that says how safe
each correction is to apply.

**Live demo:** https://geltraxgt.github.io/living-docs/
**Spec:** [SPEC.md](SPEC.md) · **Contract:** [CONTRACT.md](CONTRACT.md)

![Docs catching their own lies](docs/screenshots/drift.gif)

## The idea

Docs rot because nothing runs them. A living example declares its
expected output inside the doc itself:

````markdown
```python example=greet-basic
print(greet("Ada"))
# => Hello, Ada!
```
````

The checker executes every living example against the current code.
Three outcomes:

- **Pass** — the doc still tells the truth.
- **Drift** — output changed. The doc proposes a correction: the
  `# =>` lines updated to actual output, but only at high confidence
  (0.95) when a re-run produces identical output, i.e. the drift is
  deterministic. Nondeterministic examples get low confidence (0.3)
  and are never auto-applied — a doc must not chase randomness.
- **Error** — the example crashes (e.g. a renamed function). No
  correction is proposed (confidence 0.2, withheld): docs must not
  silently rewrite themselves around a crash. A human decides whether
  the code or the doc is wrong.

![Drift flagged with proposals](docs/screenshots/drift.png)

## Quickstart

Python 3.10+, stdlib only, no install:

```bash
git clone https://github.com/GeltraxGT/living-docs.git
cd living-docs
./bin/livingdocs demo
./bin/livingdocs check examples/guide.md --setup examples/setup.py
./bin/livingdocs propose path/to/your-guide.md --setup setup.py
./bin/livingdocs propose path/to/your-guide.md --setup setup.py --write
./bin/livingdocs bench
```

Exit codes: `0` all pass, `2` drift/error found (including after
`--write`), `1` usage/IO error — so CI can gate on doc truthfulness.
`--write` applies only deterministic proposals (confidence >= 0.9)
and reports what it withheld and why.

> **Trust warning:** checking living docs executes the code in them
> (`exec`), exactly like running a test suite. Only run it on docs
> you trust. There is no sandbox and this project does not claim one.

## Benchmark (seeded drift, synthetic)

`python3 bench/benchmark.py` — a tiny library (`textkit`) in two
versions and a docs page written against v1. v2 seeds 4 behaviour
changes, removes 1 function, leaves 3 behaviours unchanged as
controls; 1 example is deliberately nondeterministic. Seed 20261212,
full methodology in [bench/results.json](bench/results.json).

| Metric | Result |
|---|---|
| Baseline under v1 | 8/8 expected-pass examples passed |
| Drift detection | **4/4 seeded changes (100%)** |
| False alarms | **0/3 controls (0%)** |
| Corrections applied (>= 0.9) | 4, now passing **4/4** |
| Error case | confidence 0.20, withheld |
| Nondeterministic case | confidence 0.30, withheld |

Honest reading: this is a small synthetic fixture designed so the
right answers are known — it proves the mechanism (detect, propose,
withhold, apply, re-check), not performance on a real codebase.
Detection is exact-output comparison, so it cannot catch drift in
prose, in examples nobody wrote, or in behaviour no example covers.
Correction quality is bounded by the determinism check: two identical
runs is evidence, not proof.

## How it works

- `livingdocs/core.py` — parser (only `python example=<id>` fences;
  example fences shown inside other fences are not executed), runner
  (fresh namespace per example, setup re-run, output capped at
  10,000 lines), drift diffs, proposals with confidence rules,
  `apply_proposal` rewriting `# =>` lines in place.
- `livingdocs/cli.py` + `bin/livingdocs` — `check` / `propose` /
  `bench` / `demo`.
- `web/` — self-contained demo page, honestly labelled an in-browser
  simulation: flip library v1 -> v2, watch drift flags, diffs,
  proposals, withheld corrections, apply and re-check green.
- `examples/` — tiny library + guide used above.

## Tests

```bash
python3 -m unittest discover -s tests
```

97 tests: core parsing/execution/proposals, CLI exit codes and
`--write` withholding, benchmark determinism, demo assets. CI runs
Python 3.10 + 3.12.

## Honest limits

- Seeded, synthetic benchmark; small fixture, known answers.
- Exact stdout comparison only — no semantic/prose drift detection,
  no coverage of behaviour without examples.
- Corrections update expected output; they cannot tell whether the
  code change or the doc was the intended one. High confidence means
  "deterministically different", not "the new output is correct".
- Executes doc code with no sandbox (see trust warning).
- Python examples in Markdown only; single-process reference tool.

Future work: watch mode / CI action packaging, multi-language
examples, proposal review UI, drift history over time, flaky-example
quarantine suggestions.

## Licence

MIT — see [LICENSE](LICENSE).
