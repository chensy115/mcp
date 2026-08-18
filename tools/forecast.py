import calendar
import os
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from core.contracts import MonthText, NonEmptyText, ToolResponse
from core.metadata import get_source_metadata, utc_text_to_company_time
from core.parsers import (
    compare_filter_value,
    normalize_sales,
    parse_month_header,
    parse_sort_number,
    serialize_excel_value,
)
from core.schemas import FINANCE_FIELDS, INVENTORY_VALUE_REQUIRED_HEADERS
from core.server import mcp_tool
from core.validation import current_business_month, month_range_error
from repositories.sales_repo import load_sales_history_workbook
from settings import (
    CURRENT_SALES_FILE,
    CURRENT_SALES_SHEET,
    FINANCE_DB_FILE,
    INVENTORY_FILE,
    INVENTORY_SHEET,
    INVENTORY_VALUE_FILE,
    INVENTORY_VALUE_SHEET,
    SALES_FILE,
    SALES_SHEET,
)


@mcp_tool()
def get_replenishment_forecast(
    asin: NonEmptyText,
    start_month: MonthText = "",
    end_month: MonthText = ""
) -> ToolResponse:
    """
    查询指定父ASIN或子ASIN的未来月度销量/补货预测。

    数据来自 sales_data.xlsx 的 data 工作表。

    表结构：
    - 品名
    - 父ASIN
    - 子ASIN
    - 各月份数据

    当前数据月份及之前属于历史/当前销量，
    数据截止月份之后的月份视为未来预测月份。

    可以输入父ASIN或子ASIN。

    start_month 和 end_month 可选，
    格式为 YYYY-MM。

    父ASIN可能返回多个子ASIN记录，
    MCP不自动汇总，由AI根据分析需求决定是否聚合。
    """

    asin = str(asin or "").strip().upper()

    if not asin:
        return {
            "status": "error",
            "message": "asin 不能为空"
        }

    validation_error = month_range_error(start_month, end_month)
    if validation_error:
        return {
            "status": "error",
            "message": validation_error
        }

    workbook = None

    try:
        workbook = load_sales_history_workbook(SALES_FILE, SALES_SHEET)

        if SALES_SHEET not in workbook.sheetnames:
            return {
                "status": "error",
                "message": (
                    "sales_data.xlsx 中不存在 "
                    "data 工作表"
                )
            }

        worksheet = workbook[SALES_SHEET]

        header_values = next(
            worksheet.iter_rows(
                min_row=1,
                max_row=1,
                values_only=True
            ),
            ()
        )

        headers = [
            str(value).strip()
            if value is not None
            else ""
            for value in header_values
        ]

        required_headers = [
            "品名",
            "父ASIN",
            "子ASIN"
        ]

        missing = [
            field
            for field in required_headers
            if field not in headers
        ]

        if missing:
            return {
                "status": "error",
                "message": (
                    "sales_data.xlsx 缺少字段："
                    f"{missing[0]}"
                )
            }

        name_index = headers.index("品名")
        parent_index = headers.index("父ASIN")
        child_index = headers.index("子ASIN")

        # ----------------------
        # 找出所有月份列
        # ----------------------
        month_columns = []

        for index, header in enumerate(headers):
            month = parse_month_header(header)

            if month:
                month_columns.append(
                    (index, month)
                )

        if not month_columns:
            return {
                "status": "error",
                "message": (
                    "sales_data.xlsx 未识别到月份列"
                )
            }

        # 文件修改时间只表示新鲜度；预测分界使用公司时区当前月份。
        source_meta = get_source_metadata(
            SALES_FILE
        )
        data_as_of_month = current_business_month()

        # 当前未完整月份及以后均属于预测。
        forecast_columns = [
            (index, month)
            for index, month in month_columns
            if month >= data_as_of_month
        ]

        if start_month:
            forecast_columns = [
                (index, month)
                for index, month
                in forecast_columns
                if month >= start_month
            ]

        if end_month:
            forecast_columns = [
                (index, month)
                for index, month
                in forecast_columns
                if month <= end_month
            ]

        if not forecast_columns:
            return {
                "status": "not_found",
                "message": (
                    "指定范围内没有未来预测月份"
                ),
                "data_as_of_month": (
                    data_as_of_month
                )
            }

        results = []

        # ----------------------
        # 查询父/子ASIN
        # ----------------------
        for row in worksheet.iter_rows(
            min_row=2,
            values_only=True
        ):
            if not row:
                continue

            def get_text(index):
                if (
                    index >= len(row)
                    or row[index] is None
                ):
                    return ""

                return str(
                    row[index]
                ).strip()

            product_name = get_text(
                name_index
            )

            parent_asin = get_text(
                parent_index
            ).upper()

            child_asin = get_text(
                child_index
            ).upper()

            if (
                asin != parent_asin
                and asin != child_asin
            ):
                continue

            forecast_data = []

            for index, month in forecast_columns:
                value = (
                    row[index]
                    if index < len(row)
                    else None
                )

                forecast_value = normalize_sales(value)

                forecast_data.append({
                    "month": month,
                    "forecast_quantity": (
                        forecast_value
                    )
                })

            results.append({
                "product_name": product_name,
                "parent_asin": parent_asin,
                "child_asin": child_asin,
                "forecast": forecast_data
            })

        if not results:
            return {
                "status": "not_found",
                "message": (
                    f"没有找到 ASIN：{asin}"
                )
            }

        return {
            "status": "success",

            **source_meta,

            "scope": (
                "sales_data.xlsx 中数据截止月份之后的"
                "产品月度预测数据"
            ),

            "query_asin": asin,

            "data_as_of_month": (
                data_as_of_month
            ),

            "forecast_start_month": (
                forecast_columns[0][1]
            ),

            "forecast_end_month": (
                forecast_columns[-1][1]
            ),

            "matched_products": len(results),

            "data": results
        }

    except FileNotFoundError:
        return {
            "status": "error",
            "message": (
                "找不到 /storage/sales_data.xlsx"
            )
        }

    except PermissionError:
        return {
            "status": "error",
            "message": (
                "MCP 没有 sales_data.xlsx "
                "的读取权限"
            )
        }

    except Exception as exc:
        return {
            "status": "error",
            "message": (
                "查询未来预测失败："
                f"{type(exc).__name__}"
            )
        }

    finally:
        if workbook is not None:
            workbook.close()
