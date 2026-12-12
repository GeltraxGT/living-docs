"""Living Docs: documentation that tests itself.

Re-exports the core API from :mod:`livingdocs.core`. Execution is
``exec`` of documentation code: only run living docs you trust, exactly
as you would only run a test suite you trust. No sandbox is claimed.
"""

from livingdocs.core import (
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
]
