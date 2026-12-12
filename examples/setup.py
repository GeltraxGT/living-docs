"""Setup for the examples/ docs page.

Living Docs executes this file before each example. Run the CLI from
the repository root so ``examples/`` can be found relative to the
working directory:

    bin/livingdocs check examples/guide.md --setup examples/setup.py
"""

import os
import sys

sys.path.insert(0, os.path.join(os.getcwd(), "examples"))

from textkit import greet, shout, slugify, total_price  # noqa: E402,F401
