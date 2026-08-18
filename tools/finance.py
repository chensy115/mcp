import calendar
import os
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from core.contracts import (
    FinanceAggregation,
    FinanceRankingMetric,
    MonthText,
    NonEmptyText,
    OptionalText,
    RankingLimit,
    SortOrder,
    ToolResponse,
)
from core.metadata import get_source_metadata, utc_text_to_company_time
from core.parsers import (
    compare_filter_value,
    normalize_sales,
    parse_month_header,
    parse_sort_number,
    serialize_excel_value,
)
from core.schemas import (
    FINANCE_ADDITIVE_RANKING_FIELDS,
    FINANCE_FIELDS,
    FINANCE_RANKING_FIELDS,
    FINANCE_SINGLE_MONTH_RANKING_FIELDS,
    INVENTORY_VALUE_REQUIRED_HEADERS,
)
from core.server import mcp_tool
from core.validation import month_range_error
from repositories.finance_repo import (
    fetch_finance_history_rows,
    fetch_finance_ranking_rows,
    fetch_latest_finance_report,
)
from settings import (
    COMPANY_TIMEZONE,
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
def get_finance_history(
    parent_asin: NonEmptyText,
    start_month: MonthText = "",
    end_month: MonthText = ""
) -> ToolResponse:
    """
    查询公司内部 Amazon 父 ASIN 的历史财务数据。

    parent_asin 必须是父 ASIN。

    如果用户只提供产品名称、MSKU 或子 ASIN，
    应先调用 search_product 获取父 ASIN，再调用本工具。

    start_month 和 end_month 为可选参数，
    格式 YYYY-MM，例如 2025-01。

    返回公司财务数据库中的原始月度财务数据，包括：
    销售额、销量、利润额、利润率、退货率、广告、
    采购成本、物流成本、FBA费用、仓储费、资产收益率等。

    本工具只读取真实财务数据，不进行盈利能力判断、
    成本诊断或其他 AI 分析。
    """

    parent_asin = str(parent_asin or "").strip().upper()

    if not parent_asin:
        return {
            "status": "error",
            "message": "父 ASIN 不能为空"
        }

    validation_error = month_range_error(start_month, end_month)
    if validation_error:
        return {
            "status": "error",
            "message": validation_error
        }

    try:
        rows = fetch_finance_history_rows(
            FINANCE_DB_FILE,
            parent_asin,
            start_month,
            end_month,
        )

        if not rows:
            return {
                "status": "not_found",
                "parent_asin": parent_asin,
                "message": "财务数据库中没有符合月份范围的报表"
            }

        results = []

        for row in rows:

            item = {
                "report_month": row["report_month"],
                "has_data": row["row_no"] is not None,
                "source_filename": row["source_filename"],
                "uploaded_at": utc_text_to_company_time(
                    row["uploaded_at"]
                ),
                "has_overseas_storage_fee": bool(
                    row["has_overseas_storage_rent"]
                )
            }

            if row["row_no"] is not None:

                for display_name, column_name in FINANCE_FIELDS:
                    item[display_name] = row[column_name]

            results.append(item)

        matched_total = sum(
            1 for item in results
            if item["has_data"]
        )

        if matched_total == 0:
            return {
                "status": "not_found",
                "parent_asin": parent_asin,
                "message": "财务数据库中未找到该父 ASIN 的数据"
            }

        source_meta = get_source_metadata(FINANCE_DB_FILE)

        latest_report = results[-1] if results else None

        return {
            "status": "success",

            "source": source_meta["source"],
            "source_file_modified_at": source_meta["source_file_modified_at"],
            "source_timezone": source_meta["source_timezone"],

            "latest_report_month": (
                latest_report["report_month"]
                if latest_report
                else None
            ),

            "latest_report_uploaded_at": (
                latest_report["uploaded_at"]
                if latest_report
                else None
            ),

            "report_uploaded_at_timezone": COMPANY_TIMEZONE,

            "parent_asin": parent_asin,

            "start_month": (
                results[0]["report_month"]
                if results
                else None
            ),

            "end_month": (
                results[-1]["report_month"]
                if results
                else None
            ),

            "total_report_months": len(results),

            "matched_months": matched_total,

            "data": results
        }

    except sqlite3.OperationalError as exc:

        return {
            "status": "error",
            "message": (
                "无法以只读方式打开或查询 finance_profit.db："
                f"{type(exc).__name__}"
            )
        }

    except sqlite3.Error as exc:

        return {
            "status": "error",
            "message": (
                "读取财务数据库失败："
                f"{type(exc).__name__}"
            )
        }



@mcp_tool()
def get_finance_ranking(
    metric: FinanceRankingMetric,
    start_month: MonthText = "",
    end_month: MonthText = "",
    aggregation: FinanceAggregation = "auto",
    order: SortOrder = "desc",
    limit: RankingLimit = 20,
    category: OptionalText = "",
) -> ToolResponse:
    """对全部父 ASIN 的财务指标进行跨产品排名。

    金额和数量字段支持指定月份范围求和；比例、单价、单件费用和
    资产收益率只允许单月排名。aggregation="auto" 会自动采用安全口径。
    category 可选，用于按财务数据库中的品类做精确筛选。
    """

    metric = str(metric or "").strip()
    start_month = str(start_month or "").strip()
    end_month = str(end_month or "").strip()
    requested_aggregation = str(aggregation or "auto").strip().lower()
    order = str(order or "desc").strip().lower()
    category = str(category or "").strip()

    if metric not in FINANCE_RANKING_FIELDS:
        return {
            "status": "error",
            "message": f"不支持财务排行字段：{metric}",
            "allowed_metrics": sorted(FINANCE_RANKING_FIELDS),
        }

    validation_error = month_range_error(start_month, end_month)
    if validation_error:
        return {
            "status": "error",
            "message": validation_error,
        }

    if requested_aggregation not in {"auto", "sum", "single_month"}:
        return {
            "status": "error",
            "message": "aggregation 只能是 auto、sum 或 single_month",
        }

    if order not in {"asc", "desc"}:
        return {
            "status": "error",
            "message": "order 只能是 asc 或 desc",
        }

    try:
        limit = max(1, min(int(limit), 100))
    except (TypeError, ValueError):
        limit = 20

    is_additive = metric in FINANCE_ADDITIVE_RANKING_FIELDS
    if requested_aggregation == "auto":
        resolved_aggregation = "sum" if is_additive else "single_month"
    else:
        resolved_aggregation = requested_aggregation

    if resolved_aggregation == "sum" and not is_additive:
        return {
            "status": "error",
            "message": (
                f"{metric} 不能跨月求和；请使用 single_month，"
                "并指定一个报表月份"
            ),
            "single_month_only_metrics": sorted(
                FINANCE_SINGLE_MONTH_RANKING_FIELDS
            ),
        }

    try:
        if resolved_aggregation == "single_month":
            if start_month and end_month and start_month != end_month:
                return {
                    "status": "error",
                    "message": (
                        f"{metric} 只支持单月排行；start_month 和 "
                        "end_month 必须相同"
                    ),
                }

            ranking_month = start_month or end_month
            if not ranking_month:
                latest_report = fetch_latest_finance_report(FINANCE_DB_FILE)
                if latest_report is None:
                    return {
                        "status": "not_found",
                        "message": "财务数据库中没有可用于排行的报表",
                    }
                ranking_month = latest_report["report_month"]

            query_start_month = ranking_month
            query_end_month = ranking_month
        else:
            query_start_month = start_month
            query_end_month = end_month

        rows = fetch_finance_ranking_rows(
            FINANCE_DB_FILE,
            FINANCE_RANKING_FIELDS[metric],
            query_start_month,
            query_end_month,
            resolved_aggregation,
            order,
            limit,
            category,
        )

        if not rows:
            return {
                "status": "not_found",
                "metric": metric,
                "category": category or None,
                "message": "财务数据库中没有符合条件的排行数据",
            }

        data = []
        for position, row in enumerate(rows, start=1):
            data.append({
                "ranking_position": position,
                "parent_asin": row["parent_asin"],
                "product_name": row["product_name"],
                "category": row["category"],
                "metric_value": row["metric_value"],
                "months_count": row["months_count"],
                "start_month": row["start_month"],
                "end_month": row["end_month"],
            })

        source_meta = get_source_metadata(FINANCE_DB_FILE)
        return {
            "status": "success",
            **source_meta,
            "scope": "全部财务父ASIN的数据库端聚合与排名",
            "metric": metric,
            "aggregation": resolved_aggregation,
            "requested_aggregation": requested_aggregation,
            "aggregation_note": (
                "指定范围内的月度原始值求和"
                if resolved_aggregation == "sum"
                else "单个报表月份的原始值，不做跨月平均或求和"
            ),
            "order": order,
            "limit": limit,
            "category": category or None,
            "query_start_month": query_start_month or None,
            "query_end_month": query_end_month or None,
            "actual_start_month": min(item["start_month"] for item in data),
            "actual_end_month": max(item["end_month"] for item in data),
            "total_eligible_products": rows[0]["total_eligible_products"],
            "returned_rows": len(data),
            "data": data,
        }

    except sqlite3.OperationalError as exc:
        return {
            "status": "error",
            "message": (
                "无法以只读方式执行财务排行查询："
                f"{type(exc).__name__}"
            ),
        }
    except (sqlite3.Error, ValueError) as exc:
        return {
            "status": "error",
            "message": f"财务排行查询失败：{type(exc).__name__}",
        }
