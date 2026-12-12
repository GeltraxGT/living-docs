"""Slice C: the self-contained demo page.

Asserts the demo assets exist, reference zero external resources,
carry the honest simulation label, and expose the controls/ids the
contract requires. No network, no browser: static checks only.
"""

import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
ASSETS = [ROOT / "index.html", WEB / "index.html",
          WEB / "living.js", WEB / "style.css"]


def read(path):
    return path.read_text(encoding="utf-8")


class TestDemoAssets(unittest.TestCase):
    def test_assets_exist_and_nonempty(self):
        for path in ASSETS:
            with self.subTest(path=str(path)):
                self.assertTrue(path.is_file(), f"missing {path}")
                self.assertGreater(path.stat().st_size, 0)

    def test_no_external_resource_references(self):
        # Zero external resources: no http/https URLs at all, in any asset.
        for path in ASSETS:
            text = read(path)
            with self.subTest(path=str(path)):
                self.assertNotIn("http://", text)
                self.assertNotIn("https://", text)
                self.assertNotIn("//cdn", text)
                self.assertNotIn("@import", text)

    def test_local_assets_linked(self):
        html = read(WEB / "index.html")
        self.assertIn('href="style.css"', html)
        self.assertIn('src="living.js"', html)
        self.assertIn("data:image/png;base64,", html)  # inline favicon

    def test_root_index_redirects_to_web(self):
        root = read(ROOT / "index.html")
        self.assertIn("url=web/", root)
        self.assertIn('href="web/"', root)


class TestDemoContent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = read(WEB / "index.html")
        cls.js = read(WEB / "living.js")
        cls.css = read(WEB / "style.css")

    def test_simulation_label_present(self):
        self.assertIn("In-browser simulation", self.html)
        self.assertIn('id="simulation-label"', self.html)
        self.assertIn("No", self.html)  # "No Python runs here..."
        self.assertIn("simulation", self.js.lower())

    def test_key_controls_and_ids_present(self):
        for element_id in ("version-toggle", "run-check", "reset-demo",
                           "results-summary", "examples", "loading",
                           "docs-page"):
            with self.subTest(element_id=element_id):
                self.assertIn(f'id="{element_id}"', self.html)

    def test_controls_are_real_buttons(self):
        self.assertIn('<button type="button" id="version-toggle"', self.html)
        self.assertIn('<button type="button" id="run-check"', self.html)
        self.assertIn('aria-pressed="false"', self.html)

    def test_loading_state_first(self):
        self.assertIn('id="loading"', self.html)
        self.assertIn('id="docs-page" class="docs-page" hidden', self.html)

    def test_accessibility_hooks(self):
        self.assertIn('aria-live="polite"', self.html)
        self.assertIn(":focus-visible", self.css)
        self.assertIn("prefers-reduced-motion", self.css)
        self.assertIn("prefers-reduced-motion", self.js)

    def test_status_in_words_not_colour_alone(self):
        for word in ("Pass", "Drift", "Error", "Nondeterministic",
                     "Not checked"):
            with self.subTest(word=word):
                self.assertIn(word, self.js)

    def test_living_example_format_shown(self):
        self.assertIn("# =>", self.js)
        self.assertIn("example=", self.js)

    def test_drift_proposal_flow_present(self):
        # diff, confidence + rationale, apply button, re-check
        self.assertIn("expected (document)", self.js)
        self.assertIn("actual (library v", self.js)
        self.assertIn("confidence", self.js)
        self.assertIn("rationale", self.js)
        self.assertIn("apply-proposal", self.js)
        self.assertIn("Apply proposal to", self.js)
        self.assertIn("re-check passes", self.js)

    def test_confidence_rules_match_contract(self):
        # deterministic >= 0.9 applicable; nondeterministic <= 0.4 and
        # error <= 0.5 withheld
        self.assertIn("confidence: 0.95", self.js)
        self.assertIn("confidence: 0.35", self.js)
        self.assertIn("confidence: 0.30", self.js)
        self.assertIn("withheld: true", self.js)
        self.assertIn("withheld", self.js.lower())

    def test_error_and_nondeterministic_examples_present(self):
        self.assertIn("AttributeError", self.js)
        self.assertIn("must not silently rewrite", self.js)
        self.assertIn("nondeterministic", self.js.lower())
        self.assertIn("tip-of-day", self.js)
        self.assertIn("format-date", self.js)

    def test_version_toggle_v1_to_v2(self):
        self.assertIn("library v1", self.html)
        self.assertIn("library v2", self.js)
        self.assertIn("Code changed", self.html)


if __name__ == "__main__":
    unittest.main()
