import unittest
from unittest.mock import patch

from tools.overview import get_product_overview


class ProductOverviewTests(unittest.TestCase):
    def test_aggregates_safe_metrics_across_sources(self):
        catalog = {
            "status": "success",
            "source": "sales.xlsx",
            "data": [
                {"product_name": "Product", "child_asin": "CHILD-A", "msku": "A"},
                {"product_name": "Product", "child_asin": "CHILD-B", "msku": "B"},
            ],
        }
        sales = {
            "status": "success",
            "source": "sales.xlsx",
            "data": [
                {"今日销量": 2, "今日销售额": 30, "昨日销量": 1,
                 "昨日销售额": 10, "可售库存": 5},
                {"今日销量": 3, "今日销售额": 60, "昨日销量": 2,
                 "昨日销售额": 30, "可售库存": 7},
            ],
        }
        inventory = {
            "status": "success",
            "source": "inventory_value.xlsx",
            "data": [
                {"FBA库存": 4, "FBA总金额": 100, "海外总金额": 120},
                {"FBA库存": 6, "FBA总金额": 150, "海外总金额": 180},
            ],
        }
        forecast = {
            "status": "success",
            "source": "sales_data.xlsx",
            "data": [
                {"child_asin": "CHILD-A", "forecast": [
                    {"month": "2026-09", "forecast_quantity": 10},
                    {"month": "2026-10", "forecast_quantity": None},
                ]},
                {"child_asin": "CHILD-B", "forecast": [
                    {"month": "2026-09", "forecast_quantity": 20},
                    {"month": "2026-10", "forecast_quantity": 15},
                ]},
            ],
        }
        finance = {
            "status": "success",
            "source": "finance.db",
            "data": [
                {"report_month": "2026-06", "has_data": True,
                 "销售额$": 1000, "利润额$": 100, "利润率": 0.10,
                 "仓储费$": 20, "品类": "Bag"},
                {"report_month": "2026-07", "has_data": False},
            ],
        }

        with (
            patch("tools.overview.get_parent_children", return_value=catalog),
            patch("tools.overview.get_current_sales", return_value=sales),
            patch("tools.overview.get_inventory_value", return_value=inventory),
            patch("tools.overview.get_replenishment_forecast", return_value=forecast),
            patch("tools.overview.get_finance_history", return_value=finance),
        ):
            result = get_product_overview("parent-asin", forecast_months=2)

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["parent_asin"], "PARENT-ASIN")
        self.assertEqual(result["product"]["child_count"], 2)
        self.assertEqual(result["current_sales"]["summary"]["今日销量"], 5)
        self.assertEqual(result["current_sales"]["summary"]["今日销售额"], 90)
        self.assertEqual(result["current_sales"]["summary"]["今日加权单价"], 18)
        self.assertEqual(result["inventory_value"]["quantities"]["FBA库存"], 10)
        self.assertEqual(result["inventory_value"]["amounts"]["海外总金额"], 300)
        self.assertEqual(result["forecast"]["data"][0]["forecast_quantity"], 30)
        self.assertEqual(result["forecast"]["data"][1]["missing_products"], 1)
        self.assertEqual(result["latest_finance"]["report_month"], "2026-06")
        self.assertEqual(result["data_gaps"], [])

    def test_returns_partial_overview_with_explicit_gap(self):
        not_found = {"status": "not_found", "message": "没有数据"}
        sales = {
            "status": "success",
            "source": "sales.xlsx",
            "data": [{"今日销量": 1, "今日销售额": 20}],
        }
        with (
            patch("tools.overview.get_parent_children", return_value=not_found),
            patch("tools.overview.get_current_sales", return_value=sales),
            patch("tools.overview.get_inventory_value", return_value=not_found),
            patch("tools.overview.get_replenishment_forecast", return_value=not_found),
            patch("tools.overview.get_finance_history", return_value=not_found),
        ):
            result = get_product_overview("PARENT")

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["current_sales"]["summary"]["今日销量"], 1)
        self.assertEqual(len(result["data_gaps"]), 4)

    def test_forecast_uses_its_own_rows_independent_of_current_catalog(self):
        catalog = {
            "status": "success",
            "data": [
                {"product_name": "Product", "child_asin": "CURRENT-A", "msku": "A"},
            ],
        }
        forecast = {
            "status": "success",
            "data": [
                {
                    "child_asin": "CURRENT-A",
                    "forecast": [
                        {"month": "2026-09", "forecast_quantity": 10},
                    ],
                },
                {
                    "child_asin": "OLD-ZERO",
                    "forecast": [
                        {"month": "2026-09", "forecast_quantity": 0},
                    ],
                },
                {
                    "child_asin": "FUTURE-NONZERO",
                    "forecast": [
                        {"month": "2026-09", "forecast_quantity": 5},
                    ],
                },
            ],
        }
        success_empty = {"status": "success", "data": []}
        finance = {
            "status": "success",
            "data": [{"report_month": "2026-07", "has_data": True}],
        }

        with (
            patch("tools.overview.get_parent_children", return_value=catalog),
            patch("tools.overview.get_current_sales", return_value=success_empty),
            patch("tools.overview.get_inventory_value", return_value=success_empty),
            patch("tools.overview.get_replenishment_forecast", return_value=forecast),
            patch("tools.overview.get_finance_history", return_value=finance),
        ):
            result = get_product_overview("PARENT", forecast_months=1)

        self.assertEqual(result["product"]["child_count"], 1)
        self.assertEqual(result["forecast"]["matched_products"], 3)
        self.assertEqual(result["forecast"]["data"][0]["forecast_quantity"], 15)
        self.assertNotIn("scope_checks", result)
        self.assertNotIn("data_warnings", result)

    def test_not_found_when_all_business_sources_are_missing(self):
        not_found = {"status": "not_found", "message": "没有数据"}
        with (
            patch("tools.overview.get_parent_children", return_value=not_found),
            patch("tools.overview.get_current_sales", return_value=not_found),
            patch("tools.overview.get_inventory_value", return_value=not_found),
            patch("tools.overview.get_replenishment_forecast", return_value=not_found),
            patch("tools.overview.get_finance_history", return_value=not_found),
        ):
            result = get_product_overview("PARENT")

        self.assertEqual(result["status"], "not_found")
        self.assertEqual(len(result["data_gaps"]), 5)


if __name__ == "__main__":
    unittest.main()
