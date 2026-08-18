import calendar
import os
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from core.contracts import NonEmptyText, SearchLimit, ToolResponse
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
from repositories.sales_repo import load_current_sales_workbook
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
def search_product(query: NonEmptyText, limit: SearchLimit = 20) -> ToolResponse:
    """
    在公司当前 Amazon 产品数据中搜索产品。

    可使用以下任一种信息搜索：
    - 产品名称或产品名称中的部分文字
    - 父 ASIN
    - 子 ASIN
    - MSKU

    本工具只负责查找和识别产品，
    返回产品名称、父 ASIN、子 ASIN、MSKU。
    找到产品后，应根据用户问题再调用销量、库存等其他工具。
    """

    query = str(query or "").strip()

    if not query:
        return {
            "status": "error",
            "message": "搜索内容不能为空"
        }

    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 20

    limit = max(1, min(limit, 50))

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

        required_headers = [
            "产品名称",
            "父ASIN",
            "子ASIN",
            "MSKU"
        ]

        missing = [
            field
            for field in required_headers
            if field not in headers
        ]

        if missing:
            return {
                "status": "error",
                "message": f"sales.xlsx 缺少字段：{missing[0]}"
            }

        indexes = {
            field: headers.index(field)
            for field in required_headers
        }

        query_upper = query.upper()
        query_lower = query.lower()

        matches = []

        for row in worksheet.iter_rows(
            min_row=2,
            values_only=True
        ):
            if not row:
                continue

            def get_text(field):
                index = indexes[field]

                if index >= len(row) or row[index] is None:
                    return ""

                return str(row[index]).strip()

            product_name = get_text("产品名称")
            parent_asin = get_text("父ASIN").upper()
            child_asin = get_text("子ASIN").upper()
            msku = get_text("MSKU").upper()

            score = 0

            # 精确匹配优先
            if query_upper == child_asin:
                score = 100

            elif query_upper == parent_asin:
                score = 95

            elif query_upper == msku:
                score = 90

            elif query_lower == product_name.lower():
                score = 85

            # 模糊匹配产品名称
            elif query_lower in product_name.lower():
                score = 70

            # ASIN / MSKU 部分匹配
            elif (
                query_upper in child_asin
                or query_upper in parent_asin
                or query_upper in msku
            ):
                score = 60

            if score == 0:
                continue

            matches.append({
                "_score": score,
                "product_name": product_name,
                "parent_asin": parent_asin,
                "child_asin": child_asin,
                "msku": msku
            })

        matches.sort(
            key=lambda item: item["_score"],
            reverse=True
        )

        matches = matches[:limit]

        for item in matches:
            item.pop("_score", None)

        if not matches:
            return {
                "status": "not_found",
                "query": query,
                "message": "没有找到匹配的产品"
            }

        return {
            "status": "success",

            **get_source_metadata(CURRENT_SALES_FILE),

            "query": query,
            "matched_rows": len(matches),
            "data": matches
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
            "message": f"搜索产品失败：{type(exc).__name__}"
        }

    finally:
        if workbook is not None:
            workbook.close()


@mcp_tool()
def get_product_catalog_summary(top_n: SearchLimit = 20) -> ToolResponse:
    """
    统计公司当前 Amazon 产品目录概况。

    数据来自 sales.xlsx。

    返回：
    - 当前数据行数
    - 唯一父 ASIN 数量
    - 唯一子 ASIN 数量
    - 唯一 MSKU 数量
    - 唯一产品名称数量
    - 缺失父/子 ASIN、MSKU 的记录数量
    - 重复子 ASIN、重复 MSKU 情况
    - 子 ASIN 数量最多的父 ASIN

    注意：
    本工具统计的是 sales.xlsx 当前数据中的产品目录，
    不代表公司历史上所有曾经销售过的产品。
    """

    try:
        top_n = int(top_n)
    except (TypeError, ValueError):
        top_n = 20

    top_n = max(1, min(top_n, 100))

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
            "MSKU"
        ]

        missing_headers = [
            field
            for field in required_headers
            if field not in headers
        ]

        if missing_headers:
            return {
                "status": "error",
                "message": (
                    "sales.xlsx 缺少必要字段："
                    f"{missing_headers[0]}"
                )
            }

        name_index = headers.index("产品名称")
        parent_index = headers.index("父ASIN")
        child_index = headers.index("子ASIN")
        msku_index = headers.index("MSKU")

        parent_asins = set()
        child_asins = set()
        mskus = set()
        product_names = set()

        child_counter = Counter()
        msku_counter = Counter()

        parent_to_children = defaultdict(set)
        parent_to_names = defaultdict(set)

        row_count = 0

        missing_parent_asin = 0
        missing_child_asin = 0
        missing_msku = 0

        for row in worksheet.iter_rows(
            min_row=2,
            values_only=True
        ):
            if not row:
                continue

            if not any(
                value is not None
                and str(value).strip()
                for value in row
            ):
                continue

            row_count += 1

            def get_value(index):
                if index >= len(row) or row[index] is None:
                    return ""
                return str(row[index]).strip()

            product_name = get_value(name_index)
            parent_asin = get_value(parent_index).upper()
            child_asin = get_value(child_index).upper()
            msku = get_value(msku_index).upper()

            if product_name:
                product_names.add(product_name)

            if parent_asin:
                parent_asins.add(parent_asin)
            else:
                missing_parent_asin += 1

            if child_asin:
                child_asins.add(child_asin)
                child_counter[child_asin] += 1
            else:
                missing_child_asin += 1

            if msku:
                mskus.add(msku)
                msku_counter[msku] += 1
            else:
                missing_msku += 1

            if parent_asin and child_asin:
                parent_to_children[parent_asin].add(
                    child_asin
                )

            if parent_asin and product_name:
                parent_to_names[parent_asin].add(
                    product_name
                )

        top_parents = sorted(
            parent_to_children.items(),
            key=lambda item: len(item[1]),
            reverse=True
        )[:top_n]

        top_parent_data = []

        for parent_asin, children in top_parents:
            names = sorted(
                parent_to_names.get(
                    parent_asin,
                    set()
                )
            )

            top_parent_data.append({
                "parent_asin": parent_asin,
                "child_asin_count": len(children),
                "product_names": names[:10]
            })

        duplicate_child_asins = [
            {
                "child_asin": asin,
                "row_count": count
            }
            for asin, count in child_counter.items()
            if count > 1
        ]

        duplicate_mskus = [
            {
                "msku": msku,
                "row_count": count
            }
            for msku, count in msku_counter.items()
            if count > 1
        ]

        source_meta = get_source_metadata(
            CURRENT_SALES_FILE
        )

        return {
            "status": "success",

            **source_meta,

            "scope": (
                "sales.xlsx 当前产品目录，"
                "不代表公司历史全部产品"
            ),

            "row_count": row_count,

            "unique_parent_asin_count": len(
                parent_asins
            ),

            "unique_child_asin_count": len(
                child_asins
            ),

            "unique_msku_count": len(mskus),

            "unique_product_name_count": len(
                product_names
            ),

            "missing": {
                "parent_asin": missing_parent_asin,
                "child_asin": missing_child_asin,
                "msku": missing_msku
            },

            "duplicates": {
                "duplicate_child_asin_count": len(
                    duplicate_child_asins
                ),
                "duplicate_msku_count": len(
                    duplicate_mskus
                ),
                "child_asins": duplicate_child_asins[
                    :50
                ],
                "mskus": duplicate_mskus[:50]
            },

            "top_parents_by_child_count": (
                top_parent_data
            )
        }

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
                "统计产品目录失败："
                f"{type(exc).__name__}"
            )
        }

    finally:
        if workbook is not None:
            workbook.close()


@mcp_tool()
def get_parent_children(
    parent_asin: NonEmptyText
) -> ToolResponse:
    """
    查询指定父ASIN下面的所有子ASIN和MSKU。

    数据来自 sales.xlsx。

    返回：
    - 父ASIN
    - 产品名称
    - 子ASIN
    - MSKU
    - 子体数量

    注意：
    本工具只返回产品父子关系，
    不返回销量、库存、财务等经营指标。
    """

    parent_asin = str(
        parent_asin or ""
    ).strip().upper()

    if not parent_asin:
        return {
            "status": "error",
            "message": "parent_asin 不能为空"
        }

    workbook = None

    try:
        workbook = load_current_sales_workbook(CURRENT_SALES_FILE, CURRENT_SALES_SHEET)

        if (
            CURRENT_SALES_SHEET
            not in workbook.sheetnames
        ):
            return {
                "status": "error",
                "message": (
                    f"sales.xlsx 中不存在 "
                    f"{CURRENT_SALES_SHEET} 工作表"
                )
            }

        worksheet = workbook[
            CURRENT_SALES_SHEET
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
            "产品名称",
            "父ASIN",
            "子ASIN",
            "MSKU"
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
                    "sales.xlsx 缺少字段："
                    f"{missing[0]}"
                )
            }

        name_index = headers.index(
            "产品名称"
        )

        parent_index = headers.index(
            "父ASIN"
        )

        child_index = headers.index(
            "子ASIN"
        )

        msku_index = headers.index(
            "MSKU"
        )

        children = []

        seen = set()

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

            row_parent = get_text(
                parent_index
            ).upper()

            if row_parent != parent_asin:
                continue

            product_name = get_text(
                name_index
            )

            child_asin = get_text(
                child_index
            ).upper()

            msku = get_text(
                msku_index
            )

            # 避免完全重复记录
            unique_key = (
                child_asin,
                msku
            )

            if unique_key in seen:
                continue

            seen.add(unique_key)

            children.append({
                "product_name": (
                    product_name
                ),
                "child_asin": (
                    child_asin
                ),
                "msku": msku
            })

        if not children:
            return {
                "status": "not_found",
                "message": (
                    f"没有找到父ASIN："
                    f"{parent_asin}"
                )
            }

        children.sort(
            key=lambda item: (
                item["child_asin"],
                item["msku"]
            )
        )

        source_meta = get_source_metadata(
            CURRENT_SALES_FILE
        )

        return {
            "status": "success",

            **source_meta,

            "parent_asin": parent_asin,

            "child_count": len(children),

            "data": children
        }

    except FileNotFoundError:
        return {
            "status": "error",
            "message": (
                "找不到 /storage/sales.xlsx"
            )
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
                "查询父子ASIN关系失败："
                f"{type(exc).__name__}"
            )
        }

    finally:
        if workbook is not None:
            workbook.close()
