import calendar
import os
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from typing import Literal

from repositories.excel_repo import read_batch_asin_rows
from core.contracts import (
    DatasetName,
    FilterLimit,
    FilterOperator,
    NonEmptyText,
    ProductFilterMetric,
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
from repositories.inventory_repo import load_inventory_value_workbook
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
def get_product_batch(
    asins: list[NonEmptyText] | str,
    datasets: list[DatasetName] | str | None = None
) -> ToolResponse:
    """
    批量查询多个父ASIN或子ASIN的当前经营数据。

    一次最多查询20个ASIN。

    datasets 可选：
    - current_sales
    - inventory
    - inventory_value

    如果 datasets 不填写，
    默认同时返回以上3类数据。

    用于多个产品横向比较，避免AI逐个ASIN反复调用工具。

    注意：
    - 本工具只返回原始经营数据，不进行分析。
    - 输入父ASIN时可能匹配多个子ASIN记录。
    - 历史销量和财务历史暂不包含在本批量工具中，
      避免返回数据量过大。
    """

    # 兼容 MCP 客户端直接传数组，
    # 也兼容 Inspector 将数组输入作为字符串传入。
    if isinstance(asins, str):
        asins = [
            item.strip()
            for item in asins.split(",")
            if item.strip()
        ]

    elif not isinstance(asins, list):
        return {
            "status": "error",
            "message": (
                "asins 必须是ASIN数组"
                "或逗号分隔字符串"
            )
        }

    normalized_asins = []

    seen = set()

    for value in asins:
        asin = str(
            value or ""
        ).strip().upper()

        if not asin:
            continue

        if asin in seen:
            continue

        seen.add(asin)
        normalized_asins.append(asin)

    if not normalized_asins:
        return {
            "status": "error",
            "message": "至少需要1个ASIN"
        }

    if len(normalized_asins) > 20:
        return {
            "status": "error",
            "message": (
                "一次最多查询20个ASIN"
            )
        }

    allowed_datasets = {
        "current_sales",
        "inventory",
        "inventory_value"
    }

    if datasets is None:
        datasets = [
            "current_sales",
            "inventory",
            "inventory_value"
        ]

    elif isinstance(datasets, str):
        datasets = [
            item.strip()
            for item in datasets.split(",")
            if item.strip()
        ]

    elif not isinstance(datasets, list):
        return {
            "status": "error",
            "message": (
                "datasets 必须是数组"
                "或逗号分隔字符串"
            )
        }

    normalized_datasets = []

    for value in datasets:
        dataset = str(
            value or ""
        ).strip()

        if not dataset:
            continue

        if dataset not in allowed_datasets:
            return {
                "status": "error",
                "message": (
                    f"不支持的数据集：{dataset}"
                ),
                "allowed_datasets": sorted(
                    allowed_datasets
                )
            }

        if dataset not in normalized_datasets:
            normalized_datasets.append(
                dataset
            )

    if not normalized_datasets:
        return {
            "status": "error",
            "message": (
                "至少需要选择一个dataset"
            )
        }

    source_config = {
        "current_sales": {
            "file": CURRENT_SALES_FILE,
            "sheet": CURRENT_SALES_SHEET
        },

        "inventory": {
            "file": INVENTORY_FILE,
            "sheet": INVENTORY_SHEET
        },

        "inventory_value": {
            "file": INVENTORY_VALUE_FILE,
            "sheet": INVENTORY_VALUE_SHEET
        }
    }

    collected_data = {}
    source_metadata = {}

    try:
        for dataset in normalized_datasets:
            config = source_config[
                dataset
            ]

            records, metadata = (
                read_batch_asin_rows(
                    config["file"],
                    config["sheet"],
                    normalized_asins
                )
            )

            collected_data[
                dataset
            ] = records

            source_metadata[
                dataset
            ] = metadata

        results = []

        for asin in normalized_asins:
            item = {
                "query_asin": asin
            }

            total_matches = 0

            for dataset in normalized_datasets:
                records = (
                    collected_data[
                        dataset
                    ].get(
                        asin,
                        []
                    )
                )

                item[dataset] = records

                total_matches += len(
                    records
                )

            item["has_data"] = (
                total_matches > 0
            )

            results.append(item)

        found_count = sum(
            1
            for item in results
            if item["has_data"]
        )

        return {
            "status": "success",

            "scope": (
                "多个父ASIN或子ASIN的"
                "当前销售/库存批量原始数据"
            ),

            "query_count": len(
                normalized_asins
            ),

            "found_count": (
                found_count
            ),

            "not_found_count": (
                len(normalized_asins)
                - found_count
            ),

            "datasets": (
                normalized_datasets
            ),

            "sources": (
                source_metadata
            ),

            "data": results
        }

    except FileNotFoundError as exc:
        return {
            "status": "error",
            "message": (
                f"数据文件不存在：{exc}"
            )
        }

    except PermissionError:
        return {
            "status": "error",
            "message": (
                "MCP 没有数据文件读取权限"
            )
        }

    except Exception as exc:
        return {
            "status": "error",
            "message": (
                "批量查询失败："
                f"{type(exc).__name__}"
            )
        }


@mcp_tool()
def filter_products(
    metric: ProductFilterMetric,
    operator: FilterOperator,
    value: float,
    second_metric: ProductFilterMetric | Literal[""] = "",
    second_operator: FilterOperator | Literal[""] = "",
    second_value: float | None = None,
    order_by: ProductFilterMetric | Literal[""] = "",
    order: SortOrder = "desc",
    limit: FilterLimit = 50
) -> ToolResponse:
    """
    从公司当前全部产品中按经营指标筛选子ASIN/MSKU。

    第一条件必填：
    metric + operator + value

    可选第二条件：
    second_metric + second_operator + second_value

    支持的 operator：
    - gt  大于
    - gte 大于等于
    - lt  小于
    - lte 小于等于
    - eq  等于
    - ne  不等于

    可筛选当前销售指标和库存金额指标。

    示例：
    1. 可售天数 < 15
    2. 海外总金额 > 500000 且 昨日销量 < 100

    Tool只负责筛选和排序，
    不负责判断产品是否属于积压、缺货等经营风险。
    """

    metric = str(metric or "").strip()
    operator = str(operator or "").strip().lower()

    second_metric = str(
        second_metric or ""
    ).strip()

    second_operator = str(
        second_operator or ""
    ).strip().lower()

    order_by = str(order_by or "").strip()
    order = str(order or "").strip().lower()

    allowed_operators = {
        "gt",
        "gte",
        "lt",
        "lte",
        "eq",
        "ne"
    }

    # -------------------------
    # 可筛选字段
    # -------------------------

    sales_metrics = {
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
    }

    inventory_metrics = {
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
    }

    allowed_metrics = (
        sales_metrics
        | inventory_metrics
    )

    # -------------------------
    # 参数验证
    # -------------------------

    if metric not in allowed_metrics:
        return {
            "status": "error",
            "message": (
                f"不支持筛选字段：{metric}"
            ),
            "allowed_metrics": sorted(
                allowed_metrics
            )
        }

    if operator not in allowed_operators:
        return {
            "status": "error",
            "message": (
                "operator 必须为 "
                "gt/gte/lt/lte/eq/ne"
            )
        }

    if second_metric:
        if second_metric not in allowed_metrics:
            return {
                "status": "error",
                "message": (
                    "不支持第二筛选字段："
                    f"{second_metric}"
                )
            }

        if second_operator not in allowed_operators:
            return {
                "status": "error",
                "message": (
                    "second_operator 必须为 "
                    "gt/gte/lt/lte/eq/ne"
                )
            }

        if second_value is None:
            return {
                "status": "error",
                "message": (
                    "使用第二条件时必须填写 "
                    "second_value"
                )
            }

    if order not in ("asc", "desc"):
        return {
            "status": "error",
            "message": (
                "order 只能是 asc 或 desc"
            )
        }

    if not order_by:
        order_by = (
            second_metric
            if second_metric
            else metric
        )

    if order_by not in allowed_metrics:
        return {
            "status": "error",
            "message": (
                f"不支持排序字段：{order_by}"
            )
        }

    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 50

    limit = max(
        1,
        min(limit, 200)
    )

    sales_workbook = None
    inventory_workbook = None

    try:
        # =========================
        # 读取 sales.xlsx
        # =========================

        sales_workbook = load_current_sales_workbook(CURRENT_SALES_FILE, CURRENT_SALES_SHEET)

        sales_sheet = sales_workbook[
            CURRENT_SALES_SHEET
        ]

        sales_header_values = next(
            sales_sheet.iter_rows(
                min_row=1,
                max_row=1,
                values_only=True
            ),
            ()
        )

        sales_headers = [
            str(value).strip()
            if value is not None
            else ""
            for value in sales_header_values
        ]

        if "子ASIN" not in sales_headers:
            return {
                "status": "error",
                "message": (
                    "sales.xlsx 缺少子ASIN字段"
                )
            }

        sales_indexes = {
            header: index
            for index, header
            in enumerate(sales_headers)
            if header
        }

        products = {}

        for row in sales_sheet.iter_rows(
            min_row=2,
            values_only=True
        ):
            if not row:
                continue

            def sales_value(field):
                index = sales_indexes.get(
                    field
                )

                if index is None:
                    return None

                if index >= len(row):
                    return None

                return row[index]

            child_asin = str(
                sales_value("子ASIN")
                or ""
            ).strip().upper()

            msku = str(
                sales_value("MSKU")
                or ""
            ).strip()

            if not child_asin:
                continue

            # MSKU优先作为SKU区分
            product_key = (
                child_asin,
                msku
            )

            record = {
                "product_name": (
                    serialize_excel_value(
                        sales_value(
                            "产品名称"
                        )
                    )
                ),

                "parent_asin": str(
                    sales_value("父ASIN")
                    or ""
                ).strip().upper(),

                "child_asin": child_asin,

                "msku": msku,
            }

            for field in sales_metrics:
                if field not in sales_indexes:
                    continue

                record[field] = (
                    serialize_excel_value(
                        sales_value(field)
                    )
                )

            products[
                product_key
            ] = record

        # =========================
        # 读取 inventory_value.xlsx
        # =========================

        inventory_value_file = INVENTORY_VALUE_FILE

        inventory_value_sheet = INVENTORY_VALUE_SHEET

        inventory_workbook = load_inventory_value_workbook(inventory_value_file, inventory_value_sheet)

        inventory_sheet = (
            inventory_workbook[
                inventory_value_sheet
            ]
        )

        inventory_header_values = next(
            inventory_sheet.iter_rows(
                min_row=1,
                max_row=1,
                values_only=True
            ),
            ()
        )

        inventory_headers = [
            str(value).strip()
            if value is not None
            else ""
            for value in inventory_header_values
        ]

        inventory_indexes = {
            header: index
            for index, header
            in enumerate(inventory_headers)
            if header
        }

        for row in inventory_sheet.iter_rows(
            min_row=2,
            values_only=True
        ):
            if not row:
                continue

            def inventory_value(field):
                index = inventory_indexes.get(
                    field
                )

                if index is None:
                    return None

                if index >= len(row):
                    return None

                return row[index]

            child_asin = str(
                inventory_value("子ASIN")
                or ""
            ).strip().upper()

            msku = str(
                inventory_value("MSKU")
                or ""
            ).strip()

            if not child_asin:
                continue

            product_key = (
                child_asin,
                msku
            )

            record = products.get(
                product_key
            )

            # 如果MSKU不完全一致，
            # 尝试按子ASIN匹配唯一销售记录
            if record is None:
                candidates = [
                    item
                    for (
                        key_child,
                        key_msku
                    ), item
                    in products.items()
                    if key_child == child_asin
                ]

                if len(candidates) == 1:
                    record = candidates[0]

            if record is None:
                record = {
                    "product_name": (
                        serialize_excel_value(
                            inventory_value(
                                "品名"
                            )
                        )
                    ),
                    "parent_asin": str(
                        inventory_value(
                            "父ASIN"
                        )
                        or ""
                    ).strip().upper(),
                    "child_asin": (
                        child_asin
                    ),
                    "msku": msku,
                }

                products[
                    product_key
                ] = record

            for field in inventory_metrics:
                if field not in inventory_indexes:
                    continue

                record[field] = (
                    serialize_excel_value(
                        inventory_value(
                            field
                        )
                    )
                )

        # =========================
        # 执行筛选
        # =========================

        matched = []

        for record in products.values():

            if not compare_filter_value(
                record.get(metric),
                operator,
                value
            ):
                continue

            if second_metric:
                if not compare_filter_value(
                    record.get(
                        second_metric
                    ),
                    second_operator,
                    second_value
                ):
                    continue

            sort_value = parse_sort_number(
                record.get(order_by)
            )

            if sort_value is None:
                continue

            result_item = dict(record)

            result_item[
                "_sort_value"
            ] = sort_value

            matched.append(
                result_item
            )

        matched.sort(
            key=lambda item: (
                item["_sort_value"]
            ),
            reverse=(
                order == "desc"
            )
        )

        total_matched = len(matched)

        matched = matched[:limit]

        for index, item in enumerate(
            matched,
            start=1
        ):
            item.pop(
                "_sort_value",
                None
            )

            item[
                "result_position"
            ] = index

        sales_meta = (
            get_source_metadata(
                CURRENT_SALES_FILE
            )
        )

        inventory_meta = (
            get_source_metadata(
                inventory_value_file
            )
        )

        return {
            "status": "success",

            "scope": (
                "sales.xlsx + "
                "inventory_value.xlsx "
                "当前子ASIN/MSKU级联合筛选"
            ),

            "filters": [
                {
                    "metric": metric,
                    "operator": operator,
                    "value": value
                },
                *(
                    [
                        {
                            "metric": (
                                second_metric
                            ),
                            "operator": (
                                second_operator
                            ),
                            "value": (
                                second_value
                            )
                        }
                    ]
                    if second_metric
                    else []
                )
            ],

            "order_by": order_by,
            "order": order,

            "total_matched": (
                total_matched
            ),

            "returned_rows": (
                len(matched)
            ),

            "sources": {
                "current_sales": (
                    sales_meta
                ),
                "inventory_value": (
                    inventory_meta
                )
            },

            "data": matched
        }

    except FileNotFoundError as exc:
        return {
            "status": "error",
            "message": (
                f"数据文件不存在：{exc}"
            )
        }

    except PermissionError:
        return {
            "status": "error",
            "message": (
                "MCP 没有数据文件读取权限"
            )
        }

    except Exception as exc:
        return {
            "status": "error",
            "message": (
                "产品筛选失败："
                f"{type(exc).__name__}"
            )
        }

    finally:
        if sales_workbook is not None:
            sales_workbook.close()

        if inventory_workbook is not None:
            inventory_workbook.close()
