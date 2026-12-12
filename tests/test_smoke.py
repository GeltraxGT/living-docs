import unittest

import livingdocs


class SmokeTest(unittest.TestCase):
    def test_package_imports(self):
        self.assertIsNotNone(livingdocs)


if __name__ == "__main__":
    unittest.main()
