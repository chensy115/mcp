import calendar
import os
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from core.contracts import (
    MonthText,
    NonEmptyText,
    RankingLimit,
    SalesRankingMetric,
    SalesTrendComparison,
    SalesTrendMetric,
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
from core.schemas import FINANCE_FIELDS, INVENTORY_VALUE_REQUIRED_HEADERS
from core.server import mcp_tool
from core.validation import current_business_month, month_range_error
from repositories.sales_repo import (
    load_current_sales_workbook,
    load_sales_history_workbook,
)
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
def get_sales_history(
    asin: NonEmptyText,
    start_month: MonthText = "",
    end_month: MonthText = ""
) -> ToolResponse:
    """
    查询公司内部 Amazon 产品的月销量数据。

    可以输入父 ASIN 或子 ASIN。

    start_month 和 end_month 为可选参数，
    格式为 YYYY-MM，例如 2024-01。

    sales_data.xlsx 的数据规则：
    - 截至上一个完整月份的数据为实际销量 actual
    - 当前月份及之后的数据为预测销量 forecast

    本工具只负责区分并返回原始数据，
    不进行趋势判断、同比、环比或预测合理性分析。
    """

    asin = str(asin or "").strip().upper()

    if not asin:
        return {
            "status": "error",
            "message": "ASIN 不能为空"
        }

    validation_error = month_range_error(start_month, end_month)
    if validation_error:
        return {
            "status": "error",
            "message": validation_error
        }

    workbook = None

    try:
        source_meta = get_source_metadata(SALES_FILE)

        # 业务月份必须来自公司时区的当前日期，文件修改时间只表示
        # 文件新鲜度，不能决定一列数据属于实际还是预测。
        forecast_from_month = current_business_month()
        as_of_dt = datetime.strptime(
            f"{forecast_from_month}-01",
            "%Y-%m-%d"
        )

        # 上一个完整月份及以前属于实际数据
        previous_month_dt = (
            as_of_dt.replace(day=1)
            - timedelta(days=1)
        )

        actual_through_month = previous_month_dt.strftime(
            "%Y-%m"
        )

        workbook = load_sales_history_workbook(SALES_FILE, SALES_SHEET)

        if SALES_SHEET not in workbook.sheetnames:
            return {
                "status": "error",
                "message": "sales_data.xlsx 中不存在 data 工作表"
            }

        worksheet = workbook[SALES_SHEET]

        headers = next(
            worksheet.iter_rows(
                min_row=1,
                max_row=1,
                values_only=True
            ),
            ()
        )

        headers = [
            str(value).strip() if value is not None else ""
            for value in headers
        ]

        if headers[:3] != ["品名", "父ASIN", "子ASIN"]:
            return {
                "status": "error",
                "message": "Excel 前三列必须为：品名、父ASIN、子ASIN"
            }

        month_columns = []

        for index, header in enumerate(headers):
            month = parse_month_header(header)

            if not month:
                continue

            if start_month and month < start_month:
                continue

            if end_month and month > end_month:
                continue

            month_columns.append((index, month))

        results = []

        for row in worksheet.iter_rows(
            min_row=2,
            values_only=True
        ):
            if not row:
                continue

            product_name = (
                str(row[0]).strip()
                if len(row) > 0 and row[0] is not None
                else ""
            )

            parent_asin = (
                str(row[1]).strip().upper()
                if len(row) > 1 and row[1] is not None
                else ""
            )

            child_asin = (
                str(row[2]).strip().upper()
                if len(row) > 2 and row[2] is not None
                else ""
            )

            if asin != parent_asin and asin != child_asin:
                continue

            actual_sales = {}
            forecast_sales = {}

            for column_index, month in month_columns:
                value = (
                    row[column_index]
                    if column_index < len(row)
                    else None
                )

                normalized_value = normalize_sales(value)

                if month < forecast_from_month:
                    actual_sales[month] = normalized_value
                else:
                    forecast_sales[month] = normalized_value

            results.append({
                "product_name": product_name,
                "parent_asin": parent_asin,
                "child_asin": child_asin,

                "actual_sales": actual_sales,
                "forecast_sales": forecast_sales
            })

        if not results:
            return {
                "status": "not_found",
                "asin": asin,
                "message": "公司历史销量数据中未找到该 ASIN"
            }

        contains_actual = any(
            bool(item.get("actual_sales"))
            for item in results
        )

        contains_forecast = any(
            bool(item.get("forecast_sales"))
            for item in results
        )

        return {
            "status": "success",

            **source_meta,

            "actual_through_month": actual_through_month,
            "forecast_from_month": forecast_from_month,

            "contains_actual": contains_actual,
            "contains_forecast": contains_forecast,

            "data_semantics": {
                "actual": (
                    "actual_through_month 及以前为已发生的实际销量"
                ),
                "forecast": (
                    "forecast_from_month 及以后为预测销量，"
                    "不得作为已实现销售事实使用"
                )
            },

            "query_asin": asin,
            "matched_rows": len(results),
            "data": results
        }

    except FileNotFoundError:
        return {
            "status": "error",
            "message": "找不到 /storage/sales_data.xlsx"
        }

    except PermissionError:
        return {
            "status": "error",
            "message": "MCP 没有 sales_data.xlsx 的读取权限"
        }

    except Exception as exc:
        return {
            "status": "error",
            "message": f"读取历史销量失败：{type(exc).__name__}"
        }

    finally:
        if workbook is not None:
            workbook.close()


@mcp_tool()
def get_current_sales(asin: NonEmptyText) -> ToolResponse:
    """
    查询公司内部 Amazon 产品当前销售数据。

    可以输入父 ASIN 或子 ASIN，不区分大小写。

    数据来自公司 sales.xlsx。
    本工具只返回原始业务数据，不进行趋势判断、
    销售分析或其他 AI 推理。
    """

    asin = str(asin or "").strip().upper()

    if not asin:
        return {
            "status": "error",
            "message": "ASIN 不能为空"
        }

    workbook = None

    try:
        workbook = load_current_sales_workbook(CURRENT_SALES_FILE, CURRENT_SALES_SHEET)

        if CURRENT_SALES_SHEET not in workbook.sheetnames:
            return {
                "status": "error",
                "message": f"sales.xlsx 中不存在 {CURRENT_SALES_SHEET} 工作表"
            }

        worksheet = workbook[CURRENT_SALES_SHEET]

        header_values = next(
            worksheet.iter_rows(
                min_row=1,
                max_row=1,
                values_only=True
            ),
            ()
        )

        headers = [
            str(value).strip() if value is not None else ""
            for value in header_values
        ]

        if "父ASIN" not in headers or "子ASIN" not in headers:
            return {
                "status": "error",
                "message": "sales.xlsx 缺少父ASIN或子ASIN字段"
            }

        parent_index = headers.index("父ASIN")
        child_index = headers.index("子ASIN")

        results = []

        for row in worksheet.iter_rows(
            min_row=2,
            values_only=True
        ):
            if not row:
                continue

            parent_asin = (
                str(row[parent_index]).strip().upper()
                if parent_index < len(row)
                and row[parent_index] is not None
                else ""
            )

            child_asin = (
                str(row[child_index]).strip().upper()
                if child_index < len(row)
                and row[child_index] is not None
                else ""
            )

            if asin != parent_asin and asin != child_asin:
                continue

            fields = {}

            for index, header in enumerate(headers):
                if not header:
                    continue

                value = (
                    row[index]
                    if index < len(row)
                    else None
                )

                fields[header] = serialize_excel_value(value)

            results.append(fields)

        if not results:
            return {
                "status": "not_found",
                "asin": asin,
                "message": "当前销售数据中未找到该 ASIN"
            }

        return {
            "status": "success",

            **get_source_metadata(CURRENT_SALES_FILE),

            "query_asin": asin,
            "matched_rows": len(results),
            "data": results
        }

    except FileNotFoundError:
        return {
            "status": "error",
            "message": "找不到 /storage/sales.xlsx"
        }

    except PermissionError:
        return {
            "status": "error",
            "message": "MCP 没有 sales.xlsx 的读取权限"
        }

    except Exception as exc:
        return {
            "status": "error",
            "message": f"读取当前销售数据失败：{type(exc).__name__}"
        }

    finally:
        if workbook is not None:
            workbook.close()


@mcp_tool()
def get_sales_ranking(
    metric: SalesRankingMetric = "今日销量",
    order: SortOrder = "desc",
    limit: RankingLimit = 20
) -> ToolResponse:
    """
    对公司当前 Amazon 子 ASIN / MSKU 销售数据进行排序。

    可用于查询：
    - 今日销量最高或最低的产品
    - 今日销售额最高或最低的产品
    - 昨日销量
    - 昨日销售额
    - 上周同日销量
    - 可售库存
    - 可售天数
    - 大类排名
    - 小类排名
    - 目标销量
    - 今日/昨日单价
    - 环比昨日

    metric 为需要排序的字段。
    order:
    - desc = 从大到小
    - asc = 从小到大

    注意：
    本工具按 sales.xlsx 中的子 ASIN / MSKU 行进行排名，
    不进行父 ASIN 聚合，也不进行经营风险判断。
    """

    metric = str(metric or "").strip()
    order = str(order or "").strip().lower()

    allowed_metrics = [
        "目标销量",
        "今日销量",
        "环比昨日",
        "今日销售额",
        "今日单价",
        "昨日销量",
        "昨日销售额",
        "昨日单价",
        "上周同日销量",
        "可售库存",
        "可售天数",
        "大类排名",
        "小类排名",
    ]

    if metric not in allowed_metrics:
        return {
            "status": "error",
            "message": "不支持该排序字段",
            "allowed_metrics": allowed_metrics
        }

    if order not in ("asc", "desc"):
        return {
            "status": "error",
            "message": "order 只能是 asc 或 desc"
        }

    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 20

    limit = max(1, min(limit, 100))

    workbook = None

    try:
        workbook = load_current_sales_workbook(CURRENT_SALES_FILE, CURRENT_SALES_SHEET)

        if CURRENT_SALES_SHEET not in workbook.sheetnames:
            return {
                "status": "error",
                "message": (
                    f"sales.xlsx 中不存在 "
                    f"{CURRENT_SALES_SHEET} 工作表"
                )
            }

        worksheet = workbook[CURRENT_SALES_SHEET]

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
            "产品名称",
            "父ASIN",
            "子ASIN",
            "MSKU",
            metric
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
                    f"sales.xlsx 缺少字段："
                    f"{missing[0]}"
                )
            }

        indexes = {
            header: index
            for index, header in enumerate(headers)
            if header
        }

        context_fields = [
            "产品名称",
            "父ASIN",
            "子ASIN",
            "MSKU",
            "目标销量",
            "今日销量",
            "环比昨日",
            "今日销售额",
            "昨日销量",
            "上周同日销量",
            "可售库存",
            "可售天数",
            "大类排名",
            "小类排名",
        ]

        records = []

        for row in worksheet.iter_rows(
            min_row=2,
            values_only=True
        ):
            if not row:
                continue

            metric_index = indexes[metric]

            metric_value = (
                row[metric_index]
                if metric_index < len(row)
                else None
            )

            sort_value = parse_sort_number(
                metric_value
            )

            # 排序字段为空或无法识别为数字时跳过
            if sort_value is None:
                continue

            item = {
                "_sort_value": sort_value
            }

            for field in context_fields:
                if field not in indexes:
                    continue

                index = indexes[field]

                value = (
                    row[index]
                    if index < len(row)
                    else None
                )

                item[field] = serialize_excel_value(
                    value
                )

            records.append(item)

        reverse = order == "desc"

        records.sort(
            key=lambda item: item["_sort_value"],
            reverse=reverse
        )

        total_eligible_rows = len(records)

        records = records[:limit]

        for position, item in enumerate(
            records,
            start=1
        ):
            item.pop("_sort_value", None)
            item["ranking_position"] = position

        source_meta = get_source_metadata(
            CURRENT_SALES_FILE
        )

        result = {
            "status": "success",

            **source_meta,

            "scope": (
                "sales.xlsx 当前子ASIN/MSKU行级排名，"
                "未进行父ASIN聚合"
            ),

            "metric": metric,
            "order": order,
            "limit": limit,

            "total_eligible_rows": (
                total_eligible_rows
            ),

            "returned_rows": len(records),

            "data": records
        }

        if metric in (
            "大类排名",
            "小类排名"
        ):
            result["metric_note"] = (
                "Amazon 类目排名数值越小通常代表排名越靠前，"
                "查询最佳排名时建议 order=asc"
            )

        return result

    except FileNotFoundError:
        return {
            "status": "error",
            "message": "找不到 /storage/sales.xlsx"
        }

    except PermissionError:
        return {
            "status": "error",
            "message": (
                "MCP 没有 sales.xlsx 的读取权限"
            )
        }

    except Exception as exc:
        return {
            "status": "error",
            "message": (
                "销售排名查询失败："
                f"{type(exc).__name__}"
            )
        }

    finally:
        if workbook is not None:
            workbook.close()


def _shift_month(month: str, delta: int) -> str:
    parsed = datetime.strptime(month, "%Y-%m")
    absolute = parsed.year * 12 + parsed.month - 1 + delta
    return f"{absolute // 12:04d}-{absolute % 12 + 1:02d}"


@mcp_tool()
def get_sales_trend_ranking(
    target_month: MonthText = "",
    comparison: SalesTrendComparison = "mom",
    metric: SalesTrendMetric = "change_amount",
    order: SortOrder = "desc",
    limit: RankingLimit = 20,
) -> ToolResponse:
    """按父 ASIN 排名已结束月份的销量变化。

    comparison="mom" 比较上一个月，comparison="yoy" 比较上年同月。
    target_month 留空时自动使用 sales_data.xlsx 中最新的已结束月份。
    只计算销量变化，不判断增长或下降是好是坏。
    """

    workbook = None
    try:
        business_month = current_business_month()
        workbook = load_sales_history_workbook(SALES_FILE, SALES_SHEET)
        if SALES_SHEET not in workbook.sheetnames:
            return {
                "status": "error",
                "message": f"sales_data.xlsx 中不存在 {SALES_SHEET} 工作表",
            }

        worksheet = workbook[SALES_SHEET]
        header_values = next(
            worksheet.iter_rows(min_row=1, max_row=1, values_only=True),
            (),
        )
        headers = [str(value).strip() if value is not None else "" for value in header_values]
        required_headers = ("品名", "父ASIN", "子ASIN")
        missing = [header for header in required_headers if header not in headers]
        if missing:
            return {
                "status": "error",
                "message": f"sales_data.xlsx 缺少字段：{missing[0]}",
            }

        month_indexes = {}
        for index, value in enumerate(header_values):
            month = parse_month_header(value)
            if month and month not in month_indexes:
                month_indexes[month] = index
        actual_months = sorted(month for month in month_indexes if month < business_month)
        if not actual_months:
            return {
                "status": "not_found",
                "message": "sales_data.xlsx 中没有已结束月份的销量数据",
            }

        selected_month = target_month or actual_months[-1]
        if selected_month >= business_month:
            return {
                "status": "error",
                "message": "趋势排行只支持已结束月份，不能使用当前或未来月份",
            }
        if selected_month not in month_indexes:
            return {
                "status": "not_found",
                "message": f"sales_data.xlsx 中没有月份：{selected_month}",
            }

        delta = -1 if comparison == "mom" else -12
        comparison_month = _shift_month(selected_month, delta)
        if comparison_month not in month_indexes:
            return {
                "status": "not_found",
                "message": f"sales_data.xlsx 中没有对比月份：{comparison_month}",
            }

        name_index = headers.index("品名")
        parent_index = headers.index("父ASIN")
        target_index = month_indexes[selected_month]
        comparison_index = month_indexes[comparison_month]
        aggregated = {}
        invalid_cells = 0
        skipped_blank_parent_rows = 0

        for row in worksheet.iter_rows(min_row=2, values_only=True):
            if not row:
                continue
            parent_asin = (
                str(row[parent_index] or "").strip().upper()
                if parent_index < len(row)
                else ""
            )
            if not parent_asin:
                skipped_blank_parent_rows += 1
                continue
            product_name = (
                str(row[name_index] or "").strip()
                if name_index < len(row)
                else ""
            )
            target_value = normalize_sales(
                row[target_index] if target_index < len(row) else None
            )
            comparison_value = normalize_sales(
                row[comparison_index] if comparison_index < len(row) else None
            )
            if target_value is None:
                invalid_cells += 1
            if comparison_value is None:
                invalid_cells += 1

            item = aggregated.setdefault(parent_asin, {
                "parent_asin": parent_asin,
                "product_names": set(),
                "target_sales": 0.0,
                "comparison_sales": 0.0,
                "matched_rows": 0,
                "valid_target_rows": 0,
                "valid_comparison_rows": 0,
            })
            if product_name:
                item["product_names"].add(product_name)
            item["matched_rows"] += 1
            if target_value is not None:
                item["target_sales"] += target_value
                item["valid_target_rows"] += 1
            if comparison_value is not None:
                item["comparison_sales"] += comparison_value
                item["valid_comparison_rows"] += 1

        rows = []
        for item in aggregated.values():
            target_sales = item["target_sales"]
            comparison_sales = item["comparison_sales"]
            change_amount = target_sales - comparison_sales
            change_rate = (
                change_amount / comparison_sales
                if comparison_sales != 0
                else None
            )
            metric_value = change_amount if metric == "change_amount" else change_rate
            if metric_value is None:
                continue
            rows.append({
                "parent_asin": item["parent_asin"],
                "product_names": sorted(item["product_names"]),
                "target_sales": int(target_sales) if target_sales.is_integer() else target_sales,
                "comparison_sales": int(comparison_sales) if comparison_sales.is_integer() else comparison_sales,
                "change_amount": int(change_amount) if change_amount.is_integer() else change_amount,
                "change_rate": change_rate,
                "change_rate_percent": change_rate * 100 if change_rate is not None else None,
                "metric_value": metric_value,
                "matched_rows": item["matched_rows"],
                "valid_target_rows": item["valid_target_rows"],
                "valid_comparison_rows": item["valid_comparison_rows"],
            })

        rows.sort(key=lambda item: item["parent_asin"])
        rows.sort(key=lambda item: item["metric_value"], reverse=order == "desc")
        total_eligible = len(rows)
        limited = rows[:limit]
        for rank, item in enumerate(limited, start=1):
            item["rank"] = rank

        if not limited:
            return {
                "status": "not_found",
                "message": "没有可用于趋势排行的父 ASIN",
            }

        return {
            "status": "success",
            **get_source_metadata(SALES_FILE),
            "scope": "父ASIN级历史销量变化；仅使用已结束月份",
            "target_month": selected_month,
            "comparison_month": comparison_month,
            "comparison": comparison,
            "metric": metric,
            "order": order,
            "limit": limit,
            "total_eligible_products": total_eligible,
            "returned_count": len(limited),
            "invalid_sales_cells": invalid_cells,
            "skipped_blank_parent_rows": skipped_blank_parent_rows,
            "data": limited,
        }

    except FileNotFoundError:
        return {"status": "error", "message": "找不到 /storage/sales_data.xlsx"}
    except PermissionError:
        return {"status": "error", "message": "MCP 没有 sales_data.xlsx 的读取权限"}
    except Exception as exc:
        return {
            "status": "error",
            "message": f"销售趋势排行失败：{type(exc).__name__}",
        }
    finally:
        if workbook is not None:
            workbook.close()
