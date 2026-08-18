"""Cross-source parent-ASIN operating overview."""

from __future__ import annotations

from collections import defaultdict

from core.contracts import (
    NonEmptyText,
    OverviewForecastMonths,
    ParentAsinList,
    ToolResponse,
)
from core.parsers import parse_sort_number
from core.server import mcp_tool
from tools.finance import get_finance_history
from tools.forecast import get_replenishment_forecast
from tools.inventory import get_inventory_value
from tools.products import get_parent_children
from tools.sales import get_current_sales


SALES_SUM_FIELDS = (
    "目标销量",
    "今日销量",
    "今日销售额",
    "昨日销量",
    "昨日销售额",
    "上周同日销量",
    "可售库存",
)

INVENTORY_QUANTITY_FIELDS = (
    "FBA在途",
    "FBA库存",
    "FBA总量",
    "西邮库存",
    "LNK总量",
    "海外总量",
    "惠安在途数量",
    "惠安库存数量",
    "泉州在途数量",
    "泉州库存数量",
    "杰戈在途数量",
    "杰戈库存数量",
    "国内库存总数",
)

INVENTORY_AMOUNT_FIELDS = (
    "FBA总金额",
    "西邮库存金额",
    "LNK总金额",
    "海外总金额",
    "惠安在途金额",
    "惠安库存金额",
    "泉州在途金额",
    "泉州库存金额",
    "杰戈在途金额",
    "杰戈库存金额",
    "国内库存金额",
)

FINANCE_OVERVIEW_FIELDS = (
    "销售额$",
    "销量",
    "客单价$",
    "利润额$",
    "利润率",
    "退货率",
    "广告费$",
    "广告占比",
    "采购成本 $",
    "物流成本$",
    "FBA fee$",
    "仓储费$",
    "海外仓仓储费",
    "资产收益率",
    "品类",
)

SOURCE_METADATA_FIELDS = (
    "source",
    "source_file_modified_at",
    "source_timezone",
    "data_as_of_date",
    "source_age_days",
    "data_as_of_month",
    "latest_report_month",
    "latest_report_uploaded_at",
)


def _clean_number(value: float | int | None):
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _sum_numeric_fields(records: list[dict], fields: tuple[str, ...]) -> tuple[dict, dict]:
    totals = {}
    coverage = {}
    for field in fields:
        values = [
            number
            for record in records
            if (number := parse_sort_number(record.get(field))) is not None
        ]
        totals[field] = _clean_number(sum(values)) if values else None
        coverage[field] = len(values)
    return totals, coverage


def _source_status(response: dict) -> dict:
    result = {
        "status": response.get("status", "error"),
    }
    for field in SOURCE_METADATA_FIELDS:
        if field in response:
            result[field] = response[field]
    if response.get("message"):
        result["message"] = response["message"]
    return result


def _sales_summary(response: dict) -> dict | None:
    if response.get("status") != "success":
        return None
    records = response.get("data") or []
    totals, coverage = _sum_numeric_fields(records, SALES_SUM_FIELDS)

    today_quantity = parse_sort_number(totals.get("今日销量"))
    today_amount = parse_sort_number(totals.get("今日销售额"))
    yesterday_quantity = parse_sort_number(totals.get("昨日销量"))
    yesterday_amount = parse_sort_number(totals.get("昨日销售额"))

    totals["今日加权单价"] = (
        today_amount / today_quantity
        if today_amount is not None and today_quantity
        else None
    )
    totals["昨日加权单价"] = (
        yesterday_amount / yesterday_quantity
        if yesterday_amount is not None and yesterday_quantity
        else None
    )

    return {
        "matched_rows": len(records),
        "summary": totals,
        "field_coverage_rows": coverage,
    }


def _inventory_summary(response: dict) -> dict | None:
    if response.get("status") != "success":
        return None
    records = response.get("data") or []
    quantities, quantity_coverage = _sum_numeric_fields(
        records,
        INVENTORY_QUANTITY_FIELDS,
    )
    amounts, amount_coverage = _sum_numeric_fields(
        records,
        INVENTORY_AMOUNT_FIELDS,
    )
    return {
        "matched_rows": len(records),
        "quantities": quantities,
        "amounts": amounts,
        "field_coverage_rows": {
            **quantity_coverage,
            **amount_coverage,
        },
    }


def _forecast_summary(response: dict, month_limit: int) -> dict | None:
    if response.get("status") != "success":
        return None

    monthly = defaultdict(lambda: {
        "total": 0.0,
        "contributing_products": 0,
        "missing_products": 0,
    })
    records = response.get("data") or []
    for record in records:
        for point in record.get("forecast") or []:
            month = point.get("month")
            if not month:
                continue
            value = parse_sort_number(point.get("forecast_quantity"))
            if value is None:
                monthly[month]["missing_products"] += 1
            else:
                monthly[month]["total"] += value
                monthly[month]["contributing_products"] += 1

    data = []
    for month in sorted(monthly)[:month_limit]:
        item = monthly[month]
        data.append({
            "month": month,
            "forecast_quantity": _clean_number(item["total"]),
            "contributing_products": item["contributing_products"],
            "missing_products": item["missing_products"],
        })

    return {
        "matched_products": len(records),
        "returned_months": len(data),
        "data": data,
    }


def _latest_finance(response: dict) -> dict | None:
    if response.get("status") != "success":
        return None
    matched = [
        item
        for item in response.get("data") or []
        if item.get("has_data")
    ]
    if not matched:
        return None
    latest = max(matched, key=lambda item: item.get("report_month") or "")
    return {
        "report_month": latest.get("report_month"),
        "uploaded_at": latest.get("uploaded_at"),
        **{
            field: latest.get(field)
            for field in FINANCE_OVERVIEW_FIELDS
        },
    }


@mcp_tool()
def get_product_overview(
    parent_asin: NonEmptyText,
    forecast_months: OverviewForecastMonths = 6,
) -> ToolResponse:
    """汇总一个父 ASIN 的当前销售、库存、预测和最新财务数据。

    只汇总可安全相加或重新计算的指标，不自动判断缺货、积压、
    盈利好坏或补货数量。需要月度明细时继续调用原领域 Tool 下钻。
    """

    parent_asin = str(parent_asin or "").strip().upper()
    if not parent_asin:
        return {
            "status": "error",
            "message": "parent_asin 不能为空",
        }
    try:
        forecast_months = max(1, min(int(forecast_months), 24))
    except (TypeError, ValueError):
        forecast_months = 6

    responses = {
        "product_catalog": get_parent_children(parent_asin),
        "current_sales": get_current_sales(parent_asin),
        "inventory_value": get_inventory_value(parent_asin),
        "forecast": get_replenishment_forecast(parent_asin),
        "finance": get_finance_history(parent_asin),
    }

    sources = {
        name: _source_status(response)
        for name, response in responses.items()
    }
    data_gaps = [
        {
            "source": name,
            "status": state["status"],
            "message": state.get("message"),
        }
        for name, state in sources.items()
        if state["status"] != "success"
    ]

    successful_business_sources = sum(
        responses[name].get("status") == "success"
        for name in ("current_sales", "inventory_value", "forecast", "finance")
    )
    if successful_business_sources == 0:
        return {
            "status": "not_found",
            "parent_asin": parent_asin,
            "message": "各经营数据源中均未找到该父 ASIN",
            "sources": sources,
            "data_gaps": data_gaps,
        }

    catalog_data = (
        responses["product_catalog"].get("data") or []
        if responses["product_catalog"].get("status") == "success"
        else []
    )
    product_names = sorted({
        str(item.get("product_name") or "").strip()
        for item in catalog_data
        if str(item.get("product_name") or "").strip()
    })

    return {
        "status": "success",
        "scope": "父ASIN级跨数据源经营概况，不包含经营结论",
        "parent_asin": parent_asin,
        "product": {
            "product_names": product_names,
            "child_count": len(catalog_data),
            "children": catalog_data,
        },
        "current_sales": _sales_summary(responses["current_sales"]),
        "inventory_value": _inventory_summary(responses["inventory_value"]),
        "forecast": _forecast_summary(
            responses["forecast"],
            forecast_months,
        ),
        "latest_finance": _latest_finance(responses["finance"]),
        "sources": sources,
        "data_gaps": data_gaps,
        "data_semantics": {
            "sales": "父ASIN下匹配行的金额和数量求和；单价按汇总金额/汇总销量重算",
            "inventory": "每个库存字段分别跨子体求和，不把总量与组成项再次相加",
            "forecast": "按月份跨匹配子体求和，并返回有值/缺失的子体数",
            "finance": "返回该父ASIN最近一个实际有数据的财务报表月份",
        },
    }


@mcp_tool()
def compare_product_overviews(
    parent_asins: ParentAsinList,
    forecast_months: OverviewForecastMonths = 6,
) -> ToolResponse:
    """一次比较 2～20 个父 ASIN 的销售、库存、预测和最新财务概况。

    每个业务部分继续按自己的数据源和现有计算口径汇总；本工具只减少
    多次调用，不跨数据源过滤子 ASIN，也不判断哪个产品更好。
    """

    normalized = []
    seen = set()
    for value in parent_asins or []:
        parent_asin = str(value or "").strip().upper()
        if parent_asin and parent_asin not in seen:
            seen.add(parent_asin)
            normalized.append(parent_asin)

    if len(normalized) < 2:
        return {
            "status": "error",
            "message": "至少需要 2 个不同的父 ASIN",
        }
    if len(normalized) > 20:
        return {
            "status": "error",
            "message": "一次最多比较 20 个父 ASIN",
        }

    items = []
    for parent_asin in normalized:
        overview = get_product_overview(parent_asin, forecast_months)
        if overview.get("status") != "success":
            items.append({
                "status": overview.get("status", "error"),
                "parent_asin": parent_asin,
                "message": overview.get("message"),
                "data_gaps": overview.get("data_gaps", []),
            })
            continue

        product = overview.get("product") or {}
        items.append({
            "status": "success",
            "parent_asin": parent_asin,
            "product": {
                "product_names": product.get("product_names", []),
                "child_count": product.get("child_count", 0),
            },
            "current_sales": overview.get("current_sales"),
            "inventory_value": overview.get("inventory_value"),
            "forecast": overview.get("forecast"),
            "latest_finance": overview.get("latest_finance"),
            "data_gaps": overview.get("data_gaps", []),
        })

    successful_count = sum(item["status"] == "success" for item in items)
    return {
        "status": "success" if successful_count else "not_found",
        "scope": "各父ASIN、各数据源独立按现有口径计算，不包含经营判断",
        "forecast_months": forecast_months,
        "requested_count": len(normalized),
        "successful_count": successful_count,
        "not_found_or_error_count": len(items) - successful_count,
        "data": items,
    }
