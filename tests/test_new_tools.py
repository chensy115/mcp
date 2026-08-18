import os
import tempfile
import unittest
from unittest.mock import patch

from openpyxl import Workbook

from tools.overview import compare_product_overviews
from tools.sales import get_sales_trend_ranking
from tools.system import get_data_quality_report


class ProductComparisonTests(unittest.TestCase):
    def test_compares_multiple_parent_overviews_without_children_payload(self):
        def overview(parent_asin, forecast_months):
            if parent_asin == "MISSING":
                return {"status": "not_found", "message": "没有数据"}
            return {
                "status": "success",
                "product": {
                    "product_names": [f"Product {parent_asin}"],
                    "child_count": 2,
                    "children": [{"child_asin": "CHILD"}],
                },
                "current_sales": {"matched_rows": 2},
                "inventory_value": {"matched_rows": 2},
                "forecast": {"returned_months": forecast_months},
                "latest_finance": {"report_month": "2026-07"},
                "data_gaps": [],
            }

        with patch("tools.overview.get_product_overview", side_effect=overview):
            result = compare_product_overviews(["parent-a", "missing"], 3)

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["requested_count"], 2)
        self.assertEqual(result["successful_count"], 1)
        self.assertEqual(result["data"][0]["parent_asin"], "PARENT-A")
        self.assertNotIn("children", result["data"][0]["product"])
        self.assertEqual(result["data"][1]["status"], "not_found")

    def test_rejects_duplicate_only_inputs(self):
        result = compare_product_overviews(["same", "SAME"], 6)
        self.assertEqual(result["status"], "error")


class SalesTrendRankingTests(unittest.TestCase):
    def test_ranks_parent_mom_and_yoy_change(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, "sales_data.xlsx")
            workbook = Workbook()
            worksheet = workbook.active
            worksheet.title = "data"
            worksheet.append(["品名", "父ASIN", "子ASIN", "25年7月", "26年6月", "26年7月", "26年8月"])
            worksheet.append(["A1", "PARENT-A", "CHILD-A1", 8, 10, 20, 99])
            worksheet.append(["A2", "PARENT-A", "CHILD-A2", 4, 5, 10, 99])
            worksheet.append(["B", "PARENT-B", "CHILD-B", 10, 20, 10, 99])
            workbook.save(path)
            workbook.close()

            with (
                patch("tools.sales.SALES_FILE", path),
                patch("tools.sales.SALES_SHEET", "data"),
                patch("tools.sales.current_business_month", return_value="2026-08"),
                patch("tools.sales.get_source_metadata", return_value={"source": "sales_data.xlsx"}),
            ):
                result_mom = get_sales_trend_ranking(
                    comparison="mom",
                    metric="change_amount",
                    order="desc",
                    limit=20,
                )
                result_yoy = get_sales_trend_ranking(
                    target_month="2026-07",
                    comparison="yoy",
                    metric="change_amount",
                    order="desc",
                    limit=20,
                )

        self.assertEqual(result_mom["status"], "success")
        self.assertEqual(result_mom["target_month"], "2026-07")
        self.assertEqual(result_mom["comparison_month"], "2026-06")
        self.assertEqual(result_mom["data"][0]["parent_asin"], "PARENT-A")
        self.assertEqual(result_mom["data"][0]["target_sales"], 30)
        self.assertEqual(result_mom["data"][0]["comparison_sales"], 15)
        self.assertEqual(result_mom["data"][0]["change_amount"], 15)
        self.assertEqual(result_mom["data"][1]["change_amount"], -10)

        self.assertEqual(result_yoy["status"], "success")
        self.assertEqual(result_yoy["comparison_month"], "2025-07")
        self.assertEqual(result_yoy["data"][0]["parent_asin"], "PARENT-A")
        self.assertEqual(result_yoy["data"][0]["comparison_sales"], 12)
        self.assertEqual(result_yoy["data"][0]["change_amount"], 18)


class DataQualityToolTests(unittest.TestCase):
    def test_reports_each_source_independently(self):
        excel_facts = {
            "status": "available",
            "row_count": 10,
            "missing_required_headers": [],
            "missing_value_rows": {"父ASIN": 0},
            "duplicate_child_asins": {"duplicate_value_count": 0},
            "duplicate_mskus": {"duplicate_value_count": 0},
            "duplicate_parent_child_pairs": {"duplicate_value_count": 0},
        }
        finance_facts = {
            "status": "available",
            "row_count": 20,
            "duplicate_report_parent_groups": 0,
            "missing_months": [],
        }
        with (
            patch("tools.system.os.path.exists", return_value=True),
            patch("tools.system.inspect_excel_quality", return_value=excel_facts),
            patch("tools.system.inspect_finance_quality", return_value=finance_facts),
            patch("tools.system.get_source_metadata", return_value={"source_timezone": "Asia/Shanghai"}),
        ):
            result = get_data_quality_report()

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["summary"]["total_sources"], 5)
        self.assertEqual(result["summary"]["available_sources"], 5)
        self.assertIn("独立检查", result["scope"])


if __name__ == "__main__":
    unittest.main()
