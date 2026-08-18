import calendar
import os
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from core.contracts import (
    InventoryMetric,
    NonEmptyText,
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
from core.schemas import FINANCE_FIELDS, INVENTORY_VALUE_REQUIRED_HEADERS
from core.server import mcp_tool
from repositories.inventory_repo import (
    load_inventory_value_workbook,
    load_inventory_workbook,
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
def get_inventory(asin: NonEmptyText) -> ToolResponse:
    """
    查询公司内部 Amazon 产品当前库存数据。

    可以输入父 ASIN 或子 ASIN，不区分大小写。

    数据来自公司 inventory.xlsx。
    本工具只返回原始库存数据，不进行缺货风险、
    周转率、备货建议或其他分析。
    """

    asin = str(asin or "").strip().upper()

    if not asin:
        return {
            "status": "error",
            "message": "ASIN 不能为空"
        }

    workbook = None

    try:
        workbook = load_inventory_workbook(INVENTORY_FILE, INVENTORY_SHEET)

        if INVENTORY_SHEET not in workbook.sheetnames:
            return {
                "status": "error",
                "message": f"inventory.xlsx 中不存在 {INVENTORY_SHEET} 工作表"
            }

        worksheet = workbook[INVENTORY_SHEET]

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
                "message": "inventory.xlsx 缺少父ASIN或子ASIN字段"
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
                "message": "库存数据中未找到该 ASIN"
            }

        return {
            "status": "success",

            **get_source_metadata(INVENTORY_FILE),

            "query_asin": asin,
            "matched_rows": len(results),
            "data": results
        }

    except FileNotFoundError:
        return {
            "status": "error",
            "message": "找不到 /storage/inventory.xlsx"
        }

    except PermissionError:
        return {
            "status": "error",
            "message": "MCP 没有 inventory.xlsx 的读取权限"
        }

    except Exception as exc:
        return {
            "status": "error",
            "message": f"读取库存数据失败：{type(exc).__name__}"
        }

    finally:
        if workbook is not None:
            workbook.close()


@mcp_tool()
def get_inventory_value(asin: NonEmptyText) -> ToolResponse:
    """
    查询公司内部 Amazon 产品当前库存数量及库存金额数据。

    可以输入父 ASIN 或子 ASIN，不区分大小写。

    数据来自公司 inventory_value.xlsx。

    返回包括 FBA、海外仓、国内工厂等库存数量及库存金额的
    公司真实原始数据。

    本工具只负责读取数据，不进行库存资金风险判断、
    库存周转分析、备货建议或其他 AI 推理。
    """

    asin = str(asin or "").strip().upper()

    if not asin:
        return {
            "status": "error",
            "message": "ASIN 不能为空"
        }

    workbook = None

    try:
        workbook = load_inventory_value_workbook(INVENTORY_VALUE_FILE, INVENTORY_VALUE_SHEET)

        if INVENTORY_VALUE_SHEET not in workbook.sheetnames:
            return {
                "status": "error",
                "message": (
                    f"inventory_value.xlsx 中不存在 "
                    f"{INVENTORY_VALUE_SHEET} 工作表"
                )
            }

        worksheet = workbook[INVENTORY_VALUE_SHEET]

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

        if not headers:
            return {
                "status": "error",
                "message": "inventory_value.xlsx 缺少表头"
            }

        non_empty_headers = [
            header for header in headers if header
        ]

        if len(non_empty_headers) != len(set(non_empty_headers)):
            return {
                "status": "error",
                "message": "inventory_value.xlsx 存在重复表头"
            }

        missing_headers = [
            field
            for field in INVENTORY_VALUE_REQUIRED_HEADERS
            if field not in headers
        ]

        if missing_headers:
            return {
                "status": "error",
                "message": (
                    "inventory_value.xlsx 缺少必要字段："
                    f"{missing_headers[0]}"
                )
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

            if (
                asin != parent_asin
                and asin != child_asin
            ):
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
                "message": "库存金额数据中未找到该 ASIN"
            }

        return {
            "status": "success",

            **get_source_metadata(INVENTORY_VALUE_FILE),

            "query_asin": asin,
            "matched_rows": len(results),
            "data": results
        }

    except FileNotFoundError:
        return {
            "status": "error",
            "message": (
                "找不到 /storage/inventory_value.xlsx"
            )
        }

    except PermissionError:
        return {
            "status": "error",
            "message": (
                "MCP 没有 inventory_value.xlsx 的读取权限"
            )
        }

    except Exception as exc:
        return {
            "status": "error",
            "message": (
                f"读取库存金额数据失败："
                f"{type(exc).__name__}"
            )
        }

    finally:
        if workbook is not None:
            workbook.close()


@mcp_tool()
def get_inventory_ranking(
    metric: InventoryMetric = "海外总金额",
    order: SortOrder = "desc",
    limit: RankingLimit = 20
) -> ToolResponse:
    """
    对公司当前 Amazon 子 ASIN / MSKU 的库存数量或库存金额进行排序。

    可用于查询：
    - FBA库存最高的产品
    - FBA在途最高的产品
    - FBA总量最高的产品
    - FBA库存资金最高的产品
    - 海外库存数量最高的产品
    - 海外库存金额最高的产品
    - 国内库存数量最高的产品
    - 国内库存金额最高的产品

    metric 为排序字段。

    order:
    - desc = 从大到小
    - asc = 从小到大

    注意：
    本工具按 inventory_value.xlsx 中的子ASIN/MSKU行进行排名，
    不进行父ASIN聚合，也不进行库存积压或补货风险判断。
    """

    metric = str(metric or "").strip()
    order = str(order or "").strip().lower()

    allowed_metrics = [
        "FBA在途",
        "FBA库存",
        "FBA总量",
        "FBA总金额",

        "西邮库存",
        "西邮库存金额",

        "LNK总量",
        "LNK总金额",

        "海外总量",
        "海外总金额",

        "惠安在途数量",
        "惠安库存数量",
        "泉州在途数量",
        "泉州库存数量",
        "杰戈在途数量",
        "杰戈库存数量",

        "惠安在途金额",
        "惠安库存金额",
        "泉州在途金额",
        "泉州库存金额",
        "杰戈在途金额",
        "杰戈库存金额",

        "国内库存总数",
        "国内库存金额",
    ]

    if metric not in allowed_metrics:
        return {
            "status": "error",
            "message": "不支持该库存排序字段",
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

    inventory_value_file = INVENTORY_VALUE_FILE

    inventory_value_sheet = INVENTORY_VALUE_SHEET

    workbook = None

    try:
        workbook = load_inventory_value_workbook(inventory_value_file, inventory_value_sheet)

        if (
            inventory_value_sheet
            not in workbook.sheetnames
        ):
            return {
                "status": "error",
                "message": (
                    f"inventory_value.xlsx 中不存在 "
                    f"{inventory_value_sheet} 工作表"
                )
            }

        worksheet = workbook[
            inventory_value_sheet
        ]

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
                    "inventory_value.xlsx 缺少字段："
                    f"{missing[0]}"
                )
            }

        indexes = {
            header: index
            for index, header in enumerate(headers)
            if header
        }

        # 返回给 AI 的上下文字段
        context_fields = [
            "品名",
            "父ASIN",
            "子ASIN",
            "MSKU",

            "FBA在途",
            "FBA库存",
            "FBA总量",
            "FBA总金额",

            "西邮库存",
            "西邮库存金额",

            "LNK总量",
            "LNK总金额",

            "海外总量",
            "海外总金额",

            "国内库存总数",
            "国内库存金额",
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

            # 排序字段为空时跳过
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

                item[field] = (
                    serialize_excel_value(value)
                )

            # 确保用户指定的 metric 一定返回
            if metric not in item:
                index = indexes[metric]

                item[metric] = (
                    serialize_excel_value(
                        row[index]
                        if index < len(row)
                        else None
                    )
                )

            records.append(item)

        records.sort(
            key=lambda item: item["_sort_value"],
            reverse=(order == "desc")
        )

        total_eligible_rows = len(records)

        records = records[:limit]

        for position, item in enumerate(
            records,
            start=1
        ):
            item.pop("_sort_value", None)

            item["ranking_position"] = (
                position
            )

        source_meta = get_source_metadata(
            inventory_value_file
        )

        return {
            "status": "success",

            **source_meta,

            "scope": (
                "inventory_value.xlsx 当前"
                "子ASIN/MSKU行级库存排名，"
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

    except FileNotFoundError:
        return {
            "status": "error",
            "message": (
                "找不到 "
                "/storage/inventory_value.xlsx"
            )
        }

    except PermissionError:
        return {
            "status": "error",
            "message": (
                "MCP 没有 inventory_value.xlsx "
                "的读取权限"
            )
        }

    except Exception as exc:
        return {
            "status": "error",
            "message": (
                "库存排名查询失败："
                f"{type(exc).__name__}"
            )
        }

    finally:
        if workbook is not None:
            workbook.close()
