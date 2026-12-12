"""Core engine for Living Docs: documentation that tests itself.

A living example is a fenced Markdown block whose info string is
``python example=<id>``. Lines inside the block starting with ``# =>``
declare the expected stdout, in order; every other line is code.

Execution is plain :func:`exec` of the documentation's code. That is the
point of the tool, and it means: only run living docs you trust, exactly
as you would only run a test suite you trust. There is no sandbox here
and no claim of one.

Python standard library only; compatible with Python 3.10+.
"""

from __future__ import annotations

import contextlib
import difflib
import io
import re
from dataclasses import dataclass, field

__all__ = [
    "Example",
    "Result",
    "Report",
    "Proposal",
    "parse_markdown",
    "run_example",
    "check_docs",
    "propose_correction",
    "apply_proposal",
    "MAX_OUTPUT_LINES",
]

#: Maximum number of stdout lines captured from one example. Output past
#: the cap is discarded (and a truncation marker appended to ``actual``)
#: so a runaway ``print`` loop cannot exhaust memory.
MAX_OUTPUT_LINES = 10_000

#: Maximum characters retained from a single output line.
_MAX_LINE_CHARS = 100_000

_TRUNCATION_MARKER = "... (output truncated; cap is %d lines)" % MAX_OUTPUT_LINES

# An opening fence: up to three leading spaces (per Markdown), three or
# more backticks, then the info string.
_FENCE_RE = re.compile(r"^ {0,3}(`{3,})([^`]*)$")

# The info string of a living example, exactly.
_EXAMPLE_INFO_RE = re.compile(r"^python\s+example=([A-Za-z0-9][A-Za-z0-9._-]*)$")

_EXPECTED_PREFIX = "# =>"


@dataclass
class Example:
    """One living example parsed out of a Markdown document."""

    id: str
    doc_path: str
    line: int  # 1-based line number of the opening fence
    code: str
    expected: tuple[str, ...]


@dataclass
class Result:
    """The outcome of running one :class:`Example`."""

    example: Example
    status: str  # "pass" | "drift" | "error"
    actual: tuple[str, ...]
    error: str | None
    diff: str  # unified diff expected vs actual; empty on pass


@dataclass
class Report:
    """The outcome of checking every example in a set of documents."""

    results: list[Result] = field(default_factory=list)

    @property
    def passed(self) -> int:
        return sum(1 for r in self.results if r.status == "pass")

    @property
    def drifted(self) -> int:
        return sum(1 for r in self.results if r.status == "drift")

    @property
    def errors(self) -> int:
        return sum(1 for r in self.results if r.status == "error")

    @property
    def ok(self) -> bool:
        return self.drifted == 0 and self.errors == 0


@dataclass
class Proposal:
    """A proposed correction to an example's expected output."""

    example_id: str
    doc_path: str
    kind: str  # "output-drift" | "error"
    confidence: float  # in [0, 1]
    rationale: str
    old_expected: tuple[str, ...]
    new_expected: tuple[str, ...] | None  # None for the error kind


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


@dataclass
class _Block:
    """A fenced block located in a document (internal)."""

    example_id: str | None  # None for a non-example fence
    start: int  # 0-based index of the opening fence line
    end: int | None  # 0-based index of the closing fence line, None at EOF
    body: list[str]  # lines between the fences


def _scan_blocks(lines: list[str]) -> list[_Block]:
    """Locate every fenced block, example or not.

    Tracking non-example fences too matters: an example fence shown
    *inside* a ```` ```markdown ```` block (documentation about the
    format) must not itself be parsed as a living example.
    """
    blocks: list[_Block] = []
    i = 0
    n = len(lines)
    while i < n:
        match = _FENCE_RE.match(lines[i].rstrip("\r"))
        if match is None:
            i += 1
            continue
        fence_len = len(match.group(1))
        info = match.group(2).strip()
        info_match = _EXAMPLE_INFO_RE.match(info)
        example_id = info_match.group(1) if info_match else None
        body: list[str] = []
        j = i + 1
        end: int | None = None
        while j < n:
            close = _FENCE_RE.match(lines[j].rstrip("\r"))
            if (
                close is not None
                and len(close.group(1)) >= fence_len
                and close.group(2).strip() == ""
            ):
                end = j
                break
            body.append(lines[j])
            j += 1
        blocks.append(_Block(example_id=example_id, start=i, end=end, body=body))
        # An unclosed fence runs to end of document (as in Markdown).
        i = n if end is None else end + 1
    return blocks


def _expected_content(line: str) -> str | None:
    """Return the expected-output text of a ``# =>`` line, else None.

    One optional space after the marker is consumed; the rest of the
    line is preserved verbatim (leading/trailing spaces in expected
    output are significant), apart from a trailing carriage return.
    A bare ``# =>`` declares an empty expected line.
    """
    stripped = line.lstrip(" \t").rstrip("\r")
    if not stripped.startswith(_EXPECTED_PREFIX):
        return None
    rest = stripped[len(_EXPECTED_PREFIX):]
    if rest.startswith(" "):
        rest = rest[1:]
    return rest


def parse_markdown(text: str, doc_path: str = "<doc>") -> list[Example]:
    """Parse the living examples out of a Markdown document.

    Only fences whose info string is exactly ``python example=<id>``
    count; every other fence is ignored. Duplicate example ids within
    one document raise :class:`ValueError`.
    """
    lines = text.split("\n")
    examples: list[Example] = []
    seen: set[str] = set()
    for block in _scan_blocks(lines):
        if block.example_id is None:
            continue
        if block.example_id in seen:
            raise ValueError(
                "duplicate example id %r in %s" % (block.example_id, doc_path)
            )
        seen.add(block.example_id)
        code_lines: list[str] = []
        expected: list[str] = []
        for line in block.body:
            content = _expected_content(line)
            if content is None:
                code_lines.append(line.rstrip("\r"))
            else:
                expected.append(content)
        code = "\n".join(code_lines)
        if code:
            code += "\n"
        examples.append(
            Example(
                id=block.example_id,
                doc_path=doc_path,
                line=block.start + 1,
                code=code,
                expected=tuple(expected),
            )
        )
    return examples


# ---------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------


class _CappedWriter(io.TextIOBase):
    """A stdout stand-in that retains at most ``MAX_OUTPUT_LINES`` lines.

    Excess output is discarded rather than buffered, so a runaway print
    loop is bounded in memory even though it is not bounded in time
    (there is no sandbox; see the module docstring).
    """

    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []
        self._partial = ""
        self.truncated = False

    def writable(self) -> bool:  # pragma: no cover - trivial
        return True

    def write(self, s: str) -> int:
        if not isinstance(s, str):  # pragma: no cover - defensive
            s = str(s)
        if self.truncated:
            return len(s)
        chunks = s.split("\n")
        for index, chunk in enumerate(chunks):
            if index > 0:
                # A newline terminated the pending partial line.
                if len(self.lines) >= MAX_OUTPUT_LINES:
                    self.truncated = True
                    self._partial = ""
                    return len(s)
                self.lines.append(self._partial)
                self._partial = ""
            if chunk:
                room = _MAX_LINE_CHARS - len(self._partial)
                if room <= 0:
                    self.truncated = True
                else:
                    if len(chunk) > room:
                        self.truncated = True
                    self._partial += chunk[:room]
        # Output that fills the cap exactly and then keeps coming is
        # truncation too: a pending partial line past the cap, or a
        # full buffer with more text already written, both count once
        # further output arrives (handled above / in finish()).
        if len(self.lines) >= MAX_OUTPUT_LINES and self._partial:
            self.truncated = True
            self._partial = ""
        return len(s)

    def finish(self) -> tuple[str, ...]:
        lines = list(self.lines)
        if self._partial:
            if len(lines) < MAX_OUTPUT_LINES:
                lines.append(self._partial)
            else:
                self.truncated = True
        if self.truncated:
            lines.append(_TRUNCATION_MARKER)
        return tuple(lines)


def _make_diff(expected: tuple[str, ...], actual: tuple[str, ...]) -> str:
    if expected == actual:
        return ""
    return "\n".join(
        difflib.unified_diff(
            list(expected),
            list(actual),
            fromfile="expected",
            tofile="actual",
            lineterm="",
        )
    )


def run_example(example: Example, setup_code: str = "") -> Result:
    """Run one example in a fresh namespace and compare its stdout.

    ``setup_code`` (if any) runs first, in the same fresh namespace as
    the example code, so setup definitions are available to the example
    but nothing leaks between examples. An exception in either setup or
    example code yields status ``"error"`` with ``error`` formatted as
    ``"<ExcType>: <msg>"``. Output differing from the declared expected
    lines yields ``"drift"``. An example with no ``# =>`` lines has no
    output requirement: it passes if it exits cleanly.
    """
    namespace: dict[str, object] = {"__name__": "__livingdocs_example__"}
    stdout = _CappedWriter()
    stderr = _CappedWriter()  # captured and discarded; stdout is the contract
    error: str | None = None
    try:
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            if setup_code:
                exec(
                    compile(setup_code, "<livingdocs-setup>", "exec"),
                    namespace,
                )
            exec(
                compile(
                    example.code,
                    "<%s:%s>" % (example.doc_path, example.id),
                    "exec",
                ),
                namespace,
            )
    except SystemExit as exc:
        # A doc example calling sys.exit() is an error in the example,
        # not a request to terminate the checker.
        error = "SystemExit: %s" % (exc.code,)
    except BaseException as exc:  # noqa: BLE001 - reported, not swallowed
        if isinstance(exc, KeyboardInterrupt):
            raise
        error = "%s: %s" % (type(exc).__name__, exc)
    actual = stdout.finish()
    if error is not None:
        status = "error"
        diff = _make_diff(example.expected, actual) if example.expected else ""
    elif not example.expected or actual == example.expected:
        status = "pass"
        diff = ""
    else:
        status = "drift"
        diff = _make_diff(example.expected, actual)
    return Result(
        example=example,
        status=status,
        actual=actual,
        error=error,
        diff=diff,
    )


def check_docs(docs: dict[str, str], setup_code: str = "") -> Report:
    """Parse and run every living example in every document.

    ``docs`` maps document path to Markdown text. Each example runs in
    its own fresh namespace with ``setup_code`` re-run, so examples
    cannot leak state into each other. A duplicate example id within a
    single document raises :class:`ValueError` (ids may repeat across
    different documents).
    """
    results: list[Result] = []
    for doc_path, text in docs.items():
        for example in parse_markdown(text, doc_path):
            results.append(run_example(example, setup_code))
    return Report(results=results)


# ---------------------------------------------------------------------------
# Correction proposals
# ---------------------------------------------------------------------------


def propose_correction(
    example: Example, result: Result, setup_code: str = ""
) -> Proposal | None:
    """Propose a correction for a non-passing result, or None on pass.

    Drift is verified by re-running the example once: identical actual
    output means deterministic drift (confidence >= 0.9, safe to apply);
    differing output means the example is nondeterministic and rewriting
    its expected lines would just chase noise (confidence <= 0.4). An
    error never proposes new expected output (confidence <= 0.5):
    documentation must not silently rewrite itself around a crash.
    """
    if result.status == "pass":
        return None
    if result.status == "error":
        return Proposal(
            example_id=example.id,
            doc_path=example.doc_path,
            kind="error",
            confidence=0.2,
            rationale=(
                "Example raised %s. No correction is proposed: docs must "
                "not silently rewrite themselves around a crash; fix the "
                "code or the example first." % (result.error or "an error")
            ),
            old_expected=example.expected,
            new_expected=None,
        )
    # Drift: re-run once to test determinism.
    second = run_example(example, setup_code)
    if second.status != "error" and second.actual == result.actual:
        return Proposal(
            example_id=example.id,
            doc_path=example.doc_path,
            kind="output-drift",
            confidence=0.95,
            rationale=(
                "Output drifted from the documented expectation and a "
                "re-run produced identical output, so the drift is "
                "deterministic and the expected lines can be updated "
                "to the actual output."
            ),
            old_expected=example.expected,
            new_expected=result.actual,
        )
    if second.status == "error":
        detail = "the re-run raised %s" % (second.error or "an error")
    else:
        detail = "the re-run produced different output (%r vs %r)" % (
            result.actual,
            second.actual,
        )
    return Proposal(
        example_id=example.id,
        doc_path=example.doc_path,
        kind="output-drift",
        confidence=0.3,
        rationale=(
            "Output drifted, but %s, so the example appears "
            "nondeterministic; rewriting its expected lines would chase "
            "noise. Make the example deterministic (seed it, sort it, "
            "or drop the volatile output) before updating the docs."
            % detail
        ),
        old_expected=example.expected,
        new_expected=result.actual,
    )


def _format_expected_line(content: str) -> str:
    return _EXPECTED_PREFIX + (" " + content if content else "")


def apply_proposal(markdown: str, proposal: Proposal) -> str:
    """Return ``markdown`` with a proposal's expected lines applied.

    The named example's existing ``# =>`` lines are replaced by
    ``proposal.new_expected`` (at the position of the first old line),
    or inserted after the code if the example had none. Raises
    :class:`ValueError` if the proposal carries no ``new_expected`` or
    the example id is not found (or is duplicated) in the document.
    Applying a deterministic drift proposal and re-checking passes.
    """
    if proposal.new_expected is None:
        raise ValueError(
            "proposal for example %r has no new_expected to apply"
            % (proposal.example_id,)
        )
    lines = markdown.split("\n")
    matches = [
        block
        for block in _scan_blocks(lines)
        if block.example_id == proposal.example_id
    ]
    if not matches:
        raise ValueError(
            "example id %r not found in document" % (proposal.example_id,)
        )
    if len(matches) > 1:
        raise ValueError(
            "duplicate example id %r in document" % (proposal.example_id,)
        )
    block = matches[0]
    body = lines[block.start + 1: block.end if block.end is not None else len(lines)]
    new_lines = [_format_expected_line(content) for content in proposal.new_expected]
    kept: list[str] = []
    insert_at: int | None = None
    for line in body:
        if _expected_content(line) is not None:
            if insert_at is None:
                insert_at = len(kept)
            continue
        kept.append(line)
    if insert_at is None:
        # No previous expected lines: insert after the code. Trailing
        # blank lines inside the fence stay after the inserted lines.
        insert_at = len(kept)
        while insert_at > 0 and kept[insert_at - 1].strip() == "":
            insert_at -= 1
    new_body = kept[:insert_at] + new_lines + kept[insert_at:]
    tail_start = block.end if block.end is not None else len(lines)
    result_lines = lines[: block.start + 1] + new_body + lines[tail_start:]
    return "\n".join(result_lines)
