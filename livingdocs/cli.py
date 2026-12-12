"""Command-line interface for Living Docs.

Subcommands: check, propose, bench, demo.

Exit codes (see SPEC.md section 7):
    0  success: every example passed (or demo/bench completed)
    2  drift or error found in at least one example
    1  usage or IO error

The core engine (livingdocs.core) is imported lazily so that this
module can be imported -- and ``--help`` shown -- even if the core is
unavailable; commands that need it then fail with exit code 1 and a
plain message instead of a traceback.
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

EXIT_OK = 0
EXIT_USAGE = 1
EXIT_DRIFT = 2

#: Proposals at or above this confidence are deterministic drift and
#: are the only ones ``propose --write`` will apply.
WRITE_CONFIDENCE = 0.9


class _UsageError(Exception):
    """Raised instead of argparse's default exit-2 behaviour."""


class _Parser(argparse.ArgumentParser):
    def error(self, message):  # noqa: D102 - argparse hook
        raise _UsageError(message)


def _core():
    """Import and return livingdocs.core, or raise RuntimeError."""
    try:
        from livingdocs import core
    except ImportError as exc:  # pragma: no cover - core ships with package
        raise RuntimeError(f"livingdocs.core is unavailable: {exc}") from exc
    return core


def _load_benchmark():
    """Load bench/benchmark.py by path (bench/ is not a package)."""
    candidates = [
        Path(__file__).resolve().parent.parent / "bench" / "benchmark.py",
        Path.cwd() / "bench" / "benchmark.py",
    ]
    for path in candidates:
        if path.is_file():
            spec = importlib.util.spec_from_file_location(
                "livingdocs_benchmark", path
            )
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise RuntimeError("bench/benchmark.py not found")


def _read_inputs(doc_paths, setup_path):
    """Read docs and optional setup file.

    Returns (docs_dict, setup_code). Raises OSError on IO problems.
    """
    docs = {}
    for doc_path in doc_paths:
        docs[doc_path] = Path(doc_path).read_text(encoding="utf-8")
    setup_code = ""
    if setup_path:
        setup_code = Path(setup_path).read_text(encoding="utf-8")
    return docs, setup_code


def _print_result(result):
    example = result.example
    label = f"{example.doc_path}:{example.id} (line {example.line})"
    if result.status == "pass":
        print(f"PASS  {label}")
    elif result.status == "drift":
        print(f"DRIFT {label}")
        if result.diff:
            for line in result.diff.splitlines():
                print(f"      {line}")
    else:  # error
        print(f"ERROR {label}")
        if result.error:
            print(f"      {result.error}")


def _print_summary(report):
    print(
        f"{report.passed} passed, {report.drifted} drifted, "
        f"{report.errors} error(s), {len(report.results)} total"
    )


def _cmd_check(args):
    core = _core()
    docs, setup_code = _read_inputs(args.docs, args.setup)
    report = core.check_docs(docs, setup_code)
    for result in report.results:
        _print_result(result)
    _print_summary(report)
    return EXIT_OK if report.ok else EXIT_DRIFT


def _cmd_propose(args):
    core = _core()
    docs, setup_code = _read_inputs(args.docs, args.setup)
    report = core.check_docs(docs, setup_code)

    proposals = []
    for result in report.results:
        if result.status == "pass":
            _print_result(result)
            continue
        proposal = core.propose_correction(
            result.example, result, setup_code
        )
        _print_result(result)
        if proposal is None:
            print("      no proposal")
            continue
        proposals.append(proposal)
        print(
            f"      proposal: kind={proposal.kind} "
            f"confidence={proposal.confidence:.2f}"
        )
        print(f"      rationale: {proposal.rationale}")
        print(f"      old expected: {list(proposal.old_expected)!r}")
        if proposal.new_expected is not None:
            print(f"      new expected: {list(proposal.new_expected)!r}")
        else:
            print("      new expected: none (not auto-applicable)")

    if args.write:
        applied = 0
        withheld = 0
        updated = dict(docs)
        for proposal in proposals:
            if (
                proposal.confidence >= WRITE_CONFIDENCE
                and proposal.new_expected is not None
            ):
                updated[proposal.doc_path] = core.apply_proposal(
                    updated[proposal.doc_path], proposal
                )
                applied += 1
            else:
                withheld += 1
        for doc_path, text in updated.items():
            if text != docs[doc_path]:
                Path(doc_path).write_text(text, encoding="utf-8")
        print(
            f"applied {applied} deterministic proposal(s) "
            f"(confidence >= {WRITE_CONFIDENCE}); "
            f"withheld {withheld} low-confidence proposal(s)"
        )

    _print_summary(report)
    # Exit 2 if drift/error was found, even if proposals were written:
    # the docs as checked did not match the code.
    return EXIT_OK if report.ok else EXIT_DRIFT


def _cmd_bench(args):
    benchmark = _load_benchmark()
    results = benchmark.run_benchmark()
    out_path = Path(args.out) if args.out else benchmark.default_results_path()
    benchmark.write_results(results, out_path)
    print(benchmark.format_table(results))
    print(f"wrote {out_path}")
    return EXIT_OK


# --- demo -----------------------------------------------------------------
# Self-contained seeded-drift demonstration: a tiny library changes
# behaviour between v1 and v2, the docs (written against v1) drift,
# a correction is proposed with evidence, applied, and re-checked.

_DEMO_DOC = """\
# textkit guide

Greet a user:

```python example=greet-basic
print(greet("Ada"))
# => Hello, Ada!
```

Shout a word:

```python example=shout-basic
print(shout("docs"))
# => DOCS
```
"""

_DEMO_V1 = '''\
def greet(name):
    return f"Hello, {name}!"


def shout(word):
    return word.upper()
'''

_DEMO_V2 = '''\
def greet(name):
    return f"Hi, {name}."


def shout(word):
    return word.upper()
'''


def _cmd_demo(_args):
    core = _core()
    print("Living Docs demo (seeded drift, synthetic)")
    print()
    print("1. Docs checked against library v1:")
    report = core.check_docs({"guide.md": _DEMO_DOC}, _DEMO_V1)
    for result in report.results:
        _print_result(result)
    _print_summary(report)
    print()
    print("2. Library changes to v2 (greet wording changed); re-check:")
    report = core.check_docs({"guide.md": _DEMO_DOC}, _DEMO_V2)
    proposals = []
    for result in report.results:
        _print_result(result)
        if result.status != "pass":
            proposal = core.propose_correction(
                result.example, result, _DEMO_V2
            )
            if proposal is not None:
                proposals.append(proposal)
                print(
                    f"      proposal: kind={proposal.kind} "
                    f"confidence={proposal.confidence:.2f}"
                )
                print(f"      rationale: {proposal.rationale}")
                print(
                    f"      new expected: "
                    f"{list(proposal.new_expected or ())!r}"
                )
    _print_summary(report)
    print()
    print("3. Apply deterministic proposals and re-check against v2:")
    doc = _DEMO_DOC
    for proposal in proposals:
        if (
            proposal.confidence >= WRITE_CONFIDENCE
            and proposal.new_expected is not None
        ):
            doc = core.apply_proposal(doc, proposal)
    report = core.check_docs({"guide.md": doc}, _DEMO_V2)
    for result in report.results:
        _print_result(result)
    _print_summary(report)
    print()
    print("Demo complete: drift was detected, evidenced, and corrected.")
    return EXIT_OK


def _build_parser():
    parser = _Parser(
        prog="livingdocs",
        description=(
            "Living Docs: documentation that tests itself. "
            "WARNING: checking docs executes the code inside them; "
            "only run docs you trust (see SPEC.md)."
        ),
    )
    sub = parser.add_subparsers(dest="command")

    p_check = sub.add_parser(
        "check", help="run every living example in the given docs"
    )
    p_check.add_argument("docs", nargs="+", metavar="DOC.md")
    p_check.add_argument(
        "--setup",
        metavar="FILE",
        help="Python file executed before each example",
    )

    p_propose = sub.add_parser(
        "propose",
        help="show correction proposals for drifted/errored examples",
    )
    p_propose.add_argument("docs", nargs="+", metavar="DOC.md")
    p_propose.add_argument(
        "--setup",
        metavar="FILE",
        help="Python file executed before each example",
    )
    p_propose.add_argument(
        "--write",
        action="store_true",
        help=(
            "apply deterministic proposals (confidence >= 0.9) "
            "in place; low-confidence proposals are withheld"
        ),
    )

    p_bench = sub.add_parser(
        "bench",
        help="run the seeded-drift benchmark and write bench/results.json",
    )
    p_bench.add_argument(
        "--out",
        metavar="FILE",
        default=None,
        help="results path (default: bench/results.json)",
    )

    sub.add_parser(
        "demo", help="self-contained seeded-drift demonstration"
    )
    return parser


def main(argv=None) -> int:
    """CLI entry point. Returns the process exit code."""
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except _UsageError as exc:
        print(f"livingdocs: error: {exc}", file=sys.stderr)
        parser.print_usage(sys.stderr)
        return EXIT_USAGE
    except SystemExit as exc:
        # argparse --help exits 0; anything else is a usage error.
        return EXIT_OK if exc.code == 0 else EXIT_USAGE

    if not getattr(args, "command", None):
        parser.print_usage(sys.stderr)
        print(
            "livingdocs: error: a subcommand is required "
            "(check, propose, bench, demo)",
            file=sys.stderr,
        )
        return EXIT_USAGE

    handlers = {
        "check": _cmd_check,
        "propose": _cmd_propose,
        "bench": _cmd_bench,
        "demo": _cmd_demo,
    }
    try:
        return handlers[args.command](args)
    except OSError as exc:
        print(f"livingdocs: error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except ValueError as exc:
        # e.g. duplicate example ids in one document
        print(f"livingdocs: error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except RuntimeError as exc:
        print(f"livingdocs: error: {exc}", file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
