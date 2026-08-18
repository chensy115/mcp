import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from repositories.finance_repo import fetch_finance_ranking_rows
from tools.finance import get_finance_ranking


def create_finance_database(path: Path) -> None:
    connection = sqlite3.connect(path)
    try:
        connection.executescript(
            """
            CREATE TABLE finance_reports (
                id INTEGER PRIMARY KEY,
                report_month TEXT NOT NULL,
                source_filename TEXT,
                uploaded_at TEXT
            );
            CREATE TABLE finance_report_rows (
                report_id INTEGER NOT NULL,
                parent_asin TEXT NOT NULL,
                row_no INTEGER,
                product_name TEXT,
                category TEXT,
                storage_fee REAL,
                profit_margin REAL
            );
            INSERT INTO finance_reports
                (id, report_month, source_filename, uploaded_at)
            VALUES
                (1, '2026-01', 'jan.xlsx', NULL),
                (2, '2026-02', 'feb.xlsx', NULL);
            INSERT INTO finance_report_rows
                (report_id, parent_asin, row_no, product_name, category,
                 storage_fee, profit_margin)
            VALUES
                (1, 'PARENT-A', 2, 'Product A old', 'Bag', 10, 0.10),
                (2, 'PARENT-A', 2, 'Product A', 'Bag', 20, 0.20),
                (1, 'PARENT-B', 3, 'Product B', 'Case', 12, 0.15),
                (2, 'PARENT-B', 3, 'Product B', 'Case', 25, 0.30);
            """
        )
        connection.commit()
    finally:
        connection.close()


class FinanceRankingRepositoryTests(unittest.TestCase):
    def test_sum_ranking_is_done_in_database(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "finance.db"
            create_finance_database(path)

            rows = fetch_finance_ranking_rows(
                str(path),
                "storage_fee",
                "2026-01",
                "2026-02",
                "sum",
                "desc",
                20,
            )

            self.assertEqual([row["parent_asin"] for row in rows], [
                "PARENT-B",
                "PARENT-A",
            ])
            self.assertEqual(rows[0]["metric_value"], 37)
            self.assertEqual(rows[0]["months_count"], 2)
            self.assertEqual(rows[0]["total_eligible_products"], 2)
            self.assertEqual(rows[1]["product_name"], "Product A")

    def test_single_month_and_category_filter(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "finance.db"
            create_finance_database(path)

            rows = fetch_finance_ranking_rows(
                str(path),
                "profit_margin",
                "2026-02",
                "2026-02",
                "single_month",
                "desc",
                20,
                "Bag",
            )

            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["parent_asin"], "PARENT-A")
            self.assertEqual(rows[0]["metric_value"], 0.20)
            self.assertEqual(rows[0]["start_month"], "2026-02")


class FinanceRankingToolTests(unittest.TestCase):
    def test_auto_uses_single_month_for_ratio(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "finance.db"
            create_finance_database(path)
            metadata = {
                "source": "finance.db",
                "source_file_modified_at": "2026-08-17 12:00:00",
                "source_timezone": "Asia/Shanghai",
                "data_as_of_date": "2026-08-17",
                "source_age_days": 0,
            }
            with (
                patch("tools.finance.FINANCE_DB_FILE", str(path)),
                patch("tools.finance.get_source_metadata", return_value=metadata),
            ):
                result = get_finance_ranking(
                    "利润率",
                    start_month="2026-02",
                    end_month="2026-02",
                )

            self.assertEqual(result["status"], "success")
            self.assertEqual(result["aggregation"], "single_month")
            self.assertEqual(result["data"][0]["parent_asin"], "PARENT-B")

    def test_auto_ratio_without_month_uses_latest_report(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "finance.db"
            create_finance_database(path)
            metadata = {
                "source": "finance.db",
                "source_file_modified_at": "2026-08-17 12:00:00",
                "source_timezone": "Asia/Shanghai",
                "data_as_of_date": "2026-08-17",
                "source_age_days": 0,
            }
            with (
                patch("tools.finance.FINANCE_DB_FILE", str(path)),
                patch("tools.finance.get_source_metadata", return_value=metadata),
            ):
                result = get_finance_ranking("利润率")

            self.assertEqual(result["status"], "success")
            self.assertEqual(result["query_start_month"], "2026-02")
            self.assertEqual(result["query_end_month"], "2026-02")
            self.assertEqual(result["data"][0]["parent_asin"], "PARENT-B")

    def test_auto_additive_metric_sums_requested_range(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "finance.db"
            create_finance_database(path)
            metadata = {
                "source": "finance.db",
                "source_file_modified_at": "2026-08-17 12:00:00",
                "source_timezone": "Asia/Shanghai",
                "data_as_of_date": "2026-08-17",
                "source_age_days": 0,
            }
            with (
                patch("tools.finance.FINANCE_DB_FILE", str(path)),
                patch("tools.finance.get_source_metadata", return_value=metadata),
            ):
                result = get_finance_ranking(
                    "仓储费$",
                    start_month="2026-01",
                    end_month="2026-02",
                )

            self.assertEqual(result["status"], "success")
            self.assertEqual(result["aggregation"], "sum")
            self.assertEqual(result["data"][0]["metric_value"], 37)

    def test_ratio_rejects_multi_month_sum(self):
        result = get_finance_ranking(
            "利润率",
            start_month="2026-01",
            end_month="2026-02",
            aggregation="sum",
        )

        self.assertEqual(result["status"], "error")
        self.assertIn("不能跨月求和", result["message"])


if __name__ == "__main__":
    unittest.main()
