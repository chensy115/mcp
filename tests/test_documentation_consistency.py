import unittest

from scripts.check_documentation_consistency import collect_issues


class DocumentationConsistencyTests(unittest.TestCase):
    def test_user_documentation_matches_registered_tools(self):
        self.assertEqual(collect_issues(), [])


if __name__ == "__main__":
    unittest.main()

