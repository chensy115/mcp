import unittest

from core.parsers import normalize_sales, parse_month_header, parse_sort_number


class ParserTests(unittest.TestCase):
    def test_parse_month_header(self):
        self.assertEqual(parse_month_header("22年1月"), "2022-01")
        self.assertEqual(parse_month_header("2024年12月"), "2024-12")
        self.assertIsNone(parse_month_header("2024-12"))

    def test_normalize_sales(self):
        self.assertEqual(normalize_sales("1,234"), 1234)
        self.assertEqual(normalize_sales("12.5"), 12.5)
        self.assertEqual(normalize_sales(None), 0)

    def test_parse_sort_number(self):
        self.assertEqual(parse_sort_number("$1,234.50"), 1234.5)
        self.assertEqual(parse_sort_number("(12.5)"), -12.5)
        self.assertIsNone(parse_sort_number("N/A"))


if __name__ == "__main__":
    unittest.main()
