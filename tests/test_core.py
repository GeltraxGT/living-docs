"""Tests for livingdocs.core (Slice A)."""

import unittest

import livingdocs
from livingdocs import (
    Example,
    Proposal,
    Report,
    Result,
    apply_proposal,
    check_docs,
    parse_markdown,
    propose_correction,
    run_example,
)
from livingdocs.core import MAX_OUTPUT_LINES


def doc(*blocks):
    return "\n\n".join(blocks) + "\n"


BASIC = doc(
    "# Title",
    "```python example=add-basic\nprint(2 + 3)\n# => 5\n```",
)


class ParseTest(unittest.TestCase):
    def test_basic_example(self):
        examples = parse_markdown(BASIC, "guide.md")
        self.assertEqual(len(examples), 1)
        ex = examples[0]
        self.assertEqual(ex.id, "add-basic")
        self.assertEqual(ex.doc_path, "guide.md")
        self.assertEqual(ex.line, 3)
        self.assertEqual(ex.code, "print(2 + 3)\n")
        self.assertEqual(ex.expected, ("5",))

    def test_default_doc_path(self):
        self.assertEqual(parse_markdown(BASIC)[0].doc_path, "<doc>")

    def test_multiple_examples_in_order_with_lines(self):
        text = doc(
            "```python example=first\nprint(1)\n# => 1\n```",
            "some prose",
            "```python example=second\nprint(2)\n# => 2\n```",
        )
        examples = parse_markdown(text)
        self.assertEqual([e.id for e in examples], ["first", "second"])
        self.assertEqual(examples[0].line, 1)
        self.assertEqual(examples[1].line, 8)

    def test_non_example_fences_ignored(self):
        text = doc(
            "```python\nprint('plain')\n```",
            "```bash example=nope\necho hi\n```",
            "```python example\nprint('no id')\n```",
            "```python example=\nprint('empty id')\n```",
            "```python example=ok extra\nprint('extra token')\n```",
            "```python example=real\nprint(1)\n# => 1\n```",
        )
        self.assertEqual([e.id for e in parse_markdown(text)], ["real"])

    def test_example_inside_markdown_fence_ignored(self):
        # Documentation *about* the format must not execute.
        text = doc(
            "````markdown\n```python example=shown\nprint(1)\n```\n````",
            "```python example=real\nprint(2)\n# => 2\n```",
        )
        self.assertEqual([e.id for e in parse_markdown(text)], ["real"])

    def test_duplicate_ids_raise(self):
        text = doc(
            "```python example=dup\nprint(1)\n```",
            "```python example=dup\nprint(2)\n```",
        )
        with self.assertRaises(ValueError) as ctx:
            parse_markdown(text, "a.md")
        self.assertIn("dup", str(ctx.exception))

    def test_expected_lines_collected_in_order_and_removed_from_code(self):
        text = doc(
            "```python example=multi\n"
            "print('a')\n"
            "# => a\n"
            "print('b')\n"
            "# => b\n"
            "```"
        )
        ex = parse_markdown(text)[0]
        self.assertEqual(ex.expected, ("a", "b"))
        self.assertEqual(ex.code, "print('a')\nprint('b')\n")

    def test_expected_blank_line_and_spacing(self):
        text = doc(
            "```python example=spacing\n"
            "print()\n"
            "print('  indented')\n"
            "# =>\n"
            "# =>   indented\n"
            "```"
        )
        ex = parse_markdown(text)[0]
        self.assertEqual(ex.expected, ("", "  indented"))
        self.assertEqual(run_example(ex).status, "pass")

    def test_expected_without_space_after_marker(self):
        text = doc("```python example=tight\nprint(5)\n# =>5\n```")
        self.assertEqual(parse_markdown(text)[0].expected, ("5",))

    def test_no_expected_lines(self):
        text = doc("```python example=quiet\nx = 1 + 1\n```")
        ex = parse_markdown(text)[0]
        self.assertEqual(ex.expected, ())

    def test_comment_that_is_not_expected_stays_in_code(self):
        text = doc(
            "```python example=comments\n"
            "# a normal comment\n"
            "print(1)  # => not an expected line\n"
            "# => 1\n"
            "```"
        )
        ex = parse_markdown(text)[0]
        self.assertIn("# a normal comment", ex.code)
        self.assertEqual(ex.expected, ("1",))

    def test_id_charset(self):
        text = doc("```python example=a.b_c-9\nprint(1)\n```")
        self.assertEqual(parse_markdown(text)[0].id, "a.b_c-9")

    def test_extra_whitespace_in_info_string(self):
        text = doc("```python   example=spaced  \nprint(1)\n# => 1\n```")
        self.assertEqual([e.id for e in parse_markdown(text)], ["spaced"])

    def test_indented_fence(self):
        text = "text\n\n  ```python example=indented\n  print(1)\n  ```\n"
        examples = parse_markdown(text)
        self.assertEqual([e.id for e in examples], ["indented"])
        self.assertEqual(examples[0].line, 3)

    def test_unclosed_fence_runs_to_eof(self):
        text = "```python example=open\nprint(1)\n# => 1\n"
        examples = parse_markdown(text)
        self.assertEqual(len(examples), 1)
        self.assertEqual(run_example(examples[0]).status, "pass")

    def test_empty_document(self):
        self.assertEqual(parse_markdown(""), [])
        self.assertEqual(parse_markdown("# just prose\n"), [])

    def test_crlf_document(self):
        text = "```python example=crlf\r\nprint(1)\r\n# => 1\r\n```\r\n"
        ex = parse_markdown(text)[0]
        self.assertEqual(ex.expected, ("1",))
        self.assertEqual(run_example(ex).status, "pass")


class RunTest(unittest.TestCase):
    def test_pass(self):
        result = run_example(parse_markdown(BASIC)[0])
        self.assertEqual(result.status, "pass")
        self.assertEqual(result.actual, ("5",))
        self.assertIsNone(result.error)
        self.assertEqual(result.diff, "")

    def test_drift_with_unified_diff(self):
        text = doc("```python example=d\nprint(6)\n# => 5\n```")
        result = run_example(parse_markdown(text)[0])
        self.assertEqual(result.status, "drift")
        self.assertEqual(result.actual, ("6",))
        self.assertIsNone(result.error)
        self.assertIn("--- expected", result.diff)
        self.assertIn("+++ actual", result.diff)
        self.assertIn("-5", result.diff)
        self.assertIn("+6", result.diff)

    def test_drift_missing_and_extra_lines(self):
        text = doc("```python example=d\nprint('a')\n# => a\n# => b\n```")
        self.assertEqual(run_example(parse_markdown(text)[0]).status, "drift")
        text = doc("```python example=d\nprint('a')\nprint('b')\n# => a\n```")
        self.assertEqual(run_example(parse_markdown(text)[0]).status, "drift")

    def test_error_status_and_format(self):
        text = doc("```python example=boom\nraise ValueError('nope')\n```")
        result = run_example(parse_markdown(text)[0])
        self.assertEqual(result.status, "error")
        self.assertEqual(result.error, "ValueError: nope")

    def test_error_preserves_partial_output(self):
        text = doc(
            "```python example=partial\nprint('before')\nraise RuntimeError('x')\n# => before\n```"
        )
        result = run_example(parse_markdown(text)[0])
        self.assertEqual(result.status, "error")
        self.assertEqual(result.actual, ("before",))
        self.assertEqual(result.error, "RuntimeError: x")

    def test_syntax_error_is_error_not_exception(self):
        text = doc("```python example=syntax\ndef broken(:\n```")
        result = run_example(parse_markdown(text)[0])
        self.assertEqual(result.status, "error")
        self.assertTrue(result.error.startswith("SyntaxError:"))

    def test_system_exit_is_error(self):
        text = doc("```python example=exit\nimport sys\nsys.exit(3)\n```")
        result = run_example(parse_markdown(text)[0])
        self.assertEqual(result.status, "error")
        self.assertEqual(result.error, "SystemExit: 3")

    def test_no_expected_passes_with_any_output(self):
        text = doc("```python example=free\nprint('anything')\nprint('goes')\n```")
        result = run_example(parse_markdown(text)[0])
        self.assertEqual(result.status, "pass")
        self.assertEqual(result.actual, ("anything", "goes"))
        self.assertEqual(result.diff, "")

    def test_no_expected_still_errors_on_raise(self):
        text = doc("```python example=free\nraise KeyError('k')\n```")
        self.assertEqual(run_example(parse_markdown(text)[0]).status, "error")

    def test_setup_code_available_to_example(self):
        text = doc("```python example=uses-setup\nprint(add(2, 3))\n# => 5\n```")
        result = run_example(
            parse_markdown(text)[0], setup_code="def add(a, b):\n    return a + b\n"
        )
        self.assertEqual(result.status, "pass")

    def test_setup_error_is_error(self):
        text = doc("```python example=x\nprint(1)\n# => 1\n```")
        result = run_example(parse_markdown(text)[0], setup_code="raise OSError('setup')")
        self.assertEqual(result.status, "error")
        self.assertEqual(result.error, "OSError: setup")

    def test_setup_output_counts_toward_stdout(self):
        text = doc("```python example=x\nprint('example')\n# => setup\n# => example\n```")
        result = run_example(parse_markdown(text)[0], setup_code="print('setup')")
        self.assertEqual(result.status, "pass")

    def test_stderr_does_not_pollute_actual(self):
        text = doc(
            "```python example=err\n"
            "import sys\n"
            "print('warn', file=sys.stderr)\n"
            "print('out')\n"
            "# => out\n"
            "```"
        )
        result = run_example(parse_markdown(text)[0])
        self.assertEqual(result.status, "pass")
        self.assertEqual(result.actual, ("out",))

    def test_output_cap(self):
        text = doc(
            "```python example=loud\n"
            "for i in range(%d):\n"
            "    print(i)\n"
            "# => 0\n"
            "```" % (MAX_OUTPUT_LINES * 3)
        )
        result = run_example(parse_markdown(text)[0])
        self.assertEqual(result.status, "drift")
        self.assertLessEqual(len(result.actual), MAX_OUTPUT_LINES + 1)
        self.assertIn("truncated", result.actual[-1])
        self.assertEqual(result.actual[0], "0")

    def test_output_exactly_at_cap_not_truncated(self):
        code = "for i in range(%d):\n    print(i)\n" % MAX_OUTPUT_LINES
        ex = Example(id="cap", doc_path="d.md", line=1, code=code, expected=())
        result = run_example(ex)
        self.assertEqual(result.status, "pass")
        self.assertEqual(len(result.actual), MAX_OUTPUT_LINES)
        self.assertNotIn("truncated", result.actual[-1])

    def test_huge_single_line_capped(self):
        ex = Example(
            id="huge", doc_path="d.md", line=1,
            code="print('x' * 5_000_000)\n", expected=("small",),
        )
        result = run_example(ex)
        self.assertEqual(result.status, "drift")
        self.assertLess(len(result.actual[0]), 5_000_000)


class CheckDocsTest(unittest.TestCase):
    def test_report_counts_and_ok(self):
        docs = {
            "a.md": doc(
                "```python example=ok\nprint(1)\n# => 1\n```",
                "```python example=drift\nprint(2)\n# => 1\n```",
            ),
            "b.md": doc("```python example=boom\nraise ValueError('x')\n```"),
        }
        report = check_docs(docs)
        self.assertIsInstance(report, Report)
        self.assertEqual(len(report.results), 3)
        self.assertEqual(report.passed, 1)
        self.assertEqual(report.drifted, 1)
        self.assertEqual(report.errors, 1)
        self.assertFalse(report.ok)

    def test_all_pass_ok_and_empty_ok(self):
        self.assertTrue(check_docs({"a.md": BASIC}).ok)
        empty = check_docs({})
        self.assertTrue(empty.ok)
        self.assertEqual(empty.results, [])

    def test_state_isolation_between_examples(self):
        # The second example must not see the first one's definitions.
        docs = {
            "a.md": doc(
                "```python example=setter\nleaked = 42\nprint(leaked)\n# => 42\n```",
                "```python example=reader\nprint(leaked)\n# => 42\n```",
            )
        }
        report = check_docs(docs)
        self.assertEqual(report.results[0].status, "pass")
        self.assertEqual(report.results[1].status, "error")
        self.assertTrue(report.results[1].error.startswith("NameError:"))

    def test_setup_rerun_fresh_for_each_example(self):
        # Mutating setup state in one example must not affect the next.
        docs = {
            "a.md": doc(
                "```python example=mutate\nitems.append(1)\nprint(len(items))\n# => 1\n```",
                "```python example=observe\nprint(len(items))\n# => 0\n```",
            )
        }
        report = check_docs(docs, setup_code="items = []\n")
        self.assertTrue(report.ok, [r.status for r in report.results])

    def test_same_id_in_different_docs_allowed(self):
        docs = {"a.md": BASIC, "b.md": BASIC}
        report = check_docs(docs)
        self.assertEqual(report.passed, 2)

    def test_duplicate_id_in_one_doc_propagates(self):
        docs = {
            "a.md": doc(
                "```python example=dup\nprint(1)\n```",
                "```python example=dup\nprint(2)\n```",
            )
        }
        with self.assertRaises(ValueError):
            check_docs(docs)


class ProposeTest(unittest.TestCase):
    def test_pass_proposes_nothing(self):
        ex = parse_markdown(BASIC)[0]
        self.assertIsNone(propose_correction(ex, run_example(ex)))

    def test_deterministic_drift_high_confidence(self):
        text = doc("```python example=d\nprint(6)\n# => 5\n```")
        ex = parse_markdown(text)[0]
        proposal = propose_correction(ex, run_example(ex))
        self.assertIsInstance(proposal, Proposal)
        self.assertEqual(proposal.example_id, "d")
        self.assertEqual(proposal.kind, "output-drift")
        self.assertGreaterEqual(proposal.confidence, 0.9)
        self.assertEqual(proposal.old_expected, ("5",))
        self.assertEqual(proposal.new_expected, ("6",))
        self.assertTrue(proposal.rationale)

    def test_nondeterministic_drift_low_confidence(self):
        # A counter in setup state that survives across runs via a file
        # would be overkill; use randomness seeded from entropy instead
        # via a mutable default captured in setup is per-run fresh, so
        # use time-free entropy: id() of a fresh object differs per run
        # in practice but is not guaranteed. Use random without seed and
        # a wide range; collision chance is negligible.
        text = doc(
            "```python example=rand\n"
            "import random\n"
            "print(random.randrange(10**18))\n"
            "# => 0\n"
            "```"
        )
        ex = parse_markdown(text)[0]
        proposal = propose_correction(ex, run_example(ex))
        self.assertEqual(proposal.kind, "output-drift")
        self.assertLessEqual(proposal.confidence, 0.4)
        self.assertIn("nondeterministic", proposal.rationale)

    def test_nondeterministic_via_counter_file_free(self):
        # Deterministic nondeterminism: setup reads a counter stored on
        # a module that persists across exec calls in this process.
        setup = (
            "import itertools\n"
            "try:\n"
            "    _counter = itertools._livingdocs_test_counter\n"
            "except AttributeError:\n"
            "    _counter = itertools.count()\n"
            "    itertools._livingdocs_test_counter = _counter\n"
        )
        import itertools

        self.addCleanup(
            lambda: hasattr(itertools, "_livingdocs_test_counter")
            and delattr(itertools, "_livingdocs_test_counter")
        )
        text = doc("```python example=counter\nprint(next(_counter))\n# => 999\n```")
        ex = parse_markdown(text)[0]
        result = run_example(ex, setup)
        self.assertEqual(result.status, "drift")
        proposal = propose_correction(ex, result, setup)
        self.assertLessEqual(proposal.confidence, 0.4)
        self.assertIn("nondeterministic", proposal.rationale)

    def test_error_proposal(self):
        text = doc("```python example=boom\nraise ValueError('nope')\n# => ok\n```")
        ex = parse_markdown(text)[0]
        proposal = propose_correction(ex, run_example(ex))
        self.assertEqual(proposal.kind, "error")
        self.assertIsNone(proposal.new_expected)
        self.assertLessEqual(proposal.confidence, 0.5)
        self.assertIn("ValueError", proposal.rationale)
        self.assertEqual(proposal.old_expected, ("ok",))

    def test_confidence_in_unit_interval(self):
        for text in (
            "```python example=d\nprint(6)\n# => 5\n```",
            "```python example=e\nraise ValueError('x')\n```",
        ):
            ex = parse_markdown(doc(text))[0]
            proposal = propose_correction(ex, run_example(ex))
            self.assertGreaterEqual(proposal.confidence, 0.0)
            self.assertLessEqual(proposal.confidence, 1.0)


class ApplyTest(unittest.TestCase):
    def _drifted(self):
        text = doc(
            "# Guide",
            "```python example=d\nprint(6)\n# => 5\n```",
            "trailing prose",
        )
        ex = parse_markdown(text, "guide.md")[0]
        proposal = propose_correction(ex, run_example(ex))
        return text, proposal

    def test_apply_then_recheck_passes(self):
        text, proposal = self._drifted()
        updated = apply_proposal(text, proposal)
        self.assertIn("# => 6", updated)
        self.assertNotIn("# => 5", updated)
        report = check_docs({"guide.md": updated})
        self.assertTrue(report.ok)

    def test_apply_preserves_rest_of_document(self):
        text, proposal = self._drifted()
        updated = apply_proposal(text, proposal)
        self.assertTrue(updated.startswith("# Guide\n"))
        self.assertIn("trailing prose", updated)
        self.assertIn("print(6)", updated)

    def test_apply_replaces_multiple_lines(self):
        text = doc("```python example=m\nprint('a')\nprint('b')\n# => x\n# => y\n# => z\n```")
        ex = parse_markdown(text)[0]
        proposal = propose_correction(ex, run_example(ex))
        updated = apply_proposal(text, proposal)
        self.assertEqual(parse_markdown(updated)[0].expected, ("a", "b"))
        self.assertTrue(check_docs({"d.md": updated}).ok)

    def test_apply_inserts_when_no_expected_lines(self):
        text = doc("```python example=bare\nprint('hello')\n```")
        proposal = Proposal(
            example_id="bare", doc_path="d.md", kind="output-drift",
            confidence=0.95, rationale="test",
            old_expected=(), new_expected=("hello",),
        )
        updated = apply_proposal(text, proposal)
        self.assertEqual(parse_markdown(updated)[0].expected, ("hello",))
        self.assertTrue(check_docs({"d.md": updated}).ok)
        # Inserted after the code, inside the fence.
        self.assertLess(updated.index("print('hello')"), updated.index("# => hello"))
        self.assertLess(updated.index("# => hello"), updated.rindex("```"))

    def test_apply_blank_and_indented_expected(self):
        text = doc("```python example=b\nprint()\nprint('  x')\n# => old\n```")
        ex = parse_markdown(text)[0]
        proposal = propose_correction(ex, run_example(ex))
        updated = apply_proposal(text, proposal)
        self.assertEqual(parse_markdown(updated)[0].expected, ("", "  x"))
        self.assertTrue(check_docs({"d.md": updated}).ok)

    def test_apply_only_touches_named_example(self):
        text = doc(
            "```python example=keep\nprint(1)\n# => 1\n```",
            "```python example=fix\nprint(2)\n# => 1\n```",
        )
        ex = parse_markdown(text)[1]
        proposal = propose_correction(ex, run_example(ex))
        updated = apply_proposal(text, proposal)
        examples = parse_markdown(updated)
        self.assertEqual(examples[0].expected, ("1",))
        self.assertEqual(examples[1].expected, ("2",))
        self.assertTrue(check_docs({"d.md": updated}).ok)

    def test_apply_error_proposal_raises(self):
        text = doc("```python example=boom\nraise ValueError('x')\n```")
        ex = parse_markdown(text)[0]
        proposal = propose_correction(ex, run_example(ex))
        with self.assertRaises(ValueError):
            apply_proposal(text, proposal)

    def test_apply_unknown_id_raises(self):
        proposal = Proposal(
            example_id="missing", doc_path="d.md", kind="output-drift",
            confidence=0.95, rationale="test",
            old_expected=(), new_expected=("x",),
        )
        with self.assertRaises(ValueError):
            apply_proposal(BASIC, proposal)

    def test_apply_duplicate_id_raises(self):
        text = doc(
            "```python example=dup\nprint(1)\n# => 0\n```",
            "```python example=dup\nprint(2)\n# => 0\n```",
        )
        proposal = Proposal(
            example_id="dup", doc_path="d.md", kind="output-drift",
            confidence=0.95, rationale="test",
            old_expected=("0",), new_expected=("1",),
        )
        with self.assertRaises(ValueError):
            apply_proposal(text, proposal)

    def test_apply_with_setup_then_recheck(self):
        text = doc("```python example=s\nprint(greet())\n# => hello\n```")
        setup = "def greet():\n    return 'hi'\n"
        ex = parse_markdown(text)[0]
        proposal = propose_correction(ex, run_example(ex, setup), setup)
        updated = apply_proposal(text, proposal)
        self.assertTrue(check_docs({"d.md": updated}, setup).ok)


class PackageTest(unittest.TestCase):
    def test_reexports(self):
        for name in (
            "Example", "Result", "Report", "Proposal",
            "parse_markdown", "run_example", "check_docs",
            "propose_correction", "apply_proposal",
        ):
            self.assertTrue(hasattr(livingdocs, name), name)
            self.assertIn(name, livingdocs.__all__)

    def test_dataclass_fields(self):
        ex = Example(id="i", doc_path="d", line=1, code="", expected=())
        result = Result(example=ex, status="pass", actual=(), error=None, diff="")
        self.assertEqual(result.example.id, "i")
        report = Report(results=[result])
        self.assertEqual((report.passed, report.drifted, report.errors), (1, 0, 0))
        self.assertTrue(report.ok)


if __name__ == "__main__":
    unittest.main()
