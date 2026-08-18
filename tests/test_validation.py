import unittest

from core.parsers import normalize_sales
from core.validation import month_range_error


class ValidationTests(unittest.TestCase):
    def test_month_range_rejects_impossible_months(self):
        self.assertIsNotNone(month_range_error("2026-13", ""))
        self.assertIsNotNone(month_range_error("2026-00", ""))
        self.assertIsNotNone(month_range_error("2026-12", "2026-01"))

    def test_month_range_accepts_valid_months(self):
        self.assertIsNone(month_range_error("2026-01", "2026-12"))
        self.assertIsNone(month_range_error("", ""))

    def test_malformed_sales_is_unknown_not_zero(self):
        self.assertIsNone(normalize_sales("broken"))
        self.assertEqual(normalize_sales("0"), 0)


if __name__ == "__main__":
    unittest.main()
