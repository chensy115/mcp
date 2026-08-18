import os
import sqlite3
import tempfile
import unittest

from openpyxl import Workbook

from repositories.quality_repo import inspect_excel_quality, inspect_finance_quality


class ExcelQualityRepositoryTests(unittest.TestCase):
    def test_reports_blank_duplicates_and_missing_month(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, "sales_data.xlsx")
            workbook = Workbook()
            worksheet = workbook.active
            worksheet.title = "data"
            worksheet.append(["品名", "父ASIN", "子ASIN", "26年1月", "26年3月"])
            worksheet.append(["A", "PARENT-A", "CHILD-A", 1, 3])
            worksheet.append(["A duplicate", "PARENT-A", "CHILD-A", 2, 4])
            worksheet.append(["Blank parent", "", "CHILD-B", 5, 6])
            workbook.save(path)
            workbook.close()

            result = inspect_excel_quality(
                path,
                "data",
                ("品名", "父ASIN", "子ASIN"),
                ("品名", "父ASIN", "子ASIN"),
                True,
            )

        self.assertEqual(result["status"], "available")
        self.assertEqual(result["row_count"], 3)
        self.assertEqual(result["missing_value_rows"]["父ASIN"], 1)
        self.assertEqual(result["duplicate_child_asins"]["duplicate_value_count"], 1)
        self.assertEqual(result["month_columns"]["missing_months"], ["2026-02"])


class FinanceQualityRepositoryTests(unittest.TestCase):
    def test_reports_month_gap_and_duplicate_report_parent(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, "finance.db")
            connection = sqlite3.connect(path)
            connection.executescript(
                """
                CREATE TABLE finance_reports (
                    id INTEGER PRIMARY KEY,
                    report_month TEXT,
                    uploaded_at TEXT,
                    source_filename TEXT
                );
                CREATE TABLE finance_report_rows (
                    report_id INTEGER,
                    parent_asin TEXT,
                    product_name TEXT
                );
                INSERT INTO finance_reports VALUES
                    (1, '2026-01', '2026-02-01 00:00:00', 'jan.xlsx'),
                    (2, '2026-03', '2026-04-01 00:00:00', 'mar.xlsx');
                INSERT INTO finance_report_rows VALUES
                    (1, 'PARENT-A', 'Product A'),
                    (1, 'PARENT-A', 'Product A duplicate'),
                    (2, 'PARENT-B', 'Product B');
                """
            )
            connection.commit()
            connection.close()

            result = inspect_finance_quality(path)

        self.assertEqual(result["status"], "available")
        self.assertEqual(result["missing_months"], ["2026-02"])
        self.assertEqual(result["duplicate_report_parent_groups"], 1)
        self.assertEqual(result["extra_duplicate_report_parent_rows"], 1)


if __name__ == "__main__":
    unittest.main()
