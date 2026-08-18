import unittest
from unittest.mock import patch

from tools.finance import get_finance_history


class ToolBehaviorTests(unittest.TestCase):
    def test_finance_unknown_parent_is_not_found(self):
        report_without_match = {
            "report_month": "2026-07",
            "row_no": None,
            "source_filename": "finance.xlsx",
            "uploaded_at": None,
            "has_overseas_storage_rent": 1,
        }
        with patch(
            "tools.finance.fetch_finance_history_rows",
            return_value=[report_without_match],
        ):
            result = get_finance_history("B000UNKNOWN")

        self.assertEqual(result["status"], "not_found")


if __name__ == "__main__":
    unittest.main()
