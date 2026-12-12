# Examples

A tiny library (`textkit.py`), a docs page with living examples
(`guide.md`), and the setup file that makes the library available to
those examples (`setup.py`).

From the repository root:

```sh
bin/livingdocs check examples/guide.md --setup examples/setup.py
```

All examples pass against the library as shipped. Change a behaviour
in `textkit.py` (for example the greeting wording) and re-run: the
affected example is flagged as drift, and

```sh
bin/livingdocs propose examples/guide.md --setup examples/setup.py
```

shows a correction proposal with its evidence and confidence. Add
`--write` to apply deterministic proposals in place.

Warning: checking docs executes the code inside them. Only run
living docs you trust, exactly as you would a test suite. See
`SPEC.md`.
