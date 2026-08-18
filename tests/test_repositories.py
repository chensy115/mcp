import sqlite3
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from core.schemas import FINANCE_FIELDS
from repositories.excel_repo import load_workbook_snapshot
from repositories.finance_repo import (
    fetch_finance_history_rows,
    fetch_latest_finance_report,
)


class ExcelRepositoryTests(unittest.TestCase):
    def test_snapshot_preserves_iter_rows_contract_used_by_tools(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.xlsx"
            workbook = Workbook()
            worksheet = workbook.active
            worksheet.title = "Sheet1"
            worksheet.append(["父ASIN", "子ASIN"])
            worksheet.append(["PARENT", "CHILD"])
            workbook.save(path)
            workbook.close()

            snapshot = load_workbook_snapshot(str(path), "Sheet1")
            self.assertIn("Sheet1", snapshot.sheetnames)
            sheet = snapshot["Sheet1"]
            self.assertEqual(
                next(
                    sheet.iter_rows(
                        min_row=1,
                        max_row=1,
                        values_only=True,
                    )
                ),
                ("父ASIN", "子ASIN"),
            )
            self.assertEqual(
                list(sheet.iter_rows(min_row=2, values_only=True)),
                [("PARENT", "CHILD")],
            )
            snapshot.close()


class FinanceRepositoryTests(unittest.TestCase):
    def test_readonly_finance_queries_return_raw_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "finance.db"
            connection = sqlite3.connect(path)
            try:
                connection.execute(
                    """
                    CREATE TABLE finance_reports (
                        id INTEGER PRIMARY KEY,
                        report_month TEXT,
                        source_filename TEXT,
                        uploaded_at TEXT,
                        uploaded_by TEXT,
                        has_overseas_storage_rent INTEGER
                    )
                    """
                )
                detail_columns = ", ".join(
                    f"{column_name} REAL"
                    for _, column_name in FINANCE_FIELDS
                    if column_name != "parent_asin"
                )
                connection.execute(
                    f"""
                    CREATE TABLE finance_report_rows (
                        report_id INTEGER,
                        parent_asin TEXT,
                        row_no INTEGER,
                        {detail_columns}
                    )
                    """
                )
                connection.execute(
                    """
                    INSERT INTO finance_reports (
                        id, report_month, source_filename, uploaded_at,
                        uploaded_by, has_overseas_storage_rent
                    ) VALUES (1, '2026-07', 'finance.xlsx',
                              '2026-08-01 00:00:00', 'tester', 1)
                    """
                )
                connection.execute(
                    """
                    INSERT INTO finance_report_rows (
                        report_id, parent_asin, row_no
                    ) VALUES (1, 'B000TEST00', 2)
                    """
                )
                connection.commit()
            finally:
                connection.close()

            rows = fetch_finance_history_rows(
                str(path), "B000TEST00", "2026-01", "2026-12"
            )
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["report_month"], "2026-07")
            self.assertEqual(rows[0]["row_no"], 2)

            latest = fetch_latest_finance_report(str(path))
            self.assertIsNotNone(latest)
            self.assertEqual(latest["report_month"], "2026-07")


if __name__ == "__main__":
    unittest.main()
