import calendar
import os
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from core.contracts import ToolResponse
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
from repositories.excel_repo import inspect_workbook_headers
from repositories.finance_repo import fetch_latest_finance_report
from repositories.quality_repo import (
    inspect_excel_quality,
    inspect_finance_quality,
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
def get_data_source_status() -> ToolResponse:
    """
    查看公司 MCP 各核心数据源当前状态和更新时间。

    用于判断销量、库存、库存金额、财务等数据
    当前是否可用，以及分别更新到什么时间。

    注意：
    - Excel 数据以文件最后更新时间作为数据更新时间参考。
    - 财务数据库不能用数据库文件修改时间代表财务数据截止期，
      因此单独返回最新财务月份和最新报表上传时间。
    """

    sources = []

    excel_sources = [
        {
            "name": "sales_history",
            "file": SALES_FILE,
            "sheet": SALES_SHEET,
            "required_headers": ("品名", "父ASIN", "子ASIN"),
        },
        {
            "name": "current_sales",
            "file": CURRENT_SALES_FILE,
            "sheet": CURRENT_SALES_SHEET,
            "required_headers": ("父ASIN", "子ASIN"),
        },
        {
            "name": "inventory",
            "file": INVENTORY_FILE,
            "sheet": INVENTORY_SHEET,
            "required_headers": ("父ASIN", "子ASIN"),
        },
        {
            "name": "inventory_value",
            "file": INVENTORY_VALUE_FILE,
            "sheet": INVENTORY_VALUE_SHEET,
            "required_headers": INVENTORY_VALUE_REQUIRED_HEADERS,
        },
    ]

    # -------------------------
    # Excel 数据源
    # -------------------------
    for item in excel_sources:
        file_path = item["file"]

        if not os.path.exists(file_path):
            sources.append({
                "name": item["name"],
                "status": "missing",
                "source": os.path.basename(file_path),
            })
            continue

        try:
            headers = inspect_workbook_headers(file_path, item["sheet"])
            missing_headers = [
                header
                for header in item["required_headers"]
                if header not in headers
            ]
            if missing_headers:
                raise ValueError(f"缺少字段：{missing_headers[0]}")

            meta = get_source_metadata(file_path)

            sources.append({
                "name": item["name"],
                "status": "available",
                "source": meta["source"],
                "source_file_modified_at": (
                    meta["source_file_modified_at"]
                ),
                "source_timezone": (
                    meta["source_timezone"]
                ),
                "data_as_of_date": (
                    meta["data_as_of_date"]
                ),
                "source_age_days": (
                    meta["source_age_days"]
                ),
            })

        except Exception as exc:
            sources.append({
                "name": item["name"],
                "status": "error",
                "source": os.path.basename(file_path),
                "error": type(exc).__name__,
                "message": str(exc),
            })

    # -------------------------
    # 财务数据库
    # -------------------------
    finance_status = {
        "name": "finance_history",
        "source": os.path.basename(FINANCE_DB_FILE),
    }

    if not os.path.exists(FINANCE_DB_FILE):
        finance_status["status"] = "missing"

    else:
        try:
            source_meta = get_source_metadata(
                FINANCE_DB_FILE
            )

            row = fetch_latest_finance_report(
                FINANCE_DB_FILE
            )

            finance_status.update({
                "status": "available",

                "source_file_modified_at": (
                    source_meta[
                        "source_file_modified_at"
                    ]
                ),

                "source_timezone": (
                    source_meta[
                        "source_timezone"
                    ]
                ),

                "latest_report_month": (
                    row["report_month"]
                    if row
                    else None
                ),

                "latest_report_uploaded_at": (
                    utc_text_to_company_time(
                        row["uploaded_at"]
                    )
                    if row
                    else None
                ),

                "report_uploaded_at_timezone": (
                    COMPANY_TIMEZONE
                ),

                "latest_source_filename": (
                    row["source_filename"]
                    if row
                    else None
                ),
            })

        except Exception as exc:
            finance_status.update({
                "status": "error",
                "error": type(exc).__name__,
            })

    sources.append(finance_status)

    # -------------------------
    # 总体状态
    # -------------------------
    available_count = sum(
        1
        for item in sources
        if item.get("status") == "available"
    )

    return {
        "status": "success",

        "summary": {
            "total_sources": len(sources),
            "available_sources": available_count,
            "unavailable_sources": (
                len(sources) - available_count
            ),
        },

        "sources": sources,
    }


@mcp_tool()
def get_data_quality_report() -> ToolResponse:
    """检查各数据源内部的缺字段、空值、重复值和月份断档。

    每张表独立检查，不比较不同表的子 ASIN 数量，也不把历史下架产品
    判定为异常。本工具只报告事实，不修改任何源文件。
    """

    excel_sources = [
        {
            "name": "sales_history",
            "file": SALES_FILE,
            "sheet": SALES_SHEET,
            "required": ("品名", "父ASIN", "子ASIN"),
            "critical": ("品名", "父ASIN", "子ASIN"),
            "check_months": True,
        },
        {
            "name": "current_sales",
            "file": CURRENT_SALES_FILE,
            "sheet": CURRENT_SALES_SHEET,
            "required": ("产品名称", "父ASIN", "子ASIN", "MSKU"),
            "critical": ("产品名称", "父ASIN", "子ASIN", "MSKU"),
            "check_months": False,
        },
        {
            "name": "inventory",
            "file": INVENTORY_FILE,
            "sheet": INVENTORY_SHEET,
            "required": ("父ASIN", "子ASIN"),
            "critical": ("父ASIN", "子ASIN"),
            "check_months": False,
        },
        {
            "name": "inventory_value",
            "file": INVENTORY_VALUE_FILE,
            "sheet": INVENTORY_VALUE_SHEET,
            "required": INVENTORY_VALUE_REQUIRED_HEADERS,
            "critical": ("品名", "父ASIN", "子ASIN", "MSKU"),
            "check_months": False,
        },
    ]

    sources = []
    for definition in excel_sources:
        file_path = definition["file"]
        if not os.path.exists(file_path):
            sources.append({
                "name": definition["name"],
                "status": "missing",
                "source": os.path.basename(file_path),
            })
            continue
        try:
            facts = inspect_excel_quality(
                file_path,
                definition["sheet"],
                definition["required"],
                definition["critical"],
                definition["check_months"],
            )
            sources.append({
                "name": definition["name"],
                "source": os.path.basename(file_path),
                **get_source_metadata(file_path),
                **facts,
            })
        except Exception as exc:
            sources.append({
                "name": definition["name"],
                "status": "error",
                "source": os.path.basename(file_path),
                "error": type(exc).__name__,
                "message": str(exc),
            })

    if not os.path.exists(FINANCE_DB_FILE):
        sources.append({
            "name": "finance_history",
            "status": "missing",
            "source": os.path.basename(FINANCE_DB_FILE),
        })
    else:
        try:
            finance_facts = inspect_finance_quality(FINANCE_DB_FILE)
            if finance_facts.get("latest_report_uploaded_at"):
                finance_facts["latest_report_uploaded_at"] = utc_text_to_company_time(
                    finance_facts["latest_report_uploaded_at"]
                )
            sources.append({
                "name": "finance_history",
                "source": os.path.basename(FINANCE_DB_FILE),
                **get_source_metadata(FINANCE_DB_FILE),
                **finance_facts,
            })
        except Exception as exc:
            sources.append({
                "name": "finance_history",
                "status": "error",
                "source": os.path.basename(FINANCE_DB_FILE),
                "error": type(exc).__name__,
                "message": str(exc),
            })

    available_sources = [item for item in sources if item.get("status") == "available"]
    blank_identity_sources = 0
    duplicate_identity_sources = 0
    missing_month_sources = 0
    missing_header_sources = sum(
        bool(item.get("missing_required_headers"))
        for item in sources
    )
    for item in available_sources:
        missing_values = item.get("missing_value_rows") or {}
        if (
            any(value for value in missing_values.values() if value is not None)
            or item.get("missing_parent_asin_rows", 0)
            or item.get("missing_product_name_rows", 0)
        ):
            blank_identity_sources += 1
        duplicate_children = item.get("duplicate_child_asins") or {}
        duplicate_mskus = item.get("duplicate_mskus") or {}
        duplicate_pairs = item.get("duplicate_parent_child_pairs") or {}
        if any(
            facts.get("duplicate_value_count", 0)
            for facts in (duplicate_children, duplicate_mskus, duplicate_pairs)
        ) or item.get("duplicate_report_parent_groups", 0):
            duplicate_identity_sources += 1
        if (item.get("month_columns") or {}).get("missing_months") or item.get("missing_months"):
            missing_month_sources += 1

    return {
        "status": "success",
        "scope": "每个数据源独立检查，不进行跨表子体数量比较",
        "summary": {
            "total_sources": len(sources),
            "available_sources": len(available_sources),
            "unavailable_sources": len(sources) - len(available_sources),
            "sources_with_missing_required_headers": missing_header_sources,
            "sources_with_blank_identity_values": blank_identity_sources,
            "sources_with_duplicate_identity_values": duplicate_identity_sources,
            "sources_with_missing_months": missing_month_sources,
        },
        "sources": sources,
    }
