"""Seeded-drift benchmark for Living Docs.

SYNTHETIC benchmark: the library, its two versions, and the docs page
below were written for this benchmark. Nothing here measures any real
project; the numbers measure Living Docs' own drift detection,
false-alarm behaviour, and correction quality against known, seeded
changes.

Methodology
-----------
A tiny library ("textkit") exists in two versions. The docs page was
written against v1 and every example passes under v1 except the
deliberately nondeterministic one. Under v2:

* SEEDED examples exercise behaviour that changed in v2 on purpose.
  Each one should be flagged as drift (detection).
* CONTROL examples exercise behaviour that did not change. None of
  them should be flagged (false alarms).
* One ERROR example calls a function removed in v2. It should be
  reported as an error and its correction proposal must be
  low-confidence with no replacement text: docs must not silently
  rewrite themselves around a crash.
* One NONDETERMINISTIC example prints an unseeded random value. It
  drifts under both versions; its proposal must be low-confidence
  because a re-run produces different output, so there is no stable
  correction to propose.

Correction quality: deterministic proposals (confidence >= 0.9) are
applied to the docs and the docs are re-checked under v2; every
applied example must then pass, and the error/nondeterministic
examples must remain unrewritten.

The benchmark is deterministic in its outcomes: the only unseeded
randomness is inside the nondeterministic example itself, whose exact
output is never recorded -- only its status and the (bounded)
confidence of its proposal. ``SEED`` is recorded in the results for
provenance; the seeded library/docs are fixed literals.

Run directly (``python3 bench/benchmark.py``) or via
``livingdocs bench``; either way ``bench/results.json`` is written
next to this file unless another path is given.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

SEED = 20261212

# --- the synthetic library, two versions ----------------------------------

V1_SETUP = '''\
"""textkit v1 (synthetic, written for this benchmark)."""


def greet(name):
    return f"Hello, {name}!"


def slugify(title):
    return "-".join(title.lower().split())


def total_price(amount):
    return f"{amount:.2f}"


def truncate(text, limit):
    if len(text) <= limit:
        return text
    return text[:limit] + "..."


def legacy_format(value):
    return f"[{value}]"


def shout(word):
    return word.upper()


def add(a, b):
    return a + b


def reverse(text):
    return text[::-1]
'''

# v2 changes, on purpose:
#   greet          wording changed            -> seeded drift
#   slugify        separator "-" -> "_"       -> seeded drift
#   total_price    5% service fee added       -> seeded drift
#   truncate       "..." -> single ellipsis   -> seeded drift
#   legacy_format  removed entirely           -> error case
#   shout/add/reverse unchanged               -> controls
V2_SETUP = '''\
"""textkit v2 (synthetic, written for this benchmark)."""


def greet(name):
    return f"Hi, {name}."


def slugify(title):
    return "_".join(title.lower().split())


def total_price(amount):
    return f"{amount * 1.05:.2f}"


def truncate(text, limit):
    if len(text) <= limit:
        return text
    return text[:limit] + "\\u2026"


def shout(word):
    return word.upper()


def add(a, b):
    return a + b


def reverse(text):
    return text[::-1]
'''

# Docs written against v1.
DOCS = """\
# textkit guide (synthetic benchmark fixture)

```python example=greet-basic
print(greet("Ada"))
# => Hello, Ada!
```

```python example=slugify-basic
print(slugify("Living Docs Guide"))
# => living-docs-guide
```

```python example=total-price-basic
print(total_price(100))
# => 100.00
```

```python example=truncate-basic
print(truncate("documentation", 5))
# => docum...
```

```python example=legacy-format-basic
print(legacy_format("note"))
# => [note]
```

```python example=shout-basic
print(shout("docs"))
# => DOCS
```

```python example=add-basic
print(add(2, 3))
# => 5
```

```python example=reverse-basic
print(reverse("living"))
# => gnivil
```

```python example=random-value
import random
print(random.random())
# => 0.5
```
"""

SEEDED_IDS = (
    "greet-basic",
    "slugify-basic",
    "total-price-basic",
    "truncate-basic",
)
CONTROL_IDS = ("shout-basic", "add-basic", "reverse-basic")
ERROR_ID = "legacy-format-basic"
NONDETERMINISTIC_ID = "random-value"

WRITE_CONFIDENCE = 0.9


def _core():
    try:
        from livingdocs import core
    except ImportError as exc:
        raise RuntimeError(
            f"livingdocs.core is unavailable: {exc}"
        ) from exc
    return core


def run_benchmark() -> dict:
    """Run the seeded-drift benchmark and return the results dict.

    Pure with respect to the filesystem: writing results.json is the
    caller's job (see write_results / main).
    """
    core = _core()
    doc_path = "guide.md"

    # Baseline: docs were written against v1, so everything except
    # the nondeterministic example must pass there. If this fails the
    # fixture itself is broken, not the tool.
    baseline = core.check_docs({doc_path: DOCS}, V1_SETUP)
    baseline_by_id = {r.example.id: r for r in baseline.results}
    baseline_expected_pass = SEEDED_IDS + CONTROL_IDS + (ERROR_ID,)
    baseline_passed = sum(
        1
        for ex_id in baseline_expected_pass
        if baseline_by_id[ex_id].status == "pass"
    )

    # The measured run: same docs against v2.
    report = core.check_docs({doc_path: DOCS}, V2_SETUP)
    by_id = {r.example.id: r for r in report.results}

    detected = sum(
        1 for ex_id in SEEDED_IDS if by_id[ex_id].status == "drift"
    )
    false_alarms = sum(
        1 for ex_id in CONTROL_IDS if by_id[ex_id].status != "pass"
    )

    # Correction proposals for everything that did not pass.
    proposals = {}
    for result in report.results:
        if result.status != "pass":
            proposal = core.propose_correction(
                result.example, result, V2_SETUP
            )
            if proposal is not None:
                proposals[result.example.id] = proposal

    # Apply only deterministic proposals, then re-check under v2.
    corrected = DOCS
    applied_ids = []
    for ex_id, proposal in proposals.items():
        if (
            proposal.confidence >= WRITE_CONFIDENCE
            and proposal.new_expected is not None
        ):
            corrected = core.apply_proposal(corrected, proposal)
            applied_ids.append(ex_id)
    recheck = core.check_docs({doc_path: corrected}, V2_SETUP)
    recheck_by_id = {r.example.id: r for r in recheck.results}
    applied_now_passing = sum(
        1 for ex_id in applied_ids if recheck_by_id[ex_id].status == "pass"
    )

    error_proposal = proposals.get(ERROR_ID)
    nondet_proposal = proposals.get(NONDETERMINISTIC_ID)

    def _proposal_summary(proposal):
        if proposal is None:
            return None
        return {
            "kind": proposal.kind,
            "confidence": proposal.confidence,
            "has_replacement": proposal.new_expected is not None,
            "applied": (
                proposal.confidence >= WRITE_CONFIDENCE
                and proposal.new_expected is not None
            ),
        }

    per_example = []
    categories = {}
    for ex_id in SEEDED_IDS:
        categories[ex_id] = "seeded-change"
    for ex_id in CONTROL_IDS:
        categories[ex_id] = "control"
    categories[ERROR_ID] = "error"
    categories[NONDETERMINISTIC_ID] = "nondeterministic"
    for result in report.results:
        ex_id = result.example.id
        entry = {
            "id": ex_id,
            "category": categories[ex_id],
            "status_under_v1": baseline_by_id[ex_id].status,
            "status_under_v2": result.status,
            "proposal": _proposal_summary(proposals.get(ex_id)),
            "status_after_correction": recheck_by_id[ex_id].status,
        }
        per_example.append(entry)

    metrics = {
        "baseline_passed_under_v1": baseline_passed,
        "baseline_expected_under_v1": len(baseline_expected_pass),
        "seeded_changes": len(SEEDED_IDS),
        "seeded_changes_detected": detected,
        "detection_rate": detected / len(SEEDED_IDS),
        "controls": len(CONTROL_IDS),
        "false_alarms": false_alarms,
        "false_alarm_rate": false_alarms / len(CONTROL_IDS),
        "error_case_status": by_id[ERROR_ID].status,
        "error_case_proposal": _proposal_summary(error_proposal),
        "nondeterministic_case_status": by_id[NONDETERMINISTIC_ID].status,
        "nondeterministic_case_proposal": _proposal_summary(
            nondet_proposal
        ),
        "proposals_applied": len(applied_ids),
        "applied_now_passing": applied_now_passing,
        "correction_success_rate": (
            applied_now_passing / len(applied_ids) if applied_ids else None
        ),
    }

    return {
        "benchmark": "living-docs seeded drift",
        "synthetic": True,
        "seed": SEED,
        "methodology": (
            "Synthetic fixture: a tiny library (textkit) in two "
            "versions and a docs page written against v1. v2 seeds "
            "4 behaviour changes, removes 1 function (error case), "
            "and leaves 3 behaviours unchanged (controls); 1 example "
            "is deliberately nondeterministic (unseeded random). "
            "Detection = seeded examples flagged drift under v2; "
            "false alarms = controls flagged under v2; correction "
            "quality = deterministic proposals (confidence >= 0.9) "
            "applied then re-checked under v2, plus error and "
            "nondeterministic proposals correctly withheld at low "
            "confidence. Outcomes are deterministic; the "
            "nondeterministic example's exact output is not recorded."
        ),
        "metrics": metrics,
        "per_example": per_example,
    }


def format_table(results: dict) -> str:
    """Human-readable summary table for the benchmark results."""
    m = results["metrics"]
    lines = [
        "Living Docs seeded-drift benchmark (synthetic)",
        f"seed: {results['seed']}",
        "",
        f"{'example':<24} {'category':<18} {'v1':<7} {'v2':<7} "
        f"{'confidence':<11} after-fix",
    ]
    for entry in results["per_example"]:
        proposal = entry["proposal"]
        confidence = (
            f"{proposal['confidence']:.2f}" if proposal else "-"
        )
        lines.append(
            f"{entry['id']:<24} {entry['category']:<18} "
            f"{entry['status_under_v1']:<7} {entry['status_under_v2']:<7} "
            f"{confidence:<11} {entry['status_after_correction']}"
        )
    lines += [
        "",
        f"baseline under v1:      {m['baseline_passed_under_v1']}/"
        f"{m['baseline_expected_under_v1']} expected-pass examples passed",
        f"detection rate:         {m['seeded_changes_detected']}/"
        f"{m['seeded_changes']} seeded changes "
        f"({m['detection_rate']:.0%})",
        f"false alarms:           {m['false_alarms']}/{m['controls']} "
        f"controls ({m['false_alarm_rate']:.0%})",
        f"corrections applied:    {m['proposals_applied']}, "
        f"now passing {m['applied_now_passing']}",
    ]
    for label, key in (
        ("error case", "error_case_proposal"),
        ("nondeterministic case", "nondeterministic_case_proposal"),
    ):
        proposal = m[key]
        if proposal is None:
            lines.append(f"{label}: no proposal")
        else:
            lines.append(
                f"{label}: confidence {proposal['confidence']:.2f}, "
                f"applied={proposal['applied']} (must be withheld)"
            )
    return "\n".join(lines)


def default_results_path() -> Path:
    return Path(__file__).resolve().parent / "results.json"


def write_results(results: dict, path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf-8"
    )
    return path


def main(argv=None) -> int:
    # Allow running as `python3 bench/benchmark.py` from the repo root
    # (or anywhere): make the repo root importable for livingdocs.
    repo_root = str(Path(__file__).resolve().parent.parent)
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)
    results = run_benchmark()
    out = write_results(results, default_results_path())
    print(format_table(results))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
