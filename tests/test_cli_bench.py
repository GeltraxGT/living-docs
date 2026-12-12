"""Tests for Slice B: CLI, benchmark, examples, bin shim.

These tests exercise the real core (livingdocs.core, Slice A). If the
core is missing they fail honestly with a clear message rather than
skipping: a green run must mean the whole tool works.
"""

import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_benchmark():
    path = REPO_ROOT / "bench" / "benchmark.py"
    spec = importlib.util.spec_from_file_location(
        "livingdocs_benchmark_under_test", path
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


try:
    from livingdocs import cli

    _CLI_ERROR = None
except Exception as exc:  # collection must still work
    cli = None
    _CLI_ERROR = exc

try:
    benchmark = _load_benchmark()
    _BENCH_ERROR = None
except Exception as exc:
    benchmark = None
    _BENCH_ERROR = exc

SETUP = '''\
def greet(name):
    return f"Hello, {name}!"
'''

PASSING_DOC = """\
# Guide

```python example=greet-basic
print(greet("Ada"))
# => Hello, Ada!
```
"""

DRIFTING_DOC = """\
# Guide

```python example=greet-basic
print(greet("Ada"))
# => Hi, Ada.
```
"""

ERROR_DOC = """\
# Guide

```python example=missing-fn
print(no_such_function())
# => whatever
```
"""

MIXED_DOC = """\
# Guide

```python example=greet-basic
print(greet("Ada"))
# => Hi, Ada.
```

```python example=missing-fn
print(no_such_function())
# => whatever
```

```python example=random-value
import random
print(random.random())
# => 0.5
```
"""

DUPLICATE_DOC = """\
# Guide

```python example=same-id
print(1)
# => 1
```

```python example=same-id
print(2)
# => 2
```
"""


def run_cli(argv):
    """Run cli.main capturing stdout/stderr; return (code, out, err)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


class SliceBTestCase(unittest.TestCase):
    def setUp(self):
        if cli is None:
            self.fail(f"livingdocs.cli failed to import: {_CLI_ERROR!r}")
        try:
            from livingdocs import core  # noqa: F401
        except Exception as exc:
            self.fail(
                "livingdocs.core (Slice A) is required for these tests "
                f"and failed to import: {exc!r}"
            )
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.setup = self.dir / "setup.py"
        self.setup.write_text(SETUP, encoding="utf-8")

    def write_doc(self, text, name="guide.md"):
        path = self.dir / name
        path.write_text(text, encoding="utf-8")
        return path


class CheckCommandTest(SliceBTestCase):
    def test_check_passing_doc_exits_0(self):
        doc = self.write_doc(PASSING_DOC)
        code, out, _ = run_cli(
            ["check", str(doc), "--setup", str(self.setup)]
        )
        self.assertEqual(code, 0, out)
        self.assertIn("PASS", out)
        self.assertIn("greet-basic", out)

    def test_check_drifting_doc_exits_2_with_diff(self):
        doc = self.write_doc(DRIFTING_DOC)
        code, out, _ = run_cli(
            ["check", str(doc), "--setup", str(self.setup)]
        )
        self.assertEqual(code, 2, out)
        self.assertIn("DRIFT", out)
        self.assertIn("Hello, Ada!", out)  # actual, in the diff

    def test_check_error_doc_exits_2(self):
        doc = self.write_doc(ERROR_DOC)
        code, out, _ = run_cli(
            ["check", str(doc), "--setup", str(self.setup)]
        )
        self.assertEqual(code, 2, out)
        self.assertIn("ERROR", out)
        self.assertIn("NameError", out)

    def test_check_without_setup_still_works(self):
        doc = self.write_doc(
            "# Guide\n\n```python example=one\nprint(1)\n# => 1\n```\n"
        )
        code, out, _ = run_cli(["check", str(doc)])
        self.assertEqual(code, 0, out)

    def test_check_multiple_docs(self):
        good = self.write_doc(PASSING_DOC, "good.md")
        bad = self.write_doc(DRIFTING_DOC, "bad.md")
        code, out, _ = run_cli(
            ["check", str(good), str(bad), "--setup", str(self.setup)]
        )
        self.assertEqual(code, 2, out)
        self.assertIn("1 passed, 1 drifted", out)


class UsageErrorTest(SliceBTestCase):
    def test_no_subcommand_exits_1(self):
        code, _, err = run_cli([])
        self.assertEqual(code, 1)
        self.assertIn("subcommand", err)

    def test_unknown_subcommand_exits_1(self):
        code, _, _ = run_cli(["frobnicate"])
        self.assertEqual(code, 1)

    def test_check_without_docs_exits_1(self):
        code, _, _ = run_cli(["check"])
        self.assertEqual(code, 1)

    def test_missing_doc_file_exits_1(self):
        code, _, err = run_cli(["check", str(self.dir / "nope.md")])
        self.assertEqual(code, 1)
        self.assertTrue(err.strip())

    def test_missing_setup_file_exits_1(self):
        doc = self.write_doc(PASSING_DOC)
        code, _, _ = run_cli(
            ["check", str(doc), "--setup", str(self.dir / "nope.py")]
        )
        self.assertEqual(code, 1)

    def test_duplicate_example_ids_exit_1(self):
        doc = self.write_doc(DUPLICATE_DOC)
        code, _, err = run_cli(["check", str(doc)])
        self.assertEqual(code, 1)
        self.assertTrue(err.strip())


class ProposeCommandTest(SliceBTestCase):
    def test_propose_passing_doc_exits_0(self):
        doc = self.write_doc(PASSING_DOC)
        code, out, _ = run_cli(
            ["propose", str(doc), "--setup", str(self.setup)]
        )
        self.assertEqual(code, 0, out)

    def test_propose_drift_shows_evidence_and_exits_2(self):
        doc = self.write_doc(DRIFTING_DOC)
        code, out, _ = run_cli(
            ["propose", str(doc), "--setup", str(self.setup)]
        )
        self.assertEqual(code, 2, out)
        self.assertIn("confidence=", out)
        self.assertIn("rationale:", out)
        self.assertIn("Hello, Ada!", out)
        # Without --write the file is untouched.
        self.assertEqual(
            doc.read_text(encoding="utf-8"), DRIFTING_DOC
        )

    def test_propose_write_applies_deterministic_only(self):
        doc = self.write_doc(MIXED_DOC)
        code, out, _ = run_cli(
            [
                "propose",
                str(doc),
                "--setup",
                str(self.setup),
                "--write",
            ]
        )
        # Drift/error were found, so exit 2 even though a fix landed.
        self.assertEqual(code, 2, out)
        updated = doc.read_text(encoding="utf-8")
        # Deterministic drift corrected...
        self.assertIn("# => Hello, Ada!", updated)
        self.assertNotIn("# => Hi, Ada.", updated)
        # ...error and nondeterministic examples left exactly as-is.
        self.assertIn("# => whatever", updated)
        self.assertIn("# => 0.5", updated)
        self.assertIn("applied 1 deterministic", out)
        self.assertIn("withheld 2", out)

    def test_propose_write_then_recheck_passes_for_fixed_doc(self):
        doc = self.write_doc(DRIFTING_DOC)
        code, _, _ = run_cli(
            [
                "propose",
                str(doc),
                "--setup",
                str(self.setup),
                "--write",
            ]
        )
        self.assertEqual(code, 2)
        code, out, _ = run_cli(
            ["check", str(doc), "--setup", str(self.setup)]
        )
        self.assertEqual(code, 0, out)


class DemoAndBenchCommandTest(SliceBTestCase):
    def test_demo_exits_0_and_shows_drift_and_fix(self):
        code, out, _ = run_cli(["demo"])
        self.assertEqual(code, 0, out)
        self.assertIn("DRIFT", out)
        self.assertIn("confidence=", out)
        self.assertIn("Demo complete", out)

    def test_bench_command_writes_results_json(self):
        out_path = self.dir / "results.json"
        code, out, _ = run_cli(["bench", "--out", str(out_path)])
        self.assertEqual(code, 0, out)
        self.assertTrue(out_path.is_file())
        results = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertTrue(results["synthetic"])
        self.assertIn("methodology", results)
        self.assertIn("seed", results)
        self.assertIn("detection rate", out)


class BenchmarkTest(SliceBTestCase):
    def setUp(self):
        super().setUp()
        if benchmark is None:
            self.fail(
                f"bench/benchmark.py failed to load: {_BENCH_ERROR!r}"
            )

    def test_benchmark_metrics_are_sane(self):
        results = benchmark.run_benchmark()
        m = results["metrics"]
        # Fixture sanity: docs pass against the version they were
        # written for (except the nondeterministic example).
        self.assertEqual(
            m["baseline_passed_under_v1"],
            m["baseline_expected_under_v1"],
        )
        # Every seeded change is caught; no control is flagged.
        self.assertEqual(m["detection_rate"], 1.0)
        self.assertEqual(m["false_alarms"], 0)
        self.assertEqual(m["false_alarm_rate"], 0.0)
        # Error case: reported as error, proposal withheld.
        self.assertEqual(m["error_case_status"], "error")
        self.assertIsNotNone(m["error_case_proposal"])
        self.assertLessEqual(m["error_case_proposal"]["confidence"], 0.5)
        self.assertFalse(m["error_case_proposal"]["has_replacement"])
        self.assertFalse(m["error_case_proposal"]["applied"])
        # Nondeterministic case: drift, low confidence, withheld.
        self.assertEqual(
            m["nondeterministic_case_status"], "drift"
        )
        self.assertIsNotNone(m["nondeterministic_case_proposal"])
        self.assertLessEqual(
            m["nondeterministic_case_proposal"]["confidence"], 0.4
        )
        self.assertFalse(
            m["nondeterministic_case_proposal"]["applied"]
        )
        # Correction quality: all seeded drifts applied and passing.
        self.assertEqual(m["proposals_applied"], m["seeded_changes"])
        self.assertEqual(
            m["applied_now_passing"], m["proposals_applied"]
        )
        self.assertEqual(m["correction_success_rate"], 1.0)

    def test_benchmark_is_deterministic_in_outcomes(self):
        first = benchmark.run_benchmark()["metrics"]
        second = benchmark.run_benchmark()["metrics"]
        for key in (
            "baseline_passed_under_v1",
            "seeded_changes_detected",
            "detection_rate",
            "false_alarms",
            "false_alarm_rate",
            "error_case_status",
            "nondeterministic_case_status",
            "proposals_applied",
            "applied_now_passing",
            "correction_success_rate",
        ):
            self.assertEqual(first[key], second[key], key)

    def test_benchmark_results_are_labelled_synthetic(self):
        results = benchmark.run_benchmark()
        self.assertTrue(results["synthetic"])
        self.assertEqual(results["seed"], benchmark.SEED)
        self.assertIn("Synthetic", results["methodology"])
        table = benchmark.format_table(results)
        self.assertIn("synthetic", table)
        self.assertIn("greet-basic", table)

    def test_write_results_round_trip(self):
        results = benchmark.run_benchmark()
        path = benchmark.write_results(
            results, self.dir / "bench" / "results.json"
        )
        loaded = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(loaded["seed"], results["seed"])
        self.assertEqual(
            loaded["metrics"]["detection_rate"],
            results["metrics"]["detection_rate"],
        )


class ExamplesAndShimTest(SliceBTestCase):
    def test_examples_guide_passes_from_repo_root(self):
        cwd = os.getcwd()
        os.chdir(REPO_ROOT)
        try:
            code, out, _ = run_cli(
                [
                    "check",
                    "examples/guide.md",
                    "--setup",
                    "examples/setup.py",
                ]
            )
        finally:
            os.chdir(cwd)
        self.assertEqual(code, 0, out)

    def test_bin_shim_exists_and_delegates_to_cli(self):
        shim = REPO_ROOT / "bin" / "livingdocs"
        self.assertTrue(shim.is_file())
        text = shim.read_text(encoding="utf-8")
        self.assertIn("from livingdocs.cli import main", text)
        self.assertTrue(text.startswith("#!"))

    def test_spec_exists_with_trust_warning(self):
        spec = (REPO_ROOT / "SPEC.md").read_text(encoding="utf-8")
        self.assertIn("not** an IETF document", spec)
        self.assertIn("only run", spec.lower())
        self.assertIn("no sandbox", spec.lower())


if __name__ == "__main__":
    unittest.main()
